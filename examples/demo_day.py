#!/usr/bin/env python3
"""Run one fictional day across the example vault."""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if SRC.is_dir() and str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from fleet_brain.demo import run_day
from fleet_brain.errors import FleetError, MissingAPIKey


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay or run one fleet-brain day.")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Rehearse the tool loop without calling Grok.",
    )
    parser.add_argument(
        "--vault",
        type=Path,
        help="Change this vault in place. Default: a temp copy of examples/vault.",
    )
    args = parser.parse_args(argv)
    if args.vault is not None:
        vault = args.vault
    else:
        dest = Path(tempfile.mkdtemp(prefix="fleet-demo-"))
        shutil.copytree(ROOT / "examples" / "vault", dest, dirs_exist_ok=True)
        vault = dest
        print(f"working copy: {vault}")
    print(run_day(vault, offline=args.offline), end="")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except MissingAPIKey as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    except FleetError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
