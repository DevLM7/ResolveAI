import asyncio
import json
import logging
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

if TYPE_CHECKING:
    from vosk import Model

LOG = logging.getLogger(__name__)
SAMPLE_RATE = 16_000
MAX_AUDIO_BYTES = SAMPLE_RATE * 2 * 20


@lru_cache(maxsize=1)
def load_voice_model(path: Path) -> "Model":
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    return Model(str(path))


def transcribe(audio: bytes, path: Path) -> str:
    from vosk import KaldiRecognizer

    recognizer = KaldiRecognizer(load_voice_model(path), SAMPLE_RATE)
    segments = []
    for start in range(0, len(audio), 8_000):
        if recognizer.AcceptWaveform(audio[start : start + 8_000]):
            segments.append(json.loads(recognizer.Result())["text"])
    segments.append(json.loads(recognizer.FinalResult())["text"])
    return " ".join(filter(None, segments))[:2000].strip()


def speech_router(model_dir: str) -> APIRouter:
    router = APIRouter()
    model_path = Path(model_dir) if model_dir else None
    if model_path and (not (model_path / "am" / "final.mdl").is_file() or not find_spec("vosk")):
        LOG.warning("Local speech recognition is configured but its model or recognizer is missing.")
        model_path = None
    capacity = asyncio.Semaphore(1)

    @router.head("/api/transcribe")
    async def speech_available() -> Response:
        return Response(status_code=204 if model_path else 404)

    @router.post("/api/transcribe")
    async def transcribe_audio(request: Request) -> JSONResponse:
        if model_path is None:
            return JSONResponse({"error": "Local speech recognition is unavailable."}, status_code=404)
        if request.headers.get("content-type") != "application/octet-stream":
            return JSONResponse({"error": "Unsupported audio format."}, status_code=415)
        audio = bytearray()
        async for part in request.stream():
            if len(audio) + len(part) > MAX_AUDIO_BYTES:
                return JSONResponse({"error": "Record a question of up to 20 seconds."}, status_code=413)
            audio.extend(part)
        if len(audio) < 3200 or len(audio) % 2:
            return JSONResponse({"error": "No usable speech was captured."}, status_code=422)
        if capacity.locked():
            return JSONResponse({"error": "Speech recognition is busy. Try again shortly."}, status_code=503)
        try:
            async with capacity:
                transcript = await run_in_threadpool(transcribe, bytes(audio), model_path)
        except Exception as exc:
            LOG.warning("Local speech recognition failed (%s)", type(exc).__name__)
            return JSONResponse({"error": "Local speech recognition is unavailable."}, status_code=503)
        return JSONResponse({"transcript": transcript})

    return router
