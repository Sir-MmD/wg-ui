"""System page: install Docker, deploy the WireGuard container, lifecycle ops."""
from __future__ import annotations

import json
from collections.abc import Iterator

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, StreamingResponse
from sqlalchemy.orm import Session

from .. import docker_manager as dk
from .. import installer, manager
from ..database import SessionLocal, get_session
from ..deps import render, require_user
from ..models import User

router = APIRouter(prefix="/system")


def _sse(lines: Iterator[str]) -> Iterator[str]:
    """Wrap a plain line iterator into a Server-Sent Events stream."""
    for line in lines:
        text = line.rstrip("\n")
        if text.startswith("__WGUI_DONE__:"):
            status = text.split(":", 1)[1]
            yield f"event: done\ndata: {status}\n\n"
            return
        yield f"data: {json.dumps(text)}\n\n"
    yield "event: done\ndata: ok\n\n"


@router.get("")
def system_view(
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_session),
):
    info = installer.host_info()
    status = dk.container_status()
    server = manager.get_server(db)
    logs = dk.container_logs(120) if status.exists else ""
    return render(
        request, "system.html", user=user, active="system",
        host=info, status=status, server=server, logs=logs,
    )


@router.get("/install-docker/stream")
def install_docker_stream(user: User = Depends(require_user)):
    info = installer.host_info()
    if info.package_manager is None:
        def err() -> Iterator[str]:
            yield "data: No supported package manager found (apt/dnf/yum/pacman/zypper/apk).\n\n"
            yield "event: done\ndata: error\n\n"
        return StreamingResponse(err(), media_type="text/event-stream")

    commands = installer.docker_install_script(info.package_manager)
    intro = [f"Detected: {info.distro} (package manager: {info.package_manager})\n"]
    if not info.is_root:
        intro.append(
            "Note: not running as root — commands use 'sudo -n'. If this fails, "
            "run the panel as root or pre-authorise sudo.\n"
        )

    def gen() -> Iterator[str]:
        yield from iter(intro)
        yield from installer.stream_commands(commands)

    return StreamingResponse(_sse(gen()), media_type="text/event-stream")


@router.get("/deploy/stream")
def deploy_stream(user: User = Depends(require_user)):
    # Use a short-lived session: this generator outlives the request dependency.
    db = SessionLocal()
    try:
        server = manager.get_server(db)
        manager.write_configs(db)
        listen_port = server.listen_port
    finally:
        db.close()

    forwarding = manager.ensure_ip_forwarding()
    dk.remove_container()  # clear any stale container before recreating
    run_cmd = dk._run_args(listen_port)
    commands = [["docker", "pull", dk.settings.docker_image], run_cmd]

    def gen() -> Iterator[str]:
        yield "Writing WireGuard configuration...\n"
        if forwarding:
            yield "IPv4 forwarding enabled.\n"
        else:
            yield "!! Could not enable IPv4 forwarding (need root) — VPN routing may not work.\n"
        yield "Pulling image and starting container...\n"
        yield from installer.stream_commands(commands)

    return StreamingResponse(_sse(gen()), media_type="text/event-stream")


@router.post("/container/{action}")
def container_action(
    action: str,
    user: User = Depends(require_user),
    db: Session = Depends(get_session),
):
    if action == "start":
        manager.ensure_ip_forwarding()
        dk.start_container()
    elif action == "stop":
        dk.stop_container()
    elif action == "restart":
        dk.restart_container()
    elif action == "remove":
        dk.remove_container()
    elif action == "recreate":
        manager.ensure_ip_forwarding()
        server = manager.get_server(db)
        manager.write_configs(db)
        dk.recreate_container(server.listen_port)
    return RedirectResponse("/system", status_code=303)
