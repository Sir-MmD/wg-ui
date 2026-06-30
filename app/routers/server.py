"""WireGuard server interface settings."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from .. import docker_manager as dk
from .. import manager
from .. import wireguard as wg
from ..database import get_session
from ..deps import render, require_user
from ..models import User

router = APIRouter(prefix="/server")


@router.get("")
def server_view(
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_session),
    saved: str = "",
):
    server = manager.get_server(db)
    status = dk.container_status()
    return render(
        request, "server.html", user=user, active="server",
        server=server, status=status, saved=saved,
    )


@router.post("")
def save(
    request: Request,
    listen_port: int = Form(...),
    address: str = Form(...),
    subnet: str = Form(...),
    endpoint_host: str = Form(""),
    dns: str = Form(""),
    default_allowed_ips: str = Form("0.0.0.0/0, ::/0"),
    persistent_keepalive: int = Form(25),
    mtu: int = Form(0),
    nat_enabled: str = Form(""),
    user: User = Depends(require_user),
    db: Session = Depends(get_session),
):
    server = manager.get_server(db)
    port_changed = server.listen_port != listen_port

    server.listen_port = listen_port
    server.address = address.strip()
    server.subnet = subnet.strip()
    server.endpoint_host = endpoint_host.strip()
    server.dns = dns.strip()
    server.default_allowed_ips = default_allowed_ips.strip()
    server.persistent_keepalive = persistent_keepalive
    server.mtu = mtu
    server.nat_enabled = nat_enabled == "on"
    db.commit()

    manager.write_configs(db)
    # A port change means the published Docker port must change too — that
    # requires recreating the container (if it already exists).
    status = dk.container_status()
    if port_changed and status.exists:
        dk.recreate_container(server.listen_port)
    elif status.running:
        dk.restart_container()

    return RedirectResponse("/server?saved=1", status_code=303)


@router.post("/regenerate-keys")
def regenerate_keys(
    user: User = Depends(require_user),
    db: Session = Depends(get_session),
):
    server = manager.get_server(db)
    keys = wg.generate_keypair()
    server.private_key = keys.private_key
    server.public_key = keys.public_key
    db.commit()
    manager.apply(db)
    return RedirectResponse("/server?saved=keys", status_code=303)
