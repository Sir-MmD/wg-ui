"""Thin wrapper around the ``docker`` CLI for the WireGuard container.

We shell out to ``docker`` rather than using the SDK so behaviour is fully
transparent and there is one less pinned dependency to babysit.
"""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field

from .config import settings

INTERNAL_PORT = 51820  # container-side WireGuard ListenPort (fixed)


@dataclass
class CmdResult:
    ok: bool
    code: int
    stdout: str
    stderr: str

    @property
    def output(self) -> str:
        return (self.stdout + ("\n" + self.stderr if self.stderr else "")).strip()


def run(cmd: list[str], *, timeout: int = 60, input_text: str | None = None) -> CmdResult:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            input=input_text,
        )
        return CmdResult(proc.returncode == 0, proc.returncode, proc.stdout, proc.stderr)
    except FileNotFoundError:
        return CmdResult(False, 127, "", f"command not found: {cmd[0]}")
    except subprocess.TimeoutExpired:
        return CmdResult(False, 124, "", f"timed out after {timeout}s: {' '.join(cmd)}")


# --- Docker availability -----------------------------------------------------

def docker_installed() -> bool:
    return shutil.which("docker") is not None


def docker_running() -> bool:
    if not docker_installed():
        return False
    return run(["docker", "info"], timeout=15).ok


@dataclass
class ContainerStatus:
    installed: bool = False  # docker present
    daemon: bool = False  # docker daemon reachable
    exists: bool = False  # our container created
    running: bool = False
    state: str = "absent"
    image: str = ""


def container_status() -> ContainerStatus:
    st = ContainerStatus()
    st.installed = docker_installed()
    if not st.installed:
        return st
    st.daemon = docker_running()
    if not st.daemon:
        return st

    fmt = "{{.State.Status}}|{{.Config.Image}}|{{.State.Running}}"
    res = run(["docker", "inspect", "-f", fmt, settings.container_name], timeout=15)
    if not res.ok:
        st.state = "absent"
        return st
    st.exists = True
    parts = res.stdout.strip().split("|")
    st.state = parts[0] if parts else "unknown"
    st.image = parts[1] if len(parts) > 1 else ""
    st.running = len(parts) > 2 and parts[2].strip().lower() == "true"
    return st


# --- Container lifecycle -----------------------------------------------------

def _run_args(listen_port: int) -> list[str]:
    settings.ensure_dirs()
    return [
        "docker", "run", "-d",
        "--name", settings.container_name,
        "--cap-add", "NET_ADMIN",
        "--cap-add", "SYS_MODULE",
        "-e", "PUID=0",
        "-e", "PGID=0",
        "-e", "TZ=Etc/UTC",
        "-p", f"{listen_port}:{INTERNAL_PORT}/udp",
        "-v", f"{settings.wireguard_dir}:/config",
        "-v", "/lib/modules:/lib/modules:ro",
        "--sysctl", "net.ipv4.conf.all.src_valid_mark=1",
        "--restart", "unless-stopped",
        settings.docker_image,
    ]


def pull_image() -> CmdResult:
    return run(["docker", "pull", settings.docker_image], timeout=600)


def create_container(listen_port: int) -> CmdResult:
    """Create + start the container. Removes any stale container of the same name."""
    remove_container()
    return run(_run_args(listen_port), timeout=120)


def recreate_container(listen_port: int) -> CmdResult:
    return create_container(listen_port)


def start_container() -> CmdResult:
    return run(["docker", "start", settings.container_name], timeout=60)


def stop_container() -> CmdResult:
    return run(["docker", "stop", settings.container_name], timeout=60)


def restart_container() -> CmdResult:
    return run(["docker", "restart", settings.container_name], timeout=90)


def remove_container() -> CmdResult:
    return run(["docker", "rm", "-f", settings.container_name], timeout=60)


def container_logs(tail: int = 200) -> str:
    res = run(["docker", "logs", "--tail", str(tail), settings.container_name], timeout=20)
    return res.output


# --- Live operations inside the container ------------------------------------

def exec_in_container(args: list[str], *, timeout: int = 30) -> CmdResult:
    return run(["docker", "exec", settings.container_name, *args], timeout=timeout)


def sync_config() -> CmdResult:
    """Apply peer changes live without tearing the tunnel down."""
    return exec_in_container(
        ["wg", "syncconf", settings.wg_interface, settings.wg_stripped_container_path]
    )


@dataclass
class PeerStat:
    public_key: str
    endpoint: str = ""
    latest_handshake: int = 0  # unix seconds, 0 = never
    rx_bytes: int = 0
    tx_bytes: int = 0


def wg_dump() -> dict[str, PeerStat]:
    """Parse ``wg show <iface> dump`` keyed by peer public key.

    The first line is the interface itself; subsequent lines are peers with
    columns: public-key, preshared-key, endpoint, allowed-ips,
    latest-handshake, rx, tx, persistent-keepalive.
    """
    res = exec_in_container(["wg", "show", settings.wg_interface, "dump"])
    stats: dict[str, PeerStat] = {}
    if not res.ok:
        return stats
    lines = res.stdout.splitlines()
    for line in lines[1:]:
        cols = line.split("\t")
        if len(cols) < 7:
            continue
        pub = cols[0]
        endpoint = cols[2] if cols[2] != "(none)" else ""
        try:
            handshake = int(cols[4])
        except ValueError:
            handshake = 0
        try:
            rx = int(cols[5])
            tx = int(cols[6])
        except ValueError:
            rx = tx = 0
        stats[pub] = PeerStat(pub, endpoint, handshake, rx, tx)
    return stats
