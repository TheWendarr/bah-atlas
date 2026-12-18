# BAH Atlas pipeline. The year comes from config/profiles.json; `make set-year YEAR=<year>`
# rolls the configs to a new BAH year (docs/REPRODUCING.md, section 10).
PYTHON ?= python3
# CONFIG_DIR: a folder whose config files replace config/'s of the same name for this run
# (pipeline/configpath.py), e.g. an earlier year's profiles and housing standards.
CONFIG_DIR ?=
ifneq ($(strip $(CONFIG_DIR)),)
export BAH_CONFIG_DIR := $(abspath $(CONFIG_DIR))
endif
ifndef YEAR
YEAR := $(shell $(PYTHON) pipeline/configpath.py bah_year)
endif
# SITE_YEAR: the delivery the site is built from (web/site.config.json), which stays on the
# last published year while YEAR (the config) is rolled forward to build the next one. The
# web tests, golden files and host check read the delivered files, so they follow the site.
ifndef SITE_YEAR
SITE_YEAR := $(shell $(PYTHON) -c "import json; print(json.load(open('web/site.config.json'))['year'])")
endif
BAH_ZIP  ?= data/raw/BAH-ASCII-$(YEAR).zip
# geopandas reads the zipped shapefile directly. (The note sits on its own line: a comment
# after a value leaves the spaces before it in the value.)
ZCTA_SHP ?= data/raw/cb_2020_us_zcta520_500k.zip
COMPONENTS_PDF ?= data/raw/dod_bah_rate_components_$(YEAR).pdf
INTERIM  ?= data/interim/bah_$(YEAR)
PROCESSED?= data/processed
BENCH    ?= data/interim/benchmarks_$(YEAR)
METRICS  ?= data/interim/metrics_$(YEAR)
SPATIAL  ?= data/interim/spatial_$(YEAR)
# Neighbours per MHA in the B16 k-nearest-neighbour weights.
KNN_K    ?= 6
ZORI_CSV ?= data/raw/Zip_zori_uc_sfrcondomfr_sm_month.csv
ZHVI_CSV ?= data/raw/Zip_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv
# A15 (metro ZORI by building type) and A16 (ZIP ZHVI by building type and bedrooms), decision D19.
ZORI_METRO = data/raw/Metro_zori_uc
ZHVI_ZIP   = data/raw/Zip_zhvi
A16_ARGS = --zhvi-sfr $(ZHVI_ZIP)_uc_sfr_tier_0.33_0.67_sm_sa_month.csv \
	--zhvi-condo $(ZHVI_ZIP)_uc_condo_tier_0.33_0.67_sm_sa_month.csv \
	$(foreach n,1 2 3 4,--zhvi-br$(n) $(ZHVI_ZIP)_bdrmcnt_$(n)_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv)
# A5: the HUD SAFMR vintage registered for YEAR (pipeline/fetch/fetch_sources.py).
A5_FIELD = $(shell $(PYTHON) pipeline/fetch/fetch_sources.py --year $(YEAR) --field A5 $(1))
ifndef SAFMR_XLSX
SAFMR_XLSX := data/raw/$(call A5_FIELD,filename)
endif
ifndef SAFMR_VINTAGE
SAFMR_VINTAGE := $(call A5_FIELD,vintage)
endif
ifndef SAFMR_EFFECTIVE
SAFMR_EFFECTIVE := $(call A5_FIELD,effective)
endif
PMMS_CSV ?= data/raw/PMMS_history.csv
ACS_JSON ?= data/raw/acs5_2024_zcta.json
FIO_XLSX ?= data/raw/Supporting_Underlying_Metrics_and_Disclaimer_for_Analyses_of_US_Homeowners_Insurance_Markets_2018-2022.xlsx
# Benchmark time window override; empty = config/profiles.json's benchmark_window (set by
# `make set-year`), or the BAH calendar year when the config has none (the 2026 build).
WINDOW   ?=
WINDOW_ARG = $(if $(WINDOW),--window $(WINDOW),)
# Plan P4.8 (decision 18 Dec 2026): the restated year before chain-links its ZORI and ZHVI
# MHA medians to the current window over the ZIPs measured in both (base-benchmarks sets LINK).
LINK_ARG = $(if $(LINK),--link-to $(LINK),)

# Year-over-year change (plan P4, ICD 5d): from 2027 the build also restates the year before
# (P4-D1 A). BASE_DIR holds that run, kept apart from the current one (verify_hashes reads
# it as its own run). BASE_DELIVERY is the year before's delivery: its BAH and cost shares.
# CHANGE is empty for a year with no delivered year before it (the 2026 build).
BASE_YEAR     := $(shell echo $$(( $(YEAR) - 1 )))
BASE_DIR      ?= data/interim/base_$(YEAR)
BASE_DELIVERY ?= delivery/$(BASE_YEAR)
CHANGE        := $(if $(wildcard $(BASE_DELIVERY)/grid_$(BASE_YEAR).json),yes,)
CHANGE_FILES   = $(if $(CHANGE),change_$(YEAR).json zipchange_$(YEAR).json,)

