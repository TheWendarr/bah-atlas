// C15, C17, C19 in a real browser: ZIP search, links and the CSV export. C16 (the cluster
// overlay) is scrapped; one test checks an old link to it opens the plain map.
// Run after `node build.mjs --dev`, or set SITE_URL to test a deployed site.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { toCsv } from "../../src/export.js";
import { initialState } from "../../src/state.js";
import { serve } from "../serve.mjs";
import { YEAR } from "../site.mjs";

const DIST = fileURLToPath(new URL("../../dist", import.meta.url));
const delivered = (name) => JSON.parse(readFileSync(new URL(`../../../delivery/${YEAR}/${name}`, import.meta.url), "utf8"));
const UI = delivered(`ui_metadata_${YEAR}.json`);
const FILES = { ui: UI, grid: delivered(`grid_${YEAR}.json`) };
const LIVE = Boolean(process.env.SITE_URL);
const BLOCKED_INLINE_SCRIPT = /^Executing inline script violates/;
const WEBGL = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"];

let browser;
let site;
let origin;

before(async () => {
  if (LIVE) origin = process.env.SITE_URL.replace(/\/$/, "");
  else {
    site = await serve(DIST);
    origin = site.origin;
  }
  browser = await chromium.launch({ args: WEBGL });
});

after(async () => {
  await browser.close();
  site?.server.close();
});

async function open(hash = "", context = {}, prepare = null) {
  const page = await browser.newPage(context);
  const errors = [];
  // The stack names the file and function that threw: a bare message can be just "Error".
  page.on("pageerror", (error) => errors.push(error.stack || error.message));
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    if (LIVE && BLOCKED_INLINE_SCRIPT.test(message.text())) return;
    errors.push(message.text());
  });
  if (prepare) await prepare(page);
  await page.goto(`${origin}/${hash}`);
  await page.waitForFunction(() => document.documentElement.dataset.state, null, { timeout: 60_000 });
  return { page, errors };
}

const stateOf = (page) => page.evaluate(() => window.bahAtlas.state());
// D37: a bare visit opens on ZIP codes. The MHA features are tested in the MHA view.
const MHA = "#rank=E5&dep=with&home=standard&mode=rent&show=adequacy_ratio&geo=mha";
const hashOf = (page) => page.evaluate(() => location.hash);
const settle = (page) => page.waitForFunction(() => window.bahAtlas.idle(), null, { timeout: 30_000 });
const inBox = ([lng, lat], [w, s, e, n]) => lng > w && lng < e && lat > s && lat < n;

// C17 ------------------------------------------------------------------------------------

test("a link opens the view it names, with the area's panel open and the map on it (C17)", async () => {
  const { page, errors } = await open("#rank=O3&dep=with&home=sfh3&mode=buy&show=surplus_usd&area=CO046&compare=NC182");
  assert.deepEqual(await stateOf(page), {
    ...initialState(UI), rank: "O3", homeType: "sfh3", mode: "buy", metric: "surplus_usd", selected: "CO046", compare: ["NC182"],
    geography: "mha", // a link with no geography was made for the MHA map, and opens on it
  });
  assert.equal(await page.inputValue("#rank"), "O3");
  assert.equal(await page.inputValue("#metric"), "surplus_usd");
  assert.equal(await page.textContent("#panel-title"), "COLORADO SPRINGS, CO");
  await page.waitForFunction(() => window.bahAtlas.center()[2] > 6, null, { timeout: 10_000 });
  await settle(page);
  assert.ok(inBox(await page.evaluate(() => window.bahAtlas.center()), [-105.5, 38.4, -103.6, 39.5]));
  assert.deepEqual(errors, []);
  await page.close();
});

