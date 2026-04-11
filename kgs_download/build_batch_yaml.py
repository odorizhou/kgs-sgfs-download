"""Build a kgs-download batch YAML from a harvested username list + shared date range."""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from kgs_download.bot_filter import filter_out_bots, load_extra_blocklist


def _parse_date(s: str) -> date:
    s = s.strip()
    parts = s.split("-")
    if len(parts) != 3:
        raise ValueError(f"Expected YYYY-MM-DD, got {s!r}")
    y, m, d = int(parts[0]), int(parts[1]), int(parts[2])
    return date(y, m, d)


def _load_usernames(path: Path) -> list[str]:
    names: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        names.append(line)
    return sorted(set(names), key=str.lower)


def build_document(
    names: list[str],
    *,
    start: date,
    end: date,
    output_dir: str,
    old_accounts: bool,
    ranked_only: bool,
    delay_seconds: float,
    download_concurrency: int,
    request_timeout: float,
    max_retries: int,
) -> dict[str, Any]:
    users: list[dict[str, Any]] = []
    for n in names:
        users.append(
            {
                "name": n,
                "start": start.isoformat(),
                "end": end.isoformat(),
                "old_accounts": old_accounts,
                "ranked_only": ranked_only,
            }
        )
    return {
        "output_dir": output_dir,
        "delay_seconds": delay_seconds,
        "download_concurrency": download_concurrency,
        "request_timeout": request_timeout,
        "max_retries": max_retries,
        "users": users,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Emit kgs-download YAML from a text file of KGS usernames (one per line).",
    )
    p.add_argument(
        "users_file",
        type=Path,
        help="Text file: one username per line (e.g. from kgs-harvest-users)",
    )
    p.add_argument(
        "--start",
        required=True,
        help="Start date (inclusive), YYYY-MM-DD",
    )
    p.add_argument(
        "--end",
        required=True,
        help="End date (inclusive), YYYY-MM-DD",
    )
    p.add_argument(
        "--output-dir",
        default="output",
        help="output_dir field in YAML (default: output)",
    )
    p.add_argument(
        "--out",
        "-o",
        type=Path,
        default=None,
        help="Write YAML to this file (default: stdout)",
    )
    p.add_argument(
        "--old-accounts",
        action="store_true",
        help="Set old_accounts: true for every user",
    )
    p.add_argument(
        "--include-free",
        action="store_true",
        help="Set ranked_only: false for every user (default: ranked games only)",
    )
    p.add_argument("--delay-seconds", type=float, default=1.0)
    p.add_argument("--download-concurrency", type=int, default=1)
    p.add_argument("--request-timeout", type=float, default=60.0)
    p.add_argument("--max-retries", type=int, default=3)
    p.add_argument(
        "--exclude-bots",
        action="store_true",
        help="Skip usernames that look like KGS bots (see kgs_download.bot_filter)",
    )
    p.add_argument(
        "--extra-bot-blocklist",
        type=Path,
        default=None,
        help="Optional text file: one extra username per line to skip (with --exclude-bots)",
    )
    p.add_argument(
        "--write-filtered-users",
        type=Path,
        default=None,
        help="With --exclude-bots: write kept usernames (one per line) to this file",
    )
    args = p.parse_args(argv)

    if not args.users_file.is_file():
        print(f"Not a file: {args.users_file}", file=sys.stderr)
        return 1

    start = _parse_date(args.start)
    end = _parse_date(args.end)
    if end < start:
        print("end must be >= start", file=sys.stderr)
        return 1

    names = _load_usernames(args.users_file)
    if not names:
        print("No usernames in file", file=sys.stderr)
        return 1

    extra_bots = load_extra_blocklist(args.extra_bot_blocklist)
    if args.exclude_bots:
        humans, bots = filter_out_bots(names, extra_blocklist=extra_bots)
        print(
            f"exclude-bots: skipped {len(bots)} (bots), keeping {len(humans)} users",
            file=sys.stderr,
        )
        names = humans
        if not names:
            print("No usernames left after bot filter", file=sys.stderr)
            return 1
        if args.write_filtered_users:
            args.write_filtered_users.parent.mkdir(parents=True, exist_ok=True)
            args.write_filtered_users.write_text(
                "\n".join(names) + "\n", encoding="utf-8"
            )

    ranked_only = not args.include_free
    doc = build_document(
        names,
        start=start,
        end=end,
        output_dir=args.output_dir,
        old_accounts=bool(args.old_accounts),
        ranked_only=ranked_only,
        delay_seconds=args.delay_seconds,
        download_concurrency=args.download_concurrency,
        request_timeout=args.request_timeout,
        max_retries=args.max_retries,
    )
    text = yaml.safe_dump(
        doc,
        default_flow_style=False,
        allow_unicode=True,
        sort_keys=False,
    )
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
