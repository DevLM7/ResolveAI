from fastapi.testclient import TestClient

from app import speech
from app.config import Settings
from app.main import create_app

AUDIO_HEADERS = {"Content-Type": "application/octet-stream"}


def test_voice_assets_are_revalidated():
    with TestClient(create_app(Settings(require_auth=False))) as client:
        assert client.get("/").headers["cache-control"] == "no-store"
        assert client.get("/static/chat.js").headers["cache-control"] == "no-cache"


def test_local_speech_is_optional():
    with TestClient(create_app(Settings(voice_model_dir="", require_auth=False))) as client:
        assert client.head("/api/transcribe").status_code == 404
        assert client.post("/api/transcribe").status_code == 404


def test_local_speech_validates_and_transcribes_audio(tmp_path, monkeypatch):
    model = tmp_path / "am" / "final.mdl"
    model.parent.mkdir()
    model.touch()
    monkeypatch.setattr(speech, "find_spec", lambda _: object())
    pcm = b"\x01\x00" * 2000

    def recognize(audio, path):
        assert audio == pcm and path == tmp_path
        return "how many sick leave days do i have left"

    monkeypatch.setattr(speech, "transcribe", recognize)
    with TestClient(create_app(Settings(voice_model_dir=str(tmp_path), require_auth=False))) as client:
        assert client.head("/api/transcribe").status_code == 204
        assert client.post("/api/transcribe", json={}).status_code == 415
        assert client.post("/api/transcribe", content=pcm[:1], headers=AUDIO_HEADERS).status_code == 422
        oversized = client.post(
            "/api/transcribe", content=bytes(speech.MAX_AUDIO_BYTES + 2), headers=AUDIO_HEADERS
        )
        assert oversized.status_code == 413
        response = client.post("/api/transcribe", content=pcm, headers=AUDIO_HEADERS)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.json() == {"transcript": "how many sick leave days do i have left"}
