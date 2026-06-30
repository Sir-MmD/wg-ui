#!/usr/bin/env python3
"""WG-UI launcher.

Can be started either way:
    ./.venv/bin/python run.py      # explicit
    python3 run.py                 # auto-relaunches inside the project venv

If it isn't already running inside the project's .venv, it re-execs itself with
the venv interpreter so all pinned dependencies are available regardless of
which python invoked it.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent


def _reexec_in_venv() -> None:
    venv_python = PROJECT_DIR / ".venv" / "bin" / "python"
    # sys.prefix points at the venv dir when running inside it.
    inside_venv = Path(sys.prefix).resolve() == (PROJECT_DIR / ".venv").resolve()
    if venv_python.exists() and not inside_venv:
        os.execv(str(venv_python), [str(venv_python), str(Path(__file__).resolve()), *sys.argv[1:]])


_reexec_in_venv()

import uvicorn  # noqa: E402  (imported after the venv re-exec)

from app.config import settings  # noqa: E402


def main() -> None:
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        log_level="info",
        proxy_headers=True,
        forwarded_allow_ips="*",
    )


if __name__ == "__main__":
    main()
