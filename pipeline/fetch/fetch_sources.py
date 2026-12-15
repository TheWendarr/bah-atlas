#!/usr/bin/env python3
"""
fetch_sources.py — BAH Atlas Layer 1 source acquisition.

Pulls the external Layer 1 source nodes into the raw data folder, records
provenance (URL, sha256, byte size, retrieval time) into a fetch manifest, and
validates every download loudly so a stale URL or an anti-bot HTML page fails
instead of quietly poisoning the pipeline.

Design decisions (stated so they can be overridden):
  * Stdlib only. No new dependency is added to a supply-chain-sensitive repo;
    urllib does streaming, headers, and redirects fine.
  * Raw sources are immutable. Existing files are never overwritten unless
    --force is passed; each fetch is written atomically via a .part temp file.
  * Provenance over convenience. Every successful pull updates
    fetch_manifest.json. Once a node's sha256 is known, paste it into the
    registry as expected_sha256 and future fetches verify against it, which
    catches silent upstream mutation.
  * Heterogeneous acquisition. Not every node is a direct file download.
    Each source declares how it is obtained; only 'direct' sources with a URL
    are auto-pulled. The rest print actionable instructions and are not
    counted as run failures.

Acquisition classes:
  direct  — stable direct-download URL; auto-pulled. (URL may be None if it
            still needs verification; then it is reported as "action needed".)
  browser — a stable URL whose host refuses scripted clients (HTTP 403). Download
            it once in a web browser and save it under `filename` in data/raw;
            the fetcher then validates it and records its sha256 like any pull.
  manual  — a human retrieval or a modeling decision; cannot be auto-pulled.
  api     — a query API answering one pinned query (year and variables fixed in
            the URL). Auto-pulled like 'direct' when it has a URL; the result is
            saved under `filename` and checksummed. If the API needs a key, it
            is read from the environment variable named in `api_key_env`, added
            to the request only, and never written to the manifest or printed.
  build   — produced by a local build step (e.g. tiling), not a download.

URL verification log (2026-10-03):
  A3, A4  Zillow public_csvs paths, ZIP geography; both resolved.
  A5      HUD FY2026 SAFMR, *revised* release (effective 2026-05-21) chosen
          over the original (effective 2025-10-01); see the note on A5.
  A6      DTMO 2026 BAH Rate Component Breakdown PDF; per-MHA rent% / utilities%.
          travel.dod.mil answers scripted requests with 403, so A6 is 'browser'.
  A5      HUD answers *range* requests with an empty 202; full GETs (what this
          script does) return the xlsx normally.
  A7      Switched from FRED to Freddie Mac's own PMMS_history.csv: FRED silently
          drops scripted requests (curl and urllib both time out with 0 bytes).

URL verification log (2026-10-18):
  A8      Treasury FIO ZIP-level homeowners insurance metrics, 2018-2022 (released
          Jan 2025), linked from Treasury's release bulletin; vendor file name kept.
  A9      Census Data API, ACS 5-year 2020-2024 (vintage 2024, released 29 Jan
          2026), ZCTA geography. The API now refuses requests without a key
          ("A valid key must be included with each data API request").

URL verification log (2026-10-24):
  A15     Zillow publishes single-family and multifamily ZORI at metro level only
          (the ZIP folder holds the all-homes series alone), so A15 is three metro
          files: SFR, MFR and the all-homes series they are divided by. B29 reaches a
          ZIP's metro through the Metro column of the A4 ZIP file (proposed D21).
  A16     ZIP-level ZHVI single-family, condo/co-op and 1-4 bedroom series, same
          path and naming pattern as A4. Filenames from Zillow's published ZIP list;
          the first `make fetch` on the workstation confirms each one.
  Nodes with several files carry a suffix (A15.sfr, A16.br3); `fetch_sources.py
  A15` selects every A15 file.

Filenames follow the vendor's own name where one exists, so files downloaded by
hand earlier are recognised and checksummed instead of downloaded a second time.
  A11     Protomaps daily builds at build.protomaps.com/YYYYMMDD.pmtiles
          (retained ~1 week) -> see pipeline/tiles/build_basemap.sh.

Usage:
  python pipeline/fetch/fetch_sources.py --list     # registry
  python pipeline/fetch/fetch_sources.py            # every auto-pullable source
  python pipeline/fetch/fetch_sources.py A3 A4      # selected nodes
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

# --- configuration you may want to change ------------------------------------

DEFAULT_DEST = Path("data/raw")          # relative to repo root
MANIFEST_NAME = "fetch_manifest.json"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0 Safari/537.36 bah-atlas-fetch/0.2"
)
DEFAULT_TIMEOUT = 120     # seconds per request (Zillow ZIP files are 30-100 MB)
DEFAULT_RETRIES = 3       # retries on transient (network / 5xx) errors
CHUNK = 1 << 16           # 64 KiB streaming chunks


# --- source registry ---------------------------------------------------------

@dataclass
class Source:
    node_id: str
    name: str
    filename: str
    acquisition: str                 # direct | browser | manual | api | build
    url: str | None = None
    landing_url: str | None = None   # human page to verify/resolve the URL
    license: str | None = None
    min_bytes: int = 1024            # loud floor to catch error/empty pages
    expected_sha256: str | None = None
    notes: str = ""
    api_key_env: str | None = None   # env var holding an API key (api sources only)
    vintage: str | None = None       # A5: the HUD release name the benchmark cites
    effective: str | None = None     # A5: the date that release took effect, if HUD gives one


SOURCES: list[Source] = [
    Source(
        node_id="A1",
        name="DTMO BAH ASCII 2026",
        filename="BAH-ASCII-2026.zip",
        acquisition="browser",   # travel.dod.mil refuses scripted clients (see A6)
        url="https://www.travel.dod.mil/Allowances/Basic-Allowance-for-Housing/BAH-Rate-Files-Alt/",
        landing_url="https://www.travel.dod.mil/Allowances/Basic-Allowance-for-Housing/BAH-Rate-Files-Alt/",
        license="U.S. Government work (public domain)",
        min_bytes=100_000,
        notes="Already ingested. Current archive includes temporary TX270 rates "
              "(May 16–Dec 31, 2026); re-pull + re-checksum if your copy predates that.",
    ),
    Source(
        node_id="A2",
        name="Census 2020 ZCTA cartographic boundary (1:500k)",
        filename="cb_2020_us_zcta520_500k.zip",
        acquisition="direct",
        url="https://www2.census.gov/geo/tiger/GENZ2020/shp/cb_2020_us_zcta520_500k.zip",
        landing_url="https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.2020.html",
        license="U.S. Government work (public domain)",
        min_bytes=5_000_000,
        notes="Single 2020 vintage; 1:500k layers were realigned 2023-05-19.",
    ),
    Source(
        node_id="A3",
        name="Zillow ZORI, ZIP-level (smoothed, all homes + multifamily)",
        filename="Zip_zori_uc_sfrcondomfr_sm_month.csv",
        acquisition="direct",
        url="https://files.zillowstatic.com/research/public_csvs/zori/Zip_zori_uc_sfrcondomfr_sm_month.csv",
        landing_url="https://www.zillow.com/research/data/",
        license="Zillow Group, Inc.; free use with attribution (zillow.com/research/data)",
        min_bytes=1_000_000,
        notes="Wide CSV: RegionID, SizeRank, RegionName (ZIP, may lose leading zeros), "
              "RegionType, StateName, State, City, Metro, CountyName, then one column per "
              "month. No bedroom breakdown. Utilities-EXCLUSIVE (gross-up via B5).",
    ),
    Source(
        node_id="A4",
        name="Zillow ZHVI, ZIP-level (all homes, mid-tier, smoothed, SA)",
        filename="Zip_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv",
        acquisition="direct",
        url="https://files.zillowstatic.com/research/public_csvs/zhvi/Zip_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv",
        landing_url="https://www.zillow.com/research/data/",
        license="Zillow Group, Inc.; free use with attribution (zillow.com/research/data)",
        min_bytes=1_000_000,
        notes="Same wide layout as A3. Its Metro column also maps each ZIP to the metro "
              "names of the A15 files (B29). Type and bedroom variants are A16.",
    ),
    Source(
        node_id="A5",
        name="HUD Small Area FMRs FY2026 (revised)",
        filename="fy2026_safmrs_revised.xlsx",
        acquisition="direct",
        url="https://www.huduser.gov/portal/datasets/fmr/fmr2026/fy2026_safmrs_revised.xlsx",
        landing_url="https://www.huduser.gov/portal/datasets/fmr/smallarea/index.html",
        license="U.S. Government work (public domain)",
        min_bytes=100_000,
        vintage="FY2026 (revised)",
        effective="21 May 2026",
        notes="Revised FY2026 SAFMRs, effective 2026-05-21, chosen as the current "
              "authoritative vintage. The original (effective 2025-10-01) is "
              "fy2026_safmrs.xlsx in the same folder; record the choice for temporal "
              "alignment. Utilities-INCLUSIVE, by bedroom count (0-4BR).",
    ),
    Source(
        node_id="A6",
        name="DoD BAH Rate Component Breakdown 2026",
        filename="dod_bah_rate_components_2026.pdf",
        acquisition="browser",
        url="https://www.travel.dod.mil/Portals/119/Documents/BAH/PDF_BAH-Rate-Component-Breakdown/2026-BAH-Rate-Component-Breakdown.pdf",
        landing_url="https://www.travel.dod.mil/Allowances/Basic-Allowance-for-Housing/",
        license="U.S. Government work (public domain)",
        min_bytes=10_000,
        notes="One row per MHA (299): rent and utilities as average % of total housing "
              "cost, rounded to 1%. Parsed into B5 by pipeline/ingest/ingest_rate_components.py.",
    ),
    Source(
        node_id="A12",
        name="DTMO 2026 BAH Out-of-Pocket Amounts (A12 cost_share_monthly)",
        filename="2026-BAH_OOP_Amounts.pdf",
        acquisition="browser",   # travel.dod.mil refuses scripted clients (see A6)
        url="https://www.travel.dod.mil/Portals/119/Documents/BAH/PDF_BAH_OOP_Amounts/2026-BAH_OOP_Amounts.pdf",
        landing_url="https://www.travel.dod.mil/Allowances/Basic-Allowance-for-Housing/",
        license="U.S. Government work (public domain)",
        min_bytes=5_000,
        expected_sha256="375ff25e5e8d0eb5d81f5d427534a672310c35bb745d40b31ceb7ba3c72520c3",
        notes="Member cost share by pay grade, with and without dependents: 5% of the national "
              "mean BAH for the grade. The E05 and O03 with-dependents dollars are copied into "
              "config/profiles.json; this entry checksums the PDF they came from.",
    ),
    Source(
        node_id="A7",
        name="Freddie Mac PMMS weekly history (30-yr and 15-yr fixed)",
        filename="PMMS_history.csv",
        acquisition="direct",
        url="https://www.freddiemac.com/pmms/docs/PMMS_history.csv",
        landing_url="https://www.freddiemac.com/pmms",
        license="Freddie Mac; attribution required (Freddie Mac Primary Mortgage Market Survey)",
        min_bytes=10_000,
        notes="Original publisher, weekly since 1971-04-02. Columns: date (M/D/YYYY), pmms30, "
              "pmms30p (points), pmms15, pmms15p, pmms51, pmms51p, pmms51m, pmms51spread; "
              "blank cells may contain a space. Methodology changed 2022-11-17. FRED's "
              "MORTGAGE30US mirror drops scripted requests, so it is not used.",
    ),
    Source(
        node_id="A8",
        name="Treasury FIO homeowners insurance metrics by ZIP, 2018-2022",
        filename="Supporting_Underlying_Metrics_and_Disclaimer_for_Analyses_of_US_Homeowners_Insurance_Markets_2018-2022.xlsx",
        acquisition="direct",
        url="https://home.treasury.gov/system/files/311/Supporting_Underlying_Metrics_and_Disclaimer_for_Analyses_of_US_Homeowners_Insurance_Markets_2018-2022.xlsx",
        landing_url="https://home.treasury.gov/news/press-releases/jy2791",
        license="U.S. Government work (public domain)",
        min_bytes=100_000,
        notes="Federal Insurance Office, Analyses of U.S. Homeowners Insurance Markets, "
              "2018-2022 (Jan 2025): ZIP-level metrics from the NAIC/state/FIO data call. "
              "Published only for ZIPs with at least 10 insurers and 50 policies. Used as "
              "published, not scaled to 2026 (decision N2). If home.treasury.gov refuses the "
              "script, save the file from a browser under this name; the fetcher then "
              "validates and checksums it. Property tax (the other half of A8) comes from "
              "the A9 ACS pull.",
    ),
    Source(
        node_id="A9",
        name="Census ACS 5-year 2020-2024, ZCTA: real estate taxes, home value, population",
        filename="acs5_2024_zcta.json",
        acquisition="api",
        url="https://api.census.gov/data/2024/acs/acs5?get=B25090_001E,B25079_001E,B01003_001E"
            "&for=zip%20code%20tabulation%20area:*",
        landing_url="https://www.census.gov/data/developers/data-sets/acs-5year.html",
        license="U.S. Government work (public domain)",
        min_bytes=200_000,
        api_key_env="CENSUS_API_KEY",
        notes="Vintage and variables are pinned in the URL. B25090_001E aggregate real estate "
              "taxes paid and B25079_001E aggregate value, both for owner-occupied housing "
              "units (A8 property tax: effective rate = taxes / value); B01003_001E total "
              "population (A9 urbanicity, B24). Free key: api.census.gov/data/key_signup.html; "
              "export CENSUS_API_KEY=... before `make fetch`.",
    ),
    Source(
        node_id="A15.sfr",
        name="Zillow ZORI, metro-level, single-family (smoothed)",
        filename="Metro_zori_uc_sfr_sm_month.csv",
        acquisition="direct",
        url="https://files.zillowstatic.com/research/public_csvs/zori/Metro_zori_uc_sfr_sm_month.csv",
        landing_url="https://www.zillow.com/research/data/",
        license="Zillow Group, Inc.; free use with attribution (zillow.com/research/data)",
        min_bytes=100_000,
        notes="D19 building-type factor for single-family homes: metro SFR ZORI / metro all-homes ZORI (A15.all). Metro level only (see the 2026-10-24 log). Third-party: listed by URL and SHA-256, not redistributed.",
    ),
    Source(
        node_id="A15.mfr",
        name="Zillow ZORI, metro-level, multifamily (smoothed)",
        filename="Metro_zori_uc_mfr_sm_month.csv",
        acquisition="direct",
        url="https://files.zillowstatic.com/research/public_csvs/zori/Metro_zori_uc_mfr_sm_month.csv",
        landing_url="https://www.zillow.com/research/data/",
        license="Zillow Group, Inc.; free use with attribution (zillow.com/research/data)",
        min_bytes=100_000,
        notes="D19 building-type factor for apartments: metro MFR ZORI / metro all-homes ZORI (A15.all). Metro level only. Third-party: not redistributed.",
    ),
    Source(
        node_id="A15.all",
        name="Zillow ZORI, metro-level, all homes plus multifamily (smoothed)",
        filename="Metro_zori_uc_sfrcondomfr_sm_month.csv",
        acquisition="direct",
        url="https://files.zillowstatic.com/research/public_csvs/zori/Metro_zori_uc_sfrcondomfr_sm_month.csv",
        landing_url="https://www.zillow.com/research/data/",
        license="Zillow Group, Inc.; free use with attribution (zillow.com/research/data)",
        min_bytes=100_000,
        notes="Denominator of the A15 type ratios, at the same geography as A15.sfr and A15.mfr; the row RegionType 'country' is the national fallback. Third-party: not redistributed.",
    ),
    Source(
        node_id="A16.sfr",
        name="Zillow ZHVI, ZIP-level, single-family (mid-tier, smoothed, SA)",
        filename="Zip_zhvi_uc_sfr_tier_0.33_0.67_sm_sa_month.csv",
        acquisition="direct",
        url="https://files.zillowstatic.com/research/public_csvs/zhvi/Zip_zhvi_uc_sfr_tier_0.33_0.67_sm_sa_month.csv",
        landing_url="https://www.zillow.com/research/data/",
        license="Zillow Group, Inc.; free use with attribution (zillow.com/research/data)",
        min_bytes=1_000_000,
        notes="D19 buy-mode building-type factor: SFR ZHVI / all-homes ZHVI (A4) per ZIP. Third-party: not redistributed.",
    ),
    Source(
        node_id="A16.condo",
        name="Zillow ZHVI, ZIP-level, condo/co-op (mid-tier, smoothed, SA)",
        filename="Zip_zhvi_uc_condo_tier_0.33_0.67_sm_sa_month.csv",
        acquisition="direct",
        url="https://files.zillowstatic.com/research/public_csvs/zhvi/Zip_zhvi_uc_condo_tier_0.33_0.67_sm_sa_month.csv",
        landing_url="https://www.zillow.com/research/data/",
        license="Zillow Group, Inc.; free use with attribution (zillow.com/research/data)",
        min_bytes=1_000_000,
        notes="D19 buy-mode factor for apartments: condo/co-op ZHVI / all-homes ZHVI (A4) per ZIP. Third-party: not redistributed.",
    ),
    Source(
        node_id="A16.br1",
        name="Zillow ZHVI, ZIP-level, 1 bedroom (mid-tier, smoothed, SA)",
        filename="Zip_zhvi_bdrmcnt_1_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv",
        acquisition="direct",
        url="https://files.zillowstatic.com/research/public_csvs/zhvi/Zip_zhvi_bdrmcnt_1_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv",
        landing_url="https://www.zillow.com/research/data/",
        license="Zillow Group, Inc.; free use with attribution (zillow.com/research/data)",
        min_bytes=1_000_000,
        notes="D19 buy-mode bedroom ratio, n BR / 2 BR per ZIP. Third-party: not redistributed.",
    ),
    Source(
        node_id="A16.br2",
        name="Zillow ZHVI, ZIP-level, 2 bedrooms (mid-tier, smoothed, SA)",
        filename="Zip_zhvi_bdrmcnt_2_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv",
        acquisition="direct",
        url="https://files.zillowstatic.com/research/public_csvs/zhvi/Zip_zhvi_bdrmcnt_2_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv",
        landing_url="https://www.zillow.com/research/data/",
        license="Zillow Group, Inc.; free use with attribution (zillow.com/research/data)",
        min_bytes=1_000_000,
        notes="D19 buy-mode bedroom ratio denominator. Third-party: not redistributed.",
    ),
    Source(
        node_id="A16.br3",
        name="Zillow ZHVI, ZIP-level, 3 bedrooms (mid-tier, smoothed, SA)",
        filename="Zip_zhvi_bdrmcnt_3_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv",
        acquisition="direct",
        url="https://files.zillowstatic.com/research/public_csvs/zhvi/Zip_zhvi_bdrmcnt_3_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv",
        landing_url="https://www.zillow.com/research/data/",
        license="Zillow Group, Inc.; free use with attribution (zillow.com/research/data)",
        min_bytes=1_000_000,
        notes="D19 buy-mode bedroom ratio, n BR / 2 BR per ZIP. Third-party: not redistributed.",
    ),
    Source(
        node_id="A16.br4",
        name="Zillow ZHVI, ZIP-level, 4 bedrooms (mid-tier, smoothed, SA)",
        filename="Zip_zhvi_bdrmcnt_4_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv",
        acquisition="direct",
        url="https://files.zillowstatic.com/research/public_csvs/zhvi/Zip_zhvi_bdrmcnt_4_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv",
        landing_url="https://www.zillow.com/research/data/",
        license="Zillow Group, Inc.; free use with attribution (zillow.com/research/data)",
        min_bytes=1_000_000,
        notes="D19 buy-mode bedroom ratio, n BR / 2 BR per ZIP. Third-party: not redistributed.",
    ),
    # A10 (BEA Regional Price Parities) was scrapped with B25 on 18 Oct 2026 (reduced H2, D8),
    # so it has no entry: listed here, every `make fetch` reported it as action needed.
    Source(
        node_id="A11",
        name="Protomaps basemap (OSM-derived)",
        filename="(build)",
        acquisition="build",
        landing_url="https://docs.protomaps.com/basemaps/downloads",
        license="ODbL; OpenStreetMap attribution required",
        notes="Run `make basemap` (pipeline/tiles/build_basemap.sh): pmtiles-extracts a "
              "region from a daily planet build at build.protomaps.com/YYYYMMDD.pmtiles "
              "into data/processed/basemap.pmtiles. Not a raw-folder download.",
    ),
]

# The registry above is the 2026 build's. Four sources change with the BAH year: the DTMO
# rate release (A1), its rate component breakdown (A6), its out-of-pocket amounts (A12)
# and the HUD SAFMR vintage that runs over the same months (A5). YEAR_SOURCES holds what
# differs for each later year; registry(year) applies it. Add a year here, then run
# `make set-year YEAR=<year>` (tools/set_bah_year.py) to roll the configs over.
BASE_YEAR = 2026
DTMO_DOCS = "https://www.travel.dod.mil/Portals/119/Documents/BAH"
YEAR_SOURCES: dict[int, dict[str, dict]] = {
    2027: {
        "A1": dict(
            name="DTMO BAH ASCII 2027",
            filename="BAH-ASCII-2027.zip",
            expected_sha256="3a614de79ecb337c058c693619eec4023111b4cadab44a3b1c28c3a14dcefea7",
            notes="2027 rates, effective 1 Jan 2027 (released 10 Dec 2026). Save the ASCII "
                  "zip from the BAH rate files page under this name.",
        ),
        "A5": dict(
            name="HUD Small Area FMRs FY2027",
            filename="FY27_safmrs.xlsx",
            url="https://www.huduser.gov/portal/datasets/fmr/fmr2027/FY27_safmrs.xlsx",
            vintage="FY2027",
            effective=None,
            expected_sha256=None,
            notes="FY2027 SAFMRs (HUD fiscal year Oct 2026 to Sep 2027), the vintage in force "
                  "through most of the 2027 BAH year. Utilities-INCLUSIVE, by bedroom count "
                  "(0-4BR). If HUD posts a revised FY2027 file, switch to it and record why.",
        ),
        "A6": dict(
            name="DoD BAH Rate Component Breakdown 2027",
            filename="dod_bah_rate_components_2027.pdf",
            url=f"{DTMO_DOCS}/PDF_BAH-Rate-Component-Breakdown/2027-BAH-Rate-Component-Breakdown.pdf",
            expected_sha256="5c468f5d0ab7573f257b1ed63ce09f01ac1a8a6607530c5193c835ac5acf304f",
            notes="Address follows the 2026 pattern (unverified: travel.dod.mil refuses scripts); "
                  "if it moved, save the PDF from the BAH page under this name.",
        ),
        "A12": dict(
            name="DTMO 2027 BAH Out-of-Pocket Amounts (A12 cost_share_monthly)",
            filename="2027-BAH_OOP_Amounts.pdf",
            url=f"{DTMO_DOCS}/PDF_BAH_OOP_Amounts/2027-BAH_OOP_Amounts.pdf",
            expected_sha256="6d7edf325ff3510d9882bef823521bc6d0ddf40fbe00110a6f761f824625d3b1",
            notes="Member cost share by pay grade, with and without dependents. "
                  "`make set-year` reads every cell from this PDF into config/profiles.json "
                  "and config/housing_standards.json.",
        ),
    },
}


def years() -> list[int]:
    return [BASE_YEAR, *sorted(YEAR_SOURCES)]


def registry(year: int = BASE_YEAR) -> list[Source]:
    """The source registry for one BAH year: SOURCES with that year's A1, A5, A6 and A12."""
    if year == BASE_YEAR:
        return list(SOURCES)
    if year not in YEAR_SOURCES:
        raise ValueError(f"no sources registered for BAH year {year} (known: {', '.join(map(str, years()))}); "
                         "add it to YEAR_SOURCES in pipeline/fetch/fetch_sources.py")
    changes = YEAR_SOURCES[year]
    return [replace(s, **changes[s.node_id]) if s.node_id in changes else s for s in SOURCES]


