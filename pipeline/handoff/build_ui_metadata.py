#!/usr/bin/env python3
"""
build_ui_metadata.py  (A12 + A13 + A14 + ui_text + B3 + stage manifests + B22 -> B21 UI metadata)

Everything the map needs to label and colour the B20 payload, so no wording or
class break is hard-coded in Layer 3 (data contract section 6): profiles (A12),
the seven map layers with their classes and colours and the cluster legend (A13),
area names (B3), status and caveat texts and source attributions
(config/ui_text.json), the benchmark windows from the stage manifests, the H1 and H2
findings from the B17-B19 manifests, and the
grid block for the rank, dependents, home-type and geography dropdowns with the plain-language
DoD standard for each of the 46 cells (A14, decision D18, ICD 6.1).

    python pipeline/handoff/build_ui_metadata.py --year 2026 \
        --names data/interim/bah_2026/mha_names.csv \
        --coverage-manifest data/interim/metrics_2026/coverage_metrics_manifest.json \
        --tax-manifest data/interim/benchmarks_2026/mha_tax_insurance_manifest.json \
        --spatial-manifest data/interim/spatial_2026/spatial_stats_manifest.json \
        --regression-manifest data/interim/spatial_2026/regression_manifest.json \
        --build-manifest data/processed/handoff/build_manifest_2026.json \
        --out data/processed/handoff/ui_metadata_2026.json

Stops if ui_text.json misses or adds a status code or caveat id the contract does
not list, or if A13 lacks a field the contract requires. Stdlib only.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import contract as c

TOOL = "build_ui_metadata"
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pipeline"))
from configpath import config_file  # noqa: E402
sys.path.insert(0, str(ROOT / "pipeline" / "benchmarks"))
import home_types as ht  # noqa: E402
METRIC_KEYS = ("label", "short_label", "role", "modes", "format", "neutral", "breaks", "colors", "class_labels",
               "ramp_labels")
PROFILE_KEYS = ("id", "label", "role", "pay_grade", "has_dependents", "anchor_dwelling", "anchor_bedrooms",
                "cost_share_monthly")
# ICD 6.5 (1.6.0): a change scale carries what the legend needs, as the map's metrics do.
CHANGE_SCALE_KEYS = ("label", "short_label", "format", "neutral", "breaks", "colors", "class_labels", "ramp_labels")


def change_block(year: int, cls_cfg: dict, text: dict, b22: dict, current: str | None,
                 problems: list[str]) -> dict | None:
    """ICD 6.5: the comparison page's wording, scales and windows (plan P4.9), from 2027."""
    if year < c.FIRST_CHANGE_YEAR:
        return None
    ct, scales = text.get("change") or {}, cls_cfg.get("change_metrics") or {}
    if set(scales) != set(c.CHANGE_SCALES):
        problems.append(f"A13 change_metrics must be exactly {c.CHANGE_SCALES}")
    for mid, m in scales.items():
        lacking = [k for k in CHANGE_SCALE_KEYS if k not in m]
        if lacking:
            problems.append(f"A13 change metric {mid} lacks {lacking}")
        if m.get("format") != c.CHANGE_FORMATS.get(mid):
            problems.append(f"A13 change metric {mid}: format must be {c.CHANGE_FORMATS.get(mid)}")
    if set(ct.get("views") or {}) != set(c.CHANGE_VIEWS) or ct.get("default_view") not in c.CHANGE_VIEWS:
        problems.append(f"ui_text.json change.views must label exactly {c.CHANGE_VIEWS}, with a default among them")
    for kind, have, want, fields in (("status", ct.get("statuses") or {}, c.CHANGE_STATUSES, ("label", "text")),
                                     ("caveat", ct.get("caveats") or {}, c.CHANGE_CAVEATS, ("title", "text"))):
        if set(have) != set(want):
            problems.append(f"ui_text.json change {kind}es must be exactly {want}")
        for k, v in have.items():
            if not all(v.get(f) for f in fields):
                problems.append(f"ui_text.json change {kind} {k} needs {' and '.join(fields)}")
    labels = ct.get("labels") or {}
    lacking = [k for k in c.CHANGE_LABELS if k != "title" and not labels.get(k)]
    if lacking or not ct.get("title"):
        problems.append(f"ui_text.json change needs a title and labels {lacking}")
    dod = ct.get("dod_average") or {}
    if not isinstance(dod.get("value"), (int, float)) or not dod.get("source"):
        problems.append("ui_text.json change.dod_average needs a value and a source")
    base = (b22.get("windows") or {}).get("baseline_months")
    if not base:
        problems.append("B22 records no baseline window: run `make base-benchmarks` before `make handoff`")
    span = (lambda w: w.replace(":", " to ") if w else None)
    return {
        "base_year": year - 1,
        "title": ct.get("title"),
        "windows": {"base": span(base), "current": current},
        "views": [{"id": v, "label": (ct.get("views") or {}).get(v)} for v in c.CHANGE_VIEWS],
        "default_view": ct.get("default_view"),
        "metrics": {mid: {k: scales.get(mid, {}).get(k) for k in CHANGE_SCALE_KEYS} for mid in c.CHANGE_SCALES},
        "statuses": {k: (ct.get("statuses") or {}).get(k) for k in c.CHANGE_STATUSES},
        "caveats": {k: (ct.get("caveats") or {}).get(k) for k in c.CHANGE_CAVEATS},
        "labels": {"title": ct.get("title"), **{k: labels.get(k) for k in c.CHANGE_LABELS if k != "title"}},
        "dod_average": dod,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--names", type=Path, required=True, help="B3 mha_names.csv")
    ap.add_argument("--coverage-manifest", type=Path, required=True, help="B12-B15 manifest (windows)")
    ap.add_argument("--tax-manifest", type=Path, required=True, help="A8 rollup manifest (ACS and FIO years)")
    ap.add_argument("--spatial-manifest", type=Path, required=True, help="B17-B18 manifest (H1 finding)")
    ap.add_argument("--regression-manifest", type=Path, required=True, help="B19 manifest (H2 finding)")
    ap.add_argument("--build-manifest", type=Path, required=True, help="B22, whose hash is the build_id")
    ap.add_argument("--profiles", type=Path, default=config_file("profiles.json"))
    ap.add_argument("--classification", type=Path, default=config_file("classification.json"))
    ap.add_argument("--ui-text", type=Path, default=config_file("ui_text.json"))
    ap.add_argument("--standards", type=Path, default=ht.STANDARDS)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    prof, cls_cfg, text = (c.read_json(p, TOOL) for p in (args.profiles, args.classification, args.ui_text))
    problems: list[str] = []

    statuses, caveats = text.get("statuses", {}), text.get("caveats", {})
    for kind, have, want in (("status code", set(statuses), set(c.ALL_STATUSES)),
                             ("caveat id", set(caveats), set(c.CAVEATS))):
        if have != want:
            problems.append(f"ui_text.json {kind}s differ from the contract: missing {sorted(want - have)}, "
                            f"extra {sorted(have - want)}")
    for code, s in statuses.items():
        if not s.get("label") or not s.get("text"):
            problems.append(f"ui_text.json status {code} needs a label and a text")
    for cid, cv in caveats.items():
        if not cv.get("title") or not cv.get("text"):
            problems.append(f"ui_text.json caveat {cid} needs a title and a text")
    if set(text.get("modes", {})) != set(c.MODES):
        problems.append(f"ui_text.json modes must be exactly {c.MODES}")
    gt = text.get("grid", {})
    if set(gt.get("home_types", {})) != {c.STANDARD, *c.HOME_TYPES}:
        problems.append(f"ui_text.json grid.home_types must label exactly {[c.STANDARD, *c.HOME_TYPES]}")
    if set(gt.get("geographies", {})) != set(c.GEOGRAPHIES):
        problems.append(f"ui_text.json grid.geographies must label exactly {c.GEOGRAPHIES}")
    if gt.get("default_geography", c.GEOGRAPHIES[0]) not in c.GEOGRAPHIES:
        problems.append(f"ui_text.json grid.default_geography must be one of {c.GEOGRAPHIES}")
    if set(gt.get("dependents", {})) != set(c.GRID_DEPENDENTS):
        problems.append(f"ui_text.json grid.dependents must label exactly {c.GRID_DEPENDENTS}")
    notice = gt.get("notice", {})
    off = notice.get("off_standard", "")
    if "{standard}" not in notice.get("standard", "") or "{standard}" not in off or "{home_type}" not in off:
        problems.append("ui_text.json grid.notice needs a 'standard' text with {standard} and an 'off_standard' "
                        "text with {standard} and {home_type}")

    titles = gt.get("titles", {})
    missing_titles = [k for k in c.GRID_TITLES if k not in ("rank", "home_type") and not titles.get(k)]
    if missing_titles:
        problems.append(f"ui_text.json grid.titles lacks {missing_titles}")
    scale = gt.get("off_standard_scale", {})
    if not scale.get("title") or not scale.get("subtitle"):
        problems.append("ui_text.json grid.off_standard_scale needs a title and a subtitle")
    if not text.get("no_data_label"):
        problems.append("ui_text.json needs a no_data_label")

    metrics = {}
    for mid, m in cls_cfg.get("metrics", {}).items():
        missing = [k for k in METRIC_KEYS if k not in m]
        if missing:
            problems.append(f"A13 metric {mid} lacks {missing}")
        metrics[mid] = {k: m.get(k) for k in METRIC_KEYS}
        if mid in c.GRID_METRICS:
            off = m.get("off_standard", {})
            lacking = [k for k in c.OFF_STANDARD_KEYS if k not in off]
            if lacking:
                problems.append(f"A13 metric {mid} off_standard lacks {lacking}")
            metrics[mid]["off_standard"] = {k: off.get(k) for k in c.OFF_STANDARD_KEYS}
    if len(metrics) != 7:
        problems.append(f"A13 has {len(metrics)} metrics; the contract's map has 7 layers")
    c.fail_if(problems, TOOL)

    names = c.read_csv(args.names, {"mha", "name", "mha_class"}, TOOL)
    cov, tax = c.read_json(args.coverage_manifest, TOOL), c.read_json(args.tax_manifest, TOOL)
    win = cov.get("windows", {})
    b8 = win.get("B8") or []

    def span(months: list[str]) -> str | None:
        return f"{months[0]} to {months[-1]}" if months else None

    overrides = text.get("display_names", {})
    unknown = sorted(set(overrides) - {r["mha"] for r in names})
    if unknown:
        print(f"note: display_names for codes not in B3: {unknown}")

    std = ht.load(args.standards)
    labels = gt["home_types"]
    primary = next(p for p in prof["profiles"] if p.get("role") == "primary")
    grid = {
        "ranks": [{"id": g, "label": f"{g[0]}-{g[1:]}"} for g in std["grades"]],
        "dependents": [{"id": d, "label": gt["dependents"][d]} for d in c.GRID_DEPENDENTS],
        "home_types": [{"id": c.STANDARD, "label": labels[c.STANDARD]}] +
                      [{"id": t["id"], "label": labels[t["id"]], "building": t["building"], "bedrooms": t["bedrooms"]}
                       for t in std["home_types"]],
        "default_rank": primary["pay_grade"].upper(),
        "default_dependents": "with" if primary["has_dependents"] else "without",
        "default_home_type": c.STANDARD,
        # ICD 6.1 (D36): the "Show by" control. The view a bare visit opens on comes from
        # ui_text.json (D37: the ZIP view); MHAs when it is not set.
        "geographies": [{"id": g, "label": gt["geographies"][g]} for g in c.GEOGRAPHIES],
        "default_geography": gt.get("default_geography", c.GEOGRAPHIES[0]),
        "metrics": list(c.GRID_METRICS),
        "standards_text": {g: {d: ht.describe(std["standards"][g][d], labels) for d in c.GRID_DEPENDENTS}
                           for g in std["grades"]},
        "notice": notice,
        "titles": {**{k: gt[k] for k in ("rank", "home_type")}, **titles},
        "off_standard_scale": scale,
    }

    meta = {
        **c.header(args.build_manifest, args.year),
        "profiles": [{k: p.get(k) for k in PROFILE_KEYS} for p in prof["profiles"]],
        "default_profile": prof["default_profile"],
        "modes": [{"id": m, "label": text["modes"][m]} for m in c.MODES],
        "metrics": metrics,
        "default_metric": cls_cfg["default_metric"],
        "no_data_color": cls_cfg["no_data_color"],
        "no_data_label": text["no_data_label"],
        "clusters": cls_cfg["clusters"],
        "areas": {r["mha"]: {"name": r["name"], "display_name": overrides.get(r["mha"], r["name"]),
                             "class": r["mha_class"]}
                  for r in sorted(names, key=lambda r: r["mha"])},
        "statuses": {code: statuses[code] for code in c.ALL_STATUSES},
        "caveats": {cid: {**caveats[cid], "level": level} for cid, level in c.CAVEATS.items()},
        "global_caveats": text.get("global_caveats", []),
        "windows": {
            "bah_rates": str(args.year),
            "rent_zillow_zori": span(b8),
            "home_value_zillow_zhvi": span(win.get("B9") or []),
            "mortgage_rate_pmms": (win.get("B11_rate") or "").replace(":", " to ") or None,
            "rent_crosscheck_hud_safmr": cov.get("safmr_vintage")
            or ("FY2026 (revised)" if "2026" in str(win.get("B10", "")) else win.get("B10")),
            "property_tax_acs": tax.get("property_tax", {}).get("acs_period"),
            "insurance_fio": str(tax.get("insurance", {}).get("data_year")),
        },
        "sources": text.get("sources", []),
        "geometry": text.get("geometry", {}),
        "findings": c.findings(c.read_json(args.spatial_manifest, TOOL), c.read_json(args.regression_manifest, TOOL)),
        "grid": grid,
    }
    change = change_block(args.year, cls_cfg, text, c.read_json(args.build_manifest, TOOL),
                          meta["windows"]["rent_zillow_zori"], problems)
    c.fail_if(problems, TOOL)
    if change:
        meta["change"] = change
    c.write_json(args.out, meta)
    print(f"B21 UI metadata: {len(meta['profiles'])} profiles, {len(metrics)} map layers, "
          f"{len(meta['areas'])} area names, {len(meta['statuses'])} statuses, {len(meta['caveats'])} caveats, "
          f"{len(meta['sources'])} sources")
    print(f"  {args.out.stat().st_size / 1024:.0f} KB -> {args.out}")


if __name__ == "__main__":
    main()