.PHONY: all fetch set-year check-config ingest geometry non-mha components tiles basemap land-masks handoff standards \
	benchmarks zori zhvi safmr taxins ownership rent-types own-types zip-tiles zip-rent zip-own metrics weights spatial density regression qa layer2 deliver-check deliver test clean \
	base-benchmarks

# The stages run in the order written. Most of that order is in the recipes and their
# comments ("run `make ingest` first"), not in prerequisites, so `make -j` would start a
# stage before the files it reads exist. This keeps every run serial whatever MAKEFLAGS says.
.NOTPARALLEL:

all: check-config geometry non-mha components tiles zip-tiles benchmarks metrics spatial

# Stage 0: pull every auto-pullable Layer 1 source into data/raw (A2-A7).
# FETCH_ARGS passes node ids and flags, e.g. FETCH_ARGS="--force A3 A4 A7 A15 A16" to
# replace the Zillow and Freddie Mac files with this month's (archive the old ones first).
fetch:
	$(PYTHON) pipeline/fetch/fetch_sources.py --year $(YEAR) $(FETCH_ARGS)

# Roll config/profiles.json, housing_standards.json and ui_text.json to YEAR: cost shares
# from the year's out-of-pocket PDF (A12), the benchmark window from the Zillow files (or
# WINDOW=), the year in the source titles. Run again after a quarterly fetch to move the
# window. Needs A12 in data/raw and, without WINDOW=, the Zillow files.
set-year:
	$(PYTHON) tools/set_bah_year.py --year $(YEAR) $(WINDOW_ARG) $(SET_YEAR_ARGS)
	$(PYTHON) pipeline/check_config.py

# Validate the authored config nodes A12 (profiles), A13 (classification) and A14 (standards).
check-config:
	$(PYTHON) pipeline/check_config.py

# Stage 1: translate the DTMO BAH ASCII release into tidy CSVs + manifest (A1 -> B1-B4).
ingest: $(BAH_ZIP)
	$(PYTHON) pipeline/ingest/ingest_bah_ascii.py --zip $(BAH_ZIP) --out $(INTERIM)

# Stage 2: dissolve ZCTA polygons up to MHA level using the ingested crosswalk (-> B6).
geometry: ingest
	$(PYTHON) pipeline/geometry/build_mha_geometry.py \
		--crosswalk $(INTERIM)/zip_mha_geo.csv \
		--zcta $(ZCTA_SHP) \
		--out $(PROCESSED)/mha_$(YEAR).gpkg

# County Cost Group and territory-bucket polygons by the same dissolve as B6
# (A2 + B1 -> B28). DoD publishes none, so they are marked non-authoritative and
# kept out of the spatial statistics. Reads B1, so run `make ingest` first.
non-mha:
	$(PYTHON) pipeline/geometry/build_mha_geometry.py --classes ccg,unknown \
		--crosswalk $(INTERIM)/zip_mha.csv \
		--zcta $(ZCTA_SHP) \
		--out $(PROCESSED)/non_mha_$(YEAR).gpkg

# Rent/utilities split per MHA from the DTMO component breakdown PDF (A6 -> B5).
# Cross-checks codes against B3, so run `make ingest` first.
components:
	$(PYTHON) pipeline/ingest/ingest_rate_components.py \
		--pdf $(COMPONENTS_PDF) \
		--out $(INTERIM) \
		--mha-names $(INTERIM)/mha_names.csv

# Tile every area for MapLibre as one layer `areas` keyed on `code` (B6 + B28 -> B7,
# decision D9; docs/data-contract.md section 4). Needs tippecanoe >= 2.17.
# The MHA-only archive this replaced (mha_YYYY.pmtiles) and its manifest are
# removed first, so `make evidence` does not copy a retired B7 manifest.
tiles:
	rm -f $(PROCESSED)/mha_$(YEAR).pmtiles $(PROCESSED)/mha_$(YEAR)_manifest.json
	$(PYTHON) pipeline/tiles/build_mha_pmtiles.py \
		--geojson $(PROCESSED)/mha_$(YEAR).geojson \
		--non-mha $(PROCESSED)/non_mha_$(YEAR).geojson \
		--out $(PROCESSED)/areas_$(YEAR).pmtiles

# The ZIP view's polygons (A2 + B1 -> B35, decision D36; docs/data-contract.md section 4b):
# one layer `zips` keyed on `zip`, every real-MHA ZIP with a ZCTA, zoom 6-10.
# Needs tippecanoe >= 2.17 and `make ingest` first.
zip-tiles:
	$(PYTHON) pipeline/tiles/build_zip_pmtiles.py --zcta $(ZCTA_SHP) \
		--crosswalk $(INTERIM)/zip_mha.csv --out $(PROCESSED)/zipcodes_$(YEAR).pmtiles

