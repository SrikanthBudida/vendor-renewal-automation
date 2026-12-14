"""Configuration from environment variables. Secrets are never hard-coded — see .env.example."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    db_path: str = field(default_factory=lambda: os.getenv("RENEWALS_DB", "data/renewals.db"))
    milestones: tuple[int, ...] = field(
        default_factory=lambda: tuple(sorted({int(x) for x in os.getenv("RENEWALS_MILESTONES", "60,30,15,7").split(",")}, reverse=True))
    )
    # Email
    smtp_host: str = field(default_factory=lambda: os.getenv("SMTP_HOST", "localhost"))
    smtp_port: int = field(default_factory=lambda: int(os.getenv("SMTP_PORT", "1025")))
    smtp_user: str = field(default_factory=lambda: os.getenv("SMTP_USER", ""))
    smtp_password: str = field(default_factory=lambda: os.getenv("SMTP_PASSWORD", ""))
    smtp_starttls: bool = field(default_factory=lambda: _bool("SMTP_STARTTLS", False))
    mail_from: str = field(default_factory=lambda: os.getenv("MAIL_FROM", "it-renewals@example.com"))
    mail_cc: str = field(default_factory=lambda: os.getenv("MAIL_CC", ""))  # e.g. it-team@example.com
    dry_run: bool = field(default_factory=lambda: _bool("RENEWALS_DRY_RUN", True))
    outbox_dir: str = field(default_factory=lambda: os.getenv("RENEWALS_OUTBOX", "data/outbox"))
    log_level: str = field(default_factory=lambda: os.getenv("RENEWALS_LOG_LEVEL", "INFO"))


def get_settings() -> Settings:
    return Settings()


def setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO),
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
