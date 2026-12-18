"""Tests for the year-over-year change files (B38, B39; data contract section 5d; plan P4).

The 2026 handoff fixture (tests/test_handoff.py) is the year before's delivery. A small
2027 is derived from it so every case in ICD 5d.2 occurs once:

  CO001  same code; ZIP 80902 moved out to CO002        -> boundary_changed (0 in, 1 out)
  CO002  same code; ZIP 80902 moved in                  -> boundary_changed (1 in, 0 out)
  CO003  a code 2026 did not have; takes AK400's ZIP    -> new
  AK400  gone in 2027                                    -> retired, zips_to {CO003: 1}
  ZZ001  County Cost Group                               -> regrouped
  XX001  territory bucket                                -> no_rate

2027 BAH is 2026's x 1.03 (whole dollars), the E-5 cost share rises from 126 to 130, and
the restated baseline costs are the 2027 costs x 0.95, so every view's rate effect is
positive, its market effect negative, and the two add up to its change in adequacy.
"""

from __future__ import annotations

import copy
import csv
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HANDOFF = ROOT / "pipeline" / "handoff"
sys.path.insert(0, str(HANDOFF))
sys.path.insert(0, str(ROOT / "pipeline" / "benchmarks"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

import contract as c  # noqa: E402
import mha_agg  # noqa: E402
import test_handoff as th  # noqa: E402
import validate_handoff as vh  # noqa: E402


def write_json(path: Path, doc: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, separators=(",", ":")) + "\n", encoding="utf-8")


def scaled(block: dict, k: float, places: int) -> dict:
    out = copy.deepcopy(block)
    for key in ("cost", "own_housing"):
        if key in out:
            out[key] = [None if v is None else round(v * k, places) for v in out[key]]
    return out


class Built(th.Fixture):
    """The 2026 fixture handoff as the year before, and a 2027 derived from it."""

    def setUp(self) -> None:
        super().setUp()
        self.build()                                   # 2026 handoff in self.out, with SHA256SUMS
        self.write_sums()
        o, y = self.out, 2027
        g26 = json.loads((o / "grid_2026.json").read_text())
        zg26 = json.loads((o / "zipgrid_2026.json").read_text())
        self.work = Path(self.tmp.name) / "y2027"
        w = self.work
        w.mkdir(parents=True)
        b22 = w / "build_manifest_2027.json"
        b22.write_text('{"node": "B22", "stages": [1]}\n')
        head = c.header(b22, y)

        # Current 2027 grid: AK400 retired, CO003 new (a copy of CO002), BAH x 1.03, E-5 share 130.
        grid = copy.deepcopy(g26)
        grid.update(head)
        grid["cost_share_monthly"]["with"][4] = 130
        areas = {k: v for k, v in g26["areas"].items() if k != "AK400"}
        areas["CO003"] = copy.deepcopy(g26["areas"]["CO002"])
        for a in areas.values():
            a["bah"] = {d: [None if v is None else round(v * 1.03) for v in vals] for d, vals in a["bah"].items()}
        grid["areas"] = dict(sorted(areas.items()))
        # The restated baseline: the same geography, costs x 0.95 (rent and buy, cents kept).
        bgrid = copy.deepcopy(grid)
        for a in bgrid["areas"].values():
            for m in c.MODES:
                a[m] = scaled(a[m], 0.95, 2)

        zips = copy.deepcopy(zg26["zips"])
        zips["80902"]["area"] = "CO002"
        zips["99701"]["area"] = "CO003"
        zipgrid = {**copy.deepcopy(zg26), **head, "zips": zips}
        bzip = copy.deepcopy(zipgrid)
        for e in bzip["zips"].values():
            for m in c.MODES:
                if m in e:
                    e[m] = scaled(e[m], 0.95, 0)

        self.grid, self.zipgrid = grid, zipgrid
        for name, doc in (("grid_2027.json", grid), ("zipgrid_2027.json", zipgrid), ("grid_base.json", bgrid),
                          ("zipgrid_base.json", bzip)):
            write_json(w / name, doc)
        for folder, window in (("bench", "2025-12:2026-11"), ("base_bench", "2024-12:2025-11")):
            for name in ("mha_rent_by_type_manifest.json", "mha_ownership_by_type_manifest.json",
                         "zip_ownership_by_type_manifest.json"):
                write_json(w / folder / name, {"window_months": window})
        cw26 = self.data / "interim" / "bah_2026" / "zip_mha.csv"
        with cw26.open(newline="") as fh:
            rows = list(csv.DictReader(fh))
        for r in rows:
            r["zip"] = r["zip"].zfill(5)
            if r["zip"] == "80902":
                r["mha"] = "CO002"
            if r["zip"] == "99701":
                r["mha"] = "CO003"
        with (w / "zip_mha.csv").open("w", newline="") as fh:
            wr = csv.DictWriter(fh, fieldnames=list(rows[0]))
            wr.writeheader()
            wr.writerows(rows)

    def build_change(self, *extra: str) -> subprocess.CompletedProcess:
        w = self.work
        return subprocess.run(
            [sys.executable, str(HANDOFF / "build_change.py"), "--year", "2027",
             "--grid", str(w / "grid_2027.json"), "--zipgrid", str(w / "zipgrid_2027.json"),
             "--base-grid", str(w / "grid_base.json"), "--base-zipgrid", str(w / "zipgrid_base.json"),
             "--base-bench", str(w / "base_bench"), "--bench", str(w / "bench"),
             "--crosswalk", str(w / "zip_mha.csv"), "--base-delivery", str(self.out),
             "--build-manifest", str(w / "build_manifest_2027.json"), "--out-dir", str(w), *extra],
            capture_output=True, text=True, env={**os.environ, **th.CONFIG_ENV})

    def built(self) -> tuple[dict, dict]:
        p = self.build_change()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return (json.loads((self.work / "change_2027.json").read_text()),
                json.loads((self.work / "zipchange_2027.json").read_text()))


class TestBuildChange(Built):
    def test_matches_retired_and_base(self) -> None:
        ch, zc = self.built()
        self.assertEqual(ch["base"]["bah_year"], 2026)
        self.assertEqual((ch["base"]["window"], ch["current"]["window"]), ("2024-12:2025-11", "2025-12:2026-11"))
        a = ch["areas"]
        self.assertEqual({k: v["match"] for k, v in a.items()},
                         {"CO001": "boundary_changed", "CO002": "boundary_changed", "CO003": "new",
                          "XX001": "no_rate", "ZZ001": "regrouped"})
        self.assertEqual((a["CO001"]["zips_in"], a["CO001"]["zips_out"]), (0, 1))
        self.assertEqual((a["CO002"]["zips_in"], a["CO002"]["zips_out"]), (1, 0))
        self.assertEqual(a["ZZ001"], {"match": "regrouped"})
        self.assertEqual(a["CO003"], {"match": "new"})
        self.assertEqual(ch["retired"], [{"code": "AK400", "name": "FAIRBANKS, AK", "zips_to": {"CO003": 1},
                                          "zips_gone": 0}])
        g26 = json.loads((self.out / "grid_2026.json").read_text())
        self.assertEqual(ch["base_bah"]["AK400"], g26["areas"]["AK400"]["bah"])     # retired areas keep their BAH
        self.assertEqual(ch["base_cost_share_monthly"]["with"][4], 126)
        self.assertEqual(ch["base"]["build_id"], c.sha256(self.out / "build_manifest_2026.json"))
        z = zc["zips"]
        self.assertEqual(z["59001"], {"base_area": "ZZ001"})                          # County Cost Group: BAH only
        self.assertEqual((z["80902"]["base_area"], z["99701"]["base_area"]), ("CO001", "AK400"))
        self.assertEqual(set(z), set(self.zipgrid["zips"]))

    def test_a_baseline_window_not_twelve_months_back_stops(self) -> None:
        for name in ("mha_rent_by_type_manifest.json", "mha_ownership_by_type_manifest.json",
                     "zip_ownership_by_type_manifest.json"):
            write_json(self.work / "base_bench" / name, {"window_months": "2025-01:2025-12"})
        p = self.build_change()
        self.assertEqual(p.returncode, 1)
        self.assertIn("is not the current 2025-12:2026-11 moved back twelve months", p.stdout + p.stderr)

    def test_a_year_before_that_differs_from_its_sums_stops(self) -> None:
        path = self.out / "grid_2026.json"
        path.write_text(path.read_text().replace('"bah_year":2026', '"bah_year": 2026'))
        p = self.build_change()
        self.assertEqual(p.returncode, 1)
        self.assertIn("does not match", p.stdout + p.stderr)


class TestChangeView(Built):
    def test_worked_example_and_decomposition(self) -> None:
        ch, _ = self.built()
        v = c.change_view(self.grid, ch, "CO001", "E5", "with", "th2", "rent")
        # 2026: (2112 + 126) / (2139 x 0.95 = 2032.05) = 1.1014; 2027: (2175 + 130) / 2139 = 1.0776
        self.assertEqual((v["status"], v["match"], v["base"]["bah_monthly"], v["current"]["bah_monthly"]),
                         ("ok", "boundary_changed", 2112, 2175))
        self.assertEqual((v["base"]["adequacy_ratio"], v["current"]["adequacy_ratio"]), (1.1014, 1.0776))
        self.assertEqual((v["bah_change_usd"], v["bah_change_pct"]), (63, 0.0298))
        # rate (2305 - 2238) / 2139 = 0.0313; market 2238 x (1/2139 - 1/2032.05) = -0.0551; sum -0.0238
        self.assertEqual((v["adequacy_change"], v["rate_effect"], v["market_effect"]), (-0.0238, 0.0313, -0.0551))
        self.assertEqual(v["gap_change_usd"], v["current"]["design_gap_usd"] - v["base"]["design_gap_usd"])
        worst = 0.0
        for code in ("CO001", "CO002"):
            for rank in self.grid["ranks"]:
                for dep in c.GRID_DEPENDENTS:
                    for ht in (c.STANDARD, *c.HOME_TYPES):
                        for mode in c.MODES:
                            v = c.change_view(self.grid, ch, code, rank, dep, ht, mode)
                            if v["adequacy_change"] is not None:
                                worst = max(worst, abs(v["rate_effect"] + v["market_effect"] - v["adequacy_change"]))
        self.assertLessEqual(worst, 2e-4)

    def test_cases_without_a_baseline(self) -> None:
        ch, _ = self.built()
        for code, status in (("CO003", "new_area"), ("ZZ001", "regrouped"), ("XX001", "no_rate")):
            v = c.change_view(self.grid, ch, code, "E5", "with", c.STANDARD, "rent")
            self.assertEqual((v["status"], v["base"], v["bah_change_usd"]), (status, None, None), code)
        self.assertEqual(c.change_view(self.grid, ch, "ZZ001", "E5", "with", c.STANDARD, "rent")["current"]["bah_monthly"],
                         round(2112 * 1.03))

    def test_zip_views(self) -> None:
        ch, zc = self.built()
        moved = c.zip_change_view(self.grid, self.zipgrid, ch, zc, "80902", "E5", "with", "th2", "rent")
        # A member arriving in 80902 in 2026 drew CO001's BAH; in 2027, CO002's.
        self.assertEqual((moved["status"], moved["moved"], moved["base_area"], moved["area"]),
                         ("ok", True, "CO001", "CO002"))
        self.assertEqual(moved["bah_change_usd"], self.grid["areas"]["CO002"]["bah"]["with"][4] - 2112)
        stay = c.zip_change_view(self.grid, self.zipgrid, ch, zc, "80901", "E5", "with", "th2", "rent")
        self.assertEqual((stay["status"], stay["moved"]), ("ok", False))
        self.assertLessEqual(abs(stay["rate_effect"] + stay["market_effect"] - stay["adequacy_change"]), 2e-4)
        ccg = c.zip_change_view(self.grid, self.zipgrid, ch, zc, "59001", "E5", "with", c.STANDARD, "buy")
        self.assertEqual((ccg["status"], ccg["bah_change_usd"], ccg["adequacy_change"]),
                         ("bah_only", round(2112 * 1.03) - 2112, None))
        new_zc = copy.deepcopy(zc)
        new_zc["zips"]["80901"]["base_area"] = None
        new = c.zip_change_view(self.grid, self.zipgrid, ch, new_zc, "80901", "E5", "with", "th2", "rent")
        self.assertEqual((new["status"], new["base"], new["bah_change_usd"]), ("new_zip", None, None))


class TestCheckChange(Built):
    def restated(self) -> dict:
        w = self.work
        return {"grid": json.loads((w / "grid_base.json").read_text()),
                "zipgrid": json.loads((w / "zipgrid_base.json").read_text()),
                "window": "2024-12:2025-11", "current_window": "2025-12:2026-11"}

    def check(self, ch: dict, zc: dict) -> vh.Check:
        ck = vh.Check()
        before = vh.load_before(self.out, 2026)
        vh.check_change(ck, 2027, ch, zc, self.grid, self.zipgrid, before, self.restated())
        return ck

    def test_built_files_pass(self) -> None:
        ch, zc = self.built()
        self.assertEqual(self.check(ch, zc).failed, [])

    def test_tampering_is_caught(self) -> None:
        ch, zc = self.built()
        cases = [
            (lambda a, z: a["areas"]["CO001"]["rent"]["cost"].__setitem__(2, 1.0), "CO001 rent: differs from the restated run"),
            (lambda a, z: a["areas"]["ZZ001"].update({"zips_in": 0}), "a regrouped area holds only its match"),
            (lambda a, z: a["areas"]["CO001"].update({"match": "same"}), "zips_in 0, zips_out 1 under same"),
            (lambda a, z: a["base_bah"]["CO001"]["with"].__setitem__(4, 1), "base_bah differs from 2026's B31"),
            (lambda a, z: z["zips"]["80902"].update({"base_area": "CO002"}), "base_area CO002 is not its 2026 area"),
            (lambda a, z: z["zips"]["59001"].update({"rent": {}}), "a County Cost Group ZIP holds only its base_area"),
        ]
        for mutate, message in cases:
            a, z = copy.deepcopy(ch), copy.deepcopy(zc)
            mutate(a, z)
            failed = "\n".join(self.check(a, z).failed)
            self.assertIn(message, failed, message)


class TestValidateMain(th.Fixture):
    """validate_handoff.main() end to end with the change files, on the 2026 fixture treated as
    a change year (FIRST_CHANGE_YEAR patched in this process) over a copy of itself as 2025.
    The restated run equals the build here, so every change is zero; the shape and the wiring
    are what is tested."""

    def test_main_reads_and_checks_the_change_files(self) -> None:
        import build_change
        import contextlib
        import io
        import shutil
        from unittest import mock

        self.build()
        self.write_sums()
        d, out = self.data, self.out
        before = Path(self.tmp.name) / "delivery_2025"
        before.mkdir()
        lines = []
        for node in ("B21", "B22", "B31", "B32"):
            src, dst = out / c.file_names(2026)[node], before / c.file_names(2025)[node]
            shutil.copy(src, dst)
            lines.append(f"{c.sha256(dst)}  {dst.name}")
        (before / "SHA256SUMS").write_text("\n".join(lines) + "\n")
        bench, base = d / "interim" / "benchmarks_2026", d / "interim" / "base_2026"
        shutil.copytree(bench, base / "benchmarks")
        for folder, window in ((bench, "2026-01:2026-12"), (base / "benchmarks", "2025-01:2025-12")):
            for name in ("mha_rent_by_type_manifest.json", "mha_ownership_by_type_manifest.json",
                         "zip_ownership_by_type_manifest.json"):
                m = json.loads((folder / name).read_text())
                write_json(folder / name, {**m, "window_months": window})
        shutil.copy(out / "grid_2026.json", base / "grid_base.json")
        shutil.copy(out / "zipgrid_2026.json", base / "zipgrid_base.json")

        argv = ["build_change.py", "--year", "2026", "--grid", str(out / "grid_2026.json"),
                "--zipgrid", str(out / "zipgrid_2026.json"), "--base-grid", str(base / "grid_base.json"),
                "--base-zipgrid", str(base / "zipgrid_base.json"), "--base-bench", str(base / "benchmarks"),
                "--bench", str(bench), "--crosswalk", str(d / "interim" / "bah_2026" / "zip_mha.csv"),
                "--base-delivery", str(before), "--build-manifest", str(out / "build_manifest_2026.json"),
                "--out-dir", str(out)]
        with mock.patch.object(c, "FIRST_CHANGE_YEAR", 2026), mock.patch.dict(os.environ, th.CONFIG_ENV), \
                mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
            build_change.main()
        ch = json.loads((out / "change_2026.json").read_text())
        self.assertEqual({e["match"] for e in ch["areas"].values()}, {"same", "regrouped", "no_rate"})
        # B21's change block (ICD 6.5), from the repository's wording and scales.
        import build_ui_metadata as bum
        ui_path = out / "ui_metadata_2026.json"
        ui = json.loads(ui_path.read_text())
        problems: list[str] = []
        with mock.patch.object(c, "FIRST_CHANGE_YEAR", 2026):
            ui["change"] = bum.change_block(
                2026, json.loads((ROOT / "config" / "classification.json").read_text()),
                json.loads((ROOT / "config" / "ui_text.json").read_text()),
                {"windows": {"baseline_months": "2025-01:2025-12"}}, "2026-01 to 2026-12", problems)
        self.assertEqual(problems, [])
        ui["change"]["caveats"]["base_rate_temporary"]["areas"] = ["CO002"]     # the fixture has no TX270
        write_json(ui_path, ui)
        names = [n for n in c.file_names(2026).values()] + ["change_2026.json", "zipchange_2026.json"]
        (out / "SHA256SUMS").write_text("".join(f"{c.sha256(out / n)}  {n}\n" for n in names))

        cfg = Path(th.CONFIG_ENV["BAH_CONFIG_DIR"])

        def validate(extra: list[str]) -> tuple[int, str]:
            buf = io.StringIO()
            code = 0
            argv = ["validate_handoff.py", "--year", "2026", "--handoff", str(out), "--data", str(d),
                    "--base-delivery", str(before), "--standards", str(cfg / "housing_standards.json"),
                    "--profiles", str(cfg / "profiles.json"), *extra]
            with mock.patch.object(c, "FIRST_CHANGE_YEAR", 2026), mock.patch.dict(os.environ, th.CONFIG_ENV), \
                    mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(buf), \
                    contextlib.redirect_stderr(buf):
                try:
                    vh.main()
                except SystemExit as e:
                    code = e.code if isinstance(e.code, int) else 1
            return code, buf.getvalue()

        code, text = validate([])
        self.assertEqual(code, 0, text)
        self.assertIn("conforms to the data contract", text)
        # A restated cost that no longer matches its B29 row is caught through the restated run.
        path = base / "benchmarks" / "mha_rent_by_type.csv"
        with path.open(newline="") as fh:
            rd = csv.DictReader(fh)
            fields, rows = rd.fieldnames, list(rd)
        row = next(r for r in rows if r["status"] == "ok")
        row["rent_monthly"] = str(float(row["rent_monthly"]) + 100)
        with path.open("w", newline="") as fh:
            wr = csv.DictWriter(fh, fieldnames=fields)
            wr.writeheader()
            wr.writerows(rows)
        code, text = validate([])
        self.assertEqual(code, 1, text)
        self.assertIn("restated run grid", text)


class TestUiChange(unittest.TestCase):
    """ICD 6.5: B21's change block, built from the repository's wording and scales."""

    def block(self) -> dict:
        import build_ui_metadata as bum
        from unittest import mock
        problems: list[str] = []
        with mock.patch.object(c, "FIRST_CHANGE_YEAR", 2027):
            out = bum.change_block(2027, json.loads((ROOT / "config" / "classification.json").read_text()),
                                   json.loads((ROOT / "config" / "ui_text.json").read_text()),
                                   {"windows": {"baseline_months": "2024-12:2025-11"}}, "2025-12 to 2026-11", problems)
        self.assertEqual(problems, [])
        return out

    def check(self, change: dict) -> list[str]:
        ck = vh.Check()
        vh.check_ui_change(ck, {"change": change, "areas": {"TX270": {}}}, 2027)
        return ck.failed

    def test_the_repository_block_passes(self) -> None:
        b = self.block()
        self.assertEqual((b["base_year"], b["windows"]), (2026, {"base": "2024-12 to 2025-11",
                                                                 "current": "2025-12 to 2026-11"}))
        self.assertEqual([v["id"] for v in b["views"]], list(c.CHANGE_VIEWS))
        self.assertEqual(b["dod_average"]["value"], 0.023)
        self.assertEqual(self.check(b), [])

    def test_gaps_are_caught(self) -> None:
        for mutate, message in (
            (lambda b: b["statuses"].pop("bah_only"), "statuses must be"),
            (lambda b: b["caveats"]["rate_protection"].update({"text": ""}), "caveats must be"),
            (lambda b: b["metrics"]["bah_change_pct"]["colors"].pop(), "metric bah_change_pct is incomplete"),
            (lambda b: b["caveats"]["base_rate_temporary"].update({"areas": ["ZZ999"]}), "names areas not in B20"),
        ):
            b = self.block()
            mutate(b)
            self.assertIn(message, "\n".join(self.check(b)), message)

    def test_a_year_without_change_files_has_no_block(self) -> None:
        import build_ui_metadata as bum
        problems: list[str] = []
        self.assertIsNone(bum.change_block(2026, {}, {}, {}, None, problems))
        self.assertEqual(problems, [])


class TestHelpers(unittest.TestCase):
    def test_shift_window(self) -> None:
        self.assertEqual(mha_agg.shift_window("2025-12:2026-11", -12), "2024-12:2025-11")
        self.assertEqual(mha_agg.shift_window("2026-01:2026-12", -1), "2025-12:2026-11")

    def test_file_names_from_the_first_change_year(self) -> None:
        self.assertNotIn("B38", c.file_names(2026))
        self.assertEqual((c.file_names(2027)["B38"], c.file_names(2027)["B39"]),
                         ("change_2027.json", "zipchange_2027.json"))
        self.assertEqual(list(c.file_names(2027))[-1], "B22")

    def test_runs_in_evidence_and_verify(self) -> None:
        import collect_evidence
        import verify_hashes as vhs
        for mod in (collect_evidence, vhs):
            self.assertEqual(mod.run_of("data/interim/base_2027/benchmarks/mha_zori_manifest.json"), "base_2027")
            self.assertEqual(mod.run_of("data/interim/benchmarks_2027/mha_zori_manifest.json"), "")
        sha = lambda ch: ch * 64                         # noqa: E731
        claims = [vhs.Claim("mha_zori.csv", sha("a"), "x", "output"),
                  vhs.Claim("mha_zori.csv", sha("b"), "y", "output", "base_2027"),
                  vhs.Claim("Zip_zori.csv", sha("c"), "fetch_manifest.json A3.sha256", "output"),
                  vhs.Claim("Zip_zori.csv", sha("c"), "z input_sha256.A3", "input", "base_2027")]
        rep = vhs.Report()
        vhs.check_chain(claims, rep)
        self.assertEqual(rep.failed, [])                 # same name, two runs: two files
        claims.append(vhs.Claim("Zip_zori.csv", sha("d"), "w input_sha256.A3", "input", "base_2027"))
        rep = vhs.Report()
        vhs.check_chain(claims, rep)
        self.assertIn("Zip_zori.csv is recorded with 2 different hashes", "\n".join(rep.failed))


if __name__ == "__main__":
    unittest.main()
