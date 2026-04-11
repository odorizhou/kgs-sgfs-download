from __future__ import annotations

import logging
import time
from typing import Callable
from urllib.parse import urlencode

import httpx

from kgs_download.config import AppConfig

logger = logging.getLogger(__name__)

BASE = "https://gokgs.com/gameArchives.jsp"


def build_archive_url(
    user: str,
    year: int,
    month: int,
    *,
    old_accounts: bool,
) -> str:
    q: dict[str, str] = {"user": user, "year": str(year), "month": str(month)}
    if old_accounts:
        q["oldAccounts"] = "y"
    return f"{BASE}?{urlencode(q)}"


def fetch_text(
    url: str,
    cfg: AppConfig,
    *,
    sleep_after: Callable[[], None] | None = None,
) -> str:
    headers = {"User-Agent": cfg.user_agent, "Accept-Language": "en-US,en;q=0.9"}
    last_err: Exception | None = None
    for attempt in range(1, cfg.max_retries + 1):
        try:
            with httpx.Client(timeout=cfg.request_timeout, follow_redirects=True) as client:
                r = client.get(url, headers=headers)
                r.raise_for_status()
                if sleep_after:
                    sleep_after()
                return r.text
        except (httpx.HTTPError, OSError) as e:
            last_err = e
            wait = min(2.0**attempt, 30.0)
            logger.warning("Request failed (attempt %s/%s): %s — retry in %.1fs", attempt, cfg.max_retries, e, wait)
            time.sleep(wait)
    assert last_err is not None
    raise last_err
