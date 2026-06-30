"""Peer (client) management."""
from __future__ import annotations

import io

import qrcode
import qrcode.image.svg
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session

from .. import manager
from .. import wireguard as wg
from ..database import get_session
from ..deps import render, require_user
from ..models import Peer, User

router = APIRouter(prefix="/peers")


def _slug(name: str) -> str:
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in name).strip("-")
    return safe or "peer"


@router.get("")
def list_view(
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_session),
):
    peers = manager.list_peers(db)
    runtime = manager.peer_runtime(db)
    return render(
        request, "peers.html", user=user, active="peers",
        peers=peers, runtime=runtime,
    )


@router.post("")
def create(
    request: Request,
    name: str = Form(...),
    dns: str = Form(""),
    allowed_ips: str = Form(""),
    note: str = Form(""),
    user: User = Depends(require_user),
    db: Session = Depends(get_session),
):
    peer = manager.create_peer(
        db, name=name, dns=dns, allowed_ips=allowed_ips, note=note
    )
    return RedirectResponse(f"/peers/{peer.id}", status_code=303)


@router.get("/{peer_id}")
def detail(
    request: Request,
    peer_id: int,
    user: User = Depends(require_user),
    db: Session = Depends(get_session),
):
    peer = db.get(Peer, peer_id)
    if peer is None:
        return RedirectResponse("/peers", status_code=303)
    server = manager.get_server(db)
    config = wg.render_client_config(server, peer)
    runtime = manager.peer_runtime(db).get(peer.id, {})
    return render(
        request, "peer_detail.html", user=user, active="peers",
        peer=peer, server=server, config=config, runtime=runtime,
    )


@router.post("/{peer_id}/toggle")
def toggle(
    peer_id: int,
    user: User = Depends(require_user),
    db: Session = Depends(get_session),
):
    manager.toggle_peer(db, peer_id)
    return RedirectResponse("/peers", status_code=303)


@router.post("/{peer_id}/delete")
def delete(
    peer_id: int,
    user: User = Depends(require_user),
    db: Session = Depends(get_session),
):
    manager.delete_peer(db, peer_id)
    return RedirectResponse("/peers", status_code=303)


@router.get("/{peer_id}/config")
def download_config(
    peer_id: int,
    user: User = Depends(require_user),
    db: Session = Depends(get_session),
):
    peer = db.get(Peer, peer_id)
    if peer is None:
        return RedirectResponse("/peers", status_code=303)
    server = manager.get_server(db)
    config = wg.render_client_config(server, peer)
    filename = f"{_slug(peer.name)}.conf"
    return Response(
        content=config,
        media_type="text/plain",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{peer_id}/qr")
def qr_code(
    peer_id: int,
    user: User = Depends(require_user),
    db: Session = Depends(get_session),
):
    peer = db.get(Peer, peer_id)
    if peer is None:
        return RedirectResponse("/peers", status_code=303)
    server = manager.get_server(db)
    config = wg.render_client_config(server, peer)

    img = qrcode.make(config, image_factory=qrcode.image.svg.SvgPathImage, box_size=10)
    buf = io.BytesIO()
    img.save(buf)
    return Response(content=buf.getvalue(), media_type="image/svg+xml")
