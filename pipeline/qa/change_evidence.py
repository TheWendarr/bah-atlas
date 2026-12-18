#!/usr/bin/env python3
"""
change_evidence.py  (2.7 year-over-year change: B40 evidence, plan P4.8)

  B40  evidence on the year-over-year change    B38 B39 B8 B16

    python pipeline/qa/change_evidence.py --year 2027 --delivery delivery/2027 \
        --bench data/interim/benchmarks_2027 --base-bench data/interim/base_2027/benchmarks \
        --geometry data/processed/mha_2027.gpkg --out data/interim/change_2027 \
        --report docs/evidence/change_2027.md

    make change-evidence

Evidence only: nothing here reaches the site (decision 28 Nov). It reads the delivered,
checked files (B31 grid, B38 change, B21 ui_metadata) for E1-E3, the two rent-index runs for
E0 and the MHA polygons for E4. A step whose inputs are absent is recorded as not run, so
E1-E3 run anywhere the delivery is.

------------------------------------------------------------------------------
Steps
------------------------------------------------------------------------------
  E0  Zillow coverage. Each MHA's rent index (B8, ZORI) and home value index (B9, ZHVI)
      is the median over its ZIPs with at least three months in the window. Zillow's
      coverage changes between windows, so a small MHA's median can move because the set
      of ZIPs moved. For each real MHA, the change in the all-ZIP median is set beside the
      change over the ZIPs measured in both windows (matched). The difference is the
      composition effect; MHAs where it reaches FLAG are listed. Since 18 Dec 2026 the
      restated year before is chain-linked over those matched ZIPs (plan P4.8), so the
      change the site shows is the matched one and E0 records the effect that removed.
  E1  How the rates moved: BAH change in percent for every rank and dependency status
      across the MHAs compared on both years (B38 match same or boundary_changed), each
      MHA counted once, beside DoD's reported average (B21 change.dod_average).
  E2  Did BAH track rents: ordinary least squares of the E-5 with-dependents BAH change on
      the change in the rent of that rank's DoD standard home, across MHAs, with HC3
      standard errors. With E0, the same regression on the matched-ZIP rent change.
  E3  Did the gap close: for the research profiles (A12, both modes at the DoD standard),
      MHAs crossing the statutory line (adequacy 1.00) and the flat 95% line (coverage
      0.95) each way, and the rate and market effects (ICD 5d.4) behind the change.
  E4  Is the change spatially patterned: Moran's I on the E-5 BAH change and on the change
      in adequacy (rent), and LISA clusters of adequacy in each year with their
      transitions, on the B16 specification (CONUS, k nearest neighbours).

------------------------------------------------------------------------------
Output
------------------------------------------------------------------------------
  <out>/change_evidence_manifest.json   inputs and their SHA-256, method, every result
  <out>/mha_zori_coverage.csv, mha_zhvi_coverage.csv   E0, one row per real MHA
  <report>                              the same results as Markdown, for docs/evidence
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pipeline" / "handoff"))
import contract as c  # noqa: E402

TOOL = "change_evidence"
NODE = "B40"
FLAG = 0.05                      # E0: composition effect of 5 points or more is listed
E0_SERIES = ("zori", "zhvi")     # B8 rent index, B9 home value index
CROSSINGS = (("adequacy_ratio", 1.0), ("coverage_ratio", 0.95))
COMPARED = ("same", "boundary_changed")
E2_RANK, E2_DEPENDENTS = "E5", "with"


def die(msg: str) -> None:
    sys.exit(f"{TOOL}: {msg}")


def pct(x: float | None, places: int = 1) -> str:
    return "—" if x is None else f"{x * 100:+.{places}f}%"


def pts(x: float | None, places: int = 1) -> str:
    return "—" if x is None else f"{x * 100:+.{places}f} pts"


def summary(values: list[float]) -> dict:
    v = sorted(values)
    if not v:
        return {"n": 0}
    return {"n": len(v), "mean": round(statistics.fmean(v), 6), "median": round(statistics.median(v), 6),
            "min": round(v[0], 6), "max": round(v[-1], 6), "decreased": sum(x < 0 for x in v)}


# --- inputs ---------------------------------------------------------------------

def load_delivery(delivery: Path, year: int) -> dict:
    names = {"grid": f"grid_{year}.json", "change": f"change_{year}.json", "ui": f"ui_metadata_{year}.json"}
    files = {}
    for key, name in names.items():
        path = delivery / name
        if not path.exists():
            die(f"{path} not found; this step reads the delivered build (make deliver)")
        files[key] = json.loads(path.read_text(encoding="utf-8"))
    ids = {f["build_id"] for f in files.values()}
    if len(ids) != 1:
        die(f"the delivered files carry {len(ids)} build ids; deliver again before running this step")
    if "change" not in files["ui"]:
        die(f"ui_metadata_{year}.json has no change block (ICD 6.5)")
    files["sha256"] = {name: c.sha256(delivery / name) for name in names.values()}
    return files


def compared(change: dict) -> list[str]:
    return sorted(code for code, a in change["areas"].items() if a["match"] in COMPARED)


def read_rows(path: Path, needed: set[str]) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    missing = needed - set(rows[0] if rows else {})
    if missing:
        die(f"{path} lacks columns {sorted(missing)}")
    return rows


def num(raw: str | None) -> float | None:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


# --- E0 --------------------------------------------------------------------------

def zip_values(path: Path) -> dict[str, dict[str, float]]:
    """{mha: {zip: window mean}} from zip_zori.csv."""
    out: dict[str, dict[str, float]] = {}
    for row in read_rows(path, {"zip", "mha", "value"}):
        value = num(row["value"])
        if value is not None:
            out.setdefault(row["mha"], {})[row["zip"]] = value
    return out


def mha_medians(path: Path, series: str) -> dict[str, float]:
    """Each MHA's all-ZIP median. A chain-linked run (the restated year before, plan P4.8) keeps it
    in <series>_median_all_zips, beside the linked median the pipeline uses."""
    rows = read_rows(path, {"mha", f"{series}_median"})
    col = f"{series}_median_all_zips" if rows and f"{series}_median_all_zips" in rows[0] else f"{series}_median"
    return {r["mha"]: v for r in rows if (v := num(r[col])) is not None}


def e0_coverage(base_zips: dict, cur_zips: dict, base_med: dict, cur_med: dict) -> tuple[dict, list[dict]]:
    """Per MHA: the all-ZIP median change against the matched-ZIP median change."""
    rows = []
    for mha in sorted(set(base_med) | set(cur_med) | set(base_zips) | set(cur_zips)):
        b, k = base_zips.get(mha, {}), cur_zips.get(mha, {})
        common = sorted(set(b) & set(k))
        all_change = cur_med[mha] / base_med[mha] - 1 if mha in base_med and mha in cur_med else None
        matched = (statistics.median(k[z] for z in common) / statistics.median(b[z] for z in common) - 1
                   if common else None)
        effect = all_change - matched if all_change is not None and matched is not None else None
        rows.append({"mha": mha, "zips_base": len(b), "zips_current": len(k), "zips_common": len(common),
                     "all_zip_change": all_change, "matched_change": matched, "composition_effect": effect,
                     "flagged": effect is not None and abs(effect) >= FLAG})
    both = [r for r in rows if r["composition_effect"] is not None]
    effects = [abs(r["composition_effect"]) for r in both]
    result = {
        "mhas_with_both": len(both),
        "mhas_one_year_only": sorted(r["mha"] for r in rows if (r["mha"] in base_med) != (r["mha"] in cur_med)),
        "median_abs_effect": round(statistics.median(effects), 6) if effects else None,
        "flag_at": FLAG,
        "flagged": sum(r["flagged"] for r in rows),
        "all_zip_change": summary([r["all_zip_change"] for r in both]),
        "matched_change": summary([r["matched_change"] for r in both]),
        "largest": [{k: (round(v, 6) if isinstance(v, float) else v) for k, v in r.items()}
                    for r in sorted(both, key=lambda r: -abs(r["composition_effect"]))[:15]],
    }
    return result, rows


# --- E1 --------------------------------------------------------------------------

def e1_rates(files: dict) -> dict:
    grid, change = files["grid"], files["change"]
    codes = compared(change)
    cells, every = [], []
    by_area: dict[str, list[float]] = {}
    for dep in ("with", "without"):
        for i, rank in enumerate(grid["ranks"]):
            values = []
            for code in codes:
                b26, b27 = change["base_bah"][code][dep][i], grid["areas"][code]["bah"][dep][i]
                if b26 and b27 is not None:
                    values.append(b27 / b26 - 1)
                    by_area.setdefault(code, []).append(b27 / b26 - 1)
            cells.append({"rank": rank, "dependents": dep, **summary(values)})
            every += values
    decreased_areas = sorted(code for code, v in by_area.items() if any(x < 0 for x in v))
    return {
        "areas": len(by_area),
        "cells": cells,
        "all_cells": summary(every),
        "areas_with_any_decrease": len(decreased_areas),
        "dod_average": files["ui"]["change"]["dod_average"],
    }


# --- E2 --------------------------------------------------------------------------

def ols_hc3(x: list[float], y: list[float]) -> dict:
    """y = a + b x by least squares, with HC3 heteroskedasticity-robust standard errors."""
    n = len(x)
    if n < 3:
        return {"n": n}
    mx, my = statistics.fmean(x), statistics.fmean(y)
    sxx = sum((xi - mx) ** 2 for xi in x)
    if sxx == 0:
        return {"n": n}
    b = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y)) / sxx
    a = my - b * mx
    e = [yi - a - b * xi for xi, yi in zip(x, y)]
    sst = sum((yi - my) ** 2 for yi in y)
    r2 = 1 - sum(ei ** 2 for ei in e) / sst if sst else None
    # (X'X)^-1 for X = [1, x]; HC3 meat sum of x_i x_i' e_i^2 / (1 - h_i)^2.
    sx, sx2 = sum(x), sum(xi * xi for xi in x)
    det = n * sx2 - sx * sx
    inv = [[sx2 / det, -sx / det], [-sx / det, n / det]]
    meat = [[0.0, 0.0], [0.0, 0.0]]
    for xi, ei in zip(x, e):
        h = inv[0][0] + 2 * inv[0][1] * xi + inv[1][1] * xi * xi
        wgt = ei * ei / (1 - h) ** 2
        v = (1.0, xi)
        for r in range(2):
            for s in range(2):
                meat[r][s] += v[r] * v[s] * wgt
    cov = [[sum(inv[r][k] * meat[k][m] * inv[m][s] for k in range(2) for m in range(2)) for s in range(2)]
           for r in range(2)]
    se_b = math.sqrt(cov[1][1])
    return {"n": n, "intercept": round(a, 6), "slope": round(b, 6), "slope_se_hc3": round(se_b, 6),
            "slope_t": round(b / se_b, 3) if se_b else None, "r2": round(r2, 4) if r2 is not None else None}


def standard_cost_change(files: dict, code: str, rank: str, dependents: str, mode: str) -> float | None:
    cv = c.change_view(files["grid"], files["change"], code, rank, dependents, "standard", mode)
    if cv["base"] is None or cv["base"]["cost_monthly"] in (None, 0) or cv["current"]["cost_monthly"] is None:
        return None
    return cv["current"]["cost_monthly"] / cv["base"]["cost_monthly"] - 1


def e2_tracking(files: dict, e0_rows: list[dict] | None) -> dict:
    grid, change = files["grid"], files["change"]
    i = grid["ranks"].index(E2_RANK)
    bah, rent = {}, {}
    for code in compared(change):
        b26, b27 = change["base_bah"][code][E2_DEPENDENTS][i], grid["areas"][code]["bah"][E2_DEPENDENTS][i]
        if b26 and b27 is not None:
            bah[code] = b27 / b26 - 1
        r = standard_cost_change(files, code, E2_RANK, E2_DEPENDENTS, "rent")
        if r is not None:
            rent[code] = r
    codes = sorted(set(bah) & set(rent))
    out = {"profile": f"{E2_RANK} {E2_DEPENDENTS} dependents, DoD standard home, rent",
           "x": "change in the local rent of the standard home (restated window to current window)",
           "y": "change in BAH",
           "all_zip": ols_hc3([rent[k] for k in codes], [bah[k] for k in codes])}
    if e0_rows is not None:
        matched = {r["mha"]: r["matched_change"] for r in e0_rows if r["matched_change"] is not None}
        mc = sorted(set(bah) & set(matched))
        out["matched_zip"] = ols_hc3([matched[k] for k in mc], [bah[k] for k in mc])
        out["matched_zip"]["x"] = "change in the matched-ZIP rent index (E0)"
    return out


# --- E3 --------------------------------------------------------------------------

def side_metric(side: dict, metric: str) -> float:
    """A year's adequacy, or its coverage (BAH / local cost, ICD 5b.4, rounded as the contract rounds)."""
    if metric == "coverage_ratio":
        return c.ratio(side["bah_monthly"] / side["cost_monthly"])
    return side[metric]


