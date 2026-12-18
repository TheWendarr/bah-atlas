// P4.9: the comparison page's state. One object, every change through set(), which checks
// it against the lists in B21 and tells subscribers, as state.js does for the map.
//
// `view` is one of B21's change views (ICD 6.5): the BAH change in dollars or percent, the
// current year's adequacy, or the change in adequacy. There is no comparison of pinned
// places on this page. In the ZIP view the open place may be a ZIP code; whether it is one
// of the delivered ZIP codes is known once B36 has loaded (setZipLookup), as on the map.

import { isZip } from "./state.js";

// The address keys (permalink.js): the map's, with `show` naming the change view.
export const CHANGE_KEYS = [
  ["rank", "rank"],
  ["dependents", "dep"],
  ["homeType", "home"],
  ["mode", "mode"],
  ["view", "show"],
  ["geography", "geo"],
  ["selected", "area"],
];

// The views that measure BAH alone: home type and housing do not change them.
export const BAH_VIEWS = new Set(["bah_change_usd", "bah_change_pct"]);

export function initialChangeState(ui) {
  return {
    rank: ui.grid.default_rank,
    dependents: ui.grid.default_dependents,
    homeType: ui.grid.default_home_type,
    mode: ui.modes[0].id,
    view: ui.change.default_view,
    selected: null,
    geography: ui.grid.default_geography ?? "mha",
  };
}

const ids = (list) => list.map((item) => item.id);

// What a place id stands for now, as in state.js: the id, a ZIP code's area outside the ZIP
// view (once B36 is known), or null.
function place(ui, id, geography, zipArea) {
  if (typeof id !== "string") return null;
  if (id in ui.areas) return id;
  if (!isZip(id)) return null;
  if (geography === "zip") return zipArea ? (zipArea(id) ? id : null) : id;
  return zipArea?.(id) ?? null;
}

export function validateChange(ui, state, zipArea = null) {
  const next = { ...state };
  const corrected = [];
  const keep = (field, allowed, fallback) => {
    if (!allowed.includes(next[field])) {
      next[field] = fallback;
      corrected.push(field);
    }
  };
  keep("rank", ids(ui.grid.ranks), ui.grid.default_rank);
  keep("dependents", ids(ui.grid.dependents), ui.grid.default_dependents);
  keep("homeType", ids(ui.grid.home_types), ui.grid.default_home_type);
  keep("mode", ids(ui.modes), ui.modes[0].id);
  keep("view", ids(ui.change.views), ui.change.default_view);
  keep("geography", ids(ui.grid.geographies ?? [{ id: "mha" }]), ui.grid.default_geography ?? "mha");
  if (next.selected !== null) {
    const id = place(ui, next.selected, next.geography, zipArea);
    if (id !== next.selected) {
      next.selected = id;
      corrected.push("selected");
    }
  }
  return { state: next, corrected };
}

export function createChangeStore(ui, start = initialChangeState(ui)) {
  let zipArea = null;
  let state = validateChange(ui, start).state;
  const listeners = new Set();
  return {
    get: () => state,
    setZipLookup(lookup) {
      zipArea = lookup;
      return this.set({});
    },
    set(patch) {
      const result = validateChange(ui, { ...state, ...patch }, zipArea);
      const previous = state;
      state = result.state;
      for (const listener of listeners) listener(state, previous, result.corrected);
      return result;
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
}
