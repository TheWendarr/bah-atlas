# Pipeline

The offline Python pipeline. Every stage follows the same contract: read a raw
artifact as-is, validate loudly, emit stable outputs plus lineage.

## `fetch/` — Layer 1 acquisition

- `fetch_sources.py` — registry of every Layer 1 source with its acquisition class
  (direct / manual / api / build). Auto-pulls the direct ones into `data/raw/`
  atomically, rejects HTML error pages, files under their size floor and downloads
  that end before the length the server declared, retries a transfer that fails
  part-way, and records provenance in `data/raw/fetch_manifest.json`. Stdlib only.

## `ingest/` — endpoint translators

One script per data source. Input: a vendor artifact exactly as published.
Output: tidy CSVs and a `manifest.json` recording source, year, schema, counts,
and warnings.

- `ingest_bah_ascii.py` — DTMO BAH ASCII release (`BAH-ASCII-YYYY.zip`).
  Emits `zip_mha.csv`, `zip_mha_geo.csv`, `mha_names.csv`, `bah_rates.csv`.
  Stops if a rate file does not hold exactly the 27 pay-grade columns, or if
  the members of the zip are from different years.

- `ingest_rate_components.py` — DTMO BAH Rate Component Breakdown PDF (A6 -> B5).
  Emits `rate_components.csv` (rent and utilities share per MHA) + manifest;
  cross-checks MHA codes against `mha_names.csv`.

The Zillow and HUD translators live in `benchmarks/`, because for those sources
translating and rolling up to the MHA are one step.

## `geometry/` — spatial associators

Turns tabular keys into map geometry.

- `build_mha_geometry.py` — dissolves Census ZCTA polygons up to the MHA level
  using the ZIP-to-MHA crosswalk (B6). Emits a GeoPackage + GeoJSON, a coverage
  report, and `mha_YYYY_geometry_manifest.json` with input and output SHA-256.
  With `--classes ccg,unknown` (`make non-mha`) the same dissolve builds the
  County Cost Group and territory-bucket polygons (B28) from the B1 crosswalk
  into `non_mha_YYYY.gpkg` / `.geojson`, each feature marked non-authoritative.
  It stops if any ZCTA would belong to two areas, and its manifest lists area
  codes left without a polygon and the territory bucket's ZIP3 prefixes. B6 and
  B28 are separate runs, so B6 and the spatial statistics never change with B28.

## `benchmarks/` — 2.3 MHA benchmarks and 2.4 ownership metrics

ZIP-level cost benchmarks rolled up to the MHA through the B1 crosswalk. Run all
four with `make benchmarks` (after `make ingest` and `make components`); outputs
go to `data/interim/benchmarks_YYYY/`.

- `mha_agg.py` — shared rule: real MHAs only, MHA value = median of its ZIP
  values (unweighted), every MHA gets a row with its ZIP coverage, including
  MHAs with no data. Stdlib only.
- `zillow_to_mha.py` — Zillow ZORI (A3 -> B8) and ZHVI (A4 -> B9). Averages each
  ZIP over a pinned window (default: the BAH calendar year), then aggregates.
  For ZORI, grosses rent up to utilities-inclusive with the B5 rent share:
  `zori_utilities_adjusted = zori_median / rent_share`.
- `safmr_to_mha.py` — HUD SAFMR workbook (A5 -> B10), 0-4 bedrooms, long format.
  Matches HUD's line-wrapped headers and stops with the headers it saw if the
  layout changes.