def research_profiles() -> list[dict]:
    """A12's research profiles (e5_dep, o3_dep)."""
    sys.path.insert(0, str(ROOT / "pipeline"))
    from configpath import config_file  # noqa: E402
    return json.loads(Path(config_file("profiles.json")).read_text(encoding="utf-8"))["profiles"]


def e3_gap(files: dict, flagged: set[str]) -> dict:
    grid, change, ui = files["grid"], files["change"], files["ui"]
    research = [(p["pay_grade"], "with" if p["has_dependents"] else "without", p["id"]) for p in research_profiles()
                if p.get("pay_grade") in grid["ranks"]]
    out = []
    for rank, dep, pid in research:
        for mode in [m["id"] for m in ui["modes"]]:
            views = {code: c.change_view(grid, change, code, rank, dep, "standard", mode) for code in compared(change)}
            ok = {k: v for k, v in views.items() if v["adequacy_change"] is not None}
            row = {"profile": pid, "rank": rank, "dependents": dep, "mode": mode, "n": len(ok)}
            for metric, line in CROSSINGS:
                at = {k: (side_metric(v["base"], metric), side_metric(v["current"], metric)) for k, v in ok.items()}
                up = sorted(k for k, (b, n) in at.items() if b < line <= n)
                down = sorted(k for k, (b, n) in at.items() if n < line <= b)
                below = [sum(pair[i] < line for pair in at.values()) for i in (0, 1)]
                row[f"{metric}_{line:g}"] = {"below_base": below[0], "below_current": below[1],
                                             "crossed_up": len(up), "crossed_down": len(down),
                                             "crossed_down_flagged_e0": sorted(set(down) & flagged),
                                             "crossed_up_flagged_e0": sorted(set(up) & flagged)}
            changes = [v["adequacy_change"] for v in ok.values()]
            rate = [v["rate_effect"] for v in ok.values()]
            market = [v["market_effect"] for v in ok.values()]
            row["adequacy_change"] = summary(changes)
            row["rate_effect"] = summary(rate)
            row["market_effect"] = summary(market)
            row["market_larger"] = sum(abs(m) > abs(r) for r, m in zip(rate, market))
            row["identity_max_error"] = round(max((abs(r + m - d) for r, m, d in zip(rate, market, changes)),
                                                  default=0.0), 6)
            out.append(row)
    return {"profiles": out}


