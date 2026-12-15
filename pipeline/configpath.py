"""Where the pipeline reads its authored configs (stdlib only).

Every stage reads config/<name>. Setting BAH_CONFIG_DIR to a folder makes each file
that folder holds replace the config/ file of the same name; files it lacks still come
from config/. Two uses:

  * the tests pin the 2026 profiles and housing standards (tests/fixtures/config_2026/),
    so their worked numbers hold after `make set-year` rolls config/ to a later year;
  * a build of an earlier year with today's code (the 2026 baseline the change page
    restates) runs with that year's two files in such a folder.

The Makefile passes CONFIG_DIR through as BAH_CONFIG_DIR.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DIR = ROOT / "config"


def overlay_dir() -> Path | None:
    value = os.environ.get("BAH_CONFIG_DIR")
    return Path(value).resolve() if value else None


def config_file(name: str) -> Path:
    """config/<name>, or BAH_CONFIG_DIR/<name> when that folder holds it."""
    over = overlay_dir()
    if over is not None and (over / name).is_file():
        return over / name
    return DEFAULT_DIR / name


def config_files(pattern: str = "*.json") -> list[Path]:
    """Every config file matching pattern, after the overlay, sorted by name."""
    names = {p.name for p in DEFAULT_DIR.glob(pattern)}
    over = overlay_dir()
    if over is not None:
        names |= {p.name for p in over.glob(pattern)}
    return [config_file(n) for n in sorted(names)]


if __name__ == "__main__":
    # `python pipeline/configpath.py bah_year`: the Makefile's default YEAR, so `make` builds
    # whatever year config/ (or the overlay) is set to.
    import json
    import sys

    key = sys.argv[1] if len(sys.argv) > 1 else "bah_year"
    print(json.loads(config_file("profiles.json").read_text(encoding="utf-8"))[key])
