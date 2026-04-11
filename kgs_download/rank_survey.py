"""Survey KGS ranks for a batch of users via gameArchives.jsp only (no SGF downloads)."""

from __future__ import annotations

import argparse
import logging
import re
import time
from collections import Counter
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path

from kgs_download.client import build_archive_url, fetch_text
from kgs_download.config import AppConfig, UserSpec, load_config
from kgs_download.parser import is_no_games_message, parse_game_archive_html

logger = logging.getLogger(__name__)

# Cell text is like "JBXKataBot [9d]" or "sacur3llo [9d?]" (KGS archive HTML).
_RANK_RE = re.compile(r"^\s*(\S+)\s+\[([^\]]*)\]\s*$")


def _iter_months_reverse(start: date, end: date):
    y, m = end.year, end.month
    start_key = (start.year, start.month)
    while (y, m) >= start_key:
        yield y, m
        m -= 1
        if m < 1:
            m = 12
            y -= 1


def _rank_for_user(white: str, black: str, user: str) -> str | None:
    for cell in (white, black):
        s = (cell or "").strip()
        m = _RANK_RE.match(s)
        if not m:
            continue
        name, rank = m.group(1), m.group(2).strip()
        if name.lower() == user.lower():
            return rank or "?"
    return None


def _latest_rank_for_user(
    cfg: AppConfig, spec: UserSpec, *, max_months: int = 0
) -> tuple[str | None, str | None]:
    """Return (rank_label, source_month) e.g. ('4d', '2026-03') or (None, reason)."""
    tried = 0
    for y, m in _iter_months_reverse(spec.start, spec.end):
        if max_months and tried >= max_months:
            return None, f"exhausted_month_cap:{max_months}"
        tried += 1
        url = build_archive_url(spec.name, y, m, old_accounts=spec.old_accounts)
        try:

            def _sleep() -> None:
                if cfg.delay_seconds > 0:
                    time.sleep(cfg.delay_seconds)

            html = fetch_text(url, cfg, sleep_after=_sleep)
        except Exception as e:
            logger.warning("%s %04d-%02d: fetch failed: %s", spec.name, y, m, e)
            return None, f"fetch_error:{e!s:.80}"

        if is_no_games_message(html):
            continue

        games = parse_game_archive_html(html, y, m)
        if not games:
            continue

        for g in games:
            r = _rank_for_user(g.white, g.black, spec.name)
            if r is not None:
                return r, f"{y:04d}-{m:02d}"

        return None, f"unparsed_rows:{y:04d}-{m:02d}"

    return None, "no_games_in_range"


def _md_cell(s: str) -> str:
    return (s or "").replace("|", "\\|").replace("\n", " ")


