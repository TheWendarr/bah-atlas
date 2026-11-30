#!/usr/bin/env python3
"""Keep every raw input a build used, so any published build can be rebuilt.

`make fetch` overwrites the third-party files in data/raw/ under the same names, and
Zillow revises its back history, so a later download cannot rebuild an earlier build.
This tool keeps a private, content-addressed copy of every raw input, and one list per
*vintage* (a published build: `2026` is the capstone build) naming the files it read.

Archive layout (the root comes from --archive or the BAH_ARCHIVE environment variable,
for example a NAS share; it is never inside the repository, because the Zillow and
Freddie Mac files may not be re-posted):

    <archive>/raw/sha256/<first 2 hex>/<sha256><ext>.xz   each file once, xz-compressed
    <archive>/vintages/<vintage>.json                     the files one vintage read
    <archive>/README.txt                                  this layout, for a human reader

Subcommands:

    archive   copy each listed file from data/raw/ into the archive and write the vintage
              list. A file is stored only if its SHA-256 matches the manifest, and only
              after the compressed copy is read back and its hash checked again. Files
              already in the archive are not copied twice. A vintage list, once written,
              is never changed: re-running with the same files is a no-op, and running
              with different files stops.
    restore   rebuild data/raw/ from a vintage list. Every object is checked to exist
              before anything is written, and every restored file is hash-checked.
              A file already present with the right hash is left alone; one with the
              wrong hash stops the run unless --force is given.
    check     decompress every object a vintage list names and check its hash and size,
              without touching data/raw/.

The file list comes from one or more manifests (--manifest, repeatable). Three shapes
are read: a B22 build manifest (`raw_inputs`), the fetch manifest (node -> entry), and a
stage manifest with an `inputs` list (B37's basemap manifest). Inputs that live in the
repository (paths with a folder, such as config/...) are skipped: git keeps those.

Usage:
    export BAH_ARCHIVE=/mnt/bulkstore/bah-atlas-archive
    make archive                 # vintage 2026: the B22 inputs plus the B37 basemap inputs
    make archive-check
    make restore                 # into data/raw/
    python tools/raw_archive.py archive --vintage 2026 \\
        --manifest delivery/2026/build_manifest_2026.json \\
        --manifest docs/evidence/basemap_land_manifest.json

Exit status 1 on any missing file, hash mismatch or conflict. Stdlib only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import lzma
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLOCK = 1 << 20
LIST_SCHEMA = 1

README = """BAH Atlas raw-input archive (written by tools/raw_archive.py in the bah-atlas repo).

raw/sha256/<aa>/<sha256><ext>.xz  one raw input, stored once, named by the SHA-256 of
                                  the uncompressed file (xz-compressed)
vintages/<vintage>.json           the files one published build read: node, file name,
                                  SHA-256, size, source URL, retrieval time, object path

Private: holds third-party files (Zillow, Freddie Mac) that may not be re-posted.
Restore with `make restore VINTAGE=<vintage>` from the repository.
"""


class ArchiveError(Exception):
    """A missing file, a hash mismatch or a conflict. The message says which."""


# --------------------------------------------------------------------------- helpers

def sha256_file(path: Path) -> tuple[str, int]:
    digest, size = hashlib.sha256(), 0
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(BLOCK), b""):
            digest.update(block)
            size += len(block)
    return digest.hexdigest(), size


def sha256_xz(path: Path) -> tuple[str, int]:
    digest, size = hashlib.sha256(), 0
    with lzma.open(path, "rb") as fh:
        for block in iter(lambda: fh.read(BLOCK), b""):
            digest.update(block)
            size += len(block)
    return digest.hexdigest(), size


def object_path(sha: str, filename: str) -> str:
    """Archive-relative path of a file's object, e.g. raw/sha256/ab/ab12...csv.xz."""
    ext = "".join(Path(filename).suffixes[-1:])
    return f"raw/sha256/{sha[:2]}/{sha}{ext}.xz"


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def archive_root(value: str | None) -> Path:
    root = value or os.environ.get("BAH_ARCHIVE")
    if not root:
        raise ArchiveError("no archive location: pass --archive or set BAH_ARCHIVE")
    return Path(root).expanduser()


def rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


# --------------------------------------------------------------------------- manifests

def _entry(node: str | None, filename: str, sha: str, size: int | None,
           url: str | None, retrieved: str | None) -> dict:
    return {"node": node, "filename": filename, "sha256": sha, "bytes": size,
            "source_url": url, "retrieved_at": retrieved}


