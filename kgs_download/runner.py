from __future__ import annotations

import logging
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import httpx

from kgs_download.client import build_archive_url, fetch_text
from kgs_download.config import AppConfig, UserSpec
from kgs_download.parser import ParsedGame, is_no_games_message, parse_game_archive_html

logger = logging.getLogger(__name__)

SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _iter_months(start: date, end: date):
    y, m = start.year, start.month
    end_key = (end.year, end.month)
    while (y, m) <= end_key:
        yield y, m
        m += 1
        if m > 12:
            m = 1
            y += 1


def _sanitize_filename(name: str) -> str:
    name = name.strip()
    name = SAFE_NAME_RE.sub("_", name)
    return name[:200] if len(name) > 200 else name


def _target_path(output_dir: Path, user: str, game: ParsedGame) -> Path:
    sub = output_dir / _sanitize_filename(user)
    sub.mkdir(parents=True, exist_ok=True)
    path_part = urlparse(game.sgf_url).path
    base = Path(path_part).name or "game.sgf"
    base = _sanitize_filename(base)
    if not base.lower().endswith(".sgf"):
        base += ".sgf"
    if game.game_date:
        prefix = game.game_date.isoformat()
    else:
        prefix = "unknown-date"
    return sub / f"{prefix}_{base}"


def _download_sgf(
    url: str,
    dest: Path,
    cfg: AppConfig,
) -> bool:
    if dest.exists() and dest.stat().st_size > 0:
        logger.info("Skip existing %s", dest)
        return True
    headers = {"User-Agent": cfg.user_agent}
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Unique temp name avoids clashes if multiple downloader processes run at once.
    tmp = dest.with_name(dest.name + "." + uuid.uuid4().hex + ".part")
    last_err: Exception | None = None
    for attempt in range(1, cfg.max_retries + 1):
        try:
            with httpx.Client(timeout=cfg.request_timeout, follow_redirects=True) as client:
                with client.stream("GET", url, headers=headers) as r:
                    r.raise_for_status()
                    with open(tmp, "wb") as f:
                        for chunk in r.iter_bytes():
                            f.write(chunk)
            tmp.replace(dest)
            return True
        except (httpx.HTTPError, OSError) as e:
            last_err = e
            if tmp.exists():
                tmp.unlink(missing_ok=True)
            wait = min(2.0**attempt, 30.0)
            logger.warning("Download failed %s (attempt %s): %s", url, attempt, e)
            time.sleep(wait)
    logger.error("Giving up on %s: %s", url, last_err)
    return False


def _download_jobs(jobs: list[tuple[str, Path]], cfg: AppConfig) -> tuple[int, int]:
    """Run SGF downloads; sequential with delay when concurrency is 1, else parallel."""
    if not jobs:
        return 0, 0
    delay = cfg.delay_seconds
    if cfg.download_concurrency <= 1:
        ok = fail = 0
        for url, dest in jobs:
            if _download_sgf(url, dest, cfg):
                ok += 1
                if delay > 0:
                    time.sleep(delay)
            else:
                fail += 1
        return ok, fail
    ok = fail = 0
    with ThreadPoolExecutor(max_workers=cfg.download_concurrency) as pool:
        futures = {pool.submit(_download_sgf, u, d, cfg): (u, d) for u, d in jobs}
        for fut in as_completed(futures):
            if fut.result():
                ok += 1
            else:
                fail += 1
    return ok, fail


def _in_range(d: date | None, start: date, end: date) -> bool:
    if d is None:
        return False
    return start <= d <= end


def run(cfg: AppConfig) -> int:
    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    delay = cfg.delay_seconds

    def after_page():
        if delay > 0:
            time.sleep(delay)

    total_ok = 0
    total_fail = 0

    for spec in cfg.users:
        logger.info("User %s (%s .. %s)", spec.name, spec.start, spec.end)
        seen_urls: set[str] = set()

        for year, month in _iter_months(spec.start, spec.end):
            url = build_archive_url(spec.name, year, month, old_accounts=spec.old_accounts)
            logger.info("Fetch %s", url)
            try:
                html = fetch_text(url, cfg, sleep_after=after_page)
            except Exception as e:
                logger.error("Failed to fetch archive page: %s", e)
                total_fail += 1
                continue

            if is_no_games_message(html):
                logger.debug("No games message for %s %04d-%02d", spec.name, year, month)
                continue

            games = parse_game_archive_html(html, year, month)
            logger.info("Parsed %s games from %04d-%02d", len(games), year, month)

            pending: list[tuple[str, Path]] = []
            for g in games:
                if g.sgf_url in seen_urls:
                    continue
                seen_urls.add(g.sgf_url)

                if spec.ranked_only and g.game_type.strip() != "Ranked":
                    continue

                if not _in_range(g.game_date, spec.start, spec.end):
                    continue

                dest = _target_path(cfg.output_dir, spec.name, g)
                if dest.exists():
                    total_ok += 1
                    continue

                pending.append((g.sgf_url, dest))

            o, f = _download_jobs(pending, cfg)
            total_ok += o
            total_fail += f

    logger.info("Done. Downloaded OK: %s, failures: %s", total_ok, total_fail)
    return 0 if total_fail == 0 else 1


def run_user(cfg: AppConfig, spec: UserSpec) -> int:
    """Run a single user (used for testing)."""
    return run(
        AppConfig(
            users=[spec],
            output_dir=cfg.output_dir,
            delay_seconds=cfg.delay_seconds,
            download_concurrency=cfg.download_concurrency,
            request_timeout=cfg.request_timeout,
            max_retries=cfg.max_retries,
            user_agent=cfg.user_agent,
        )
    )
