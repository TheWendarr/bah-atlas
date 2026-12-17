// C15, C17, C19: ZIP search, the permalink and the CSV export, on the delivered files.
// C16 (the cluster overlay) is scrapped; one test checks the map no longer computes it.
// Pure functions only; the browser tests cover the page.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { areaBounds } from "../tools/area_bounds.mjs";
import { COLUMNS, fileName, textCell, toCsv, viewRows } from "../src/export.js";
import { gridView, zipView } from "../src/grid.js";
import { fitsOnMap } from "../src/locate.js";
import { fromHash, stateFromHash, toHash } from "../src/permalink.js";
import { computeView } from "../src/render.js";
import { checkZipFile, findZip, normalizeZip, zipIndex } from "../src/search.js";
import { initialState, validate } from "../src/state.js";
import { YEAR } from "./site.mjs";

const DELIVERY = new URL(`../../delivery/${YEAR}/`, import.meta.url);
const read = (name) => JSON.parse(readFileSync(new URL(name, DELIVERY), "utf8"));
const files = {
  ui: read(`ui_metadata_${YEAR}.json`),
  grid: read(`grid_${YEAR}.json`),
  payload: read(`payload_${YEAR}.json`),
};
const zips = read(`zips_${YEAR}.json`);
const { ui } = files;
const defaults = initialState(ui);

// C17 ------------------------------------------------------------------------------------

test("a link round-trips every field of the state (C17)", () => {
  const state = { ...defaults, rank: "O3", homeType: "sfh3", mode: "buy", metric: "surplus_usd", selected: "CO046", compare: ["NC182", "AK400"] };
  assert.deepEqual(validate(ui, stateFromHash(defaults, toHash(state))).state, state);
});

test("the default view writes the selection and the geography only (C17, C26)", () => {
  assert.equal(toHash(defaults), `#rank=E5&dep=with&home=standard&mode=rent&show=adequacy_ratio&geo=${ui.grid.default_geography}`);
});

test("a bare visit takes the B21 default geography; a link without geo opens on MHAs (C26, D37)", () => {
  assert.equal(stateFromHash(defaults, "").geography, ui.grid.default_geography);
  assert.equal(stateFromHash(defaults, "#").geography, ui.grid.default_geography);
  // Every link made before D37 names a selection and no geography.
  assert.equal(stateFromHash(defaults, "#rank=O3&dep=with&home=standard&mode=rent&show=adequacy_ratio").geography, "mha");
  assert.equal(stateFromHash(defaults, "#rank=O3&geo=zip").geography, "zip");
  assert.equal(stateFromHash(defaults, "#rank=O3&geo=mha").geography, "mha");
});

test("a link with bad or missing values falls back field by field (C17)", () => {
  const { state, corrected } = validate(ui, stateFromHash(defaults, "#rank=E10&home=th3&area=ZZ000&compare=CO046,QQ1,CO046&clusters=on&junk=1&=x&mode"));
  assert.equal(state.rank, defaults.rank);
  assert.equal(state.homeType, "th3");
  assert.equal(state.selected, null);
  assert.deepEqual(state.compare, ["CO046"]);
  // `clusters=on` is from before C16 was scrapped: an unknown key, ignored.
  assert.equal("overlay" in state, false);
  assert.deepEqual(corrected.sort(), ["compare", "rank", "selected"]);
});

test("a hash that is not valid percent-encoding is ignored, not thrown (C17)", () => {
  assert.deepEqual(fromHash("#rank=%E0%A4%A&dep=without"), { dependents: "without" });
  assert.deepEqual(fromHash(""), {});
  assert.deepEqual(fromHash("#"), {});
});

// C16 (scrapped) --------------------------------------------------------------------------

test("the map computes no cluster overlay, and an old clusters=on link opens the plain view (C16 scrapped)", () => {
  const view = computeView(files, validate(ui, stateFromHash(defaults, "#rank=E5&dep=with&home=standard&mode=rent&show=adequacy_ratio&geo=mha&clusters=on")).state);
  for (const key of ["overlay", "clusters", "selectedCluster", "research"]) assert.equal(key in view, false, key);
  assert.equal("hotspots" in files, false);
});

// C15 ------------------------------------------------------------------------------------

