// P4.9: the comparison page's controls. The map's controls (controls.js) with the change
// views in place of the map's metrics: native <select> and radio inputs, labels from B21.
// Home type and housing change only the adequacy views, which B21's applies_text says
// under them while a BAH view is shown.

import { fill, pageValues } from "./change-render.js";
import { BAH_VIEWS } from "./change-state.js";
import { labelOf } from "./notice.js";

const UI = { edit: "Change", done: "Done" };

function select(id, title, options) {
  const wrap = document.createElement("label");
  wrap.className = "control";
  wrap.htmlFor = id;
  const caption = document.createElement("span");
  caption.className = "control-title";
  caption.textContent = title;
  const input = document.createElement("select");
  input.id = id;
  for (const { id: value, label } of options) input.add(new Option(label, value));
  wrap.append(caption, input);
  return { wrap, input };
}

function modeGroup(title, modes) {
  const set = document.createElement("fieldset");
  set.className = "control control-mode";
  const legend = document.createElement("legend");
  legend.className = "control-title";
  legend.textContent = title;
  set.append(legend);
  const inputs = modes.map(({ id, label }) => {
    const option = document.createElement("label");
    option.className = "mode-option";
    const input = document.createElement("input");
    input.type = "radio";
    input.name = "mode";
    input.value = id;
    const text = document.createElement("span");
    text.textContent = label;
    option.append(input, text);
    set.append(option);
    return input;
  });
  return { wrap: set, inputs };
}

export function createChangeControls(root, ui, store) {
  const titles = ui.grid.titles;
  const values = pageValues(ui);
  const views = ui.change.views.map(({ id, label }) => ({ id, label: fill(label, values) }));
  const geographies = ui.grid.geographies ?? [];
  const view = select("view", titles.metric, views);
  const geography = geographies.length > 1 ? select("geography", titles.geography, geographies) : null;
  const rank = select("rank", titles.rank, ui.grid.ranks);
  const dependents = select("dependents", titles.dependents, ui.grid.dependents);
  const homeType = select("home-type", titles.home_type, ui.grid.home_types);
  const mode = modeGroup(titles.mode, ui.modes);
  const applies = document.createElement("p");
  applies.id = "applies";
  applies.className = "control-note";
  applies.textContent = ui.change.labels.applies_text;

  const chip = document.createElement("button");
  chip.type = "button";
  chip.className = "controls-chip";
  chip.setAttribute("aria-expanded", "false");
  chip.setAttribute("aria-controls", "controls-fields");
  const chipText = document.createElement("span");
  const chipAction = document.createElement("span");
  chipAction.className = "controls-chip-action";
  chip.append(chipText, chipAction);

  const fields = document.createElement("div");
  fields.id = "controls-fields";
  fields.className = "controls-fields";
  fields.append(view.wrap, ...(geography ? [geography.wrap] : []), rank.wrap, dependents.wrap, homeType.wrap, mode.wrap, applies);
  root.append(chip, fields);

  const setOpen = (open) => {
    root.classList.toggle("open", open);
    chip.setAttribute("aria-expanded", String(open));
    chipAction.textContent = open ? UI.done : UI.edit;
  };
  chip.addEventListener("click", () => setOpen(!root.classList.contains("open")));
  setOpen(false);

  view.input.addEventListener("change", () => store.set({ view: view.input.value }));
  geography?.input.addEventListener("change", () => store.set({ geography: geography.input.value }));
  rank.input.addEventListener("change", () => store.set({ rank: rank.input.value }));
  dependents.input.addEventListener("change", () => store.set({ dependents: dependents.input.value }));
  homeType.input.addEventListener("change", () => store.set({ homeType: homeType.input.value }));
  for (const input of mode.inputs) input.addEventListener("change", () => store.set({ mode: input.value }));

  return function update(state) {
    view.input.value = state.view;
    if (geography) geography.input.value = state.geography;
    rank.input.value = state.rank;
    dependents.input.value = state.dependents;
    homeType.input.value = state.homeType;
    for (const input of mode.inputs) input.checked = input.value === state.mode;
    const bahOnly = BAH_VIEWS.has(state.view);
    applies.hidden = !bahOnly;
    homeType.wrap.classList.toggle("control-idle", bahOnly);
    mode.wrap.classList.toggle("control-idle", bahOnly);
    if (bahOnly) homeType.input.setAttribute("aria-describedby", "applies");
    else homeType.input.removeAttribute("aria-describedby");
    chipText.textContent = [
      labelOf(views, state.view),
      ...(state.geography === "zip" ? [labelOf(geographies, state.geography)] : []),
      labelOf(ui.grid.ranks, state.rank),
      labelOf(ui.grid.dependents, state.dependents),
      ...(bahOnly ? [] : [labelOf(ui.grid.home_types, state.homeType), labelOf(ui.modes, state.mode)]),
    ].join(" · ");
  };
}
