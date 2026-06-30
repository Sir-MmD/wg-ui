"""High-level orchestration tying the database, on-disk configs and Docker
container together. Routers call into this module rather than touching the
individual pieces directly.
"""
from __future__ import annotations

import os
import socket
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import docker_manager as dk
from . import wireguard as wg
from .config import settings
from .models import Peer, ServerConfig, User
from .security import hash_password


# --- Bootstrap ---------------------------------------------------------------

def fetch_public_ip(timeout: float = 4.0) -> str:
    """Public IP via Cloudflare's trace endpoint (the address clients dial).

    Equivalent to:
        curl -s https://cloudflare.com/cdn-cgi/trace | awk -F= '$1=="ip"{print $2}'
    Returns "" on any failure (offline, timeout, unexpected body).
    """
    req = urllib.request.Request(
        "https://cloudflare.com/cdn-cgi/trace",
        headers={"User-Agent": "wg-ui"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
    except Exception:
        return ""
    for line in body.splitlines():
        if line.startswith("ip="):
            return line[3:].strip()
    return ""


def detect_lan_ip() -> str:
    """Primary outbound IPv4 of the host (no traffic is sent). Offline fallback."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("1.1.1.1", 80))
        return s.getsockname()[0]
    except OSError:
        return ""
    finally:
        s.close()


def detect_host_ip() -> str:
    """Best public endpoint for clients: real public IP first, LAN IP fallback."""
    return fetch_public_ip() or detect_lan_ip()


def ensure_admin(db: Session) -> None:
    if db.scalar(select(User).limit(1)) is None:
        db.add(
            User(
                username=settings.default_admin_user,
                password_hash=hash_password(settings.default_admin_password),
                must_change_password=True,
            )
        )
        db.commit()


def get_server(db: Session) -> ServerConfig:
    server = db.get(ServerConfig, 1)
    if server is None:
        keys = wg.generate_keypair()
        server = ServerConfig(
            id=1,
            private_key=keys.private_key,
            public_key=keys.public_key,
            endpoint_host=detect_host_ip(),
        )
        db.add(server)
        db.commit()
    return server


def bootstrap(db: Session) -> None:
    ensure_admin(db)
    get_server(db)


def ensure_ip_forwarding() -> bool:
    """Enable IPv4 forwarding so peers can route through the host.

    Without this a full-tunnel VPN can't reach the internet even with NAT.
    Sets it at runtime and persists via /etc/sysctl.d. Requires root; returns
    True if forwarding is on (or already was), False if we couldn't enable it.
    """
    proc_path = "/proc/sys/net/ipv4/ip_forward"
    try:
        with open(proc_path) as fh:
            if fh.read().strip() == "1":
                return True
        with open(proc_path, "w") as fh:
            fh.write("1\n")
    except OSError:
        return False
    try:
        Path("/etc/sysctl.d/99-wg-ui.conf").write_text("net.ipv4.ip_forward = 1\n")
    except OSError:
        pass  # runtime value is set; persistence is best-effort
    return True


# --- Peers -------------------------------------------------------------------

def list_peers(db: Session) -> list[Peer]:
    return list(db.scalars(select(Peer).order_by(Peer.id)))


def create_peer(db: Session, *, name: str, dns: str = "", allowed_ips: str = "",
                note: str = "") -> Peer:
    server = get_server(db)
    peers = list_peers(db)
    address = wg.allocate_ip(server.subnet, server.address, peers)
    keys = wg.generate_keypair()
    peer = Peer(
        server_id=server.id,
        name=name.strip() or f"peer-{len(peers) + 1}",
        private_key=keys.private_key,
        public_key=keys.public_key,
        preshared_key=wg.generate_preshared_key(),
        address=address,
        dns=dns.strip(),
        allowed_ips=allowed_ips.strip(),
        note=note.strip(),
        enabled=True,
    )
    db.add(peer)
    db.commit()
    apply(db)
    return peer


def delete_peer(db: Session, peer_id: int) -> None:
    peer = db.get(Peer, peer_id)
    if peer:
        db.delete(peer)
        db.commit()
        apply(db)


def toggle_peer(db: Session, peer_id: int) -> None:
    peer = db.get(Peer, peer_id)
    if peer:
        peer.enabled = not peer.enabled
        db.commit()
        apply(db)


# --- Config materialisation --------------------------------------------------

def write_configs(db: Session) -> None:
    """Render the full + stripped configs to the bind-mounted volume."""
    settings.ensure_dirs()
    server = get_server(db)
    peers = list_peers(db)

    full = wg.render_server_config(
        server, peers,
        egress_interface=settings.egress_interface,
        internal_listen_port=dk.INTERNAL_PORT,
    )
    stripped = wg.render_stripped_config(server, peers, internal_listen_port=dk.INTERNAL_PORT)

    settings.wg_conf_path.write_text(full)
    settings.wg_stripped_path.write_text(stripped)
    for path in (settings.wg_conf_path, settings.wg_stripped_path):
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def apply(db: Session) -> dk.CmdResult | None:
    """Write configs and, if the container is up, sync them live."""
    write_configs(db)
    status = dk.container_status()
    if status.running:
        return dk.sync_config()
    return None


# --- Live stats --------------------------------------------------------------

def peer_runtime(db: Session) -> dict[int, dict]:
    """Map peer id -> runtime info (online flag, handshake, transfer)."""
    stats = dk.wg_dump()
    now = datetime.now(timezone.utc).timestamp()
    out: dict[int, dict] = {}
    for peer in list_peers(db):
        st = stats.get(peer.public_key)
        if st is None:
            out[peer.id] = {
                "online": False, "handshake": 0, "rx": 0, "tx": 0, "endpoint": "",
            }
            continue
        online = st.latest_handshake > 0 and (now - st.latest_handshake) < 180
        out[peer.id] = {
            "online": online,
            "handshake": st.latest_handshake,
            "rx": st.rx_bytes,
            "tx": st.tx_bytes,
            "endpoint": st.endpoint,
        }
    return out