test("a link with values this build does not know falls back, and the address is corrected (C17)", async () => {
  const { page } = await open("#rank=E10&dep=with&home=castle&mode=rent&show=adequacy_ratio&area=ZZ000");
  const state = await stateOf(page);
  assert.equal(state.rank, "E5");
  assert.equal(state.homeType, "standard");
  assert.equal(state.selected, null);
  assert.equal(await hashOf(page), "#rank=E5&dep=with&home=standard&mode=rent&show=adequacy_ratio&geo=mha");
  await page.close();
});

test("the address follows the controls without adding history, and the same address reopens the view (C17)", async () => {
  const { page } = await open();
  const length = await page.evaluate(() => history.length);
  await page.selectOption("#rank", "E7");
  await page.selectOption("#home-type", "apt2");
  await page.getByRole("radio", { name: "Buy (VA loan)" }).check({ force: true });
  await page.evaluate(() => window.bahAtlas.set({ selected: "NC182" }));
  const hash = await hashOf(page);
  assert.equal(hash, `#rank=E7&dep=with&home=apt2&mode=buy&show=adequacy_ratio&geo=${UI.grid.default_geography}&area=NC182`);
  assert.equal(await page.evaluate(() => history.length), length);
  const state = await stateOf(page);
  const second = await open(hash);
  assert.deepEqual(await stateOf(second.page), state);
  await second.page.close();
  await page.close();
});

test("editing the address changes the view (C17)", async () => {
  const { page } = await open();
  await page.evaluate(() => {
    location.hash = "#rank=W2&dep=without&home=apt1&mode=rent&show=design_gap_usd";
  });
  await page.waitForFunction(() => window.bahAtlas.state().rank === "W2");
  const state = await stateOf(page);
  assert.deepEqual([state.dependents, state.homeType, state.metric], ["without", "apt1", "design_gap_usd"]);
  await page.close();
});

// C16 (scrapped) --------------------------------------------------------------------------

test("an old clusters=on link opens the plain map: no switch, no cluster layer, no B27 request (C16 scrapped)", async () => {
  const requested = [];
  const { page, errors } = await open(`${MHA}&clusters=on&area=CO046`, {}, (p) => p.on("request", (r) => requested.push(r.url())));
  await page.waitForSelector(".panel-detail");
  assert.equal(await page.locator("#overlay").count(), 0);
  assert.equal(await page.getByRole("checkbox", { name: "Show local clusters" }).count(), 0);
  assert.equal(await page.evaluate(() => window.bahAtlas.layerOrder().some((id) => id.startsWith("cluster-"))), false);
  assert.equal(await page.textContent(".legend-title"), UI.metrics.adequacy_ratio.label);
  assert.equal(await page.locator(".panel-cluster").count(), 0);
  assert.equal(await page.locator(".panel-detail [data-caveat=lisa_exploratory]").count(), 0);
  assert.equal("overlay" in (await stateOf(page)), false);
  assert.doesNotMatch(await hashOf(page), /clusters/);
  assert.equal(requested.some((url) => /hotspots_\d{4}\.json/.test(url)), false);
  assert.deepEqual(errors, []);
  await page.close();
});

// C15 ------------------------------------------------------------------------------------

async function search(page, text) {
  await page.fill("#zip", text);
  await page.press("#zip", "Enter");
  await page.waitForFunction(() => {
    const text = document.getElementById("zip-result").textContent;
    return text && !text.startsWith("Loading");
  });
  return page.textContent("#zip-result");
}

