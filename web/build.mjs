// C22: build the static site into web/dist.
//
//   node build.mjs          production: tiles are read from the R2 host (D24)
//   node build.mjs --dev    local: tiles are copied into dist/tiles
//
// The build reads only delivery/<year>/ (ICD section 12), and stops if any delivered
// file differs from SHA256SUMS. JSON goes under a path named for the build, so a new
// delivery gets new URLs and its files always change together.

import { createHash } from "node:crypto";
import { copyFileSync, cpSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from "node:fs";
import { basename, dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";
import { areaBounds } from "./tools/area_bounds.mjs";

const WEB = dirname(fileURLToPath(import.meta.url));
const DIST = join(WEB, "dist");
const site = JSON.parse(readFileSync(join(WEB, "site.config.json"), "utf8"));
const DELIVERY = join(WEB, "..", "delivery", String(site.year));
const LOCAL_BASEMAP = join(WEB, "..", "data", "processed", "basemap.pmtiles");
const dev = process.argv.includes("--dev");

const sha256 = (data) => createHash("sha256").update(data).digest("hex");

function die(message) {
  console.error(`build: ${message}`);
  process.exit(1);
}

// One line per file: "<sha256>  <name>".
function verifyDelivery() {
  const sums = new Map();
  for (const line of readFileSync(join(DELIVERY, "SHA256SUMS"), "utf8").trim().split("\n")) {
    const [hash, name] = line.split(/\s+/);
    if (sha256(readFileSync(join(DELIVERY, name))) !== hash) die(`${name} does not match SHA256SUMS`);
    sums.set(name, hash);
  }
  return sums;
}

function contentSecurityPolicy() {
  return [
    "default-src 'none'",
    "script-src 'self'",
    "worker-src 'self' blob:",
    `connect-src 'self' ${site.tilesOrigin}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self'",
    "base-uri 'none'",
    "form-action 'none'",
    "frame-ancestors 'none'",
  ].join("; ");
}

// C24: Cloudflare Pages reads this file. Named assets and build-id data never change.
function headersFile() {
  return [
    "/*",
    `  Content-Security-Policy: ${contentSecurityPolicy()}`,
    "  Strict-Transport-Security: max-age=31536000",
    "  X-Content-Type-Options: nosniff",
    "  Referrer-Policy: strict-origin-when-cross-origin",
    "  Permissions-Policy: camera=(), geolocation=(), microphone=()",
    "/assets/*",
    "  Cache-Control: public, max-age=31536000, immutable",
    "/data/*",
    "  Cache-Control: public, max-age=31536000, immutable",
    "/basemap/*",
    "  Cache-Control: public, max-age=31536000, immutable",
    "",
  ].join("\n");
}

const sums = verifyDelivery();
const year = site.year;
const buildId = sums.get(`build_manifest_${year}.json`);
const areasName = `areas_${year}.pmtiles`;
const hashedAreas = `areas_${year}.${sums.get(areasName).slice(0, 8)}.pmtiles`;
// C27 (D36): the ZIP code tiles (B35), on the same host under a content-hashed name.
const zipsName = `zipcodes_${year}.pmtiles`;
if (!sums.has(zipsName) || !sums.has(`zipgrid_${year}.json`)) {
  die(`the delivery has no ${zipsName} or zipgrid_${year}.json; run \`make layer2\` and \`make deliver REPLACE=1\` (data contract 1.3.0)`);
}
const hashedZips = `zipcodes_${year}.${sums.get(zipsName).slice(0, 8)}.pmtiles`;
const dataPath = `data/${buildId.slice(0, 8)}`;

rmSync(DIST, { recursive: true, force: true });
mkdirSync(join(DIST, dataPath), { recursive: true });
mkdirSync(join(DIST, "assets"), { recursive: true });

for (const name of sums.keys()) {
  if (name.endsWith(".json")) copyFileSync(join(DELIVERY, name), join(DIST, dataPath, name));
}

// The basemap style, fonts, sprites and land polygons go under a folder named for their
// content, like the scripts and the data: a change to any of them gives the folder a new
// address, so every browser fetches it on its next visit rather than keeping a cached
// copy. The pages themselves are never cached long, so they always name the current one.
const BASEMAP_SOURCE = join(WEB, "public", "basemap");
function filesIn(folder) {
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) =>
    entry.isDirectory() ? filesIn(join(folder, entry.name)) : [join(folder, entry.name)],
  );
}
const basemapHash = createHash("sha256");
for (const file of filesIn(BASEMAP_SOURCE).sort()) {
  basemapHash.update(`${relative(BASEMAP_SOURCE, file)}\0`).update(readFileSync(file));
}
const basemapPath = `basemap/${basemapHash.digest("hex").slice(0, 8)}/`;
cpSync(join(WEB, "public"), DIST, { recursive: true, filter: (source) => source !== BASEMAP_SOURCE });
cpSync(BASEMAP_SOURCE, join(DIST, basemapPath), { recursive: true });

