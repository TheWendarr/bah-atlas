"""
contract.py — the Layer 2 -> Layer 3 data contract (docs/data-contract.md) in code.

Every handoff builder (B20, B21, B22, B27, B31, B32, B36) and the validator import their names,
codes and rounding rules from here, so the files and the checks cannot drift
apart. When the ICD changes, this module changes in the same commit, and
SCHEMA_VERSION follows the ICD's versioning rules (section 10).

Stdlib only.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

SCHEMA_VERSION = "1.6.1"
CODE = re.compile(r"^[A-Z]{2}[0-9]{3}$")
ZIP = re.compile(r"^[0-9]{5}$")
CLASSES = ("mha", "ccg", "unknown")
MODES = ("rent", "buy")

# ICD 5.3: value-block fields, by kind, in the order they are written.
DOLLAR_FIELDS = {"bah_monthly", "cost_share_monthly", "cost_monthly", "design_gap_usd", "surplus_usd",
                 "safmr_monthly", "safmr_design_gap_usd", "own_housing_monthly"}
RATIO_FIELDS = {"adequacy_ratio", "coverage_ratio", "design_coverage", "flat95_gap", "safmr_adequacy_ratio"}
COMMON_FIELDS = ["bah_monthly", "cost_share_monthly", "cost_monthly", "adequacy_ratio", "design_gap_usd",
                 "coverage_ratio", "design_coverage", "surplus_usd", "flat95_gap"]
MODE_FIELDS = {
    "rent": COMMON_FIELDS + ["safmr_monthly", "safmr_adequacy_ratio", "safmr_design_gap_usd"],
    "buy": COMMON_FIELDS + ["own_housing_monthly"],
}

# ICD 5.4: status codes by mode, and which fields may be non-null under each.
STATUSES = {
    "rent": ("ok", "no_zori", "ccg_no_benchmark", "no_rate"),
    "buy": ("ok", "piti_only_no_zori", "no_home_value", "ccg_no_benchmark", "no_rate"),
}
# ICD 5c (D36): the ZIP grid (B36) uses the MHA statuses that still apply to one ZIP, plus two of its own.
ZIP_STATUSES = {
    "rent": ("ok", "no_zori", "zip_no_benchmark", "zip_outlier"),
    "buy": ("ok", "piti_only_no_zori", "zip_no_benchmark", "zip_outlier"),
}
ZIP_VALUED = ("ok", "piti_only_no_zori")
# ICD 4b, 5c (1.4.0): the area classes whose ZIP codes B35 tiles and B36 lists. The territory
# bucket (no rate) stays drawn by B7 alone. A County Cost Group ZIP has no benchmark of its own
# (decision N1), so its B36 entry holds only its `area`, and it reads exactly as its group does.
ZIP_AREA_CLASSES = ("mha", "ccg")


def area_class(code: str) -> str:
    """B1's class of an area code (pipeline/ingest/ingest_bah_ascii.py, classify): ZZ### is a
    County Cost Group, XX### the territory bucket, anything else a Military Housing Area."""
    code = code.upper()
    return "ccg" if code.startswith("ZZ") else "unknown" if code.startswith("XX") else "mha"
ALL_STATUSES = ("ok", "no_zori", "piti_only_no_zori", "no_home_value", "ccg_no_benchmark", "no_rate",
                "zip_no_benchmark", "zip_outlier")
NON_NULL = {
    "ok": "all",
    "piti_only_no_zori": "all",
    "no_zori": {"bah_monthly", "cost_share_monthly", "safmr_monthly", "safmr_adequacy_ratio",
                "safmr_design_gap_usd"},
    "no_home_value": {"bah_monthly", "cost_share_monthly"},
    "ccg_no_benchmark": {"bah_monthly", "cost_share_monthly"},
    "no_rate": set(),
    "zip_no_benchmark": {"bah_monthly", "cost_share_monthly"},
    "zip_outlier": {"bah_monthly", "cost_share_monthly"},
}

