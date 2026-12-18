// P4.9: the Historical page, the year-over-year comparison, in a real browser. Every figure
// is checked against change-grid.js on the delivered files, which change-grid.test.mjs holds
// to the pipeline's reference. Run after `node build.mjs --dev`, or set SITE_URL to test
// the deployed site. Skipped for a build with no change files (the 2026 build).

import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { changeView, zipChangeView } from "../../src/change-grid.js";
import { CHANGE_COLUMNS, changeScale, fill, movedZips, pageValues, summarize } from "../../src/change-render.js";
import { classIndex } from "../../src/classify.js";
import { percent, points, signedUsd, usd } from "../../src/format.js";
import { serve } from "../serve.mjs";
import { YEAR } from "../site.mjs";

const DIST = fileURLToPath(new URL("../../dist", import.meta.url));
const path = (name) => new URL(`../../../delivery/${YEAR}/${name}`, import.meta.url);
const HAS_CHANGE = existsSync(path(`change_${YEAR}.json`));
const skip = !HAS_CHANGE && `delivery/${YEAR} has no change files`;
const delivered = (name) => JSON.parse(readFileSync(path(name), "utf8"));
const UI = delivered(`ui_metadata_${YEAR}.json`);
const GRID = delivered(`grid_${YEAR}.json`);
const CHANGE = HAS_CHANGE ? delivered(`change_${YEAR}.json`) : null;
const ZIPGRID = HAS_CHANGE ? delivered(`zipgrid_${YEAR}.json`) : null;
const ZIPCHANGE = HAS_CHANGE ? delivered(`zipchange_${YEAR}.json`) : null;
const LIVE = Boolean(process.env.SITE_URL);
const BLOCKED_INLINE_SCRIPT = /^Executing inline script violates/;
const WEBGL = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"];
const PHONE = { width: 360, height: 640 };
const SEL = { rank: "E5", dependents: "with", homeType: "standard", mode: "rent" };
const BASE = "#rank=E5&dep=with&home=standard&mode=rent";
const SPRINGS = [-104.8, 38.85];
const VIEWS = ["bah_change_usd", "bah_change_pct", "adequacy_ratio", "adequacy_change"];

const areaChange = (code, sel = SEL) => changeView(GRID, CHANGE, code, sel.rank, sel.dependents, sel.homeType, sel.mode);
const zipChange = (zip, sel = SEL) => zipChangeView(GRID, ZIPGRID, CHANGE, ZIPCHANGE, zip, sel.rank, sel.dependents, sel.homeType, sel.mode);
const valueOf = (view, cv) => (view === "adequacy_ratio" ? cv.current.adequacy_ratio : cv[view]);
const firstArea = (match) => Object.keys(CHANGE?.areas ?? {}).find((code) => CHANGE.areas[code].match === match);
const CCG = firstArea("regrouped");
const BOUNDARY = firstArea("boundary_changed");
// A Colorado Springs (CO046) ZIP code compared on both years, and a County Cost Group ZIP
// code compared on BAH alone.
const ZIP = HAS_CHANGE && Object.keys(ZIPGRID.zips).find((z) => ZIPGRID.zips[z].area === "CO046" && zipChange(z).status === "ok" && zipChange(z).adequacy_change !== null);
const CCG_ZIP = HAS_CHANGE && Object.keys(ZIPGRID.zips).find((z) => zipChange(z).status === "bah_only" && zipChange(z).moved);

let browser;
let site;
let origin;

before(async () => {
  if (skip) return;
  if (LIVE) origin = process.env.SITE_URL.replace(/\/$/, "");
  else {
    site = await serve(DIST);
    origin = site.origin;
  }
  browser = await chromium.launch({ args: WEBGL });
});

after(async () => {
  await browser?.close();
  site?.server.close();
});

async function open(hash = "", context = {}, prepare = null) {
  const page = await browser.newPage(context);
  const errors = [];
  const requests = [];
  page.on("pageerror", (error) => errors.push(error.stack || error.message));
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    if (LIVE && BLOCKED_INLINE_SCRIPT.test(message.text())) return;
    errors.push(message.text());
  });
  page.on("request", (request) => requests.push(request.url()));
  if (prepare) await prepare(page);
  await page.goto(`${origin}/historical.html${hash}`);
  await page.waitForFunction(() => document.documentElement.dataset.state, null, { timeout: 60_000 });
  return { page, errors, requests };
}

