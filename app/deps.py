"""Shared FastAPI dependencies: templating and authentication."""
from __future__ import annotations

from pathlib import Path

from fastapi import Depends, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from .config import settings
from .database import get_session
from .models import User

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
templates.env.globals["app_name"] = settings.app_name


class NotAuthenticated(Exception):
    """Raised by guards when there is no valid session."""


def current_user(request: Request, db: Session = Depends(get_session)) -> User | None:
    user_id = request.session.get("user_id")
    if not user_id:
        return None
    return db.get(User, user_id)


def require_user(request: Request, db: Session = Depends(get_session)) -> User:
    user = current_user(request, db)
    if user is None:
        raise NotAuthenticated()
    return user


def render(request: Request, name: str, user: User | None = None, **context):
    """Render a template with the common context every page needs."""
    base = {
        "user": user,
        "active": context.pop("active", ""),
    }
    base.update(context)
    # Starlette's current API takes (request, name, context); it injects
    # `request` into the template context automatically.
    return templates.TemplateResponse(request, name, base)
