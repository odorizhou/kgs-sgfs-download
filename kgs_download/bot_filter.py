"""Heuristics to skip likely KGS bot / engine accounts when building batch lists.

KGS often names server-side or engine accounts with a trailing ``Bot`` / ``bot`` or
patterns like ``ayabot001``, ``WeakBot50k``. This is intentionally conservative:
we avoid matching unrelated names such as ``Botanical`` (contains ``bot`` but is
not a ``*bot`` account).
"""

from __future__ import annotations

import re
from pathlib import Path

# Obvious bots that do not match the generic rules below (case-insensitive).
_KNOWN_BOTS: frozenset[str] = frozenset(
    s.lower()
    for s in (
        "TANABOTA2",
        "gomancer",
        # HumanSL Kgs-bot fleet
        "Bottler",
        "RepulseBay",
        "WIP",
        "Lantau",
        "ThePeak",
        "TwinPeak",
        "OXOX",
        "BelAir",
        "BentoBox",
        "Handyman",
        "HandyDandy",
        "BenNavis",
        "BetaOne",
        "BetaTwo",
        "DDOS",
        "Landmark",
        "GH200",
        "GH201",
        "GH202",
        "GH203",
        "GH204",
        "GH205",
        "GH206",
        "GH207",
    )
)

# Suffix pattern: ...bot50k, ...bot001, ...bot9x9, etc.
_BOT_SUFFIX_RE = re.compile(r"(?i)bot(\d+k|\d+x\d+|9x9|\d+)$")
_JBXKATA_RE = re.compile(r"(?i)^jbxkata")
_GOMANCER_RE = re.compile(r"(?i)^gomancer")
# KGS attaches engine banners in root C[] comments, e.g.
#   C[swisskat1 [9d\]: GTP Engine for swisskat1 (white): KataGo version ...]
_GTP_ENGINE_RE = re.compile(r"GTP Engine\b", re.IGNORECASE)
_GTP_ENGINE_FOR_RE = re.compile(
    r"GTP Engine for\s+(\S+)\s*\(", re.IGNORECASE
)


def load_extra_blocklist(path: Path | None) -> frozenset[str]:
    if path is None or not path.is_file():
        return frozenset()
    out: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.add(line.lower())
    return frozenset(out)


def sgf_has_gtp_engine(sgf_text: str) -> bool:
    """True if SGF root comments advertise a GTP engine (bot client)."""
    return bool(_GTP_ENGINE_RE.search(sgf_text))


def gtp_engine_players(sgf_text: str) -> list[str]:
    """Player names declared in ``GTP Engine for NAME (color):`` comments."""
    return _GTP_ENGINE_FOR_RE.findall(sgf_text)


def is_probably_kgs_bot(
    name: str,
    *,
    extra_blocklist: frozenset[str] | None = None,
) -> bool:
    n = name.strip()
    if not n:
        return False
    low = n.lower()
    if extra_blocklist and (n in extra_blocklist or low in extra_blocklist):
        return True
    if low in _KNOWN_BOTS:
        return True
    if low.startswith("gnugo"):
        return True
    if _JBXKATA_RE.match(n) or _GOMANCER_RE.match(n):
        return True
    if low.endswith("bot"):
        return True
    if _BOT_SUFFIX_RE.search(n):
        return True
    return False


def filter_out_bots(
    names: list[str],
    *,
    extra_blocklist: frozenset[str] | None = None,
) -> tuple[list[str], list[str]]:
    """Return (humans, bots) with stable relative order within each list."""
    humans: list[str] = []
    bots: list[str] = []
    for n in names:
        if is_probably_kgs_bot(n, extra_blocklist=extra_blocklist):
            bots.append(n)
        else:
            humans.append(n)
    return humans, bots