# Self-hosted basemap cut from a Protomaps daily build (A11). Needs the pmtiles CLI.
# Override with e.g. `MAXZOOM=6 make basemap`; see the script header.
basemap:
	bash pipeline/tiles/build_basemap.sh

# A17 + A2 -> B37: the U.S. and foreign land polygons the basemap style draws under the
# choropleth and tests labels against (D39). Needs data/raw/cb_2020_us_zcta520_500k.zip;
# downloads the pinned Natural Earth files into data/raw on first run.
land-masks:
	$(PYTHON) pipeline/tiles/build_land_masks.py

# A14 evidence: the housing standards table reproduces the year's BAH rates (D18).
# Reads B4 (`make ingest`); stops if any cell's share disagrees with the rates.
standards:
	$(PYTHON) pipeline/benchmarks/standards_check.py --bah-rates $(INTERIM)/bah_rates.csv --out $(BENCH)

# --- 2.3 MHA benchmarks + 2.4 ownership metrics (B8-B11) ---------------------
# Each reads a ZIP-level Layer 1 source and rolls it up to the MHA through the B1
# crosswalk. Needs `make ingest` and `make components` first (B1, B5).
# Override the window with e.g. `make benchmarks WINDOW=2026-01:2026-06`.
benchmarks: zori zhvi safmr taxins ownership standards rent-types own-types zip-rent zip-own

# A3 + B5 -> B8: ZORI at MHA, grossed up to utilities-inclusive.
zori:
	$(PYTHON) pipeline/benchmarks/zillow_to_mha.py --series zori --csv $(ZORI_CSV) \
		--crosswalk $(INTERIM)/zip_mha.csv --rate-components $(INTERIM)/rate_components.csv \
		--out $(BENCH) $(WINDOW_ARG) $(LINK_ARG)

# A4 -> B9: ZHVI at MHA.
zhvi:
	$(PYTHON) pipeline/benchmarks/zillow_to_mha.py --series zhvi --csv $(ZHVI_CSV) \
		--crosswalk $(INTERIM)/zip_mha.csv --out $(BENCH) $(WINDOW_ARG) $(LINK_ARG)

# A5 -> B10: 0-4 bedroom SAFMRs at MHA.
safmr:
	$(PYTHON) pipeline/benchmarks/safmr_to_mha.py --xlsx $(SAFMR_XLSX) \
		--vintage "$(SAFMR_VINTAGE)" --effective "$(SAFMR_EFFECTIVE)" \
		--crosswalk $(INTERIM)/zip_mha.csv --out $(BENCH)

# A9 ACS + A8 FIO -> per-MHA property tax rate and homeowners premium for B11
# (decision 2.7). The ACS pull needs CENSUS_API_KEY at `make fetch` time.
taxins:
	$(PYTHON) pipeline/benchmarks/tax_insurance_to_mha.py --acs $(ACS_JSON) --fio $(FIO_XLSX) \
		--crosswalk $(INTERIM)/zip_mha.csv --out $(BENCH)

# A7 + B9 + A8 tax/insurance (+ B8 utilities) -> B11: monthly ownership cost;
# parameters in config/ownership.json.
ownership: zori zhvi taxins
	$(PYTHON) pipeline/benchmarks/ownership_cost.py --zhvi $(BENCH)/mha_zhvi.csv \
		--zori $(BENCH)/mha_zori.csv --tax-insurance $(BENCH)/mha_tax_insurance.csv \
		--pmms $(PMMS_CSV) --out $(BENCH) $(WINDOW_ARG)

# B8 + B10 + A15 (+ A4 metro names) -> B29: rent for each of DoD's six home types (D19).
# The 2 BR townhouse equals B8 (checked). Needs `make zori safmr` first.
rent-types:
	$(PYTHON) pipeline/benchmarks/rent_by_type.py --zori $(BENCH)/mha_zori.csv --safmr $(BENCH)/mha_safmr.csv \
		--metro-sfr $(ZORI_METRO)_sfr_sm_month.csv --metro-mfr $(ZORI_METRO)_mfr_sm_month.csv \
		--metro-all $(ZORI_METRO)_sfrcondomfr_sm_month.csv --zip-metro $(ZHVI_CSV) \
		--crosswalk $(INTERIM)/zip_mha.csv --out $(BENCH)

# B9 + A16 + B29 utilities + B11's model -> B30: ownership cost for each home type (D19).
# Townhouse between condo and single-family (D22 option B); the all-homes value reproduces
# B11 (checked). Needs `make ownership rent-types` first.
own-types:
	$(PYTHON) pipeline/benchmarks/ownership_by_type.py --zhvi $(BENCH)/mha_zhvi.csv --zhvi-all $(ZHVI_CSV) \
		$(A16_ARGS) --crosswalk $(INTERIM)/zip_mha.csv --rent-by-type $(BENCH)/mha_rent_by_type.csv \
		--tax-insurance $(BENCH)/mha_tax_insurance.csv --pmms $(PMMS_CSV) \
		--ownership $(BENCH)/mha_ownership.csv --out $(BENCH) $(WINDOW_ARG)