# --- helpers -----------------------------------------------------------------

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def human(n: int) -> str:
    x = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if x < 1024 or unit == "GB":
            return f"{x:.1f} {unit}" if unit != "B" else f"{int(x)} B"
        x /= 1024
    return f"{x:.1f} GB"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def looks_like_html(head: bytes) -> bool:
    sniff = head[:512].lstrip().lower()
    return sniff.startswith(b"<!doctype html") or sniff.startswith(b"<html") or b"<head" in sniff[:200]


def redact(text: str, source: Source) -> str:
    """Remove an API key from anything that may be printed or recorded."""
    key = os.environ.get(source.api_key_env or "", "").strip()
    if not key:
        return text
    # request_url() sends the key URL-quoted, so an error that echoes the URL can hold either form.
    for form in {key, urllib.parse.quote(key)}:
        text = text.replace(form, "REDACTED")
    return text


def request_url(source: Source) -> str:
    """The URL actually requested: the registry URL plus the API key, if one is needed."""
    if not source.api_key_env:
        return source.url
    key = os.environ.get(source.api_key_env, "").strip()
    if not key:
        raise RuntimeError(f"needs an API key: set {source.api_key_env} (see the A9 notes)")
    return f"{source.url}&key={urllib.parse.quote(key)}"


def validate_file(path: Path, source: Source) -> tuple[bool, str]:
    size = path.stat().st_size
    if size < source.min_bytes:
        return False, f"too small ({human(size)} < floor {human(source.min_bytes)}) — likely an error page"
    with path.open("rb") as f:
        head = f.read(1024)
    if looks_like_html(head):
        return False, "content is HTML, not the expected file — URL is stale or blocked"
    # The file type comes from the registry name: a fresh download is checked while it
    # is still the .part temp file, whose own suffix says nothing about its content.
    ext = Path(source.filename).suffix.lower()
    if ext in (".zip", ".xlsx"):
        if not zipfile.is_zipfile(path):
            return False, "not a valid zip/xlsx container"
    elif ext == ".pdf":
        if not head.startswith(b"%PDF"):
            return False, "missing %PDF header"
    elif ext == ".csv":
        first_line = head.split(b"\n", 1)[0]
        if b"," not in first_line:
            return False, "first line has no commas — not a CSV"
    elif ext == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return False, "not valid JSON — the API answered with an error page"
        if source.acquisition == "api" and not (
                isinstance(data, list) and len(data) > 1 and isinstance(data[0], list) and data[0]):
            return False, "not a Census-style table (a header row followed by data rows)"
    return True, "ok"


