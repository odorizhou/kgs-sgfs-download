from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from kgs_download.config import load_config
from kgs_download.runner import run


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Bulk-download SGF files from KGS game archives (gokgs.com).",
    )
    p.add_argument(
        "config",
        type=Path,
        help="Path to YAML config file (see config.example.yaml)",
    )
    p.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Debug logging",
    )
    args = p.parse_args(argv)

    root = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=root, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.DEBUG if args.verbose else logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.DEBUG if args.verbose else logging.WARNING)

    cfg = load_config(args.config)
    return run(cfg)


if __name__ == "__main__":
    sys.exit(main())
