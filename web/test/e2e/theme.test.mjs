// D40: the site in the reader's colour scheme, in a real browser. The map starts in the
// scheme the browser reports and follows a change while open, keeping every area's
// feature-state. Run after `node build.mjs --dev`, or set SITE_URL for the deployed site.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { inflateSync } from "node:zlib";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { serve } from "../serve.mjs";
import { defaultClasses } from "../site.mjs";

const DIST = fileURLToPath(new URL("../../dist", import.meta.url));
const LIVE = Boolean(process.env.SITE_URL);
const BLOCKED_INLINE_SCRIPT = /^Executing inline script violates/;
const WEBGL = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"];
const PAGES = ["about.html", "historical.html", "methodology.html", "sources.html", "contact.html"];
// Views whose centre has no area and no overlay over it: open water in the Gulf of Mexico,
// and northern Mexico (foreign land). The map's centre is clear of the panel, the legend
// card and the jump buttons at every width these tests use.
const GULF = { center: [-92, 25], zoom: 5 };
const MEXICO = { center: [-103.5, 28.5], zoom: 6 };
// The colours the style should draw there, light and dark (tools/basemap_style.mjs).
const STYLE = JSON.parse(readFileSync(new URL("../../public/basemap/style.json", import.meta.url), "utf8"));
function themedColour(layerId, property) {
  const [, , dark, light] = STYLE.layers.find((layer) => layer.id === layerId).paint[property];
  const rgb = (hex) => hex.match(/[0-9a-f]{2}/gi).map((part) => parseInt(part, 16));
  return { light: rgb(light), dark: rgb(dark) };
}
const WATER = themedColour("background", "background-color");
const FOREIGN = themedColour("land-foreign", "fill-color");
// Within a few levels of the style's colour: the renderer may round.
const near = (actual, expected, what) =>
  assert.ok(actual.every((value, i) => Math.abs(value - expected[i]) <= 3), `${what}: drew ${actual}, expected ${expected}`);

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

async function open(path, colorScheme) {
  const page = await browser.newPage({ colorScheme, viewport: { width: 1280, height: 800 } });
  const errors = [];
  // The stack names the file and function that threw: a bare message can be just "Error".
  page.on("pageerror", (error) => errors.push(error.stack || error.message));
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    if (LIVE && BLOCKED_INLINE_SCRIPT.test(message.text())) return;
    errors.push(message.text());
  });
  await page.goto(new URL(path, `${origin}/`).href);
  if (path === "") await page.waitForFunction(() => document.documentElement.dataset.state, null, { timeout: 60_000 });
  return { page, errors };
}

const settle = (page) =>
  page.waitForFunction(() => window.bahAtlas.idle(), null, { timeout: 30_000 }).then(() => page.waitForTimeout(300));
const background = (page) => page.evaluate(() => getComputedStyle(document.body).backgroundColor);

// Moves the map to a view and returns the colour of the pixel at the map's centre, read
// from a 1x1 screenshot (an RGB or RGBA PNG). Each call must change the view, so the map
// draws again and fires idle.
async function centreColour(page, view) {
  await page.evaluate(
    ({ center, zoom }) =>
      Promise.race([
        new Promise((resolve) => {
          window.bahAtlas.nextIdle().then(resolve);
          window.bahAtlas.zoomTo(center, zoom);
        }),
        new Promise((resolve) => setTimeout(resolve, 15_000)),
      ]),
    view,
  );
  await page.waitForTimeout(200);
  const box = await page.locator("#map").boundingBox();
  const x = Math.round(box.x + box.width / 2);
  const y = Math.round(box.y + box.height / 2);
  const hit = await page.evaluate(([px, py]) => document.elementFromPoint(px, py)?.tagName, [x, y]);
  assert.equal(hit, "CANVAS", `something covers the map's centre at ${x},${y}`);
  const png = await page.screenshot({ clip: { x, y, width: 1, height: 1 } });
  let at = 8;
  let data = Buffer.alloc(0);
  let channels = 4;
  while (at < png.length) {
    const length = png.readUInt32BE(at);
    const type = png.toString("ascii", at + 4, at + 8);
    const body = png.subarray(at + 8, at + 8 + length);
    if (type === "IHDR") channels = body[9] === 2 ? 3 : 4;
    if (type === "IDAT") data = Buffer.concat([data, body]);
    at += 12 + length;
  }
  const raw = inflateSync(data); // one filter byte, then the pixel
  return [...raw.subarray(1, 1 + channels)].slice(0, 3);
}