test("ZIP search finds an MHA, a County Cost Group and the territory bucket, and opens each (C15)", async () => {
  const { page, errors } = await open(MHA);
  assert.match(await search(page, "80913"), /80913 is in COLORADO SPRINGS, CO/);
  assert.equal((await stateOf(page)).selected, "CO046");
  assert.equal(await page.textContent("#panel-title"), "COLORADO SPRINGS, CO");
  await page.waitForFunction(() => window.bahAtlas.center()[2] > 6, null, { timeout: 10_000 });
  await settle(page);
  assert.ok(inBox(await page.evaluate(() => window.bahAtlas.center()), [-106, 38, -103, 40]));

  assert.match(await search(page, "23938"), /COUNTY COST GROUP 510/);
  assert.equal((await stateOf(page)).selected, "ZZ510");
  assert.equal(await page.locator(".panel-detail [data-status=ccg_no_benchmark]").count(), 1);

  // The territory bucket spans the Pacific, so the map stays where it is.
  await settle(page);
  const center = await page.evaluate(() => window.bahAtlas.center());
  assert.match(await search(page, "00601"), /00601 is in/);
  assert.equal((await stateOf(page)).selected, "XX499");
  assert.equal(await page.locator(".panel-detail [data-status=no_rate]").count(), 1);
  assert.deepEqual(await page.evaluate(() => window.bahAtlas.center()), center);
  assert.deepEqual(errors, []);
  await page.close();
});

test("an unknown or malformed ZIP says so and changes nothing (C15)", async () => {
  const { page } = await open("#rank=E5&dep=with&home=standard&mode=rent&show=adequacy_ratio&area=NC182");
  assert.match(await search(page, "00000"), new RegExp(`00000 is not in the ${YEAR} BAH ZIP list`));
  assert.equal((await stateOf(page)).selected, "NC182");
  assert.equal(await search(page, "8091"), "Enter a five-digit ZIP code.");
  assert.match(await search(page, "80913-4401"), /80913 is in/);
  await page.close();
});

test("a ZIP list from another build is refused (C15, must 6)", async () => {
  const other = (page) =>
    page.route(`**/zips_${YEAR}.json`, async (route) => {
      const response = await route.fetch();
      await route.fulfill({ response, json: { ...(await response.json()), build_id: "0".repeat(64) } });
    });
  const { page } = await open("", {}, other);
  assert.match(await search(page, "80913"), /different build/);
  assert.equal((await stateOf(page)).selected, null);
  await page.close();
});

// C19 ------------------------------------------------------------------------------------

test("the CSV download holds the current view, equal to the export of gridView (C19)", async () => {
  const { page } = await open("#rank=E1&dep=without&home=sfh4&mode=buy&show=adequacy_ratio", { acceptDownloads: true });
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download this view (CSV)" }).click()]);
  assert.equal(download.suggestedFilename(), `bah-atlas_${YEAR}_E1_without_sfh4_buy.csv`);
  const chunks = [];
  for await (const chunk of await download.createReadStream()) chunks.push(chunk);
  const state = await stateOf(page);
  assert.equal(Buffer.concat(chunks).toString("utf8"), toCsv(FILES, state));
  await page.close();
});

// Phone ----------------------------------------------------------------------------------

test("search and the legend fit a phone with no sideways scroll (C15, X10)", async () => {
  const { page } = await open("#rank=E5&dep=with&home=standard&mode=rent&show=adequacy_ratio", { viewport: { width: 360, height: 640 } });
  // On a phone the search opens from the header's search button.
  assert.equal(await page.isVisible("#zip"), false);
  await page.getByRole("button", { name: "Find a ZIP code" }).click();
  assert.equal(await page.isVisible("#zip"), true);
  // On a phone the metric legend shows its short title over the ramp.
  assert.equal(await page.isVisible(".legend-title-short"), true);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  assert.equal(overflow, 0);
  await page.locator(".controls-chip").click();
  assert.equal(await page.isVisible("#rank"), true);
  await page.close();
});

test("every new control has an accessible name and is reached by the keyboard (X10)", async () => {
  const { page } = await open(MHA);
  for (const [role, name] of [["textbox", "ZIP code"], ["button", "Find"], ["button", "Download this view (CSV)"]]) {
    assert.equal(await page.getByRole(role, { name }).count(), 1, name);
  }
  await page.focus("#zip");
  await page.keyboard.type("80913");
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => window.bahAtlas.state().selected === "CO046");
  await page.close();
});
