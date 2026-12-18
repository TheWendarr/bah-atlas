// P4.9: the one path from the comparison page's state to what it shows. Pure: it computes,
// and historical.js writes the result to the map and the page. Every value comes from
// change-grid.js (the ICD 5d.4 formulas) or, for the current year's adequacy, grid.js;
// wording, colours and breaks come from B21's change block (ICD 6.5).

import { changeView, zipChangeView } from "./change-grid.js";
import { classIndex, scaleFor } from "./classify.js";
import { formatWindow, percent } from "./format.js";
import { gridView, zipMetricValues } from "./grid.js";
import { BAH_VIEWS } from "./change-state.js";
import { isZip } from "./state.js";

// toFixed rounds the exact binary value half away from zero, as the contract does.
const round = (value, places) => Number(value.toFixed(places)) + 0;

// A B21 text with its {placeholders} filled; a placeholder with no value is left as it is.
export function fill(text, values) {
  return String(text).replace(/\{([a-z_]+)\}/g, (whole, key) => (key in values ? String(values[key]) : whole));
}

// The values every change text may name (ICD 6.5).
export function pageValues(ui) {
  const change = ui.change;
  return {
    year: ui.bah_year,
    base_year: change.base_year,
    base_window: formatWindow(change.windows.base),
    dod_average: percent(change.dod_average.value),
  };
}

export function placeName(ui, code) {
  if (isZip(code)) return `ZIP ${code}`;
  const area = ui.areas[code];
  return area ? area.display_name ?? area.name : code;
}

const isMha = (ui, code) => ui.areas[code]?.class === "mha";

// The scale a view is drawn on. The current year's adequacy keeps the map's own scale,
// off-standard view included (D27); the three changes have one scale each.
export function changeScale(ui, view, standardView) {
  if (view === "adequacy_ratio") return scaleFor(ui.metrics.adequacy_ratio, standardView);
  const metric = ui.change.metrics[view];
  return {
    offStandard: false,
    label: metric.label,
    shortLabel: metric.short_label,
    breaks: metric.breaks,
    classLabels: metric.class_labels,
    rampLabels: metric.ramp_labels,
    colors: metric.colors,
    format: metric.format,
    neutral: metric.neutral,
  };
}

// The figure a view shows for one change view.
export const valueOf = (view, cv) => (view === "adequacy_ratio" ? cv.current.adequacy_ratio : cv[view]);

const bahAt = (bah, dependents, i) => bah?.[dependents]?.[i] ?? null;

// Every ZIP code's figure for one view, in B39's order. The BAH views need only the two
// rates, so they skip the full formula; the current year's adequacy is the map's own
// zipMetricValues; the change in adequacy runs zipChangeView for each ZIP code. The test
// compares each path with zipChangeView.
export function zipChangeValues(files, state) {
  const { grid, zipgrid, change, zipchange } = files;
  const { rank, dependents, homeType, mode, view } = state;
  const zips = Object.keys(zipchange.zips);
  const values = new Array(zips.length);
  if (BAH_VIEWS.has(view)) {
    const i = grid.ranks.indexOf(rank);
    for (let n = 0; n < zips.length; n++) {
      const zip = zips[n];
      const baseArea = zipchange.zips[zip].base_area;
      const b27 = bahAt(grid.areas[zipgrid.zips[zip].area].bah, dependents, i);
      const b26 = baseArea === null ? null : bahAt(change.base_bah[baseArea], dependents, i);
      if (b26 === null || b27 === null) values[n] = null;
      else if (view === "bah_change_usd") values[n] = b27 - b26;
      else values[n] = b26 ? round(b27 / b26 - 1, 4) : null;
    }
  } else if (view === "adequacy_ratio") {
    const current = zipMetricValues(grid, zipgrid, rank, dependents, homeType, mode, "adequacy_ratio");
    const byZip = new Map(current.zips.map((zip, n) => [zip, current.values[n]]));
    for (let n = 0; n < zips.length; n++) values[n] = byZip.get(zips[n]) ?? null;
  } else {
    for (let n = 0; n < zips.length; n++) {
      values[n] = zipChangeView(grid, zipgrid, change, zipchange, zips[n], rank, dependents, homeType, mode)[view];
    }
  }
  return { zips, values };
}

// ZIP codes now in another MHA than the year before. A move into or out of a County Cost
// Group is a regrouping (option C, 17 Dec 2026), not a move, and is not outlined.
export function movedZips(ui, zipgrid, zipchange) {
  const moved = new Set();
  for (const [zip, { base_area: base }] of Object.entries(zipchange.zips)) {
    const area = zipgrid.zips[zip]?.area;
    if (base !== null && area && base !== area && isMha(ui, base) && isMha(ui, area)) moved.add(zip);
  }
  return moved;
}

// The summary strip: each place counts once (an unweighted median and mean), so the
// figures need not match DoD's average, which the strip shows beside them.
export function summarize(values) {
  const sorted = values.filter((value) => value !== null).sort((a, b) => a - b);
  const n = sorted.length;
  if (!n) return { count: 0, median: null, decreased: null, mean: null };
  const middle = Math.floor(n / 2);
  const median = n % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
  const decreased = sorted.filter((value) => value < 0).length / n;
  const mean = sorted.reduce((sum, value) => sum + value, 0) / n;
  return { count: n, median, decreased, mean };
}

