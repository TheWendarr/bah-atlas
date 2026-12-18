// P4.8: every number the "What changed in 2027" note on methodology.html quotes by hand
// must equal docs/evidence/change_2027.md (B40, `make change-evidence`). A new run that changes
// one fails here until the note is updated. The page writes signs and units in words ("fell by
// 1.6 points", "12%"), so each key states how its figure is read from the report.

import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { test } from "node:test";

const PAGE = readFileSync(new URL("../methodology.html", import.meta.url), "utf8");
const REPORT_URL = new URL("../../docs/evidence/change_2027.md", import.meta.url);
const skip = !existsSync(REPORT_URL) && "docs/evidence/change_2027.md is not in this checkout";
const REPORT = skip ? "" : readFileSync(REPORT_URL, "utf8");

const number = (text) => Number(String(text).replace(/[+,%\s]|pts|points/g, "").replace("−", "-"));

function part(start, end = null) {
  const from = REPORT.indexOf(start);
  assert.ok(from >= 0, `change_2027.md has no "${start}"`);
  const rest = REPORT.slice(from);
  const to = end ? rest.indexOf(end, start.length) : -1;
  return to < 0 ? rest : rest.slice(0, to);
}

function match(text, pattern, what) {
  const m = text.match(pattern);
  assert.ok(m, `change_2027.md: ${what} not in the expected form`);
  return m;
}

// The cells of the table row whose first cells are `lead`.
function row(text, ...lead) {
  for (const line of text.split("\n")) {
    const cells = line.split("|").slice(1, -1).map((cell) => cell.trim());
    if (lead.every((value, i) => cells[i] === value)) return cells;
  }
  assert.fail(`change_2027.md has no row ${lead.join(" | ")}`);
}

function evidence() {
  const e1 = match(part("## E1."), /Across (\d+) MHAs.*?\((\d+) rates\): mean change ([+\-\d.]+%), median ([+\-\d.]+%); (\d+) rates went down, in (\d+) MHAs/s, "E1 sentence");
  const rent = part("### Rent index (ZORI)", "### Home value index");
  const value = part("### Home value index (ZHVI)", "## E1.");
  const rentCount = match(rent, /Of (\d+) MHAs with a value in both windows, (\d+) have a composition effect/, "E0 rent counts");
  const e2 = row(part("## E2."), "Standard home's rent (pipeline)");
  const e3 = part("## E3.");
  const [e5Rent, o3Rent, e5Buy] = [row(e3, "e5_dep", "rent"), row(e3, "o3_dep", "rent"), row(e3, "e5_dep", "buy")];
  const below = (cells) => cells[3].split("→").map(number);
  const e4 = part("## E4.");
  const kept = match(e4, /(\d+) of (\d+) MHAs keep their class/, "E4 LISA sentence");
  return {
    "e1-areas": number(e1[1]),
    "e1-rates": number(e1[2]),
    "e1-mean": number(e1[3]),
    "e1-median": number(e1[4]),
    "e1-fell": number(e1[5]),
    "e1-fell-areas": number(e1[6]),
    "e0-rent-both": number(rentCount[1]),
    "e0-rent-flagged": number(rentCount[2]),
    "e0-rent-median": number(row(rent, "Median change")[2]),
    "e0-value-median": number(row(value, "Median change")[2]),
    // The note says "fell by" and "took away", so it quotes the size of a negative change.
    "e3-e5-rent-change": Math.abs(number(e5Rent[7])),
    "e3-e5-rent-rate": number(e5Rent[8]),
    "e3-e5-rent-market": Math.abs(number(e5Rent[9])),
    "e3-e5-rent-below-before": below(e5Rent)[0],
    "e3-e5-rent-below-now": below(e5Rent)[1],
    "e3-o3-rent-below-before": below(o3Rent)[0],
    "e3-o3-rent-below-now": below(o3Rent)[1],
    "e3-e5-buy-change": number(e5Buy[7]),
    "e3-e5-buy-below-before": below(e5Buy)[0],
    "e3-e5-buy-below-now": below(e5Buy)[1],
    "e2-slope": number(e2[2]),
    // R² quoted as a whole percent.
    "e2-r2": Math.round(number(e2[5]) * 100),
    "e4-bah-moran": number(row(e4, "BAH change, E-5 with dependents")[2]),
    "e4-adequacy-moran": number(row(e4, "Change in adequacy, E-5 rent")[2]),
    "e4-kept": number(kept[1]),
    "e4-kept-of": number(kept[2]),
  };
}

const quoted = [...PAGE.matchAll(/data-evidence="change_2027\.md#([^"]+)">([^<]*)</g)].map(([, key, text]) => ({ key, text }));

test("the 2027 note quotes numbers from the change evidence", () => {
  assert.ok(quoted.length >= 20, `found ${quoted.length}`);
});

test("every number the 2027 note quotes equals the change evidence (B40)", { skip }, () => {
  const values = evidence();
  for (const { key, text } of quoted) {
    assert.ok(key in values, `methodology.html quotes ${key}, which this test does not read from change_2027.md`);
    assert.equal(number(text), values[key], key);
  }
  assert.deepEqual(new Set(quoted.map(({ key }) => key)), new Set(Object.keys(values)));
});
