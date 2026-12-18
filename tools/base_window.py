#!/usr/bin/env python3
"""
base_window.py  (plan P4-D1 A: the year-over-year baseline's benchmark window)

Prints the current benchmark window (config/profiles.json, `make set-year`) moved back
twelve months: the window of the restated baseline that `make base-benchmarks` runs.

    python tools/base_window.py          # e.g. 2024-12:2025-11 when the config says 2025-12:2026-11

Stdlib only.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "pipeline" / "benchmarks"))
from configpath import config_file  # noqa: E402
import mha_agg  # noqa: E402


def main() -> None:
    try:
        print(mha_agg.shift_window(mha_agg.default_window(config_file("profiles.json")), -12))
    except ValueError as e:
        sys.exit(f"base_window: {e}")


if __name__ == "__main__":
    main()
