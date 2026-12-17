// The year of the delivery the site is built from (web/site.config.json). The tests read that
// delivery, so moving the site to a new year moves them with it. about.test.mjs is the
// exception: the Methodology page quotes the 2026 research, so it reads delivery/2026.
import { readFileSync } from "node:fs";

export const YEAR = JSON.parse(readFileSync(new URL("../site.config.json", import.meta.url), "utf8")).year;

export const delivered = (name) =>
  JSON.parse(readFileSync(new URL(`../../delivery/${YEAR}/${name}`, import.meta.url), "utf8"));

// The class each area should show in the default view (E-5 with dependents, DoD standard home,
// first mode, default metric), from the pipeline's own values in B20 and the ICD section 6 rule
// (the number of breaks at or below the value; no value has no class, -1). Written here rather
// than imported from src/ so the browser code is checked against an independent reckoning.
// 2026: CO046 1.1486 -> 5, NC182 0.9213 -> 2, a County Cost Group -> -1.
export function defaultClasses(codes) {
  const ui = delivered(`ui_metadata_${YEAR}.json`);
  const payload = delivered(`payload_${YEAR}.json`);
  const mode = ui.modes[0].id;
  const breaks = ui.metrics[ui.default_metric].breaks;
  return codes.map((code) => {
    const value = payload.areas[code]?.[ui.default_profile]?.[mode]?.[ui.default_metric];
    return value === null || value === undefined ? -1 : breaks.filter((limit) => limit <= value).length;
  });
}

// The BAH rate a reader sees for an area in the default view, as the panel writes it ("$1,380").
export function defaultBah(code) {
  const ui = delivered(`ui_metadata_${YEAR}.json`);
  const payload = delivered(`payload_${YEAR}.json`);
  const bah = payload.areas[code][ui.default_profile][ui.modes[0].id].bah_monthly;
  return `$${bah.toLocaleString("en-US")}`;
}
