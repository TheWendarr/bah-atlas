"""
Tests for the BAH-year rollover (tools/set_bah_year.py, `make set-year`).

    python -m unittest discover -s tests -v        (or: make test)

The 2026 out-of-pocket PDF is in the repository, so the parser is checked against the
46 cells the 2026 configs hold (pinned in tests/fixtures/config_2026/). A run against a
temporary copy of the configs checks what is written; the repository's own configs are
never touched.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import set_bah_year as sy  # noqa: E402

PDF_2026 = ROOT / "data" / "raw" / "2026-BAH_OOP_Amounts.pdf"
FIXTURE = ROOT / "tests" / "fixtures" / "config_2026"


def header(months: list[str]) -> str:
    return ",".join(["RegionID", "SizeRank", "RegionName", *[f"{m}-28" for m in months]]) + "\n1,1,80901\n"


class ParseOopTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = sy.pdf_text(PDF_2026)

    def test_the_2026_pdf_gives_every_cell_the_2026_configs_hold(self) -> None:
        table = sy.parse_oop(self.text, 2026)
        std = json.loads((FIXTURE / "housing_standards.json").read_text())["cost_share_monthly"]
        for grade, cell in table.items():
            self.assertEqual(cell, std[grade], grade)
        self.assertEqual(sorted(table), sorted(sy.GRADES_IN_PDF))      # O01E-O03E left out

    def test_another_years_pdf_is_refused(self) -> None:
        with self.assertRaises(SystemExit) as cm:
            sy.parse_oop(self.text, 2027)
        self.assertIn("2027 Basic Allowance for Housing", str(cm.exception))

    def test_a_missing_or_repeated_grade_is_refused(self) -> None:
        with self.assertRaises(SystemExit) as cm:
            sy.parse_oop(self.text.replace("E07 $144 $120", ""), 2026)
        self.assertIn("E7", str(cm.exception))
        with self.assertRaises(SystemExit) as cm:
            sy.parse_oop(self.text + "\nE07 $144 $120\n", 2026)
        self.assertIn("twice", str(cm.exception))

    def test_an_implausible_amount_is_refused(self) -> None:
        with self.assertRaises(SystemExit):
            sy.parse_oop(self.text.replace("E05 $126 $110", "E05 $12600 $110"), 2026)


class WindowTest(unittest.TestCase):
    def test_month_shift_crosses_years(self) -> None:
        self.assertEqual(sy.month_shift("2026-11", -11), "2025-12")
        self.assertEqual(sy.month_shift("2026-01", -1), "2025-12")
        self.assertEqual(sy.month_shift("2025-12", 1), "2026-01")

    def test_the_window_ends_at_the_latest_month_every_zillow_file_has(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            raw = Path(d)
            for s in sy.fs.registry(2027):
                if sy.fs.node_of(s.node_id) in sy.ZILLOW_NODES:
                    months = ["2026-09", "2026-10", "2026-11"]
                    if s.node_id == "A4":
                        months = months[:-1]                     # ZHVI one month behind
                    (raw / s.filename).write_text(header(months))
            with mock.patch.object(sy, "RAW", raw):
                window, latest = sy.zillow_window(sy.fs.registry(2027))
        self.assertEqual(window, "2025-11:2026-10")
        self.assertEqual(len(latest), 11)                         # A3, A4, three A15, six A16

    def test_a_missing_zillow_file_stops(self) -> None:
        with tempfile.TemporaryDirectory() as d, mock.patch.object(sy, "RAW", Path(d)):
            with self.assertRaises(SystemExit) as cm:
                sy.zillow_window(sy.fs.registry(2027))
        self.assertIn("make fetch", str(cm.exception))


class RolloverTest(unittest.TestCase):
    """main() on a temporary copy of the three configs."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        shutil.copy(FIXTURE / "profiles.json", self.d / "profiles.json")
        shutil.copy(FIXTURE / "housing_standards.json", self.d / "housing_standards.json")
        shutil.copy(ROOT / "config" / "ui_text.json", self.d / "ui_text.json")
        self.patches = [mock.patch.object(sy, "PROFILES", self.d / "profiles.json"),
                        mock.patch.object(sy, "STANDARDS", self.d / "housing_standards.json"),
                        mock.patch.object(sy, "UI_TEXT", self.d / "ui_text.json")]
        for p in self.patches:
            p.start()

    def tearDown(self) -> None:
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def load(self, name: str) -> dict:
        return json.loads((self.d / name).read_text(encoding="utf-8"))

    def test_2026_rerun_changes_only_the_window(self) -> None:
        before = {n: (self.d / n).read_text() for n in ("housing_standards.json",)}
        sy.main(["--year", "2026", "--oop", str(PDF_2026), "--window", "2026-01:2026-12", "--verified", "2026-10-17"])
        # Only the verified date differs: the 2026 standards were verified on 24 Oct, the profiles on 17 Oct.
        self.assertEqual((self.d / "housing_standards.json").read_text(),
                         before["housing_standards.json"].replace('"verified": "2026-10-24"\n    }\n  }',
                                                                  '"verified": "2026-10-17"\n    }\n  }'))
        titles = {e["id"]: e["title"] for e in self.load("ui_text.json")["sources"]}
        self.assertEqual((titles["A1"], titles["A5"]),
                         ("BAH rates and ZIP-to-MHA assignments, 2026", "Small Area Fair Market Rents, FY2026 (revised)"))
        prof = self.load("profiles.json")
        self.assertEqual(list(prof)[:5], ["_doc", "version", "bah_year", "benchmark_window", "coverage_target"])
        self.assertEqual(prof["benchmark_window"], "2026-01:2026-12")
        fixture = json.loads((FIXTURE / "profiles.json").read_text())
        self.assertEqual({k: v for k, v in prof.items() if k != "benchmark_window"}, fixture)

    def test_a_file_that_differs_from_the_pinned_pdf_is_refused(self) -> None:
        oop = self.d / "2027-BAH_OOP_Amounts.pdf"
        oop.write_bytes(b"stand-in")
        with self.assertRaises(sy.YearError) as cm:
            sy.main(["--year", "2027", "--oop", str(oop), "--window", "2025-12:2026-11"])
        self.assertIn("differs from the registry", str(cm.exception))
        self.assertEqual(self.load("profiles.json")["bah_year"], 2026)    # nothing written

    def test_a_new_year_rewrites_every_yearly_value(self) -> None:
        text = sy.pdf_text(PDF_2026).replace("2026 Basic Allowance", "2027 Basic Allowance") \
            .replace("E05 $126 $110", "E05 $131 $114")
        oop = self.d / "2027-BAH_OOP_Amounts.pdf"
        oop.write_bytes(b"stand-in")
        # The registry pins the real 2027 PDF; the stand-in is let through by lifting the pin.
        unpinned = {**sy.fs.YEAR_SOURCES[2027]["A12"], "expected_sha256": None}
        with mock.patch.object(sy, "pdf_text", return_value=text), \
                mock.patch.dict(sy.fs.YEAR_SOURCES[2027], {"A12": unpinned}):
            sy.main(["--year", "2027", "--oop", str(oop), "--window", "2025-12:2026-11", "--verified", "2026-12-15"])
        prof, std, ui = self.load("profiles.json"), self.load("housing_standards.json"), self.load("ui_text.json")
        self.assertEqual((prof["bah_year"], std["bah_year"], prof["benchmark_window"]), (2027, 2027, "2025-12:2026-11"))
        self.assertEqual(prof["profiles"][0]["cost_share_monthly"], 131)
        self.assertEqual(std["cost_share_monthly"]["E5"], {"with": 131, "without": 114})
        self.assertEqual(std["cost_share_monthly"]["O9"], std["cost_share_monthly"]["O7"])
        self.assertEqual(prof["cost_share"]["sha256"], std["sources"]["cost_share"]["sha256"])
        self.assertEqual(prof["cost_share"]["artifact"], "data/raw/2027-BAH_OOP_Amounts.pdf")
        self.assertTrue(prof["cost_share"]["values_read"].startswith("E05 with dependents $131 (without $114)"))
        titles = {s["id"]: s for s in ui["sources"]}
        self.assertEqual(titles["A1"]["title"], "BAH rates and ZIP-to-MHA assignments, 2027")
        self.assertEqual(titles["A5"]["title"], "Small Area Fair Market Rents, FY2027")
        self.assertIn("2027-BAH_OOP_Amounts.pdf", titles["A12"]["url"])
        self.assertIn("so 2027 ownership costs", ui["caveats"]["insurance_2022_dollars"]["text"])

    def test_dry_run_writes_nothing(self) -> None:
        before = {p.name: p.read_text() for p in self.d.glob("*.json")}
        sy.main(["--year", "2026", "--oop", str(PDF_2026), "--window", "2026-01:2026-12", "--dry-run"])
        self.assertEqual({p.name: p.read_text() for p in self.d.glob("*.json")}, before)


if __name__ == "__main__":
    unittest.main()
