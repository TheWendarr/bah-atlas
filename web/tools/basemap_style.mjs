// C4: write the basemap style, fonts, sprites and land polygons into web/public/basemap
// (D25, D39).
//
//   make web-style
//
// Run this only to change the look. The result is committed as static files, so
// @protomaps/basemaps stays a build-time tool. ASSETS is a checkout of
// protomaps/basemaps-assets, which the make target pins to one commit. The land polygons
// come from `make land-masks` (B37, pipeline/tiles/build_land_masks.py).

import { cpSync, existsSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { convertFilter } from "@maplibre/maplibre-gl-style-spec";
import { layers, namedFlavor } from "@protomaps/basemaps";

const ASSETS = process.env.ASSETS;
if (!ASSETS) throw new Error("set ASSETS to a checkout of protomaps/basemaps-assets");

const WEB = join(dirname(fileURLToPath(import.meta.url)), "..");
const OUT = join(WEB, "public", "basemap");
const LAND = join(WEB, "..", "data", "processed");
const LAND_FILES = { us: "basemap_land_us.geojson", foreign: "basemap_land_foreign.geojson" };
const FLAVOR = "grayscale";
const FONTS = ["Noto Sans Regular", "Noto Sans Medium", "Noto Sans Italic"];
// Latin, Greek, Cyrillic and punctuation. The labels are English where a name exists.
const GLYPH_RANGES = ["0-255", "256-511", "512-767", "768-1023", "1024-1279", "7680-7935", "8192-8447", "8448-8703"];

// D39: figure and ground. The U.S. is the light ground the eye goes to; every other
// country is a dark ground that recedes. Neither gray is a class color or the no-data
// color of the choropleth.
const US_GROUND = "#e3e5e6";
const FOREIGN_GROUND = "#6b7074";
const FOREIGN_TEXT = "#dfe2e4"; // country and province names on the dark ground
const WATER = "#c9d1d6"; // a step darker than the U.S., so the U.S. stays the lightest ground

// D40: the dark theme, for readers whose system asks for it. The order of D39 holds: the
// U.S. is still the lightest ground, water a step below it and foreign land the darkest.
// Only the ground, water, borders and the names drawn on them change. The choropleth's
// class and no-data colours come from B21 and are the same in both themes, and so are the
// labels drawn over them in the U.S.
const DARK = {
  usGround: "#454d52",
  foreignGround: "#15191b",
  foreignText: "#c3cacd",
  water: "#2b3337",
  waterText: "#8d989e",
  boundary: "#8b9498",
};
// The global state the map sets from the reader's colour scheme (src/map.js).
const THEME = "theme";
const themed = (light, dark) => ["case", ["==", ["global-state", THEME], "dark"], dark, light];

const flavor = { ...namedFlavor(FLAVOR), background: WATER, earth: FOREIGN_GROUND, water: WATER };
const all = layers("basemap", flavor, { lang: "en" });

// The choropleth goes between these two groups, so water keeps the coastline sharp and
// labels and boundaries stay readable on every class color.
const drawsAbove = (layer) => layer.type === "symbol" || layer.id.startsWith("boundaries") || layer.id.startsWith("water");

// Below the choropleth only the ground is kept. Roads, parks and buildings were hidden
// under the opaque fills in the U.S. anyway; on the dark ground they were clutter.
const layer = (id) => all.find((candidate) => candidate.id === id);
const below = [
  layer("background"),
  { id: "land-foreign", type: "fill", source: "land-foreign", paint: { "fill-color": FOREIGN_GROUND } },
  layer("earth"),
  {
    id: "land-us",
    type: "fill",
    source: "land-us",
    filter: ["==", ["get", "land"], "us"],
    paint: { "fill-color": US_GROUND },
  },
];

// D39: labels. Water names stay everywhere. Country and state or province names stay
// everywhere, with light text on the dark ground. Every other label (places, roads,
// islands) is kept only in the U.S. The `bah-atlas:labels` mark says which side a layer
// keeps; the map adds the matching `within` test when it loads the style (src/map.js),
// so the polygons are stored once rather than in every filter. Filters are written as
// expressions so that test can be joined to them.
const KEEP_BOTH_SIDES = new Set(["places_country", "places_region"]);
function labelled(layer, side, paint = {}) {
  return {
    ...layer,
    ...(side === "foreign" && { id: `${layer.id}_foreign` }),
    filter: convertFilter(layer.filter),
    paint: { ...layer.paint, ...paint },
    metadata: { ...layer.metadata, "bah-atlas:labels": side },
  };
}
const above = [];
for (const layer of all.filter(drawsAbove)) {
  if (layer.type !== "symbol" || layer.id.startsWith("water")) {
    above.push(layer);
  } else if (KEEP_BOTH_SIDES.has(layer.id)) {
    above.push(labelled(layer, "us"));
    above.push(labelled(layer, "foreign", { "text-color": FOREIGN_TEXT, "text-halo-color": FOREIGN_GROUND }));
  } else {
    above.push(labelled(layer, "us"));
  }
}

for (const file of Object.values(LAND_FILES)) {
  if (!existsSync(join(LAND, file))) throw new Error(`data/processed/${file} is missing; run \`make land-masks\``);
}

// D40: each colour that changes with the theme, by layer and paint property. A value must
// still be the plain colour the light theme draws, so a change in the flavor is caught here.
const DARK_PAINT = {
  background: { "background-color": DARK.water },
  "land-foreign": { "fill-color": DARK.foreignGround },
  earth: { "fill-color": DARK.foreignGround },
  "land-us": { "fill-color": DARK.usGround },
  water: { "fill-color": DARK.water },
  water_stream: { "line-color": DARK.water },
  water_river: { "line-color": DARK.water },
  boundaries_country: { "line-color": DARK.boundary },
  boundaries: { "line-color": DARK.boundary },
  water_waterway_label: { "text-color": DARK.waterText, "text-halo-color": DARK.water },
  water_label_ocean: { "text-color": DARK.waterText, "text-halo-color": DARK.water },
  water_label_lakes: { "text-color": DARK.waterText, "text-halo-color": DARK.water },
  places_country: { "text-halo-color": DARK.foreignGround },
  places_country_foreign: { "text-color": DARK.foreignText, "text-halo-color": DARK.foreignGround },
  places_region_foreign: { "text-color": DARK.foreignText, "text-halo-color": DARK.foreignGround },
};
const styleLayers = [...below, ...above];
for (const [id, paint] of Object.entries(DARK_PAINT)) {
  const target = styleLayers.find((candidate) => candidate.id === id);
  if (!target) throw new Error(`D40: the style has no layer ${id}`);
  for (const [property, dark] of Object.entries(paint)) {
    const light = target.paint?.[property];
    if (typeof light !== "string" || !light.startsWith("#")) throw new Error(`D40: ${id} ${property} is not a plain colour`);
    target.paint[property] = themed(light, dark);
  }
}

const style = {
  version: 8,
  metadata: { "bah-atlas:areas-before": above[0].id },
  // D40: light unless the map sets the theme from the reader's colour scheme.
  state: { [THEME]: { default: "light" } },
  glyphs: "fonts/{fontstack}/{range}.pbf",
  sprite: `sprites/${FLAVOR}`,
  sources: {
    basemap: { type: "vector", url: "pmtiles://basemap" },
    // Relative here; the map makes both addresses absolute and puts the U.S. polygons
    // inline, because its label tests need them in hand (src/map.js).
    "land-foreign": { type: "geojson", data: "land_foreign.json" },
    "land-us": { type: "geojson", data: "land_us.json" },
  },
  layers: styleLayers,
};

rmSync(OUT, { recursive: true, force: true });
mkdirSync(join(OUT, "sprites"), { recursive: true });
writeFileSync(join(OUT, "style.json"), `${JSON.stringify(style)}\n`);
cpSync(join(LAND, LAND_FILES.us), join(OUT, "land_us.json"));
cpSync(join(LAND, LAND_FILES.foreign), join(OUT, "land_foreign.json"));
for (const name of [`${FLAVOR}.json`, `${FLAVOR}.png`, `${FLAVOR}@2x.json`, `${FLAVOR}@2x.png`]) {
  cpSync(join(ASSETS, "sprites", "v4", name), join(OUT, "sprites", name));
}
for (const font of FONTS) {
  mkdirSync(join(OUT, "fonts", font), { recursive: true });
  for (const range of GLYPH_RANGES) {
    cpSync(join(ASSETS, "fonts", font, `${range}.pbf`), join(OUT, "fonts", font, `${range}.pbf`));
  }
}
cpSync(join(ASSETS, "fonts", "OFL.txt"), join(OUT, "fonts", "OFL.txt"));
const kept = above.filter((layer) => layer.metadata?.["bah-atlas:labels"]).length;
console.log(`style: ${style.layers.length} layers, areas before ${above[0].id}, ${kept} label layers tested by land, ${FONTS.length} fonts`);
