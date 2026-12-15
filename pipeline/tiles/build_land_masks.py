#!/usr/bin/env python3
"""build_land_masks.py  (A17, A2 -> B37, served with the basemap style, C4)

The land polygons the basemap style uses to set the United States apart from its
neighbours (D39): the U.S. is drawn light and every other country dark, and place,
road and island labels are kept only inside the U.S.

Outputs (data/processed/; `make web-style` copies the two GeoJSON files into
web/public/basemap/):

  basemap_land_us.geojson       features by the `land` property, each with the
      index of its region `box`:
      box     one rectangle per part of the basemap region (CONUS, Alaska, Hawaii,
              Puerto Rico and the USVI, Guam and the CNMI, American Samoa), widened
              by BOX_MARGIN_DEG.
      us      U.S. land in that box: the 50 states, D.C. and the territories. Drawn
              light under the choropleth, and the exact test for whether a label is
              in the U.S.
      core    the part of `us` more than about 20 km from foreign land, with coarse
              outlines: a label wholly inside it is in the U.S.
      far     the part of the box more than about 50 km from U.S. land, with coarse
              outlines: a label wholly inside it is not in the U.S.
      The basemap style keeps a label where, for some box,  box and (core, or not
      far and us).  MapLibre re-projects every vertex of a `within` polygon for each
      feature it tests, so the five-vertex boxes send each label to its own region's
      polygons, the coarse polygons answer most labels there, and only labels near a
      land border pay for the exact test. The rule holds for lines as well as points:
      a line is `within` only when all of it is. The build checks that the shortcut
      and the exact test agree on a dense grid of points along every land border.
  basemap_land_foreign.geojson  every other country's land, drawn dark. Inside the
      basemap extract the OpenStreetMap earth layer (also dark) lies on top of it;
      outside the extract it carries the dark ground on to the edge of the map, so
      the extract's rectangle never shows as land ending in open water.
  basemap_land_manifest.json  inputs, hashes, settings and checks.

Sources: Natural Earth admin-0 countries (A17, public domain), pinned to one commit of
nvkelso/natural-earth-vector and checked against SHA-256, and the Census 2020 ZCTA
boundaries (A2) the areas themselves are built from.

How `us` is made:
  1. Natural Earth 1:10m U.S. land, grown by COAST_BUFFER_DEG and simplified coarsely.
     Water draws above it, so the overshoot at every coast is hidden, and the coarse
     coast keeps the vertex count down.
  2. Minus foreign land grown by FOREIGN_PULLBACK_DEG, so the coarse U.S. never
     reaches a foreign town. (Natural Earth's border can stray a kilometre from the
     real one: on the Rio Grande it falls north of downtown El Paso.)
  3. Plus every ZCTA within BORDER_DEG of foreign land, which puts each populated
     U.S. place back on the right side of the border, at the 1:500k accuracy of the
     choropleth itself.
  4. Clipped to config/basemap_region.geojson, where the basemap's water covers
     the overshoot.

Usage:
    python pipeline/tiles/build_land_masks.py            # make land-masks
    python pipeline/tiles/build_land_masks.py --offline  # use data/raw copies only
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pyogrio
import shapely
from shapely import make_valid, set_precision
from shapely.geometry import MultiPolygon, Point, Polygon, box, shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pipeline"))
from configpath import config_file  # noqa: E402
RAW = ROOT / "data" / "raw"
OUT_DIR = ROOT / "data" / "processed"
REGION = config_file("basemap_region.geojson")
ZCTA = RAW / "cb_2020_us_zcta520_500k.zip"  # A2

NE_COMMIT = "ca96624a56bd078437bca8184e78163e5039ad19"
NE_BASE = f"https://raw.githubusercontent.com/nvkelso/natural-earth-vector/{NE_COMMIT}/geojson"
NE_10M = "ne_10m_admin_0_countries.geojson"
NE_50M_LAKES = "ne_50m_admin_0_countries_lakes.geojson"
SOURCES = {
    NE_10M: "239eec57ac17f100a11e2536cffc56752c318b50ae765b0918ff7aab4ce8f255",
    NE_50M_LAKES: "b4c14911c7eec4a5d920b90294de6c16fdb078425b2caa6974a38a0b261f9667",
}

US_SOVEREIGN = "US1"  # Natural Earth SOV_A3 for the U.S. and its territories

# Degrees; one tenth of a degree is about 11 km north-south.
COAST_BUFFER_DEG = 0.2
COAST_TOLERANCE = 0.1
FOREIGN_PULLBACK_DEG = 0.01
FOREIGN_PULLBACK_TOLERANCE = 0.005
BORDER_DEG = 0.1  # ZCTAs this close to foreign land are added back exactly
BORDER_TOLERANCE = 0.003  # about 300 m
CORE_CLEARANCE_DEG = 0.2  # core stays this far from foreign land
CORE_TOLERANCE = 0.05
FAR_DEG = 0.45  # far begins this far from U.S. land
BOX_MARGIN_DEG = 1.0  # each region box widened by this; every U.S. label lies well inside one
FAR_TOLERANCE = 0.1
FOREIGN_TOLERANCE = 0.03
FOREIGN_MIN_AREA = 0.005  # square degrees; smaller islands lie inside the extract or out of sight
US_DIGITS = 4
FOREIGN_DIGITS = 3
GRID_STEP_DEG = 0.02  # spacing of the points the shortcut is checked on

# Places a few kilometres from a border, on each side: the label test must get them right.
US_PLACES = {
    "Washington, D.C.": (-77.04, 38.90),
    "Anchorage": (-149.90, 61.22),
    "Honolulu": (-157.86, 21.31),
    "San Juan": (-66.11, 18.47),
    "Hagatna, Guam": (144.75, 13.48),
    "Pago Pago": (-170.70, -14.28),
    "Seattle": (-122.33, 47.61),
    "Key West": (-81.78, 24.56),
    "Detroit": (-83.05, 42.33),
    "El Paso": (-106.49, 31.76),
    "Nogales, Arizona": (-110.94, 31.34),
    "Calexico": (-115.50, 32.68),
    "Laredo": (-99.49, 27.51),
    "Brownsville": (-97.50, 25.90),
    "Niagara Falls, New York": (-79.04, 43.09),
    "Sault Ste. Marie, Michigan": (-84.35, 46.50),
    "San Diego": (-117.16, 32.72),
}
FOREIGN_PLACES = {
    "Windsor, Ontario": (-83.03, 42.31),
    "Ciudad Juarez": (-106.44, 31.72),
    "Tijuana": (-117.02, 32.51),
    "Nogales, Sonora": (-110.94, 31.30),
    "Mexicali": (-115.47, 32.62),
    "Nuevo Laredo": (-99.51, 27.48),
    "Matamoros": (-97.50, 25.87),
    "Niagara Falls, Ontario": (-79.08, 43.09),
    "Sault Ste. Marie, Ontario": (-84.33, 46.52),
    "White Rock, British Columbia": (-122.80, 49.03),
    "Vancouver": (-123.12, 49.28),
    "Ottawa": (-75.70, 45.42),
    "Monterrey": (-100.31, 25.67),
}


def die(message: str) -> None:
    print(f"build_land_masks: {message}", file=sys.stderr)
    sys.exit(1)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch(name: str, offline: bool) -> Path:
    path = RAW / name
    if not path.exists():
        if offline:
            die(f"{path} is missing and --offline was given")
        url = f"{NE_BASE}/{name}"
        print(f"A17: downloading {url}")
        part = path.with_suffix(path.suffix + ".part")
        RAW.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=120) as response, part.open("wb") as handle:
            while block := response.read(1 << 20):
                handle.write(block)
        part.replace(path)
    actual = sha256(path)
    if actual != SOURCES[name]:
        die(f"{name}: SHA-256 {actual} does not match the pinned {SOURCES[name]}; delete it to download again")
    return path


def countries(path: Path) -> list[tuple[str, object]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    out = [(f["properties"]["SOV_A3"], make_valid(shape(f["geometry"]))) for f in data["features"]]
    if len(out) < 150:
        die(f"{path.name}: only {len(out)} countries; the file is not the full admin-0 layer")
    return out


def polygons(geometry) -> MultiPolygon:
    """The polygon parts of a geometry, dropping line and point slivers."""
    parts, stack = [], [geometry]
    while stack:
        g = stack.pop()
        if isinstance(g, Polygon):
            if not g.is_empty and g.area > 0:
                parts.append(g)
        elif hasattr(g, "geoms"):
            stack.extend(g.geoms)
    return MultiPolygon(parts)


def tidy(geometry, tolerance: float, digits: int) -> MultiPolygon:
    simple = geometry.simplify(tolerance, preserve_topology=True)
    return polygons(make_valid(set_precision(simple, 10 ** -digits)))


def vertices(geometry: MultiPolygon) -> int:
    return sum(len(p.exterior.coords) + sum(len(r.coords) for r in p.interiors) for p in geometry.geoms)


def as_geojson(geometry: MultiPolygon, digits: int) -> dict:
    def ring(coords):
        return [[round(x, digits), round(y, digits)] for x, y in coords]

    return {
        "type": "MultiPolygon",
        "coordinates": [[ring(p.exterior.coords), *(ring(r.coords) for r in p.interiors)] for p in geometry.geoms],
    }


def write(path: Path, data: dict) -> None:
    part = path.with_suffix(".part")
    part.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
    part.replace(path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the basemap land polygons (B37).")
    parser.add_argument("--offline", action="store_true", help="use data/raw copies only")
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args()

    ten = countries(fetch(NE_10M, args.offline))
    fifty = countries(fetch(NE_50M_LAKES, args.offline))
    if not ZCTA.exists():
        die(f"{ZCTA} is missing; it is the A2 source (`make fetch`)")
    region = shape(json.loads(REGION.read_text(encoding="utf-8"))["geometry"])

    us_10 = unary_union([g for sov, g in ten if sov == US_SOVEREIGN])
    # Only foreign land within reach of the basemap region matters here, and buffering the
    # whole world's coastlines takes more memory than a laptop has.
    reach = region.buffer(1.0)
    foreign_10 = unary_union([g.intersection(reach) for sov, g in ten if sov != US_SOVEREIGN and g.intersects(reach)])

    near_border = foreign_10.buffer(BORDER_DEG, quad_segs=4)
    zctas = pyogrio.read_dataframe(f"/vsizip/{ZCTA}", columns=[], mask=near_border)
    if len(zctas) < 300:
        die(f"only {len(zctas)} ZCTAs near the land borders; {ZCTA.name} is not the full 2020 file")
    border_us = unary_union(list(zctas.geometry.to_crs(4326).make_valid())).intersection(near_border)

    coarse = us_10.buffer(COAST_BUFFER_DEG, quad_segs=2).simplify(COAST_TOLERANCE)
    pullback = foreign_10.buffer(FOREIGN_PULLBACK_DEG, quad_segs=2).simplify(FOREIGN_PULLBACK_TOLERANCE)
    us = tidy(
        unary_union([coarse.difference(pullback), border_us.simplify(BORDER_TOLERANCE)]).intersection(region),
        BORDER_TOLERANCE,
        US_DIGITS,
    )
    core = tidy(us.difference(foreign_10.buffer(CORE_CLEARANCE_DEG, quad_segs=2)), CORE_TOLERANCE, US_DIGITS)
    # The whole map less the land near the U.S. Both halves of the globe, so labels the
    # low-zoom tiles carry far outside the basemap region are also answered cheaply.
    near_us = us_10.buffer(FAR_DEG, quad_segs=2)
    boxes = []
    for part in polygons(region).geoms:
        lo_x, lo_y, hi_x, hi_y = part.bounds
        m = BOX_MARGIN_DEG
        boxes.append(box(max(lo_x - m, -180), max(lo_y - m, -85), min(hi_x + m, 180), min(hi_y + m, 85)))
    outside = unary_union(boxes)
    far = tidy(outside.difference(near_us), FAR_TOLERANCE, US_DIGITS)
    far = polygons(far.difference(us.buffer(0.01)))  # simplifying must not carry far into us
    shapely.prepare(us), shapely.prepare(core), shapely.prepare(far)
    pieces = [
        {
            "box": index,
            "box_geometry": rect,
            **{name: polygons(geometry.intersection(rect)) for name, geometry in (("us", us), ("core", core), ("far", far))},
        }
        for index, rect in enumerate(boxes)
    ]

    foreign = tidy(unary_union([g for sov, g in fifty if sov != US_SOVEREIGN]), FOREIGN_TOLERANCE, FOREIGN_DIGITS)
    foreign = MultiPolygon([p for p in foreign.geoms if p.area >= FOREIGN_MIN_AREA])

    # Loud checks. The label test the style runs is, for some box:
    # box and (core, or not far and us).
    def keeps(point: Point) -> bool:
        return any(
            p["box_geometry"].contains(point)
            and (p["core"].contains(point) or (not p["far"].contains(point) and p["us"].contains(point)))
            for p in pieces
        )

    failures = [f"{name} loses its label" for name, xy in US_PLACES.items() if not keeps(Point(xy))]
    failures += [f"{name} keeps its label" for name, xy in FOREIGN_PLACES.items() if keeps(Point(xy))]
    failures += [f"{name} is not drawn as U.S. land" for name, xy in US_PLACES.items() if not us.contains(Point(xy))]
    for name, xy in (("Ottawa", (-75.70, 45.42)), ("Monterrey", (-100.31, 25.67)), ("Winnipeg", (-97.14, 49.90))):
        if not foreign.contains(Point(xy)):
            failures.append(f"{name} is not drawn as foreign land")

    # far and us must never meet, or a U.S. label could be dropped.
    if far.intersects(us):
        failures.append("far overlaps us")
    # The shortcut must agree with the exact test wherever a label can be and the two
    # could differ: on land (with a 0.1-degree margin for coastline differences) within
    # 0.6 degrees of both the U.S. and a foreign country. Farther from foreign land a U.S.
    # point is in core (the two differ only over open water, in the coast overshoot core
    # trims back); farther from the U.S. a point is in far.
    land = unary_union([us_10.buffer(0.1, quad_segs=2), foreign_10.buffer(0.1, quad_segs=2)])
    zone = us_10.buffer(0.6, quad_segs=2).intersection(foreign_10.buffer(0.6, quad_segs=2)).intersection(land)
    xs, ys = [], []
    for part in polygons(zone).geoms:  # per part, so the Aleutians and Guam do not span the globe
        gx, gy = np.meshgrid(np.arange(*part.bounds[0::2], GRID_STEP_DEG), np.arange(*part.bounds[1::2], GRID_STEP_DEG))
        inside = shapely.contains_xy(part, gx.ravel(), gy.ravel())
        xs.append(gx.ravel()[inside])
        ys.append(gy.ravel()[inside])
    xs, ys = np.concatenate(xs), np.concatenate(ys)
    exact = shapely.contains_xy(us, xs, ys)
    shortcut = np.zeros(len(xs), dtype=bool)
    for p in pieces:
        in_box = shapely.contains_xy(p["box_geometry"], xs, ys)
        in_us = shapely.contains_xy(p["us"], xs, ys)
        shortcut |= in_box & (shapely.contains_xy(p["core"], xs, ys) | (~shapely.contains_xy(p["far"], xs, ys) & in_us))
    if not polygons(unary_union([p["us"] for p in pieces])).equals(us):
        failures.append("the boxes do not hold all of us")
    disagree = int(np.count_nonzero(exact != shortcut))
    if disagree:
        failures.append(f"the core/far shortcut disagrees with `us` at {disagree} of {len(xs)} grid points")
    if failures:
        die("checks failed: " + "; ".join(failures))

    args.out_dir.mkdir(parents=True, exist_ok=True)
    us_path = args.out_dir / "basemap_land_us.geojson"
    foreign_path = args.out_dir / "basemap_land_foreign.geojson"
    features = []
    for p in pieces:
        features.append({"type": "Feature", "properties": {"land": "box", "box": p["box"]}, "geometry": shapely.geometry.mapping(p["box_geometry"])})
        for name in ("us", "core", "far"):
            if not p[name].is_empty:
                features.append({"type": "Feature", "properties": {"land": name, "box": p["box"]}, "geometry": as_geojson(p[name], US_DIGITS)})
    write(us_path, {"type": "FeatureCollection", "features": features})
    write(foreign_path, {"type": "Feature", "properties": {"land": "foreign"}, "geometry": as_geojson(foreign, FOREIGN_DIGITS)})

    counts = {"us": vertices(us), "core": vertices(core), "far": vertices(far), "foreign": vertices(foreign)}
    largest = {name: max(vertices(p[name]) for p in pieces) for name in ("us", "core", "far")}
    settings = {
        name.lower(): value
        for name, value in globals().items()
        if name.isupper() and name.endswith(("_DEG", "_TOLERANCE", "_AREA", "_DIGITS")) and isinstance(value, (int, float))
    }
    provenance = {
        "node": "B37",
        "served_as": "C4 (web/public/basemap/land_us.geojson, land_foreign.geojson)",
        "decision": "D39",
        "inputs": [
            *({"node": "A17", "file": name, "url": f"{NE_BASE}/{name}", "sha256": digest} for name, digest in SOURCES.items()),
            {"node": "A2", "file": ZCTA.name, "sha256": sha256(ZCTA), "zctas_near_borders": len(zctas)},
            {"file": str(REGION.relative_to(ROOT)), "sha256": sha256(REGION)},
        ],
        "settings": settings,
        "vertices": counts,
        "largest_box_vertices": largest,
        "checks": {"places": sorted([*US_PLACES, *FOREIGN_PLACES]), "shortcut_grid_points": len(xs)},
        "outputs": [{"file": p.name, "sha256": sha256(p), "bytes": p.stat().st_size} for p in (us_path, foreign_path)],
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (args.out_dir / "basemap_land_manifest.json").write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    print(
        "B37 land masks: "
        + ", ".join(f"{k} {v} vertices" for k, v in counts.items())
        + f" (largest box: {', '.join(f'{k} {v}' for k, v in largest.items())})"
        + f"; label shortcut checked on {len(xs)} points; "
        + f"{us_path.stat().st_size // 1024} KB + {foreign_path.stat().st_size // 1024} KB"
    )


if __name__ == "__main__":
    main()