# --- download ----------------------------------------------------------------

class IncompleteDownload(OSError):
    """The connection closed before the whole body arrived."""


def _stream_to(url: str, tmp: Path, timeout: int) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp, tmp.open("wb") as out:
        # Some CDNs (Zillow's included) can serve objects gzip-encoded even when the
        # client did not ask; urllib does not decode that, so do it here.
        body = resp
        encoding = (resp.headers.get("Content-Encoding") or "").lower()
        if encoding == "gzip":
            body = gzip.GzipFile(fileobj=resp)
        received = 0
        while True:
            chunk = body.read(CHUNK)
            if not chunk:
                break
            out.write(chunk)
            received += len(chunk)
        # A read in chunks returns short, with no error, when the server drops the connection
        # part-way. The file would then be a valid-looking CSV with rows missing, and its
        # SHA-256 would be recorded as the source. Content-Length says how much was promised.
        # (It counts encoded bytes, so it is not compared for a gzip body: a cut-off gzip
        # stream fails to decode, and that error is retried like any other.)
        declared = resp.headers.get("Content-Length") or ""
        if not encoding and declared.isdigit() and received != int(declared):
            raise IncompleteDownload(f"connection closed after {human(received)} of {human(int(declared))}")


def download_direct(source: Source, dest_dir: Path, *, force: bool,
                    timeout: int, retries: int) -> dict:
    """Return a manifest record dict, or raise on failure."""
    target = dest_dir / source.filename
    tmp = target.with_suffix(target.suffix + ".part")

    if target.exists() and not force:
        digest = sha256_file(target)
        if source.expected_sha256 and digest != source.expected_sha256:
            raise RuntimeError(
                f"cached file sha256 {digest[:12]}… != expected {source.expected_sha256[:12]}…"
            )
        ok, reason = validate_file(target, source)
        if not ok:
            raise RuntimeError(f"existing {target.name} failed validation: {reason} "
                               "(delete it or re-run with --force)")
        mtime = datetime.fromtimestamp(target.stat().st_mtime, timezone.utc)
        return {
            "status": "cached", "node_id": source.node_id, "name": source.name,
            "filename": source.filename, "source_url": source.url,
            "sha256": digest, "bytes": target.stat().st_size,
            # Not downloaded by this run: the file's modification time is the best
            # available retrieval date (an earlier manifest record is kept instead).
            "retrieved_at": mtime.isoformat(timespec="seconds"),
            "retrieved_at_basis": "file mtime", "license": source.license,
        }

    url = request_url(source)
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            _stream_to(url, tmp, timeout)
            break
        except urllib.error.HTTPError as e:
            if 400 <= e.code < 500:
                tmp.unlink(missing_ok=True)
                raise RuntimeError(redact(f"HTTP {e.code} {e.reason} — check the URL"
                                          f"{' and the API key' if source.api_key_env else ''}", source)) from None
            last_err = e
        except (OSError, http.client.HTTPException, EOFError) as e:
            # OSError covers URLError, timeouts, resets while the body streams and a
            # cut-off download; EOFError is a gzip body that ends early. Before, only an
            # error raised while connecting was retried, and the rest left a .part file.
            last_err = e
        if attempt < retries:
            time.sleep(2 ** (attempt - 1))
    else:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(redact(f"network error after {retries} attempts: {last_err}", source))

    ok, reason = validate_file(tmp, source)
    if not ok:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(reason)

    digest = sha256_file(tmp)
    if source.expected_sha256 and digest != source.expected_sha256:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(
            f"sha256 {digest[:12]}… != expected {source.expected_sha256[:12]}… — upstream changed"
        )

    tmp.replace(target)  # atomic promote
    return {
        "status": "fetched", "node_id": source.node_id, "name": source.name,
        "filename": source.filename, "source_url": source.url,
        "sha256": digest, "bytes": target.stat().st_size,
        "retrieved_at": now_iso(), "license": source.license,
    }