# B8 + B10 + B29 -> B33: rent for each home type in every real-MHA ZIP (D36): the ZIP's ZORI,
# else its HUD SAFMR scaled to the MHA's ZORI level, with the MHA's B29 factors.
zip-rent: rent-types
	$(PYTHON) pipeline/benchmarks/zip_rent_by_type.py --zip-zori $(BENCH)/zip_zori.csv --zori $(BENCH)/mha_zori.csv \
		--zip-safmr $(BENCH)/zip_safmr.csv --safmr $(BENCH)/mha_safmr.csv \
		--rent-by-type $(BENCH)/mha_rent_by_type.csv --crosswalk $(INTERIM)/zip_mha.csv --out $(BENCH)

# B9 + B30 + A8/A9 + A7 -> B34: ownership cost for each home type in every real-MHA ZIP (D36):
# the ZIP's ZHVI with the MHA's B30 factors, the ZIP's tax rate and premium where published.
# --- Year-over-year baseline (plan P4, P4-D1 A) -------------------------------
# The cost stages again, on the same download with the window moved back twelve months
# (tools/base_window.py) and on the current year's geography, into BASE_DIR. Every other
# input is the current build's (B5 rent shares, SAFMR bedroom ratios, A8), so the two years
# differ only where the market moved. ZORI and ZHVI are chain-linked to the current window over
# the ZIPs measured in both (plan P4.8, LINK), so Zillow's changing coverage is not counted as
# a change. `make handoff` turns it into B38 and B39.
# Skipped for a year with no delivered year before it.
base-benchmarks:
ifeq ($(CHANGE),yes)
	$(MAKE) zori zhvi safmr taxins ownership rent-types own-types zip-rent zip-own \
		BENCH=$(BASE_DIR)/benchmarks WINDOW=$$($(PYTHON) tools/base_window.py) LINK=$(BENCH)
else
	@echo "base-benchmarks: no $(BASE_DELIVERY)/grid_$(BASE_YEAR).json, so $(YEAR) has no year-over-year change; skipped"
endif

zip-own: own-types
	$(PYTHON) pipeline/benchmarks/zip_ownership_by_type.py --zip-zhvi $(BENCH)/zip_zhvi.csv --zhvi $(BENCH)/mha_zhvi.csv \
		--own-by-type $(BENCH)/mha_ownership_by_type.csv --tax-insurance $(BENCH)/mha_tax_insurance.csv \
		--acs $(ACS_JSON) --fio $(FIO_XLSX) --pmms $(PMMS_CSV) --crosswalk $(INTERIM)/zip_mha.csv \
		--out $(BENCH) $(WINDOW_ARG)

# --- 2.8 context joins (B24) ------------------------------------------------
# A9 population + A2 ZCTA land area -> B24: population density per MHA, the
# urbanicity predictor for B19 (reduced H2, decision D8). Reads B1 (`make ingest`).
CONTEXT  ?= data/interim/context_$(YEAR)
density:
	$(PYTHON) pipeline/benchmarks/density_to_mha.py --acs $(ACS_JSON) --zcta $(ZCTA_SHP) \
		--crosswalk $(INTERIM)/zip_mha.csv --out $(CONTEXT)

# --- 2.5 computed metrics (B12-B15) ------------------------------------------
# Adequacy ratio and gap vs the statutory design, coverage ratio, flat-95% sensitivity
# gap, and dollar surplus for every A12 profile x real MHA, each against the cost of
# the profile's A14 housing standard (D19): rent (B29, with the B10 SAFMR cross-check)
# and buy (B30). E-5's standard is the 2 BR townhouse: B8 in rent mode, B30 th2 in buy mode (D22).
# Needs `make benchmarks` first; stops if B8 and B9 cover different months.
metrics:
	$(PYTHON) pipeline/metrics/coverage_metrics.py --bah-rates $(INTERIM)/bah_rates.csv \
		--zori $(BENCH)/mha_zori.csv --safmr $(BENCH)/mha_safmr.csv --rent-by-type $(BENCH)/mha_rent_by_type.csv \
		--ownership $(BENCH)/mha_ownership.csv --own-by-type $(BENCH)/mha_ownership_by_type.csv --out $(METRICS)

# --- 2.6 spatial statistics (B16-B18) ----------------------------------------
# B6 -> B16: k-nearest-neighbour weights for the CONUS MHAs (AK, HI excluded), with
# queen contiguity built alongside as a diagnostic. Needs `make geometry` first.
weights:
	$(PYTHON) pipeline/spatial/build_weights.py --geometry $(PROCESSED)/mha_$(YEAR).gpkg \
		--k $(KNN_K) --out $(SPATIAL)

