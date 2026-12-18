// P4.9: the comparison page's detail panel for one place. The year before and this year
// side by side with the change, the split of the change in adequacy into the new rates and
// local costs, and the change caveats. Every figure comes from the change view; status and
// caveat texts come from B21's change block, side statuses from B21's map statuses.

import { fill, changeCaveats, pageValues, placeName } from "./change-render.js";
import { BAH_VIEWS } from "./change-state.js";
import { percent, points, signedPercent, signedUsd, usd } from "./format.js";
import { labelOf } from "./notice.js";
import { contextLine, element } from "./panel.js";
import { isZip } from "./state.js";

// Interface wording that describes no data (D29).
const UI = {
  close: "Close",
  bah: "Monthly BAH",
  share: "Member cost share",
  cost: "Local monthly cost",
  change: "Change",
  notes: "About this comparison",
  inArea: (name) => `In ${name}`,
  onMap: (year) => `Open on the ${year} map`,
  split: "Where the change in adequacy came from",
};

function row(label, cells, field, chosen) {
  const tr = element("tr", chosen ? "chosen" : "");
  tr.dataset.field = field;
  const th = element("th", "", label);
  th.scope = "row";
  tr.append(th, ...cells.map((text, index) => element("td", index === 2 ? "change" : "", text)));
  return tr;
}

// The table: one row per figure, the year before, this year and the change.
function changeTable(files, state, cv) {
  const { ui } = files;
  const values = pageValues(ui);
  const base = cv.base;
  const cur = cv.current;
  const table = element("table", "panel-table change-table");
  const head = element("thead");
  const headRow = element("tr");
  headRow.append(element("th"), element("th", "", String(values.base_year)), element("th", "", String(values.year)), element("th", "", UI.change));
  head.append(headRow);
  const body = element("tbody");
  const pct = cv.bah_change_pct === null ? "" : ` (${signedPercent(cv.bah_change_pct)})`;
  body.append(
    row(UI.bah, [usd(base?.bah_monthly), usd(cur.bah_monthly), cv.bah_change_usd === null ? "—" : `${signedUsd(cv.bah_change_usd)}${pct}`], "bah", BAH_VIEWS.has(state.view)),
  );
  // BAH alone: a ZIP code in a County Cost Group, or a place with no year before to compare.
  if (cv.status === "bah_only") {
    table.append(head, body);
    return table;
  }
  const shareChange = base && base.cost_share_monthly !== null && cur.cost_share_monthly !== null
    ? signedUsd(cur.cost_share_monthly - base.cost_share_monthly)
    : "—";
  const costChange = base && base.cost_monthly !== null && cur.cost_monthly !== null
    ? signedUsd(Math.round(cur.cost_monthly - base.cost_monthly))
    : "—";
  body.append(
    row(UI.share, [usd(base?.cost_share_monthly), usd(cur.cost_share_monthly), shareChange], "share", false),
    row(UI.cost, [usd(base?.cost_monthly), usd(cur.cost_monthly), costChange], "cost", false),
    row(
      ui.metrics.adequacy_ratio.short_label,
      [percent(base?.adequacy_ratio), percent(cur.adequacy_ratio), points(cv.adequacy_change)],
      "adequacy",
      !BAH_VIEWS.has(state.view),
    ),
    row(ui.metrics.design_gap_usd.short_label, [signedUsd(base?.design_gap_usd), signedUsd(cur.design_gap_usd), signedUsd(cv.gap_change_usd)], "gap", false),
  );
  table.append(head, body);
  return table;
}

// The rate effect and the market effect, each as a bar from zero, so the reader sees which
// way each pushed and by how much. They add up to the change in adequacy (ICD 5d.4).
function splitBars(ui, cv, colors) {
  if (cv.rate_effect === null || cv.market_effect === null) return null;
  const labels = ui.change.labels;
  const largest = Math.max(Math.abs(cv.rate_effect), Math.abs(cv.market_effect), 0.01);
  const box = element("div", "change-split");
  box.append(element("p", "change-split-title", UI.split));
  for (const [key, value] of [["rate_effect", cv.rate_effect], ["market_effect", cv.market_effect]]) {
    const line = element("div", "change-split-row");
    line.dataset.effect = key;
    const track = element("span", "change-split-track");
    track.setAttribute("aria-hidden", "true");
    const bar = element("span", value < 0 ? "change-split-bar down" : "change-split-bar up");
    bar.style.width = `${(50 * Math.abs(value)) / largest}%`;
    bar.style.background = value < 0 ? colors[1] : colors[colors.length - 2];
    track.append(bar);
    line.append(element("span", "change-split-label", labels[key]), track, element("span", "change-split-value", points(value)));
    box.append(line);
  }
  return box;
}

function statusNote(text, status, values, attribute) {
  const box = element("div", "panel-status");
  box.dataset[attribute] = status;
  box.append(element("strong", "", fill(text.label, values)), element("p", "", fill(text.text, values)));
  return box;
}

export function renderChangeDetail(files, state, views, mapHref) {
  const code = state.selected;
  if (code === null || views === null) return null;
  const { ui } = files;
  const cv = views[state.mode];
  const values = pageValues(ui);

  const section = element("section", "panel-detail");
  section.setAttribute("aria-labelledby", "panel-title");
  const head = element("div", "panel-head");
  const title = element("h2", "", placeName(ui, code));
  title.id = "panel-title";
  const close = element("button", "panel-close", "×");
  close.type = "button";
  close.setAttribute("aria-label", UI.close);
  close.dataset.action = "close";
  head.append(title, close);
  section.append(head);
  if (isZip(code)) section.append(element("p", "panel-area", UI.inArea(placeName(ui, cv.area))));
  const context = BAH_VIEWS.has(state.view)
    ? [labelOf(ui.grid.ranks, state.rank), labelOf(ui.grid.dependents, state.dependents)].join(" · ")
    : `${contextLine(ui, state)} · ${labelOf(ui.modes, state.mode)}`;
  section.append(element("p", "panel-context", context));

  if (cv.status !== "ok") section.append(statusNote(ui.change.statuses[cv.status], cv.status, values, "changeStatus"));
  section.append(changeTable(files, state, cv));

  // A side with no measure says why, in the map's own words (no rent index, no benchmark).
  for (const [year, side] of [[values.base_year, cv.base], [values.year, cv.current]]) {
    if (!side || side.status === "ok" || cv.status === "bah_only" || cv.status === "regrouped" || cv.status === "no_rate") continue;
    const text = ui.statuses[side.status];
    if (!text) continue;
    const note = statusNote(text, side.status, values, "status");
    note.dataset.year = String(year);
    note.firstChild.prepend(`${year}: `);
    section.append(note);
  }

  const split = splitBars(ui, cv, ui.change.metrics.adequacy_change.colors);
  if (split) section.append(split);

  const caveats = changeCaveats(files, code, cv);
  if (caveats.length) {
    const details = element("details", "panel-caveats");
    details.open = true;
    details.append(element("summary", "", UI.notes));
    for (const { id, values: own } of caveats) {
      const { title: name, text } = ui.change.caveats[id];
      const item = element("div", "panel-caveat");
      item.dataset.caveat = id;
      const all = { ...values, ...own };
      item.append(element("strong", "", fill(name, all)), element("p", "", fill(text, all)));
      details.append(item);
    }
    section.append(details);
  }

  const link = element("a", "change-map-link", UI.onMap(values.year));
  link.href = mapHref;
  section.append(link);
  return section;
}
