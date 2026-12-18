"""B40 (plan P4.8): the year-over-year change evidence, and the evidence collector's year scope."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline" / "qa"))
sys.path.insert(0, str(ROOT / "tools"))
import change_evidence as ce  # noqa: E402
import collect_evidence as coll  # noqa: E402

DELIVERY = ROOT / "delivery" / "2027"


class TestOls(unittest.TestCase):
    def test_slope_and_hc3_match_the_matrix_formula(self):
        import numpy as np
        x = [0.01, 0.03, -0.02, 0.05, 0.00, 0.08, 0.02, -0.01]
        y = [0.02, 0.025, 0.01, 0.04, 0.015, 0.03, 0.03, 0.0]
        got = ce.ols_hc3(x, y)
        X = np.column_stack([np.ones(len(x)), x])
        beta, *_ = np.linalg.lstsq(X, np.array(y), rcond=None)
        e = np.array(y) - X @ beta
        inv = np.linalg.inv(X.T @ X)
        h = np.einsum("ij,jk,ik->i", X, inv, X)
        meat = (X * (e ** 2 / (1 - h) ** 2)[:, None]).T @ X
        cov = inv @ meat @ inv
        self.assertAlmostEqual(got["slope"], round(float(beta[1]), 6))
        self.assertAlmostEqual(got["slope_se_hc3"], round(float(np.sqrt(cov[1, 1])), 6))
        self.assertEqual(got["n"], len(x))

    def test_too_few_points_report_only_n(self):
        self.assertEqual(ce.ols_hc3([1.0, 2.0], [1.0, 2.0]), {"n": 2})


class TestCoverage(unittest.TestCase):
    def test_a_new_zip_moves_the_median_and_is_flagged(self):
        base = {"AA001": {"a": 100.0, "b": 200.0}}
        cur = {"AA001": {"a": 110.0, "b": 220.0, "c": 1000.0}}
        result, rows = ce.e0_coverage(base, cur, {"AA001": 150.0}, {"AA001": 220.0})
        r = rows[0]
        self.assertEqual((r["zips_base"], r["zips_current"], r["zips_common"]), (2, 3, 2))
        self.assertAlmostEqual(r["all_zip_change"], 220 / 150 - 1)
        self.assertAlmostEqual(r["matched_change"], 0.10)
        self.assertTrue(r["flagged"])
        self.assertEqual(result["flagged"], 1)

    def test_same_zips_have_no_composition_effect(self):
        base = {"AA001": {"a": 100.0, "b": 300.0}}
        cur = {"AA001": {"a": 103.0, "b": 309.0}}
        _, rows = ce.e0_coverage(base, cur, {"AA001": 200.0}, {"AA001": 206.0})
        self.assertAlmostEqual(rows[0]["composition_effect"], 0.0)
        self.assertFalse(rows[0]["flagged"])

    def test_an_mha_measured_in_one_window_only_is_listed(self):
        result, _ = ce.e0_coverage({}, {"AA002": {"a": 1.0}}, {}, {"AA002": 1.0})
        self.assertEqual(result["mhas_one_year_only"], ["AA002"])


class TestChainLink(unittest.TestCase):
    """zillow_to_mha.chain_link (plan P4.8): the restated median follows the matched-ZIP change."""

    def setUp(self):
        sys.path.insert(0, str(ROOT / "pipeline" / "benchmarks"))
        import zillow_to_mha
        self.z = zillow_to_mha
        self.tmp = tempfile.TemporaryDirectory()
        folder = Path(self.tmp.name)
        (folder / "zip_zori.csv").write_text("zip,mha,value,months_used\n00001,AA001,110,12\n00002,AA001,220,12\n"
                                             "00003,AA001,1000,12\n00009,BB002,500,12\n", encoding="utf-8")
        (folder / "mha_zori.csv").write_text("mha,zori_median\nAA001,220\nBB002,500\nCC003,\n", encoding="utf-8")
        self.folder = folder

    def tearDown(self):
        self.tmp.cleanup()

    def test_linked_median_is_current_times_the_matched_ratio(self):
        rows = [{"mha": "AA001", "median": 150.0}, {"mha": "BB002", "median": 480.0}, {"mha": "CC003", "median": 90.0},
                {"mha": "DD004", "median": None}]
        zip_values = {"00001": 100.0, "00002": 200.0, "00008": 480.0, "00010": 90.0}
        crosswalk = {"00001": "AA001", "00002": "AA001", "00008": "BB002", "00010": "CC003"}
        link = self.z.chain_link(rows, zip_values, crosswalk, self.folder, "zori")
        a, b, cc, d = rows
        # AA001: common ZIPs 00001 and 00002, medians 150 and 165; 220 x 150 / 165 = 200.
        self.assertAlmostEqual(a["median"], 200.0)
        self.assertEqual((a["median_all_zips"], a["zips_linked"]), (150.0, 2))
        self.assertAlmostEqual(220 / a["median"] - 1, 165 / 150 - 1)   # the change is the matched change
        # BB002 has no ZIP in both windows and CC003 no current median: both keep the all-ZIP median.
        self.assertEqual((b["median"], cc["median"]), (480.0, 90.0))
        self.assertIsNone(d["median"])
        self.assertEqual(link["linked"], 1)
        self.assertEqual(link["kept_all_zip_median"], ["BB002", "CC003"])

    def test_a_missing_current_file_stops_the_stage(self):
        with self.assertRaises(SystemExit):
            self.z.chain_link([], {}, {}, self.folder / "nowhere", "zori")


class TestYearScope(unittest.TestCase):
    def test_a_path_naming_another_year_is_skipped(self):
        self.assertTrue(coll.in_year("data/interim/bah_2027/bah_2027_manifest.json", 2027))
        self.assertTrue(coll.in_year("data/interim/base_2027/benchmarks/mha_zori_manifest.json", 2027))
        self.assertTrue(coll.in_year("data/raw/fetch_manifest.json", 2027))
        self.assertFalse(coll.in_year("data/interim/benchmarks_2026/mha_zori_manifest.json", 2027))
        self.assertFalse(coll.in_year("data/processed/mha_2026_geometry_manifest.json", 2027))
        self.assertTrue(coll.in_year("data/interim/benchmarks_2026/x.json", None))


@unittest.skipUnless((DELIVERY / "change_2027.json").exists(), "delivery/2027 has no change file")
class TestRunOnDelivery(unittest.TestCase):
    """E1-E3 from the committed delivery; E0 and E4 need the build machine and are recorded as not run."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        out = Path(cls.tmp.name)
        subprocess.run([sys.executable, str(ROOT / "pipeline" / "qa" / "change_evidence.py"), "--year", "2027",
                        "--delivery", str(DELIVERY), "--out", str(out), "--report", str(out / "change_2027.md")],
                       check=True, capture_output=True, text=True)
        cls.manifest = json.loads((out / "change_evidence_manifest.json").read_text(encoding="utf-8"))
        cls.report = (out / "change_2027.md").read_text(encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_e1_covers_every_rank_and_dependency_cell(self):
        e1 = self.manifest["results"]["E1"]
        self.assertEqual(len(e1["cells"]), 46)
        self.assertEqual(e1["areas"], 299)
        self.assertEqual(e1["dod_average"]["value"], 0.023)

    def test_e3_rate_and_market_add_up(self):
        for p in self.manifest["results"]["E3"]["profiles"]:
            self.assertLessEqual(p["identity_max_error"], 0.0002, p["profile"])
            a = p["adequacy_ratio_1"]
            self.assertEqual(a["below_current"] - a["below_base"], a["crossed_down"] - a["crossed_up"])

    def test_e4_runs_on_polygons(self):
        """Stand-in squares carrying real 2027 MHA codes: the E4 path end to end, few permutations."""
        import geopandas as gpd
        from shapely.geometry import box
        change = json.loads((DELIVERY / "change_2027.json").read_text(encoding="utf-8"))
        codes = [c for c in sorted(change["areas"]) if change["areas"][c]["match"] == "same"
                 and not c.startswith(("AK", "HI"))][:40]
        g = gpd.GeoDataFrame({"mha": codes}, geometry=[box(-100 + (i % 8), 30 + i // 8, -99.5 + (i % 8), 30.5 + i // 8)
                                                       for i in range(len(codes))], crs="EPSG:4326")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mha.gpkg"
            g.to_file(path, driver="GPKG")
            files = ce.load_delivery(DELIVERY, 2027)
            e4 = ce.e4_spatial(files, path, permutations=99, seed=1, k=4)
        self.assertEqual(set(e4["moran"]), {"bah_change_pct", "adequacy_change"})
        lisa = e4["lisa_adequacy"]
        self.assertEqual(sum(sum(row.values()) for row in lisa["transitions"].values()), lisa["n"])
        self.assertEqual(sum(lisa["base"].values()), lisa["n"])

    def test_steps_without_their_inputs_are_recorded_as_not_run(self):
        self.assertEqual(set(self.manifest["results"]["E0"]), {"zori", "zhvi"})
        self.assertTrue(all("not_run" in v for v in self.manifest["results"]["E0"].values()))
        self.assertIn("not_run", self.manifest["results"]["E4"])
        self.assertIn("Not run", self.report)
        self.assertEqual(self.manifest["node"], "B40")


if __name__ == "__main__":
    unittest.main()