test("every reading page draws on the dark ground with no errors", async () => {
  for (const path of PAGES) {
    const { page, errors } = await open(path, "dark");
    assert.equal(await background(page), "rgb(19, 24, 26)", path);
    assert.deepEqual(errors, [], path);
    await page.close();
  }
});

test("the map opens in the dark theme with the same classes as the light theme", async () => {
  const classesIn = async (scheme) => {
    const { page, errors } = await open("", scheme);
    assert.equal(await page.evaluate(() => document.documentElement.dataset.state), "ready");
    assert.deepEqual(errors, [], scheme);
    assert.equal(await page.evaluate(() => window.bahAtlas.theme()), scheme);
    const classes = await page.evaluate(() => ["CO046", "NC182", "ZZ580"].map((code) => window.bahAtlas.featureState(code).class));
    await page.close();
    return classes;
  };
  const light = await classesIn("light");
  assert.deepEqual(await classesIn("dark"), light);
  assert.deepEqual(light, defaultClasses(["CO046", "NC182", "ZZ580"]));
});

test("a change of colour scheme repaints the ground and keeps every area's state", async () => {
  const { page, errors } = await open("", "light");
  await page.evaluate(() => window.bahAtlas.set({ selected: "CO046", compare: ["NC182"] }));
  await settle(page);
  const states = () => page.evaluate(() => ["CO046", "NC182"].map((code) => window.bahAtlas.featureState(code)));
  const before = await states();
  assert.equal(before[0].selected, true);
  assert.equal(before[1].pinned, true);
  const lightWater = await centreColour(page, GULF);
  const lightGround = await centreColour(page, MEXICO);

  await page.emulateMedia({ colorScheme: "dark" });
  await page.waitForFunction(() => window.bahAtlas.theme() === "dark");
  assert.deepEqual(await states(), before);
  assert.equal(await background(page), "rgb(19, 24, 26)");
  const darkWater = await centreColour(page, GULF);
  const darkGround = await centreColour(page, MEXICO);
  near(lightWater, WATER.light, "water, light");
  near(lightGround, FOREIGN.light, "foreign land, light");
  near(darkWater, WATER.dark, "water, dark");
  near(darkGround, FOREIGN.dark, "foreign land, dark");

  await page.emulateMedia({ colorScheme: "light" });
  await page.waitForFunction(() => window.bahAtlas.theme() === "light");
  const backWater = await centreColour(page, GULF);
  near(backWater, WATER.light, "water, back to light");
  assert.deepEqual(await states(), before);
  assert.deepEqual(errors, []);
  await page.close();
});

// D41: the theme switch. A context keeps localStorage across reloads and tabs, as a
// browser does.
async function openIn(context, path = "") {
  const page = await context.newPage();
  const errors = [];
  // The stack names the file and function that threw: a bare message can be just "Error".
  page.on("pageerror", (error) => errors.push(error.stack || error.message));
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    if (LIVE && BLOCKED_INLINE_SCRIPT.test(message.text())) return;
    errors.push(message.text());
  });
  await page.goto(new URL(path, `${origin}/`).href);
  if (path === "") await page.waitForFunction(() => document.documentElement.dataset.state, null, { timeout: 60_000 });
  return { page, errors };
}
const dataTheme = (page) => page.evaluate(() => document.documentElement.dataset.theme ?? "system");
const LIGHT_GROUND = "rgb(255, 255, 255)";
const DARK_GROUND = "rgb(19, 24, 26)";