# --- E4 --------------------------------------------------------------------------

def e4_spatial(files: dict, geometry: Path, permutations: int, seed: int, k: int) -> dict:
    sys.path.insert(0, str(ROOT / "pipeline" / "spatial"))
    import build_weights as bw  # noqa: E402
    import esda  # noqa: E402
    import numpy as np  # noqa: E402
    import spatial_stats as ss  # noqa: E402

    g, _ = bw.split_scope(bw.load_geometry(geometry, tool=TOOL))
    grid, change = files["grid"], files["change"]
    i = grid["ranks"].index(E2_RANK)
    values: dict[str, dict[str, float]] = {}
    for code in g["mha"]:
        if code not in change["areas"] or change["areas"][code]["match"] not in COMPARED:
            continue
        cv = c.change_view(grid, change, code, E2_RANK, E2_DEPENDENTS, "standard", "rent")
        b26, b27 = change["base_bah"][code][E2_DEPENDENTS][i], grid["areas"][code]["bah"][E2_DEPENDENTS][i]
        values[code] = {"bah_change_pct": (b27 / b26 - 1) if b26 and b27 is not None else None,
                        "adequacy_change": cv["adequacy_change"],
                        "adequacy_base": cv["base"]["adequacy_ratio"] if cv["base"] else None,
                        "adequacy_current": cv["current"]["adequacy_ratio"]}

    def subset(*fields: str):
        keep = g[g["mha"].map(lambda m: m in values and all(values[m][f] is not None for f in fields))]
        keep = keep.reset_index(drop=True)
        return keep["mha"].tolist(), bw.points(keep)

    out: dict = {"scope": "CONUS MHAs compared on both years", "weights": f"knn k={k}, row-standardized",
                 "permutations": permutations, "seed": seed, "moran": {}}
    for field in ("bah_change_pct", "adequacy_change"):
        ids, xy = subset(field)
        w, _ = bw.knn_weights(ids, xy, k, tool=TOOL)
        y = np.array([values[m][field] for m in ids])
        out["moran"][field] = {"n": len(ids), **ss.moran(y, w, permutations, seed)}

    ids, xy = subset("adequacy_base", "adequacy_current")
    w, _ = bw.knn_weights(ids, xy, k, tool=TOOL)
    clusters = {}
    for side in ("adequacy_base", "adequacy_current"):
        y = np.array([values[m][side] for m in ids])
        lisa = esda.Moran_Local(y, w, transformation="r", permutations=permutations, seed=seed, n_jobs=1,
                                alternative=ss.LOCAL_ALTERNATIVE)
        clusters[side] = [ss.QUADRANT[int(q)] if p < 0.05 else "NS" for q, p in zip(lisa.q, lisa.p_sim)]
    kinds = ("HH", "LL", "HL", "LH", "NS")
    matrix = {a: {b: 0 for b in kinds} for a in kinds}
    for a, b in zip(clusters["adequacy_base"], clusters["adequacy_current"]):
        matrix[a][b] += 1
    out["lisa_adequacy"] = {"n": len(ids), "alpha": 0.05,
                            "base": {k_: clusters["adequacy_base"].count(k_) for k_ in kinds},
                            "current": {k_: clusters["adequacy_current"].count(k_) for k_ in kinds},
                            "transitions": matrix,
                            "unchanged": sum(a == b for a, b in zip(clusters["adequacy_base"], clusters["adequacy_current"]))}
    return out


