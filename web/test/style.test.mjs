// C4: the committed basemap style is valid and every file it asks for ships with it.

import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { validateStyleMin } from "@maplibre/maplibre-gl-style-spec";

const BASEMAP = fileURLToPath(new URL("../public/basemap/", import.meta.url));
const style = JSON.parse(readFileSync(`${BASEMAP}style.json`, "utf8"));

// Fonts appear as a literal list or inside a case expression.
function fontsIn(value, found = new Set()) {
  if (typeof value === "string" && value.startsWith("Noto Sans")) found.add(value);
  if (Array.isArray(value)) value.forEach((item) => fontsIn(item, found));
  return found;
}

test("the style passes the MapLibre style specification", () => {
  assert.deepEqual(validateStyleMin({ ...style, glyphs: `https://x/${style.glyphs}`, sprite: `https://x/${style.sprite}` }), []);
});

test("the first label range ships for every font the layers use", () => {
  const fonts = fontsIn(style.layers.map((layer) => layer.layout?.["text-font"]));
  assert.ok(fonts.size > 0);
  for (const font of fonts) assert.ok(existsSync(`${BASEMAP}fonts/${font}/0-255.pbf`), font);
});

test("the sprite sheet ships at both pixel densities", () => {
  for (const name of ["", "@2x"]) {
    assert.ok(existsSync(`${BASEMAP}${style.sprite}${name}.json`));
    assert.ok(existsSync(`${BASEMAP}${style.sprite}${name}.png`));
  }
});

test("water, boundaries and labels draw above the place where the areas go", () => {
  const ids = style.layers.map((layer) => layer.id);
  const split = ids.indexOf(style.metadata["bah-atlas:areas-before"]);
  assert.ok(split > 0);
  const above = style.layers.slice(split);
  for (const id of ["water", "boundaries", "places_locality"]) assert.ok(above.some((layer) => layer.id === id), id);
  assert.ok(!above.some((layer) => layer.id === "earth" || layer.id.startsWith("roads_highway")));
});

// D39 (B37): the land polygons ship with the style, and every label except water names is
// tested against them once the map has joined the polygons to the filters.
const land = JSON.parse(readFileSync(`${BASEMAP}land_us.json`, "utf8"));
const foreignLand = JSON.parse(readFileSync(`${BASEMAP}land_foreign.json`, "utf8"));

test("the land polygons ship: a box, U.S. land, core and far for each region, and foreign land", () => {
  const regions = new Map();
  for (const { properties, geometry } of land.features) {
    if (!regions.has(properties.box)) regions.set(properties.box, {});
    regions.get(properties.box)[properties.land] = geometry.type;
  }
  assert.equal(regions.size, 6);
  for (const [box, parts] of regions) {
    assert.equal(parts.box, "Polygon", `box ${box}`);
    assert.equal(parts.us, "MultiPolygon", `us ${box}`);
  }
  assert.equal(regions.get(0).core, "MultiPolygon");
  assert.equal(regions.get(0).far, "MultiPolygon");
  assert.equal(foreignLand.geometry.type, "MultiPolygon");
  assert.equal(style.sources["land-us"].type, "geojson");
  assert.equal(style.sources["land-foreign"].type, "geojson");
});

test("the ground draws water, foreign land, earth, then U.S. land, all below the areas", () => {
  const ids = style.layers.map((layer) => layer.id);
  const split = ids.indexOf(style.metadata["bah-atlas:areas-before"]);
  assert.deepEqual(ids.slice(0, split), ["background", "land-foreign", "earth", "land-us"]);
});

test("every label but water names keeps to one side of the border", () => {
  for (const layer of style.layers.filter((l) => l.type === "symbol")) {
    const side = layer.metadata?.["bah-atlas:labels"];
    if (layer.id.startsWith("water")) assert.equal(side, undefined, layer.id);
    else assert.ok(side === "us" || side === "foreign", layer.id);
  }
  const foreign = style.layers.filter((l) => l.metadata?.["bah-atlas:labels"] === "foreign").map((l) => l.id);
  assert.deepEqual(foreign.sort(), ["places_country_foreign", "places_region_foreign"]);
});

test("with the land tests joined, the style still passes the specification", async () => {
  const { withLandTests } = await import("../src/map.js");
  const joined = withLandTests(structuredClone(style), land);
  const locality = joined.layers.find((l) => l.id === "places_locality");
  assert.equal(locality.filter[0], "all");
  assert.equal(locality.filter[2][0], "any");
  assert.equal(locality.filter[2].length, 7); // "any" and one branch per region
  assert.deepEqual(locality.filter[2][1][1][0], "within");
  const country = joined.layers.find((l) => l.id === "places_country_foreign");
  assert.equal(country.filter[2][0], "!");
  assert.ok(joined.sources["land-us"].data.features.every((feature) => feature.properties.land === "us"));
  assert.deepEqual(validateStyleMin({ ...joined, glyphs: `https://x/${joined.glyphs}`, sprite: `https://x/${joined.sprite}` }), []);
});

test("the map still draws a style from before D39, which a day-long cache can serve", async () => {
  const { basemapStyle } = await import("../src/map.js");
  // The shape of the old style: no land sources or layers, no label marks.
  const old = structuredClone(style);
  delete old.sources["land-us"];
  delete old.sources["land-foreign"];
  old.layers = old.layers
    .filter((layer) => !layer.id.startsWith("land-"))
    .map(({ metadata, ...layer }) => layer);
  const files = { "style.json": old, "land_us.json": land };
  globalThis.location = { href: "https://bah-atlas.com/" };
  globalThis.fetch = async (url) => ({ ok: true, json: async () => structuredClone(files[url.split("/").pop()]) });
  const drawn = await basemapStyle("basemap/", "https://tiles.bah-atlas.com/basemap.pmtiles");
  assert.deepEqual(drawn.layers, old.layers);
  assert.deepEqual(validateStyleMin({ ...drawn }), []);
});