const stateOf = (page) => page.evaluate(() => window.bahAtlas.state());
const zipReady = (page) =>
  page.waitForFunction(() => ["ready", "failed"].includes(document.documentElement.dataset.zip), null, { timeout: 60_000 });
const settle = (page) => page.waitForFunction(() => window.bahAtlas.idle(), null, { timeout: 30_000 });
// One RFC 4180 line into its cells: a quoted cell may hold commas and doubled quotes.
function cells(line) {
  const out = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (quoted) {
      if (ch === '"' && line[i + 1] === '"') cell += line[++i];
      else if (ch === '"') quoted = false;
      else cell += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ",") {
      out.push(cell);
      cell = "";
    } else cell += ch;
  }
  out.push(cell);
  return out;
}

const rowText = (page, field) =>
  page.$$eval(`.change-table tr[data-field=${field}] td`, (cells) => cells.map((cell) => cell.textContent));

test("a bare visit draws B21's default change view with no errors, and the summary is every area's", { skip }, async () => {
  const { page, errors, requests } = await open();
  assert.equal(await page.evaluate(() => document.documentElement.dataset.state), "ready");
  const state = await stateOf(page);
  assert.equal(state.view, UI.change.default_view);
  assert.equal(await page.textContent("#change-title"), fill(UI.change.title, pageValues(UI)));
  // The fills use the view's B21 colours.
  const fillColors = await page.evaluate(() => window.bahAtlas.fillColors());
  assert.deepEqual(fillColors.slice(2, -1).filter((_, i) => i % 2 === 1), UI.change.metrics[state.view].colors);
  // Each area's class, and the summary over the areas the map draws.
  const scale = changeScale(UI, state.view, true);
  const values = Object.keys(CHANGE.areas).map((code) => valueOf(state.view, areaChange(code)));
  const sample = ["CO046", "NC182", CCG, BOUNDARY];
  const classes = await page.evaluate((codes) => codes.map((code) => window.bahAtlas.featureState(code).class), sample);
  assert.deepEqual(classes, sample.map((code) => classIndex(valueOf(state.view, areaChange(code)), scale.breaks)));
  assert.deepEqual(await page.evaluate(() => window.bahAtlas.summary()), { ...summarize(values), zips: false });
  assert.equal(await page.textContent("[data-summary=dod] dd"), percent(UI.change.dod_average.value));
  // The ZIP files load only once they are needed.
  assert.ok(!requests.some((url) => /zipchange_|zipgrid_|zipcodes_/.test(url)), "ZIP files fetched at the national zoom");
  assert.deepEqual(errors, []);
  await page.close();
});

test("each view recolours the map from its own scale, and the controls follow it", { skip }, async () => {
  const { page, errors } = await open(`${BASE}&geo=mha`);
  for (const view of VIEWS) {
    await page.selectOption("#view", view);
    const scale = changeScale(UI, view, true);
    const sample = ["CO046", "NC182", "TX270", CCG];
    const classes = await page.evaluate((codes) => codes.map((code) => window.bahAtlas.classOf(code)), sample);
    assert.deepEqual(classes, sample.map((code) => classIndex(valueOf(view, areaChange(code)), scale.breaks)), view);
    assert.equal(await page.textContent(".legend-title"), scale.label, view);
    const bah = view.startsWith("bah_");
    assert.equal(await page.isVisible("#applies"), bah, view);
    assert.match(await page.evaluate(() => location.hash), new RegExp(`show=${view}`));
    if (view === "adequacy_ratio") assert.equal(await page.isVisible("#summary-figures"), false);
  }
  // A rank change recolours the map from the same formula.
  await page.selectOption("#rank", "O3");
  const o3 = { ...SEL, rank: "O3" };
  assert.equal(
    await page.evaluate(() => window.bahAtlas.classOf("CO046")),
    classIndex(areaChange("CO046", o3).adequacy_change, changeScale(UI, "adequacy_change", true).breaks),
  );
  assert.deepEqual(errors, []);
  await page.close();
});