# B12/B14 + B16 -> B17, B18: global Moran's I, LISA and Getis-Ord Gi* for every A12
# profile x rent/buy x adequacy_gap (primary) / flat95_gap (sensitivity), plus a LISA
# cluster map of the primary test. Needs `make metrics` first. Reproducible: fixed
# seed; override with e.g. `make spatial PERMUTATIONS=999` for a quick run. 99,999 is the
# recorded run (18 Oct 2026): at 9,999 the smallest local p sat above the FDR cut-off.
PERMUTATIONS ?= 99999
SEED ?= 2026
spatial: weights
	$(PYTHON) pipeline/spatial/spatial_stats.py --geometry $(PROCESSED)/mha_$(YEAR).gpkg \
		--weights-manifest $(SPATIAL)/weights_manifest.json \
		--rent-metrics $(METRICS)/mha_rent_metrics.csv --buy-metrics $(METRICS)/mha_buy_metrics.csv \
		--permutations $(PERMUTATIONS) --seed $(SEED) --out $(SPATIAL)

# B12 + B8 + A3 history + B24 + B16 -> B19: spatial regression for H2 (reduced chain,
# decision D8). Rent growth is annualised over GROWTH_YEARS before the B8 window
# (5, decided 18 Oct 2026). Needs `make spatial` (B16) first; runs `make density`.
GROWTH_YEARS ?= 5
# Sensitivity run of the primary profile with a shorter growth window, which keeps the MHAs
# whose ZIPs have no ZORI in the 5-year start window (0 turns it off).
SENS_GROWTH_YEARS ?= 3
regression: density
	$(PYTHON) pipeline/spatial/regression.py --geometry $(PROCESSED)/mha_$(YEAR).gpkg \
		--weights-manifest $(SPATIAL)/weights_manifest.json \
		--rent-metrics $(METRICS)/mha_rent_metrics.csv \
		--zori $(BENCH)/mha_zori.csv --zori-manifest $(BENCH)/mha_zori_manifest.json --zori-csv $(ZORI_CSV) \
		--crosswalk $(INTERIM)/zip_mha.csv --density $(CONTEXT)/mha_density.csv \
		--growth-years $(GROWTH_YEARS) --sensitivity-growth-years $(SENS_GROWTH_YEARS) \
		--seed $(SEED) --out $(SPATIAL)

# --- 2.7 Layer 2 -> Layer 3 handoff (B22, B20, B21, B27, B31, B32, B36; docs/data-contract.md) ---
# Writes the nine delivered files and SHA256SUMS into $(HANDOFF), then validates them
# against the contract (checks 3-8). Runs `verify` first, so the hash chain behind the
# build is proven before B22 records it. A full rebuild from data/raw is
# `make all handoff`. Afterwards run `make evidence verify` to record the B22 manifest.
# Any earlier B23 output ($(QA)) is deleted first; rerun `make qa` after a handoff.
HANDOFF ?= $(PROCESSED)/handoff
HANDOFF_PY = $(PYTHON) pipeline/handoff
handoff:
	@# A new handoff makes any earlier B23 report stale: its manifest records the old files' hashes,
	@# and `make evidence` would copy it beside the new B22 and fail `make verify`. Remove it first.
	rm -rf $(QA) docs/evidence/qa_$(YEAR)_manifest.json
	$(PYTHON) tools/collect_evidence.py --no-tests
	$(PYTHON) tools/verify_hashes.py
	mkdir -p $(HANDOFF)
	cp $(PROCESSED)/areas_$(YEAR).pmtiles $(PROCESSED)/zipcodes_$(YEAR).pmtiles $(HANDOFF)/
	$(HANDOFF_PY)/build_manifest.py --year $(YEAR) --out $(HANDOFF)/build_manifest_$(YEAR).json
	$(HANDOFF_PY)/build_payload.py --year $(YEAR) --names $(INTERIM)/mha_names.csv \
		--bah-rates $(INTERIM)/bah_rates.csv --rent $(METRICS)/mha_rent_metrics.csv \
		--buy $(METRICS)/mha_buy_metrics.csv --ownership $(BENCH)/mha_ownership.csv \
		--spatial-manifest $(SPATIAL)/spatial_stats_manifest.json \
		--build-manifest $(HANDOFF)/build_manifest_$(YEAR).json --out $(HANDOFF)/payload_$(YEAR).json
	$(HANDOFF_PY)/build_ui_metadata.py --year $(YEAR) --names $(INTERIM)/mha_names.csv \
		--coverage-manifest $(METRICS)/coverage_metrics_manifest.json \
		--tax-manifest $(BENCH)/mha_tax_insurance_manifest.json \
		--spatial-manifest $(SPATIAL)/spatial_stats_manifest.json \
		--regression-manifest $(SPATIAL)/regression_manifest.json \
		--build-manifest $(HANDOFF)/build_manifest_$(YEAR).json --out $(HANDOFF)/ui_metadata_$(YEAR).json
	$(HANDOFF_PY)/build_hotspots.py --year $(YEAR) --spatial-stats $(SPATIAL)/mha_spatial_stats.csv \
		--spatial-manifest $(SPATIAL)/spatial_stats_manifest.json --payload $(HANDOFF)/payload_$(YEAR).json \
		--build-manifest $(HANDOFF)/build_manifest_$(YEAR).json --out $(HANDOFF)/hotspots_$(YEAR).json
	$(HANDOFF_PY)/build_grid.py --year $(YEAR) --names $(INTERIM)/mha_names.csv \
		--bah-rates $(INTERIM)/bah_rates.csv --rent-by-type $(BENCH)/mha_rent_by_type.csv \
		--own-by-type $(BENCH)/mha_ownership_by_type.csv --ownership $(BENCH)/mha_ownership.csv \
		--build-manifest $(HANDOFF)/build_manifest_$(YEAR).json --out $(HANDOFF)/grid_$(YEAR).json
	$(HANDOFF_PY)/build_zip_lookup.py --year $(YEAR) --zip-mha $(INTERIM)/zip_mha.csv \
		--build-manifest $(HANDOFF)/build_manifest_$(YEAR).json --out $(HANDOFF)/zips_$(YEAR).json
	$(HANDOFF_PY)/build_zip_grid.py --year $(YEAR) --zip-rent $(BENCH)/zip_rent_by_type.csv \
		--zip-own $(BENCH)/zip_ownership_by_type.csv --features $(PROCESSED)/zipcodes_$(YEAR)_features.csv \
		--build-manifest $(HANDOFF)/build_manifest_$(YEAR).json --out $(HANDOFF)/zipgrid_$(YEAR).json
