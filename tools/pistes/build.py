#!/usr/bin/env python3
"""Build named downhill piste + lift JSON from OpenSkiData bulk GeoJSON.

Downloads (at most once per day) live at tools/pistes/raw/ and are gitignored.
Writes compact JSON to the site folder (pistes/ by default):

  pistes/index.json
  pistes/{id}.json

See tools/pistes/README.md for schema, join key, and attribution.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

try:
    import ijson
except ImportError:
    sys.exit("Missing ijson. Install with: pip install -r tools/pistes/requirements.txt")

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = Path(__file__).resolve().parent / "raw"
DEFAULT_OUT = ROOT / "pistes"

METADATA_URL = "https://tiles.openskimap.org/metadata.json"
GEOJSON_URL = {
    "ski_areas": "https://tiles.openskimap.org/geojson/ski_areas.geojson",
    "runs": "https://tiles.openskimap.org/geojson/runs.geojson",
    "lifts": "https://tiles.openskimap.org/geojson/lifts.geojson",
}

# Bulk GeoJSON on tiles.openskimap.org — not vector tiles.
USER_AGENT = (
    "SnowAndSunPistes/1.0 (+https://snowandsungames.com; "
    "OpenSkiData bulk GeoJSON, at most once per day)"
)
MIN_DOWNLOAD_INTERVAL = 20 * 60 * 60  # 20 hours; OpenSkiData allows at most daily.

# ~8 m at mid-latitudes. Raise automatically if a resort file exceeds MAX_FILE_BYTES.
SIMPLIFY_DEG = 0.00007
MAX_FILE_BYTES = 1_800_000
COORD_DECIMALS = 5  # ~1.1 m

SKIP_STATUSES = {"proposed", "planned", "construction", "abandoned", "disused"}


def log(msg: str) -> None:
    print(msg, flush=True)


def utc_date() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def looks_complete(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size < 32:
        return False
    with path.open("rb") as fh:
        fh.seek(-min(64, path.stat().st_size), 2)
        tail = fh.read().decode("utf-8", "ignore").rstrip()
    return tail.endswith("]}")


def fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=120) as resp:
        return resp.read()


def download_file(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".partial")
    req = Request(url, headers={"User-Agent": USER_AGENT})
    log(f"Downloading {url}")
    last = time.monotonic()
    written = 0
    try:
        with urlopen(req, timeout=600) as resp, tmp.open("wb") as out:
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                written += len(chunk)
                now = time.monotonic()
                if now - last >= 5:
                    log(f"  {written / 1_000_000:.1f} MB")
                    last = now
    except (HTTPError, URLError) as exc:
        tmp.unlink(missing_ok=True)
        raise SystemExit(f"Download failed: {url}\n{exc}") from exc
    if not looks_complete(tmp):
        tmp.unlink(missing_ok=True)
        raise SystemExit(f"Download incomplete (missing FeatureCollection terminator): {dest.name}")
    tmp.replace(dest)
    log(f"  wrote {dest.stat().st_size / 1_000_000:.1f} MB -> {dest}")


def should_skip_download(path: Path) -> bool:
    if not looks_complete(path):
        return False
    age = time.time() - path.stat().st_mtime
    return age < MIN_DOWNLOAD_INTERVAL


def ensure_raw(*, force: bool) -> dict[str, Any]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    meta_path = RAW_DIR / "metadata.json"
    try:
        remote_meta = json.loads(fetch(METADATA_URL))
        meta_path.write_text(json.dumps(remote_meta, indent=2) + "\n", encoding="utf-8")
    except (HTTPError, URLError, json.JSONDecodeError) as exc:
        if meta_path.is_file():
            log(f"Could not refresh metadata.json ({exc}); using cached copy")
            remote_meta = json.loads(meta_path.read_text(encoding="utf-8"))
        else:
            raise SystemExit(f"Could not fetch {METADATA_URL}: {exc}") from exc

    for name, url in GEOJSON_URL.items():
        dest = RAW_DIR / f"{name}.geojson"
        if not force and should_skip_download(dest):
            log(f"Reusing {dest.name} (downloaded within 20h)")
            continue
        if not force and looks_complete(dest):
            log(f"Reusing {dest.name} (already complete; pass --force-download to refresh)")
            continue
        download_file(url, dest)
    return remote_meta


def as_2d(coord: Any) -> list[float] | None:
    if not isinstance(coord, (list, tuple)) or len(coord) < 2:
        return None
    try:
        lon = float(coord[0])
        lat = float(coord[1])
    except (TypeError, ValueError):
        return None
    if not math.isfinite(lon) or not math.isfinite(lat):
        return None
    if abs(lat) > 90 or abs(lon) > 180:
        return None
    return [lon, lat]


def line_distance_deg(p: list[float], a: list[float], b: list[float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == 0 and dy == 0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def rdp(points: list[list[float]], epsilon: float) -> list[list[float]]:
    if len(points) < 3:
        return points
    stack = [(0, len(points) - 1)]
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    while stack:
        start, end = stack.pop()
        max_d = -1.0
        max_i = start
        a, b = points[start], points[end]
        for i in range(start + 1, end):
            d = line_distance_deg(points[i], a, b)
            if d > max_d:
                max_d = d
                max_i = i
        if max_d > epsilon:
            keep[max_i] = True
            stack.append((start, max_i))
            stack.append((max_i, end))
    return [pt for pt, flag in zip(points, keep) if flag]


def round_line(points: list[list[float]]) -> list[list[float]]:
    out: list[list[float]] = []
    prev: tuple[float, float] | None = None
    for lon, lat in points:
        rlon = round(lon, COORD_DECIMALS)
        rlat = round(lat, COORD_DECIMALS)
        pair = (rlon, rlat)
        if pair == prev:
            continue
        out.append([rlon, rlat])
        prev = pair
    if len(out) == 1 and points:
        out.append(out[0])
    return out


def simplify_line(coords: Iterable[Any], epsilon: float) -> list[list[float]]:
    pts = [p for p in (as_2d(c) for c in coords) if p is not None]
    if len(pts) < 2:
        return []
    return round_line(rdp(pts, epsilon))


def geometry_lines(geom: dict[str, Any] | None, epsilon: float) -> list[list[list[float]]]:
    if not geom:
        return []
    gtype = geom.get("type")
    coords = geom.get("coordinates")
    if gtype == "LineString" and isinstance(coords, list):
        line = simplify_line(coords, epsilon)
        return [line] if len(line) >= 2 else []
    if gtype == "MultiLineString" and isinstance(coords, list):
        lines = []
        for part in coords:
            if isinstance(part, list):
                line = simplify_line(part, epsilon)
                if len(line) >= 2:
                    lines.append(line)
        return lines
    # Polygons are area pistes, not a ski line. Skip.
    return []


def centroid_lat_lon(geom: dict[str, Any] | None) -> tuple[float, float]:
    if not geom:
        return 0.0, 0.0
    gtype = geom.get("type")
    coords = geom.get("coordinates")
    if gtype == "Point":
        pt = as_2d(coords)
        if pt:
            return round(pt[1], 5), round(pt[0], 5)
        return 0.0, 0.0

    lons: list[float] = []
    lats: list[float] = []

    def walk(node: Any) -> None:
        if isinstance(node, (list, tuple)) and node and not isinstance(node[0], (list, tuple)):
            pt = as_2d(node)
            if pt:
                lons.append(pt[0])
                lats.append(pt[1])
            return
        if isinstance(node, list):
            for child in node:
                walk(child)

    walk(coords)
    if not lons:
        return 0.0, 0.0
    return round(sum(lats) / len(lats), 5), round(sum(lons) / len(lons), 5)


def country_region(props: dict[str, Any]) -> tuple[str, str]:
    places = props.get("places")
    loc = props.get("location")
    blob: Any = None
    if isinstance(places, list) and places:
        blob = places[0]
    elif isinstance(places, dict):
        blob = places
    elif isinstance(loc, dict):
        blob = loc
    if not isinstance(blob, dict):
        return "", ""
    country = blob.get("iso3166_1Alpha2") or ""
    localized = (blob.get("localized") or {}).get("en") or {}
    region = localized.get("region") or ""
    if not region:
        iso2 = blob.get("iso3166_2") or ""
        region = iso2.split("-", 1)[-1] if iso2 else ""
    return str(country), str(region)


def lift_count(props: dict[str, Any]) -> int:
    stats = props.get("statistics") or {}
    by_type = ((stats.get("lifts") or {}).get("byType")) or {}
    total = 0
    for value in by_type.values():
        if isinstance(value, dict):
            total += int(value.get("count") or 0)
        elif isinstance(value, (int, float)):
            total += int(value)
    return total


def stable_id(props: dict[str, Any]) -> str | None:
    sources = props.get("sources") or []
    osm = [s for s in sources if isinstance(s, dict) and s.get("type") == "openstreetmap" and s.get("id")]
    rank = {"relation": 0, "way": 1, "node": 2}

    def osm_rank(src: dict[str, Any]) -> int:
        kind = str(src["id"]).split("/", 1)[0]
        return rank.get(kind, 9)

    osm.sort(key=osm_rank)
    if osm:
        osm_id = str(osm[0]["id"]).strip().replace("/", "-")
        return f"osm-{osm_id}"
    wd = props.get("wikidataID") or props.get("wikidata_id")
    if wd:
        text = str(wd).strip()
        if not text.startswith("Q"):
            text = f"Q{text}"
        return f"wd-{text}"
    skimap = [s for s in sources if isinstance(s, dict) and s.get("type") == "skimap.org" and s.get("id")]
    if skimap:
        return f"skimap-{skimap[0]['id']}"
    return None


def run_ski_area_hashes(props: dict[str, Any]) -> list[str]:
    found: list[str] = []
    for item in props.get("skiAreas") or []:
        if isinstance(item, str):
            found.append(item)
            continue
        if not isinstance(item, dict):
            continue
        nested = item.get("properties") if isinstance(item.get("properties"), dict) else item
        for key in ("id",):
            value = nested.get(key) if isinstance(nested, dict) else None
            if value:
                found.append(str(value))
        if item.get("id") and str(item["id"]) not in found:
            found.append(str(item["id"]))
    return found


def iter_features(path: Path):
    with path.open("rb") as fh:
        yield from ijson.items(fh, "features.item")


def parse_only(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [part.strip().lower() for part in raw.split(",") if part.strip()]


def name_wanted(name: str, only: list[str]) -> bool:
    if not only:
        return True
    lowered = name.lower()
    return any(token == lowered or token in lowered for token in only)


def json_default(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def dump_json(path: Path, payload: Any) -> int:
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=json_default)
    path.write_text(text + "\n", encoding="utf-8")
    return path.stat().st_size


def shrink_runs(runs: list[dict[str, Any]], epsilon: float) -> list[dict[str, Any]]:
    shrunk: list[dict[str, Any]] = []
    for run in runs:
        line = round_line(rdp(run["line"], epsilon))
        if len(line) >= 2:
            shrunk.append({"name": run["name"], "difficulty": run["difficulty"], "line": line})
    return shrunk


def shrink_lifts(lifts: list[dict[str, Any]], epsilon: float) -> list[dict[str, Any]]:
    shrunk: list[dict[str, Any]] = []
    for lift in lifts:
        line = round_line(rdp(lift["line"], epsilon))
        if len(line) < 2:
            continue
        obj: dict[str, Any] = {"name": lift["name"]}
        if "type" in lift:
            obj["type"] = lift["type"]
        obj["line"] = line
        shrunk.append(obj)
    return shrunk


def lift_label(props: dict[str, Any]) -> str:
    name = (props.get("name") or "").strip()
    if name:
        return name
    return (props.get("ref") or "").strip()


def build(out_dir: Path, *, force_download: bool, only: list[str]) -> None:
    meta = ensure_raw(force=force_download)
    updated = utc_date()
    finished = ((meta.get("run") or {}).get("finishedAt") or "")[:10]
    if finished:
        updated = finished

    ski_path = RAW_DIR / "ski_areas.geojson"
    runs_path = RAW_DIR / "runs.geojson"
    lifts_path = RAW_DIR / "lifts.geojson"

    hash_to_id: dict[str, str] = {}
    used_ids: set[str] = set()
    areas: dict[str, dict[str, Any]] = {}

    log("Reading ski areas…")
    kept = 0
    skipped = 0
    for feature in iter_features(ski_path):
        props = feature.get("properties") or {}
        name = (props.get("name") or "").strip()
        if not name:
            skipped += 1
            continue
        activities = props.get("activities") or []
        if "downhill" not in activities:
            skipped += 1
            continue
        status = props.get("status")
        if status in SKIP_STATUSES:
            skipped += 1
            continue
        sid = stable_id(props)
        if not sid:
            skipped += 1
            continue
        if not name_wanted(name, only):
            skipped += 1
            continue
        unique = sid
        n = 2
        while unique in used_ids:
            unique = f"{sid}-{n}"
            n += 1
        used_ids.add(unique)
        hash_id = str(props.get("id") or feature.get("id") or "")
        if hash_id:
            hash_to_id[hash_id] = unique
        lat, lon = centroid_lat_lon(feature.get("geometry"))
        country, region = country_region(props)
        areas[unique] = {
            "id": unique,
            "name": name,
            "lat": lat,
            "lon": lon,
            "country": country,
            "region": region,
            "liftCount": lift_count(props),
            "runCount": 0,
            "updated": updated,
            "runs": [],
            "lifts": [],
        }
        kept += 1
    log(f"  kept {kept} named downhill ski areas, skipped {skipped}")

    log("Reading runs…")
    run_kept = 0
    run_seen = 0
    for feature in iter_features(runs_path):
        run_seen += 1
        if run_seen % 50_000 == 0:
            log(f"  scanned {run_seen} runs, kept {run_kept} named downhill lines")
        props = feature.get("properties") or {}
        name = (props.get("name") or "").strip()
        if not name:
            continue
        uses = props.get("uses") or []
        if "downhill" not in uses:
            continue
        area_ids = [hash_to_id[h] for h in run_ski_area_hashes(props) if h in hash_to_id]
        if not area_ids:
            continue
        lines = geometry_lines(feature.get("geometry"), SIMPLIFY_DEG)
        if not lines:
            continue
        difficulty = props.get("difficulty")
        if difficulty is not None:
            difficulty = str(difficulty)
        for line in lines:
            run_obj = {"name": name, "difficulty": difficulty, "line": line}
            for area_id in area_ids:
                areas[area_id]["runs"].append(run_obj)
            run_kept += 1
    log(f"  scanned {run_seen} runs, kept {run_kept} named downhill lines")

    log("Reading lifts…")
    lift_kept = 0
    lift_seen = 0
    for feature in iter_features(lifts_path):
        lift_seen += 1
        if lift_seen % 50_000 == 0:
            log(f"  scanned {lift_seen} lifts, kept {lift_kept} named lift lines")
        props = feature.get("properties") or {}
        name = lift_label(props)
        if not name:
            continue
        if props.get("status") in SKIP_STATUSES:
            continue
        area_ids = [hash_to_id[h] for h in run_ski_area_hashes(props) if h in hash_to_id]
        if not area_ids:
            continue
        lines = geometry_lines(feature.get("geometry"), SIMPLIFY_DEG)
        if not lines:
            continue
        lift_type = props.get("liftType")
        if lift_type is not None:
            lift_type = str(lift_type).strip() or None
        for line in lines:
            lift_obj: dict[str, Any] = {"name": name}
            if lift_type:
                lift_obj["type"] = lift_type
            lift_obj["line"] = line
            for area_id in area_ids:
                areas[area_id]["lifts"].append(lift_obj)
            lift_kept += 1
    log(f"  scanned {lift_seen} lifts, kept {lift_kept} named lift lines")

    staging = out_dir.with_name(out_dir.name + ".staging")
    if staging.exists():
        for old in staging.glob("*"):
            old.unlink()
    else:
        staging.mkdir(parents=True, exist_ok=True)

    index: list[dict[str, Any]] = []
    written = 0
    empty = 0
    oversize = 0
    for area in sorted(areas.values(), key=lambda a: (a["country"], a["name"].lower())):
        runs = area["runs"]
        if not runs:
            empty += 1
            continue
        if area["lat"] == 0.0 and area["lon"] == 0.0:
            slons = [run["line"][0][0] for run in runs]
            slats = [run["line"][0][1] for run in runs]
            area["lat"] = round(sum(slats) / len(slats), 5)
            area["lon"] = round(sum(slons) / len(slons), 5)
        payload = {"id": area["id"], "name": area["name"], "runs": runs, "lifts": area["lifts"]}
        dest = staging / f"{area['id']}.json"
        size = dump_json(dest, payload)
        epsilon = SIMPLIFY_DEG
        while size > MAX_FILE_BYTES and epsilon < 0.005:
            epsilon *= 2
            payload["runs"] = shrink_runs(payload["runs"], epsilon)
            payload["lifts"] = shrink_lifts(payload["lifts"], epsilon)
            size = dump_json(dest, payload)
            oversize += 1
        if size > MAX_FILE_BYTES:
            log(f"  warning: {dest.name} is still {size / 1_000_000:.2f} MB after extra simplify")
        record = {
            "id": area["id"],
            "name": area["name"],
            "lat": area["lat"],
            "lon": area["lon"],
            "country": area["country"],
            "region": area["region"],
            "liftCount": area["liftCount"],
            "runCount": len(payload["runs"]),
            "namedLiftCount": len(payload["lifts"]),
            "updated": updated,
        }
        index.append(record)
        written += 1

    (staging / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2, default=json_default) + "\n",
        encoding="utf-8",
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    # Replace previous generated JSON, keep any non-json notes.
    for existing in out_dir.glob("*.json"):
        existing.unlink()
    for item in staging.iterdir():
        item.replace(out_dir / item.name)
    staging.rmdir()

    log(f"Wrote {written} resorts to {out_dir} ({empty} ski areas had no named downhill lines)")
    if oversize:
        log(f"  extra-simplified {oversize} oversized files")
    log(f"  index.json: {written} rows, updated {updated}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Output folder (default: pistes/)")
    parser.add_argument(
        "--force-download",
        action="store_true",
        help="Re-download OpenSkiData even if a complete dump is already in raw/",
    )
    parser.add_argument(
        "--only",
        help="Comma-separated resort name substrings (for sample builds). Example: "
        "'Whistler Blackcomb,Park City,Snowbird'",
    )
    args = parser.parse_args()
    only = parse_only(args.only)
    build(args.out, force_download=args.force_download, only=only)


if __name__ == "__main__":
    main()
