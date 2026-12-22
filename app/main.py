import logging
from pathlib import Path

import psycopg
from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from app.agent import build_agent
from app.config import ServiceUnavailable, Settings, database_params
from app.rag import PolicyIndex, Provider
from app.schemas import ChatRequest, ChatResponse
from app.speech import speech_router

STATIC = Path(__file__).with_name("static")
LOG = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    provider = Provider(settings)
    agent = build_agent(settings, provider, PolicyIndex(provider))
    app = FastAPI(title="ResolveAI", docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    app.include_router(speech_router(settings.voice_model_dir))

    @app.middleware("http")
    async def security_headers(request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "microphone=(self)"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        elif request.url.path == "/" or request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/")
    def home() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/health")
    def health() -> JSONResponse:
        try:
            with psycopg.connect(**database_params("policy")) as conn:
                conn.execute("SELECT '[1]'::vector, EXISTS (SELECT FROM policy_chunks)")
        except psycopg.Error:
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return JSONResponse({"status": "ok"})

    @app.post("/api/chat", response_model=ChatResponse)
    async def chat(request: Request, response: Response) -> ChatResponse:
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            response.status_code = 415
            return ChatResponse(answer="Send your question as JSON.", category="error")
        body = bytearray()
        async for part in request.stream():
            if len(body) + len(part) > 27_000:
                response.status_code = 413
                return ChatResponse(
                    answer="Please enter a question of up to 2,000 characters.", category="error"
                )
            body.extend(part)
        try:
            payload = ChatRequest.model_validate_json(body)
        except ValidationError:
            response.status_code = 422
            return ChatResponse(answer="Please enter a question of up to 2,000 characters.", category="error")
        try:
            result = await agent.ainvoke({"message": payload.message})
            return result["response"]
        except (ServiceUnavailable, psycopg.Error) as exc:
            LOG.warning("Chat dependency unavailable (%s)", type(exc).__name__)
            response.status_code = 503
            return ChatResponse(
                answer="A helpdesk service is temporarily unavailable. Please try again later.",
                category="error",
            )
        except Exception as exc:
            LOG.error("Chat request failed (%s)", type(exc).__name__)
            response.status_code = 500
            return ChatResponse(
                answer="I couldn’t complete that request. Please try again later.", category="error"
            )

    return app


app = create_app()