ifeq ($(CHANGE),yes)
	$(HANDOFF_PY)/build_grid.py --year $(YEAR) --names $(INTERIM)/mha_names.csv \
		--bah-rates $(INTERIM)/bah_rates.csv --rent-by-type $(BASE_DIR)/benchmarks/mha_rent_by_type.csv \
		--own-by-type $(BASE_DIR)/benchmarks/mha_ownership_by_type.csv \
		--ownership $(BASE_DIR)/benchmarks/mha_ownership.csv \
		--build-manifest $(HANDOFF)/build_manifest_$(YEAR).json --out $(BASE_DIR)/grid_base.json
	$(HANDOFF_PY)/build_zip_grid.py --year $(YEAR) --zip-rent $(BASE_DIR)/benchmarks/zip_rent_by_type.csv \
		--zip-own $(BASE_DIR)/benchmarks/zip_ownership_by_type.csv \
		--features $(PROCESSED)/zipcodes_$(YEAR)_features.csv \
		--build-manifest $(HANDOFF)/build_manifest_$(YEAR).json --out $(BASE_DIR)/zipgrid_base.json
	$(HANDOFF_PY)/build_change.py --year $(YEAR) --grid $(HANDOFF)/grid_$(YEAR).json \
		--zipgrid $(HANDOFF)/zipgrid_$(YEAR).json --base-grid $(BASE_DIR)/grid_base.json \
		--base-zipgrid $(BASE_DIR)/zipgrid_base.json --base-bench $(BASE_DIR)/benchmarks --bench $(BENCH) \
		--crosswalk $(INTERIM)/zip_mha.csv --base-delivery $(BASE_DELIVERY) \
		--build-manifest $(HANDOFF)/build_manifest_$(YEAR).json --out-dir $(HANDOFF)
endif
	cd $(HANDOFF) && sha256sum areas_$(YEAR).pmtiles payload_$(YEAR).json ui_metadata_$(YEAR).json \
		hotspots_$(YEAR).json grid_$(YEAR).json zips_$(YEAR).json zipcodes_$(YEAR).pmtiles zipgrid_$(YEAR).json \
		$(CHANGE_FILES) build_manifest_$(YEAR).json > SHA256SUMS
	$(HANDOFF_PY)/validate_handoff.py --year $(YEAR) --handoff $(HANDOFF)

# --- 2.8 QA / validation report (B23) ----------------------------------------
# Reads the handoff and the tables behind it; writes qa_YYYY.md and its manifest to
# $(QA) (git-ignored: the report enters the repository only with the D10 delivery).
# Runs validate_handoff.py and verify_hashes.py itself; exit 1 if any check fails.
# Choose the three traced MHAs with e.g. `make qa TRACE="CO018 TX283 MA119"`.
QA ?= $(PROCESSED)/qa
qa:
	$(PYTHON) pipeline/qa/qa_report.py --year $(YEAR) --handoff $(HANDOFF) --out $(QA) \
		$(if $(TRACE),--trace $(TRACE),)

