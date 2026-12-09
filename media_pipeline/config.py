"""Single configuration loader for the worker. Every setting is read, defaulted and validated here.

Call load_settings() (or the helpers below); no other module reads os.environ.
MEDIA_PIPELINE_ENV selects the profile: dev and test may use the documented developer defaults,
prod requires MEDIA_PIPELINE_HOST and MEDIA_PIPELINE_WORK explicitly. Secrets are never stored here;
hooks receive their own credentials from the environment or the vault.
"""
from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional

DEV_DEFAULT_HOST = "127.0.0.1"  # dev-only default; override with MEDIA_PIPELINE_HOST (required in prod)
DEV_DEFAULT_PORT = 8010
DEFAULT_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "tesla_fsd_eu.json"
ENVIRONMENTS = ("dev", "test", "prod")
REQUIRED_IN_PROD = ("MEDIA_PIPELINE_HOST", "MEDIA_PIPELINE_WORK")
_RUN_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


class ConfigError(ValueError):
    """Raised when a configuration variable is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    env: str
    host: str
    port: int
    work_root: Path
    fixture: Path
    tts_hook: Optional[str]
    render_hook: Optional[str]
    female_ref: Optional[Path]
    assets_manifest: Optional[Path]
    hook_dir: Optional[Path] = None


def _get(source: Mapping[str, str], key: str) -> str:
    return (source.get(key) or "").strip()


def _optional_path(source: Mapping[str, str], key: str) -> Optional[Path]:
    value = _get(source, key)
    return Path(value).expanduser() if value else None


def load_settings(environ: Optional[Mapping[str, str]] = None) -> Settings:
    source = os.environ if environ is None else environ
    env = _get(source, "MEDIA_PIPELINE_ENV") or "dev"
    if env not in ENVIRONMENTS:
        raise ConfigError(f"MEDIA_PIPELINE_ENV must be one of {', '.join(ENVIRONMENTS)}, got {env!r}")
    if env == "prod":
        for key in REQUIRED_IN_PROD:
            if not _get(source, key):
                raise ConfigError(f"{key} is required when MEDIA_PIPELINE_ENV=prod")
    raw_port = _get(source, "MEDIA_PIPELINE_PORT") or str(DEV_DEFAULT_PORT)
    if not raw_port.isdigit() or not 1 <= int(raw_port) <= 65535:
        raise ConfigError(f"MEDIA_PIPELINE_PORT must be 1-65535, got {raw_port!r}")
    return Settings(
        env=env,
        host=_get(source, "MEDIA_PIPELINE_HOST") or DEV_DEFAULT_HOST,
        port=int(raw_port),
        work_root=Path(_get(source, "MEDIA_PIPELINE_WORK") or tempfile.gettempdir()),
        fixture=_optional_path(source, "MEDIA_PIPELINE_FIXTURE") or DEFAULT_FIXTURE,
        tts_hook=_get(source, "MEDIA_PIPELINE_TTS_HOOK") or None,
        render_hook=_get(source, "MEDIA_PIPELINE_RENDER_HOOK") or None,
        female_ref=_optional_path(source, "DEN_MEDIA_FEMALE_REF"),
        assets_manifest=_optional_path(source, "DEN_MEDIA_ASSETS_MANIFEST"),
        hook_dir=_optional_path(source, "MEDIA_PIPELINE_HOOK_DIR"),
    )


def server_address() -> tuple[str, int]:
    settings = load_settings()
    return settings.host, settings.port


def work_root() -> Path:
    return load_settings().work_root


def safe_run_id(run_id: object) -> str:
    if not isinstance(run_id, str) or not _RUN_ID.match(run_id):
        raise ValueError("runId must be 1-128 chars of [A-Za-z0-9_-]")
    return run_id