# ICD 5.5: caveat ids and the level each is attached at.
CAVEATS = {
    "ccg_geometry": "area",
    "outside_cluster_scope": "area",
    "ccg_no_benchmark": "row",
    "utilities_grossed_up": "row",
    "piti_only_no_zori": "row",
    "tax_insurance_locality": "row",
    "tax_state_fallback": "row",
    "insurance_state_fallback": "row",
    "insurance_2022_dollars": "row",
    "type_factor_national": "row",
    "lisa_exploratory": "overlay",
    "zip_bah_constant": "zip",
    "zip_safmr_scaled": "row",
    "zip_tax_insurance": "row",
}

# ICD 7: the hotspot overlay.
B27_VARIABLE = "adequacy_gap"
CLUSTER_CODES = ("HH", "LL", "HL", "LH", "NS")
GI_CLASSES = ("hot", "cold", "ns")
B27_STATUSES = ("tested", "no_value")
P_PLACES = 5          # p-values: the 99,999-permutation resolution is 0.00001 (ICD 1.0.2)
RATIO_PLACES = 4

# ICD 5b: the rank x dependents x home type grid (B31, decisions D18-D20).
GRID_DEPENDENTS = ("with", "without")
HOME_TYPES = ("apt1", "apt2", "th2", "th3", "sfh3", "sfh4")
STANDARD = "standard"                      # the home-type dropdown's default: the grade's DoD standard
GRID_METRICS = ("adequacy_ratio", "design_gap_usd", "coverage_ratio", "surplus_usd")
GRID_CENTS = 2                             # B31 benchmark costs carry cents (ICD 5b.3)
OFF_STANDARD_KEYS = ("label", "short_label", "neutral", "breaks", "class_labels", "ramp_labels")  # ICD 6.2 (D27)
GRID_TITLES = ("rank", "dependents", "home_type", "metric", "mode", "geography")
GEOGRAPHIES = ("mha", "zip")               # ICD 6.1 (D36): the map's two area layers

# ICD 5c (D36): the ZIP view. A ZIP's value outside this band around its MHA's value is left
# out as unusual (status zip_outlier); ZIP costs are whole dollars.
ZIP_BAND = (1 / 3, 3.0)

# ICD 5d (1.5.0, plan P4): the year-over-year change files. The first BAH year with a
# delivered year before it to compare against; a build of an earlier year has no change files.
FIRST_CHANGE_YEAR = 2027
# How a current area is matched to the year before (ICD 5d.2).
#   same              the same code with the same ZIP codes
#   boundary_changed  the same code; ZIP codes moved in or out (zips_in, zips_out)
#   new               a code the year before did not have: no baseline
#   regrouped         a County Cost Group: DTMO regroups them every year, so a code does not
#                     name the same place from one year to the next (option C)
#   no_rate           the territory bucket, which has no rate in either year
CHANGE_MATCHES = ("same", "boundary_changed", "new", "regrouped", "no_rate")
CHANGE_MATCH_CLASS = {"same": "mha", "boundary_changed": "mha", "new": "mha", "regrouped": "ccg",
                      "no_rate": "unknown"}
# The view's own status (ICD 5d.4), next to each year's B31 status.
CHANGE_STATUSES = ("ok", "new_area", "new_zip", "regrouped", "bah_only", "no_rate")
CHANGE_METRICS = ("bah_change_usd", "bah_change_pct", "adequacy_change", "rate_effect", "market_effect",
                  "gap_change_usd")
# ICD 6.5 (1.6.0): B21's `change` block, which the comparison page (P4.9) reads.
CHANGE_SCALES = ("bah_change_usd", "bah_change_pct", "adequacy_change")      # the metrics with a map scale
CHANGE_VIEWS = ("bah_change_usd", "bah_change_pct", "adequacy_ratio", "adequacy_change")  # the "Show" choices
CHANGE_FORMATS = {"bah_change_usd": "usd_change", "bah_change_pct": "pct_change", "adequacy_change": "points"}
CHANGE_CAVEATS = ("rate_protection", "restated_baseline", "dod_average", "boundary_changed",
                  "zip_moved", "zip_regrouped", "base_rate_temporary")