def entries_from_manifest(path: Path) -> list[dict]:
    """Raw-input entries from a build, fetch or stage manifest (see the module note)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    found: list[dict] = []
    if isinstance(data.get("raw_inputs"), dict):                       # B22 build manifest
        for node, e in data["raw_inputs"].items():
            found.append(_entry(node, e["filename"], e["sha256"], e.get("bytes"),
                                e.get("source_url"), e.get("retrieved_at")))
    elif isinstance(data.get("inputs"), list):                         # stage manifest (B37)
        for e in data["inputs"]:
            name = e.get("file") or e.get("filename")
            if not name or "/" in name or not e.get("node"):
                continue                                               # kept by git
            found.append(_entry(e["node"], name, e["sha256"], e.get("bytes"),
                                e.get("url") or e.get("source_url"), e.get("retrieved_at")))
    else:                                                              # fetch manifest
        for node, e in data.items():
            if isinstance(e, dict) and "filename" in e and "sha256" in e:
                found.append(_entry(e.get("node_id", node), e["filename"], e["sha256"],
                                    e.get("bytes"), e.get("source_url"), e.get("retrieved_at")))
    if not found:
        raise ArchiveError(f"{rel(path)}: no raw inputs found (not a build, fetch or stage manifest)")
    return found


def merge_entries(manifests: list[Path]) -> list[dict]:
    """One entry per file name; the same name with two hashes is a conflict."""
    by_name: dict[str, dict] = {}
    for path in manifests:
        for e in entries_from_manifest(path):
            prior = by_name.get(e["filename"])
            if prior is None:
                by_name[e["filename"]] = e
            elif prior["sha256"] != e["sha256"]:
                raise ArchiveError(
                    f"{e['filename']}: manifests disagree ({prior['sha256'][:12]} vs "
                    f"{e['sha256'][:12]} in {rel(path)})")
            else:                                                      # fill gaps
                for key, value in e.items():
                    if prior.get(key) is None and value is not None:
                        prior[key] = value
    return sorted(by_name.values(), key=lambda e: (e["node"] or "", e["filename"]))


# --------------------------------------------------------------------------- archive

def store(src: Path, sha: str, dest: Path) -> None:
    """Compress src to dest atomically, then read it back and check the hash."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    try:
        with src.open("rb") as fin, lzma.open(part, "wb", preset=6) as fout:
            for block in iter(lambda: fin.read(BLOCK), b""):
                fout.write(block)
        got, _ = sha256_xz(part)
        if got != sha:
            raise ArchiveError(f"{src.name}: compressed copy reads back as {got[:12]}, expected {sha[:12]}")
        os.replace(part, dest)
    finally:
        part.unlink(missing_ok=True)


def cmd_archive(args: argparse.Namespace) -> int:
    root = archive_root(args.archive)
    raw = Path(args.raw)
    entries = merge_entries([Path(m) for m in args.manifest])
    list_path = root / "vintages" / f"{args.vintage}.json"

    # A vintage list never changes once written.
    if list_path.exists():
        old = json.loads(list_path.read_text(encoding="utf-8"))
        old_set = {(f["filename"], f["sha256"]) for f in old["files"]}
        new_set = {(e["filename"], e["sha256"]) for e in entries}
        if old_set != new_set:
            raise ArchiveError(
                f"vintage {args.vintage} is already archived with a different file list "
                f"({rel(list_path)}); a published vintage is never changed")

    # Check every local file before writing anything.
    problems, todo = [], []
    for e in entries:
        e["object"] = object_path(e["sha256"], e["filename"])
        obj = root / e["object"]
        src = raw / e["filename"]
        if obj.exists() and not args.verify_existing:
            continue
        if not src.exists():
            if obj.exists():
                continue
            problems.append(f"missing  {e['node']:<10} {rel(src)}")
            continue
        got, size = sha256_file(src)
        if got != e["sha256"]:
            problems.append(f"MISMATCH {e['node']:<10} {rel(src)}: {got[:12]} on disk, "
                            f"{e['sha256'][:12]} in the manifest (not the file the build read)")
            continue
        if e.get("bytes") is not None and size != e["bytes"]:
            problems.append(f"MISMATCH {e['node']:<10} {rel(src)}: {size} bytes, manifest says {e['bytes']}")
            continue
        e["bytes"] = size
        todo.append((e, src, obj))
    if problems:
        raise ArchiveError("cannot archive vintage " + args.vintage + ":\n  " + "\n  ".join(problems))

    root.mkdir(parents=True, exist_ok=True)
    readme = root / "README.txt"
    if not readme.exists():
        readme.write_text(README, encoding="utf-8")

    stored = 0
    for e, src, obj in todo:
        if obj.exists():
            got, _ = sha256_xz(obj)
            if got != e["sha256"]:
                raise ArchiveError(f"{rel(obj)} is corrupt: reads as {got[:12]}, named for {e['sha256'][:12]}")
            print(f"  kept     {e['node']:<10} {e['filename']}")
            continue
        store(src, e["sha256"], obj)
        stored += 1
        ratio = obj.stat().st_size / max(e["bytes"], 1)
        print(f"  stored   {e['node']:<10} {e['filename']}  ({e['bytes']:,} B, xz {ratio:.0%})")

    if not list_path.exists():
        listing = {
            "schema": LIST_SCHEMA,
            "vintage": args.vintage,
            "archived_at": now(),
            "manifests": [{"file": rel(Path(m)), "sha256": sha256_file(Path(m))[0]} for m in args.manifest],
            "files": entries,
        }
        list_path.parent.mkdir(parents=True, exist_ok=True)
        part = list_path.with_name(list_path.name + ".part")
        part.write_text(json.dumps(listing, indent=1) + "\n", encoding="utf-8")
        os.replace(part, list_path)
        print(f"wrote {list_path}")
    total = sum(e["bytes"] or 0 for e in entries)
    print(f"vintage {args.vintage}: {len(entries)} files, {total / 1e6:.1f} MB; {stored} newly stored")
    return 0