test("ZIP input accepts five digits or ZIP+4, nothing else (C15)", () => {
  assert.equal(normalizeZip("80913"), "80913");
  assert.equal(normalizeZip(" 80913-1234 "), "80913");
  for (const text of ["8091", "809133", "abcde", "", "80913-12"]) assert.equal(normalizeZip(text), null, text);
});

test("every delivered ZIP finds its area: an MHA, a County Cost Group, the territory bucket (C15)", () => {
  const index = zipIndex(zips);
  let count = 0;
  for (const [code, list] of Object.entries(zips.areas)) {
    for (const zip of list) {
      assert.equal(index.get(zip), code);
      count += 1;
    }
  }
  assert.equal(index.size, count);
  // Rows of DTMO's sorted_zipmhaYY.txt for the year (B1 ingest count). A new year must add its
  // count here on purpose, so a ZIP lost between the ingest and B32 cannot pass unseen.
  const ZIPS_IN_DTMO_FILE = { 2026: 40_959, 2027: 40_952 };
  assert.ok(YEAR in ZIPS_IN_DTMO_FILE, `add the ${YEAR} ZIP count from sorted_zipmha${YEAR % 100}.txt`);
  assert.equal(count, ZIPS_IN_DTMO_FILE[YEAR]);
  for (const [zip, code] of [["80913", "CO046"], ["23938", "ZZ510"], ["00601", "XX499"]]) {
    const found = findZip(index, ui, zip);
    assert.equal(found.code, code, zip);
    assert.ok(found.message.includes(ui.areas[code].display_name ?? ui.areas[code].name), zip);
  }
});

test("an unknown ZIP and a malformed one say so and select nothing (C15)", () => {
  const index = zipIndex(zips);
  const unknown = findZip(index, ui, "00000");
  assert.equal(unknown.code, null);
  assert.match(unknown.message, new RegExp(`00000 is not in the ${YEAR} BAH ZIP list`));
  assert.equal(findZip(index, ui, "12").code, undefined);
});

test("the ZIP list must come from the map's build and a known major version (C15, must 6)", () => {
  assert.deepEqual(checkZipFile(zips, ui.build_id), []);
  assert.equal(checkZipFile({ ...zips, build_id: "0".repeat(64) }, ui.build_id).length, 1);
  assert.equal(checkZipFile({ ...zips, schema_version: "2.0.0" }, ui.build_id).length, 1);
});

test("every area has a bounding box from the tiles, and only the territory bucket is too wide to fit (C15, C17)", async () => {
  const boxes = await areaBounds(new URL(`areas_${YEAR}.pmtiles`, DELIVERY).pathname);
  assert.deepEqual(Object.keys(boxes).sort(), Object.keys(files.payload.areas).sort());
  for (const [code, [w, s, e, n]] of Object.entries(boxes)) {
    assert.ok(w < e && s < n && w >= -180 && e <= 180 && s >= -90 && n <= 90, code);
    assert.equal(fitsOnMap(boxes[code]), code !== "XX499", code);
  }
  // Colorado Springs lies around 104.8 W, 38.8 N.
  const [w, s, e, n] = boxes.CO046;
  assert.ok(w < -104.8 && e > -104.8 && s < 38.8 && n > 38.8);
});

// C19 ------------------------------------------------------------------------------------

test("the CSV has one row per area and every value equals gridView (C19)", () => {
  for (const state of [defaults, { ...defaults, rank: "E1", homeType: "sfh4", mode: "buy" }]) {
    const rows = viewRows(files, state);
    assert.equal(rows.length, 339);
    for (const row of rows) {
      const view = gridView(files.grid, row.code, state.rank, state.dependents, state.homeType, state.mode);
      for (const field of ["status", "bah_monthly", "cost_share_monthly", "cost_monthly", "own_housing_monthly", ...ui.grid.metrics]) {
        assert.equal(row[field], view[field], `${row.code} ${field}`);
      }
      assert.equal(row.standard_view, view.standard_view);
      assert.equal(row.caveats, view.caveats.join(";"));
    }
  }
});

