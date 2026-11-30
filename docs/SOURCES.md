# Sources & Attribution

A living record of every external dataset, artifact, and concept incorporated into
BAH Atlas — what it is, who provides it, where it comes from, and how it is licensed.

**Maintenance:** Add an entry the moment a source is pulled or a concept is adopted,
not later. Each data source that lands in `data/raw/` should also carry its retrieval
URL, retrieval date, and SHA-256 in the raw provenance manifest
(`data/raw/fetch_manifest.json`, written by `make fetch`); this file is the
human-readable companion to that manifest. Status is one of `[incorporated]`,
`[planned]`, `[reference]`, or `[not used]` (considered, then dropped; kept with
the reason so the decision stays visible).

Fields per entry: **Provider · Link · Artifact · Archive · Acquisition · Role · License · Notes · Verified**

**Archive (decided 18 Oct 2026).** The U.S. Government source files the 2026 build read
(A1, A2, A5, A6, A8, A9, A12) are committed in [`data/raw/`](../data/raw/README.md)
exactly as downloaded, file by file, so a fresh clone holds the build's inputs;
`make verify` checks each against the SHA-256 recorded when it was pulled. Third-party
data (Zillow A3, A4, A15, A16; Freddie Mac A7) is **not** re-posted, because the providers' terms
do not clearly allow it: each entry below gives the SHA-256 a fresh download must match
to be byte-identical to the copy the build used.

Headings carry the node ID from the [work breakdown structure](WBS.md) (A = Layer 1 source).
Acquisition is one of: **auto** (pulled by `make fetch`), **browser** (the host blocks
scripted downloads; save it once from a web browser into `data/raw/` and `make fetch`
validates and checksums it), **api**, or **build** (produced by a local build step).

## Source index

Where each entry below is used. "Nodes" are the WBS nodes that read it; "Code and
config" are the files that read or cite it (documentation is not listed).