# --- Layers 1-2 end to end, and the D10 delivery -------------------------------
# One command from data/raw to a validated handoff and its QA report (data contract
# check 1): every stage, B24 and B19, the handoff, evidence and hash checks, B23,
# then evidence and hash checks again so the B23 manifest is recorded. Each step is a
# separate make call because make runs a target only once per invocation.
layer2:
	$(MAKE) all
	$(MAKE) regression
	$(MAKE) base-benchmarks
	$(MAKE) handoff
	$(MAKE) evidence
	$(MAKE) verify
	$(MAKE) qa
	$(MAKE) evidence
	$(MAKE) verify

# Decision D10 (data contract section 12): copy the validated handoff and the B23
# report into delivery/$(YEAR)/, the only place processed data enters the repository.
# deliver-check runs the gates (tracker, contract, hashes, B23, provenance, W1) and
# changes nothing; deliver runs them and copies only if all pass.
DELIVERY ?= delivery/$(YEAR)
deliver-check:
	$(PYTHON) tools/deliver_handoff.py --year $(YEAR) --handoff $(HANDOFF) --qa $(QA) --dest $(DELIVERY) --check

# A re-delivery supersedes the folder: `make deliver REPLACE=1`, logged in ICD section 13.
deliver:
	$(PYTHON) tools/deliver_handoff.py --year $(YEAR) --handoff $(HANDOFF) --qa $(QA) --dest $(DELIVERY) \
		$(if $(REPLACE),--replace,)

# Raw-input archive (tools/raw_archive.py): a private copy of every raw file a published
# build read, so the build can be restored and rebuilt after `make fetch` overwrites them.
# The archive lives outside the repository (third-party files): set BAH_ARCHIVE, e.g.
#   export BAH_ARCHIVE=/mnt/bulkstore/bah-atlas-archive
#   make archive            the 2026 capstone build's inputs: B22 raw inputs + B37 basemap inputs
#   make archive-check      decompress every object and check its SHA-256
#   make restore            rebuild data/raw/ from the archive (FORCE=1 overwrites differing files)
VINTAGE ?= $(YEAR)
ARCHIVE_MANIFESTS ?= delivery/$(VINTAGE)/build_manifest_$(VINTAGE).json docs/evidence/basemap_land_manifest.json
.PHONY: archive archive-check restore
archive:
	$(PYTHON) tools/raw_archive.py archive --vintage $(VINTAGE) $(foreach m,$(ARCHIVE_MANIFESTS),--manifest $(m))

archive-check:
	$(PYTHON) tools/raw_archive.py check --vintage $(VINTAGE)

restore:
	$(PYTHON) tools/raw_archive.py restore --vintage $(VINTAGE) $(if $(FORCE),--force,)

# Unit tests against synthetic fixtures (no downloads needed).
test:
	$(PYTHON) -m unittest discover -s tests -v

clean:
	rm -rf $(CONTEXT) $(SPATIAL) $(METRICS) $(BENCH) $(INTERIM) $(BASE_DIR) $(PROCESSED)/mha_$(YEAR).gpkg $(PROCESSED)/mha_$(YEAR).geojson \
		$(PROCESSED)/mha_$(YEAR).pmtiles $(PROCESSED)/mha_$(YEAR)_manifest.json \
		$(PROCESSED)/mha_$(YEAR)_geometry_manifest.json \
		$(PROCESSED)/non_mha_$(YEAR).gpkg $(PROCESSED)/non_mha_$(YEAR).geojson \
		$(PROCESSED)/non_mha_$(YEAR)_geometry_manifest.json \
		$(PROCESSED)/areas_$(YEAR).pmtiles $(PROCESSED)/areas_$(YEAR)_manifest.json \
		$(PROCESSED)/zipcodes_$(YEAR).pmtiles $(PROCESSED)/zipcodes_$(YEAR)_manifest.json \
		$(PROCESSED)/zipcodes_$(YEAR)_features.csv

# --- Project tracking (living WBS) -------------------------------------------
# Source of truth: docs/wbs/nodes.csv and docs/wbs/milestones.csv.
.PHONY: change-evidence
.PHONY: wbs wbs-week wbs-show start done scrap wbs-sync wbs-sync-dry evidence verify hooks host-check site-check web-e2e-live web-deps web-build web-dev web-style web-golden web-test web-e2e web-perf

# Mark nodes in progress / complete / scrapped and regenerate docs/WBS.md and the
# progress index (docs/progress/README.md) in one step.
#   make start N="A3 A6"     make done N="A3-A6 B5"     make scrap N=B26     make wbs-show N=B7
start:
	$(PYTHON) tools/wbs.py start $(N)

done:
	$(PYTHON) tools/wbs.py done $(N)

scrap:
	$(PYTHON) tools/wbs.py scrap $(N)

wbs-show:
	$(PYTHON) tools/wbs.py show $(N)

# Regenerate docs/WBS.md and the progress index from the CSVs.
wbs:
	$(PYTHON) tools/wbs_render.py

