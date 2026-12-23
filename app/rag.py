import asyncio
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

import psycopg
from openai import APIError, AsyncOpenAI, RateLimitError
from psycopg.rows import dict_row

from app.config import ServiceUnavailable, Settings, database_params
from app.schemas import Citation

POLICIES = Path(__file__).resolve().parents[1] / "data" / "policies"
HANDBOOK_FRAMING = re.compile(
    r"\b(?:company(?:['’]s)?|polic(?:y|ies)|rules?|available|please|many|"
    r"get|got|hav(?:e|ing)|issues?|problems?|trouble|keeps?|try)\b",
    re.I,
)
HANDBOOK_PARAPHRASES = (
    (re.compile(r"\blaptop (?:is not|isn['’]t|will not|won['’]t|does not|doesn['’]t) (?:switch|turn)(?:ing)? on\b", re.I), "laptop power"),
    (re.compile(r"\b(?:wfh|work(?:ing)? from home)\b", re.I), "remote work"),
    (re.compile(r"\ba couple of\b", re.I), "two"),
    (re.compile(r"\broll(?:s|ed|ing)? over\b", re.I), "carry forward"),
    (re.compile(r"\bhealth insurance\b", re.I), "health plan"),
    (re.compile(r"\b(?:won['’]t connect|disconnect(?:s|ed|ing)?)\b", re.I), "fails to connect"),
    (re.compile(r"\bforgot(?:ten)? (?:my )?(?:work |company )?password\b", re.I), "password reset"),
)


class ProviderRateLimited(ServiceUnavailable):
    pass


class Chunk(Citation):
    body: str


class Provider:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def chat(self, instruction: str, data: dict[str, Any]) -> dict[str, Any]:
        key = self.settings.chat_key
        if self.settings.chat_url.rstrip("/") == "https://api.openai.com/v1":
            key = key or self.settings.embedding_key
        if not key:
            raise ServiceUnavailable("The chat model is not configured.")
        try:
            async with AsyncOpenAI(
                api_key=key, base_url=self.settings.chat_url, timeout=15, max_retries=0
            ) as client:
                response = await client.chat.completions.create(
                    model=self.settings.chat_model,
                    messages=[
                        {"role": "system", "content": instruction},
                        {"role": "user", "content": json.dumps(data)},
                    ],
                    response_format={"type": "json_object"},
                    max_completion_tokens=500,
                )
            payload = json.loads(response.choices[0].message.content or "{}")
            if not isinstance(payload, dict):
                raise ValueError("Expected a JSON object.")
            return payload
        except RateLimitError as exc:
            raise ProviderRateLimited("The chat provider is rate limited or out of quota.") from exc
        except (APIError, ValueError, IndexError) as exc:
            raise ServiceUnavailable("The chat provider is temporarily unavailable.") from exc

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not self.settings.embedding_key:
            raise ServiceUnavailable("OpenAI embeddings are not configured.")
        try:
            async with AsyncOpenAI(
                api_key=self.settings.embedding_key,
                base_url="https://api.openai.com/v1",
                timeout=20,
                max_retries=0,
            ) as client:
                response = await client.embeddings.create(model=self.settings.embedding_model, input=texts)
            return [item.embedding for item in sorted(response.data, key=lambda item: item.index)]
        except RateLimitError as exc:
            raise ProviderRateLimited("The embedding provider is rate limited or out of quota.") from exc
        except APIError as exc:
            raise ServiceUnavailable("The embedding provider is temporarily unavailable.") from exc


def load_chunks(directory: Path = POLICIES) -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in sorted(directory.glob("*.md")):
        title_line, *sections = re.split(r"(?m)^## ", path.read_text(encoding="utf-8-sig").strip())
        title = title_line.removeprefix("# ").strip()
        for number, section in enumerate(sections, 1):
            heading, _, body = section.partition("\n")
            if not heading.strip() or not body.strip():
                raise ValueError(f"Empty policy section in {path.name}.")
            chunks.append(
                Chunk(
                    chunk_id=f"{path.stem}-{number}",
                    title=title,
                    section=heading.strip(),
                    source=path.name,
                    body=body.strip(),
                )
            )
    if not chunks:
        raise ValueError("No policy sections found.")
    return chunks