// The change caveats one place needs (ICD 6.5), each with the values its text names.
export function changeCaveats(files, code, cv) {
  const { ui } = files;
  const caveats = ui.change.caveats;
  const out = [];
  const add = (id, values = {}) => out.push({ id, values });
  if (cv.status === "ok") add("restated_baseline");
  if (cv.bah_change_usd !== null && cv.bah_change_usd < 0) add("rate_protection");
  if (!isZip(code) && cv.match === "boundary_changed") add("boundary_changed", { zips_in: cv.zips_in, zips_out: cv.zips_out });
  if (isZip(code) && cv.moved) {
    const names = { area: placeName(ui, cv.area), base_area: placeName(ui, cv.base_area) };
    add(isMha(ui, cv.area) && isMha(ui, cv.base_area) ? "zip_moved" : "zip_regrouped", names);
  }
  const baseCode = isZip(code) ? cv.base_area : cv.base ? code : null;
  if (baseCode !== null && caveats.base_rate_temporary.areas?.includes(baseCode)) {
    add("base_rate_temporary", { area: placeName(ui, baseCode) });
  }
  return out;
}

// One place's change view: an area code, or in the ZIP view a ZIP code once B36 and B39
// have loaded.
export function placeChange(files, code, state, mode = state.mode) {
  const { grid, change } = files;
  if (!isZip(code)) return changeView(grid, change, code, state.rank, state.dependents, state.homeType, mode);
  if (!files.zipgrid?.zips[code] || !files.zipchange?.zips[code]) return null;
  return zipChangeView(grid, files.zipgrid, change, files.zipchange, code, state.rank, state.dependents, state.homeType, mode);
}

// The ZIP figures depend only on the selection and the view, not on the open place, so a
// click on the map does not recompute 33,000 ZIP codes.
let zipCache = { source: null, key: null, result: null };
function cachedZipValues(files, state) {
  const key = [state.rank, state.dependents, state.homeType, state.mode, state.view].join("|");
  if (zipCache.source !== files.zipchange || zipCache.key !== key) {
    zipCache = { source: files.zipchange, key, result: zipChangeValues(files, state) };
  }
  return zipCache.result;
}

export function computeChange(files, state) {
  const { grid, ui, change } = files;
  const codes = Object.keys(change.areas);
  const standardView = gridView(grid, codes[0], state.rank, state.dependents, state.homeType, state.mode).standard_view;
  const scale = changeScale(ui, state.view, standardView);

  const classes = new Map();
  const areaValues = [];
  for (const code of codes) {
    const value = valueOf(state.view, placeChange(files, code, state));
    classes.set(code, classIndex(value, scale.breaks));
    areaValues.push(value);
  }

  let zipClasses = null;
  let zipValues = null;
  if (state.geography === "zip" && files.zipgrid && files.zipchange) {
    const { zips, values } = cachedZipValues(files, state);
    zipClasses = new Map(zips.map((zip, n) => [zip, classIndex(values[n], scale.breaks)]));
    zipValues = values;
  }

  // The change views are summed up over what the map draws: ZIP codes in the ZIP view once
  // they have loaded, areas otherwise.
  const summary = state.view === "adequacy_ratio" ? null : { ...summarize(zipValues ?? areaValues), zips: zipValues !== null };

  // The open place in both housing modes, so the panel can show either.
  let selected = null;
  if (state.selected !== null) {
    const views = ui.modes.map((mode) => [mode.id, placeChange(files, state.selected, state, mode.id)]);
    if (views.every(([, view]) => view !== null)) selected = Object.fromEntries(views);
  }
  return { standardView, scale, classes, zipClasses, summary, selected };
}

// C19 for this page: one row per place, every figure from the change views.
export const CHANGE_COLUMNS = [
  "code",
  "name",
  "class",
  "area",
  "base_area",
  "rank",
  "dependents",
  "home_type",
  "mode",
  "status",
  "status_label",
  "base_bah_monthly",
  "bah_monthly",
  "bah_change_usd",
  "bah_change_pct",
  "base_cost_share_monthly",
  "cost_share_monthly",
  "base_cost_monthly",
  "cost_monthly",
  "base_adequacy_ratio",
  "adequacy_ratio",
  "adequacy_change",
  "rate_effect",
  "market_effect",
  "base_design_gap_usd",
  "design_gap_usd",
  "gap_change_usd",
  "build_id",
];

export const CHANGE_NUMBERS = new Set(CHANGE_COLUMNS.filter((column) => /_(monthly|usd|pct|ratio|change|effect)$/.test(column)));

export function changeRows(files, state, labels) {
  const { ui } = files;
  const zipRows = state.geography === "zip" && files.zipgrid && files.zipchange;
  const ids = zipRows ? Object.keys(files.zipchange.zips) : Object.keys(files.change.areas);
  return ids.map((code) => {
    const cv = placeChange(files, code, state);
    const area = zipRows ? cv.area : code;
    const base = cv.base ?? {};
    return {
      code,
      name: placeName(ui, code),
      class: zipRows ? "zip" : ui.areas[code].class,
      area,
      base_area: zipRows ? cv.base_area ?? "" : cv.base ? code : "",
      ...labels,
      status: cv.status,
      status_label: ui.change.statuses[cv.status].label,
      base_bah_monthly: base.bah_monthly ?? null,
      bah_monthly: cv.current.bah_monthly,
      bah_change_usd: cv.bah_change_usd,
      bah_change_pct: cv.bah_change_pct,
      base_cost_share_monthly: base.cost_share_monthly ?? null,
      cost_share_monthly: cv.current.cost_share_monthly,
      base_cost_monthly: base.cost_monthly ?? null,
      cost_monthly: cv.current.cost_monthly,
      base_adequacy_ratio: base.adequacy_ratio ?? null,
      adequacy_ratio: cv.current.adequacy_ratio,
      adequacy_change: cv.adequacy_change,
      rate_effect: cv.rate_effect,
      market_effect: cv.market_effect,
      base_design_gap_usd: base.design_gap_usd ?? null,
      design_gap_usd: cv.current.design_gap_usd,
      gap_change_usd: cv.gap_change_usd,
      build_id: ui.build_id,
    };
  });
}
