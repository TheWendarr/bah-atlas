// P4.9: the Historical page, the year-over-year comparison. Nothing renders until the
// delivered files pass the contract gate (ICD 9, must 6), B38 included. The map, the ZIP
// view's lazy loading, search, the panel sheet, the sources dialog and the CSV download
// work as they do on the map page (main.js); the values come from change-render.js.

import "./app.css";
import "./historical.css";
import { checkContract, checkManifest, loadFiles } from "./contract.js";
import { createChangeControls } from "./change-controls.js";
import { renderChangeDetail } from "./change-panel.js";
import { CHANGE_COLUMNS, CHANGE_NUMBERS, changeRows, computeChange, fill, movedZips, pageValues, placeName } from "./change-render.js";
import { CHANGE_KEYS, createChangeStore, initialChangeState } from "./change-state.js";
import { download, textCell } from "./export.js";
import { formatMetric, percent } from "./format.js";
import { renderLegend } from "./legend.js";
import { showArea } from "./locate.js";
import {
  ZIP_MIN_ZOOM,
  addAreaLayers,
  addMovedLayer,
  addSelectionLayer,
  addZipLayers,
  applyClasses,
  applyZipClasses,
  BASEMAP_ATTRIBUTION,
  basemapStyle,
  createMap,
  followTheme,
  jumpTo,
  onAreaClick,
  reveal,
  setFillColors,
  setLayers,
  setMoved,
  setSelected,
  zipLayerShown,
} from "./map.js";
import { labelOf } from "./notice.js";
import { KEYS as MAP_KEYS, stateFromHash, toHash, writeHash } from "./permalink.js";
import { checkZipFile, createSearch } from "./search.js";
import { createSheet } from "./sheet.js";
import { initSite } from "./site.js";
import { areaAttribution, renderFooterBuild, renderSources } from "./sources.js";
import { isZip } from "./state.js";

const SITE = __SITE__;
const site = initSite();

// Interface wording that describes no data (D29).
const UI = {
  exportLabel: "Download this view (CSV)",
  copied: "Link copied",
  copyFailed: "Copy the address from the browser bar",
  across: (count, zips) => `across ${count.toLocaleString("en-US")} ${zips ? "ZIP codes" : "Military Housing Areas"}`,
  zoom: "Zoom in to see ZIP codes. Farther out, the map shows Military Housing Areas.",
  loading: "Loading ZIP codes…",
  failed: "The ZIP code values did not load. Check the connection, then choose ZIP code again.",
  mismatch: "The ZIP code values come from a different build than the map, so they were not used. Reload the page.",
  retiredZips: (count, to) => `${count} ZIP codes now in ${to}`,
  retiredGone: (count) => `${count} ZIP codes no longer listed`,
};

function showError(detail, cause = "load") {
  for (const id of ["map", "map-problem", "jump", "controls", "summary", "map-card", "panel", "search"]) {
    const el = document.getElementById(id);
    if (el) el.hidden = true;
  }
  document.getElementById("error").hidden = false;
  const block = { contract: "error-contract", none: "error-none" }[cause] ?? "error-load";
  document.getElementById(block).hidden = false;
  document.getElementById("error-detail").textContent = detail;
  document.documentElement.dataset.state = "error";
}

async function fetchJson(path, name) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`${name}: HTTP ${response.status}`);
  return response.json();
}

