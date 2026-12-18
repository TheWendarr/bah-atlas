#!/usr/bin/env python3
"""
validate_handoff.py  (data contract section 11, checks 3-8)

Checks the delivered files against the contract and against the pipeline tables
they were built from, independently of the builders:

  3  every JSON file has its required fields, types and closed-list values;
     ratios have at most 4 decimals (p-values 5), dollars are whole (B31 benchmark
     costs: cents)
  4  the area codes in B7 (the B6 and B28 polygons it was tiled from) match the
     codes in B20, apart from codes with no polygon, which B28 lists; B31 and B32
     hold exactly the B20 codes; B36 holds exactly the ZIPs B35 tiled
  5  every non-null B20 value equals its source row (B4, B12-B15) after rounding,
     every B31 value its source (B4, A14, B29, B30), every B32 pair B1, every B36
     value its source (B1, B33, B34; a County Cost Group ZIP holds only its area and
     has no source row, ICD 1.4.0), and the B21 findings the B17-B19 manifests
  6  every status code and caveat id in B20, B27, B31 and B36 has an entry in B21
  7  B20, B21, B27, B31, B32 and B36 carry one build_id, equal to the SHA-256 of B22
  8  SHA256SUMS matches the nine delivered files (skipped with --no-sums)

    python pipeline/handoff/validate_handoff.py --year 2026 --handoff data/processed/handoff

Exit status 1 on any failure. Stdlib only.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import contract as c

TOOL = "validate_handoff"
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pipeline"))
from configpath import config_file  # noqa: E402
sys.path.insert(0, str(ROOT / "pipeline" / "benchmarks"))
import home_types as ht  # noqa: E402


class Check:
    def __init__(self) -> None:
        self.failed: list[str] = []
        self.passed: dict[int, int] = {}

    def ok(self, n: int) -> None:
        self.passed[n] = self.passed.get(n, 0) + 1

    def fail(self, n: int, msg: str) -> None:
        self.failed.append(f"[{n}] {msg}")

    def expect(self, n: int, cond: bool, msg: str) -> None:
        self.ok(n) if cond else self.fail(n, msg)


def is_dollar(v: object) -> bool:
    return v is None or (isinstance(v, int) and not isinstance(v, bool))


def is_ratio(v: object, places: int = c.RATIO_PLACES) -> bool:
    return v is None or (isinstance(v, (int, float)) and not isinstance(v, bool) and c.decimals_of(v) <= places)


def check_header(ck: Check, name: str, doc: dict, year: int, build_id: str) -> None:
    ck.expect(3, str(doc.get("schema_version", "")).split(".")[0] == c.SCHEMA_VERSION.split(".")[0],
              f"{name}: schema_version {doc.get('schema_version')!r} is not major {c.SCHEMA_VERSION.split('.')[0]}")
    ck.expect(3, doc.get("bah_year") == year, f"{name}: bah_year {doc.get('bah_year')!r} is not {year}")
    ck.expect(7, doc.get("build_id") == build_id, f"{name}: build_id is not the SHA-256 of B22")


def check_payload(ck: Check, p: dict, sources: dict) -> tuple[set[str], set[str]]:
    statuses, caveats = set(), set()
    profiles = p.get("profiles") or []
    ck.expect(3, list(p.get("modes") or []) == list(c.MODES), f"B20: modes {p.get('modes')} are not {c.MODES}")
    codes = list(p.get("areas", {}))
    ck.expect(3, codes == sorted(codes), "B20: areas are not sorted by code")
    for code, a in p.get("areas", {}).items():
        where = f"B20 {code}"
        if not c.CODE.match(code) or a.get("class") not in c.CLASSES or not isinstance(a.get("cluster_scope"), bool):
            ck.fail(3, f"{where}: bad code, class or cluster_scope")
            continue
        for cv in a.get("caveats", []):
            caveats.add(cv)
            ck.expect(3, c.CAVEATS.get(cv) == "area", f"{where}: {cv!r} is not an area-level caveat")
        for prof in profiles:
            for mode in c.MODES:
                b = (a.get(prof) or {}).get(mode)
                w = f"{where} {prof} {mode}"
                if not isinstance(b, dict):
                    ck.fail(3, f"{w}: block missing")
                    continue
                st = b.get("status")
                statuses.add(st)
                if st not in c.STATUSES[mode]:
                    ck.fail(3, f"{w}: status {st!r} not in the contract")
                    continue
                want = ["status", *c.MODE_FIELDS[mode], "caveats"]
                ck.expect(3, list(b) == want, f"{w}: fields {list(b)} are not {want}")
                allowed = c.NON_NULL[st]
                for f in c.MODE_FIELDS[mode]:
                    v = b.get(f)
                    good = is_dollar(v) if f in c.DOLLAR_FIELDS else is_ratio(v)
                    ck.expect(3, good, f"{w}: {f} = {v!r} breaks the rounding rule")
                    if allowed != "all" and f not in allowed:
                        ck.expect(3, v is None, f"{w}: {f} must be null under status {st}")
                for cv in b.get("caveats", []):
                    caveats.add(cv)
                    ck.expect(3, c.CAVEATS.get(cv) == "row", f"{w}: {cv!r} is not a row-level caveat")
                check_source(ck, w, code, a["class"], prof, mode, b, sources)
    return statuses, caveats


def check_source(ck: Check, w: str, code: str, cls: str, prof: str, mode: str, b: dict, s: dict) -> None:
    """Check 5: every non-null value equals its source row after rounding."""
    if cls == "mha":
        row = s[mode].get((prof, code))
        if row is None:
            ck.fail(5, f"{w}: no source row in B12-B15")
            return
        ck.expect(5, row["status"] == b["status"], f"{w}: status {b['status']} != source {row['status']}")
        for f in c.MODE_FIELDS[mode]:
            if b[f] is None:
                continue
            src = c.dollars(row.get(f)) if f in c.DOLLAR_FIELDS else c.ratio(row.get(f))
            ck.expect(5, b[f] == src, f"{w}: {f} = {b[f]} but the source row rounds to {src}")
    elif b["bah_monthly"] is not None:
        p = s["profiles"][prof]
        src = c.dollars(s["bah"].get((code, p["pay_grade"].upper(), str(bool(p["has_dependents"])).lower())))
        ck.expect(5, b["bah_monthly"] == src, f"{w}: bah_monthly {b['bah_monthly']} != B4 {src}")


def check_ui(ck: Check, ui: dict) -> None:
    ck.expect(3, set(ui.get("statuses", {})) == set(c.ALL_STATUSES), "B21: statuses differ from the contract")
    ck.expect(3, set(ui.get("caveats", {})) == set(c.CAVEATS), "B21: caveats differ from the contract")
    for cid, cv in ui.get("caveats", {}).items():
        ck.expect(3, cv.get("level") == c.CAVEATS.get(cid) and cv.get("title") and cv.get("text"),
                  f"B21: caveat {cid} needs title, text and level {c.CAVEATS.get(cid)}")
    for key in ("profiles", "default_profile", "modes", "metrics", "default_metric", "no_data_color", "no_data_label",
                "clusters", "areas", "global_caveats", "windows", "sources", "geometry", "findings"):
        ck.expect(3, key in ui, f"B21: missing {key}")
    for mid, m in ui.get("metrics", {}).items():
        n = len(m.get("breaks") or [])
        ck.expect(3, len(m.get("colors") or []) == n + 1 == len(m.get("class_labels") or []),
                  f"B21: metric {mid} has {n} breaks but {len(m.get('colors') or [])} colours")
        ck.expect(3, len(m.get("ramp_labels") or []) == 3, f"B21: metric {mid} needs 3 ramp_labels")
        if mid in c.GRID_METRICS:
            off = m.get("off_standard") or {}
            ck.expect(3, all(off.get(k) is not None for k in c.OFF_STANDARD_KEYS)
                      and len(off.get("breaks") or []) + 1 == len(m.get("colors") or []) == len(off.get("class_labels") or [])
                      and len(off.get("ramp_labels") or []) == 3, f"B21: metric {mid} off_standard is incomplete")
    for code, a in ui.get("areas", {}).items():
        ck.expect(3, a.get("name") and a.get("display_name"), f"B21: area {code} needs name and display_name")
    ck.expect(3, ui.get("clusters", {}).get("out_of_scope_label"), "B21: clusters lacks out_of_scope_label")
    gui = ui.get("grid") or {}
    ck.expect(3, all((gui.get("titles") or {}).get(k) for k in c.GRID_TITLES), f"B21 grid: titles need {c.GRID_TITLES}")
    geos = gui.get("geographies") or []
    ck.expect(3, [g.get("id") for g in geos] == list(c.GEOGRAPHIES) and all(g.get("label") for g in geos)
              and gui.get("default_geography") in c.GEOGRAPHIES, f"B21 grid: geographies must be {c.GEOGRAPHIES}, "
              "with a default among them")
    scale = gui.get("off_standard_scale") or {}
    ck.expect(3, scale.get("title") and scale.get("subtitle"), "B21 grid: off_standard_scale is incomplete")


def check_hotspots(ck: Check, h: dict, payload: dict) -> None:
    ck.expect(3, h.get("variable") == c.B27_VARIABLE, f"B27: variable is not {c.B27_VARIABLE}")
    ck.expect(6, h.get("caveats") == ["lisa_exploratory"], "B27: caveats must be ['lisa_exploratory']")
    scope = {code for code, a in payload["areas"].items() if a["cluster_scope"]}
    ck.expect(3, set(h.get("areas", {})) == scope, "B27: areas are not exactly the payload's cluster-scope MHAs")
    for prof, modes in h.get("tests", {}).items():
        for mode, t in modes.items():
            ck.expect(3, is_ratio(t.get("moran_i")) and is_ratio(t.get("moran_p_sim"), c.P_PLACES)
                      and is_ratio(t.get("fdr_cutoff"), c.P_PLACES), f"B27 test {prof} {mode}: rounding")
    for code, profs in h.get("areas", {}).items():
        for prof, modes in profs.items():
            for mode, e in modes.items():
                w = f"B27 {code} {prof} {mode}"
                st = e.get("status")
                ck.expect(3, st in c.B27_STATUSES, f"{w}: status {st!r}")
                if st == "tested":
                    ck.expect(3, e.get("cluster") in c.CLUSTER_CODES and e.get("gi_class") in c.GI_CLASSES
                              and isinstance(e.get("lisa_fdr_significant"), bool)
                              and is_ratio(e.get("lisa_p_sim"), c.P_PLACES), f"{w}: fields or rounding")
                    ck.expect(3, (e.get("lisa_p_sim") or 0) > 0, f"{w}: a permutation p-value cannot be 0")
                else:
                    ck.expect(3, all(e.get(k) is None for k in ("cluster", "lisa_p_sim", "lisa_fdr_significant",
                                                                 "gi_class")), f"{w}: untested area has values")


def check_zips(ck: Check, z: dict, payload: dict, crosswalk: dict[str, str]) -> None:
    """ICD 7b: B32's shape (check 3), its codes (check 4) and its pairs against B1 (check 5)."""
    areas = z.get("areas", {})
    codes = list(areas)
    ck.expect(3, codes == sorted(codes), "B32: areas are not sorted by code")
    ck.expect(4, set(codes) == set(payload.get("areas", {})), "B32 and B20 hold different area codes")
    pairs = {}
    for code, zips in areas.items():
        ck.expect(3, zips == sorted(zips) and all(c.ZIP.match(str(n)) for n in zips), f"B32 {code}: ZIPs malformed or unsorted")
        for n in zips:
            ck.expect(5, n not in pairs, f"B32: ZIP {n} appears twice")
            pairs[n] = code
    ck.expect(5, pairs == crosswalk, f"B32 differs from B1: {len(pairs)} ZIPs against {len(crosswalk)}")


