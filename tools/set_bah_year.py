#!/usr/bin/env python3
"""Roll the authored configs over to a new BAH year (stdlib + pypdf).

    make set-year YEAR=2027                          # what the Makefile runs
    python tools/set_bah_year.py --year 2027 --dry-run
    python tools/set_bah_year.py --year 2027 --window 2025-12:2026-11

Every new BAH year changes the same handful of values in three config files. This
writes all of them from the files in data/raw/, so none is typed by hand:

  config/profiles.json (A12)        bah_year; each research profile's cost_share_monthly;
                                    the cost_share citation (title, URL, artifact, SHA-256,
                                    the cells read, verified date); benchmark_window
  config/housing_standards.json     bah_year; cost_share_monthly for every grade with and
  (A14)                             without dependents (O-8 and O-9 from O-7, as before);
                                    the sources.cost_share citation
  config/ui_text.json               the source titles that name the year (A1, A6, A12, A5)
                                    and the A12 address; the year in the insurance caveat

Cost shares come from DTMO's out-of-pocket PDF for the year (A12, registered in
pipeline/fetch/fetch_sources.py), parsed line by line. The run stops unless the PDF's
title names the year and every grade E01-E09, W01-W05 and O01-O07 appears exactly once
with two dollar amounts. The O01E-O03E rows (officers with prior enlisted service) are
not used, as in 2026.

The benchmark window (decision of 14 Dec 2026, from the 2027 build on) is the twelve
months ending at the latest month that every Zillow file the pipeline reads (A3, A4, A15,
A16) contains, so ZORI and ZHVI cover the same months (coverage_metrics checks that).
The window is written into the config rather than worked out at run time, so a rebuild
after Zillow publishes another month still describes the same months; a quarterly update
runs this again. --window sets it by hand.

The files are rewritten with the layout they already use (two-space JSON), so the diff
shows only the values that changed. Run `make check-config` afterwards.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline" / "fetch"))
import fetch_sources as fs  # noqa: E402

PROFILES = ROOT / "config" / "profiles.json"
STANDARDS = ROOT / "config" / "housing_standards.json"
UI_TEXT = ROOT / "config" / "ui_text.json"
RAW = ROOT / "data" / "raw"
ZILLOW_NODES = ("A3", "A4", "A15", "A16")
OOP_ROW = re.compile(r"^\s*([EWO])0?([1-9])(E?)\s+\$\s*([\d,]+)\s+\$\s*([\d,]+)\s*$", re.M)
MONTH_COL = re.compile(r"^(\d{4})-(\d{2})-\d{2}$")
GRADES_IN_PDF = [f"E{n}" for n in range(1, 10)] + [f"W{n}" for n in range(1, 6)] + [f"O{n}" for n in range(1, 8)]


class YearError(SystemExit):
    def __init__(self, msg: str) -> None:
        super().__init__(f"set_bah_year: {msg}")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def pdf_text(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        raise YearError("pypdf is needed to read the out-of-pocket PDF (pip install -r requirements.txt)")
    return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)


def parse_oop(text: str, year: int) -> dict[str, dict[str, int]]:
    """{grade: {"with": dollars, "without": dollars}} for E1-E9, W1-W5, O1-O7."""
    if not re.search(rf"\b{year}\s+Basic Allowance for Housing", text):
        raise YearError(f"the out-of-pocket PDF does not say '{year} Basic Allowance for Housing' in its title; "
                        "is it the right year's file?")
    table: dict[str, dict[str, int]] = {}
    for m in OOP_ROW.finditer(text):
        letter, n, prior_enlisted, with_dep, without_dep = m.groups()
        if prior_enlisted:
            continue
        grade = f"{letter}{n}"
        if grade in table:
            raise YearError(f"grade {grade} appears twice in the out-of-pocket PDF")
        cell = {"with": int(with_dep.replace(",", "")), "without": int(without_dep.replace(",", ""))}
        if not all(20 <= v <= 1000 for v in cell.values()):
            raise YearError(f"{grade} cost share {cell} is outside $20-$1,000; check the PDF")
        table[grade] = cell
    missing = [g for g in GRADES_IN_PDF if g not in table]
    extra = sorted(set(table) - set(GRADES_IN_PDF))
    if missing or extra:
        raise YearError(f"out-of-pocket PDF rows: missing {missing or 'none'}, unexpected {extra or 'none'}")
    return table


def latest_month(path: Path) -> str:
    try:
        with path.open(encoding="utf-8-sig") as f:
            header = f.readline().rstrip("\r\n").split(",")
    except FileNotFoundError:
        shown = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
        raise YearError(f"{shown} is missing; run `make fetch` first")
    months = [f"{m.group(1)}-{m.group(2)}" for m in map(MONTH_COL.match, header) if m]
    if not months:
        raise YearError(f"{path.name} has no YYYY-MM-DD month columns")
    return max(months)


def month_shift(ym: str, delta: int) -> str:
    y, m = map(int, ym.split("-"))
    total = y * 12 + (m - 1) + delta
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def zillow_window(sources: list[fs.Source], months: int = 12) -> tuple[str, dict[str, str]]:
    latest = {s.filename: latest_month(RAW / s.filename)
              for s in sources if fs.node_of(s.node_id) in ZILLOW_NODES}
    end = min(latest.values())
    return f"{month_shift(end, -(months - 1))}:{end}", latest


def write_json(path: Path, data: dict, dry_run: bool) -> bool:
    old = path.read_text(encoding="utf-8")
    new = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if not dry_run and new != old:
        path.write_text(new, encoding="utf-8")
    return new != old


def with_key_after(d: dict, after: str, key: str, value) -> dict:
    """d with key set, placed right after `after` when it is new (keeps the file's order)."""
    if key in d:
        return {**d, key: value}
    out = {}
    for k, v in d.items():
        out[k] = v
        if k == after:
            out[key] = value
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Roll config/profiles.json, housing_standards.json and ui_text.json "
                                             "over to a BAH year.")
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--oop", type=Path, help="the year's DTMO out-of-pocket PDF (default: A12's file in data/raw)")
    ap.add_argument("--window", help="YYYY-MM:YYYY-MM benchmark window (default: the twelve months to the "
                                     "latest month in every Zillow file)")
    ap.add_argument("--verified", default=date.today().isoformat(), help="date recorded as verified (default today)")
    ap.add_argument("--dry-run", action="store_true", help="print what would change, write nothing")
    args = ap.parse_args(argv)

    try:
        sources = fs.registry(args.year)
    except ValueError as e:
        raise YearError(str(e))
    src = {s.node_id: s for s in sources}
    a12, a5 = src["A12"], src["A5"]

    oop = args.oop or RAW / a12.filename
    if not oop.exists():
        raise YearError(f"{oop} is missing. Download it in a browser from {a12.url or a12.landing_url} "
                        f"and save it as data/raw/{a12.filename}")
    digest = sha256(oop)
    if a12.expected_sha256 and digest != a12.expected_sha256:
        raise YearError(f"{oop.name} SHA-256 {digest} differs from the registry's {a12.expected_sha256}")
    table = parse_oop(pdf_text(oop), args.year)

    if args.window:
        window, latest = args.window, {}
    else:
        window, latest = zillow_window(sources)
    m = re.match(r"^(\d{4})-(\d{2}):(\d{4})-(\d{2})$", window)
    if not m or not all(1 <= int(x) <= 12 for x in (m.group(2), m.group(4))) or m.group(1, 2) > m.group(3, 4):
        raise YearError(f"window {window!r} is not YYYY-MM:YYYY-MM with start before end")

    profiles = json.loads(PROFILES.read_text(encoding="utf-8"))
    standards = json.loads(STANDARDS.read_text(encoding="utf-8"))
    ui = json.loads(UI_TEXT.read_text(encoding="utf-8"))

    # A14: every grade, O-8 and O-9 from the grade the config already names (O-7).
    shares = {g: dict(table[g]) for g in GRADES_IN_PDF}
    for grade, source_grade in (standards.get("cost_share_derived") or {}).items():
        shares[grade] = dict(shares[source_grade])
    unknown = [g for g in standards["grades"] if g not in shares]
    if unknown:
        raise YearError(f"housing_standards.json grades without a cost share: {unknown}")
    standards["bah_year"] = args.year
    standards["cost_share_monthly"] = {g: shares[g] for g in standards["grades"]}
    title = f"{args.year} BAH Out-of-Pocket Amounts"
    citation = {"url": a12.url, "artifact": f"data/raw/{a12.filename}", "sha256": digest, "verified": args.verified}
    standards["sources"]["cost_share"] = {**standards["sources"]["cost_share"], "title": title, **citation}

    # A12: the research profiles read their own cells.
    read = []
    for p in profiles["profiles"]:
        cell = shares[p["pay_grade"]]
        p["cost_share_monthly"] = cell["with" if p["has_dependents"] else "without"]
        dep = "with" if p["has_dependents"] else "without"
        other = "without" if p["has_dependents"] else "with"
        code = f"{p['pay_grade'][0]}{int(p['pay_grade'][1:]):02d}"
        read.append(f"{code} {dep} dependents ${cell[dep]} ({other} ${cell[other]})")
    profiles = with_key_after(profiles, "bah_year", "benchmark_window", window)
    profiles["bah_year"] = args.year
    profiles["cost_share"] = {**profiles["cost_share"], "year": args.year,
                              "source": f"Defense Travel Management Office, {title}",
                              **{k: v for k, v in citation.items()},
                              "values_read": "; ".join(read) + "; every cell in config/housing_standards.json"}

    # ui_text: the titles that carry the year, and A12's address.
    titles = {"A1": f"BAH rates and ZIP-to-MHA assignments, {args.year}",
              "A12": f"BAH out-of-pocket amounts, {args.year}",
              "A6": f"BAH rate component breakdown, {args.year}",
              "A5": f"Small Area Fair Market Rents, {a5.vintage}"}
    for entry in ui.get("sources", []):
        if entry.get("id") in titles:
            entry["title"] = titles[entry["id"]]
        if entry.get("id") == "A12" and a12.url:
            entry["url"] = a12.url
    caveat = (ui.get("caveats") or {}).get("insurance_2022_dollars")
    if caveat:
        caveat["text"] = re.sub(r"so \d{4} ownership costs", f"so {args.year} ownership costs", caveat["text"])

    changed = [name for name, path, data in (("config/profiles.json", PROFILES, profiles),
                                             ("config/housing_standards.json", STANDARDS, standards),
                                             ("config/ui_text.json", UI_TEXT, ui))
               if write_json(path, data, args.dry_run)]

    print(f"BAH year {args.year}: out-of-pocket amounts from {oop.name} (sha {digest[:12]}…)")
    for p in profiles["profiles"]:
        print(f"  {p['id']:8} cost share ${p['cost_share_monthly']}")
    print(f"  benchmark window {window}" + (" (set by hand)" if args.window else ""))
    for name, ym in sorted(latest.items()):
        print(f"    latest month {ym}  {name}")
    verb = "would change" if args.dry_run else "changed"
    print(f"{verb}: {', '.join(changed) if changed else 'nothing'}")
    if not args.dry_run and changed:
        print("next: make check-config, then the build (docs/REPRODUCING.md, section 10)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
