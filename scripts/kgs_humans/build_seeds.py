#!/usr/bin/env python3
"""Build ~15-per-rank KGS human seed list from archive rank CSV.

Requires ``humanSL-training`` on PYTHONPATH (or ``--humansl-root`` / ``HUMANSL_TRAINING_ROOT``)
for ``sampling.player_ranks.resolve_player``.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
from collections import defaultdict
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO))


def _ensure_humansl(humansl_root: Path | None) -> None:
    root = humansl_root
    if root is None:
        env = os.environ.get("HUMANSL_TRAINING_ROOT", "").strip()
        root = Path(env) if env else _REPO.parent / "humanSL-training"
    root = root.resolve()
    if not (root / "sampling").is_dir():
        raise SystemExit(
            f"humanSL-training not found at {root}; set --humansl-root or HUMANSL_TRAINING_ROOT"
        )
    sys.path.insert(0, str(root))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--rank-csv",
        type=Path,
        default=_REPO / "data" / "kgs_rank_distribution_2024.csv",
    )
    ap.add_argument("--per-rank", type=int, default=15)
    ap.add_argument("--rng-seed", type=int, default=42)
    ap.add_argument(
        "--out",
        type=Path,
        default=Path("seeds.json"),
        help="Output seeds JSON (default: ./seeds.json)",
    )
    ap.add_argument("--humansl-root", type=Path, default=None)
    ap.add_argument(
        "--blocklist",
        type=Path,
        default=None,
        help="Optional extra bot name blocklist (one per line)",
    )
    args = ap.parse_args()
    _ensure_humansl(args.humansl_root)

    from kgs_download.bot_filter import is_probably_kgs_bot, load_extra_blocklist
    from sampling.player_ranks import resolve_player

    preferred = [f"{d}d" for d in range(13, 0, -1)] + [f"{k}k" for k in range(1, 21)]
    extra = load_extra_blocklist(args.blocklist) if args.blocklist else frozenset()

    by_rank: dict[str, list[dict]] = defaultdict(list)
    seen: set[str] = set()
    with Path(args.rank_csv).open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            name = (row.get("username") or "").strip()
            raw = (row.get("rank") or "").strip()
            if not name or not raw or raw.lower() in ("unknown", "?"):
                continue
            if is_probably_kgs_bot(name, extra_blocklist=extra):
                continue
            key = name.lower()
            if key in seen:
                continue
            std, conf = resolve_player(name, raw, "kgs")
            if conf == "bot" or std in ("?", "pro"):
                continue
            seen.add(key)
            by_rank[std].append(
                {"name": name, "raw_rank": raw, "standard_rank": std}
            )

    rng = random.Random(args.rng_seed)
    seeds: list[dict] = []
    shortfalls: dict[str, int] = {}
    considered: set[str] = set()
    for rank in preferred + sorted(set(by_rank) - set(preferred)):
        if rank in considered:
            continue
        considered.add(rank)
        pool = list(by_rank.get(rank, []))
        if not pool:
            continue
        rng.shuffle(pool)
        take = min(args.per_rank, len(pool))
        seeds.extend(pool[:take])
        if take < args.per_rank:
            shortfalls[rank] = take

    hist: dict[str, int] = defaultdict(int)
    for s in seeds:
        hist[s["standard_rank"]] += 1

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "per_rank_target": args.per_rank,
        "rng_seed": args.rng_seed,
        "rank_csv": str(args.rank_csv),
        "n_seeds": len(seeds),
        "n_ranks": len(hist),
        "shortfalls": shortfalls,
        "histogram": dict(sorted(hist.items())),
        "seeds": seeds,
    }
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out}: {len(seeds)} seeds across {len(hist)} ranks")
    print("histogram:", dict(sorted(hist.items())))
    if shortfalls:
        print("shortfalls:", shortfalls)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
