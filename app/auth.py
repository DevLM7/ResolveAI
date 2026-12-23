import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated, TypeVar
from urllib.parse import urlsplit

import psycopg
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError
from starlette.concurrency import run_in_threadpool

from app.config import Settings, database_params

COOKIE = "resolveai_session"
SESSION_AGE = timedelta(hours=12)
EMAIL = re.compile(r"^[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+$")
TOKEN = re.compile(r"^[A-Za-z0-9_-]{43}$")
CredentialModel = TypeVar("CredentialModel", bound=BaseModel)


class SignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=254)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class SignUp(SignIn):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=64)]


@dataclass(frozen=True)
class Session:
    employee_id: str
    is_demo: bool


def same_origin(request: Request) -> bool:
    if request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}:
        return False
    origin = request.headers.get("origin")
    try:
        return not origin or urlsplit(origin).netloc == request.url.netloc
    except ValueError:
        return False


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode("ascii")).digest()


def hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024 * 1024)


def get_session(token: str | None) -> Session | None:
    if not token or not TOKEN.fullmatch(token):
        return None
    with psycopg.connect(**database_params("auth")) as conn:
        row = conn.execute(
            "SELECT employee_id, is_demo FROM login_sessions WHERE token_hash = %s AND expires_at > now()",
            (token_hash(token),),
        ).fetchone()
    return Session(*row) if row else None


def replace_session(employee_id: str, is_demo: bool, previous: str | None) -> str:
    token = secrets.token_urlsafe(32)
    with psycopg.connect(**database_params("auth")) as conn:
        conn.execute("DELETE FROM login_sessions WHERE expires_at <= now()")
        if previous and TOKEN.fullmatch(previous):
            conn.execute("DELETE FROM login_sessions WHERE token_hash = %s", (token_hash(previous),))
        conn.execute(
            """INSERT INTO login_sessions (token_hash, employee_id, expires_at, is_demo)
               VALUES (%s, %s, now() + %s, %s)""",
            (token_hash(token), employee_id, SESSION_AGE, is_demo),
        )
    return token


def remove_session(token: str | None) -> None:
    if token and TOKEN.fullmatch(token):
        with psycopg.connect(**database_params("auth")) as conn:
            conn.execute("DELETE FROM login_sessions WHERE token_hash = %s", (token_hash(token),))


def limit_attempts(peer: str, action: str, email: str = "") -> None:
    buckets = [(f"{action}:ip:{peer}", 20)]
    if email:
        buckets.append((f"{action}:email:{email}", 8))
    limited = False
    with psycopg.connect(**database_params("auth")) as conn:
        conn.execute("DELETE FROM auth_attempts WHERE expires_at <= now()")
        for bucket, threshold in buckets:
            key = hashlib.sha256(bucket.encode()).hexdigest()
            (attempts,) = conn.execute(
                """INSERT INTO auth_attempts VALUES (%s, now() + interval '10 minutes', 1)
                   ON CONFLICT (bucket) DO UPDATE SET attempts = LEAST(auth_attempts.attempts + 1, %s)
                   RETURNING attempts""",
                (key, threshold + 1),
            ).fetchone()
            limited |= attempts > threshold
    if limited:
        raise HTTPException(429, "Too many attempts. Try again in a few minutes.")


def register(credentials: SignUp, email: str) -> str:
    salt = secrets.token_bytes(16)
    password_hash = hash_password(credentials.password, salt)
    with psycopg.connect(**database_params("auth")) as conn:
        (sequence,) = conn.execute("SELECT nextval('account_employee_id')").fetchone()
        employee_id = f"E{sequence}"
        conn.execute(
            """INSERT INTO employees (employee_id, display_name, department, work_location, joined_on)
               VALUES (%s, %s, 'Unassigned', 'Unassigned', current_date)""",
            (employee_id, credentials.name),
        )
        conn.execute(
            "INSERT INTO user_accounts (email, employee_id, salt, password_hash) VALUES (%s, %s, %s, %s)",
            (email, employee_id, salt, password_hash),
        )
    return employee_id


def verify(credentials: SignIn, email: str) -> str:
    with psycopg.connect(**database_params("auth")) as conn:
        row = conn.execute(
            "SELECT employee_id, salt, password_hash FROM user_accounts WHERE email = %s", (email,)
        ).fetchone()
    if row is None:
        hash_password(credentials.password, bytes(16))
        raise HTTPException(401, "Email or password is incorrect.")
    employee_id, salt, expected = row
    if not hmac.compare_digest(hash_password(credentials.password, salt), expected):
        raise HTTPException(401, "Email or password is incorrect.")
    return employee_id


def require_json(request: Request) -> None:
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(415, "Send this request as JSON.")


async def read_credentials(request: Request, model: type[CredentialModel]) -> CredentialModel:
    require_json(request)
    body = bytearray()
    async for part in request.stream():
        if len(body) + len(part) > 8_192:
            raise HTTPException(413, "The request is too large.")
        body.extend(part)
    try:
        return model.model_validate_json(body)
    except ValidationError as exc:
        raise HTTPException(422, "Check the details you entered and try again.") from exc


def account_router(settings: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/auth")

    def sign_in(request: Request, employee_id: str, is_demo: bool = False) -> Response:
        token = replace_session(employee_id, is_demo, request.cookies.get(COOKIE))
        response = Response(status_code=204)
        local_http = request.url.scheme == "http" and request.url.hostname in {"localhost", "127.0.0.1", "::1"}
        response.set_cookie(
            COOKIE, token, max_age=int(SESSION_AGE.total_seconds()), httponly=True, samesite="lax",
            secure=not local_http, path="/",
        )
        return response

    @router.post("/signup")
    async def signup(request: Request) -> Response:
        credentials = await read_credentials(request, SignUp)
        email = credentials.email.lower()
        if not EMAIL.fullmatch(email):
            raise HTTPException(422, "Enter a valid email address.")
        if len(credentials.password) < 12:
            raise HTTPException(422, "Use at least 12 characters for your password.")
        if any(ord(character) < 32 or ord(character) == 127 for character in credentials.name):
            raise HTTPException(422, "Enter a valid display name.")
        await run_in_threadpool(limit_attempts, request.client.host, "signup", email)
        try:
            employee_id = await run_in_threadpool(register, credentials, email)
        except psycopg.errors.UniqueViolation as exc:
            raise HTTPException(409, "Unable to create an account with that email.") from exc
        return await run_in_threadpool(sign_in, request, employee_id)

    @router.post("/login")
    async def login(request: Request) -> Response:
        credentials = await read_credentials(request, SignIn)
        email = credentials.email.lower()
        await run_in_threadpool(limit_attempts, request.client.host, "login", email)
        employee_id = await run_in_threadpool(verify, credentials, email)
        return await run_in_threadpool(sign_in, request, employee_id)

    @router.post("/demo")
    def demo(request: Request) -> Response:
        require_json(request)
        limit_attempts(request.client.host, "demo")
        return sign_in(request, settings.employee_id, True)

    @router.post("/logout")
    def logout(request: Request) -> Response:
        require_json(request)
        remove_session(request.cookies.get(COOKIE))
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, path="/")
        return response

    return router
