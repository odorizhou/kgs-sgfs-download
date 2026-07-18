#!/usr/bin/env python3
"""Expand KGS seed set from PB/PW in downloaded SGFs into thin ranks.

Requires ``humanSL-training`` on PYTHONPATH (or ``--humansl-root`` / ``HUMANSL_TRAINING_ROOT``).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO))

PB_RE = re.compile(r"PB\[([^\]]+)\]")
PW_RE = re.compile(r"PW\[([^\]]+)\]")
BR_RE = re.compile(r"BR\[([^\]]+)\]")
WR_RE = re.compile(r"WR\[([^\]]+)\]")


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


def parse_players(sgf_text: str) -> list[tuple[str, str]]:
    pb = PB_RE.search(sgf_text)
    pw = PW_RE.search(sgf_text)
    br = BR_RE.search(sgf_text)
    wr = WR_RE.search(sgf_text)
    out: list[tuple[str, str]] = []
    if pb:
        out.append((pb.group(1).strip(), br.group(1).strip() if br else ""))
    if pw:
        out.append((pw.group(1).strip(), wr.group(1).strip() if wr else ""))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seeds", type=Path, default=Path("seeds.json"))
    ap.add_argument("--sgf-root", type=Path, default=Path("sgfs"))
    ap.add_argument("--per-rank", type=int, default=15)
    ap.add_argument("--out", type=Path, default=Path("seeds_expanded.json"))
    ap.add_argument("--humansl-root", type=Path, default=None)
    args = ap.parse_args()
    _ensure_humansl(args.humansl_root)

    from kgs_download.bot_filter import is_probably_kgs_bot
    from sampling.player_ranks import resolve_player

    base = json.loads(Path(args.seeds).read_text())
    seeds = list(base["seeds"])
    have = {s["name"].lower() for s in seeds}
    hist = Counter(s["standard_rank"] for s in seeds)

    candidates: dict[str, list[dict]] = defaultdict(list)
    root = Path(args.sgf_root)
    for sgf in root.rglob("*.sgf"):
        try:
            text = sgf.read_text(encoding="utf-8", errors="replace")[:4000]
        except OSError:
            continue
        for name, raw in parse_players(text):
            if not name or is_probably_kgs_bot(name):
                continue
            if name.lower() in have:
                continue
            if not raw:
                continue
            std, conf = resolve_player(name, raw, "kgs")
            if conf == "bot" or std in ("?", "pro"):
                continue
            candidates[std].append(
                {"name": name, "raw_rank": raw, "standard_rank": std}
            )

    added = 0
    for rank, need in sorted(
        ((r, args.per_rank - hist[r]) for r in set(hist) | set(candidates)),
        key=lambda x: -x[1],
    ):
        if need <= 0:
            continue
        pool = candidates.get(rank, [])
        seen_local: set[str] = set()
        uniq = []
        for p in pool:
            k = p["name"].lower()
            if k in have or k in seen_local:
                continue
            seen_local.add(k)
            uniq.append(p)
        take = uniq[:need]
        for p in take:
            seeds.append(p)
            have.add(p["name"].lower())
            hist[rank] += 1
            added += 1

    out = {
        **{k: v for k, v in base.items() if k != "seeds"},
        "n_seeds": len(seeds),
        "n_added_from_opponents": added,
        "histogram": dict(sorted(hist.items())),
        "seeds": seeds,
    }
    Path(args.out).write_text(json.dumps(out, indent=2) + "\n")
    print(f"Wrote {args.out}: seeds={len(seeds)} added={added}")
    print("histogram:", dict(sorted(hist.items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
