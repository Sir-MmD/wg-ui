"""WireGuard key generation, IP allocation and config rendering.

Keys are Curve25519 (X25519) — generated entirely in Python via ``cryptography``
so the panel never needs the ``wg`` binary on the host just to mint a keypair.
"""
from __future__ import annotations

import base64
import ipaddress
import secrets
from dataclasses import dataclass

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from .models import Peer, ServerConfig

_RAW_PRIVATE = dict(
    encoding=serialization.Encoding.Raw,
    format=serialization.PrivateFormat.Raw,
    encryption_algorithm=serialization.NoEncryption(),
)
_RAW_PUBLIC = dict(
    encoding=serialization.Encoding.Raw,
    format=serialization.PublicFormat.Raw,
)


@dataclass(frozen=True)
class KeyPair:
    private_key: str
    public_key: str


def generate_keypair() -> KeyPair:
    priv = X25519PrivateKey.generate()
    priv_raw = priv.private_bytes(**_RAW_PRIVATE)
    pub_raw = priv.public_key().public_bytes(**_RAW_PUBLIC)
    return KeyPair(
        private_key=base64.b64encode(priv_raw).decode("ascii"),
        public_key=base64.b64encode(pub_raw).decode("ascii"),
    )


def public_key_from_private(private_key: str) -> str:
    raw = base64.b64decode(private_key)
    priv = X25519PrivateKey.from_private_bytes(raw)
    return base64.b64encode(priv.public_key().public_bytes(**_RAW_PUBLIC)).decode("ascii")


def generate_preshared_key() -> str:
    return base64.b64encode(secrets.token_bytes(32)).decode("ascii")


# --- IP allocation -----------------------------------------------------------

def _host_ip(address_with_cidr: str) -> str:
    return address_with_cidr.split("/", 1)[0].strip()


def allocate_ip(subnet: str, server_address: str, peers: list[Peer]) -> str:
    """Return the next free host address (as ``x.x.x.x/32``) in ``subnet``."""
    net = ipaddress.ip_network(subnet, strict=False)
    used: set[str] = {_host_ip(server_address)}
    for p in peers:
        used.add(_host_ip(p.address))

    for host in net.hosts():
        candidate = str(host)
        if candidate == str(net.network_address):
            continue
        if candidate not in used:
            return f"{candidate}/32"
    raise ValueError(f"No free addresses left in subnet {subnet}")


# --- Config rendering --------------------------------------------------------

def _nat_rules(server: ServerConfig, egress_interface: str) -> tuple[str, str]:
    up = (
        "iptables -A FORWARD -i %i -j ACCEPT; "
        "iptables -A FORWARD -o %i -j ACCEPT; "
        f"iptables -t nat -A POSTROUTING -o {egress_interface} -j MASQUERADE"
    )
    down = (
        "iptables -D FORWARD -i %i -j ACCEPT; "
        "iptables -D FORWARD -o %i -j ACCEPT; "
        f"iptables -t nat -D POSTROUTING -o {egress_interface} -j MASQUERADE"
    )
    return up, down


def render_server_config(
    server: ServerConfig,
    peers: list[Peer],
    *,
    egress_interface: str = "eth0",
    internal_listen_port: int = 51820,
) -> str:
    """Full ``wg0.conf`` written into ``/config/wg_confs`` and brought up by wg-quick."""
    lines = ["[Interface]"]
    lines.append(f"Address = {server.address}")
    lines.append(f"ListenPort = {internal_listen_port}")
    lines.append(f"PrivateKey = {server.private_key}")
    if server.mtu:
        lines.append(f"MTU = {server.mtu}")
    if server.nat_enabled:
        up, down = _nat_rules(server, egress_interface)
        lines.append(f"PostUp = {up}")
        lines.append(f"PostDown = {down}")

    for peer in peers:
        if not peer.enabled:
            continue
        lines.append("")
        lines.append(f"# {peer.name}")
        lines.append("[Peer]")
        lines.append(f"PublicKey = {peer.public_key}")
        lines.append(f"PresharedKey = {peer.preshared_key}")
        lines.append(f"AllowedIPs = {_host_ip(peer.address)}/32")

    return "\n".join(lines) + "\n"


def render_stripped_config(
    server: ServerConfig,
    peers: list[Peer],
    *,
    internal_listen_port: int = 51820,
) -> str:
    """Peers-only config suitable for ``wg syncconf`` (no Address/PostUp/etc.)."""
    lines = ["[Interface]"]
    lines.append(f"ListenPort = {internal_listen_port}")
    lines.append(f"PrivateKey = {server.private_key}")
    for peer in peers:
        if not peer.enabled:
            continue
        lines.append("")
        lines.append("[Peer]")
        lines.append(f"PublicKey = {peer.public_key}")
        lines.append(f"PresharedKey = {peer.preshared_key}")
        lines.append(f"AllowedIPs = {_host_ip(peer.address)}/32")
    return "\n".join(lines) + "\n"


def render_client_config(server: ServerConfig, peer: Peer) -> str:
    """The ``.conf`` a client imports (or scans as a QR code)."""
    dns = peer.dns or server.dns
    allowed = peer.allowed_ips or server.default_allowed_ips
    keepalive = peer.persistent_keepalive or server.persistent_keepalive
    endpoint_host = server.endpoint_host or "SERVER_PUBLIC_IP"

    lines = ["[Interface]"]
    lines.append(f"PrivateKey = {peer.private_key}")
    lines.append(f"Address = {peer.address}")
    if dns:
        lines.append(f"DNS = {dns}")
    if server.mtu:
        lines.append(f"MTU = {server.mtu}")

    lines.append("")
    lines.append("[Peer]")
    lines.append(f"PublicKey = {server.public_key}")
    lines.append(f"PresharedKey = {peer.preshared_key}")
    lines.append(f"Endpoint = {endpoint_host}:{server.listen_port}")
    lines.append(f"AllowedIPs = {allowed}")
    if keepalive:
        lines.append(f"PersistentKeepalive = {keepalive}")
    return "\n".join(lines) + "\n"
