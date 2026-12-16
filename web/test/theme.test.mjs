// D40: the light and dark themes. Every interface colour is a token in src/site.css, set
// once for each theme; the basemap draws its ground from the same choice.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const WEB = new URL("../", import.meta.url);
const read = (path) => readFileSync(new URL(path, WEB), "utf8");
const css = read("src/site.css");
const style = JSON.parse(read("public/basemap/style.json"));
const PAGES = ["index.html", "about.html", "historical.html", "methodology.html", "sources.html", "contact.html"];

function tokens(block) {
  return Object.fromEntries([...block.matchAll(/--([a-z-]+):\s*([^;]+);/g)].map(([, name, value]) => [name, value.trim()]));
}
const light = tokens(css.match(/^:root \{([\s\S]*?)^\}/m)[1]);
// D41: the dark set is written twice, once for the system's dark scheme and once for a
// reader who chose Dark.
const systemDark = css.match(/@media \(prefers-color-scheme: dark\) \{\s*:root:not\(\[data-theme="light"\]\) \{([\s\S]*?)\}\s*\}/);
const chosenDark = css.match(/^:root\[data-theme="dark"\] \{([\s\S]*?)^\}/m);
const darkBlock = systemDark;
const dark = { ...light, ...tokens(darkBlock[1]) };
const THEMES = { light, dark };

// WCAG 2 relative luminance and contrast ratio.
function luminance(hex) {
  const [r, g, b] = hex.match(/[0-9a-f]{2}/gi).map((part) => {
    const c = parseInt(part, 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
const contrast = (a, b) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};

test("the system's dark set and the chosen dark set are the same (D41)", () => {
  assert.ok(systemDark && chosenDark);
  const norm = (block) => block.split("\n").map((line) => line.trim()).filter(Boolean);
  assert.deepEqual(norm(chosenDark[1]), norm(systemDark[1]));
  assert.match(systemDark[1], /color-scheme: dark;/);
  assert.match(css, /:root\[data-theme="light"\] \{ color-scheme: light; \}/);
});

test("every page loads the early theme script before its stylesheet, and has the switch (D41)", () => {
  for (const page of PAGES) {
    const html = read(page);
    const head = html.slice(0, html.indexOf("</head>"));
    assert.ok(head.indexOf("{{THEME_SCRIPT}}") > 0 && head.indexOf("{{THEME_SCRIPT}}") < head.indexOf("{{CSS}}"), page);
    assert.equal(html.split("{{THEME}}").length, 2, page);
    assert.equal(html.split("{{APPEARANCE}}").length, 2, page);
  }
});

test("the early script reads the same key and values as the theme module (D41)", async () => {
  const early = read("src/theme-early.js");
  const { THEME_KEY, CHOICES } = await import("../src/theme.js");
  assert.ok(early.includes(`"${THEME_KEY}"`));
  for (const choice of CHOICES.filter((c) => c !== "system")) assert.ok(early.includes(`"${choice}"`), choice);
  assert.ok(!/^\s*(import|export)\b/m.test(early), "a classic script: no import or export");
});

test("the dark theme sets every colour token the light theme sets", () => {
  const set = tokens(darkBlock[1]);
  for (const name of Object.keys(light)) assert.ok(name in set, `--${name} has no dark value`);
});

// X10: body text 4.5:1 against every ground it is drawn on, in both themes.
test("text keeps 4.5:1 contrast on its grounds in both themes (X10)", () => {
  const pairs = [
    ["ink", "ground"], ["ink", "tint"], ["ink", "hover"], ["ink", "warm"], ["ink", "alert"],
    ["ink-muted", "ground"], ["ink-muted", "tint"],
    ["ink-soft", "ground"], ["ink-soft", "tint"],
    ["credits", "ground"],
    ["ground", "ink"], // a chosen mode button and the primary button
    ["ground", "primary-hover"],
  ];
  for (const [name, values] of Object.entries(THEMES)) {
    for (const [text, ground] of pairs) {
      const ratio = contrast(values[text], values[ground]);
      assert.ok(ratio >= 4.5, `${name}: --${text} on --${ground} is ${ratio.toFixed(2)}:1`);
    }
  }
});

test("control edges and rules stay visible on the page ground in both themes", () => {
  for (const [name, values] of Object.entries(THEMES)) {
    assert.ok(contrast(values["field-edge"], values.ground) >= 1.8, `${name}: --field-edge`);
    assert.ok(contrast(values.rule, values.ground) >= 1.2, `${name}: --rule`);
  }
});

// The map's container shows --water until the style draws, so it must be the style's water.
const caseOf = (value) => (Array.isArray(value) ? { dark: value[2], light: value[3] } : { dark: value, light: value });
test("the map's background before the style draws is the style's water, in both themes", () => {
  const water = caseOf(style.layers.find((layer) => layer.id === "background").paint["background-color"]);
  assert.equal(light.water, water.light);
  assert.equal(dark.water, water.dark);
});

test("the style starts light and draws its ground from the theme", () => {
  assert.deepEqual(style.state, { theme: { default: "light" } });
  for (const id of ["background", "land-foreign", "earth", "land-us", "water"]) {
    const layer = style.layers.find((candidate) => candidate.id === id);
    const color = Object.entries(layer.paint).find(([property]) => property.endsWith("-color"))[1];
    assert.deepEqual(color.slice(0, 2), ["case", ["==", ["global-state", "theme"], "dark"]], id);
  }
});

// D39 in both themes: the U.S. is the lightest ground, water a step darker, foreign land darkest.
test("the U.S. stays the lightest ground and foreign land the darkest, in both themes (D39)", () => {
  const paint = (id) => caseOf(style.layers.find((layer) => layer.id === id).paint["fill-color"]);
  for (const theme of ["light", "dark"]) {
    const us = luminance(paint("land-us")[theme]);
    const water = luminance(paint("water")[theme]);
    const foreign = luminance(paint("land-foreign")[theme]);
    assert.ok(us > water && water > foreign, theme);
    assert.equal(paint("earth")[theme], paint("land-foreign")[theme]);
  }
});

test("every page asks for both colour schemes and colours the browser bar for each", () => {
  for (const page of PAGES) {
    const html = read(page);
    assert.match(html, /<meta name="color-scheme" content="light dark">/, page);
    assert.match(html, new RegExp(`media="\\(prefers-color-scheme: light\\)" content="${light.ground}"`), page);
    assert.match(html, new RegExp(`media="\\(prefers-color-scheme: dark\\)" content="${dark.ground}"`), page);
  }
});