def vector_literal(values: list[float]) -> str:
    if not values or not all(math.isfinite(value) for value in values) or not any(values):
        raise ServiceUnavailable("Invalid embedding returned by provider.")
    return json.dumps(values, separators=(",", ":"))


class PolicyIndex:
    def __init__(self, provider: Provider, directory: Path = POLICIES) -> None:
        self.provider = provider
        self.chunks = load_chunks(directory)
        fingerprint = "\n".join(
            [provider.settings.embedding_model, *(chunk.model_dump_json() for chunk in self.chunks)]
        )
        self.key = hashlib.sha256(fingerprint.encode()).hexdigest()

    def _ready(self) -> bool:
        with psycopg.connect(**database_params("policy")) as conn:
            count = conn.execute(
                "SELECT count(*) FROM policy_chunks WHERE index_key = %s", (self.key,)
            ).fetchone()
            return count == (len(self.chunks),)

    async def ingest(self) -> None:
        if await asyncio.to_thread(self._ready):
            return
        vectors = await self.provider.embed(
            [f"{chunk.title}\n{chunk.section}\n{chunk.body}" for chunk in self.chunks]
        )
        if len(vectors) != len(self.chunks) or len({len(vector) for vector in vectors}) != 1:
            raise ServiceUnavailable("The provider returned inconsistent policy embeddings.")
        rows = [
            (
                self.key,
                chunk.chunk_id,
                chunk.title,
                chunk.section,
                chunk.source,
                chunk.body,
                vector_literal(vector),
            )
            for chunk, vector in zip(self.chunks, vectors, strict=True)
        ]
        await asyncio.to_thread(self._store, rows)

    def _store(self, rows: list[tuple[str, ...]]) -> None:
        with psycopg.connect(**database_params("policy")) as conn:
            conn.cursor().executemany(
                """INSERT INTO policy_chunks (index_key, chunk_id, title, section, source, body, embedding)
                   VALUES (%s, %s, %s, %s, %s, %s, %s::vector) ON CONFLICT DO NOTHING""",
                rows,
            )

    async def search(self, question: str) -> list[Chunk]:
        await self.ingest()
        vectors = await self.provider.embed([question])
        if len(vectors) != 1:
            raise ServiceUnavailable("The query embedding is unavailable.")
        return await asyncio.to_thread(self._nearest, vector_literal(vectors[0]))

    async def search_handbook(self, question: str) -> Chunk | None:
        for pattern, handbook_terms in HANDBOOK_PARAPHRASES:
            question = pattern.sub(handbook_terms, question)
        return await asyncio.to_thread(self._match_handbook, HANDBOOK_FRAMING.sub(" ", question))

    def _match_handbook(self, terms: str) -> Chunk | None:
        with psycopg.connect(**database_params("policy")) as conn:
            matches = conn.execute(
                """WITH sections AS (
                       SELECT chunk_id,
                              setweight(to_tsvector('english', section), 'A') ||
                              to_tsvector('english', body) AS document
                       FROM unnest(%s::text[], %s::text[], %s::text[]) AS chunk(chunk_id, section, body)
                   ), search AS (SELECT plainto_tsquery('english', %s) AS query)
                   SELECT chunk_id, ts_rank(document, query) AS score, numnode(query) AS query_nodes
                   FROM sections CROSS JOIN search WHERE document @@ query
                   ORDER BY score DESC, chunk_id LIMIT 2""",
                (
                    [chunk.chunk_id for chunk in self.chunks],
                    [chunk.section for chunk in self.chunks],
                    [chunk.body for chunk in self.chunks],
                    terms,
                ),
            ).fetchall()
        if not matches or (len(matches) == 2 and (matches[0][2] == 1 or matches[0][1] == matches[1][1])):
            return None
        return next(chunk for chunk in self.chunks if chunk.chunk_id == matches[0][0])

    def _nearest(self, embedding: str) -> list[Chunk]:
        with psycopg.connect(**database_params("policy"), row_factory=dict_row) as conn:
            rows = conn.execute(
                """SELECT chunk_id, title, section, source, body, embedding <=> %s::vector AS distance
                   FROM policy_chunks WHERE index_key = %s ORDER BY distance, chunk_id LIMIT 5""",
                (embedding, self.key),
            ).fetchall()
        return [Chunk.model_validate(row) for row in rows if row["distance"] <= 0.8]