- `tax_insurance_to_mha.py` (with `fio_insurance.py`) — A8: per-MHA effective
  property-tax rate from the A9 ACS pull (aggregate taxes / aggregate value over
  the MHA's ZCTAs) and homeowners premium from the Treasury FIO workbook (median
  of the MHA's published ZIPs), each flagged `locality` or `state_fallback`
  (`make taxins`). Stops if the ACS vintage differs from `config/ownership.json`.
- `ownership_cost.py` — monthly cost of owning the B9 home value (B11): VA
  loan amortised at the window-average PMMS 30-year rate (A7), plus the MHA's
  property tax and insurance from `mha_tax_insurance.csv`, and B8 utilities.
  Parameters are in `config/ownership.json`, explained in
  `docs/configuration.md`.

- `standards_check.py` — A14 evidence (`make standards`): rebuilds every 2026 BAH
  rate from the six anchor cells and `config/housing_standards.json`, and stops
  if any cell's interpolation share disagrees with the rates.
- `home_types.py` — the six DoD home types and the one blend formula (anchor,
  interpolated, markup above the top profile) shared by B12-B15, B23 and the map.
- `rent_by_type.py` — B29 (`make rent-types`): rent for each home type =
  B8 × the A15 metro building-type ratio, size-matched to equal bedrooms
  (D34), × the B10 SAFMR bedroom ratio. A single-family home is never below
  the townhouse of the same bedrooms; the 2 BR townhouse equals B8 (checked on
  every run).
- `ownership_by_type.py` — B30 (`make own-types`): home value for each type =
  B9 (a 3 BR home, D34) × the A16 ZIP building-type ratio at equal bedrooms ×
  the bedroom ratio from 3 BR, then B11's own model and B29 utilities. The
  townhouse sits halfway between the condo/co-op and single-family factors
  (D22). The typical size of each Zillow series is re-measured every run and
  the build stops if it no longer matches `config/ownership.json`; the
  all-homes value reproduces B11 (checked on every run). The manifest lists, as
  warnings, every MHA whose six home values leave DoD's order (`dod_order`) and
  every MHA that takes a ratio from a single ZIP (`ratios.*.mhas_on_one_zip`).
- `zip_rent_by_type.py` — B33 (`make zip-rent`, decision D36): rent for each
  home type in every real-MHA ZIP, for the ZIP view. The ZIP's base rent is its
  ZORI grossed up with the MHA's rent/utilities split, else its HUD SAFMR scaled to
  the MHA's ZORI level; the MHA's B29 factors give the home types. A base outside
  one third to three times the MHA's is left out. The MHA's own base reproduces
  B29 (checked on every run), and the manifest measures the scaled SAFMR against
  ZORI where a ZIP has both.
- `zip_ownership_by_type.py` — B34 (`make zip-own`, D36): ownership cost for each
  home type in every real-MHA ZIP: the ZIP's ZHVI with the MHA's B30 value ratios,
  the ZIP's A9 tax rate and A8 premium where published, B11's model and the MHA's
  utilities. The MHA's own inputs reproduce B30 (checked on every run).

- `density_to_mha.py` — B24: population density per MHA (urbanicity for the
  B19 regression, reduced H2) from the A9 population and the A2 ZCTA land areas,
  as sum(population) / sum(land) and population-weighted (`make density`, output in
  `data/interim/context_YYYY/`). Reads the ZCTA file's attribute table only.

Tests for all of them run on synthetic fixtures with `make test`.

## `metrics/` — 2.5 computed metrics

- `coverage_metrics.py` — B12-B15 in one run (`make metrics`, after
  `make benchmarks`). For each A12 profile and real MHA, tests BAH against its
  statutory design (37 U.S.C. 403(b)(3): local cost minus 5% of the *national*
  average for the grade): adequacy ratio = (BAH + member cost share) / cost,
  target 1.00, plus the dollar gap vs design, the plain coverage ratio, and a
  fixed-95% sensitivity column. The cost is the profile's A14 standard blended
  from B29 (rent, with a bedroom-matched B10 SAFMR cross-check) or B30 (buy); for
  E-5 that is the 2 BR townhouse, i.e. B8 and B11 (D19). Stops if B8 and B9 cover
  different months, if B11 was built from different B8/B9 files than the ones
  beside it, or if B29/B30 were built from a different B8/B11. Outputs go to
  `data/interim/metrics_YYYY/`. Stdlib only.

## `spatial/` — 2.6 spatial statistics

Tests hypothesis H1 (adequacy gaps cluster in space) on the CONUS MHAs; AK, HI and
territory codes are excluded. Run both with `make spatial` (after `make geometry`
and `make metrics`); outputs go to `data/interim/spatial_YYYY/`. Needs libpysal and
esda (PySAL); matplotlib for the map; spreg for B19.

- `build_weights.py` — B16 (`make weights`). k-nearest-neighbour weights (k = 6)
  between MHA representative points in EPSG:5070, ties broken on MHA code. Queen
  contiguity is built as a diagnostic: MHAs separated by County Cost Group counties
  touch no other MHA, and the manifest counts those islands.
- `spatial_stats.py` — B17 and B18 for every A12 profile × rent/buy ×
  `adequacy_gap` (primary) / `flat95_gap` (sensitivity): global Moran's I with a
  k = 4 / k = 8 / queen sensitivity check, LISA clusters (A13 codes) with a
  Benjamini-Hochberg FDR column, and Getis-Ord Gi* hot and cold spots. Fixed seed
  and permutation count, so a rerun gives the same result. Stops if B16 was built
  from a different B6 file. Draws the LISA cluster map of the primary test.
- `regression.py` — B19 (`make regression`, after `make spatial` and
  `make density`): hypothesis H2. Regresses the rent-mode `adequacy_gap` on log
  rent, 5-year annualised ZORI growth (from the A3 history, matched calendar
  months) and log population density (B24), on the B17 scope and weights. OLS
  with LM diagnostics and VIF, the Anselin (2005) rule to choose OLS, spatial lag
  or spatial error, and the chosen model by maximum likelihood (spreg); when the
  robust tests cannot separate lag from error, both are fitted and compared. It
  also compares the modelled MHAs with those that have no 5-year growth, and reruns
  the primary profile with 3-year growth. Stops if B8 was built from another A3
  file or B16 from another B6 file.

## `tiles/` — web tiles

- `build_mha_pmtiles.py` — tiles the B6 and B28 polygons together into
  `areas_YYYY.pmtiles` (B7) with tippecanoe, in one run so shared borders match.
  One layer, `areas`, with two properties: `code` (the join key) and `class`
  (`mha`, `ccg`, `unknown`); the frontend joins metrics with
  `promoteId: "code"` + feature-state (decision D9, data contract section 4).
- `build_zip_pmtiles.py` — B35 (`make zip-tiles`, decision D36): the ZIP view's
  polygons, one layer `zips` keyed on `zip` with the area code in `area`, every
  real-MHA and County Cost Group ZIP with a Census ZCTA (ICD 1.4.0), zoom 6–10 (data
  contract section 4b). Also writes
  `zipcodes_YYYY_features.csv`, the ZIP list B36 and check 4 read.
- `build_basemap.sh` — extracts a bounding box from a Protomaps daily planet
  build into `basemap.pmtiles` (A11 -> C4) with the pmtiles CLI.

## `handoff/` — 2.7 the Layer 2 -> Layer 3 handoff

Builds the files Layer 3 receives, exactly as `docs/data-contract.md` specifies
(`make handoff`, output in `data/processed/handoff/`):

- `contract.py` — the contract in code: schema version, field lists, status
  codes, caveat ids, rounding. Every builder and the validator import it.
- `build_manifest.py` (B22) — provenance of the build; its SHA-256 is the
  `build_id`, so it is written first.
- `build_payload.py` (B20) — the attribute payload for all 339 area codes, packed
  from B4 and B12-B15 with nothing recomputed.
- `build_ui_metadata.py` (B21) — labels, classes, colours, area names, and the
  status, caveat and source texts from `config/ui_text.json`.
- `build_hotspots.py` (B27) — the exploratory cluster overlay for `adequacy_gap`.
- `build_grid.py` (B31) — the rank × dependents × home type grid: BAH for 46
  cells and six benchmarks per mode per area, plus the A14 cost shares and
  standards; the browser computes each view (ICD 5b.4, `contract.grid_view`).
- `build_zip_lookup.py` (B32) — every crosswalk ZIP under its area code, for ZIP search.
- `build_zip_grid.py` (B36, D36) — the ZIP view's costs: per B35 ZIP its MHA code and
  the six home-type costs to rent and to buy from B33 and B34, in whole dollars, with
  caveat lists stored once in `caveat_sets`; the browser runs the ICD 5b.4 formula
  with the MHA's BAH (ICD 5c.3, `contract.zip_view`). A County Cost Group ZIP is
  written as its `area` alone and read as its group's B31 entry (ICD 1.4.0).
- `build_change.py` (B38, B39; plan P4.7, ICD 5d) — from 2027, the year-over-year change
  files: each current area's match against the year before (same, boundary_changed, new,
  regrouped, no_rate) and each current ZIP's area the year before, with the restated
  baseline's rent and buy blocks. The baseline pays the year before's delivered BAH and
  cost share (delivery/<year-1>, checked against its SHA256SUMS) against costs from the
  same download with the window moved back twelve months (`make base-benchmarks` into
  data/interim/base_<year>/, then build_grid.py and build_zip_grid.py on it). Its ZORI and
  ZHVI medians are chain-linked to the current window over the ZIPs measured in both
  (`zillow_to_mha.py --link-to`, plan P4.8), so Zillow's changing coverage is not a change. The
  reference formulas are `contract.change_view` and `contract.zip_change_view`.