// The summary strip: the page title, then the median, the share of places with a decrease
// and the unweighted mean of the view's change, with DoD's own average beside the percent.
function renderSummary(ui, state, summary, scale) {
  const values = pageValues(ui);
  const labels = ui.change.labels;
  const figures = document.getElementById("summary-figures");
  const notes = document.getElementById("summary-notes");
  figures.replaceChildren();
  notes.replaceChildren();
  const item = (key, label, value, note = null) => {
    const wrap = document.createElement("div");
    wrap.className = "change-figure";
    wrap.dataset.summary = key;
    const dt = document.createElement("dt");
    dt.textContent = label;
    const dd = document.createElement("dd");
    dd.textContent = value;
    wrap.append(dt, dd);
    if (note) {
      const small = document.createElement("dd");
      small.className = "change-figure-note";
      small.textContent = note;
      wrap.append(small);
    }
    figures.append(wrap);
  };
  figures.hidden = summary === null || summary.count === 0;
  if (!figures.hidden) {
    const across = UI.across(summary.count, summary.zips);
    item("median", labels.summary_median, formatMetric(summary.median, scale.format), across);
    item("decreased", labels.summary_decreased, percent(summary.decreased));
    item("mean", labels.summary_mean, formatMetric(summary.mean, scale.format));
    if (state.view === "bah_change_pct") item("dod", labels.summary_dod, values.dod_average);
  }
  // DoD's average is weighted by where members live; this page's averages are not.
  const caveats = ["rate_protection", ...(state.view === "bah_change_pct" ? ["dod_average"] : [])];
  if (state.view !== "bah_change_usd" && state.view !== "bah_change_pct") caveats.push("restated_baseline");
  for (const id of caveats) {
    const { title, text } = ui.change.caveats[id];
    const details = document.createElement("details");
    details.className = "change-note";
    details.dataset.caveat = id;
    const summaryEl = document.createElement("summary");
    summaryEl.textContent = fill(title, values);
    const p = document.createElement("p");
    p.textContent = fill(text, values);
    details.append(summaryEl, p);
    if (id === "dod_average") details.append(Object.assign(document.createElement("p"), { className: "change-source", textContent: ui.change.dod_average.source }));
    notes.append(details);
  }
}

// MHAs of the year before with no current MHA (ICD 5d.2), if any.
function renderRetired(ui, change) {
  if (!change.retired?.length) return;
  const details = document.createElement("details");
  details.className = "change-note change-retired";
  const summary = document.createElement("summary");
  summary.textContent = ui.change.labels.retired_title;
  const list = document.createElement("ul");
  for (const { code, name, zips_to: to = {}, zips_gone: gone = 0 } of change.retired) {
    const li = document.createElement("li");
    li.dataset.code = code;
    const parts = Object.entries(to).map(([area, count]) => UI.retiredZips(count, placeName(ui, area)));
    if (gone) parts.push(UI.retiredGone(gone));
    li.textContent = `${name} (${code})${parts.length ? `: ${parts.join("; ")}` : ""}`;
    list.append(li);
  }
  details.append(summary, list);
  document.getElementById("summary").append(details);
}

// The legend: the view's B21 scale, the no-data colour and, in the ZIP view, the moved
// outline. For the BAH views the no-data colour means no comparison, so it is labelled with
// the change statuses that leave a place without one; for the adequacy views it keeps the
// map's label.
function renderChangeLegend(root, ui, state, scale, movedShown) {
  renderLegend(root, ui, scale);
  const none = root.querySelector(".legend-list li:last-child");
  if (!scale.offStandard && (state.view === "bah_change_usd" || state.view === "bah_change_pct")) {
    const statuses = state.geography === "zip" ? ["new_zip", "no_rate"] : ["regrouped", "no_rate", "new_area"];
    none.lastChild.textContent = statuses.map((id) => ui.change.statuses[id].label).join(" · ");
  }
  if (movedShown) {
    const item = document.createElement("li");
    item.className = "legend-moved";
    const mark = document.createElement("span");
    mark.className = "legend-swatch legend-swatch-moved";
    item.append(mark, document.createTextNode(fill(ui.change.labels.moved_legend, pageValues(ui))));
    root.querySelector(".legend-list").append(item);
  }
}