# --------------------------------------------------------------------------- restore / check

def load_list(root: Path, vintage: str) -> list[dict]:
    path = root / "vintages" / f"{vintage}.json"
    if not path.exists():
        raise ArchiveError(f"no vintage list {path}; run `make archive VINTAGE={vintage}` first")
    return json.loads(path.read_text(encoding="utf-8"))["files"]


def preflight(root: Path, files: list[dict]) -> None:
    missing = [f"{f['node']:<10} {f['filename']} -> {f['object']}"
               for f in files if not (root / f["object"]).exists()]
    if missing:
        raise ArchiveError("archive objects missing:\n  " + "\n  ".join(missing))


def cmd_check(args: argparse.Namespace) -> int:
    root = archive_root(args.archive)
    files = load_list(root, args.vintage)
    preflight(root, files)
    bad = []
    for f in files:
        got, size = sha256_xz(root / f["object"])
        ok = got == f["sha256"] and (f.get("bytes") is None or size == f["bytes"])
        print(f"  {'ok ' if ok else 'BAD'}  {f['node']:<10} {f['filename']}")
        if not ok:
            bad.append(f["filename"])
    if bad:
        raise ArchiveError(f"{len(bad)} object(s) fail their hash: {', '.join(bad)}")
    print(f"vintage {args.vintage}: all {len(files)} objects match their SHA-256")
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    root = archive_root(args.archive)
    raw = Path(args.raw)
    files = load_list(root, args.vintage)
    preflight(root, files)

    clash = []
    for f in files:
        dest = raw / f["filename"]
        if dest.exists() and sha256_file(dest)[0] != f["sha256"]:
            clash.append(rel(dest))
    if clash and not args.force:
        raise ArchiveError("these files in data/raw differ from vintage " + args.vintage +
                           " (rerun with FORCE=1 to overwrite):\n  " + "\n  ".join(clash))

    raw.mkdir(parents=True, exist_ok=True)
    restored = 0
    for f in files:
        dest = raw / f["filename"]
        if dest.exists() and rel(dest) not in clash:
            print(f"  present  {f['node']:<10} {f['filename']}")
            continue
        part = dest.with_name(dest.name + ".part")
        digest = hashlib.sha256()
        try:
            with lzma.open(root / f["object"], "rb") as fin, part.open("wb") as fout:
                for block in iter(lambda: fin.read(BLOCK), b""):
                    digest.update(block)
                    fout.write(block)
            if digest.hexdigest() != f["sha256"]:
                raise ArchiveError(f"{f['object']} restores as {digest.hexdigest()[:12]}, "
                                   f"expected {f['sha256'][:12]}")
            os.replace(part, dest)
        finally:
            part.unlink(missing_ok=True)
        restored += 1
        print(f"  restored {f['node']:<10} {f['filename']}")
    print(f"vintage {args.vintage}: {len(files)} files in {rel(raw)} match; {restored} restored")
    return 0


# --------------------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("archive", "restore", "check"):
        p = sub.add_parser(name)
        p.add_argument("--vintage", required=True, help="e.g. 2026 (the capstone build)")
        p.add_argument("--archive", help="archive root (default: $BAH_ARCHIVE)")
        if name != "check":
            p.add_argument("--raw", default=str(ROOT / "data" / "raw"))
    sub.choices["archive"].add_argument("--manifest", action="append", required=True,
                                        help="build, fetch or stage manifest (repeatable)")
    sub.choices["archive"].add_argument("--verify-existing", action="store_true",
                                        help="hash local files even where the object is already archived")
    sub.choices["restore"].add_argument("--force", action="store_true",
                                        help="overwrite files in data/raw that differ")
    args = ap.parse_args(argv)
    try:
        return {"archive": cmd_archive, "restore": cmd_restore, "check": cmd_check}[args.cmd](args)
    except ArchiveError as exc:
        print(f"raw_archive: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
