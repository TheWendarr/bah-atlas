// The year of the delivery the site is built from (web/site.config.json). The tests read that
// delivery, so moving the site to a new year moves them with it. about.test.mjs is the
// exception: the Methodology page quotes the 2026 research, so it reads delivery/2026.
import { readFileSync } from "node:fs";

export const YEAR = JSON.parse(readFileSync(new URL("../site.config.json", import.meta.url), "utf8")).year;