CHANGE_LABELS = ("title", "summary_median", "summary_decreased", "summary_mean", "summary_dod", "rate_effect",
                 "market_effect", "retired_title", "moved_legend", "applies_text")


# ICD 2: the delivered files, by node.
def file_names(year: int) -> dict[str, str]:
    names = {"B7": f"areas_{year}.pmtiles", "B20": f"payload_{year}.json", "B21": f"ui_metadata_{year}.json",
             "B27": f"hotspots_{year}.json", "B31": f"grid_{year}.json", "B32": f"zips_{year}.json",
             "B35": f"zipcodes_{year}.pmtiles", "B36": f"zipgrid_{year}.json"}
    if year >= FIRST_CHANGE_YEAR:
        names.update({"B38": f"change_{year}.json", "B39": f"zipchange_{year}.json"})
    return {**names, "B22": f"build_manifest_{year}.json"}


# --- rounding (ICD 3) -------------------------------------------------------

def _dec(raw: object) -> Decimal | None:
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        raise ValueError(f"{raw!r} is not a number")


def dollars(raw: object) -> int | None:
    """Whole dollars, half away from zero."""
    d = _dec(raw)
    return None if d is None else int(d.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def ratio(raw: object, places: int = RATIO_PLACES) -> float | None:
    """A plain decimal rounded to `places`, half away from zero. A small negative value that
    rounds to zero is 0.0, never -0.0, as the browser's rounding gives (grid.js, round)."""
    d = _dec(raw)
    return None if d is None else float(d.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)) + 0.0


def cents(raw: object) -> float | None:
    """Dollars and cents (B31 benchmark costs), half away from zero."""
    return ratio(raw, GRID_CENTS)


def decimals_of(x: float) -> int:
    """Decimal places in the shortest repr of a float (0.744 -> 3)."""
    s = repr(float(x))
    if "e" in s or "E" in s:
        return len(f"{x:.12f}".rstrip("0").split(".")[1])
    return len(s.split(".")[1].rstrip("0")) if "." in s else 0


# --- the browser formula (ICD 5b.4), the reference the map's code mirrors -------

def grid_view(grid: dict, code: str, rank: str, dependents: str, home_type: str, mode: str) -> dict:
    """One map view computed from B31 alone, exactly as ICD 5b.4 prescribes.

    Returns status, caveats, bah_monthly, cost_share_monthly, cost_monthly and the four
    GRID_METRICS (ratios to 4 places, dollars whole), plus `standard_view`: true when the
    home type is the grade's DoD standard, so the view is the statutory test.

    Rounding follows ICD 5b.4: a blended cost is first rounded to cents; every result is
    rounded from its exact binary value (Decimal(x), not repr), as JavaScript's
    Number.prototype.toFixed and Python's round() do.
    """
    return area_view(grid, grid["areas"][code], rank, dependents, home_type, mode)


def zip_view(grid: dict, zipgrid: dict, zip_code: str, rank: str, dependents: str, home_type: str, mode: str) -> dict:
    """One ZIP's view (ICD 5c.3, D36): the section 5b.4 formula with the ZIP's costs from B36 and
    its area's BAH from B31. BAH is set by area, so every ZIP of an MHA has the same BAH."""
    z = zipgrid["zips"][zip_code]
    if area_class(z["area"]) == "ccg":       # ICD 5c.3 (1.4.0): a County Cost Group ZIP is its group's view
        return area_view(grid, grid["areas"][z["area"]], rank, dependents, home_type, mode)
    area = {"bah": grid["areas"][z["area"]]["bah"], **{m: expand_zip_block(zipgrid, z[m]) for m in MODES}}
    return area_view(grid, area, rank, dependents, home_type, mode)


