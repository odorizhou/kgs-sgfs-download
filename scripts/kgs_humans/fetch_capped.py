#!/usr/bin/env python3
"""Download capped ranked SGFs per seed (newest months first) into an output dir.

Learns GTP Engine bot names from SGF comments and skips those opponents.
Writes ``fetch_summary.json`` and updates ``learned_gtp_bots.json`` beside the
output directory's parent (or ``--state-dir``).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import date, timedelta
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO))

from kgs_download.bot_filter import (  # noqa: E402
    gtp_engine_players,
    is_probably_kgs_bot,
    sgf_has_gtp_engine,
)
from kgs_download.client import build_archive_url, fetch_text  # noqa: E402
from kgs_download.config import AppConfig, UserSpec  # noqa: E402
from kgs_download.parser import is_no_games_message, parse_game_archive_html  # noqa: E402
from kgs_download.runner import _download_sgf, _target_path  # noqa: E402

log = logging.getLogger("kgs_capped_fetch")

_learned_bot_names: set[str] = set()


def _opponent_name(white: str, black: str, seed: str) -> str | None:
    for cell in (white, black):
        who = cell.split("[", 1)[0].strip()
        if who and who.casefold() != seed.casefold():
            return who
    return None


def _is_blocked_opponent(name: str | None) -> bool:
    if not name:
        return False
    if is_probably_kgs_bot(name):
        return True
    return name.casefold() in _learned_bot_names


def _remember_gtp_bots(sgf_text: str) -> None:
    for p in gtp_engine_players(sgf_text):
        _learned_bot_names.add(p.casefold())


def _months_newest_first(start: date, end: date):
    y, m = end.year, end.month
    start_key = (start.year, start.month)
    while (y, m) >= start_key:
        yield y, m
        m -= 1
        if m < 1:
            m = 12
            y -= 1


def fetch_user(
    name: str,
    cfg: AppConfig,
    start: date,
    end: date,
    max_games: int,
    ranked_only: bool,
) -> int:
    got = 0
    user_dir = cfg.output_dir / name
    if user_dir.is_dir():
        got = sum(1 for p in user_dir.glob("*.sgf") if p.stat().st_size > 0)
        if got >= max_games:
            return got
    UserSpec(name=name, start=start, end=end, old_accounts=False, ranked_only=ranked_only)
    for y, m in _months_newest_first(start, end):
        if got >= max_games:
            break
        url = build_archive_url(name, y, m, old_accounts=False)
        try:
            html = fetch_text(url, cfg)
        except Exception as e:
            log.warning("archive fail %s %04d-%02d: %s", name, y, m, e)
            time.sleep(cfg.delay_seconds)
            continue
        if is_no_games_message(html):
            time.sleep(cfg.delay_seconds)
            continue
        games = parse_game_archive_html(html, y, m)
        games = sorted(
            games,
            key=lambda g: g.game_date or date.min,
            reverse=True,
        )
        for g in games:
            if got >= max_games:
                break
            if ranked_only and g.game_type.strip() != "Ranked":
                continue
            if g.game_date and (g.game_date < start or g.game_date > end):
                continue
            opp = _opponent_name(g.white, g.black, name)
            if _is_blocked_opponent(opp):
                continue
            setup = (g.setup or "").lower()
            if setup and ("19" not in setup) and (
                "13" in setup or "9" in setup or "×" in setup or "x" in setup
            ):
                continue
            dest = _target_path(cfg.output_dir, name, g)
            if dest.exists() and dest.stat().st_size > 0:
                try:
                    text = dest.read_text(errors="replace")
                    if sgf_has_gtp_engine(text):
                        _remember_gtp_bots(text)
                        dest.unlink(missing_ok=True)
                        continue
                except OSError:
                    pass
                got += 1
                continue
            if _download_sgf(g.sgf_url, dest, cfg):
                try:
                    text = dest.read_text(errors="replace")
                    if sgf_has_gtp_engine(text):
                        _remember_gtp_bots(text)
                        dest.unlink(missing_ok=True)
                        continue
                except OSError:
                    pass
                got += 1
            time.sleep(cfg.delay_seconds)
        time.sleep(cfg.delay_seconds)
    return got


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seeds", type=Path, default=Path("seeds.json"))
    ap.add_argument("--output-dir", type=Path, default=Path("sgfs"))
    ap.add_argument(
        "--state-dir",
        type=Path,
        default=None,
        help="Where to write fetch_summary.json / learned_gtp_bots.json (default: parent of output-dir)",
    )
    ap.add_argument("--max-per-player", type=int, default=5)
    ap.add_argument("--max-total", type=int, default=1500)
    ap.add_argument("--months", type=int, default=18)
    ap.add_argument("--delay", type=float, default=0.35)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    state_dir = Path(args.state_dir) if args.state_dir else Path(args.output_dir).parent
    state_dir.mkdir(parents=True, exist_ok=True)
    learned_path = state_dir / "learned_gtp_bots.json"
    if learned_path.is_file():
        try:
            for n in json.loads(learned_path.read_text()):
                if isinstance(n, str) and n.strip():
                    _learned_bot_names.add(n.strip().casefold())
            log.info(
                "loaded %d learned GTP bots from %s",
                len(_learned_bot_names),
                learned_path,
            )
        except Exception as e:
            log.warning("could not load %s: %s", learned_path, e)

    seeds = json.loads(Path(args.seeds).read_text())["seeds"]
    end = date.today()
    start = end - timedelta(days=30 * args.months)
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    cfg = AppConfig(
        output_dir=out,
        delay_seconds=args.delay,
        download_concurrency=1,
        request_timeout=60.0,
        max_retries=3,
        users=[],
    )

    def seed_count(name: str) -> int:
        user_dir = out / name
        if not user_dir.is_dir():
            return 0
        return sum(1 for p in user_dir.glob("*.sgf") if p.stat().st_size > 0)

    def disk_total() -> int:
        return sum(1 for p in out.rglob("*.sgf") if p.stat().st_size > 0)

    by_rank: dict[str, list] = {}
    for s in seeds:
        by_rank.setdefault(s["standard_rank"], []).append(s)
    for rank in by_rank:
        by_rank[rank].sort(key=lambda s: seed_count(s["name"]))

    order: list[dict] = []
    max_fill = args.max_per_player
    for fill_level in range(max_fill):
        progress = True
        while progress:
            progress = False
            for rank in list(by_rank.keys()):
                bucket = by_rank[rank]
                for i, s in enumerate(bucket):
                    if seed_count(s["name"]) == fill_level:
                        order.append(bucket.pop(i))
                        progress = True
                        break
                if not bucket:
                    del by_rank[rank]

    for rank, bucket in list(by_rank.items()):
        order.extend(bucket)

    start_total = disk_total()
    newly = 0
    per_rank: dict[str, int] = {}
    for s in order:
        if disk_total() >= args.max_total:
            break
        before = seed_count(s["name"])
        if before >= args.max_per_player:
            continue
        after = fetch_user(s["name"], cfg, start, end, args.max_per_player, ranked_only=True)
        gained = max(0, after - before)
        newly += gained
        per_rank[s["standard_rank"]] = per_rank.get(s["standard_rank"], 0) + gained
        log.info(
            "seed=%s rank=%s before=%d after=%d gained=%d disk=%d",
            s["name"],
            s["standard_rank"],
            before,
            after,
            gained,
            disk_total(),
        )

    learned_path.write_text(
        json.dumps(sorted(_learned_bot_names), indent=2) + "\n", encoding="utf-8"
    )
    summary = {
        "start_total": start_total,
        "end_total": disk_total(),
        "newly_downloaded": newly,
        "per_rank_gained": per_rank,
        "output_dir": str(out),
        "start": start.isoformat(),
        "end": end.isoformat(),
        "max_total": args.max_total,
        "max_per_player": args.max_per_player,
        "learned_gtp_bots": len(_learned_bot_names),
    }
    (state_dir / "fetch_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
