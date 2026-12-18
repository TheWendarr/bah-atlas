#!/usr/bin/env python3
"""
build_change.py  (B31 + B36 + restated baseline + the year before's delivery -> B38, B39)

Plan P4 (decisions P4-D1 A, P4-D2 B, option C, 10 and 17 Dec 2026). The year-over-year
change files (data contract section 5d):

  B38 change_<year>.json     per current area, how it matches the year before and the
                             baseline's six home-type costs to rent and to buy; the year
                             before's BAH for every one of its areas, its cost shares and
                             its DoD standards; and the areas that no longer exist
  B39 zipchange_<year>.json  per current ZIP code (B36's list), the area it belonged to the
                             year before and, for a real-MHA ZIP, the baseline's costs

The baseline is the year before restated (P4-D1 A). BAH and the cost share are the year
before's, from its delivery (B31 and B32 in delivery/<year-1>/, checked against its
SHA256SUMS). Costs come from the same download as the current build with the window moved
back twelve months, on the current year's geography, so the two years differ only where
the market or DoD's rates moved: the same B5 rent shares, the same SAFMR bedroom ratios and
the same tax and insurance inputs (`make base-benchmarks`). The current side is never
copied: the browser takes it from B31 and B36, and contract.change_view and
contract.zip_change_view compute the change (ICD 5d.4).

    python pipeline/handoff/build_change.py --year 2027 \\
        --grid data/processed/handoff/grid_2027.json \\
        --zipgrid data/processed/handoff/zipgrid_2027.json \\
        --base-grid data/interim/base_2027/grid_base.json \\
        --base-zipgrid data/interim/base_2027/zipgrid_base.json \\
        --base-bench data/interim/base_2027/benchmarks \\
        --bench data/interim/benchmarks_2027 \\
        --crosswalk data/interim/bah_2027/zip_mha.csv \\
        --base-delivery delivery/2026 \\
        --build-manifest data/processed/handoff/build_manifest_2027.json \\
        --out-dir data/processed/handoff

County Cost Groups are regrouped every year (2027: 16,943 ZIPs changed group), so a CCG
code does not name the same place twice: a current CCG gets `match: regrouped` and nothing
else, and a ZIP now in a CCG carries only its base_area, so the browser can show its BAH
change from its old group (or area) to its new group (option C). Stdlib only.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

import contract as c

TOOL = "build_change"
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pipeline" / "benchmarks"))
import mha_agg  # noqa: E402

# The stage manifests whose window must agree within each run (B29, B30 and B34 record it).
WINDOW_MANIFESTS = ("mha_rent_by_type_manifest.json", "mha_ownership_by_type_manifest.json",
                    "zip_ownership_by_type_manifest.json")


def run_window(bench: Path, label: str) -> str:
    windows = {name: c.read_json(bench / name, TOOL).get("window_months") for name in WINDOW_MANIFESTS}
    found = set(windows.values())
    if len(found) != 1 or None in found:
        c.die(TOOL, f"{label} stages disagree on the window: {windows}")
    return found.pop()


def checked_base_delivery(folder: Path, year: int) -> dict[str, dict]:
    """The year before's B21, B31 and B32, each checked against its SHA256SUMS, and its build id."""
    sums_path = folder / "SHA256SUMS"
    if not sums_path.exists():
        c.die(TOOL, f"{sums_path} not found: the year before's delivery is needed for the baseline")
    sums = {}
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            sha, name = line.split(maxsplit=1)
            sums[name.lstrip("*")] = sha
    names = c.file_names(year)
    out = {}
    for node in ("B21", "B22", "B31", "B32"):
        path = folder / names[node]
        if names[node] not in sums:
            c.die(TOOL, f"{names[node]} is not in {sums_path}")
        if c.sha256(path) != sums[names[node]]:
            c.die(TOOL, f"{path} does not match {sums_path}")
        out[node] = path
    build_id = c.sha256(out["B22"])
    docs = {node: c.read_json(out[node], TOOL) for node in ("B21", "B31", "B32")}
    for node, doc in docs.items():
        if doc.get("build_id") != build_id:
            c.die(TOOL, f"{out[node].name}: build_id {doc.get('build_id')} is not the hash of {names['B22']}")
    return {"build_id": build_id, **docs}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--grid", type=Path, required=True, help="current B31")
    ap.add_argument("--zipgrid", type=Path, required=True, help="current B36")
    ap.add_argument("--base-grid", type=Path, required=True, help="build_grid.py on the restated costs")
    ap.add_argument("--base-zipgrid", type=Path, required=True, help="build_zip_grid.py on the restated costs")
    ap.add_argument("--base-bench", type=Path, required=True, help="`make base-benchmarks` output folder")
    ap.add_argument("--bench", type=Path, required=True, help="the current build's benchmarks folder")
    ap.add_argument("--crosswalk", type=Path, required=True, help="current B1 zip_mha.csv")
    ap.add_argument("--base-delivery", type=Path, required=True, help="delivery/<year-1>/")
    ap.add_argument("--build-manifest", type=Path, required=True, help="B22, whose hash is the build_id")
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()

    y, by = args.year, args.year - 1
    if y < c.FIRST_CHANGE_YEAR:
        c.die(TOOL, f"{y} has no year before it to compare against (first: {c.FIRST_CHANGE_YEAR})")
    if not args.build_manifest.exists():
        c.die(TOOL, f"B22 not found: {args.build_manifest}")

    # Windows: the baseline is exactly the current window moved back twelve months (P4-D1 A).
    cur_window, base_window = run_window(args.bench, "current"), run_window(args.base_bench, "baseline")
    if mha_agg.shift_window(cur_window, -12) != base_window:
        c.die(TOOL, f"baseline window {base_window} is not the current {cur_window} moved back twelve months")

    grid, zipgrid = c.read_json(args.grid, TOOL), c.read_json(args.zipgrid, TOOL)
    bgrid, bzip = c.read_json(args.base_grid, TOOL), c.read_json(args.base_zipgrid, TOOL)
    before = checked_base_delivery(args.base_delivery, by)
    g26, z26, ui26 = before["B31"], before["B32"], before["B21"]

    problems: list[str] = []
    for key in ("ranks", "dependents", "home_types", "modes"):
        if g26.get(key) != grid.get(key):
            problems.append(f"{key} differ between {by} and {y}: {g26.get(key)} vs {grid.get(key)}")
    if set(bgrid["areas"]) != set(grid["areas"]):
        problems.append("the restated grid's areas differ from B31's (both must be the current geography)")
    if set(bzip["zips"]) != set(zipgrid["zips"]):
        problems.append("the restated ZIP grid's ZIPs differ from B36's")
    c.fail_if(problems, TOOL)

    # The current B1 crosswalk (every ZIP, every class) and the year before's (from its B32).
    cur_zips: dict[str, set[str]] = {}
    cur_area_of: dict[str, str] = {}
    for r in c.read_csv(args.crosswalk, {"zip", "mha"}, TOOL):
        z, code = r["zip"].strip().zfill(5), r["mha"].strip().upper()
        cur_zips.setdefault(code, set()).add(z)
        cur_area_of[z] = code
    base_zips = {code: set(zs) for code, zs in z26["areas"].items()}
    base_area_of = {z: code for code, zs in base_zips.items() for z in zs}

    areas: dict[str, dict] = {}
    matches: Counter = Counter()
    for code, a in sorted(grid["areas"].items()):
        cls = a["class"]
        if cls == "ccg":
            entry = {"match": "regrouped"}
        elif cls == "unknown":
            entry = {"match": "no_rate"}
        elif g26["areas"].get(code, {}).get("class") != "mha":
            entry = {"match": "new"}
        else:
            zin = len(cur_zips.get(code, set()) - base_zips.get(code, set()))
            zout = len(base_zips.get(code, set()) - cur_zips.get(code, set()))
            b = bgrid["areas"][code]
            if b["class"] != "mha":
                problems.append(f"{code}: an MHA in B31 but {b['class']} in the restated grid")
                continue
            entry = {"match": "same" if zin == zout == 0 else "boundary_changed", "zips_in": zin, "zips_out": zout,
                     "rent": b["rent"], "buy": b["buy"]}
        matches[entry["match"]] += 1
        areas[code] = entry

    retired = []
    for code, a in sorted(g26["areas"].items()):
        if a["class"] != "mha" or code in grid["areas"] and grid["areas"][code]["class"] == "mha":
            continue
        to = Counter(cur_area_of.get(z) for z in base_zips.get(code, set()))
        gone = to.pop(None, 0)
        name = ui26.get("areas", {}).get(code, {})
        retired.append({"code": code, "name": name.get("display_name") or name.get("name") or code,
                        "zips_to": dict(sorted(to.items())), "zips_gone": gone})
    c.fail_if(problems, TOOL)

    change = {
        **c.header(args.build_manifest, y),
        "base": {"bah_year": by, "build_id": before["build_id"], "window": base_window},
        "current": {"window": cur_window},
        "base_cost_share_monthly": g26["cost_share_monthly"],
        "base_standards": g26["standards"],
        "base_bah": {code: a["bah"] for code, a in sorted(g26["areas"].items())},
        "areas": areas,
        "retired": retired,
    }

    zips: dict[str, dict] = {}
    kinds: Counter = Counter()
    for z, cur in sorted(zipgrid["zips"].items()):
        base_code = base_area_of.get(z)
        if base_code is not None and base_code not in change["base_bah"]:
            problems.append(f"ZIP {z}: its {by} area {base_code} is not in the {by} grid")
            continue
        entry: dict = {"base_area": base_code}
        if "rent" in cur:                      # a real-MHA ZIP now: the restated costs
            b = bzip["zips"][z]
            if b.get("area") != cur["area"] or "rent" not in b:
                problems.append(f"ZIP {z}: the restated ZIP grid has {b.get('area')}, B36 has {cur['area']}")
                continue
            entry.update({"rent": b["rent"], "buy": b["buy"]})
        kinds["new" if base_code is None else "moved" if base_code != cur["area"] else "stayed"] += 1
        zips[z] = entry
    c.fail_if(problems, TOOL)

    zipchange = {
        **c.header(args.build_manifest, y),
        "base": change["base"],
        "current": change["current"],
        "caveat_sets": bzip["caveat_sets"],
        "zips": zips,
    }
    names = c.file_names(y)
    out_change, out_zip = args.out_dir / names["B38"], args.out_dir / names["B39"]
    c.write_json(out_change, change)
    c.write_json(out_zip, zipchange)

    print(f"B38 change: {len(areas)} areas against {by} ({dict(sorted(matches.items()))}), "
          f"{len(retired)} retired; windows {base_window} -> {cur_window}")
    print(f"  {out_change.stat().st_size / 1024:.0f} KB -> {out_change}")
    print(f"B39 ZIP change: {len(zips):,} ZIPs ({kinds['stayed']:,} in the same area, {kinds['moved']:,} moved, "
          f"{kinds['new']:,} new)")
    print(f"  {out_zip.stat().st_size / 1e6:.1f} MB -> {out_zip}")


if __name__ == "__main__":
    main()
