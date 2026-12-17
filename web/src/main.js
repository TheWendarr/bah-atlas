// C5: start the app. Nothing renders until the delivered files pass the contract gate.

import "./app.css";
import { checkContract, checkManifest, loadFiles } from "./contract.js";
import { createControls } from "./controls.js";
import { renderLegend } from "./legend.js";
import { EXPORT_LABEL, download, fileName, toCsv } from "./export.js";
import { showArea } from "./locate.js";
import { stateFromHash, writeHash } from "./permalink.js";
import { checkZipFile, createSearch } from "./search.js";
import { renderCompare } from "./compare.js";
import {
  ZIP_MIN_ZOOM,
  addAreaLayers,
  addPinnedLayer,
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
  setLayers,
  setPinned,
  setSelected,
  zipLayerShown,
} from "./map.js";
import { renderDetail } from "./panel.js";
import { createSheet } from "./sheet.js";
import { computeView } from "./render.js";
import { areaAttribution, renderFooterBuild, renderSources } from "./sources.js";
import { initSite } from "./site.js";
import { MAX_COMPARE, createStore, initialState, isZip } from "./state.js";

const SITE = __SITE__;
const site = initSite();

// Interface wording that describes no data (D29).
const NOTICE_TEXT = { more: "What's this?", less: "Show less" };
const COPY_TEXT = { copied: "Link copied", failed: "Copy the address from the browser bar" };

// C25: the notice's first sentence names the standard. On a phone the rest opens from a
// button; on a wider screen the whole notice shows and the button is hidden.
function renderNotice(el, text) {
  const cut = text.indexOf(". ");
  const lead = cut < 0 ? text : text.slice(0, cut + 1);
  const rest = cut < 0 ? "" : text.slice(cut + 2);
  const expanded = el.classList.contains("expanded");
  const leadSpan = document.createElement("span");
  leadSpan.textContent = lead;
  const parts = [leadSpan];
  if (rest) {
    const restSpan = document.createElement("span");
    restSpan.className = "notice-rest";
    restSpan.id = "notice-rest";
    restSpan.textContent = ` ${rest}`;
    const more = document.createElement("button");
    more.type = "button";
    more.className = "notice-more";
    more.setAttribute("aria-controls", "notice-rest");
    more.setAttribute("aria-expanded", String(expanded));
    more.textContent = expanded ? NOTICE_TEXT.less : NOTICE_TEXT.more;
    parts.push(restSpan, more);
  }
  el.replaceChildren(...parts);
}

// C27: interface wording for the ZIP view that describes no data (D29).
const ZIP_TEXT = {
  zoom: "Zoom in to see ZIP codes. Farther out, the map shows Military Housing Areas.",
  loading: "Loading ZIP codes…",
  failed: "The ZIP code values did not load. Check the connection, then choose ZIP code again.",
  mismatch: "The ZIP code values come from a different build than the map, so they were not used. Reload the page.",
};

// Two causes share the error screen, each with its own explanation: files from different
// builds (ICD 9, must 6), and anything else that stops the map, such as a file that did
// not load or a browser without WebGL.
function showError(detail, cause = "load") {
  for (const id of ["map", "map-problem", "jump", "controls", "notice", "map-card", "panel", "search"]) {
    const el = document.getElementById(id);
    if (el) el.hidden = true;
  }
  document.getElementById("error").hidden = false;
  document.getElementById(cause === "contract" ? "error-contract" : "error-load").hidden = false;
  document.getElementById("error-detail").textContent = detail;
  document.documentElement.dataset.state = "error";
}

