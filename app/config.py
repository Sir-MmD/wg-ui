"""Application configuration.

All values can be overridden with ``WGUI_``-prefixed environment variables
or an ``.env`` file placed next to the project root.
"""
from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Project root — the directory containing run.py and the app/ package.
PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="WGUI_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Web panel -----------------------------------------------------------
    host: str = "0.0.0.0"
    port: int = 2055
    app_name: str = "WG-UI"

    # Default credentials created on first boot.
    default_admin_user: str = "admin"
    default_admin_password: str = "admin"

    # --- Storage -------------------------------------------------------------
    # The SQLite database lives next to the code (project root) by default.
    # Override with WGUI_DB_PATH.
    db_path: Path = PROJECT_ROOT / "wg-ui.db"

    # Secrets and the WireGuard config volume live under this directory. It must
    # be a real host path because the WireGuard container bind-mounts a
    # sub-directory of it.
    data_dir: Path = Path(
        os.environ.get("WGUI_DATA_DIR", str(PROJECT_ROOT / "data"))
    )

    # --- WireGuard / Docker --------------------------------------------------
    docker_image: str = "lscr.io/linuxserver/wireguard:latest"
    container_name: str = "wg-ui-wireguard"
    # Container-internal interface name (derived from the conf filename).
    wg_interface: str = "wg0"
    # Interface inside the container used for NAT/egress.
    egress_interface: str = "eth0"

    @property
    def secret_key_path(self) -> Path:
        return self.data_dir / "secret.key"

    @property
    def wireguard_dir(self) -> Path:
        """Host path bind-mounted to ``/config`` inside the container."""
        return self.data_dir / "wireguard"

    @property
    def wg_confs_dir(self) -> Path:
        return self.wireguard_dir / "wg_confs"

    @property
    def wg_conf_path(self) -> Path:
        return self.wg_confs_dir / f"{self.wg_interface}.conf"

    @property
    def wg_stripped_path(self) -> Path:
        """Stripped config (peers only) used for live ``wg syncconf``.

        Placed in the /config root — *not* in wg_confs — so the container does
        not try to bring it up as a second interface.
        """
        return self.wireguard_dir / f".{self.wg_interface}.stripped.conf"

    @property
    def wg_stripped_container_path(self) -> str:
        return f"/config/.{self.wg_interface}.stripped.conf"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.wireguard_dir.mkdir(parents=True, exist_ok=True)
        self.wg_confs_dir.mkdir(parents=True, exist_ok=True)

    def get_secret_key(self) -> str:
        """Load (or lazily create) the cookie-signing secret."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if self.secret_key_path.exists():
            return self.secret_key_path.read_text().strip()
        key = secrets.token_hex(32)
        self.secret_key_path.write_text(key)
        try:
            os.chmod(self.secret_key_path, 0o600)
        except OSError:
            pass
        return key


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