# --- report ----------------------------------------------------------------------

def report(year: int, base_year: int, res: dict, files: dict) -> str:
    L: list[str] = []
    add = L.append
    ui = files["ui"]
    add(f"# Year-over-year change, {base_year} to {year}: evidence (B40)")
    add("")
    add(f"Generated by `make change-evidence` from the delivered {year} build "
        f"(build id `{files['grid']['build_id'][:8]}`). Evidence only; nothing here is on the site. "
        f"The {base_year} side is restated (plan P4-D1 A): {base_year} BAH and cost shares against local costs from "
        f"the same download with the window moved back twelve months ({ui['change']['windows']['base']}), "
        f"on the {year} areas. Every average counts each MHA once.")
    add("")

    add("## E0. Zillow coverage between the two windows")
    add("")
    add("An MHA's rent index (ZORI) and home value index (ZHVI) are medians over its ZIP codes with data, and "
        "Zillow's coverage changes between windows. The tables compare each MHA's change in the all-ZIP median "
        "with its change over the ZIP codes measured in both windows (matched). Since 18 December 2026 the "
        "restated year before is chain-linked over the matched ZIP codes, so the comparison on the site uses "
        "the matched change; this section records the effect that removes.")
    add("")
    for series, label in (("zori", "Rent index (ZORI)"), ("zhvi", "Home value index (ZHVI)")):
        e0 = res["E0"][series]
        add(f"### {label}")
        add("")
        if "not_run" in e0:
            add(f"Not run: {e0['not_run']}")
            add("")
            continue
        add(f"Of {e0['mhas_with_both']} MHAs with a value in both windows, {e0['flagged']} have a composition effect "
            f"of {FLAG * 100:.0f} points or more. Median absolute effect: {pts(e0['median_abs_effect'])}. "
            f"MHAs with a value in one window only: {len(e0['mhas_one_year_only'])}"
            + (f" ({', '.join(e0['mhas_one_year_only'])})." if e0['mhas_one_year_only'] else "."))
        add("")
        add("| | All ZIP codes | Matched ZIP codes |")
        add("|---|---|---|")
        for key, name in (("median", "Median change"), ("mean", "Mean change"), ("decreased", "MHAs that fell")):
            a, m = e0["all_zip_change"].get(key), e0["matched_change"].get(key)
            add(f"| {name} | {a if key == 'decreased' else pct(a)} | {m if key == 'decreased' else pct(m)} |")
        add("")
        add("Largest composition effects:")
        add("")
        add("| MHA | ZIPs base | ZIPs current | ZIPs in both | All-ZIP change | Matched change | Effect |")
        add("|---|---|---|---|---|---|---|")
        for r in e0["largest"]:
            add(f"| {r['mha']} | {r['zips_base']} | {r['zips_current']} | {r['zips_common']} | "
                f"{pct(r['all_zip_change'])} | {pct(r['matched_change'])} | {pts(r['composition_effect'])} |")
        add("")

    e1 = res["E1"]
    a = e1["all_cells"]
    add("## E1. How the rates moved")
    add("")
    add(f"Across {e1['areas']} MHAs compared on both years and all {len(e1['cells'])} rank and dependency "
        f"cells ({a['n']} rates): mean change {pct(a['mean'], 2)}, median {pct(a['median'], 2)}; "
        f"{a['decreased']} rates went down, in {e1['areas_with_any_decrease']} MHAs. DoD reported "
        f"{e1['dod_average']['value'] * 100:.1f}% ({e1['dod_average']['source']}), an average weighted by where "
        f"members are; these count each MHA once. County Cost Groups are regrouped every year and are not compared.")
    add("")
    add("| Rank | With: median | With: mean | With: fell | Without: median | Without: mean | Without: fell |")
    add("|---|---|---|---|---|---|---|")
    by = {(r["rank"], r["dependents"]): r for r in e1["cells"]}
    for rank in files["grid"]["ranks"]:
        w, o = by[(rank, "with")], by[(rank, "without")]
        add(f"| {rank} | {pct(w.get('median'))} | {pct(w.get('mean'))} | {w.get('decreased', 0)} | "
            f"{pct(o.get('median'))} | {pct(o.get('mean'))} | {o.get('decreased', 0)} |")
    add("")

    e2 = res["E2"]
    add("## E2. Did BAH track rents?")
    add("")
    add(f"{e2['profile']}. Least squares of {e2['y']} on {e2['x']}, across MHAs, HC3 standard errors.")
    add("")
    add("| Rent measure | n | Slope | SE (HC3) | t | R² |")
    add("|---|---|---|---|---|---|")
    for key, label in (("all_zip", "Standard home's rent (pipeline)"), ("matched_zip", "Matched-ZIP rent index (E0)")):
        r = e2.get(key)
        if r and "slope" in r:
            add(f"| {label} | {r['n']} | {r['slope']:.3f} | {r['slope_se_hc3']:.3f} | {r['slope_t']} | {r['r2']} |")
    add("")

    add("## E3. Did the gap close?")
    add("")
    add("DoD standard home for each research profile. Crossings count MHAs moving across the line between "
        "the restated year before and this year; \"flagged\" ones have an E0 composition effect of "
        f"{FLAG * 100:.0f} points or more.")
    add("")
    add("| Profile | Mode | n | Below 1.00 adequacy (before → now) | Up / down | Below 95% coverage (before → now) | Up / down | Median Δ adequacy | Median rate effect | Median market effect | Market larger |")
    add("|---|---|---|---|---|---|---|---|---|---|---|")
    for p in res["E3"]["profiles"]:
        a1, a2 = p["adequacy_ratio_1"], p["coverage_ratio_0.95"]
        add(f"| {p['profile']} | {p['mode']} | {p['n']} | {a1['below_base']} → {a1['below_current']} | "
            f"{a1['crossed_up']} / {a1['crossed_down']} | {a2['below_base']} → {a2['below_current']} | "
            f"{a2['crossed_up']} / {a2['crossed_down']} | {pts(p['adequacy_change'].get('median'))} | "
            f"{pts(p['rate_effect'].get('median'))} | {pts(p['market_effect'].get('median'))} | "
            f"{p['market_larger']} of {p['n']} |")
    add("")
    flagged_down = sorted({m for p in res["E3"]["profiles"] for m in p["adequacy_ratio_1"]["crossed_down_flagged_e0"]})
    if flagged_down:
        add(f"MHAs that crossed below 1.00 with an E0 flag: {', '.join(flagged_down)}.")
        add("")

    e4 = res["E4"]
    add("## E4. Is the change spatially patterned?")
    add("")
    if "not_run" in e4:
        add(f"Not run: {e4['not_run']}")
    else:
        add(f"{e4['scope']}; {e4['weights']}; {e4['permutations']:,} permutations, seed {e4['seed']}.")
        add("")
        add("| Variable | n | Moran's I | p (permutation) |")
        add("|---|---|---|---|")
        for field, label in (("bah_change_pct", "BAH change, E-5 with dependents"),
                             ("adequacy_change", "Change in adequacy, E-5 rent")):
            m = e4["moran"][field]
            add(f"| {label} | {m['n']} | {m['I']} | {m['p_sim']} |")
        add("")
        lisa = e4["lisa_adequacy"]
        add(f"LISA clusters of adequacy (E-5 rent), p < {lisa['alpha']}, rows {base_year} restated, columns {year}; "
            f"{lisa['unchanged']} of {lisa['n']} MHAs keep their class:")
        add("")
        kinds = list(lisa["transitions"])
        add("| | " + " | ".join(kinds) + " |")
        add("|---|" + "---|" * len(kinds))
        for a_ in kinds:
            add(f"| {a_} | " + " | ".join(str(lisa["transitions"][a_][b_]) for b_ in kinds) + " |")
    add("")
    add("*Generated file. Edit `pipeline/qa/change_evidence.py`, then run `make change-evidence`.*")
    return "\n".join(L) + "\n"