async function start() {
  const style = basemapStyle(SITE.basemapPath, SITE.basemapUrl);
  style.catch(() => {});
  const changeName = `change_${SITE.year}.json`;
  const [{ files, manifest }, change] = await Promise.all([
    loadFiles(SITE.dataPath, SITE.year),
    fetchJson(`${SITE.dataPath}/${changeName}`, changeName).catch(() => null),
  ]);
  if (!files.ui.change || change === null) {
    showError(`This build (${SITE.year}) has no comparison file.`, "none");
    return;
  }
  files.change = change;
  const problems = checkContract(files);
  if (!problems.length) problems.push(...checkManifest(manifest, files.ui.build_id));
  if (problems.length) {
    showError(problems.join("\n"), "contract");
    return;
  }

  const { ui } = files;
  const values = pageValues(ui);
  document.getElementById("change-title").textContent = fill(ui.change.title, values);
  document.title = `${fill(ui.change.title, values)} · BAH Atlas`;
  const store = createChangeStore(ui, stateFromHash(initialChangeState(ui), location.hash, CHANGE_KEYS));
  let areasAvailable = true;

  const map = await createMap({
    container: "map",
    areasUrl: SITE.areasUrl,
    areasAttribution: areaAttribution(ui),
    style,
    workerPath: SITE.workerPath,
    onAreasUnavailable: () => {
      areasAvailable = false;
      document.getElementById("map-problem").hidden = false;
      document.documentElement.dataset.state = "areas-unavailable";
    },
  });
  followTheme(map);
  const firstScale = computeChange(files, store.get()).scale;
  addAreaLayers(map, { colors: firstScale.colors, noDataColor: ui.no_data_color });
  addSelectionLayer(map);

  const controlsRoot = document.getElementById("controls");
  const summaryEl = document.getElementById("summary");
  const legendEl = document.getElementById("legend");
  const panelEl = document.getElementById("panel");
  const sheet = createSheet(panelEl);
  const updateControls = createChangeControls(controlsRoot, ui, store);
  controlsRoot.hidden = false;
  summaryEl.hidden = false;
  document.getElementById("map-card").hidden = false;
  document.getElementById("credits").innerHTML = `${BASEMAP_ATTRIBUTION} · ${areaAttribution(ui)}`;
  renderRetired(ui, change);

  let classes = new Map();
  let zipClasses = new Map();
  let colors = null;
  let moved = new Set();
  const locate = (code) =>
    (isZip(code)
      ? showArea(map, SITE.zipBoundsPath, code, panelEl, 11)
      : showArea(map, SITE.boundsPath, code, panelEl)
    ).catch((error) => console.warn(`Bounds: ${error.message}`));

  // The ZIP view needs B36 (the current year), B39 (the year before) and the ZIP tiles,
  // loaded together the first time they are needed, as on the map page.
  const zipHint = document.getElementById("zip-hint");
  const needsZips = (state) => state.geography === "zip" && (map.getZoom() >= ZIP_MIN_ZOOM - 1 || isZip(state.selected));
  let zipLoading = null;
  let zipProblem = null;
  function updateZipHint() {
    const state = store.get();
    let text = null;
    if (state.geography === "zip") {
      if (zipProblem) text = zipProblem;
      else if (map.getZoom() < ZIP_MIN_ZOOM) text = UI.zoom;
      else if (!files.zipchange) text = UI.loading;
    }
    zipHint.hidden = text === null;
    zipHint.textContent = text ?? "";
    document.documentElement.dataset.zip = files.zipchange ? "ready" : zipProblem ? "failed" : zipLoading ? "loading" : "off";
  }
  function ensureZips() {
    if (files.zipchange || zipLoading) return zipLoading;
    zipProblem = null;
    addZipLayers(map, {
      zipsUrl: SITE.zipsUrl,
      attribution: areaAttribution(ui),
      colors: colors ?? firstScale.colors,
      noDataColor: ui.no_data_color,
    });
    addMovedLayer(map);
    const names = { zipgrid: `zipgrid_${SITE.year}.json`, zipchange: `zipchange_${SITE.year}.json` };
    zipLoading = Promise.all(Object.entries(names).map(([key, name]) => fetchJson(`${SITE.dataPath}/${name}`, name).then((doc) => [key, doc])))
      .then((docs) => {
        for (const [key, doc] of docs) {
          if (checkZipFile(doc, ui.build_id, key).length) {
            zipProblem = UI.mismatch;
            return;
          }
        }
        const loaded = Object.fromEntries(docs);
        files.zipgrid = loaded.zipgrid;
        files.zipchange = loaded.zipchange;
        moved = movedZips(ui, files.zipgrid, files.zipchange);
        setMoved(map, moved);
        setSelected(map, store.get().selected, null);
        store.setZipLookup((zip) => (files.zipchange.zips[zip] ? files.zipgrid.zips[zip]?.area : undefined));
      })
      .catch((error) => {
        console.warn(`ZIP values: ${error.message}`);
        zipProblem = UI.failed;
        zipLoading = null;
      })
      .finally(updateZipHint);
    updateZipHint();
    return zipLoading;
  }
  map.on("zoomend", () => {
    if (needsZips(store.get())) ensureZips();
    updateZipHint();
  });

  // The map page's address for the open place, so the panel can link to it.
  const mapHref = (state) =>
    `./${toHash({ ...state, metric: ui.default_metric, compare: [] }, MAP_KEYS)}`;

  let shown = null;
  function render(state, previous = null) {
    if (needsZips(state)) ensureZips();
    const view = computeChange(files, state);
    if (view.scale.colors !== colors) {
      colors = view.scale.colors;
      setFillColors(map, { colors, noDataColor: ui.no_data_color });
    }
    classes = applyClasses(map, view.classes, classes);
    if (view.zipClasses) zipClasses = applyZipClasses(map, view.zipClasses, zipClasses);
    if (!previous || previous.selected !== state.selected) setSelected(map, state.selected, previous?.selected ?? null);
    setLayers(map, { geography: view.zipClasses ? "zip" : "mha" });
    updateZipHint();
    updateControls(state);
    renderSummary(ui, state, view.summary, view.scale);
    renderChangeLegend(legendEl, ui, state, view.scale, Boolean(view.zipClasses) && moved.size > 0);

    const section = renderChangeDetail(files, state, view.selected, mapHref(state));
    const scroll = panelEl.scrollTop;
    panelEl.replaceChildren(...(section ? [sheet.handle, section] : []));
    panelEl.scrollTop = scroll;
    panelEl.hidden = section === null;
    panelEl.setAttribute("aria-label", section ? section.querySelector("h2").textContent : "");
    document.body.classList.toggle("panel-open", !panelEl.hidden);
    sheet.sync();
    writeHash(state, CHANGE_KEYS);
    shown = view;
  }

  store.subscribe((state, previous) => render(state, previous));
  render(store.get());
  if (store.get().selected !== null) locate(store.get().selected);
  window.addEventListener("hashchange", () => {
    const before = store.get().selected;
    const { state } = store.set(stateFromHash(initialChangeState(ui), location.hash, CHANGE_KEYS));
    if (state.selected !== null && state.selected !== before) locate(state.selected);
  });

  const searchEl = document.getElementById("search");
  createSearch(searchEl, {
    ui,
    url: `${SITE.dataPath}/zips_${SITE.year}.json`,
    onFound: async (code, zip) => {
      if (store.get().geography === "zip") await ensureZips();
      const target = store.get().geography === "zip" && files.zipchange?.zips[zip] ? zip : code;
      store.set({ selected: target });
      locate(target);
    },
  });
  searchEl.hidden = false;
  const searchToggle = document.getElementById("search-toggle");
  searchToggle.addEventListener("click", () => {
    const open = searchEl.closest("header").classList.toggle("search-open");
    searchToggle.setAttribute("aria-expanded", String(open));
    if (open) searchEl.querySelector("input")?.focus();
  });

  onAreaClick(map, (code, point) => {
    store.set({ selected: code });
    if (code !== null) reveal(map, point, panelEl);
  });
  panelEl.addEventListener("click", (event) => {
    if (event.target.closest("[data-action=close]")) store.set({ selected: null });
  });
  document.addEventListener("keydown", (event) => {
    if (document.getElementById("sources").open || site.isOpen()) return;
    if (event.key === "Escape" && store.get().selected !== null) store.set({ selected: null });
  });

  const footerBuild = document.getElementById("footer-build");
  const sourcesDialog = document.getElementById("sources");
  renderFooterBuild(footerBuild, ui, manifest);
  renderSources(sourcesDialog, ui, manifest);
  const exportButton = document.createElement("button");
  exportButton.type = "button";
  exportButton.className = "footer-export";
  exportButton.dataset.action = "export-csv";
  exportButton.textContent = UI.exportLabel;
  footerBuild.querySelector(".footer-about").after(exportButton);

  function csvText(state) {
    const labels = {
      rank: labelOf(ui.grid.ranks, state.rank),
      dependents: labelOf(ui.grid.dependents, state.dependents),
      home_type: labelOf(ui.grid.home_types, state.homeType),
      mode: labelOf(ui.modes, state.mode),
    };
    const lines = [CHANGE_COLUMNS.join(",")];
    for (const row of changeRows(files, state, labels)) {
      lines.push(
        CHANGE_COLUMNS.map((column) =>
          CHANGE_NUMBERS.has(column) ? (row[column] === null ? "" : String(row[column])) : textCell(row[column]),
        ).join(","),
      );
    }
    return `${lines.join("\r\n")}\r\n`;
  }
  async function exportCsv() {
    if (store.get().geography === "zip") await ensureZips();
    const state = files.zipchange ? store.get() : { ...store.get(), geography: "mha" };
    const zip = state.geography === "zip" ? "_zip" : "";
    download(csvText(state), `bah-atlas_change_${values.base_year}-${values.year}_${state.rank}_${state.dependents}_${state.homeType}_${state.mode}${zip}.csv`);
  }
  footerBuild.addEventListener("click", async (event) => {
    if (event.target.closest("[data-action=open-sources]")) sourcesDialog.showModal();
    if (event.target.closest("[data-action=export-csv]")) await exportCsv();
  });
  document.getElementById("site-menu").addEventListener("click", async (event) => {
    if (event.target.closest("[data-action=export-csv]")) await exportCsv();
    const copy = event.target.closest("[data-action=copy-link]");
    if (copy) {
      const label = copy.querySelector("[data-copy-label]");
      const before = label.textContent;
      try {
        await navigator.clipboard.writeText(location.href);
        label.textContent = UI.copied;
      } catch {
        label.textContent = UI.copyFailed;
      }
      setTimeout(() => (label.textContent = before), 2500);
    }
  });
  sourcesDialog.addEventListener("click", (event) => {
    if (event.target.closest("[data-action=close-sources]") || event.target === sourcesDialog) sourcesDialog.close();
  });

  const jump = document.getElementById("jump");
  jump.hidden = false;
  jump.addEventListener("click", (event) => {
    const region = event.target.closest("button")?.dataset.region;
    if (region) jumpTo(map, region);
  });
  map.once("idle", () => {
    if (areasAvailable) document.documentElement.dataset.state = "ready";
  });

  // Read by the end-to-end tests.
  window.bahAtlas = {
    state: () => store.get(),
    set: (patch) => store.set(patch).state,
    classOf: (code) => classes.get(code),
    zipClassOf: (zip) => zipClasses.get(zip),
    summary: () => shown.summary,
    featureState: (code) => map.getFeatureState({ source: "areas", sourceLayer: "areas", id: code }),
    zipFeatureState: (zip) => map.getFeatureState({ source: "zips", sourceLayer: "zips", id: zip }),
    zipLayerShown: () => zipLayerShown(map),
    fillColors: () => map.getPaintProperty("area-fill", "fill-color"),
    movedCount: () => moved.size,
    zoomTo: (center, zoom) => map.jumpTo({ center, zoom }),
    pointOf: (lngLat) => {
      const point = map.project(lngLat);
      return [point.x, point.y];
    },
    center: () => [...map.getCenter().toArray(), map.getZoom()],
    idle: () => map.loaded() && !map.isMoving(),
    nextIdle: () => new Promise((resolve) => map.once("idle", resolve)),
    renderedZips: () => (map.getLayer("zip-fill") ? map.queryRenderedFeatures({ layers: ["zip-fill"] }).length : 0),
  };
}

start().catch((error) => showError(error.message));