def _write_markdown_report(
    path: Path,
    *,
    config_path: Path,
    ranks: Counter[str],
    resolved: list[tuple[str, str, str]],
    missing: list[tuple[str, str]],
    user_count: int,
    max_months: int,
    delay_seconds: float,
) -> None:
    """Write distribution + full user→rank mapping to Markdown."""
    lines: list[str] = []
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines.append("# KGS archive rank survey")
    lines.append("")
    lines.append(f"- **Generated:** {now}")
    lines.append(f"- **Config:** `{config_path}`")
    lines.append(f"- **Users surveyed:** {user_count}")
    lines.append(f"- **Archive delay (seconds):** {delay_seconds}")
    lines.append(
        f"- **Max months probed per user:** {max_months if max_months else 'full YAML range (start→end)'}"
    )
    lines.append(
        "- **Rank source:** first listed row on `gameArchives.jsp` in the scanned months "
        "(newest month first); rank taken from White/Black cell `Name [rank]` text."
    )
    lines.append("")

    lines.append("## Distribution")
    lines.append("")
    lines.append("| Rank label | Users |")
    lines.append("|------------|------:|")
    for label, n in ranks.most_common():
        lines.append(f"| {_md_cell(label)} | {n} |")
    lines.append("")
    lines.append(
        f"**With rank:** {sum(ranks.values())} / {user_count} — "
        f"**Unresolved:** {len(missing)}"
    )
    lines.append("")

    lines.append("## User → rank")
    lines.append("")
    lines.append("| KGS user | Rank | Source month |")
    lines.append("|----------|------|----------------|")
    for user, rank, src in sorted(resolved, key=lambda t: t[0].lower()):
        lines.append(f"| {_md_cell(user)} | {_md_cell(rank)} | {_md_cell(src)} |")
    lines.append("")

    lines.append("## Unresolved")
    lines.append("")
    lines.append("| KGS user | Reason |")
    lines.append("|----------|--------|")
    for user, reason in sorted(missing, key=lambda t: t[0].lower()):
        lines.append(f"| {_md_cell(user)} | {_md_cell(reason)} |")
    lines.append("")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    logger.info("Wrote markdown report: %s", path)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Histogram of KGS ranks for users in a batch YAML (archive HTML only)."
    )
    p.add_argument("config", type=str, help="Path to batch YAML (same format as kgs-download).")
    p.add_argument("--limit", type=int, default=0, help="Max users to query (0 = all).")
    p.add_argument(
        "--max-months",
        type=int,
        default=0,
        help="Max archive months to probe per user from end date (0 = until start date).",
    )
    p.add_argument(
        "--delay",
        type=float,
        default=-1.0,
        help="Sleep seconds after each archive GET; negative = use YAML delay_seconds.",
    )
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Log one line per --progress-every users instead of every user.",
    )
    p.add_argument("--progress-every", type=int, default=100, help="With -q, log interval (default 100).")
    p.add_argument(
        "--markdown",
        type=str,
        default="",
        help="Write distribution + full user→rank mapping (+ unresolved) to this .md path.",
    )
    args = p.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(message)s")
    if not args.verbose:
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)

    cfg_path = Path(args.config)
    cfg = load_config(cfg_path)
    if args.delay >= 0:
        cfg = replace(cfg, delay_seconds=args.delay)

    users = cfg.users
    if args.limit and args.limit > 0:
        users = users[: args.limit]

    ranks: Counter[str] = Counter()
    missing: list[tuple[str, str]] = []
    resolved: list[tuple[str, str, str]] = []

    for i, spec in enumerate(users, 1):
        rank, src = _latest_rank_for_user(cfg, spec, max_months=args.max_months)
        if rank is None:
            missing.append((spec.name, src))
            if not args.quiet:
                logger.info("[%s/%s] %s -> (no rank) %s", i, len(users), spec.name, src)
        else:
            ranks[rank] += 1
            resolved.append((spec.name, rank, src))
            if not args.quiet:
                logger.info("[%s/%s] %s -> [%s] from %s", i, len(users), spec.name, rank, src)
        if args.quiet and (i % max(1, args.progress_every) == 0 or i == len(users)):
            logger.info(
                "progress %s/%s ranks=%s missing=%s",
                i,
                len(users),
                sum(ranks.values()),
                len(missing),
            )

    print()
    print("=== Rank distribution (one snapshot per user: most recent listed game in range) ===")
    print(f"Users with rank: {sum(ranks.values())} / {len(users)}")
    for label, n in ranks.most_common():
        print(f"  {label:12s} {n:4d}")

    if missing:
        print()
        print(f"=== No rank resolved ({len(missing)} users) ===")
        for name, reason in missing[:40]:
            print(f"  {name:24s} {reason}")
        if len(missing) > 40:
            print(f"  ... and {len(missing) - 40} more")

    if args.markdown.strip():
        _write_markdown_report(
            Path(args.markdown.strip()),
            config_path=cfg_path.resolve(),
            ranks=ranks,
            resolved=resolved,
            missing=missing,
            user_count=len(users),
            max_months=args.max_months,
            delay_seconds=cfg.delay_seconds,
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