def is_cents(v: object) -> bool:
    return is_ratio(v, c.GRID_CENTS)


def check_grid(ck: Check, g: dict, payload: dict, ui: dict, std: dict, s: dict) -> tuple[set[str], set[str]]:
    """ICD 5b: B31's shape (check 3) and its values against B4, A14, B29 and B30 (check 5)."""
    statuses, caveats = set(), set()
    ranks = std["grades"]
    ck.expect(3, g.get("ranks") == ranks, "B31: ranks are not the A14 grades in order")
    ck.expect(3, g.get("dependents") == list(c.GRID_DEPENDENTS), "B31: dependents are not with, without")
    ck.expect(3, g.get("home_types") == list(c.HOME_TYPES), f"B31: home_types are not {c.HOME_TYPES}")
    ck.expect(3, g.get("modes") == list(c.MODES), "B31: modes are not rent, buy")
    for d in c.GRID_DEPENDENTS:
        ck.expect(5, (g.get("cost_share_monthly") or {}).get(d) == [std["cost_share_monthly"][r][d] for r in ranks],
                  f"B31: cost_share_monthly[{d}] differs from A14")
        ck.expect(5, (g.get("standards") or {}).get(d) == [std["standards"][r][d] for r in ranks],
                  f"B31: standards[{d}] differ from A14")
    codes = list(g.get("areas", {}))
    ck.expect(3, codes == sorted(codes), "B31: areas are not sorted by code")
    ck.expect(4, set(codes) == set(payload.get("areas", {})), "B31 and B20 hold different area codes")
    n = len(c.HOME_TYPES)
    for code, a in g.get("areas", {}).items():
        w = f"B31 {code}"
        cls = a.get("class")
        ck.expect(3, cls == payload.get("areas", {}).get(code, {}).get("class"), f"{w}: class differs from B20")
        for d in c.GRID_DEPENDENTS:
            vals = (a.get("bah") or {}).get(d)
            if not isinstance(vals, list) or len(vals) != len(ranks) or not all(map(is_dollar, vals)):
                ck.fail(3, f"{w}: bah[{d}] must be {len(ranks)} whole dollars or nulls")
                continue
            for r, v in zip(ranks, vals):
                src = c.dollars(s["bah"].get((code, r, "true" if d == "with" else "false")))
                ck.expect(5, v == src, f"{w}: bah {r} {d} = {v}, B4 rounds to {src}")
        for mode in c.MODES:
            b = a.get(mode) or {}
            keys = ["cost", "own_housing", "status", "caveats"] if mode == "buy" else ["cost", "status", "caveats"]
            if list(b) != keys or any(not isinstance(b[k], list) or len(b[k]) != n for k in keys):
                ck.fail(3, f"{w} {mode}: needs {keys}, each a list of {n}")
                continue
            for j, t in enumerate(c.HOME_TYPES):
                st, cost, cvs = b["status"][j], b["cost"][j], b["caveats"][j]
                statuses.add(st)
                wt = f"{w} {mode} {t}"
                if st not in c.STATUSES[mode]:
                    ck.fail(3, f"{wt}: status {st!r} not in the contract")
                    continue
                valued = st in ("ok", "piti_only_no_zori")
                ck.expect(3, is_cents(cost) and (cost is not None) == valued, f"{wt}: cost {cost!r} under {st}")
                if mode == "buy":
                    ck.expect(3, is_cents(b["own_housing"][j]) and (b["own_housing"][j] is not None) == valued,
                              f"{wt}: own_housing {b['own_housing'][j]!r} under {st}")
                for cv in cvs:
                    caveats.add(cv)
                    ck.expect(3, c.CAVEATS.get(cv) == "row", f"{wt}: {cv!r} is not a row-level caveat")
                if cls != "mha":
                    continue
                row = s["rent_types" if mode == "rent" else "own_types"].get((code, t))
                if row is None:
                    ck.fail(5, f"{wt}: no source row in {'B29' if mode == 'rent' else 'B30'}")
                    continue
                ck.expect(5, row["status"] == st, f"{wt}: status {st} != source {row['status']}")
                field = ("rent_monthly" if mode == "rent" else
                         "own_total_monthly" if st == "ok" else "own_housing_monthly")
                ck.expect(5, cost == (c.cents(row[field]) if valued else None),
                          f"{wt}: cost {cost} != source {row.get(field)!r}")
                if mode == "buy":
                    ck.expect(5, b["own_housing"][j] == (c.cents(row["own_housing_monthly"]) if valued else None),
                              f"{wt}: own_housing differs from B30")
    gui = ui.get("grid") or {}
    ck.expect(3, [r.get("id") for r in gui.get("ranks", [])] == ranks, "B21 grid: ranks differ from B31")
    ck.expect(3, [h.get("id") for h in gui.get("home_types", [])] == [c.STANDARD, *c.HOME_TYPES],
              "B21 grid: home types are not standard plus the six")
    ck.expect(3, all(gui.get("standards_text", {}).get(r, {}).get(d) for r in ranks for d in c.GRID_DEPENDENTS),
              "B21 grid: standards_text lacks a cell")
    ck.expect(3, gui.get("metrics") == list(c.GRID_METRICS) and gui.get("default_home_type") == c.STANDARD,
              "B21 grid: metrics or default home type differ from the contract")
    return statuses, caveats


