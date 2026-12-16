// D40: the site in the reader's colour scheme, in a real browser. The map starts in the
// scheme the browser reports and follows a change while open, keeping every area's
// feature-state. Run after `node build.mjs --dev`, or set SITE_URL for the deployed site.

import assert from "node:assert/strict";
import { inflateSync } from "node:zlib";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { serve } from "../serve.mjs";

const DIST = fileURLToPath(new URL("../../dist", import.meta.url));
const LIVE = Boolean(process.env.SITE_URL);
const BLOCKED_INLINE_SCRIPT = /^Executing inline script violates/;
const WEBGL = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"];
const PAGES = ["about.html", "historical.html", "methodology.html", "sources.html", "contact.html"];
// Points with no area over them: northern Mexico (foreign land) and the Gulf of Mexico.
const MEXICO = [-102, 26.5];
const GULF = [-90, 26];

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
  page.on("pageerror", (error) => errors.push(error.message));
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

// The colour of one screen pixel, read from a 1x1 screenshot (an RGB or RGBA PNG).
async function pixel(page, lngLat) {
  const [x, y] = await page.evaluate((point) => window.bahAtlas.pointOf(point), lngLat);
  const box = await page.locator("#map").boundingBox();
  const png = await page.screenshot({ clip: { x: box.x + x, y: box.y + y, width: 1, height: 1 } });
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
const brightness = ([r, g, b]) => (r + g + b) / 3;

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
  assert.deepEqual(light, [5, 2, -1]);
});

test("a change of colour scheme repaints the ground and keeps every area's state", async () => {
  const { page, errors } = await open("", "light");
  await page.evaluate(() => window.bahAtlas.set({ selected: "CO046", compare: ["NC182"] }));
  await settle(page);
  const before = await page.evaluate(() => ["CO046", "NC182"].map((code) => window.bahAtlas.featureState(code)));
  const lightGround = await pixel(page, MEXICO);
  const lightWater = await pixel(page, GULF);

  await page.emulateMedia({ colorScheme: "dark" });
  await page.waitForFunction(() => window.bahAtlas.theme() === "dark");
  await settle(page);
  assert.deepEqual(await page.evaluate(() => ["CO046", "NC182"].map((code) => window.bahAtlas.featureState(code))), before);
  assert.equal(before[0].selected, true);
  assert.equal(before[1].pinned, true);
  const darkGround = await pixel(page, MEXICO);
  const darkWater = await pixel(page, GULF);
  assert.ok(brightness(darkGround) < brightness(lightGround) - 40, `foreign land ${lightGround} to ${darkGround}`);
  assert.ok(brightness(darkWater) < brightness(lightWater) - 60, `water ${lightWater} to ${darkWater}`);
  assert.equal(await background(page), "rgb(19, 24, 26)");

  await page.emulateMedia({ colorScheme: "light" });
  await page.waitForFunction(() => window.bahAtlas.theme() === "light");
  await settle(page);
  assert.deepEqual(await pixel(page, MEXICO), lightGround);
  assert.deepEqual(errors, []);
  await page.close();
});
