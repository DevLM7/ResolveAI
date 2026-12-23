import logging
from dataclasses import replace
from pathlib import Path

import psycopg
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.agent import build_agent
from app.auth import COOKIE, Session, account_router, get_session, same_origin
from app.config import ServiceUnavailable, Settings, database_params
from app.guardrails import input_refusal, normalize
from app.mcp_client import call_tool
from app.rag import Chunk, PolicyIndex, Provider
from app.schemas import ChatRequest, ChatResponse, Ticket, TicketDraft, Workspace
from app.speech import speech_router

STATIC = Path(__file__).with_name("static")
LOG = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    provider = Provider(settings)
    index = PolicyIndex(provider)
    agent = build_agent(settings, provider, index)
    app = FastAPI(title="ResolveAI", docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    app.include_router(speech_router(settings.voice_model_dir))
    app.include_router(account_router(settings))

    @app.middleware("http")
    async def security_headers(request: Request, call_next) -> Response:
        path = request.url.path
        api = path.startswith("/api/")
        protected = path == "/" or (api and not path.startswith("/api/auth/"))
        request.state.session = Session(settings.employee_id, True)
        try:
            if api and request.method not in {"GET", "HEAD", "OPTIONS"} and not same_origin(request):
                response = JSONResponse({"detail": "Open ResolveAI directly to continue."}, status_code=403)
            elif protected and settings.require_auth:
                session = await run_in_threadpool(get_session, request.cookies.get(COOKIE))
                if session is None:
                    response = (
                        JSONResponse({"detail": "Sign in to continue."}, status_code=401)
                        if api else RedirectResponse("/login", status_code=303)
                    )
                else:
                    request.state.session = session
                    response = await call_next(request)
            else:
                response = await call_next(request)
        except psycopg.Error as exc:
            LOG.warning("Account store unavailable (%s)", type(exc).__name__)
            response = JSONResponse({"detail": "The account service is temporarily unavailable."}, status_code=503)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "microphone=(self)"
        if api or path in {"/", "/signin", "/login", "/signup"}:
            response.headers["Cache-Control"] = "no-store"
        elif path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/")
    def home() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/signin")
    @app.get("/login")
    @app.get("/signup")
    def account_page() -> FileResponse:
        return FileResponse(STATIC / "account.html")

    @app.get("/api/session")
    def session_info(request: Request) -> dict[str, bool]:
        return {"demo": request.state.session.is_demo}

    @app.get("/api/policies", response_model=list[Chunk])
    def policies() -> list[Chunk]:
        return index.chunks

    @app.get("/api/workspace", response_model=Workspace)
    async def workspace(request: Request) -> Workspace:
        session_settings = replace(settings, employee_id=request.state.session.employee_id)
        try:
            result = await call_tool(
                session_settings, "get_workspace", {"employee_id": session_settings.employee_id}
            )
            return Workspace.model_validate(result)
        except (ServiceUnavailable, ValidationError) as exc:
            raise HTTPException(503, "Workspace records are temporarily unavailable.") from exc

    @app.get("/api/mode")
    def mode() -> dict[str, bool]:
        return {"handbook_only": settings.handbook_only}

    @app.post("/api/tickets", response_model=Ticket)
    async def confirm_ticket(request: Request) -> Ticket:
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise HTTPException(415, "Send the ticket as JSON.")
        body = bytearray()
        async for part in request.stream():
            if len(body) + len(part) > 28_000:
                raise HTTPException(413, "The ticket description is too long.")
            body.extend(part)
        try:
            draft = TicketDraft.model_validate_json(body)
        except ValidationError as exc:
            raise HTTPException(422, "Review the ticket details and try again.") from exc
        session_settings = replace(settings, employee_id=request.state.session.employee_id)
        if any(input_refusal(normalize(value), session_settings.employee_id) for value in (draft.subject, draft.description)):
            raise HTTPException(422, "The ticket contains restricted information.")
        try:
            result = await call_tool(session_settings, "create_ticket", draft.model_dump(mode="json"))
            return Ticket.model_validate(result)
        except (ServiceUnavailable, ValidationError) as exc:
            raise HTTPException(503, "The ticket could not be saved. Please try again.") from exc

    @app.get("/health")
    def health() -> JSONResponse:
        try:
            with psycopg.connect(**database_params("policy")) as conn:
                conn.execute("SELECT '[1]'::vector, EXISTS (SELECT FROM policy_chunks)")
            if settings.require_auth:
                with psycopg.connect(**database_params("auth")) as conn:
                    conn.execute("SELECT EXISTS (SELECT FROM login_sessions)")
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
            employee_id = request.state.session.employee_id
            scoped_agent = agent if employee_id == settings.employee_id else build_agent(
                replace(settings, employee_id=employee_id), provider, index
            )
            result = await scoped_agent.ainvoke({"message": payload.message})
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