async function start() {
  // The basemap style loads alongside the data files (X9). A failure surfaces when the map
  // awaits it, after the contract gate.
  const style = basemapStyle(SITE.basemapPath, SITE.basemapUrl);
  style.catch(() => {});
  const { files, manifest } = await loadFiles(SITE.dataPath, SITE.year);
  const problems = checkContract(files);
  if (!problems.length) problems.push(...checkManifest(manifest, files.ui.build_id));
  if (problems.length) {
    showError(problems.join("\n"), "contract");
    return;
  }

  const { ui } = files;
  // C17: a link opens the view it names; set() checks every value it carries.
  const store = createStore(ui, stateFromHash(initialState(ui), location.hash));
  let areasAvailable = true;

  const map = await createMap({
    container: "map",
    areasUrl: SITE.areasUrl,
    areasAttribution: areaAttribution(ui),
    style,
    workerPath: SITE.workerPath,
    // The tiles come from their own host. If it cannot be reached the map has no areas to
    // colour, and without this notice the page would show an empty map with no reason.
    onAreasUnavailable: () => {
      areasAvailable = false;
      document.getElementById("map-problem").hidden = false;
      document.documentElement.dataset.state = "areas-unavailable";
    },
  });
  followTheme(map);
  // Both colour scales share one set of colours (D27), so the paint never changes.
  addAreaLayers(map, { colors: ui.metrics[ui.default_metric].colors, noDataColor: ui.no_data_color });
  addSelectionLayer(map);
  addPinnedLayer(map);

  const controlsRoot = document.getElementById("controls");
  const noticeEl = document.getElementById("notice");
  const legendEl = document.getElementById("legend");
  const panelEl = document.getElementById("panel");
  // On a phone the panel is a bottom sheet that can be lowered without closing it.
  const sheet = createSheet(panelEl);
  const updateControls = createControls(controlsRoot, ui, store);
  controlsRoot.hidden = false;
  noticeEl.hidden = false;
  document.getElementById("map-card").hidden = false;
  // C20: the credits sit in the map card, in place of MapLibre's attribution box. Both
  // strings are this site's own (map.js, sources.js), with every B21 value escaped.
  document.getElementById("credits").innerHTML = `${BASEMAP_ATTRIBUTION} · ${areaAttribution(ui)}`;
  noticeEl.addEventListener("click", (event) => {
    const more = event.target.closest(".notice-more");
    if (!more) return;
    const open = noticeEl.classList.toggle("expanded");
    more.setAttribute("aria-expanded", String(open));
    more.textContent = open ? NOTICE_TEXT.less : NOTICE_TEXT.more;
  });

  let classes = new Map();
  let zipClasses = new Map();
  let shown = null;
  const locate = (code) =>
    (isZip(code)
      ? showArea(map, SITE.zipBoundsPath, code, panelEl, 11)
      : showArea(map, SITE.boundsPath, code, panelEl)
    ).catch((error) => console.warn(`Bounds: ${error.message}`));

  // C27: the ZIP view's values (B36) and tiles (B35) load only once they are needed: when the
  // reader comes close enough to see ZIP codes, or a ZIP code is open, pinned or searched for.
  // The map opens on the ZIP view (D37) at a zoom that shows MHAs, so the first load fetches
  // neither and stays inside the X9 byte budget.
  const zipHint = document.getElementById("zip-hint");
  const needsZipGrid = (state) =>
    state.geography === "zip" &&
    (map.getZoom() >= ZIP_MIN_ZOOM - 1 || isZip(state.selected) || state.compare.some(isZip));
  let zipLoading = null;
  let zipProblem = null;
  function updateZipHint() {
    const state = store.get();
    let text = null;
    if (state.geography === "zip") {
      if (zipProblem) text = zipProblem;
      else if (map.getZoom() < ZIP_MIN_ZOOM) text = ZIP_TEXT.zoom;
      else if (!files.zipgrid) text = ZIP_TEXT.loading;
    }
    zipHint.hidden = text === null;
    zipHint.textContent = text ?? "";
    document.documentElement.dataset.zip = files.zipgrid ? "ready" : zipProblem ? "failed" : zipLoading ? "loading" : "off";
  }
  function ensureZipGrid() {
    if (files.zipgrid || zipLoading) return zipLoading;
    zipProblem = null;
    addZipLayers(map, {
      zipsUrl: SITE.zipsUrl,
      attribution: areaAttribution(ui),
      colors: ui.metrics[ui.default_metric].colors,
      noDataColor: ui.no_data_color,
    });
    zipLoading = fetch(`${SITE.dataPath}/zipgrid_${SITE.year}.json`)
      .then((response) => {
        if (!response.ok) throw new Error(`zipgrid_${SITE.year}.json: HTTP ${response.status}`);
        return response.json();
      })
      .then((doc) => {
        // ICD 9, must 6: a ZIP grid from another build is refused.
        if (checkZipFile(doc, ui.build_id, "zipgrid").length) {
          zipProblem = ZIP_TEXT.mismatch;
          return;
        }
        files.zipgrid = doc;
        const { selected, compare } = store.get();
        setSelected(map, selected, null);
        setPinned(map, compare, []);
        store.setZipLookup((zip) => doc.zips[zip]?.area);
      })
      .catch((error) => {
        console.warn(`ZIP grid: ${error.message}`);
        zipProblem = ZIP_TEXT.failed;
        zipLoading = null;
      })
      .finally(updateZipHint);
    updateZipHint();
    return zipLoading;
  }
  map.on("zoomend", () => {
    if (needsZipGrid(store.get())) ensureZipGrid();
    updateZipHint();
  });

  function render(state, previous = null) {
    if (needsZipGrid(state)) ensureZipGrid();
    const view = computeView(files, state);
    classes = applyClasses(map, view.classes, classes);
    if (view.zipClasses) zipClasses = applyZipClasses(map, view.zipClasses, zipClasses);
    if (!previous || previous.selected !== state.selected) setSelected(map, state.selected, previous?.selected ?? null);
    if (!previous || previous.compare !== state.compare) setPinned(map, state.compare, previous?.compare ?? []);
    setLayers(map, { geography: view.zipClasses ? "zip" : "mha" });
    updateZipHint();
    updateControls(state, view.standardView);
    renderNotice(noticeEl, view.notice);
    noticeEl.classList.toggle("off-standard", !view.standardView);
    renderLegend(legendEl, ui, view.scale);
    // One panel holds the selected area's detail (C11) above the comparison (C12), so an
    // area just clicked is always in view.
    const sections = [
      renderDetail(files, state, view.selected, view.scales, view.selectedArea),
      renderCompare(files, state, view.compared, view.scales),
    ].filter(Boolean);
    // Keep the reader's place, and keyboard focus on the same button, when the panel is
    // rebuilt.
    const scroll = panelEl.scrollTop;
    const focused = panelEl.contains(document.activeElement) ? document.activeElement : null;
    panelEl.replaceChildren(...(sections.length ? [sheet.handle, ...sections] : []));
    panelEl.scrollTop = scroll;
    if (focused?.matches("button")) {
      const same = [...panelEl.querySelectorAll("button")].find(
        (button) => button.className === focused.className && button.dataset.code === focused.dataset.code,
      );
      (same ?? panelEl.querySelector("button:not(.sheet-handle)"))?.focus();
    }
    panelEl.hidden = sections.length === 0;
    panelEl.setAttribute("aria-label", sections.map((section) => section.querySelector("h2").textContent).join(", "));
    document.body.classList.toggle("panel-open", !panelEl.hidden);
    sheet.sync();
    // C17: the address follows the selection.
    writeHash(state);
    shown = view;
  }

  store.subscribe((state, previous) => render(state, previous));
  render(store.get());
  // A link that names an area opens on it.
  if (store.get().selected !== null) locate(store.get().selected);
  // An address edited by hand, or a link followed from the same page.
  window.addEventListener("hashchange", () => {
    const before = store.get().selected;
    const { state } = store.set(stateFromHash(initialState(ui), location.hash));
    if (state.selected !== null && state.selected !== before) locate(state.selected);
  });

  // C15: ZIP search, in the header.
  const searchEl = document.getElementById("search");
  createSearch(searchEl, {
    ui,
    url: `${SITE.dataPath}/zips_${SITE.year}.json`,
    // C28: in the ZIP view, a ZIP code it draws opens on its own; any other opens its area.
    onFound: async (code, zip) => {
      if (store.get().geography === "zip") await ensureZipGrid();
      const target = store.get().geography === "zip" && files.zipgrid?.zips[zip] ? zip : code;
      store.set({ selected: target });
      locate(target);
    },
  });
  searchEl.hidden = false;
  // On a phone the search opens from the header's search button.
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
    const button = event.target.closest("[data-action]");
    if (!button) return;
    const { action, code } = button.dataset;
    const { compare } = store.get();
    if (action === "close") store.set({ selected: null });
    else if (action === "pin") {
      // Pinning the second area completes the comparison, which then has the panel to itself.
      const next = [...compare, code];
      store.set(next.length === MAX_COMPARE ? { compare: next, selected: null } : { compare: next });
    }
    else if (action === "unpin") store.set({ compare: compare.filter((pinned) => pinned !== code) });
    else if (action === "clear-compare") store.set({ compare: [] });
  });
  document.addEventListener("keydown", (event) => {
    // The open sources dialog and the phone menu handle their own Escape.
    if (document.getElementById("sources").open || site.isOpen()) return;
    if (event.key === "Escape" && store.get().selected !== null) store.set({ selected: null });
  });

  // C20: the footer and the sources dialog.
  const footerBuild = document.getElementById("footer-build");
  const sourcesDialog = document.getElementById("sources");
  renderFooterBuild(footerBuild, ui, manifest);
  renderSources(sourcesDialog, ui, manifest);
  // C19: the current view as CSV.
  const exportButton = document.createElement("button");
  exportButton.type = "button";
  exportButton.className = "footer-export";
  exportButton.dataset.action = "export-csv";
  exportButton.textContent = EXPORT_LABEL;
  footerBuild.querySelector(".footer-about").after(exportButton);
  async function exportCsv() {
    // The ZIP view's file needs B36, which may not have loaded at a national zoom.
    if (store.get().geography === "zip") await ensureZipGrid();
    // Without B36 (it did not load) the file holds the areas, and is named for them.
    const state = files.zipgrid ? store.get() : { ...store.get(), geography: "mha" };
    download(toCsv(files, state), fileName(ui, state));
  }
  footerBuild.addEventListener("click", async (event) => {
    if (event.target.closest("[data-action=open-sources]")) sourcesDialog.showModal();
    if (event.target.closest("[data-action=export-csv]")) await exportCsv();
  });
  // The phone menu's actions for the current view.
  document.getElementById("site-menu").addEventListener("click", async (event) => {
    if (event.target.closest("[data-action=export-csv]")) await exportCsv();
    const copy = event.target.closest("[data-action=copy-link]");
    if (copy) {
      const label = copy.querySelector("[data-copy-label]");
      const before = label.textContent;
      try {
        await navigator.clipboard.writeText(location.href);
        label.textContent = COPY_TEXT.copied;
      } catch {
        label.textContent = COPY_TEXT.failed;
      }
      setTimeout(() => (label.textContent = before), 2500);
    }
  });
  sourcesDialog.addEventListener("click", (event) => {
    // A click on the close button, or on the backdrop outside the dialog box, closes it.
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
    standardView: () => shown.standardView,
    featureState: (code) => map.getFeatureState({ source: "areas", sourceLayer: "areas", id: code }),
    zipClassOf: (zip) => zipClasses.get(zip),
    zipFeatureState: (zip) => map.getFeatureState({ source: "zips", sourceLayer: "zips", id: zip }),
    zipLayerShown: () => zipLayerShown(map),
    renderedZips: () => (map.getLayer("zip-fill") ? map.queryRenderedFeatures({ layers: ["zip-fill"] }).length : 0),
    zoomTo: (center, zoom) => map.jumpTo({ center, zoom }),
    bounds: () => map.getBounds().toArray(),
    pointOf: (lngLat) => {
      const point = map.project(lngLat);
      return [point.x, point.y];
    },
    center: () => [...map.getCenter().toArray(), map.getZoom()],
    moving: () => map.isMoving(),
    idle: () => map.loaded() && !map.isMoving(),
    nextIdle: () => new Promise((resolve) => map.once("idle", resolve)),
    renderedAreas: () => map.queryRenderedFeatures({ layers: ["area-fill"] }).length,
    layerOrder: () => map.getLayersOrder(),
    basemapFeatures: (sourceLayer) => map.querySourceFeatures("basemap", { sourceLayer }).length,
    attribution: () => document.getElementById("credits").textContent,
    theme: () => map.getGlobalState().theme,
  };
}

start().catch((error) => showError(error.message));