test("the CSV parses back to the same rows (C19)", () => {
  const text = toCsv(files, defaults);
  assert.ok(text.endsWith("\r\n"));
  const lines = text.trimEnd().split("\r\n");
  assert.equal(lines[0], COLUMNS.join(","));
  assert.equal(lines.length, 340);
  // A minimal RFC 4180 reader: quoted fields may hold commas.
  const parse = (line) => [...line.matchAll(/("(?:[^"]|"")*"|[^,]*)(,|$)/g)].slice(0, COLUMNS.length).map(([, field]) =>
    field.startsWith('"') ? field.slice(1, -1).replaceAll('""', '"') : field);
  const rows = viewRows(files, defaults);
  lines.slice(1).forEach((line, i) => {
    const cells = parse(line);
    assert.equal(cells.length, COLUMNS.length, line);
    assert.equal(cells[0], rows[i].code);
    assert.equal(cells[1], rows[i].name);
    const gap = cells[COLUMNS.indexOf("design_gap_usd")];
    assert.equal(gap === "" ? null : Number(gap), rows[i].design_gap_usd);
  });
});

test("a text cell that a spreadsheet would run as a formula is written as text (C19)", () => {
  for (const text of ["=1+1", "+1", "-1", "@SUM(A1)", "\tx", "\rx"]) assert.ok(textCell(text).replace(/^"/, "").startsWith("'"), JSON.stringify(text));
  assert.equal(textCell("KETCHIKAN, AK"), '"KETCHIKAN, AK"');
  assert.equal(textCell('say "hi"'), '"say ""hi"""');
  assert.equal(textCell("plain"), "plain");
  // Negative numbers stay numbers: the gap column is not a text cell.
  const row = toCsv(files, defaults).split("\r\n").find((line) => line.startsWith("NC182,"));
  assert.match(row, /,-\d+,/);
});

// C26-C28 (D36) ------------------------------------------------------------------------

const zipgrid = read(`zipgrid_${YEAR}.json`);
const zipCodes = Object.keys(zipgrid.zips);

test("a link in either view round-trips with its geography (C26)", () => {
  const lookup = (zip) => zipgrid.zips[zip]?.area;
  const zipState = { ...defaults, geography: "zip", selected: zipCodes[0], compare: [zipCodes[1], "CO046"] };
  const hash = toHash(zipState);
  assert.match(hash, /&geo=zip&area=\d{5}&compare=\d{5},CO046$/);
  assert.deepEqual(validate(ui, stateFromHash(defaults, hash), lookup).state, zipState);
  const mhaState = { ...defaults, geography: "mha", selected: "CO046" };
  assert.match(toHash(mhaState), /&geo=mha&area=CO046$/);
  assert.deepEqual(validate(ui, stateFromHash(defaults, toHash(mhaState))).state, mhaState);
});

test("the ZIP-view CSV has one row per B36 ZIP, its MHA in `area`, and zipView's values (C28)", () => {
  const state = { ...defaults, geography: "zip", mode: "buy" };
  const rows = viewRows({ ...files, zipgrid }, state);
  assert.equal(rows.length, zipCodes.length);
  for (const row of rows.filter((_, i) => i % 53 === 0)) {
    const view = zipView(files.grid, zipgrid, row.code, state.rank, state.dependents, state.homeType, state.mode);
    assert.equal(row.area, zipgrid.zips[row.code].area);
    assert.equal(row.class, "zip");
    for (const field of ["status", "bah_monthly", "cost_monthly", ...ui.grid.metrics]) assert.equal(row[field], view[field]);
  }
  // In the MHA view `area` is the area itself.
  assert.ok(viewRows(files, defaults).every((row) => row.area === row.code));
  assert.ok(fileName(ui, state).endsWith("_buy_zip.csv"));
});

test("the ZIP tiles hold exactly the B36 ZIPs, each inside its MHA's box (C27)", async () => {
  const boxes = await areaBounds(new URL(`zipcodes_${YEAR}.pmtiles`, DELIVERY).pathname, "zips", "zip", { deepest: true });
  assert.deepEqual(Object.keys(boxes).sort(), [...zipCodes].sort());
  const areas = await areaBounds(new URL(`areas_${YEAR}.pmtiles`, DELIVERY).pathname);
  for (const zip of zipCodes.filter((_, i) => i % 41 === 0)) {
    const [w, s, e, n] = boxes[zip];
    const [aw, as, ae, an] = areas[zipgrid.zips[zip].area];
    // Both boxes are read from simplified tiles at different zooms, so allow a hundredth of a degree.
    assert.ok(w >= aw - 0.01 && s >= as - 0.01 && e <= ae + 0.01 && n <= an + 0.01, zip);
  }
});