def check_zipgrid(ck: Check, zg: dict, payload: dict, s: dict) -> tuple[set[str], set[str]]:
    """ICD 5c: B36's shape (check 3), its ZIPs against B35 (check 4), and its values against
    B1, B33 and B34 (check 5)."""
    statuses, caveats = set(), set()
    ck.expect(3, zg.get("home_types") == list(c.HOME_TYPES), f"B36: home_types are not {c.HOME_TYPES}")
    ck.expect(3, zg.get("modes") == list(c.MODES), "B36: modes are not rent, buy")
    zips = zg.get("zips") or {}
    ck.expect(3, list(zips) == sorted(zips), "B36: zips are not sorted")
    sets = zg.get("caveat_sets")
    if not isinstance(sets, list) or not sets or sets[0] != []:
        ck.fail(3, "B36: caveat_sets must be a list whose first entry is the empty list")
        sets = [[]]
    ck.expect(3, len({tuple(x) for x in sets}) == len(sets), "B36: caveat_sets holds a list twice")
    for x in sets:
        ck.expect(3, x == sorted(x, key=lambda cv: list(c.CAVEATS).index(cv) if cv in c.CAVEATS else -1),
                  f"B36: caveat set {x} is not in the contract's order")
        for cv in x:
            ck.expect(3, c.CAVEATS.get(cv) == "row", f"B36: {cv!r} in caveat_sets is not a row-level caveat")
    ck.expect(4, set(zips) == set(s["zip_features"]),
              f"B36 and B35 hold different ZIPs: {len(zips)} against {len(s['zip_features'])}")
    n = len(c.HOME_TYPES)
    areas = payload.get("areas", {})
    for z, e in zips.items():
        w = f"B36 {z}"
        area = e.get("area")
        cls = areas.get(area, {}).get("class")
        if not c.ZIP.match(z) or cls not in c.ZIP_AREA_CLASSES:
            ck.fail(3, f"{w}: malformed ZIP or area {area!r} is not an MHA or County Cost Group in B20")
            continue
        ck.expect(4, s["zip_features"].get(z) == area, f"{w}: area {area} differs from B35")
        ck.expect(5, s["crosswalk"].get(z) == area, f"{w}: area {area} differs from B1")
        if cls == "ccg":                     # ICD 5c (1.4.0): the area alone; no source rows
            ck.expect(3, list(e) == ["area"], f"{w}: a County Cost Group ZIP holds only its area, not {list(e)}")
            for mode, src in (("rent", "zip_rent"), ("buy", "zip_own")):
                ck.expect(5, not any((z, t) in s[src] for t in c.HOME_TYPES),
                          f"{w}: a County Cost Group ZIP has a {'B33' if mode == 'rent' else 'B34'} row")
            continue
        for mode in c.MODES:
            b = e.get(mode) or {}
            keys = ["cost", "own_housing", "status", "caveats"] if mode == "buy" else ["cost", "status", "caveats"]
            if list(b) != keys or any(not isinstance(b[k], list) or len(b[k]) != n for k in keys):
                ck.fail(3, f"{w} {mode}: needs {keys}, each a list of {n}")
                continue
            for j, t in enumerate(c.HOME_TYPES):
                st, cost = b["status"][j], b["cost"][j]
                statuses.add(st)
                wt = f"{w} {mode} {t}"
                if st not in c.ZIP_STATUSES[mode]:
                    ck.fail(3, f"{wt}: status {st!r} not in the contract")
                    continue
                valued = st in c.ZIP_VALUED
                ck.expect(3, is_dollar(cost) and (cost is not None) == valued, f"{wt}: cost {cost!r} under {st}")
                if mode == "buy":
                    ck.expect(3, is_dollar(b["own_housing"][j]) and (b["own_housing"][j] is not None) == valued,
                              f"{wt}: own_housing {b['own_housing'][j]!r} under {st}")
                ix = b["caveats"][j]
                if not isinstance(ix, int) or isinstance(ix, bool) or not 0 <= ix < len(sets):
                    ck.fail(3, f"{wt}: caveats {ix!r} is not an index into caveat_sets")
                else:
                    caveats.update(sets[ix])
                    ck.expect(3, valued or not sets[ix], f"{wt}: caveats on a value-less row under {st}")
                row = s["zip_rent" if mode == "rent" else "zip_own"].get((z, t))
                if row is None:
                    ck.fail(5, f"{wt}: no source row in {'B33' if mode == 'rent' else 'B34'}")
                    continue
                ck.expect(5, row["status"] == st, f"{wt}: status {st} != source {row['status']}")
                field = ("rent_monthly" if mode == "rent" else
                         "own_total_monthly" if st == "ok" else "own_housing_monthly")
                ck.expect(5, cost == (c.dollars(row[field]) if valued else None),
                          f"{wt}: cost {cost} != source {row.get(field)!r}")
                if mode == "buy":
                    ck.expect(5, b["own_housing"][j] == (c.dollars(row["own_housing_monthly"]) if valued else None),
                              f"{wt}: own_housing differs from B34")
    return statuses, caveats


