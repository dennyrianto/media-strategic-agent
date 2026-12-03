"""One shared password for the whole site (no users, no accounts).

How it works
  * Set APP_PASSWORD (in backend/.env locally, or in the Vercel project's environment
    variables). Empty / not set = no password (handy for local development).
  * POST /api/auth/login with the password -> the server answers with a signed,
    HttpOnly cookie that is valid for AUTH_SESSION_DAYS days.
  * Every other /api/* route requires that cookie. The signature is derived from the
    password, so there is nothing to store on the server (works on serverless hosts) and
    changing APP_PASSWORD signs everybody out.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import time
from collections import defaultdict, deque

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse

from .config import Settings
from .gemini import GeminiError
from .models import CamelModel

log = logging.getLogger("auth")

COOKIE_NAME = "msa_session"
# Reachable without the password. Everything else under /api/ needs it.
PUBLIC_API_PATHS = {"/api/health", "/api/auth/status", "/api/auth/login", "/api/auth/logout"}

# Wrong-password attempts per client (in memory: best effort, per server instance).
_FAILED_WINDOW_SECONDS = 600
_failures: dict[str, deque[float]] = defaultdict(deque)


class LoginRequest(CamelModel):
    password: str


def _key(settings: Settings) -> bytes:
    return hashlib.sha256(f"msa-session-v1:{settings.app_password}".encode()).digest()


def make_token(settings: Settings, now: float | None = None) -> str:
    expires = int((time.time() if now is None else now) + settings.auth_session_days * 86400)
    sig = hmac.new(_key(settings), str(expires).encode(), hashlib.sha256).hexdigest()
    return f"{expires}.{sig}"


def token_is_valid(settings: Settings, token: str | None, now: float | None = None) -> bool:
    if not settings.app_password or not token or "." not in token:
        return False
    expires_text, _, sig = token.partition(".")
    if not expires_text.isdigit():
        return False
    expected = hmac.new(_key(settings), expires_text.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return False
    return int(expires_text) > (time.time() if now is None else now)


def _client_id(request: Request) -> str:
    # Behind Vercel / a proxy the real address is the first X-Forwarded-For entry.
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _settings(request: Request) -> Settings:
    # The same Settings object the password guard uses (set in install_auth).
    return request.app.state.auth_settings


def _is_https(request: Request) -> bool:
    return request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip() == "https"


router = APIRouter(prefix="/api/auth")


@router.get("/status")
async def status(request: Request) -> dict:
    settings = _settings(request)
    if not settings.app_password:
        return {"authRequired": False, "authenticated": True}
    ok = token_is_valid(settings, request.cookies.get(COOKIE_NAME))
    return {"authRequired": True, "authenticated": ok}


@router.post("/login")
async def login(body: LoginRequest, request: Request) -> JSONResponse:
    settings = _settings(request)
    if not settings.app_password:
        return JSONResponse({"ok": True})

    client = _client_id(request)
    now = time.monotonic()
    window = _failures[client]
    while window and now - window[0] > _FAILED_WINDOW_SECONDS:
        window.popleft()
    if len(window) >= settings.auth_max_failures:
        raise GeminiError("Too many wrong attempts. Please wait a few minutes and try again.", 429)

    if not hmac.compare_digest(body.password.encode(), settings.app_password.encode()):
        window.append(now)
        if settings.auth_fail_delay > 0:
            await asyncio.sleep(settings.auth_fail_delay)  # slows down guessing
        raise GeminiError("Wrong password.", 401)

    window.clear()
    response = JSONResponse({"ok": True})
    response.set_cookie(
        COOKIE_NAME,
        make_token(settings),
        max_age=settings.auth_session_days * 86400,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
        path="/",
    )
    return response


@router.post("/logout")
async def logout() -> JSONResponse:
    response = JSONResponse({"ok": True})
    response.delete_cookie(COOKIE_NAME, path="/")
    return response


def install_auth(app: FastAPI, settings: Settings) -> None:
    """Adds the login routes and the password check for every other /api/ route."""
    app.state.auth_settings = settings
    if not settings.app_password:
        log.warning("APP_PASSWORD is not set - the site is open to everyone.")

    @app.middleware("http")
    async def require_password(request: Request, call_next):
        path = request.url.path
        if (
            settings.app_password
            and request.method != "OPTIONS"
            and path.startswith("/api/")
            and path not in PUBLIC_API_PATHS
            and not token_is_valid(settings, request.cookies.get(COOKIE_NAME))
        ):
            return JSONResponse({"error": "Password required."}, status_code=401)
        return await call_next(request)

    app.include_router(router)
