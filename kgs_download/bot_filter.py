"""Heuristics to skip likely KGS bot / engine accounts when building batch lists.

KGS often names server-side or engine accounts with a trailing ``Bot`` / ``bot`` or
patterns like ``ayabot001``, ``WeakBot50k``. This is intentionally conservative:
we avoid matching unrelated names such as ``Botanical`` (contains ``bot`` but is
not a ``*bot`` account).
"""

from __future__ import annotations

import re
from pathlib import Path

# Obvious bots that do not match the generic rules below.
_KNOWN_BOTS: frozenset[str] = frozenset(
    {
        "TANABOTA2",
    }
)

# Suffix pattern: ...bot50k, ...bot001, ...bot9x9, etc.
_BOT_SUFFIX_RE = re.compile(r"(?i)bot(\d+k|\d+x\d+|9x9|\d+)$")


def load_extra_blocklist(path: Path | None) -> frozenset[str]:
    if path is None or not path.is_file():
        return frozenset()
    out: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.add(line)
    return frozenset(out)


def is_probably_kgs_bot(
    name: str,
    *,
    extra_blocklist: frozenset[str] | None = None,
) -> bool:
    n = name.strip()
    if not n:
        return False
    if extra_blocklist and n in extra_blocklist:
        return True
    if n in _KNOWN_BOTS:
        return True
    low = n.lower()
    if low.startswith("gnugo"):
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