# Regenerate docs/WBS.md and docs/progress/README.md, and scaffold this week's
# progress note on the five-part template. The milestone is chosen by date;
# override with e.g. `make wbs-week M=M5`. SINCE=YYYY-MM-DD widens the note to cover
# weeks that had no note of their own.
wbs-week:
	$(PYTHON) tools/wbs_render.py --new-entry $(if $(M),--milestone $(M),) $(if $(SINCE),--since $(SINCE),)

# Copy pipeline manifests and the unit-test result into docs/evidence/ so
# progress notes can link to results. Run after the pipeline, before wbs-week.
evidence:
	$(PYTHON) tools/collect_evidence.py --year $(YEAR)

# B40 (plan P4.8): evidence on the year-over-year change, after the delivery. E1-E3 read
# delivery/$(YEAR); E0 needs both rent-index runs and E4 the MHA polygons, so the full run is
# on the build machine. Then `make evidence` copies its manifest into docs/evidence/.
CHANGE_EVIDENCE ?= data/interim/change_$(YEAR)
EVIDENCE_PERMUTATIONS ?= 9999
change-evidence:
	$(PYTHON) pipeline/qa/change_evidence.py --year $(YEAR) --delivery $(DELIVERY) \
		--bench $(BENCH) --base-bench $(BASE_DIR)/benchmarks --geometry $(PROCESSED)/mha_$(YEAR).gpkg \
		--out $(CHANGE_EVIDENCE) --report docs/evidence/change_$(YEAR).md \
		--permutations $(EVIDENCE_PERMUTATIONS) --seed $(YEAR)

# C1, C4, C24: check that a host serves a PMTiles archive correctly by range.
#   make host-check URL=https://tiles.bah-atlas.com/areas_2026.c79d3723.pmtiles
HOST_LOCAL ?= delivery/$(SITE_YEAR)/areas_$(SITE_YEAR).pmtiles
HOST_ORIGIN ?= https://bah-atlas.com
host-check:
	$(PYTHON) tools/check_host.py --url $(URL) --local $(HOST_LOCAL) --origin $(HOST_ORIGIN)

# After a deployment: the live site against web/dist, then the browser tests against it.
site-check:
	$(PYTHON) tools/check_host.py --site $(HOST_ORIGIN) --dist web/dist --wait 180

web-e2e-live:
	cd web && SITE_URL=$(HOST_ORIGIN) node --test test/e2e/*.test.mjs

# Check every recorded SHA-256: evidence copies, config hashes, the hash chain
# between manifests, and (where data/ holds pipeline output) the live files.
verify:
	$(PYTHON) tools/verify_hashes.py

# Layer 3: the static site in web/ (web/README.md). web-deps once per clone; web-e2e
# also needs a browser: `cd web && npx playwright install chromium`.
web-deps:
	cd web && npm ci

web-build:
	cd web && node build.mjs

# A local site at http://localhost:8000 with the tiles copied in. Rebuild to see changes.
web-dev:
	cd web && node build.mjs --dev && npx esbuild --serve=8000 --servedir=dist

# Regenerate web/public/basemap (C4). Only needed to change the basemap's look.
# Reads the land polygons from `make land-masks` (B37).
BASEMAP_ASSETS_COMMIT = 028c18f713baecad011301ff7a69acc39bcc2ae7
web-style:
	@test -f data/processed/basemap_land_us.geojson || { echo "run \`make land-masks\` first (B37)"; exit 1; }
	rm -rf .tmp-basemap-assets && mkdir .tmp-basemap-assets
	git -C .tmp-basemap-assets init -q
	git -C .tmp-basemap-assets fetch -q --depth 1 https://github.com/protomaps/basemaps-assets $(BASEMAP_ASSETS_COMMIT)
	git -C .tmp-basemap-assets checkout -q FETCH_HEAD
	cd web && ASSETS=../.tmp-basemap-assets node tools/basemap_style.mjs
	rm -rf .tmp-basemap-assets

web-golden:
	$(PYTHON) tools/grid_golden.py --year $(SITE_YEAR)

web-test: web-golden
	cd web && node --test test/*.test.mjs

web-e2e:
	cd web && node build.mjs --dev && node --test test/e2e/*.test.mjs

# X9: first load and repaint on a throttled connection and processor, written to
# docs/evidence/web_perf.json. Timings depend on the machine, so this is not run in CI.
web-perf:
	cd web && node build.mjs --dev && PERF_OUT=../docs/evidence/web_perf.json node --test test/perf/*.test.mjs

# Turn on the commit-message check (subject must name a node or milestone id).
hooks:
	git config core.hooksPath .githooks
	@echo "commit-msg hook enabled (.githooks/commit-msg)"

# Mirror milestones and node issues to GitHub (requires an authenticated gh CLI).
wbs-sync:
	$(PYTHON) tools/wbs_sync_github.py

# Show what wbs-sync would change on GitHub without changing anything.
wbs-sync-dry:
	$(PYTHON) tools/wbs_sync_github.py --dry-run