test("a link to an area opens its panel: both years, the change, the split and the caveats", { skip }, async () => {
  const { page, errors } = await open(`${BASE}&show=adequacy_change&geo=mha&area=CO046`);
  await page.waitForSelector("#panel-title");
  const cv = areaChange("CO046");
  assert.equal(await page.textContent("#panel-title"), UI.areas.CO046.display_name ?? UI.areas.CO046.name);
  const bah = await rowText(page, "bah");
  assert.deepEqual(bah.slice(0, 2), [usd(cv.base.bah_monthly), usd(cv.current.bah_monthly)]);
  assert.ok(bah[2].startsWith(signedUsd(cv.bah_change_usd)));
  assert.deepEqual(await rowText(page, "adequacy"), [percent(cv.base.adequacy_ratio), percent(cv.current.adequacy_ratio), points(cv.adequacy_change)]);
  assert.equal(await page.textContent("[data-effect=rate_effect] .change-split-value"), points(cv.rate_effect));
  assert.equal(await page.textContent("[data-effect=market_effect] .change-split-value"), points(cv.market_effect));
  assert.equal(await page.locator(".panel-caveats [data-caveat=restated_baseline]").count(), 1);
  assert.match(await page.getAttribute(".change-map-link", "href"), /^\.\/#.*area=CO046/);
  assert.deepEqual(errors, []);
  await page.close();
});

test("a County Cost Group is regrouped in the MHA view, a moved boundary says so, and TX270 notes its rate", { skip }, async () => {
  const { page, errors } = await open(`${BASE}&show=bah_change_pct&geo=mha&area=${CCG}`);
  await page.waitForSelector("#panel-title");
  assert.equal(await page.locator("[data-change-status=regrouped]").count(), 1);
  assert.match(await page.textContent(".legend-list li:last-child"), new RegExp(UI.change.statuses.regrouped.label));
  await page.evaluate((code) => window.bahAtlas.set({ selected: code }), BOUNDARY);
  const text = await page.textContent("[data-caveat=boundary_changed]");
  const entry = CHANGE.areas[BOUNDARY];
  assert.ok(text.includes(`${entry.zips_in ?? 0} ZIP codes joined`) && text.includes(`${entry.zips_out ?? 0} left`), text);
  for (const code of UI.change.caveats.base_rate_temporary.areas ?? []) {
    if (!(code in CHANGE.areas)) continue;
    await page.evaluate((c) => window.bahAtlas.set({ selected: c }), code);
    assert.equal(await page.locator("[data-caveat=base_rate_temporary]").count(), 1, code);
  }
  assert.deepEqual(errors, []);
  await page.close();
});

test("in the ZIP view each ZIP code is coloured and opened from its own change view", { skip }, async () => {
  const { page, errors } = await open(`${BASE}&show=adequacy_change&geo=zip&area=${ZIP}`);
  await zipReady(page);
  await page.waitForSelector("#panel-title");
  assert.equal(await page.textContent("#panel-title"), `ZIP ${ZIP}`);
  const cv = zipChange(ZIP);
  assert.deepEqual(await rowText(page, "adequacy"), [percent(cv.base.adequacy_ratio), percent(cv.current.adequacy_ratio), points(cv.adequacy_change)]);
  const scale = changeScale(UI, "adequacy_change", true);
  const sample = Object.keys(ZIPCHANGE.zips).filter((_, i) => i % 293 === 0).concat(ZIP);
  const states = await page.evaluate((zips) => zips.map((zip) => [window.bahAtlas.zipFeatureState(zip).class, window.bahAtlas.zipClassOf(zip)]), sample);
  sample.forEach((zip, i) => {
    const expected = classIndex(zipChange(zip).adequacy_change, scale.breaks);
    assert.equal(states[i][1], expected, zip);
    assert.equal(states[i][0], expected, `${zip} feature-state`);
  });
  // The summary now counts ZIP codes.
  const summary = await page.evaluate(() => window.bahAtlas.summary());
  assert.equal(summary.zips, true);
  assert.equal(summary.count, Object.keys(ZIPCHANGE.zips).filter((zip) => zipChange(zip).adequacy_change !== null).length);
  // Moves between MHAs are outlined; regroupings are not.
  assert.equal(await page.evaluate(() => window.bahAtlas.movedCount()), movedZips(UI, ZIPGRID, ZIPCHANGE).size);
  assert.deepEqual(errors, []);
  await page.close();
});

test("a County Cost Group ZIP code is compared on BAH alone, against the group it was in (option C)", { skip }, async () => {
  const { page, errors } = await open(`${BASE}&show=bah_change_usd&geo=zip&area=${CCG_ZIP}`);
  await zipReady(page);
  await page.waitForSelector("#panel-title");
  const cv = zipChange(CCG_ZIP);
  assert.equal(await page.locator("[data-change-status=bah_only]").count(), 1);
  assert.deepEqual((await rowText(page, "bah")).slice(0, 2), [usd(cv.base.bah_monthly), usd(cv.current.bah_monthly)]);
  assert.equal(await page.locator(".change-table tr[data-field=adequacy]").count(), 0);
  assert.equal(await page.locator("[data-caveat=zip_regrouped]").count(), 1);
  assert.equal(await page.locator("[data-caveat=zip_moved]").count(), 0);
  assert.deepEqual(errors, []);
  await page.close();
});

test("the CSV download holds every area with its change figures", { skip }, async () => {
  const { page } = await open(`${BASE}&show=bah_change_usd&geo=mha`);
  const [download] = await Promise.all([page.waitForEvent("download"), page.click("[data-action=export-csv].footer-export")]);
  const text = readFileSync(await download.path(), "utf8");
  const lines = text.trimEnd().split("\r\n");
  assert.equal(lines[0], CHANGE_COLUMNS.join(","));
  assert.equal(lines.length, Object.keys(CHANGE.areas).length + 1);
  const row = cells(lines.find((line) => line.startsWith("CO046,")));
  assert.equal(row.length, CHANGE_COLUMNS.length);
  assert.equal(row[CHANGE_COLUMNS.indexOf("name")], UI.areas.CO046.display_name ?? UI.areas.CO046.name);
  const cv = areaChange("CO046");
  assert.equal(Number(row[CHANGE_COLUMNS.indexOf("bah_change_usd")]), cv.bah_change_usd);
  assert.equal(Number(row[CHANGE_COLUMNS.indexOf("adequacy_change")]), cv.adequacy_change);
  assert.match(download.suggestedFilename(), /^bah-atlas_change_\d{4}-\d{4}_E5_with_standard_rent\.csv$/);
  await page.close();
});

test("a link with values this build does not know falls back, and the address is corrected", { skip }, async () => {
  const { page } = await open("#rank=Z9&show=surplus_usd&geo=mha&area=NOPE");
  const state = await stateOf(page);
  assert.equal(state.view, UI.change.default_view);
  assert.equal(state.rank, UI.grid.default_rank);
  assert.equal(state.selected, null);
  assert.match(await page.evaluate(() => location.hash), new RegExp(`show=${UI.change.default_view}`));
  await page.close();
});

test("a change file from another build shows the error screen and no map (must 6)", { skip }, async () => {
  const { page } = await open("", {}, (p) =>
    p.route(`**/change_${YEAR}.json`, async (route) => {
      const response = await route.fetch();
      const body = await response.json();
      await route.fulfill({ response, json: { ...body, build_id: "0".repeat(64) } });
    }),
  );
  assert.equal(await page.evaluate(() => document.documentElement.dataset.state), "error");
  assert.equal(await page.isVisible("#error-contract"), true);
  assert.equal(await page.isVisible("#map"), false);
  await page.close();
});

test("on a phone the comparison fits with no sideways scroll, and the controls open from the chip", { skip }, async () => {
  const { page, errors } = await open(`${BASE}&geo=mha&area=CO046`, { viewport: PHONE });
  await page.waitForSelector("#panel-title");
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), 0);
  assert.equal(await page.isVisible("#view"), false);
  await page.click(".controls-chip");
  assert.equal(await page.isVisible("#view"), true);
  assert.equal(await page.isVisible("#change-title"), true);
  assert.deepEqual(errors, []);
  await page.close();
});

test("ZIP search opens the ZIP code in the ZIP view", { skip }, async () => {
  const { page } = await open(`${BASE}&geo=zip`);
  await page.evaluate(([center]) => window.bahAtlas.zoomTo(center, 9), [SPRINGS]);
  await settle(page);
  await page.fill("#zip", ZIP);
  await page.click(".zip-search button[type=submit]");
  await page.waitForFunction((zip) => window.bahAtlas.state().selected === zip, ZIP, { timeout: 30_000 });
  await page.waitForSelector("#panel-title");
  assert.equal(await page.textContent("#panel-title"), `ZIP ${ZIP}`);
  await page.close();
});
