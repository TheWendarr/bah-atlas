"""Tests for tools/raw_archive.py on synthetic files (stdlib only).

The fixture is a small data/raw with three files, a build manifest naming two of
them, and a stage manifest (the basemap shape) naming the third plus a shared file and
a repository path. Each test checks one rule: hashes are checked before anything is
stored, a vintage list never changes, restore checks before it writes, and so on.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import raw_archive as ra  # noqa: E402


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class RawArchiveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.raw = base / "raw"
        self.raw.mkdir()
        self.store = base / "archive"
        self.files = {
            "rates.zip": b"PK\x03\x04 rates" * 50,
            "zori.csv": b"zip,2026-01\n00001,1500\n" * 400,
            "ne.geojson": b'{"type":"FeatureCollection","features":[]}',
        }
        for name, data in self.files.items():
            (self.raw / name).write_bytes(data)

        self.build = base / "build_manifest_2026.json"
        self.build.write_text(json.dumps({"raw_inputs": {
            "N1": {"filename": "rates.zip", "sha256": sha(self.files["rates.zip"]),
                   "bytes": len(self.files["rates.zip"]), "source_url": "https://example/n1",
                   "retrieved_at": "2026-09-03T00:00:00+00:00"},
            "N2": {"filename": "zori.csv", "sha256": sha(self.files["zori.csv"]),
                   "bytes": len(self.files["zori.csv"]), "source_url": "https://example/n2",
                   "retrieved_at": "2026-10-25T00:00:00+00:00"},
        }}))
        self.stage = base / "basemap_land_manifest.json"
        self.stage.write_text(json.dumps({"node": "S1", "inputs": [
            {"node": "N3", "file": "ne.geojson", "url": "https://example/ne",
             "sha256": sha(self.files["ne.geojson"])},
            {"node": "N1", "file": "rates.zip", "sha256": sha(self.files["rates.zip"])},
            {"file": "config/region.geojson", "sha256": "0" * 64},
        ]}))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_cli(self, *argv: str) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ra.main(list(argv))
        return code, out.getvalue() + err.getvalue()

    def archive(self, *extra: str) -> tuple[int, str]:
        return self.run_cli("archive", "--vintage", "2026", "--archive", str(self.store),
                            "--raw", str(self.raw), "--manifest", str(self.build),
                            "--manifest", str(self.stage), *extra)

    def listing(self) -> dict:
        return json.loads((self.store / "vintages" / "2026.json").read_text())

    # ---------------------------------------------------------------- archive

    def test_archive_stores_each_file_once_and_writes_the_list(self) -> None:
        code, out = self.archive()
        self.assertEqual(code, 0, out)
        files = self.listing()["files"]
        self.assertEqual(sorted(f["filename"] for f in files), sorted(self.files))
        self.assertEqual({f["node"] for f in files}, {"N1", "N2", "N3"})
        n1 = next(f for f in files if f["node"] == "N1")
        self.assertEqual(n1["source_url"], "https://example/n1")  # build manifest wins, gaps filled
        for f in files:
            obj = self.store / f["object"]
            self.assertTrue(obj.name.startswith(f["sha256"]) and obj.name.endswith(".xz"))
            self.assertEqual(ra.sha256_xz(obj)[0], f["sha256"])
        self.assertEqual(len(list(self.store.glob("raw/sha256/*/*.xz"))), 3)
        self.assertFalse(list(self.store.rglob("*.part")))
        self.assertTrue((self.store / "README.txt").exists())

    def test_repository_paths_are_skipped(self) -> None:
        self.archive()
        self.assertNotIn("config/region.geojson", {f["filename"] for f in self.listing()["files"]})

    def test_rerun_is_a_no_op(self) -> None:
        self.archive()
        before = (self.store / "vintages" / "2026.json").read_bytes()
        code, out = self.archive()
        self.assertEqual(code, 0, out)
        self.assertIn("0 newly stored", out)
        self.assertEqual((self.store / "vintages" / "2026.json").read_bytes(), before)

    def test_changed_local_file_stops_before_storing_anything(self) -> None:
        (self.raw / "zori.csv").write_bytes(b"zip,2026-02\n00001,1600\n")  # a later fetch
        code, out = self.archive()
        self.assertEqual(code, 1)
        self.assertIn("MISMATCH", out)
        self.assertIn("not the file the build read", out)
        self.assertFalse(self.store.exists())

    def test_missing_local_file_stops(self) -> None:
        (self.raw / "ne.geojson").unlink()
        code, out = self.archive()
        self.assertEqual(code, 1)
        self.assertIn("missing", out)
        self.assertIn("N3", out)

    def test_already_archived_file_need_not_be_on_disk(self) -> None:
        self.archive()
        (self.raw / "zori.csv").unlink()
        code, out = self.archive()
        self.assertEqual(code, 0, out)

    def test_a_vintage_list_is_never_changed(self) -> None:
        self.archive()
        manifest = json.loads(self.build.read_text())
        new = b"zip,2027-01\n00001,1700\n"
        (self.raw / "zori.csv").write_bytes(new)
        manifest["raw_inputs"]["N2"].update(sha256=sha(new), bytes=len(new))
        self.build.write_text(json.dumps(manifest))
        code, out = self.archive()
        self.assertEqual(code, 1)
        self.assertIn("never changed", out)

    def test_manifests_that_disagree_stop(self) -> None:
        stage = json.loads(self.stage.read_text())
        stage["inputs"][1]["sha256"] = "f" * 64
        self.stage.write_text(json.dumps(stage))
        code, out = self.archive()
        self.assertEqual(code, 1)
        self.assertIn("manifests disagree", out)

    def test_fetch_manifest_shape(self) -> None:
        fetch = Path(self.tmp.name) / "fetch_manifest.json"
        fetch.write_text(json.dumps({"N2": {"node_id": "N2", "filename": "zori.csv",
                                            "sha256": sha(self.files["zori.csv"])}}))
        self.assertEqual([e["node"] for e in ra.entries_from_manifest(fetch)], ["N2"])

    def test_no_archive_location(self) -> None:
        code, out = self.run_cli("check", "--vintage", "2026")
        if code == 0:  # BAH_ARCHIVE set in this environment
            self.skipTest("BAH_ARCHIVE is set")
        self.assertIn("BAH_ARCHIVE", out)

    # ---------------------------------------------------------------- check / restore

    def test_check_passes_then_catches_a_corrupt_object(self) -> None:
        self.archive()
        code, out = self.run_cli("check", "--vintage", "2026", "--archive", str(self.store))
        self.assertEqual(code, 0, out)
        victim = self.store / next(f for f in self.listing()["files"] if f["node"] == "N2")["object"]
        import lzma
        victim.write_bytes(lzma.compress(b"tampered"))
        code, out = self.run_cli("check", "--vintage", "2026", "--archive", str(self.store))
        self.assertEqual(code, 1)
        self.assertIn("zori.csv", out)

    def restore(self, target: Path, *extra: str) -> tuple[int, str]:
        return self.run_cli("restore", "--vintage", "2026", "--archive", str(self.store),
                            "--raw", str(target), *extra)

    def test_restore_rebuilds_raw_exactly(self) -> None:
        self.archive()
        target = Path(self.tmp.name) / "fresh"
        code, out = self.restore(target)
        self.assertEqual(code, 0, out)
        for name, data in self.files.items():
            self.assertEqual((target / name).read_bytes(), data)
        code, out = self.restore(target)
        self.assertIn("0 restored", out)

    def test_restore_refuses_to_overwrite_a_differing_file_without_force(self) -> None:
        self.archive()
        (self.raw / "zori.csv").write_bytes(b"newer download")
        code, out = self.restore(self.raw)
        self.assertEqual(code, 1)
        self.assertIn("FORCE=1", out)
        self.assertEqual((self.raw / "zori.csv").read_bytes(), b"newer download")
        code, out = self.restore(self.raw, "--force")
        self.assertEqual(code, 0, out)
        self.assertEqual((self.raw / "zori.csv").read_bytes(), self.files["zori.csv"])

    def test_restore_checks_every_object_before_writing(self) -> None:
        self.archive()
        obj = self.store / next(f for f in self.listing()["files"] if f["node"] == "N3")["object"]
        obj.unlink()
        target = Path(self.tmp.name) / "fresh"
        code, out = self.restore(target)
        self.assertEqual(code, 1)
        self.assertIn("missing", out)
        self.assertFalse(target.exists() and any(target.iterdir()))


if __name__ == "__main__":
    unittest.main()