def polygon_codes(path: Path) -> set[str]:
    data = c.read_json(path, TOOL)
    return {str(f["properties"]["mha"]) for f in data.get("features", [])}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--handoff", type=Path, required=True, help="folder holding the delivered files")
    ap.add_argument("--data", type=Path, default=ROOT / "data")
    ap.add_argument("--profiles", type=Path, default=config_file("profiles.json"))
    ap.add_argument("--standards", type=Path, default=ht.STANDARDS)
    ap.add_argument("--no-sums", action="store_true", help="skip check 8 (before SHA256SUMS is written)")
    args = ap.parse_args()

    y, d = args.year, args.data
    names = c.file_names(y)
    files = {node: args.handoff / name for node, name in names.items()}
    missing = [str(p) for p in files.values() if not p.exists()]
    if missing:
        c.die(TOOL, f"delivered file(s) missing: {', '.join(missing)}")
    ck = Check()
    build_id = c.sha256(files["B22"])
    payload, ui, hot, grid, zips, zipgrid = (c.read_json(files[n], TOOL)
                                             for n in ("B20", "B21", "B27", "B31", "B32", "B36"))
    b22 = c.read_json(files["B22"], TOOL)
    ck.expect(3, b22.get("node") == "B22" and b22.get("stages"), "B22: not a build manifest")
    for name, doc in (("B20", payload), ("B21", ui), ("B27", hot), ("B31", grid), ("B32", zips), ("B36", zipgrid)):
        check_header(ck, name, doc, y, build_id)

    interim, metrics = d / "interim" / f"bah_{y}", d / "interim" / f"metrics_{y}"
    bench = d / "interim" / f"benchmarks_{y}"
    prof_cfg = c.read_json(args.profiles, TOOL)
    sources = {
        "rent": {(r["profile"], r["mha"]): r for r in c.read_csv(metrics / "mha_rent_metrics.csv", {"profile"}, TOOL)},
        "buy": {(r["profile"], r["mha"]): r for r in c.read_csv(metrics / "mha_buy_metrics.csv", {"profile"}, TOOL)},
        "bah": {(r["mha"], r["pay_grade"].upper(), r["has_dependents"].strip().lower()): r["monthly_rate"]
                for r in c.read_csv(interim / "bah_rates.csv", {"mha", "monthly_rate"}, TOOL)},
        "profiles": {p["id"]: p for p in prof_cfg["profiles"]},
        "rent_types": {(r["mha"], r["home_type"]): r for r in c.read_csv(
            bench / "mha_rent_by_type.csv", {"mha", "home_type", "rent_monthly", "status"}, TOOL)},
        "own_types": {(r["mha"], r["home_type"]): r for r in c.read_csv(
            bench / "mha_ownership_by_type.csv", {"mha", "home_type", "own_housing_monthly", "own_total_monthly",
                                                  "status"}, TOOL)},
    }
    processed = d / "processed"
    crosswalk_all = {r["zip"]: r["mha"] for r in c.read_csv(interim / "zip_mha.csv", {"zip", "mha"}, TOOL)}
    sources.update({
        "crosswalk": crosswalk_all,
        "zip_features": {r["zip"]: r["area"] for r in c.read_csv(
            processed / f"zipcodes_{y}_features.csv", {"zip", "area"}, TOOL)},
        "zip_rent": {(r["zip"], r["home_type"]): r for r in c.read_csv(
            bench / "zip_rent_by_type.csv", {"zip", "home_type", "rent_monthly", "status"}, TOOL)},
        "zip_own": {(r["zip"], r["home_type"]): r for r in c.read_csv(
            bench / "zip_ownership_by_type.csv", {"zip", "home_type", "own_housing_monthly", "own_total_monthly",
                                                  "status"}, TOOL)},
    })
    statuses, caveats = check_payload(ck, payload, sources)
    g_statuses, g_caveats = check_grid(ck, grid, payload, ui, ht.load(args.standards), sources)
    z_statuses, z_caveats = check_zipgrid(ck, zipgrid, payload, sources)
    statuses |= g_statuses | z_statuses
    caveats |= g_caveats | z_caveats
    check_ui(ck, ui)
    check_hotspots(ck, hot, payload)
    check_zips(ck, zips, payload, crosswalk_all)
    spatial_dir = d / "interim" / f"spatial_{y}"
    ck.expect(5, ui.get("findings") == c.findings(c.read_json(spatial_dir / "spatial_stats_manifest.json", TOOL),
                                                  c.read_json(spatial_dir / "regression_manifest.json", TOOL)),
              "B21: findings differ from the B17-B19 manifests")

    # Check 6: everything referenced resolves in B21.
    for st in statuses:
        ck.expect(6, st in ui.get("statuses", {}), f"status {st!r} has no B21 entry")
    for cv in caveats | set(hot.get("caveats", [])):
        ck.expect(6, cv in ui.get("caveats", {}), f"caveat {cv!r} has no B21 entry")
    for code in payload.get("areas", {}):
        ck.expect(6, code in ui.get("areas", {}), f"area {code} has no B21 name")

    # Check 4: B7's polygons and B20's codes; B35's archive and feature list.
    polys = polygon_codes(processed / f"mha_{y}.geojson") | polygon_codes(processed / f"non_mha_{y}.geojson")
    b28_man = c.read_json(processed / f"non_mha_{y}_geometry_manifest.json", TOOL)
    no_polygon = set(b28_man.get("codes_without_polygon", []))
    b7_man = c.read_json(processed / f"areas_{y}_manifest.json", TOOL)
    codes = set(payload.get("areas", {}))
    ck.expect(4, polys <= codes, f"B7 polygons with no B20 entry: {sorted(polys - codes)[:10]}")
    ck.expect(4, codes - polys <= no_polygon,
              f"B20 codes with no polygon that B28 does not list: {sorted(codes - polys - no_polygon)[:10]}")
    ck.expect(4, b7_man.get("features") == len(polys), f"B7 has {b7_man.get('features')} features, "
              f"the B6 + B28 polygons number {len(polys)}")
    ck.expect(4, c.sha256(files["B7"]) == b7_man.get("output_sha256"), "B7 in the handoff folder is not the "
              "archive the B7 manifest recorded")
    b35_man = c.read_json(processed / f"zipcodes_{y}_manifest.json", TOOL)
    ck.expect(4, c.sha256(files["B35"]) == (b35_man.get("output_sha256") or {}).get(files["B35"].name),
              "B35 in the handoff folder is not the archive the B35 manifest recorded")
    ck.expect(4, b35_man.get("features") == len(sources["zip_features"]),
              f"B35 has {b35_man.get('features')} features, its feature list {len(sources['zip_features'])}")

    # Check 8: SHA256SUMS.
    sums = args.handoff / "SHA256SUMS"
    if not args.no_sums:
        if not sums.exists():
            ck.fail(8, "SHA256SUMS missing")
        else:
            recorded = {}
            for line in sums.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    sha, name = line.split(maxsplit=1)
                    recorded[name.lstrip("*")] = sha
            for node, path in files.items():
                ck.expect(8, recorded.get(path.name) == c.sha256(path),
                          f"SHA256SUMS does not match {path.name} ({node})")

    for n in (3, 4, 5, 6, 7, 8):
        bad = sum(f.startswith(f"[{n}]") for f in ck.failed)
        skipped = n == 8 and args.no_sums
        print(f"check {n}: {ck.passed.get(n, 0):6} passed  {bad:4} failed" + ("  (skipped)" if skipped else ""))
    for f in ck.failed[:40]:
        print(f"  FAIL  {f}")
    if len(ck.failed) > 40:
        print(f"  ... and {len(ck.failed) - 40} more")
    sizes = ", ".join(f"{p.name} {p.stat().st_size / 1024:,.0f} KB" for p in files.values())
    print(f"sizes: {sizes}")
    print("validate_handoff: " + ("FAILED" if ck.failed else "the handoff conforms to the data contract"))
    raise SystemExit(1 if ck.failed else 0)


if __name__ == "__main__":
    main()