# --- main ------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--delivery", type=Path, required=True)
    ap.add_argument("--bench", type=Path, help="current-window benchmarks (zip_zori.csv, mha_zori.csv)")
    ap.add_argument("--base-bench", type=Path, help="restated-window benchmarks (make base-benchmarks)")
    ap.add_argument("--geometry", type=Path, help="B6 MHA polygons, for E4")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    ap.add_argument("--permutations", type=int, default=9999)
    ap.add_argument("--seed", type=int, default=2027)
    ap.add_argument("--k", type=int, default=6)
    args = ap.parse_args()

    files = load_delivery(args.delivery, args.year)
    base_year = files["ui"]["change"]["base_year"]
    inputs = dict(files["sha256"])
    res: dict = {}

    e0_rows: dict[str, list[dict]] = {}
    res["E0"] = {}
    for series in E0_SERIES:
        e0_files = [p for b in (args.base_bench, args.bench) if b
                    for p in (b / f"zip_{series}.csv", b / f"mha_{series}.csv")]
        if args.bench and args.base_bench and all(p.exists() for p in e0_files):
            res["E0"][series], e0_rows[series] = e0_coverage(
                zip_values(args.base_bench / f"zip_{series}.csv"), zip_values(args.bench / f"zip_{series}.csv"),
                mha_medians(args.base_bench / f"mha_{series}.csv", series),
                mha_medians(args.bench / f"mha_{series}.csv", series))
            for p in e0_files:
                inputs[str(p)] = c.sha256(p)
        else:
            res["E0"][series] = {"not_run": f"needs zip_{series}.csv and mha_{series}.csv from both benchmark runs "
                                            "(`make layer2` on the build machine)"}
    flagged = {r["mha"] for r in e0_rows.get("zori", []) if r["flagged"]}
    res["E1"] = e1_rates(files)
    res["E2"] = e2_tracking(files, e0_rows.get("zori"))
    res["E3"] = e3_gap(files, flagged)
    if args.geometry and args.geometry.exists():
        res["E4"] = e4_spatial(files, args.geometry, args.permutations, args.seed, args.k)
        inputs[str(args.geometry)] = c.sha256(args.geometry)
    else:
        res["E4"] = {"not_run": f"needs the MHA polygons ({args.geometry or 'no --geometry given'}; `make geometry`)"}

    args.out.mkdir(parents=True, exist_ok=True)
    for series, rows in e0_rows.items():
        with (args.out / f"mha_{series}_coverage.csv").open("w", newline="", encoding="utf-8") as fh:
            wr = csv.DictWriter(fh, fieldnames=list(rows[0]))
            wr.writeheader()
            for r in rows:
                wr.writerow({k: (f"{v:.6f}" if isinstance(v, float) else v) for k, v in r.items()})
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(report(args.year, base_year, res, files), encoding="utf-8")
    manifest = {
        "node": NODE,
        "generated_at": c.now_utc(),
        "year": args.year,
        "base_year": base_year,
        "build_id": files["grid"]["build_id"],
        "input_sha256": inputs,
        "method": {"flag_composition_effect_at": FLAG, "compared_matches": list(COMPARED),
                   "e2_profile": f"{E2_RANK} {E2_DEPENDENTS}", "crossings": [list(x) for x in CROSSINGS],
                   "e4_k": args.k, "permutations": args.permutations, "seed": args.seed},
        "results": res,
        "outputs": ["change_evidence_manifest.json", args.report.name]
                   + [f"mha_{series}_coverage.csv" for series in e0_rows],
    }
    (args.out / "change_evidence_manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n",
                                                           encoding="utf-8")
    ran = [k for k, v in res.items()
           if "not_run" not in v and not (k == "E0" and all("not_run" in x for x in v.values()))]
    print(f"{TOOL}: {', '.join(ran)} written to {args.out} and {args.report}"
          + (f"; not run: {', '.join(k for k in res if k not in ran)}" if len(ran) < len(res) else ""))


if __name__ == "__main__":
    main()
