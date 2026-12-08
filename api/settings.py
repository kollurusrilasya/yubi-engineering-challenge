"""Runtime configuration, read from environment variables (never hard-coded)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    return default if v is None else v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # Comma-separated list of allowed browser origins, e.g. "https://my-app.vercel.app".
    cors_origins: tuple[str, ...] = field(default_factory=lambda: tuple(
        o.strip() for o in os.environ.get("APMS_CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()))
    # Optional regex for preview deployments, e.g. r"https://my-app-.*\.vercel\.app".
    cors_origin_regex: str | None = field(default_factory=lambda: os.environ.get("APMS_CORS_ORIGIN_REGEX") or None)
    autorun_default: bool = field(default_factory=lambda: _bool("APMS_AUTORUN_DEFAULT", True))
    max_stored_runs: int = field(default_factory=lambda: int(os.environ.get("APMS_MAX_STORED_RUNS", "4")))
    max_clients: int = field(default_factory=lambda: int(os.environ.get("APMS_MAX_CLIENTS", "100")))


def get_settings() -> Settings:
    return Settings()
