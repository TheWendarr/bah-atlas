// P4.9: the comparison page's computation (change-render.js), its state and address, and the
// change formats. The figures are compared with change-grid.js, which change-grid.test.mjs
// holds to the pipeline's reference. Skipped for a build with no change files.

import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";
import { changeView, zipChangeView } from "../src/change-grid.js";
import {
  CHANGE_COLUMNS,
  changeCaveats,
  changeRows,
  changeScale,
  computeChange,
  fill,
  movedZips,
  pageValues,
  summarize,
  zipChangeValues,
} from "../src/change-render.js";
import { CHANGE_KEYS, createChangeStore, initialChangeState, validateChange } from "../src/change-state.js";
import { points, signedPercent, formatMetric } from "../src/format.js";
import { stateFromHash, toHash } from "../src/permalink.js";
import { YEAR } from "./site.mjs";

const delivered = (name) => new URL(`../../delivery/${YEAR}/${name}`, import.meta.url);
const HAS_CHANGE = existsSync(delivered(`change_${YEAR}.json`));
const skip = !HAS_CHANGE && `delivery/${YEAR} has no change files`;
const read = (name) => JSON.parse(readFileSync(delivered(name)));

let files;
function load() {
  files ??= {
    ui: read(`ui_metadata_${YEAR}.json`),
    grid: read(`grid_${YEAR}.json`),
    change: read(`change_${YEAR}.json`),
    zipgrid: read(`zipgrid_${YEAR}.json`),
    zipchange: read(`zipchange_${YEAR}.json`),
  };
  return files;
}

test("the change formats sign every change and round half away from zero", () => {
  assert.equal(signedPercent(0.0235), "+2.4%");
  assert.equal(signedPercent(-0.0065), "−0.7%");
  assert.equal(signedPercent(0.0004), "0.0%");
  assert.equal(signedPercent(-0.0004), "0.0%");
  assert.equal(points(0.0125), "+1.3 pts");
  assert.equal(points(-0.002), "−0.2 pts");
  assert.equal(points(0), "0.0 pts");
  assert.equal(points(null), "—");
  assert.equal(formatMetric(-12, "usd_change"), "−$12");
  assert.equal(formatMetric(12, "usd_change"), "+$12");
  assert.equal(formatMetric(0.031, "pct_change"), "+3.1%");
  assert.equal(formatMetric(0.031, "points"), "+3.1 pts");
});

test("a B21 text is filled from the values it names, and an unknown name is left", () => {
  assert.equal(fill("From {base_year} to {year}, {other}", { year: 2027, base_year: 2026 }), "From 2026 to 2027, {other}");
});

test("the summary counts each place once and ignores places with no figure", () => {
  assert.deepEqual(summarize([3, null, -1, 2, -4]), { count: 4, median: 0.5, decreased: 0.5, mean: 0 });
  assert.deepEqual(summarize([5, 1, 3]), { count: 3, median: 3, decreased: 0, mean: 3 });
  assert.equal(summarize([null]).count, 0);
});

test("the page's state takes only B21's choices, and its address round-trips", { skip }, () => {
  const { ui } = load();
  const start = initialChangeState(ui);
  assert.equal(start.view, ui.change.default_view);
  const { state, corrected } = validateChange(ui, { ...start, view: "surplus_usd", rank: "Z9", selected: "NOPE" });
  assert.deepEqual(corrected.sort(), ["rank", "selected", "view"]);
  assert.equal(state.view, ui.change.default_view);
  const chosen = { ...start, view: "adequacy_change", rank: "O3", geography: "mha", selected: "CO046" };
  const hash = toHash(chosen, CHANGE_KEYS);
  assert.match(hash, /show=adequacy_change/);
  assert.doesNotMatch(hash, /compare=/);
  const store = createChangeStore(ui, stateFromHash(start, hash, CHANGE_KEYS));
  assert.deepEqual(store.get(), chosen);
  // Outside the ZIP view, a ZIP code opens its current area once B36 is known.
  store.set({ geography: "zip", selected: "80903" });
  store.setZipLookup((zip) => load().zipgrid.zips[zip]?.area);
  store.set({ geography: "mha" });
  assert.equal(store.get().selected, load().zipgrid.zips["80903"].area);
});

test("each ZIP path gives zipChangeView's figure for every ZIP code", { skip }, () => {
  const f = load();
  const zips = Object.keys(f.zipchange.zips);
  const selections = [
    ["E5", "with", "standard", "rent"],
    ["O3", "without", "sfh3", "buy"],
    ["E1", "without", "apt1", "rent"],
  ];
  for (const [rank, dependents, homeType, mode] of selections) {
    for (const view of ["bah_change_usd", "bah_change_pct", "adequacy_ratio", "adequacy_change"]) {
      const { zips: order, values } = zipChangeValues(f, { rank, dependents, homeType, mode, view });
      assert.deepEqual(order, zips);
      // Every ZIP code for the fast paths; a sample of the full path, which is that path.
      const step = view === "adequacy_change" ? 97 : 1;
      for (let n = 0; n < zips.length; n += step) {
        const cv = zipChangeView(f.grid, f.zipgrid, f.change, f.zipchange, zips[n], rank, dependents, homeType, mode);
        const expected = view === "adequacy_ratio" ? cv.current.adequacy_ratio : cv[view];
        assert.equal(values[n], expected, `${zips[n]} ${rank} ${dependents} ${homeType} ${mode} ${view}`);
      }
    }
  }
});