test("the header switch picks Dark, keeps it on reload, and System follows the system again", async () => {
  const context = await browser.newContext({ colorScheme: "light", viewport: { width: 1280, height: 800 } });
  const { page, errors } = await openIn(context);
  await page.evaluate(() => window.bahAtlas.set({ selected: "CO046" }));
  const before = await page.evaluate(() => window.bahAtlas.featureState("CO046"));
  const button = page.locator("#theme-button");
  assert.equal(await button.getAttribute("aria-label"), "Theme: System");

  await button.click();
  assert.equal(await page.locator("#theme-menu").isVisible(), true);
  await page.locator('#theme-menu [data-theme-choice="dark"]').click();
  assert.equal(await page.locator("#theme-menu").isVisible(), false);
  assert.equal(await dataTheme(page), "dark");
  assert.equal(await background(page), DARK_GROUND);
  await page.waitForFunction(() => window.bahAtlas.theme() === "dark");
  assert.deepEqual(await page.evaluate(() => window.bahAtlas.featureState("CO046")), before);
  assert.equal(await button.getAttribute("aria-label"), "Theme: Dark");
  assert.equal(await page.locator('#theme-menu [data-theme-choice="dark"]').getAttribute("aria-pressed"), "true");
  assert.equal(await page.locator('meta[name="theme-color"]').first().getAttribute("content"), "#13181a");

  // The early script puts the choice on <html> before the page's own scripts run.
  await page.reload({ waitUntil: "domcontentloaded" });
  assert.equal(await dataTheme(page), "dark");
  await page.waitForFunction(() => document.documentElement.dataset.state === "ready", null, { timeout: 60_000 });
  assert.equal(await page.evaluate(() => window.bahAtlas.theme()), "dark");

  await button.click();
  await page.locator('#theme-menu [data-theme-choice="system"]').click();
  assert.equal(await dataTheme(page), "system");
  await page.waitForFunction(() => window.bahAtlas.theme() === "light");
  await page.emulateMedia({ colorScheme: "dark" });
  await page.waitForFunction(() => window.bahAtlas.theme() === "dark");
  assert.equal(await background(page), DARK_GROUND);
  assert.deepEqual(errors, []);
  await context.close();
});

test("a reader who chose Light keeps it when the system is dark", async () => {
  const context = await browser.newContext({ colorScheme: "dark", viewport: { width: 1280, height: 800 } });
  const { page, errors } = await openIn(context, "about.html");
  assert.equal(await background(page), DARK_GROUND);
  await page.locator("#theme-button").click();
  await page.locator('#theme-menu [data-theme-choice="light"]').click();
  assert.equal(await background(page), LIGHT_GROUND);
  const { page: map } = await openIn(context);
  assert.equal(await map.evaluate(() => window.bahAtlas.theme()), "light");
  assert.equal(await background(map), LIGHT_GROUND);
  assert.deepEqual(errors, []);
  await context.close();
});

test("a choice in one tab changes every open tab of the site", async () => {
  const context = await browser.newContext({ colorScheme: "light", viewport: { width: 1280, height: 800 } });
  const { page: map } = await openIn(context);
  const { page: about } = await openIn(context, "about.html");
  await about.locator("#theme-button").click();
  await about.locator('#theme-menu [data-theme-choice="dark"]').click();
  await map.waitForFunction(() => document.documentElement.dataset.theme === "dark");
  await map.waitForFunction(() => window.bahAtlas.theme() === "dark");
  assert.equal(await map.locator("#theme-button").getAttribute("aria-label"), "Theme: Dark");
  await context.close();
});

test("Escape closes the theme list and leaves the open area alone", async () => {
  const context = await browser.newContext({ colorScheme: "light", viewport: { width: 1280, height: 800 } });
  const { page } = await openIn(context);
  await page.evaluate(() => window.bahAtlas.set({ selected: "CO046" }));
  await page.locator("#theme-button").click();
  await page.keyboard.press("Escape");
  assert.equal(await page.locator("#theme-menu").isVisible(), false);
  assert.equal(await page.evaluate(() => window.bahAtlas.state().selected), "CO046");
  assert.equal(await page.evaluate(() => document.activeElement.id), "theme-button");
  await page.locator("#theme-button").click();
  await page.locator("#notice").click({ position: { x: 5, y: 5 } });
  assert.equal(await page.locator("#theme-menu").isVisible(), false);
  await context.close();
});

test("on a phone the choices are in the menu under Appearance", async () => {
  const context = await browser.newContext({ colorScheme: "light", viewport: { width: 360, height: 640 } });
  const { page, errors } = await openIn(context);
  assert.equal(await page.locator("#theme-button").isVisible(), false);
  await page.locator("#menu-button").click();
  const dark = page.locator('.menu-appearance [data-theme-choice="dark"]');
  await dark.click();
  assert.equal(await dataTheme(page), "dark");
  assert.equal(await dark.getAttribute("aria-pressed"), "true");
  assert.equal(await page.locator("#site-menu").isVisible(), true); // the menu stays open
  await page.waitForFunction(() => window.bahAtlas.theme() === "dark");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  assert.equal(overflow, 0);
  assert.deepEqual(errors, []);
  await context.close();
});