def expand_zip_block(zipgrid: dict, block: dict) -> dict:
    """A B36 block with its caveat-set indexes replaced by the lists they name (ICD 5c.2)."""
    sets = zipgrid["caveat_sets"]
    return {**block, "caveats": [sets[i] for i in block["caveats"]]}


def area_view(grid: dict, area: dict, rank: str, dependents: str, home_type: str, mode: str) -> dict:
    """The section 5b.4 formula on one entry shaped like a B31 area (bah, rent, buy)."""
    return _parts(grid, area, rank, dependents, home_type, mode)[0]


def _parts(grid: dict, area: dict, rank: str, dependents: str, home_type: str,
           mode: str) -> tuple[dict, int | None, int | None, float | None]:
    """area_view's result, and the unrounded BAH, cost share and blended cost (cents) it came from."""
    i = grid["ranks"].index(rank)
    bah = area["bah"][dependents][i]
    share = grid["cost_share_monthly"][dependents][i]
    block = area[mode]
    std = grid["standards"][dependents][i]
    if home_type == STANDARD:
        parts = [std["lower"]] + ([std["upper"]] if std["upper"] else [])
    else:
        parts = [home_type]
    idx = [grid["home_types"].index(t) for t in parts]
    statuses = [block["status"][j] for j in idx]
    status = next((st for st in statuses if st != "ok"), "ok")
    caveats = sorted({cv for j in idx for cv in block["caveats"][j]}, key=list(CAVEATS).index)
    costs = [block["cost"][j] for j in idx]
    if home_type != STANDARD:
        cost = costs[0]
    elif None in costs:
        cost = None
    elif std["upper"] is None:
        cost = cents(Decimal(costs[0] * (1 + std["share"])))
    else:
        cost = cents(Decimal(costs[0] + std["share"] * (costs[1] - costs[0])))
    if status == "no_rate":                # ICD 5.4: nothing is shown for an area without a rate
        bah = share = None
    lo_anchor = std["upper"] is None and not std["share"]
    out = {"status": status, "caveats": caveats, "bah_monthly": bah, "cost_share_monthly": share,
           "cost_monthly": dollars(Decimal(cost)) if cost is not None else None,
           "standard_view": home_type == STANDARD or (lo_anchor and home_type == std["lower"])}
    if bah is None or cost is None:
        out.update({m: None for m in GRID_METRICS})
        return out, bah, share, cost
    out.update({"adequacy_ratio": ratio(Decimal((bah + share) / cost)),
                "design_gap_usd": dollars(Decimal(bah + share - cost)),
                "coverage_ratio": ratio(Decimal(bah / cost)),
                "surplus_usd": dollars(Decimal(bah - cost))})
    return out, bah, share, cost


# --- the year-over-year change view (ICD 5d.4) ----------------------------------

def base_grid(grid: dict, change: dict) -> dict:
    """The factors of the year before, shaped like B31's top level: its cost shares and its
    DoD standards (B38 carries both), on the current grid's rank and home-type orders."""
    return {"ranks": grid["ranks"], "home_types": grid["home_types"],
            "cost_share_monthly": change["base_cost_share_monthly"], "standards": change["base_standards"]}


def _year_side(view: dict) -> dict:
    keys = ("status", "caveats", "bah_monthly", "cost_share_monthly", "cost_monthly", "adequacy_ratio",
            "design_gap_usd")
    return {k: view[k] for k in keys}