| Entry | Status | Archive | Nodes | Code and config |
|---|---|---|---|---|
| A1 DTMO BAH ASCII 2026 | incorporated | `data/raw/` | B1–B4 → B12–B15, B20 | `ingest/ingest_bah_ascii.py`, `fetch/fetch_sources.py` |
| A2 Census 2020 ZCTA boundaries | incorporated | `data/raw/` | B6, B28, B7, B24, B37 | `geometry/build_mha_geometry.py`, `benchmarks/density_to_mha.py` |
| A3 Zillow ZORI | incorporated | listed only | B8 → B12–B13, B11 utilities, B19 growth | `benchmarks/zillow_to_mha.py`, `spatial/regression.py` |
| A4 Zillow ZHVI | incorporated | listed only | B9 → B11, B14–B15 | `benchmarks/zillow_to_mha.py`, `benchmarks/ownership_cost.py` |
| A5 HUD SAFMR FY2026 | incorporated | `data/raw/` | B10 → B12–B13 cross-check | `benchmarks/safmr_to_mha.py` |
| A6 DTMO rate components | incorporated | `data/raw/` | B5 → B8 | `ingest/ingest_rate_components.py` |
| A12 DTMO out-of-pocket amounts | incorporated | `data/raw/` | A12, A14 → B12–B15, B20, B31 | `config/profiles.json`, `config/housing_standards.json` |
| A14 DTMO BAH Primer (housing standards) | incorporated | — (values in A14) | A14 → B12–B15, B31, B21 | `config/housing_standards.json`, `benchmarks/standards_check.py`, `benchmarks/home_types.py` |
| A15 Zillow ZORI by building type (metro) | incorporated | listed only | B29 → B12–B13, B30 utilities, B31 | `benchmarks/rent_by_type.py` |
| A16 Zillow ZHVI by home type and bedrooms (ZIP) | incorporated | listed only | B30 → B14–B15, B31 | `benchmarks/ownership_by_type.py` |
| A7 Freddie Mac PMMS | incorporated | listed only | B11 | `benchmarks/ownership_cost.py`, `config/ownership.json` |
| A11 Protomaps basemap | incorporated | not archived | C4 (Layer 3) | `tiles/build_basemap.sh`, `config/ui_text.json` |
| A17 Natural Earth admin-0 countries | incorporated | listed only | B37 → C4 | `tiles/build_land_masks.py`, `web/tools/basemap_style.mjs` |
| A8 property tax (Census ACS) | incorporated | `data/raw/` (as A9) | B11 | `benchmarks/tax_insurance_to_mha.py` |
| A8 insurance (Treasury FIO) | incorporated | `data/raw/` | B11 | `benchmarks/fio_insurance.py`, `config/ownership.json` |
| A9 Census ACS 5-year (ZCTA) | incorporated | `data/raw/` | A8, B24 → B19 | `fetch/fetch_sources.py`, `benchmarks/density_to_mha.py` |
| A10 BEA RPP | not used | — | (B25, scrapped) | — |
| Software (Python and packages, tippecanoe, pmtiles, gh, MapLibre and the site's build and test tools) | incorporated | not redistributed | all | `requirements.txt`, `web/package.json`, `Makefile` |
| 37 U.S.C. § 403 | incorporated | — | B12–B15, D1 | `metrics/coverage_metrics.py` |
| DoD housing standards | incorporated | — | A12 profiles, A14 | `config/profiles.json`, `config/housing_standards.json` |
| CNA 2026 BAH adequacy evaluation | incorporated | — | A14 (confirms the anchor points); C21 (member housing choices) | `web/about.html` |
| ColorBrewer RdBu | incorporated | — | A13, B21 | `config/classification.json` |
| VA funding fee | incorporated | — | B11 | `config/ownership.json`, `benchmarks/ownership_cost.py` |
| NAHB tax rate, NAIC premium | reference | — | former B11 placeholders | — |
| Moran's I; LISA; Getis-Ord Gi\*; KNN weights; FDR; PySAL | incorporated | — | B16–B18, B27 | `spatial/build_weights.py`, `spatial/spatial_stats.py` |
| Spatial regression (LM tests, ML lag/error, impacts); regression diagnostics; Mann-Whitney U | incorporated | — | B19 | `spatial/regression.py` |
| NAD83 / Conus Albers (EPSG:5070) | incorporated | — | B16–B19 | `spatial/build_weights.py` |
| PMTiles format | incorporated | — | B7, A11 → C1, C4 | `tiles/build_mha_pmtiles.py` |
| 2019 Tableau BAH map | reference | — | (positioning) | — |

---

## Data sources

### A1 · DoD BAH rates & ZIP→MHA crosswalk (BAH ASCII 2026)  `[incorporated]`
- **Provider:** Defense Travel Management Office (DTMO), U.S. Department of Defense
- **Link:** https://www.travel.dod.mil/Allowances/Basic-Allowance-for-Housing/ · rate-file download page (used by the fetcher registry): https://www.travel.dod.mil/Allowances/Basic-Allowance-for-Housing/BAH-Rate-Files-Alt/ · data collection method: https://www.travel.dod.mil/Allowances/Basic-Allowance-for-Housing/BAH-Data-Collection/
- **Artifact:** `data/raw/BAH-ASCII-2026.zip` (paste the exact download URL you used into the raw manifest)
- **Archive:** committed in [`data/raw/`](../data/raw/README.md) as `BAH-ASCII-2026.zip`, exactly as downloaded (U.S. Government work).
- **Acquisition:** browser
- **Role:** Primary source. The BAH rate numerator and the authoritative ZIP-to-MHA crosswalk. Ingested by `pipeline/ingest/ingest_bah_ascii.py` into B1–B4.
- **License:** U.S. Government work; not subject to domestic copyright.
- **Notes:** 2026 rates effective 1 Jan 2026. Underlying rental cost data is collected for DTMO by contractor Robert D. Niehaus, Inc. (RDN). Non-military areas roll up into 39 County Cost Groups (CCGs). The current archive includes temporary TX270 rates (16 May–31 Dec 2026); re-pull and re-checksum if your copy predates that.

### A2 · U.S. Census 2020 ZCTA cartographic boundaries (1:500k)  `[incorporated]`
- **Provider:** U.S. Census Bureau
- **Link:** https://www2.census.gov/geo/tiger/GENZ2020/shp/cb_2020_us_zcta520_500k.zip · landing: https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html · 2020 file page (recorded by the fetcher and shown in the map's source list): https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.2020.html
- **Artifact:** `data/raw/cb_2020_us_zcta520_500k.zip` (`cb_2020_us_zcta520_500k.shp` inside; the geometry step reads the zip directly)
- **Archive:** committed in [`data/raw/`](../data/raw/README.md) as `cb_2020_us_zcta520_500k.zip`, exactly as downloaded (U.S. Government work).
- **Acquisition:** auto
- **Role:** Base geometry. Dissolved to MHA polygons (B6) via the DTMO crosswalk by `pipeline/geometry/build_mha_geometry.py`. From M6 the same dissolve also builds the County Cost Group and territory polygons (B28). DoD publishes no polygons for either, so B28 is a non-authoritative geometry and is labelled as one wherever it appears. County Cost Groups are mapped with their BAH rates only, without adequacy metrics (decided 18 Oct 2026). Its land-area attribute (ALAND20, square metres) is also the denominator of population density per MHA (B24, for the B19 regression); the published land area is used, not the area of the generalized polygon.
- **License:** U.S. Government work; not subject to domestic copyright.
- **Notes:** Single 2020 vintage (no annual reissue), stable across the 2026 cycle. 500k is pre-simplified for thematic web mapping. ZCTA-to-ZIP is approximate — not every DTMO ZIP has a matching ZCTA. Quantified in the B6 manifest: 5,609 of the 20,280 ZIPs in real MHAs (2026) have no matching ZCTA (PO-box and point ZIPs); every MHA still gets a polygon. For B28 (2026): 1,502 of 20,465 County Cost Group ZIPs and 66 of 214 territory ZIPs have no matching ZCTA; every code still gets a polygon.
- **Verified:** 2026-10-03 — URL live, serves a valid zip archive.

### A3 · Zillow Observed Rent Index (ZORI) — ZIP level  `[incorporated]`
- **Provider:** Zillow (Zillow Group, Inc.)
- **Link:** https://files.zillowstatic.com/research/public_csvs/zori/Zip_zori_uc_sfrcondomfr_sm_month.csv · landing: https://www.zillow.com/research/data/ (Rentals → ZORI, all homes plus multifamily, smoothed → Geography: ZIP)
- **Artifact:** `data/raw/Zip_zori_uc_sfrcondomfr_sm_month.csv` (vendor filename; current copy pulled 2026-09-07)
- **Archive:** not committed (third-party terms; `make fetch` downloads it). The copy the 2026 build used: `Zip_zori_uc_sfrcondomfr_sm_month.csv`, 9,916,175 bytes, retrieved 2026-09-07, SHA-256 `357c4544a4691608bbd20ff9941d4a112be54056fcae652de9d7cf41b601ac42`.
- **Acquisition:** auto
- **Role:** Independent rent benchmark; denominator for the rent-mode coverage ratio (via B8). Its history also gives the rent-growth predictor in the B19 regression (H2): annualised change over the 5 years before the B8 window, same calendar months (decided 18 Oct 2026).
- **License:** Free for public use; **attribution to Zillow required** (per Zillow terms of use).
- **Notes:** Asking rent, **excludes utilities** (known downward bias vs. BAH's utilities-inclusive target; corrected with A6 → B5). No bedroom breakdown: one series applies to every profile. Wide layout — RegionID, SizeRank, RegionName (ZIP; may lose leading zeros), RegionType, StateName, State, City, Metro, CountyName, then one column per month. ZIP coverage is incomplete and thin in rural areas — treat sparsity as data relevant to the clustering question, not just a footnote. Zillow occasionally moves its CSV paths: the fetcher pins the current path, and if it moves the pull fails loudly (HTML and size checks) instead of saving a bad file. Each pull's SHA-256 and date in the fetch manifest is the dated snapshot.
- **Verified:** 2026-10-03 — URL live, serves CSV text.

### A4 · Zillow Home Value Index (ZHVI) — ZIP level  `[incorporated]`
- **Provider:** Zillow (Zillow Group, Inc.)
- **Link:** https://files.zillowstatic.com/research/public_csvs/zhvi/Zip_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv · landing: https://www.zillow.com/research/data/ (Home Values → ZHVI, mid-tier 35th–65th pct, SFR+condo, smoothed & seasonally adjusted → Geography: ZIP)
- **Artifact:** `data/raw/Zip_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv` (vendor filename; current copy pulled 2026-09-07)
- **Archive:** not committed (third-party terms; `make fetch` downloads it). The copy the 2026 build used: `Zip_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv`, 123,065,811 bytes, retrieved 2026-09-07, SHA-256 `50dce14cddd4e3cf27da5b84708fa79dd85e982bd8831c4c12e04f6b7c967719`.
- **Acquisition:** auto
- **Role:** Independent home-value benchmark for buy mode (via B9 → B11).
- **License:** Free for public use; **attribution to Zillow required** (per Zillow terms of use).
- **Notes:** Same layout, download-path, and coverage caveats as ZORI. Its `Metro` column also names each ZIP's metro for B29 (A15). The type and bedroom-count series are A16. Buy-vs-rent construct-validity limits already documented in the research framing.
- **Verified:** 2026-10-03 — URL live, serves CSV text.

### A5 · HUD Small Area Fair Market Rents (SAFMR) FY2026, revised  `[incorporated]`
- **Provider:** U.S. Department of Housing and Urban Development — Office of Policy Development & Research (HUD USER / PD&R)
- **Link:** https://www.huduser.gov/portal/datasets/fmr/fmr2026/fy2026_safmrs_revised.xlsx · landing: https://www.huduser.gov/portal/datasets/fmr/smallarea/index.html · FMR: https://www.huduser.gov/portal/datasets/fmr.html · API: https://www.huduser.gov/hudapi/public/fmr
- **Artifact:** `data/raw/fy2026_safmrs_revised.xlsx` (vendor filename)
- **Archive:** committed in [`data/raw/`](../data/raw/README.md) as `fy2026_safmrs_revised.xlsx`, exactly as downloaded (U.S. Government work).
- **Acquisition:** auto
- **Role:** Affordability reference and utilities-inclusive cross-check against ZORI (via B10), selected by each profile's anchor bedroom count.
- **License:** U.S. Government work; not subject to domestic copyright.
- **Notes:** FMR is **gross rent (includes utilities)**, set by HUD at the 40th percentile of standard-quality recent-mover rents, so it is a lower anchor than a typical market rent — conceptually closer to BAH's 95% target than ZORI. SAFMR is ZIP-keyed with 0–4 bedroom columns, so no FMR-area crosswalk step. From FY2025 onward SAFMR covers metro **and** non-metro ZIPs. **Vintage choice:** the *revised* FY2026 release (effective 21 May 2026) is used as the current authoritative version; the original (effective 1 Oct 2025) is `fy2026_safmrs.xlsx` in the same folder. Record this for temporal alignment against 2026 BAH (effective 1 Jan 2026). Prefer the bulk xlsx over the token-gated REST API for a clean offline pipeline.
- **Verified:** 2026-10-03 — full download returns HTTP 200, 4.4 MB Excel workbook. (HUD answers partial/range requests with an empty 202; the fetcher uses full downloads.)

### A6 · DoD BAH Rate Component Breakdown 2026 (rent vs. utilities split)  `[incorporated]`
- **Provider:** Defense Travel Management Office (DTMO), U.S. Department of Defense
- **Link:** https://www.travel.dod.mil/Portals/119/Documents/BAH/PDF_BAH-Rate-Component-Breakdown/2026-BAH-Rate-Component-Breakdown.pdf
- **Artifact:** `data/raw/dod_bah_rate_components_2026.pdf`
- **Archive:** committed in [`data/raw/`](../data/raw/README.md) as `dod_bah_rate_components_2026.pdf`, exactly as downloaded (U.S. Government work).
- **Acquisition:** browser — travel.dod.mil returns HTTP 403 to scripted clients, even with browser headers. Open the link in a browser, save it under the artifact name, then run `make fetch` to validate and checksum it.
- **Role:** DoD's own published rent/utilities percentage split per MHA. Directly addresses the construct-validity gap where BAH's 95% target includes utilities but Zillow ZORI excludes them — this lets the utilities component be isolated rather than assumed. Parsed into B5 by `pipeline/ingest/ingest_rate_components.py`.
- **License:** U.S. Government work; not subject to domestic copyright.
- **Notes:** Published annually since the 2012 rates. One row per MHA (299): code and name, rent and utilities as average % of total housing cost (DTMO: "the average percentage that rent and utilities make of the total housing cost"). Percentages are rounded to 1%, so the derived shares carry about ±0.5 percentage points of precision; DTMO notes that a member's actual split may differ from the average.
- **Verified:** 2026-10-03 — document confirmed at this URL (299 MHA rows); scripted download blocked (403).

### A12 parameter · DTMO 2026 BAH Out-of-Pocket Amounts (member cost share)  `[incorporated]`
- **Provider:** Defense Travel Management Office (DTMO), U.S. Department of Defense
- **Link:** https://www.travel.dod.mil/Portals/119/Documents/BAH/PDF_BAH_OOP_Amounts/2026-BAH_OOP_Amounts.pdf · statute: https://www.law.cornell.edu/uscode/text/37/403
- **Artifact:** `data/raw/2026-BAH_OOP_Amounts.pdf` (SHA-256 `375ff25e…20c3`, pinned in the fetcher)
- **Archive:** committed in [`data/raw/`](../data/raw/README.md) as `2026-BAH_OOP_Amounts.pdf`, exactly as downloaded (U.S. Government work).
- **Acquisition:** browser — travel.dod.mil blocks scripted clients, as for A1 and A6.
- **Role:** The statutory target. 37 U.S.C. 403(b)(3) sets BAH = local cost of adequate housing − a percentage (5% since 2019) of the *national* average cost for the pay grade and dependency status. This table gives that deduction in dollars per grade; E05 with dependents ($126/month) and O03 with dependents ($151/month) are recorded as `cost_share_monthly` in `config/profiles.json` (A12) and used by B12–B15: adequacy ratio = (BAH + cost share) / benchmark, target 1.00.
- **License:** U.S. Government work; not subject to domestic copyright.
- **Notes:** DTMO: "5% of the National Mean BAH Rate for each paygrade." The same dollars apply at every duty station, so BAH covers exactly 95% of local cost only where local cost equals the national mean. 2026 amounts range $93–$212/month across grades (DoD 2026 BAH release). Published annually; the 2024 edition gave E05 $118 and O03 $141 with dependents.
- **Verified:** 2026-10-17 — PDF saved from a browser; E05 and O03 rows read with `pdftotext`.

### A7 · Freddie Mac Primary Mortgage Market Survey (PMMS), weekly history  `[incorporated]`
- **Provider:** Freddie Mac
- **Link:** https://www.freddiemac.com/pmms/docs/PMMS_history.csv · landing: https://www.freddiemac.com/pmms
- **Artifact:** `data/raw/PMMS_history.csv` (vendor filename)
- **Archive:** not committed (third-party terms; `make fetch` downloads it). The copy the 2026 build used: `PMMS_history.csv`, 97,483 bytes, retrieved 2026-10-03, SHA-256 `d91ae5ab2fea079a6111cf5eb835cea1734052d2a08b342f2d8c79c92bb3dc8f`.
- **Acquisition:** auto
- **Role:** Interest rate for amortizing ZHVI into a monthly ownership cost (B11, buy mode).
- **License:** Freddie Mac data; **attribution required** — cite as Freddie Mac, Primary Mortgage Market Survey (PMMS).
- **Notes:** Weekly since 2 April 1971. Columns: `date` (M/D/YYYY), `pmms30` (30-year fixed rate, %), `pmms30p` (points), `pmms15`, `pmms15p`, and 5/1 ARM fields (`pmms51`, `pmms51p`, `pmms51m`, `pmms51spread`); blank cells may contain a single space. PMMS methodology changed on 17 Nov 2022; account for the break in any multi-year comparison. **Source change:** this replaces the FRED mirror (`fredgraph.csv?id=MORTGAGE30US`), which silently drops scripted requests — curl over HTTP/2, HTTP/1.1, and IPv4, and Python urllib, all timed out with 0 bytes on 2026-10-03. Freddie Mac is the original publisher, which also makes for a cleaner citation.
- **Verified:** 2026-10-03 — HTTP 200, 97 KB CSV, latest observation 1 Oct 2026 (30-year 7.28%).

### A11 · Protomaps basemap (OpenStreetMap-derived)  `[incorporated]`
- **Provider:** Protomaps (basemap build); map data © OpenStreetMap contributors
- **Link:** daily planet builds at `https://build.protomaps.com/YYYYMMDD.pmtiles` · docs: https://docs.protomaps.com/basemaps/downloads · project (linked in the map's source list): https://protomaps.com/
- **Artifact:** `data/processed/basemap.pmtiles` + `basemap_provenance.json` (build date, bounding box, max zoom, SHA-256)
- **Archive:** not archived: an extract of an OpenStreetMap planet build (ODbL), rebuilt by `make basemap`; `basemap_provenance.json` records the build.
- **Acquisition:** build — `REGION=config/basemap_region.geojson MAXZOOM=9 make basemap` (`pipeline/tiles/build_basemap.sh`) extracts the U.S. regions from the newest daily build with the pmtiles CLI; only the needed tiles are downloaded. Served from Cloudflare R2 under a content-hashed name (D25).
- **Role:** Self-hosted basemap under the MHA choropleth (served as C4), so no third-party tile API key is needed.
- **License:** Open Database License (ODbL) Produced Work. **Attribution required on the map:** "© OpenStreetMap contributors" and Protomaps.
- **Notes:** Daily builds are retained for about a week, so the provenance JSON records exactly which build was cut.
- **Verified:** 2026-10-03 — build `20261002` available.

### A17 · Natural Earth admin-0 countries (1:10m; 1:50m with lakes cut out)  `[incorporated]`
- **Provider:** Natural Earth (naturalearthdata.com), distributed through the `nvkelso/natural-earth-vector` repository
- **Link:** https://www.naturalearthdata.com/downloads/10m-cultural-vectors/10m-admin-0-countries/ · files used, pinned to commit `ca96624a56bd078437bca8184e78163e5039ad19`: `https://raw.githubusercontent.com/nvkelso/natural-earth-vector/ca96624a56bd078437bca8184e78163e5039ad19/geojson/ne_10m_admin_0_countries.geojson` and `.../geojson/ne_50m_admin_0_countries_lakes.geojson`
- **SHA-256:** `ne_10m_admin_0_countries.geojson` `239eec57ac17f100a11e2536cffc56752c318b50ae765b0918ff7aab4ce8f255` (13,287,234 bytes) · `ne_50m_admin_0_countries_lakes.geojson` `b4c14911c7eec4a5d920b90294de6c16fdb078425b2caa6974a38a0b261f9667` (3,138,521 bytes)
- **Archive:** listed only: `make land-masks` downloads both files into `data/raw/` on first run and stops if either hash differs. The derived polygons are committed in `web/public/basemap/` (`land_us.json`, `land_foreign.json`).
- **Acquisition:** auto — `make land-masks` (`pipeline/tiles/build_land_masks.py`), stdlib download with the hash check.
- **Role:** B37, the basemap land polygons (D39): which land is the United States (drawn light, and the test that keeps place, road and island labels to the U.S.) and which is another country (drawn dark beyond the basemap extract). Along the land borders the U.S. edge comes from the A2 ZCTAs instead, because the 1:10m border can stray about a kilometre from the true line (on the Rio Grande it falls north of downtown El Paso).
- **License:** Public domain. No attribution required; credited here.
- **Notes:** `SOV_A3 = US1` selects the United States and its territories. The 1:50m countries-with-lakes file is used for foreign land so large foreign lakes stay water beyond the extract.
- **Verified:** 2026-11-30 — both files downloaded at the pinned commit, hashes as above.

### A14 · DoD BAH housing standards by pay grade and dependency status  `[incorporated]`
- **Provider:** Defense Travel Management Office, *A Primer on the Basic Allowance for Housing (BAH) for the Uniformed Services*, January 2022 edition (copy used: https://www.barksdale.af.mil/Portals/52/Library/Forms%20and%20Documents/BAH-Primer2022.pdf; the 2018 edition at https://www.grandforks.af.mil/Portals/24/documents/GFAFB_BAH_2018.pdf gives the same table). The anchor points are confirmed by CNA, *An Evaluation of Basic Allowance for Housing (BAH) Adequacy Standards and Recipient Housing Choices* (April 2026), Table 1: https://www.cna.org/analyses/2026/04/an-evaluation-of-basic-allowance-for-housing-adequacy-standards
- **Artifact:** none; the 46 standards are values in `config/housing_standards.json`, with the cost shares from the A12 out-of-pocket PDF.
- **Acquisition:** manual (read from the primer; checked by `make standards`)
- **Role:** The housing profile, or blend of two, behind BAH for every rank shown on the map (D18): the default home type in the grid (B31), and each research profile's benchmark (B12–B15, D19).
- **License:** U.S. Government work (public domain).
- **Notes:** `make standards` rebuilds every 2026 rate from the six anchor cells and this table. On 24 Oct 2026 all 46 cells passed in all 299 MHAs (median residual $1–4). It settled the cells above the highest profile (a markup on that profile's cost) and recorded one drift: E-8 without dependents, primer 20%, 2026 rates about 23% (kept at the published 20%). O-8 and O-9 take O-7's values (BAH is capped at O-7). Reasoning in [`configuration.md`](configuration.md#a14-housing-standards-confighousing_standardsjson).
- **Verified:** 2026-10-24.

### A15 · Zillow ZORI by building type (single-family, multifamily) — metro level  `[incorporated]`
- **Provider:** Zillow (Zillow Group, Inc.)
- **Link:** https://files.zillowstatic.com/research/public_csvs/zori/Metro_zori_uc_sfr_sm_month.csv, `…/Metro_zori_uc_mfr_sm_month.csv`, `…/Metro_zori_uc_sfrcondomfr_sm_month.csv` · landing: https://www.zillow.com/research/data/
- **Artifact:** the three files in `data/raw/` under those vendor names (registry ids A15.sfr, A15.mfr, A15.all)
- **Archive:** not committed (third-party terms; `make fetch` downloads them). The copies the 2026 build used, retrieved 2026-10-25 (UTC): `Metro_zori_uc_sfr_sm_month.csv`, 851,561 bytes, SHA-256 `8519d086e6ca4317a457d8575065408d1191063a303b1861a612c559ef0df5b6`; `Metro_zori_uc_mfr_sm_month.csv`, 778,812 bytes, SHA-256 `b0c6483fd6677bde9c9d7ba025e0ddc39b2669d06fa1a129363f97cf778fd66d`; `Metro_zori_uc_sfrcondomfr_sm_month.csv`, 1,075,563 bytes, SHA-256 `1397d89685ad547c94771e6527fb58c5ff057e1c6c3c57b4637ff98de1f45c5a`.
- **Acquisition:** auto
- **Role:** Building-type factor for the rent benchmark by home type (B29, D19): multifamily ÷ all-homes for apartments, single-family ÷ all-homes for single-family homes, each ZIP taking its metro's ratio. The `country` row is the national fallback. Since D34 (7 Nov 2026) each ratio is size-matched before use: the single-family series is treated as a 3 BR home and the multifamily series as 2 BR.
- **License:** Free for public use; **attribution to Zillow required**.
- **Notes:** Zillow publishes the single-family and multifamily ZORI series by metro only; the ZIP folder holds the all-homes series alone (checked 24 Oct 2026). The plan's ZIP-level A15 is therefore metro-level (D21, decided 1 Nov 2026). A metro-wide ratio cannot see a type premium that differs within a metro.
- **Verified:** 2026-10-25 — all three URLs fetched by `make fetch` (sizes and hashes above).

### A16 · Zillow ZHVI by home type and bedroom count — ZIP level  `[incorporated]`
- **Provider:** Zillow (Zillow Group, Inc.)
- **Link:** https://files.zillowstatic.com/research/public_csvs/zhvi/ — `Zip_zhvi_uc_sfr_tier_0.33_0.67_sm_sa_month.csv`, `Zip_zhvi_uc_condo_tier_0.33_0.67_sm_sa_month.csv`, `Zip_zhvi_bdrmcnt_<1–4>_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv` · landing: https://www.zillow.com/research/data/
- **Artifact:** the six files in `data/raw/` under those vendor names (registry ids A16.sfr, A16.condo, A16.br1–A16.br4)
- **Archive:** not committed (third-party terms; `make fetch` downloads them). The copies the 2026 build used, retrieved 2026-10-25 (UTC): `Zip_zhvi_uc_sfr_tier_0.33_0.67_sm_sa_month.csv`, 123,302,173 bytes, SHA-256 `3d191e746bd7bbe97d1f7ecc1b9f94fb9890a04d6ba02a4358e0454f2d475639`; `Zip_zhvi_uc_condo_tier_0.33_0.67_sm_sa_month.csv`, 31,187,042 bytes, SHA-256 `5070e78c72063848bb8cdd50168d161050728c67aa853aab38de310b44fc3892`; `Zip_zhvi_bdrmcnt_1_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv`, 18,497,319 bytes, SHA-256 `395fab16f06837335752c3dc1b3fa6d24315089e3f19d292110e74ce8571aa93`; `Zip_zhvi_bdrmcnt_2_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv`, 76,719,366 bytes, SHA-256 `06486cdcffe19f7b769165def75e760cd078f73bbe3529260a881d657f19b658`; `Zip_zhvi_bdrmcnt_3_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv`, 101,523,975 bytes, SHA-256 `14a4bcb7c544ea9bfff633d3fcbeb83fd0398fb822a3dad0f4f89a187edb1fe6`; `Zip_zhvi_bdrmcnt_4_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv`, 77,302,808 bytes, SHA-256 `463445dec0de9665f63503180a4fd39ce9cff9b1a50067c28d8df8fc070328d1`.
- **Acquisition:** auto
- **Role:** Building-type and bedroom ratios for the ownership cost by home type (B30, D19): condo/co-op or single-family ÷ all homes (A4), and n BR ÷ 2 BR, each per ZIP and the MHA median, with the national median as fallback. Since D34 (7 Nov 2026) the all-homes value (A4) is treated as the 3 BR home it measures as, and the condo/co-op and single-family series as 2 BR and 3 BR homes, so building types are compared at equal bedrooms.
- **License:** Free for public use; **attribution to Zillow required**.
- **Notes:** Same layout as A4. Condo/co-op stands for an apartment in buy mode, and a townhouse is priced halfway between the condo/co-op and single-family values (D22, 1 Nov 2026), since Zillow has no townhouse series. Type and bedroom series cover fewer ZIPs than the all-homes series; the B30 manifest counts the MHAs on the national ratio.
- **Verified:** 2026-10-25 — all six URLs fetched by `make fetch` (sizes and hashes above).

### A8 · Property tax and homeowners insurance by locality  `[incorporated]`
Started 18 Oct 2026 and made a required node (tracked under M6), because B11–B18 are rebuilt on it before the front-end payload. Replaces the two national B11 placeholders listed under *Concepts & methods*. Plan: [M6 plan](plans/m6-plan.md).

**Property tax — U.S. Census ACS 5-year detailed tables**
- **Provider:** U.S. Census Bureau
- **Link:** API: https://api.census.gov/data/2024/acs/acs5 · variable pages for [B25090](https://api.census.gov/data/2024/acs/acs5/groups/B25090.html) and [B25079](https://api.census.gov/data/2024/acs/acs5/groups/B25079.html) (universe for both: owner-occupied housing units)
- **Artifact:** `data/raw/acs5_2024_zcta.json`, the A9 pull below (one query serves A8 tax and A9 population).
- **Archive:** committed in [`data/raw/`](../data/raw/README.md) as `acs5_2024_zcta.json`, exactly as downloaded (U.S. Government work).
- **Acquisition:** api — ZCTA level, 2020–2024 5-year (vintage 2024, released 29 Jan 2026), pinned in the query URL.
- **Role:** B25090_001E (aggregate real estate taxes paid) ÷ B25079_001E (aggregate value of owner-occupied units), summed over each MHA's ZCTAs, gives an effective tax rate per MHA for B11.
- **License:** U.S. Government work; not subject to domestic copyright.
- **Notes:** Self-reported taxes, top-coded at the high end, and lagging assessments; MHAs with no usable ZCTA fall back to the state rate (all real-MHA ZCTAs in the state), flagged per MHA. Rolled up by `pipeline/benchmarks/tax_insurance_to_mha.py` (`make taxins`).

**Insurance — U.S. Treasury Federal Insurance Office (FIO), ZIP-level homeowners data, 2018–2022**
- **Provider:** U.S. Department of the Treasury, Federal Insurance Office
- **Link:** https://home.treasury.gov/system/files/311/Supporting_Underlying_Metrics_and_Disclaimer_for_Analyses_of_US_Homeowners_Insurance_Markets_2018-2022.xlsx · release: https://home.treasury.gov/news/press-releases/jy2791
- **Artifact:** `data/raw/` under the vendor file name; 14.9 MB; SHA-256 `99ff8f67d930232d375d3813ffbacacd2a4a8d932d89c81fd8b17b5a6343672e` (copy downloaded 18 Oct 2026).
- **Archive:** committed in [`data/raw/`](../data/raw/README.md) as `Supporting_Underlying_Metrics_and_Disclaimer_for_Analyses_of_US_Homeowners_Insurance_Markets_2018-2022.xlsx`, exactly as downloaded (U.S. Government work).
- **Acquisition:** direct — one Excel workbook. If home.treasury.gov refuses the script, save it from a browser under the same name and the fetcher checksums it.
- **Layout:** sheet `Supporting Underlying Metrics`, one row per ZIP and year 2018–2022 (25,593 ZIPs each year); columns ZIP Code (stored as a number, leading zeros lost), Year, Policy Decile Grouping, Claim Frequency, Claim Severity, Loss Ratio, Premiums Per Policy, Nonrenewal Rate, Nonpayment Cancellation Rate, Other than Nonpayment Cancellation Rate. Two documentation sheets precede it.
- **Role:** Premiums Per Policy (written premium ÷ policies in force at year end) for 2022, rolled up to the MHA median for B11; read by `pipeline/benchmarks/fio_insurance.py`. 2022 ZIP values run from $565 to $40,719 a year, median $1,551; 94 ZIPs exceed $10,000.
- **License:** U.S. Government work; not subject to domestic copyright.
- **Notes:** Published only for ZIPs with at least ten insurers and fifty policies; FIO states it did not validate each ZIP's values and that anomalies remain, which the MHA median damps. The data call excludes residual-market, E&S, flood and reinsurance. The workbook has no state column, so MHAs with no published ZIP fall back to the median over the published ZIPs of every real MHA in the same state (decided 18 Oct in place of the NAIC state average; M6 plan, D11). **Decided 18 Oct 2026: used as published, not scaled to 2026.** Premiums have risen since 2022, so buy-mode costs understate 2026 insurance; this is a stated limitation in B23 and the write-up.

### A10 · BEA Regional Price Parities (RPP)  `[not used]`
- **Provider:** U.S. Bureau of Economic Analysis (BEA)
- **Link:** https://www.bea.gov/data/prices-inflation/regional-price-parities-state-and-metro-area · API: https://apps.bea.gov/api/
- **Acquisition:** api — pull the Regional dataset (RPP table) through the BEA API with pinned year and table parameters (free API key).
- **Role:** Price/cost-of-living context layer (secondary; optional node).
- **License:** U.S. Government work; not subject to domestic copyright.
- **Notes:** **Dropped 18 Oct 2026** when hypothesis H2 was reduced (node scrapped, with B25). RPP is published only for states and metro areas, coarser than MHAs, and its rent component is built from ACS rents, so it would largely repeat the rent-level variable already in the regression. Interactive-table deep links are less stable than API pulls — do not save an iTable URL as the source.

### A9 · U.S. Census American Community Survey (ACS)  `[incorporated]`
- **Provider:** U.S. Census Bureau
- **Link:** https://www.census.gov/data/developers/data-sets/acs-5year.html · query: `https://api.census.gov/data/2024/acs/acs5?get=B25090_001E,B25079_001E,B01003_001E&for=zip%20code%20tabulation%20area:*`
- **Artifact:** `data/raw/acs5_2024_zcta.json` (Census API JSON: a header row, then one row per ZCTA); 33,772 ZCTAs, 1.2 MB, SHA-256 `51455fa2249e07c0107b8972a844bbf725c52c062344b4af90f8f48129b70f30` (pulled 18 Oct 2026). 15,196 ZCTAs have usable tax and value estimates; every MHA has at least one.
- **Archive:** committed in [`data/raw/`](../data/raw/README.md) as `acs5_2024_zcta.json`, exactly as downloaded (U.S. Government work).
- **Acquisition:** api — `make fetch` sends the pinned query above. **The API requires a key** (free, https://api.census.gov/data/key_signup.html): set `CENSUS_API_KEY` in the environment. The fetcher adds it to the request only; the manifest records the URL without it.
- **Role:** Urbanicity for hypothesis H2: population and land area per ZCTA give population density per MHA (B24), one of three explanatory variables in the B19 spatial regression (reduced H2, decided 18 Oct 2026). Optional node, started 18 Oct.
- **License:** U.S. Government work; not subject to domestic copyright.
- **Notes:** One query serves both nodes: B25090_001E and B25079_001E for A8 property tax, B01003_001E (total population) for A9. Land area for density comes from the A2 ZCTA file (ALAND20), so A9 needs no second query. Do not save a data.census.gov table URL as the source.
- **Verified:** 2026-10-18 — 2020–2024 5-year at ZCTA level on the API; both A8 variables share the universe "Owner-occupied housing units"; requests without a key are refused.

---

## Software & tools

Third-party software the pipeline and project tooling run. None of it is redistributed
with the project; each is installed separately (`requirements.txt` for the Python
packages). Licenses were read from each project's license file or package metadata on
2026-10-17; the Python, NumPy, SciPy, spreg and PMTiles entries were added on 2026-10-18
with B19.

### Python  `[incorporated]`
- **Provider:** Python Software Foundation — https://www.python.org
- **Role:** Every pipeline stage, the tooling and the tests. The fetch layer, the handoff builders, the QA report and the delivery tool use the standard library only, for supply-chain hygiene.
- **License:** Python Software Foundation License (PSF-2.0).

### NumPy  `[incorporated]`
- **Provider:** NumPy developers — https://numpy.org
- **Role:** Arrays for the spatial statistics (B16–B18) and the regression (B19); installed with pandas and PySAL.
- **License:** BSD-3-Clause.

### SciPy  `[incorporated]`
- **Provider:** SciPy developers — https://scipy.org
- **Role:** The two-sided Mann-Whitney U test in the B19 sample-selection check (`scipy.stats.mannwhitneyu`); also a dependency of libpysal and spreg.
- **License:** BSD-3-Clause.

### spreg (PySAL spatial regression)  `[incorporated]`
- **Provider:** PySAL developers — https://pysal.org/spreg/
- **Role:** B19 (`pipeline/spatial/regression.py`): OLS with the spatial diagnostics (LM-lag, LM-error, their robust forms, residual Moran's I), the variance inflation factors, and the maximum-likelihood spatial lag and spatial error models (`ML_Lag`, `ML_Error`). Pinned `spreg>=1.8` in `requirements.txt`; the 2026 run used 1.9.1.
- **License:** BSD-3-Clause.

### pandas  `[incorporated]`
- **Provider:** pandas development team — https://pandas.pydata.org
- **Role:** Tabular reads and joins in the ingest translators (B1–B4) and benchmark steps.
- **License:** BSD-3-Clause.

### GeoPandas (with Shapely, pyproj, GDAL)  `[incorporated]`
- **Provider:** GeoPandas developers — https://geopandas.org
- **Role:** Reads the ZCTA shapefile (A2) and dissolves ZCTA polygons to MHA polygons (B6) in `pipeline/geometry/build_mha_geometry.py`.
- **License:** GeoPandas BSD-3-Clause; Shapely BSD-3-Clause; pyproj MIT; GDAL MIT (installed with the wheels).

### pypdf  `[incorporated]`
- **Provider:** pypdf contributors — https://pypi.org/project/pypdf/
- **Role:** Extracts text from the DTMO rate component breakdown PDF (A6 → B5) in `pipeline/ingest/ingest_rate_components.py`.
- **License:** BSD-3-Clause.
- **Notes:** Poppler's `pdftotext -layout` is the fallback extractor when pypdf is not installed (GNU GPL; called as an external program). `pdftotext` was also used to read the E05 and O03 rows of the 2026 out-of-pocket table.

### openpyxl  `[incorporated]`
- **Provider:** openpyxl developers — https://pypi.org/project/openpyxl/
- **Role:** Reads the HUD SAFMR workbook (A5 → B10) in `pipeline/benchmarks/safmr_to_mha.py`.
- **License:** MIT.

### tippecanoe  `[incorporated]`
- **Provider:** Felt (maintained fork; originally Mapbox) — https://github.com/felt/tippecanoe
- **Role:** Tiles the MHA, County Cost Group and territory polygons into one PMTiles layer (B6 + B28 → B7) in `pipeline/tiles/build_mha_pmtiles.py`, in a single run with shared-border detection; version 2.17 or later writes `.pmtiles` directly.
- **License:** BSD-2-Clause (© Mapbox Inc., © Protomaps LLC).

### pmtiles CLI (go-pmtiles)  `[incorporated]`
- **Provider:** Protomaps LLC — https://github.com/protomaps/go-pmtiles
- **Role:** Cuts the CONUS basemap extract from a Protomaps daily build (A11) in `pipeline/tiles/build_basemap.sh`.
- **License:** BSD-3-Clause.

### GitHub CLI (`gh`)  `[incorporated]`
- **Provider:** GitHub, Inc. — https://cli.github.com
- **Role:** Project tooling only: `make wbs-sync` mirrors the WBS milestones and node issues to GitHub (`tools/wbs_sync_github.py`). Not part of the data pipeline.
- **License:** MIT.

### libpysal  `[incorporated]`
- **Provider:** PySAL developers — https://pysal.org/libpysal/
- **Role:** Spatial weights objects for 2.6: the k-nearest-neighbour weights (B16, built from MHA representative points in `pipeline/spatial/build_weights.py`) and the queen contiguity weights used as a diagnostic and as a sensitivity check (B16, B17).
- **License:** BSD-3-Clause (package metadata, read 2026-10-18).
- **Notes:** Requires 4.10 or later. Cite the PySAL ecosystem paper (see *Concepts & methods*).

### esda (Exploratory Spatial Data Analysis)  `[incorporated]`
- **Provider:** PySAL developers — https://pysal.org/esda/
- **Role:** Global Moran's I (B17), local Moran's I / LISA and Getis-Ord Gi\* (B18) in `pipeline/spatial/spatial_stats.py`, with permutation inference.
- **License:** BSD-3-Clause (package metadata, read 2026-10-18).
- **Notes:** Requires 2.10 or later: the local tests set `alternative="two-sided"` explicitly, because esda is changing the default alternative hypothesis for conditional randomization between releases and an unpinned default would change the p-values on upgrade.

### Matplotlib  `[incorporated]`
- **Provider:** Matplotlib Development Team — https://matplotlib.org
- **Role:** Draws the LISA cluster maps of the 2.6 rent adequacy_gap tests (`mha_lisa_e5_dep_rent_map.png`, primary; `mha_lisa_o3_dep_rent_map.png`, contrast) that `make evidence` copies into `docs/evidence/` for the progress notes. Optional: the pipeline skips the map without it.
- **License:** Matplotlib License (based on the PSF license; OSI-approved).

### PMTiles format  `[incorporated]`
- **Provider:** Protomaps LLC — specification: https://github.com/protomaps/PMTiles
- **Role:** Single-file tile archive for the area polygons (B7, `areas_2026.pmtiles`) and the basemap (A11); MapLibre reads it by HTTP range request, so the map never downloads the whole file (C1, C4).
- **License:** BSD-3-Clause (specification and reference implementations).

### MapLibre GL JS  `[incorporated]`
- **Provider:** MapLibre contributors — https://github.com/maplibre/maplibre-gl-js
- **Role:** Front-end map runtime for Layer 3 (C-nodes): renders the B7 area tiles and the A11 basemap, joining B20 attributes with feature-state.
- **License:** BSD-3-Clause (includes the BSD-3-Clause notice for Mapbox GL JS v1.13 and earlier, from which it was forked).

### pmtiles (JavaScript library)  `[incorporated]`
- **Provider:** Protomaps LLC — https://github.com/protomaps/PMTiles
- **Role:** Reads the PMTiles archives by HTTP range request in the browser, through a MapLibre protocol handler (C5).
- **License:** BSD-3-Clause.

### Protomaps basemap style and assets  `[incorporated]`
- **Provider:** Protomaps LLC — https://github.com/protomaps/basemaps (`@protomaps/basemaps` 5.7.2) and https://github.com/protomaps/basemaps-assets (commit `028c18f`)
- **Role:** The grayscale basemap style, generated once by `make web-style` into `web/public/basemap/` with its sprites and glyphs (C4, D25). The package is a build-time tool; the site loads only the static files.
- **License:** BSD-3-Clause (style code); see the repositories for the sprites.

### Noto Sans  `[incorporated]`
- **Provider:** The Noto Project Authors, as glyph files from protomaps/basemaps-assets
- **Role:** Map labels, self-hosted in `web/public/basemap/fonts/` for Latin, Greek and Cyrillic ranges (C4).
- **License:** SIL Open Font License 1.1; the license text ships at `web/public/basemap/fonts/OFL.txt`.

### MapLibre style specification  `[incorporated]`
- **Provider:** MapLibre — https://github.com/maplibre/maplibre-gl-style-spec
- **Role:** Validates the committed basemap style in `web/test/style.test.mjs`. Test-time only.
- **License:** ISC.

### esbuild  `[incorporated]`
- **Provider:** Evan Wallace and contributors — https://github.com/evanw/esbuild
- **Role:** Bundles the static site and serves it locally (C22). Build-time only.
- **License:** MIT.

### Cloudflare Pages and R2  `[incorporated]`
- **Provider:** Cloudflare, Inc. — https://developers.cloudflare.com/pages/ · https://developers.cloudflare.com/r2/
- **Role:** Hosting (C1, C4, C24, D24). Pages serves the site and JSON; R2 serves the PMTiles archives by HTTP range request.
- **License:** Commercial service, free tier.

### Wrangler  `[incorporated]`
- **Provider:** Cloudflare, Inc. — https://github.com/cloudflare/workers-sdk
- **Role:** Uploads the tile archives and deploys the site (C23). Deploy-time only.
- **License:** MIT or Apache-2.0.

### Playwright  `[incorporated]`
- **Provider:** Microsoft — https://github.com/microsoft/playwright
- **Role:** Runs the built site in a real browser for the end-to-end tests and the throttled first-load check (`make web-perf`, X9). Test-time only.
- **License:** Apache-2.0.

### @mapbox/vector-tile and pbf  `[incorporated]`
- **Provider:** Mapbox — https://github.com/mapbox/vector-tile-js · https://github.com/mapbox/pbf
- **Role:** Decode the delivered area tiles at build time, so `web/tools/area_bounds.mjs` can take each area's bounding box for ZIP search and links (C15, C17). Build-time only; both were already installed as MapLibre dependencies and are now pinned directly (3.0.0 and 5.1.2) with no new package in the lockfile.
- **License:** BSD-3-Clause.

---

## Prior work & references

### "2019 BAH Rate by Location" — Tableau Public visualization  `[reference]`
- **Provider / Author:** *chairforceone* (Tableau Public author)
- **Link:** https://public.tableau.com/app/profile/chairforceone/viz/2019BAHMap/2019BAHRatebyLocation?publish=yes
- **Role:** Prior public visualization, cited for positioning by contrast. It is a **rate-display** map — it shows what the BAH rate *is* by location. It does not evaluate rates against an independent cost benchmark, compute a coverage ratio, or test for spatial clustering — which is precisely where BAH Atlas's contribution begins.
- **Notes:** Distinct from the datasets above: this is a reference to existing work, not a data input. Differentiators — proprietary (Tableau), 2019 (stale), rate-display only. Not verified against the live interactive contents (Tableau loads as a JS app); confirm specifics if citing formally.

### CNA (2026), *An Evaluation of BAH Adequacy Standards and Recipient Housing Choices*  `[incorporated]`
- **Reference:** Pikulin, L., Cheng, S. L., & Rosenquist, J. (2026). *An Evaluation of Basic Allowance for Housing (BAH) Adequacy Standards and Recipient Housing Choices: Results from the 2025 BAH Adequacy Survey* (DRM-2025-U-043778-1Rev). CNA. Report dated March 2026, posted 30 Apr 2026.
- **Link:** https://www.cna.org/reports/2026/An-Evaluation-of-Basic-Allowance-for-Housing-Adequacy-Standards-and-Recipient-Housing-Choices.pdf · summary: https://cna.org/analyses/2026/04/an-evaluation-of-basic-allowance-for-housing-adequacy-standards
- **Role:** (1) Table 1 confirms the six anchor points of the A14 housing standards ([configuration.md](configuration.md#a14-housing-standards-confighousing_standardsjson)). (2) C21: the About page cites its survey findings that most off-base BAH recipients (84%) do not live at their standard, choose more bedrooms and more single-family homes than their standard, and spend more on housing than comparable civilians; this is why the map offers home types above the standard.
- **License:** Approved for public release, distribution unlimited (CNA). Cited and paraphrased; no text reproduced.
- **Verified:** 2026-11-26 (summary page and executive summary).

---

## Concepts & methods

### Statutory basis of BAH: 37 U.S.C. § 403  `[incorporated]`
- **Provider:** U.S. Code, Title 37 (Pay and Allowances of the Uniformed Services), § 403 — https://www.law.cornell.edu/uscode/text/37/403
- **Role:** Defines what BAH is meant to cover, and therefore the target the project tests. Section 403(b)(3) sets BAH = local cost of adequate housing − a percentage (5% since 2019) of the national average cost for the pay grade and dependency status. Since 17 Oct 2026 this is the basis of the primary test variable: adequacy ratio = (BAH + cost share) / benchmark, target 1.00 (B12–B15; see the A12 out-of-pocket entry for the dollar amounts).
- **License:** U.S. law; public domain.
- **Notes:** Replaces the flat "R ≈ 0.95" target in the original research proposal, which is kept as a sensitivity column (`flat95_gap`). Adopted as the project's primary test variable on 18 Oct 2026 (raised in the [17 Oct progress note](progress/2026-10-17.md)).

### DoD BAH housing standards by pay grade  `[incorporated]`
- **Provider:** U.S. Department of Defense (BAH Primer); summarized at https://www.military.com/paycheck-chronicles/2014/12/04/much-house-rate
- **Role:** Basis for the anchor dwelling and bedroom count of each housing profile in `config/profiles.json` (A12): E-5 → 2-bedroom townhouse; O-3 → 98% of the way from a 3-bedroom townhouse to a 3-bedroom single-family home. Reasoning in [`configuration.md`](configuration.md#a12-profiles-configprofilesjson).
- **Notes:** Since 24 Oct 2026 the full table for all 46 cells is a source node of its own, **A14** above, cited to the primer directly.

### ColorBrewer colour schemes  `[incorporated]`
- **Provider:** Cynthia A. Brewer, Pennsylvania State University — https://colorbrewer2.org
- **Role:** RdBu 7-class diverging palette used for every metric's classes in `config/classification.json` (A13); chosen because it is colour-blind safe. The reasoning for the breaks is in [`configuration.md`](configuration.md#a13-classification-configclassificationjson).
- **License:** Apache License 2.0; credit ColorBrewer.

### VA home loan funding fee  `[incorporated]`
- **Provider:** U.S. Department of Veterans Affairs — https://www.va.gov/housing-assistance/home-loans/funding-fee-and-closing-costs/
- **Role:** Financing assumption for buy mode (B11, `config/ownership.json`): VA purchase loan, first use, 0% down, funding fee 2.15% financed into the loan, no mortgage insurance.
- **License:** U.S. Government work; not subject to domestic copyright.
- **Notes:** Rates effective 7 Apr 2023. Subsequent use with less than 5% down is 3.3%; members receiving VA disability compensation, and active-duty Purple Heart recipients, are exempt.
- **Verified:** 2026-10-08.

### National effective property tax rate (former B11 placeholder)  `[reference]`
- **Provider:** National Association of Home Builders (NAHB) analysis of the 2024 American Community Survey — https://eyeonhousing.org/2025/11/property-taxes-by-state-2024/
- **Role:** Placeholder property tax in B11 until A8: 0.89% of home value per year ($8.88 per $1,000). Replaced on 18 Oct 2026 by locality rates (A8; commit `bf65c6b`), whose MHA median is 0.79%. Kept as the comparison point for the buy-mode change.
- **Notes:** State rates run from about 0.31% (Hawaii) to 1.79% (Illinois); a single national rate is a stated limitation.
- **Verified:** 2026-10-08.

### National average homeowners insurance premium (former B11 placeholder)  `[reference]`
- **Provider:** NAIC homeowners insurance report, as summarised by the Insurance Information Institute — https://www.iii.org/fact-statistic/facts-statistics-homeowners-and-renters-insurance
- **Role:** Placeholder insurance in B11 until A8: $1,569 per year (HO-3 average, data year 2022). Replaced on 18 Oct 2026 by FIO ZIP-level premiums rolled up per MHA (A8), whose MHA median is $1,625. Kept as the comparison point for the buy-mode change.
- **Notes:** The newest NAIC data year available; premiums have risen since, so this understates 2026 cost.
- **Verified:** 2026-10-08.

### Global Moran's I  `[incorporated]`
- **Reference:** Moran, P. A. P. (1950). Notes on continuous stochastic phenomena. *Biometrika*, 37(1–2), 17–23. https://doi.org/10.1093/biomet/37.1-2.17
- **Role:** Global test for spatial autocorrelation in the adequacy gap (B17; hypothesis H1). Row-standardized KNN weights, permutation inference; also run on the flat-95% gap to measure how much autocorrelation the fixed-95% reading builds in.

### Local Indicators of Spatial Association (LISA)  `[incorporated]`
- **Reference:** Anselin, L. (1995). Local indicators of spatial association — LISA. *Geographical Analysis*, 27(2), 93–115. https://doi.org/10.1111/j.1538-4632.1995.tb00338.x
- **Role:** Local cluster and outlier classes for each MHA (B18: HH, LL, HL, LH, or NS at p < 0.05), using the cluster codes and colours in `config/classification.json` (A13); later the hotspot overlay (B27, C16).

### Getis-Ord G and Gi\* statistics  `[incorporated]`
- **References:** Getis, A., & Ord, J. K. (1992). The analysis of spatial association by use of distance statistics. *Geographical Analysis*, 24(3), 189–206. https://doi.org/10.1111/j.1538-4632.1992.tb00261.x · Ord, J. K., & Getis, A. (1995). Local spatial autocorrelation statistics: Distributional issues and an application. *Geographical Analysis*, 27(4), 286–306. https://doi.org/10.1111/j.1538-4632.1995.tb00912.x
- **Role:** Hot-spot and cold-spot detection for the adequacy gap (B18), alongside LISA.
- **Notes:** The 1992 paper introduces the G statistics; the 1995 paper gives the standardized Gi\* form usually reported in hotspot maps. B18 computes Gi\* on the adequacy ratio (= gap + 1): the standardized z-score is unchanged by adding a constant, and the unstandardized G divides by the sum of the variable, which is near zero for a gap (`tests/test_spatial.py` checks the equivalence).

### Spatial weights: k-nearest neighbours  `[incorporated]`
- **Reference:** Getis, A., & Aldstadt, J. (2004). Constructing the spatial weights matrix using a local statistic. *Geographical Analysis*, 36(2), 90–104. https://doi.org/10.1111/j.1538-4632.2004.tb01127.x
- **Role:** B16 uses k = 6 nearest neighbours between MHA representative points (EPSG:5070), CONUS only. MHAs are dissolves of DTMO's ZCTAs and the County Cost Group counties between them are not MHAs, so contiguity weights leave many MHAs with no neighbour; KNN gives every MHA the same number of neighbours. Queen contiguity is kept as a diagnostic (island count in `weights_manifest.json`) and, with k = 4 and k = 8, as a sensitivity check on B17.
- **Notes:** Getis & Aldstadt show that results depend on the weights specification, which is the reason for reporting the sensitivity check rather than one weights matrix.

### False discovery rate for local statistics  `[incorporated]`
- **References:** Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery rate: A practical and powerful approach to multiple testing. *Journal of the Royal Statistical Society: Series B*, 57(1), 289–300. https://doi.org/10.1111/j.2517-6161.1995.tb02031.x · Caldas de Castro, M., & Singer, B. H. (2006). Controlling the false discovery rate: A new application to account for multiple and dependent tests in local statistics of spatial association. *Geographical Analysis*, 38(2), 180–208. https://doi.org/10.1111/j.0016-7363.2006.00682.x
- **Role:** B18 tests about 290 MHAs at once, so roughly 5% would read as significant by chance at p < 0.05. The Benjamini-Hochberg step-up procedure is applied to each test's LISA p-values and reported as `lisa_fdr_significant`, beside the conventional p < 0.05 cluster class; Caldas de Castro & Singer apply it to local spatial statistics.

### Spatial regression: model choice, estimation and impacts  `[incorporated]`
- **References:** Anselin, L. (1988). *Spatial Econometrics: Methods and Models*. Kluwer Academic. https://doi.org/10.1007/978-94-015-7799-1 · Anselin, L., Bera, A. K., Florax, R., & Yoon, M. J. (1996). Simple diagnostic tests for spatial dependence. *Regional Science and Urban Economics*, 26(1), 77–104. https://doi.org/10.1016/0166-0462(95)02111-4 · Anselin, L. (2005). *Exploring Spatial Data with GeoDa: A Workbook*. Spatial Analysis Laboratory, University of Illinois, Urbana-Champaign; Center for Spatially Integrated Social Science. · LeSage, J., & Pace, R. K. (2009). *Introduction to Spatial Econometrics*. CRC Press. https://doi.org/10.1201/9781420064254
- **Role:** B19 tests hypothesis H2. Anselin (1988) gives the spatial lag and spatial error models and their maximum-likelihood estimation; Anselin et al. (1996) the robust LM tests; Anselin (2005) the decision rule B19 applies to choose between OLS, lag and error. When the robust tests cannot separate the two forms (the 2026 primary run), both are fitted and reported. LeSage & Pace (2009) give the lag model's average total impact, β / (1 − ρ) with row-standardized weights, reported beside each lag coefficient.

### Regression diagnostics  `[incorporated]`
- **References:** Jarque, C. M., & Bera, A. K. (1980). Efficient tests for normality, homoscedasticity and serial independence of regression residuals. *Economics Letters*, 6(3), 255–259. https://doi.org/10.1016/0165-1765(80)90024-5 · Breusch, T. S., & Pagan, A. R. (1979). A simple test for heteroscedasticity and random coefficient variation. *Econometrica*, 47(5), 1287–1294. https://doi.org/10.2307/1911963 · Belsley, D. A., Kuh, E., & Welsch, R. E. (1980). *Regression Diagnostics: Identifying Influential Data and Sources of Collinearity*. Wiley. https://doi.org/10.1002/0471725153
- **Role:** Reported for every B19 run: residual normality (Jarque-Bera), heteroskedasticity (Breusch-Pagan), and collinearity (variance inflation factors, warning above 5, and the condition number). The 2026 runs have VIFs of 1.0–1.3, so the three predictors are not collinear.

### Mann-Whitney U test  `[incorporated]`
- **Reference:** Mann, H. B., & Whitney, D. R. (1947). On a test of whether one of two random variables is stochastically larger than the other. *The Annals of Mathematical Statistics*, 18(1), 50–60. https://doi.org/10.1214/aoms/1177730491
- **Role:** B19 sample-selection check: compares the MHAs modelled with those left out for want of 5-year rent growth on the adequacy gap, log density and log rent, without assuming normal distributions. In 2026 the 82 left out differ on all three (p < 0.001), so the 3-year run is reported beside the primary one.

### Coordinate reference system: NAD83 / Conus Albers (EPSG:5070)  `[incorporated]`
- **Provider:** IOGP EPSG Geodetic Parameter Dataset — https://epsg.org (code 5070)
- **Role:** Equal-area projection in metres for the conterminous U.S., used to place MHA representative points and measure the k-nearest-neighbour distances (B16), and for the weights rebuilt in B17–B19. Polygons are stored and delivered in EPSG:4326.
- **License:** EPSG Dataset terms of use (free use with attribution of the EPSG Dataset).

### PySAL  `[incorporated]`
- **Reference:** Rey, S. J., Anselin, L., Amaral, P., Arribas-Bel, D., Cortes, R. X., Gaboardi, J. D., Kang, W., Knaap, E., Li, Z., Lumnitz, S., Oshan, T. M., Shao, H., & Wolf, L. J. (2022). The PySAL ecosystem: Philosophy and implementation. *Geographical Analysis*. https://doi.org/10.1111/gean.12276
- **Role:** Citation for the libpysal, esda and spreg software used in 2.6 (B16–B19).
  

*Still to add as it is adopted: DTMO's BAH methodology, cited directly rather than through
summaries. The BAH Primer is cited directly as A14 (since 24 Oct 2026).*
