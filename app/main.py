"""WG-UI application entrypoint."""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import __version__
from .config import settings
from .database import SessionLocal, init_db
from .deps import NotAuthenticated, templates
from .manager import bootstrap
from .routers import api, auth, dashboard, peers, server, settings as settings_router, system

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        bootstrap(db)
    finally:
        db.close()
    yield


app = FastAPI(title=settings.app_name, version=__version__, lifespan=lifespan)

app.add_middleware(
    SessionMiddleware,
    secret_key=settings.get_secret_key(),
    session_cookie="wgui_session",
    max_age=60 * 60 * 24 * 7,
    same_site="lax",
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.exception_handler(NotAuthenticated)
async def not_authenticated_handler(request: Request, exc: NotAuthenticated):
    if request.url.path.startswith("/api"):
        from fastapi.responses import JSONResponse

        return JSONResponse({"detail": "Not authenticated"}, status_code=401)
    return RedirectResponse("/login", status_code=303)


# --- Jinja filters -----------------------------------------------------------

def _humansize(num: int | None) -> str:
    if not num:
        return "0 B"
    value = float(num)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if value < 1024 or unit == "PiB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.2f} {unit}"
        value /= 1024
    return f"{value:.2f} PiB"


def _timeago(ts: int | None) -> str:
    if not ts:
        return "never"
    delta = datetime.now(timezone.utc).timestamp() - ts
    if delta < 0:
        return "just now"
    if delta < 60:
        return f"{int(delta)}s ago"
    if delta < 3600:
        return f"{int(delta // 60)}m ago"
    if delta < 86400:
        return f"{int(delta // 3600)}h ago"
    return f"{int(delta // 86400)}d ago"


templates.env.filters["humansize"] = _humansize
templates.env.filters["timeago"] = _timeago
templates.env.globals["version"] = __version__


# --- Routers -----------------------------------------------------------------

app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(peers.router)
app.include_router(server.router)
app.include_router(system.router)
app.include_router(settings_router.router)
app.include_router(api.router)
