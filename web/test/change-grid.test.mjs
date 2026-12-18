// P4.9 (ICD 5d.4): the browser's year-over-year view equals the pipeline's reference
// (contract.change_view, zip_change_view) for every view grid_golden.py writes, every field.
// Skipped for a build with no change files (the 2026 build).

import assert from "node:assert/strict";
import { createReadStream, existsSync, readFileSync } from "node:fs";
import { createInterface } from "node:readline";
import test from "node:test";
import { changeView, zipChangeView } from "../src/change-grid.js";
import { YEAR } from "./site.mjs";

const url = (path) => new URL(path, import.meta.url);
const delivered = (name) => url(`../../delivery/${YEAR}/${name}`);
const HAS_CHANGE = existsSync(delivered(`change_${YEAR}.json`));
const skip = !HAS_CHANGE && `delivery/${YEAR} has no change files`;
const read = (name) => JSON.parse(readFileSync(delivered(name)));

function compare(actual, expected, label) {
  for (const [field, value] of Object.entries(expected)) {
    if (value !== null && typeof value === "object" && !Array.isArray(value)) {
      assert.ok(actual[field] && typeof actual[field] === "object", `${label}: ${field} missing`);
      compare(actual[field], value, `${label} ${field}`);
    } else if (field === "caveats") {
      assert.deepEqual([...actual.caveats].sort(), [...value].sort(), `${label}: caveats`);
    } else {
      assert.equal(actual[field], value, `${label}: ${field}`);
    }
  }
}

async function eachLine(path, visit) {
  assert.ok(existsSync(path), "reference file missing: run `make web-golden`");
  let n = 0;
  for await (const line of createInterface({ input: createReadStream(path) })) {
    visit(JSON.parse(line));
    n += 1;
  }
  return n;
}

test("every change view matches contract.change_view (P4.9)", { skip }, async () => {
  const grid = read(`grid_${YEAR}.json`);
  const change = read(`change_${YEAR}.json`);
  const views = await eachLine(url("./.golden/change.jsonl"), ([code, rank, dependents, homeType, mode, expected]) => {
    compare(changeView(grid, change, code, rank, dependents, homeType, mode), expected, `${code} ${rank} ${dependents} ${homeType} ${mode}`);
  });
  assert.equal(views, Object.keys(grid.areas).length * 23 * 2 * 7 * 2);
});

test("every reference ZIP change view matches contract.zip_change_view (P4.9)", { skip }, async () => {
  const grid = read(`grid_${YEAR}.json`);
  const zipgrid = read(`zipgrid_${YEAR}.json`);
  const change = read(`change_${YEAR}.json`);
  const zipchange = read(`zipchange_${YEAR}.json`);
  const zips = Object.keys(zipgrid.zips).length;
  const full = Math.ceil(zips / 50);
  const views = await eachLine(url("./.golden/zipchange.jsonl"), ([zip, rank, dependents, homeType, mode, expected]) => {
    compare(zipChangeView(grid, zipgrid, change, zipchange, zip, rank, dependents, homeType, mode), expected, `${zip} ${rank} ${dependents} ${homeType} ${mode}`);
  });
  assert.equal(views, full * 23 * 2 * 7 * 2 + (zips - full) * 2 * 2);
});

test("rate effect + market effect = change in adequacy, apart from rounding (ICD 5d.4)", { skip }, async () => {
  const grid = read(`grid_${YEAR}.json`);
  const change = read(`change_${YEAR}.json`);
  let worst = 0;
  let checked = 0;
  for (const code of Object.keys(change.areas)) {
    for (const rank of grid.ranks) {
      for (const mode of ["rent", "buy"]) {
        const v = changeView(grid, change, code, rank, "with", "standard", mode);
        if (v.adequacy_change === null) continue;
        worst = Math.max(worst, Math.abs(v.rate_effect + v.market_effect - v.adequacy_change));
        checked += 1;
      }
    }
  }
  assert.ok(checked > 1000, `only ${checked} views had an adequacy change`);
  assert.ok(worst <= 2e-4 + 1e-12, `worst miss ${worst}`);
});
