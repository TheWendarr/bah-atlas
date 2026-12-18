// The site's pages in a real browser: About, Historical, Methodology, Sources and Contact,
// the header navigation and phone menu on every page, and the map card on the map page.
// Run after `node build.mjs --dev`, or set SITE_URL to test the deployed site.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { serve } from "../serve.mjs";

const DIST = fileURLToPath(new URL("../../dist", import.meta.url));
const SITE = JSON.parse(readFileSync(new URL("../../site.config.json", import.meta.url), "utf8"));
const UI = JSON.parse(readFileSync(new URL(`../../../delivery/${SITE.year}/ui_metadata_${SITE.year}.json`, import.meta.url), "utf8"));
const LIVE = Boolean(process.env.SITE_URL);
const BLOCKED_INLINE_SCRIPT = /^Executing inline script violates/;
const WEBGL = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"];

const PAGES = [
  { path: "about.html", label: "About" },
  { path: "historical.html", label: "Historical" },
  { path: "methodology.html", label: "Methodology" },
  { path: "sources.html", label: "Sources" },
  { path: "contact.html", label: "Contact" },
];
const PHONE = { width: 360, height: 640 };
const TABLET = { width: 834, height: 1112 };

let browser;
let site;
let origin;

before(async () => {
  if (LIVE) origin = process.env.SITE_URL;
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

async function open(path, viewport = { width: 1280, height: 800 }) {
  const page = await browser.newPage({ viewport });
  const errors = [];
  // The stack names the file and function that threw: a bare message can be just "Error".
  page.on("pageerror", (error) => errors.push(error.stack || error.message));
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    if (LIVE && BLOCKED_INLINE_SCRIPT.test(message.text())) return;
    errors.push(message.text());
  });
  await page.goto(`${origin}/${path}`);
  await page.waitForFunction(() => document.documentElement.dataset.state, null, { timeout: 60_000 });
  return { page, errors };
}

const overflow = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

test("every page loads without errors and marks itself in the header", async () => {
  for (const { path, label } of PAGES) {
    const { page, errors } = await open(path);
    assert.equal(await page.evaluate(() => document.documentElement.dataset.state), "ready", path);
    assert.deepEqual(errors, [], path);
    const nav = page.getByRole("navigation", { name: "Site", exact: true });
    assert.equal(await nav.getByRole("link").count(), 6, path);
    assert.equal(await nav.locator('[aria-current="page"]').textContent(), label, path);
    await page.close();
  }
});

test("every page fits a phone and a tablet with no sideways scroll (X10)", async () => {
  for (const { path } of [...PAGES, { path: "" }]) {
    for (const viewport of [PHONE, TABLET]) {
      const { page } = await open(path, viewport);
      assert.equal(await overflow(page), 0, `${path || "map"} at ${viewport.width} px`);
      await page.close();
    }
  }
});

test("on a phone the menu replaces the header links, and Escape closes it", async () => {
  for (const path of ["about.html", ""]) {
    const { page } = await open(path, PHONE);
    assert.equal(await page.getByRole("navigation", { name: "Site", exact: true }).isVisible(), false);
    const button = page.getByRole("button", { name: "Open menu" });
    await button.click();
    const menu = page.getByRole("navigation", { name: "Site menu" });
    assert.equal(await menu.isVisible(), true);
    assert.equal(await menu.getByRole("link").count(), 6);
    assert.equal(await page.getByRole("button", { name: "Close menu" }).getAttribute("aria-expanded"), "true");
    await page.keyboard.press("Escape");
    assert.equal(await menu.isVisible(), false);
    await page.close();
  }
});

test("the map's menu downloads the current view (C19)", async () => {
  const { page } = await open("", PHONE);
  await page.waitForFunction(() => document.documentElement.dataset.state === "ready", null, { timeout: 60_000 });
  await page.getByRole("button", { name: "Open menu" }).click();
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download this view (CSV)" }).click()]);
  assert.match(download.suggestedFilename(), /\.csv$/);
  await page.close();
});

test("the map card holds the legend, the ZIP note and the credits, on a phone and a laptop (C10, C20, C27)", async () => {
  for (const viewport of [PHONE, { width: 1280, height: 800 }]) {
    const { page } = await open("#geo=zip", viewport);
    await page.waitForFunction(() => document.documentElement.dataset.state === "ready", null, { timeout: 60_000 });
    const card = page.locator("#map-card");
    assert.equal(await card.isVisible(), true, `${viewport.width} px`);
    assert.equal(await card.locator("#zip-hint").isVisible(), true, `${viewport.width} px`);
    assert.match(await card.locator("#credits").textContent(), /OpenStreetMap/);
    // MapLibre's own attribution box is gone, so nothing floats over the card.
    assert.equal(await page.locator(".maplibregl-ctrl-attrib").count(), 0);
    await page.close();
  }
});

test("on a phone the notice shows the standard and opens the rest from its button (C25)", async () => {
  const { page } = await open("", PHONE);
  await page.waitForFunction(() => document.documentElement.dataset.state === "ready", null, { timeout: 60_000 });
  assert.equal(await page.locator(".notice-rest").isVisible(), false);
  await page.getByRole("button", { name: "What's this?" }).click();
  assert.equal(await page.locator(".notice-rest").isVisible(), true);
  await page.close();
});

test("the Sources page lists every B21 source once, grouped (C20, must 7)", async () => {
  const { page } = await open("sources.html");
  assert.equal(await page.locator("[data-source]").count(), UI.sources.length);
  for (const source of UI.sources) {
    const row = page.locator(`[data-source="${source.id}"]`);
    assert.equal(await row.locator("a").textContent(), source.title, source.id);
    assert.match(await row.textContent(), new RegExp(source.license.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")), source.id);
  }
  assert.match(await page.textContent('[data-render="build"]'), new RegExp(UI.build_id.slice(0, 8)));
  await page.close();
});

test("the Contact page builds its email links and shows the Delta State logo", async () => {
  const { page } = await open("contact.html");
  const mail = page.locator("[data-mail-user]");
  assert.equal(await mail.count(), 2);
  for (const href of await mail.evaluateAll((links) => links.map((a) => a.getAttribute("href")))) {
    assert.match(href, /^mailto:wmcgowan@bah-atlas\.com/);
  }
  assert.ok(await page.locator(".learn img").evaluate((img) => img.complete && img.naturalWidth > 0));
  await page.close();
});
