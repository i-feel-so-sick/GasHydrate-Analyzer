"""Production entrypoint for the packaged desktop backend."""

from __future__ import annotations

import os
import secrets
import sys
import threading
import time
from pathlib import Path
from typing import Final

import uvicorn
from fastapi import HTTPException
from fastapi import Request
from fastapi.responses import JSONResponse
from fastapi.responses import RedirectResponse
from starlette.staticfiles import StaticFiles

from app.main import app

DESKTOP_HOST: Final[str] = "127.0.0.1"
DESKTOP_PORT_ENV: Final[str] = "GAS_HYDRATE_DESKTOP_PORT"
DESKTOP_TOKEN_ENV: Final[str] = "GAS_HYDRATE_DESKTOP_TOKEN"
DESKTOP_COOKIE: Final[str] = "gas_hydrate_desktop_session"
DESKTOP_ROUTE_PREFIX: Final[str] = "/_desktop"
HEARTBEAT_TIMEOUT_SECONDS: Final[float] = 45.0
HEARTBEAT_CHECK_SECONDS: Final[float] = 5.0

_last_heartbeat = time.monotonic()


def _frontend_directory() -> Path:
    bundle_root = getattr(sys, "_MEIPASS", None)
    frontend_directory = (
        Path(bundle_root) / "frontend"
        if bundle_root is not None
        else Path(__file__).resolve().parents[1] / "frontend" / "dist"
    )
    if not frontend_directory.is_dir():
        raise RuntimeError(
            "Не найдена production-сборка frontend. "
            "Перед упаковкой выполните `npm --prefix frontend run build`."
        )
    return frontend_directory


def _desktop_token() -> str:
    token = os.getenv(DESKTOP_TOKEN_ENV, "")
    if len(token) < 32:
        raise RuntimeError(f"{DESKTOP_TOKEN_ENV} не задан или слишком короткий")
    return token


def _desktop_port() -> int:
    raw_port = os.getenv(DESKTOP_PORT_ENV, "")
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise RuntimeError(f"{DESKTOP_PORT_ENV} должен быть целым числом") from exc
    if not 1 <= port <= 65_535:
        raise RuntimeError(f"{DESKTOP_PORT_ENV} должен быть в диапазоне 1..65535")
    return port


SESSION_TOKEN = _desktop_token()


def _matches_session_token(candidate: str) -> bool:
    return secrets.compare_digest(candidate, SESSION_TOKEN)


def _record_heartbeat() -> None:
    global _last_heartbeat
    _last_heartbeat = time.monotonic()


def _watch_desktop_process(server: uvicorn.Server) -> None:
    while True:
        time.sleep(HEARTBEAT_CHECK_SECONDS)
        if time.monotonic() - _last_heartbeat > HEARTBEAT_TIMEOUT_SECONDS:
            server.should_exit = True
            return


@app.middleware("http")
async def require_desktop_session(request: Request, call_next):
    """Reject localhost requests that were not initiated by the desktop shell."""

    path = request.url.path
    if (
        path.startswith(f"{DESKTOP_ROUTE_PREFIX}/health/")
        or path.startswith(f"{DESKTOP_ROUTE_PREFIX}/heartbeat/")
        or path.startswith(f"{DESKTOP_ROUTE_PREFIX}/bootstrap/")
    ):
        return await call_next(request)

    cookie = request.cookies.get(DESKTOP_COOKIE, "")
    if not _matches_session_token(cookie):
        return JSONResponse(status_code=403, content={"detail": "Desktop session required"})
    return await call_next(request)


@app.get(f"{DESKTOP_ROUTE_PREFIX}/health/{{candidate}}", include_in_schema=False)
def desktop_health(candidate: str) -> dict[str, str]:
    if not _matches_session_token(candidate):
        raise HTTPException(status_code=404, detail="Not found")
    _record_heartbeat()
    return {"status": "ok"}


@app.post(f"{DESKTOP_ROUTE_PREFIX}/heartbeat/{{candidate}}", include_in_schema=False)
def desktop_heartbeat(candidate: str) -> dict[str, str]:
    if not _matches_session_token(candidate):
        raise HTTPException(status_code=404, detail="Not found")
    _record_heartbeat()
    return {"status": "ok"}


@app.get(f"{DESKTOP_ROUTE_PREFIX}/bootstrap/{{candidate}}", include_in_schema=False)
def desktop_bootstrap(candidate: str) -> RedirectResponse:
    if not _matches_session_token(candidate):
        raise HTTPException(status_code=404, detail="Not found")

    _record_heartbeat()
    response = RedirectResponse(url="/", status_code=302)
    response.set_cookie(
        key=DESKTOP_COOKIE,
        value=SESSION_TOKEN,
        httponly=True,
        secure=False,
        samesite="strict",
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"
    return response


app.mount(
    "/",
    StaticFiles(directory=_frontend_directory(), html=True),
    name="desktop-frontend",
)


def main() -> None:
    config = uvicorn.Config(
        app,
        host=DESKTOP_HOST,
        port=_desktop_port(),
        reload=False,
        workers=1,
        access_log=False,
    )
    server = uvicorn.Server(config)
    watchdog = threading.Thread(
        target=_watch_desktop_process,
        args=(server,),
        name="desktop-heartbeat-watchdog",
        daemon=True,
    )
    watchdog.start()
    server.run()


if __name__ == "__main__":
    main()