def _change(base: tuple, cur: tuple, base_view: dict, cur_view: dict) -> dict:
    """The section 5d.4 change metrics from each year's unrounded parts (bah, share, cost)."""
    # Plain float arithmetic, then the exact binary result rounded half away from zero, as
    # area_view does: the browser (web/src/change-grid.js) computes the same doubles.
    (_, b26, s26, c26), (_, b27, s27, c27) = base, cur
    out = {m: None for m in CHANGE_METRICS}
    if b26 is not None and b27 is not None:
        out["bah_change_usd"] = b27 - b26
        out["bah_change_pct"] = ratio(Decimal(b27 / b26 - 1)) if b26 else None
    if None in (b26, s26, c26, b27, s27, c27):
        return out
    out["adequacy_change"] = ratio(Decimal(cur_view["adequacy_ratio"] - base_view["adequacy_ratio"]))
    out["rate_effect"] = ratio(Decimal((b27 + s27 - b26 - s26) / c27))
    out["market_effect"] = ratio(Decimal((b26 + s26) * (1 / c27 - 1 / c26)))
    out["gap_change_usd"] = cur_view["design_gap_usd"] - base_view["design_gap_usd"]
    return out


def change_view(grid: dict, change: dict, code: str, rank: str, dependents: str, home_type: str,
                mode: str) -> dict:
    """ICD 5d.4 for one current area: each year's section 5b.4 view and the change between them.

    The baseline is the year before restated (P4-D1 A): its BAH and cost share (B38's base_bah,
    base_cost_share_monthly) against costs from the same download with the window moved back
    twelve months, on the current year's geography (B38 areas[code].rent and .buy). The rate
    effect and the market effect add up to the change in adequacy, apart from rounding.
    """
    entry = change["areas"][code]
    cur = _parts(grid, grid["areas"][code], rank, dependents, home_type, mode)
    out = {"match": entry["match"], "zips_in": entry.get("zips_in", 0), "zips_out": entry.get("zips_out", 0),
           "current": _year_side(cur[0]), "base": None, **{m: None for m in CHANGE_METRICS}}
    if entry["match"] not in ("same", "boundary_changed"):
        out["status"] = {"new": "new_area", "regrouped": "regrouped", "no_rate": "no_rate"}[entry["match"]]
        return out
    base_area = {"bah": change["base_bah"][code], "rent": entry["rent"], "buy": entry["buy"]}
    base = _parts(base_grid(grid, change), base_area, rank, dependents, home_type, mode)
    out.update({"status": "ok", "base": _year_side(base[0]), **_change(base, cur, base[0], cur[0])})
    return out


def zip_change_view(grid: dict, zipgrid: dict, change: dict, zipchange: dict, zip_code: str, rank: str,
                    dependents: str, home_type: str, mode: str) -> dict:
    """ICD 5d.4 for one current ZIP code. BAH is compared with the area the ZIP belonged to the
    year before (B39 base_area), which is what a member arriving there would have drawn. A ZIP
    that is in a County Cost Group now has no benchmark, so it compares BAH alone (bah_only)."""
    z, entry = zipgrid["zips"][zip_code], zipchange["zips"][zip_code]
    cur = _parts(*_zip_area(grid, zipgrid, zip_code), rank, dependents, home_type, mode)
    base_code = entry["base_area"]
    out = {"area": z["area"], "base_area": base_code, "moved": base_code is not None and base_code != z["area"],
           "current": _year_side(cur[0]), "base": None, **{m: None for m in CHANGE_METRICS}}
    if base_code is None:
        out["status"] = "new_zip"
        return out
    bg = base_grid(grid, change)
    if "rent" not in entry:                   # a County Cost Group ZIP now: BAH alone
        base_area = {"bah": change["base_bah"][base_code],
                     **{m: {"cost": [None] * len(HOME_TYPES), "status": ["ccg_no_benchmark"] * len(HOME_TYPES),
                            "caveats": [[] for _ in HOME_TYPES], **({"own_housing": [None] * len(HOME_TYPES)}
                                                                    if m == "buy" else {})} for m in MODES}}
        base = _parts(bg, base_area, rank, dependents, home_type, mode)
        out.update({"status": "bah_only", "base": _year_side(base[0]), **_change(base, cur, base[0], cur[0])})
        return out
    base_area = {"bah": change["base_bah"][base_code], **{m: expand_zip_block(zipchange, entry[m]) for m in MODES}}
    base = _parts(bg, base_area, rank, dependents, home_type, mode)
    out.update({"status": "ok", "base": _year_side(base[0]), **_change(base, cur, base[0], cur[0])})
    return out


