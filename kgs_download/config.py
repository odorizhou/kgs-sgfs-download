from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (compatible; kgs-sgfs-download/0.1; +https://gokgs.com/archives.jsp)"
)


@dataclass(frozen=True)
class UserSpec:
    name: str
    start: date
    end: date
    old_accounts: bool = False
    ranked_only: bool = True


@dataclass(frozen=True)
class AppConfig:
    users: list[UserSpec]
    output_dir: Path
    delay_seconds: float = 1.0
    download_concurrency: int = 1  # max parallel SGFs per month batch; 1 = sequential
    request_timeout: float = 60.0
    max_retries: int = 3
    user_agent: str = DEFAULT_USER_AGENT


def _parse_date(v: Any) -> date:
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        parts = v.strip().split("-")
        if len(parts) == 3:
            y, m, d = int(parts[0]), int(parts[1]), int(parts[2])
            return date(y, m, d)
    raise ValueError(f"Invalid date: {v!r}")


def load_config(path: Path) -> AppConfig:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Config root must be a mapping")

    output = raw.get("output_dir", "output")
    delay = float(raw.get("delay_seconds", 1.0))
    conc = int(raw.get("download_concurrency", 1))
    if conc < 1:
        raise ValueError("download_concurrency must be >= 1")
    timeout = float(raw.get("request_timeout", 60.0))
    retries = int(raw.get("max_retries", 3))
    ua = str(raw.get("user_agent", DEFAULT_USER_AGENT))

    users_raw = raw.get("users")
    if not isinstance(users_raw, list) or not users_raw:
        raise ValueError("Config must contain a non-empty 'users' list")

    users: list[UserSpec] = []
    for u in users_raw:
        if not isinstance(u, dict):
            raise ValueError("Each user entry must be a mapping")
        name = str(u["name"]).strip()
        if not name:
            raise ValueError("User name must be non-empty")
        start = _parse_date(u["start"])
        end = _parse_date(u["end"])
        if end < start:
            raise ValueError(f"end before start for user {name!r}")
        old_accounts = bool(u.get("old_accounts", False))
        ranked_only = bool(u.get("ranked_only", True))
        users.append(
            UserSpec(
                name=name,
                start=start,
                end=end,
                old_accounts=old_accounts,
                ranked_only=ranked_only,
            )
        )

    return AppConfig(
        users=users,
        output_dir=Path(output),
        delay_seconds=delay,
        download_concurrency=conc,
        request_timeout=timeout,
        max_retries=retries,
        user_agent=ua,
    )
