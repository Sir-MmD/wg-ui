"""JSON API consumed by the dashboard for live stats polling."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import docker_manager as dk
from .. import manager
from ..database import get_session
from ..deps import require_user
from ..models import User

router = APIRouter(prefix="/api")


@router.get("/public-ip")
def public_ip(user: User = Depends(require_user)):
    return {"ip": manager.fetch_public_ip()}


@router.get("/stats")
def stats(
    user: User = Depends(require_user),
    db: Session = Depends(get_session),
):
    status = dk.container_status()
    runtime = manager.peer_runtime(db) if status.running else {}
    peers = manager.list_peers(db)
    online = sum(1 for r in runtime.values() if r.get("online"))
    return {
        "container": {
            "installed": status.installed,
            "daemon": status.daemon,
            "exists": status.exists,
            "running": status.running,
            "state": status.state,
        },
        "peers_total": len(peers),
        "peers_online": online,
        "peers": {
            str(p.id): {
                "name": p.name,
                "enabled": p.enabled,
                **runtime.get(p.id, {"online": False, "handshake": 0, "rx": 0, "tx": 0}),
            }
            for p in peers
        },
    }
