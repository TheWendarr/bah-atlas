// P4.9: the year-over-year change view (ICD 5d.4). Pure: no DOM, no map.
// pipeline/handoff/contract.py (change_view, zip_change_view) is the reference;
// web/test/change-grid.test.mjs compares every field of every view against it.
//
// Each year is the section 5b.4 formula (areaView): the current year on B31 or B36, the
// baseline on B38's base BAH, cost shares and standards with its restated blocks. The rate
// effect and the market effect add up to the change in adequacy, apart from rounding.

import { areaParts, expandZipBlock } from "./grid.js";

// toFixed rounds the exact binary value half away from zero, as the contract's ratio() does.
const round = (value, places) => Number(value.toFixed(places)) + 0;

const CHANGE_METRICS = ["bah_change_usd", "bah_change_pct", "adequacy_change", "rate_effect", "market_effect", "gap_change_usd"];
const SIDE_KEYS = ["status", "caveats", "bah_monthly", "cost_share_monthly", "cost_monthly", "adequacy_ratio", "design_gap_usd"];
const MATCH_STATUS = { new: "new_area", regrouped: "regrouped", no_rate: "no_rate" };

// The factors of the year before, shaped like B31's top level.
export function baseGrid(grid, change) {
  return {
    ranks: grid.ranks,
    home_types: grid.home_types,
    cost_share_monthly: change.base_cost_share_monthly,
    standards: change.base_standards,
  };
}

const parts = areaParts;

function side(view) {
  return Object.fromEntries(SIDE_KEYS.map((key) => [key, view[key]]));
}

function changeOf(base, cur) {
  const out = Object.fromEntries(CHANGE_METRICS.map((m) => [m, null]));
  const { bah: b26, share: s26, cost: c26 } = base;
  const { bah: b27, share: s27, cost: c27 } = cur;
  if (b26 !== null && b27 !== null) {
    out.bah_change_usd = b27 - b26;
    out.bah_change_pct = b26 ? round(b27 / b26 - 1, 4) : null;
  }
  if ([b26, s26, c26, b27, s27, c27].includes(null)) return out;
  out.adequacy_change = round(cur.view.adequacy_ratio - base.view.adequacy_ratio, 4);
  out.rate_effect = round((b27 + s27 - b26 - s26) / c27, 4);
  out.market_effect = round((b26 + s26) * (1 / c27 - 1 / c26), 4);
  out.gap_change_usd = cur.view.design_gap_usd - base.view.design_gap_usd;
  return out;
}

export function changeView(grid, change, code, rank, dependents, homeType, mode) {
  const entry = change.areas[code];
  const cur = parts(grid, grid.areas[code], rank, dependents, homeType, mode);
  const out = {
    match: entry.match,
    zips_in: entry.zips_in ?? 0,
    zips_out: entry.zips_out ?? 0,
    current: side(cur.view),
    base: null,
    ...Object.fromEntries(CHANGE_METRICS.map((m) => [m, null])),
  };
  if (entry.match !== "same" && entry.match !== "boundary_changed") return { ...out, status: MATCH_STATUS[entry.match] };
  const baseArea = { bah: change.base_bah[code], rent: entry.rent, buy: entry.buy };
  const base = parts(baseGrid(grid, change), baseArea, rank, dependents, homeType, mode);
  return { ...out, status: "ok", base: side(base.view), ...changeOf(base, cur) };
}

// The entry zipView evaluates for one ZIP code: a County Cost Group ZIP is its group.
function zipArea(grid, zipgrid, zip) {
  const z = zipgrid.zips[zip];
  const group = grid.areas[z.area];
  if (!z.rent) return group;
  return { bah: group.bah, rent: expandZipBlock(zipgrid, z.rent), buy: expandZipBlock(zipgrid, z.buy) };
}

// A ZIP now in a County Cost Group has no benchmark: its baseline is BAH alone.
function bahOnlyArea(bah, n) {
  const empty = () => ({ cost: Array(n).fill(null), status: Array(n).fill("ccg_no_benchmark"), caveats: Array.from({ length: n }, () => []) });
  return { bah, rent: empty(), buy: { ...empty(), own_housing: Array(n).fill(null) } };
}

export function zipChangeView(grid, zipgrid, change, zipchange, zip, rank, dependents, homeType, mode) {
  const z = zipgrid.zips[zip];
  const entry = zipchange.zips[zip];
  const cur = parts(grid, zipArea(grid, zipgrid, zip), rank, dependents, homeType, mode);
  const baseCode = entry.base_area;
  const out = {
    area: z.area,
    base_area: baseCode,
    moved: baseCode !== null && baseCode !== z.area,
    current: side(cur.view),
    base: null,
    ...Object.fromEntries(CHANGE_METRICS.map((m) => [m, null])),
  };
  if (baseCode === null) return { ...out, status: "new_zip" };
  const bg = baseGrid(grid, change);
  if (!entry.rent) {
    const base = parts(bg, bahOnlyArea(change.base_bah[baseCode], grid.home_types.length), rank, dependents, homeType, mode);
    return { ...out, status: "bah_only", base: side(base.view), ...changeOf(base, cur) };
  }
  const baseArea = {
    bah: change.base_bah[baseCode],
    rent: expandZipBlock(zipchange, entry.rent),
    buy: expandZipBlock(zipchange, entry.buy),
  };
  const base = parts(bg, baseArea, rank, dependents, homeType, mode);
  return { ...out, status: "ok", base: side(base.view), ...changeOf(base, cur) };
}