- `validate_handoff.py` — contract checks 3-8, independent of the builders: types
  and rounding, B7 codes against B20, B36 ZIPs against B35, every B20, B31 and B36
  value against its source, references into B21, one `build_id`, and `SHA256SUMS`.

## `qa/` — 2.8 QA / validation report

- `qa_report.py` — B23 (`make qa`, after `make handoff`): runs the contract
  validator and `verify_hashes.py`, checks that the handoff was built from
  committed code, and records file sizes, counts by status, values whose map class
  changes with rounding (contract check 9), codes without a polygon (check 4), join
  coverage at every step, every stage warning, three MHAs traced from their ZIP
  values to B20 with each ratio recomputed, the grid formula on B31 against B20
  and two off-standard grid cells recomputed, the ZIP view on B36 (section 9c),
  ZORI against SAFMR, the H1 and H2
  statistical caveats, and every caveat text the map shows. Writes
  `data/processed/qa/qa_YYYY.md` and its manifest; exit 1 if a check fails.
- `change_evidence.py` — B40 (`make change-evidence`, after `make deliver`; plan P4.8):
  evidence on the year-over-year change, not shown on the site. E0 sets each MHA's
  change in the all-ZIP rent index beside the change over the ZIPs measured in both
  windows (Zillow's coverage changes between windows); E1 the BAH change for every rank
  and dependency status; E2 how BAH tracked rents (OLS, HC3); E3 MHAs crossing adequacy
  1.00 and coverage 0.95, with the rate and market effects; E4 Moran's I and the LISA
  transitions on the B16 specification. E1-E3 read only `delivery/<year>/`; a step
  without its inputs is recorded as not run. Writes `docs/evidence/change_YYYY.md` and a
  manifest that `make evidence` collects.

## Verifying a build

`make verify` (`tools/verify_hashes.py`) checks every SHA-256 the manifests
record: committed evidence copies, config hashes, the chain from fetched raw
files through each stage, and, where `data/` holds pipeline output, the live
files. Run it after `make evidence`; it should end with "all recorded hashes
agree". `make evidence` collects only the build year's files (a path that names
another year is skipped), so an older year's outputs can stay under `data/`.

## End to end, and delivery

`make layer2` runs every stage from `data/raw` (no refetch) through B24, B19, the
handoff, B23 and the evidence and hash checks (data contract check 1).
`make deliver-check` runs the six D10 gates in `tools/deliver_handoff.py`: every
Layer 1–2 node complete or scrapped (W1 aside), contract checks 3–8, `make verify`,
a passing B23 for this exact build, a build from committed code, and a written W1.
`make deliver` runs them and only then copies the nine files, `SHA256SUMS` and the
B23 report into `delivery/YYYY/`, the one place processed data enters the
repository (data contract section 12).

## `check_config.py`

Validates `config/profiles.json` (A12) and `config/classification.json` (A13):
pay grades exist in the BAH release, bedroom counts fit SAFMR, class breaks,
colours, labels, metric roles and modes, and the cluster legend and FDR marker
line up. It also keeps the two files to values only: explanations live in
[`docs/configuration.md`](../docs/configuration.md), because stages record each
config's SHA-256 and a wording edit would otherwise make the evidence stale.

## Convention for new scripts

Copy the shape of `ingest_bah_ascii.py`: locate canonical inputs, parse to a
documented spec, fail loudly on schema drift, write tidy outputs, record a
manifest. The part that changes per source is the schema/validation guard.