// Without a local extract (it is built by `make basemap`, and CI has none), a local site
// reads the area tiles as its basemap. They hold no basemap layers, so the style loads in
// full and draws water color alone.
let localBasemap = `tiles/${hashedAreas}`;
if (dev) {
  mkdirSync(join(DIST, "tiles"));
  copyFileSync(join(DELIVERY, areasName), join(DIST, "tiles", hashedAreas));
  copyFileSync(join(DELIVERY, zipsName), join(DIST, "tiles", hashedZips));
  if (existsSync(LOCAL_BASEMAP)) {
    localBasemap = `tiles/${site.basemap}`;
    copyFileSync(LOCAL_BASEMAP, join(DIST, localBasemap));
  }
}

// MapLibre 6 finds its worker beside its own module, which bundling hides, so the
// worker ships as a named file and the app passes its address to setWorkerUrl.
const workerSource = join(WEB, "node_modules", "maplibre-gl", "dist", "maplibre-gl-worker.mjs");
const workerName = `maplibre-gl-worker-${sha256(readFileSync(workerSource)).slice(0, 8)}.mjs`;
copyFileSync(workerSource, join(DIST, "assets", workerName));

// C15, C17: each area's bounding box, from the archive just checked above. It is named by
// its content, like the scripts, and loaded only when the map moves to an area.
const bounds = JSON.stringify(await areaBounds(join(DELIVERY, areasName)));
const boundsName = `area-bounds-${sha256(bounds).slice(0, 8)}.json`;
writeFileSync(join(DIST, "assets", boundsName), bounds);
// C27: the same for each ZIP code, for ZIP search and links in the ZIP view.
const zipBounds = JSON.stringify(await areaBounds(join(DELIVERY, zipsName), "zips", "zip", { deepest: true }));
const zipBoundsName = `zip-bounds-${sha256(zipBounds).slice(0, 8)}.json`;
writeFileSync(join(DIST, "assets", zipBoundsName), zipBounds);

const SITE = {
  year,
  dataPath,
  areasUrl: dev ? `tiles/${hashedAreas}` : `${site.tilesOrigin}/${hashedAreas}`,
  zipsUrl: dev ? `tiles/${hashedZips}` : `${site.tilesOrigin}/${hashedZips}`,
  basemapPath,
  basemapUrl: dev ? localBasemap : `${site.tilesOrigin}/${site.basemap}`,
  workerPath: `assets/${workerName}`,
  boundsPath: `assets/${boundsName}`,
  zipBoundsPath: `assets/${zipBoundsName}`,
};

const result = await build({
  absWorkingDir: WEB,
  entryPoints: {
    app: "src/main.js",
    about: "src/about.js",
    historical: "src/historical.js",
    methodology: "src/methodology.js",
    sources: "src/sources-page.js",
    contact: "src/contact.js",
  },
  bundle: true,
  format: "esm",
  target: "es2022",
  minify: true,
  outdir: "dist/assets",
  entryNames: "[name]-[hash]",
  define: { __SITE__: JSON.stringify(SITE) },
  metafile: true,
  logLevel: "warning",
});

const outputs = Object.keys(result.metafile.outputs);

