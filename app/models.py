"""Database models: panel users, the WireGuard server, and peers."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class ServerConfig(Base):
    """Singleton row (id == 1) describing the WireGuard server interface."""

    __tablename__ = "server_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    private_key: Mapped[str] = mapped_column(String(64), nullable=False)
    public_key: Mapped[str] = mapped_column(String(64), nullable=False)

    # Host/published port — also the port clients connect to.
    listen_port: Mapped[int] = mapped_column(Integer, default=51820)
    # Server tunnel address with CIDR, e.g. 10.13.13.1/24.
    address: Mapped[str] = mapped_column(String(64), default="10.13.13.1/24")
    # VPN subnet that peer addresses are allocated from.
    subnet: Mapped[str] = mapped_column(String(64), default="10.13.13.0/24")

    # Public endpoint clients dial (IP or DNS name). Empty => not yet set.
    endpoint_host: Mapped[str] = mapped_column(String(255), default="")

    # Defaults applied to newly created peers.
    dns: Mapped[str] = mapped_column(String(255), default="1.1.1.1")
    default_allowed_ips: Mapped[str] = mapped_column(String(255), default="0.0.0.0/0, ::/0")
    persistent_keepalive: Mapped[int] = mapped_column(Integer, default=25)
    mtu: Mapped[int] = mapped_column(Integer, default=0)  # 0 => omit

    # Enable NAT/masquerade so peers can reach the internet through the host.
    nat_enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, onupdate=_utcnow
    )

    peers: Mapped[list["Peer"]] = relationship(
        back_populates="server", cascade="all, delete-orphan", order_by="Peer.id"
    )


class Peer(Base):
    __tablename__ = "peers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    server_id: Mapped[int] = mapped_column(ForeignKey("server_config.id"), default=1)

    name: Mapped[str] = mapped_column(String(128), nullable=False)
    private_key: Mapped[str] = mapped_column(String(64), nullable=False)
    public_key: Mapped[str] = mapped_column(String(64), nullable=False)
    preshared_key: Mapped[str] = mapped_column(String(64), nullable=False)

    # Tunnel address assigned to this peer (single host, /32).
    address: Mapped[str] = mapped_column(String(64), nullable=False)

    # Per-peer overrides (fall back to server defaults when empty / 0).
    dns: Mapped[str] = mapped_column(String(255), default="")
    allowed_ips: Mapped[str] = mapped_column(String(255), default="")
    persistent_keepalive: Mapped[int] = mapped_column(Integer, default=0)

    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    server: Mapped["ServerConfig"] = relationship(back_populates="peers")
