// C20: the Sources page. Every B21 source in a table grouped by who publishes it, with what
// it is used for, the period it covers in this build and its licence, plus the build that
// produced the data. Names, licences and periods come from B21 (ICD 9, must 7), so a new
// delivery changes them without a code change.

import "./pages.css";
import { checkContract } from "./contract.js";
import { formatWindow } from "./format.js";
import { element } from "./panel.js";
import { initSite } from "./site.js";
import { SOURCE_GROUPS, buildDate, sourcePeriods } from "./sources.js";

const SITE = __SITE__;

// Interface wording that describes no data (D29).
const UI = {
  error: "The list of sources could not be loaded.",
  source: "Source",
  usedFor: "Used for",
  covers: "Covers",
  terms: "Terms",
  none: "—",
  other: "Other",
  build: (id, date) => `Build ${id.slice(0, 8)}, data built ${date}.`,
  citation: (year, url) => `McGowan, W. (${year}). BAH Atlas, ${year} BAH rates. ${url}`,
};

function cell(label, text) {
  const td = element("td", "", text);
  td.dataset.label = label;
  return td;
}

export function renderSourcesTable(table, ui) {
  const periods = sourcePeriods(ui);
  const byId = new Map(ui.sources.map((source) => [source.id, source]));
  const placed = new Set(SOURCE_GROUPS.flatMap((group) => group.ids));
  const groups = [...SOURCE_GROUPS, { title: UI.other, ids: ui.sources.map((s) => s.id).filter((id) => !placed.has(id)) }];

  const thead = element("thead");
  const head = element("tr");
  for (const text of [UI.source, UI.usedFor, UI.covers, UI.terms]) {
    const th = element("th", "", text);
    th.scope = "col";
    head.append(th);
  }
  thead.append(head);

  const tbody = element("tbody");
  for (const group of groups) {
    const sources = group.ids.map((id) => byId.get(id)).filter(Boolean);
    if (!sources.length) continue;
    const row = element("tr", "group");
    const th = element("th", "", group.title);
    th.colSpan = 4;
    th.scope = "colgroup";
    row.append(th);
    tbody.append(row);
    for (const source of sources) {
      const tr = element("tr");
      tr.dataset.source = source.id;
      const name = element("td");
      const link = element("a", "", source.title);
      link.href = source.url;
      link.rel = "noopener noreferrer";
      name.append(link, element("span", "provider", source.provider));
      const period = periods[source.id];
      tr.append(name, cell(UI.usedFor, source.used_for), cell(UI.covers, period ? formatWindow(period) : UI.none), cell(UI.terms, source.license));
      tbody.append(tr);
    }
  }
  table.replaceChildren(thead, tbody);
}

async function start() {
  initSite();
  const [ui, manifest] = await Promise.all(
    [`ui_metadata_${SITE.year}.json`, `build_manifest_${SITE.year}.json`].map(async (name) => {
      const response = await fetch(`${SITE.dataPath}/${name}`);
      if (!response.ok) throw new Error(`${name}: HTTP ${response.status}`);
      return response.json();
    }),
  );
  const problems = checkContract({ ui });
  if (problems.length) throw new Error(problems.join(" "));
  renderSourcesTable(document.querySelector('[data-render="sources"]'), ui);
  document.querySelector('[data-render="geometry"]').replaceChildren(element("p", "", ui.geometry.method), element("p", "", ui.geometry.authority));
  // buildDate reads the manifest as contract.js wraps it.
  document.querySelector('[data-render="build"]').textContent = UI.build(ui.build_id, buildDate({ content: manifest }));
  document.querySelector('[data-render="citation"]').textContent = UI.citation(ui.bah_year, location.origin);
  document.documentElement.dataset.state = "ready";
}

start().catch((error) => {
  const box = document.getElementById("sources-error");
  box.textContent = `${UI.error} (${error.message})`;
  box.hidden = false;
  document.documentElement.dataset.state = "error";
});