def _zip_area(grid: dict, zipgrid: dict, zip_code: str) -> tuple[dict, dict]:
    """(grid, area entry) that zip_view evaluates for one ZIP code."""
    z = zipgrid["zips"][zip_code]
    if area_class(z["area"]) == "ccg":
        return grid, grid["areas"][z["area"]]
    return grid, {"bah": grid["areas"][z["area"]]["bah"], **{m: expand_zip_block(zipgrid, z[m]) for m in MODES}}


# --- research findings (ICD 6.3) ------------------------------------------------

def findings(spatial: dict, regression: dict) -> dict:
    """The H1 and H2 headlines for B21, from the B17-B18 and B19 manifests.

    Built here so B21 and the validator derive the block the same way, with no number
    typed by hand. Coefficients to 4 places, p-values to 5.
    """
    h1, h2 = spatial["headline"], regression["headline"]
    profile1, mode1, variable1 = h1["test"].split()
    profile2, mode2, variable2 = h2["test"].split()
    sample = h2.get("sample_selection") or regression.get("sample_selection") or {}
    predictors = []
    for p in h2["predictors"]:
        alt = p.get("alternative")
        predictors.append({
            "id": p["predictor"], "b": ratio(p["b"]), "p": ratio(p["p"], P_PLACES), "reading": p["reading"],
            "model_form_agrees": p.get("model_form_agrees"),
            "alternative": None if not alt else {"model": alt["model"], "b": ratio(alt["b"]),
                                                 "p": ratio(alt["p"], P_PLACES), "reading": alt["reading"]}})
    return {
        "h1": {"profile": profile1, "mode": mode1, "variable": variable1, "n": h1["n"],
               "moran_i": ratio(h1["moran_I"]), "p_sim": ratio(h1["p_sim"], P_PLACES),
               "clusters": h1["lisa_clusters"], "fdr_significant": h1["lisa_fdr_significant"]},
        "h2": {"profile": profile2, "mode": mode2, "variable": variable2, "n": h2["n"],
               "eligible": sample.get("eligible"), "model": h2["model"], "ols_r2": ratio(h2["ols_r2"]),
               "ambiguous_form": bool(h2.get("ambiguous_form")), "predictors": predictors},
    }


# --- small I/O helpers -------------------------------------------------------

def die(tool: str, msg: str) -> None:
    sys.exit(f"{tool}: {msg}")


def fail_if(problems: list[str], tool: str) -> None:
    if problems:
        print(f"{tool}: FAILED", file=sys.stderr)
        for p in problems[:40]:
            print(f"  - {p}", file=sys.stderr)
        if len(problems) > 40:
            print(f"  ... and {len(problems) - 40} more", file=sys.stderr)
        sys.exit(1)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_csv(path: Path, needed: set[str], tool: str) -> list[dict]:
    if not path.exists():
        die(tool, f"not found: {path}")
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames or not needed <= set(reader.fieldnames):
            die(tool, f"{path.name} needs {sorted(needed)}; found {reader.fieldnames}")
        return list(reader)


def read_json(path: Path, tool: str) -> object:
    if not path.exists():
        die(tool, f"not found: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        die(tool, f"{path} is not valid JSON: {e}")


def write_json(path: Path, data: object) -> None:
    """Compact, key order as built, UTF-8, one trailing newline."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def header(build_manifest: Path, year: int) -> dict:
    """The three fields every handoff JSON file starts with."""
    return {"schema_version": SCHEMA_VERSION, "bah_year": year, "build_id": sha256(build_manifest)}