def verify_local(source: Source, dest_dir: Path) -> dict | None:
    """Validate and checksum a browser-downloaded file. None if it is not there yet."""
    target = dest_dir / source.filename
    if not target.exists():
        return None
    ok, reason = validate_file(target, source)
    if not ok:
        raise RuntimeError(f"{target} failed validation: {reason}")
    digest = sha256_file(target)
    if source.expected_sha256 and digest != source.expected_sha256:
        raise RuntimeError(f"sha256 {digest[:12]}… != expected {source.expected_sha256[:12]}…")
    mtime = datetime.fromtimestamp(target.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")
    return {
        "status": "local", "node_id": source.node_id, "name": source.name,
        "filename": source.filename, "source_url": source.url,
        "acquisition": "browser", "sha256": digest, "bytes": target.stat().st_size,
        "retrieved_at": mtime, "license": source.license,
    }


# --- manifest ----------------------------------------------------------------

def load_manifest(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text())
    return {}


def save_manifest(path: Path, manifest: dict) -> None:
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")


# --- cli ---------------------------------------------------------------------

def node_of(node_id: str) -> str:
    """'A16.br3' -> 'A16': the WBS node a registry entry belongs to."""
    return node_id.split(".", 1)[0].upper()


def print_registry(sources: list[Source]) -> None:
    print(f"{'NODE':9}  {'ACQ':7}  {'FILE':34}  SOURCE")
    for s in sources:
        where = s.url or (s.landing_url or "")
        auto = "auto" if (s.acquisition in ("direct", "api") and s.url) else s.acquisition
        print(f"{s.node_id:9}  {auto:7}  {s.filename:34}  {where}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fetch BAH Atlas Layer 1 sources into the raw folder.")
    ap.add_argument("nodes", nargs="*", help="node ids to fetch (default: all direct sources)")
    ap.add_argument("--dest", type=Path, default=DEFAULT_DEST, help=f"raw folder (default: {DEFAULT_DEST})")
    ap.add_argument("--force", action="store_true", help="re-download even if present")
    ap.add_argument("--list", action="store_true", help="list the registry and exit")
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    ap.add_argument("--retries", type=int, default=DEFAULT_RETRIES)
    ap.add_argument("--year", type=int, default=BASE_YEAR,
                    help=f"BAH year whose sources to use (default {BASE_YEAR}; known: {', '.join(map(str, years()))})")
    ap.add_argument("--field", nargs=2, metavar=("NODE", "ATTR"),
                    help="print one registry value for --year and exit (the Makefile reads A5's filename this way)")
    args = ap.parse_args(argv)

    try:
        sources = registry(args.year)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2

    if args.field:
        node, attr = args.field
        match = [s for s in sources if s.node_id.upper() == node.upper()]
        if not match or not hasattr(match[0], attr):
            print(f"no field {attr!r} on node {node}", file=sys.stderr)
            return 2
        value = getattr(match[0], attr)
        print("" if value is None else value)
        return 0

    if args.list:
        print_registry(sources)
        return 0

    selected = sources
    if args.nodes:
        want = {n.upper() for n in args.nodes}
        selected = [s for s in sources if s.node_id.upper() in want or node_of(s.node_id) in want]
        missing = want - {s.node_id.upper() for s in selected} - {node_of(s.node_id) for s in selected}
        if missing:
            print(f"unknown node ids: {', '.join(sorted(missing))}", file=sys.stderr)
            return 2

    args.dest.mkdir(parents=True, exist_ok=True)
    manifest_path = args.dest / MANIFEST_NAME
    manifest = load_manifest(manifest_path)

    fetched, cached, failed, action = [], [], [], []

    for s in selected:
        if s.acquisition == "browser":
            try:
                rec = verify_local(s, args.dest)
            except RuntimeError as e:
                failed.append((s, str(e)))
                print(f"  FAIL  {s.node_id}  {s.name}: {e}")
                continue
            if rec is None:
                action.append(s)
                continue
            prior = manifest.get(s.node_id)
            if not (prior and prior.get("sha256") == rec["sha256"] and prior.get("retrieved_at")):
                # Keep an earlier record of the same bytes: a fresh clone's file times are the
                # clone time, not the date the file was saved from the browser.
                manifest[s.node_id] = {k: v for k, v in rec.items() if k != "status"}
            cached.append(s)
            print(f"  local {s.node_id}  {s.name}  {human(rec['bytes'])}  sha {rec['sha256'][:12]}…  (browser download, verified)")
            continue
        if s.acquisition not in ("direct", "api") or not s.url:
            action.append(s)
            continue
        try:
            rec = download_direct(s, args.dest, force=args.force,
                                  timeout=args.timeout, retries=args.retries)
        except Exception as e:  # noqa: BLE001 — report per-node, keep going
            msg = redact(str(e), s)
            failed.append((s, msg))
            print(f"  FAIL  {s.node_id}  {s.name}: {msg}")
            continue
        prior = manifest.get(s.node_id)
        if rec["status"] == "cached" and prior and prior.get("sha256") == rec["sha256"] \
                and prior.get("retrieved_at"):
            pass  # same bytes as an earlier recorded pull: keep that record
        else:
            manifest[s.node_id] = {k: v for k, v in rec.items() if k != "status"}
        if rec["status"] == "fetched":
            fetched.append(s)
            print(f"  GET   {s.node_id}  {s.name}  {human(rec['bytes'])}  sha {rec['sha256'][:12]}…")
        else:
            cached.append(s)
            print(f"  cache {s.node_id}  {s.name}  {human(rec['bytes'])}  (present)")

    save_manifest(manifest_path, manifest)

    if action:
        print("\nAction needed (not auto-pullable):")
        for s in action:
            if s.acquisition == "browser":
                reason = (f"download in a web browser and save as {args.dest / s.filename}\n"
                          f"        {s.url}")
            elif s.acquisition == "direct":
                reason = f"URL not yet verified — resolve at {s.landing_url}"
            elif s.acquisition == "manual":
                reason = "manual retrieval / modeling decision"
            elif s.acquisition == "api":
                reason = f"query URL not yet pinned — see {s.landing_url}"
            else:
                reason = "produced by a local build step"
            print(f"  {s.node_id}  {s.name}: {reason}")

    print(f"\nfetched {len(fetched)}  present {len(cached)}  failed {len(failed)}  "
          f"action-needed {len(action)}  ->  {manifest_path}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
