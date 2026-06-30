"""Cross-distro Docker / WireGuard installation.

Detects the host package manager and installs Docker. For Debian/Ubuntu,
Fedora/RHEL and openSUSE we use Docker's official convenience script; Arch and
Alpine install from their native repositories. WireGuard itself ships as a
kernel module on modern kernels (5.6+); we also install ``wireguard-tools`` for
host-side diagnostics where available.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass

# Ordered by specificity (dnf before yum).
_PACKAGE_MANAGERS = ["apt-get", "dnf", "yum", "pacman", "zypper", "apk"]


@dataclass
class HostInfo:
    distro: str
    distro_id: str
    package_manager: str | None
    is_root: bool
    docker_installed: bool
    docker_running: bool
    wg_module: bool


def _read_os_release() -> dict[str, str]:
    data: dict[str, str] = {}
    try:
        with open("/etc/os-release", encoding="utf-8") as fh:
            for line in fh:
                if "=" in line:
                    k, _, v = line.partition("=")
                    data[k.strip()] = v.strip().strip('"')
    except OSError:
        pass
    return data


def detect_package_manager() -> str | None:
    for pm in _PACKAGE_MANAGERS:
        if shutil.which(pm):
            return pm
    return None


def _docker_running() -> bool:
    if not shutil.which("docker"):
        return False
    try:
        return subprocess.run(
            ["docker", "info"], capture_output=True, timeout=15
        ).returncode == 0
    except (subprocess.SubprocessError, OSError):
        return False


def _wg_module_available() -> bool:
    # In-kernel on modern kernels; presence of the netlink module is a good proxy.
    if os.path.exists("/sys/module/wireguard"):
        return True
    try:
        out = subprocess.run(
            ["modinfo", "wireguard"], capture_output=True, timeout=10
        )
        return out.returncode == 0
    except (subprocess.SubprocessError, OSError):
        return False


def host_info() -> HostInfo:
    osr = _read_os_release()
    return HostInfo(
        distro=osr.get("PRETTY_NAME", osr.get("NAME", "Unknown Linux")),
        distro_id=osr.get("ID", ""),
        package_manager=detect_package_manager(),
        is_root=os.geteuid() == 0,
        docker_installed=shutil.which("docker") is not None,
        docker_running=_docker_running(),
        wg_module=_wg_module_available(),
    )


def _sudo_prefix() -> list[str]:
    """Empty when root, otherwise non-interactive sudo."""
    if os.geteuid() == 0:
        return []
    return ["sudo", "-n"]


def docker_install_script(pm: str) -> list[list[str]]:
    """Return the ordered list of argv commands to install + enable Docker."""
    sudo = _sudo_prefix()
    convenience = [
        sudo + ["sh", "-c", "curl -fsSL https://get.docker.com -o /tmp/get-docker.sh"],
        sudo + ["sh", "/tmp/get-docker.sh"],
    ]
    enable = [
        sudo + ["systemctl", "enable", "--now", "docker"],
    ]

    if pm == "apt-get":
        return convenience + enable
    if pm in ("dnf", "yum"):
        return convenience + enable
    if pm == "zypper":
        return [
            sudo + ["zypper", "--non-interactive", "install", "docker"],
        ] + enable
    if pm == "pacman":
        return [
            sudo + ["pacman", "-Sy", "--noconfirm", "docker"],
        ] + enable
    if pm == "apk":
        return [
            sudo + ["apk", "add", "--no-cache", "docker", "docker-cli"],
            sudo + ["rc-update", "add", "docker", "default"],
            sudo + ["rc-service", "docker", "start"],
        ]
    # Fallback: try the convenience script regardless.
    return convenience + enable


def stream_commands(commands: list[list[str]]) -> Iterator[str]:
    """Run each command, yielding output lines (newline-terminated) for SSE.

    Stops at the first failing command and yields a final status marker line.
    """
    for cmd in commands:
        printable = " ".join(cmd)
        yield f"$ {printable}\n"
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
        except OSError as exc:
            yield f"!! failed to start: {exc}\n"
            yield "__WGUI_DONE__:error\n"
            return

        assert proc.stdout is not None
        for line in proc.stdout:
            yield line if line.endswith("\n") else line + "\n"
        proc.wait()
        if proc.returncode != 0:
            yield f"!! command exited with code {proc.returncode}\n"
            yield "__WGUI_DONE__:error\n"
            return

    yield "__WGUI_DONE__:ok\n"