// D41: the theme. A small classic script in each page's <head> puts a stored Light or Dark
// choice on <html> before the first paint (the policy allows no inline script, so it is a
// named file like the others). The switch's markup is written into every page here, like
// the navigation, so it is in place before any script runs.
const themeScript = readFileSync(join(WEB, "src", "theme-early.js"), "utf8");
const themeScriptName = `theme-early-${sha256(themeScript).slice(0, 8)}.js`;
writeFileSync(join(DIST, "assets", themeScriptName), themeScript);
const THEME_SCRIPT = `<script src="assets/${themeScriptName}"></script>`;
const ICON = (name, path) =>
  `<svg data-icon="${name}"${name === "system" ? "" : " hidden"} width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${path}</svg>`;
const THEME_ICONS = [
  ICON("system", '<circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor"/>'),
  ICON("light", '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>'),
  ICON("dark", '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>'),
].join("");
const THEME_CHOICES = [
  ["system", "System"],
  ["light", "Light"],
  ["dark", "Dark"],
];
const choiceButtons = THEME_CHOICES.map(
  ([value, label]) => `<button type="button" data-theme-choice="${value}" aria-pressed="${value === "system"}">${label}</button>`,
).join("");
const THEME = `<div class="theme-switch">
    <button id="theme-button" class="theme-button" type="button" aria-expanded="false" aria-controls="theme-menu" aria-label="Theme: System">${THEME_ICONS}</button>
    <div id="theme-menu" class="theme-menu" role="group" aria-label="Theme" hidden>${choiceButtons}</div>
  </div>`;
const APPEARANCE = `<div class="menu-appearance">
    <p class="menu-actions-title" id="appearance-title">Appearance</p>
    <div class="segmented" role="group" aria-labelledby="appearance-title">${choiceButtons}</div>
  </div>`;

// The site's pages, in menu order. Every page's header and phone menu are written from
// this list, so a page added here appears in the navigation everywhere at once.
const PAGES = [
  { file: "index.html", href: "./", label: "Map", entry: "src/main.js", hint: `${year} rates` },
  { file: "historical.html", href: "historical.html", label: "Historical", entry: "src/historical.js", hint: "Compare years" },
  { file: "about.html", href: "about.html", label: "About", entry: "src/about.js" },
  { file: "methodology.html", href: "methodology.html", label: "Methodology", entry: "src/methodology.js" },
  { file: "sources.html", href: "sources.html", label: "Sources", entry: "src/sources-page.js" },
  { file: "contact.html", href: "contact.html", label: "Contact", entry: "src/contact.js" },
];

const current = (page, here) => (page.file === here ? ' aria-current="page"' : "");
const navLinks = (here) =>
  PAGES.map((page) => `<a href="${page.href}"${current(page, here)}>${page.label}</a>`).join("\n    ");
const menuLinks = (here) =>
  PAGES.map(
    (page) =>
      `<a href="${page.href}"${current(page, here)}><span>${page.label}</span>${page.hint ? `<span class="menu-hint">${page.hint}</span>` : ""}</a>`,
  ).join("\n    ");

// Each page gets the script built from its entry point and that script's stylesheet, the
// site navigation with its own page marked, and the BAH year of the delivered build.
function page({ file, entry }) {
  const [js, meta] = Object.entries(result.metafile.outputs).find(([, out]) => out.entryPoint === entry);
  const html = readFileSync(join(WEB, file), "utf8")
    .replace("{{CSS}}", `assets/${basename(meta.cssBundle)}`)
    .replace("{{JS}}", `assets/${basename(js)}`)
    .replace("{{NAV}}", navLinks(file))
    .replace("{{MENU}}", menuLinks(file))
    .replace("{{THEME_SCRIPT}}", THEME_SCRIPT)
    .replace("{{THEME}}", THEME)
    .replace("{{APPEARANCE}}", APPEARANCE)
    .replaceAll("{{YEAR}}", String(year));
  if (/\{\{[A-Z_]+\}\}/.test(html)) die(`${file} has a placeholder the build does not fill`);
  writeFileSync(join(DIST, file), html);
}
for (const entry of PAGES) page(entry);
writeFileSync(join(DIST, "_headers"), headersFile());

const size = (file) => `${(statSync(join(WEB, file)).size / 1024).toFixed(0)} KB`;
for (const file of outputs) console.log(`${file}  ${size(file)}`);
console.log(`build: ${dev ? "local" : "production"} site in web/dist, data path ${dataPath}, basemap ${basemapPath}, tiles ${SITE.areasUrl} and ${SITE.zipsUrl}`);
