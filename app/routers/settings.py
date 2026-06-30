"""Panel settings: change the admin password."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_session
from ..deps import render, require_user
from ..models import User
from ..security import hash_password, verify_password

router = APIRouter(prefix="/settings")


@router.get("")
def settings_view(
    request: Request,
    user: User = Depends(require_user),
    saved: str = "",
    error: str = "",
):
    return render(
        request, "settings.html", user=user, active="settings",
        saved=saved, error=error,
    )


@router.post("/password")
def change_password(
    request: Request,
    current_password: str = Form(...),
    new_password: str = Form(...),
    confirm_password: str = Form(...),
    user: User = Depends(require_user),
    db: Session = Depends(get_session),
):
    if not verify_password(current_password, user.password_hash):
        return render(
            request, "settings.html", user=user, active="settings",
            error="Current password is incorrect.", saved="",
        )
    if len(new_password) < 6:
        return render(
            request, "settings.html", user=user, active="settings",
            error="New password must be at least 6 characters.", saved="",
        )
    if new_password != confirm_password:
        return render(
            request, "settings.html", user=user, active="settings",
            error="New passwords do not match.", saved="",
        )

    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    db.commit()
    return RedirectResponse("/settings?saved=1", status_code=303)