test("each area's class is its change view's figure on B21's change scale", { skip }, () => {
  const f = load();
  const state = { ...initialChangeState(f.ui), geography: "mha" };
  for (const view of ["bah_change_usd", "bah_change_pct", "adequacy_ratio", "adequacy_change"]) {
    const { classes, scale, summary } = computeChange(f, { ...state, view });
    assert.equal(classes.size, Object.keys(f.change.areas).length);
    const values = [];
    for (const code of Object.keys(f.change.areas)) {
      const cv = changeView(f.grid, f.change, code, state.rank, state.dependents, state.homeType, state.mode);
      const value = view === "adequacy_ratio" ? cv.current.adequacy_ratio : cv[view];
      values.push(value);
      const expected = value === null ? -1 : scale.breaks.filter((limit) => limit <= value).length;
      assert.equal(classes.get(code), expected, `${code} ${view}`);
    }
    if (view === "adequacy_ratio") assert.equal(summary, null);
    else assert.deepEqual(summary, { ...summarize(values), zips: false });
  }
  assert.deepEqual(changeScale(f.ui, "bah_change_pct", true).breaks, f.ui.change.metrics.bah_change_pct.breaks);
  assert.deepEqual(changeScale(f.ui, "adequacy_ratio", true).breaks, f.ui.metrics.adequacy_ratio.breaks);
});

test("County Cost Groups are regrouped in the MHA view and compared on BAH in the ZIP view (option C)", { skip }, () => {
  const f = load();
  const state = initialChangeState(f.ui);
  const ccg = Object.keys(f.change.areas).find((code) => f.change.areas[code].match === "regrouped");
  assert.equal(changeView(f.grid, f.change, ccg, state.rank, state.dependents, state.homeType, state.mode).status, "regrouped");
  const zip = Object.keys(f.zipgrid.zips).find((z) => f.zipgrid.zips[z].area === ccg && f.zipchange.zips[z].base_area);
  const cv = zipChangeView(f.grid, f.zipgrid, f.change, f.zipchange, zip, state.rank, state.dependents, state.homeType, state.mode);
  assert.equal(cv.status, "bah_only");
  assert.notEqual(cv.bah_change_usd, null);
  assert.equal(cv.adequacy_change, null);
  // A ZIP code in or out of a County Cost Group is regrouped, never outlined as moved.
  const moved = movedZips(f.ui, f.zipgrid, f.zipchange);
  for (const z of moved) {
    assert.equal(f.ui.areas[f.zipgrid.zips[z].area].class, "mha");
    assert.equal(f.ui.areas[f.zipchange.zips[z].base_area].class, "mha");
  }
  if (cv.moved) assert.deepEqual(changeCaveats(f, zip, cv).map((c) => c.id).includes("zip_regrouped"), true);
});

test("each place gets the caveats its change calls for", { skip }, () => {
  const f = load();
  const state = initialChangeState(f.ui);
  const view = (code) => changeView(f.grid, f.change, code, state.rank, state.dependents, state.homeType, state.mode);
  const boundary = Object.keys(f.change.areas).find((code) => f.change.areas[code].match === "boundary_changed");
  const ids = changeCaveats(f, boundary, view(boundary)).map((c) => c.id);
  assert.ok(ids.includes("restated_baseline") && ids.includes("boundary_changed"));
  for (const code of f.ui.change.caveats.base_rate_temporary.areas ?? []) {
    if (!(code in f.change.areas)) continue;
    assert.ok(changeCaveats(f, code, view(code)).some((c) => c.id === "base_rate_temporary"), code);
  }
  const values = pageValues(f.ui);
  assert.equal(values.base_year, f.ui.bah_year - 1);
  assert.match(values.base_window, /^[A-Z][a-z]+ \d{4} to [A-Z][a-z]+ \d{4}$/);
});

test("the CSV rows hold every place, with every figure from its change view", { skip }, () => {
  const f = load();
  const state = { ...initialChangeState(f.ui), geography: "mha" };
  const rows = changeRows(f, state, { rank: "E-5", dependents: "With", home_type: "Standard", mode: "Rent" });
  assert.equal(rows.length, Object.keys(f.change.areas).length);
  for (const row of rows) assert.deepEqual(Object.keys(row), CHANGE_COLUMNS);
  const co = rows.find((row) => row.code === "CO046");
  const cv = changeView(f.grid, f.change, "CO046", state.rank, state.dependents, state.homeType, state.mode);
  assert.equal(co.bah_change_usd, cv.bah_change_usd);
  assert.equal(co.base_adequacy_ratio, cv.base.adequacy_ratio);
  const zipRows = changeRows(f, { ...state, geography: "zip" }, {});
  assert.equal(zipRows.length, Object.keys(f.zipchange.zips).length);
});
