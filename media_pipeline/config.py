"""Twelve-factor configuration for the worker. Everything comes from the environment.

The loopback host is only the developer default. In any shared or containerised deployment, set
MEDIA_PIPELINE_HOST (e.g. 0.0.0.0 behind a private network) and MEDIA_PIPELINE_PORT explicitly.
"""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

DEV_DEFAULT_HOST = "127.0.0.1"  # dev-only default; override with MEDIA_PIPELINE_HOST
DEV_DEFAULT_PORT = 8010
_RUN_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def server_address() -> tuple[str, int]:
    host = (os.environ.get("MEDIA_PIPELINE_HOST") or "").strip() or DEV_DEFAULT_HOST
    raw_port = (os.environ.get("MEDIA_PIPELINE_PORT") or "").strip() or str(DEV_DEFAULT_PORT)
    if not raw_port.isdigit() or not 1 <= int(raw_port) <= 65535:
        raise ValueError(f"MEDIA_PIPELINE_PORT must be 1-65535, got {raw_port!r}")
    return host, int(raw_port)


def work_root() -> Path:
    return Path(os.environ.get("MEDIA_PIPELINE_WORK") or tempfile.gettempdir())


def safe_run_id(run_id: object) -> str:
    if not isinstance(run_id, str) or not _RUN_ID.match(run_id):
        raise ValueError("runId must be 1-128 chars of [A-Za-z0-9_-]")
    return run_id
