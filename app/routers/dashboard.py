"""Dashboard / overview page."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from .. import docker_manager as dk
from .. import manager
from ..database import get_session
from ..deps import render, require_user
from ..installer import host_info
from ..models import User

router = APIRouter()


@router.get("/")
def dashboard(
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_session),
):
    server = manager.get_server(db)
    peers = manager.list_peers(db)
    status = dk.container_status()
    runtime = manager.peer_runtime(db) if status.running else {}
    online = sum(1 for r in runtime.values() if r.get("online"))
    info = host_info()

    return render(
        request, "dashboard.html", user=user, active="dashboard",
        server=server,
        peers=peers,
        status=status,
        runtime=runtime,
        online_count=online,
        host=info,
        needs_endpoint=not server.endpoint_host,
    )
