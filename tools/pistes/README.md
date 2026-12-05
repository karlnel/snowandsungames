# Downhill pistes for Shred Miles

Named downhill trails for one resort, published on the studio GitHub Pages site.
Shred Miles fetches this after a ski day. Nothing here is linked from the marketing pages.

## Public URLs

- Index: https://snowandsungames.com/pistes/index.json
- One resort: https://snowandsungames.com/pistes/{id}.json

Example: https://snowandsungames.com/pistes/osm-way-474288286.json (Whistler Blackcomb; ids come from the index).

`robots.txt` disallows `/pistes/` so crawlers are not asked to index thousands of JSON files.

## Schema

`index.json` is an array of:

```json
{
  "id": "osm-way-474288286",
  "name": "Whistler Blackcomb",
  "lat": 50.08887,
  "lon": -122.94229,
  "country": "CA",
  "region": "British Columbia",
  "liftCount": 36,
  "runCount": 523,
  "namedLiftCount": 36,
  "updated": "2026-12-05"
}
```

`pistes/{id}.json`:

```json
{
  "id": "osm-way-1023308078",
  "name": "Snowbird",
  "runs": [
    {
      "name": "Chickadee",
      "difficulty": "novice",
      "line": [[-111.65527, 40.5833], [-111.65597, 40.58126]]
    }
  ],
  "lifts": [
    {
      "name": "Gadzoom",
      "type": "chair_lift",
      "line": [[-111.655, 40.583], [-111.66, 40.57]]
    }
  ]
}
```

- `id` is stable: OpenStreetMap ski-area source id (`osm-relation-…` / `osm-way-…`), else Wikidata (`wd-Q…`), else Skimap.org (`skimap-…`). Not the OpenSkiData content-hash feature id.
- `line` is a 2D polyline `[lon, lat]` (WGS84), simplified. Geometry is a line for map overlay and GPS matching, never a single pin.
- `difficulty` is the OpenSkiData value (`novice`, `easy`, `intermediate`, `advanced`, `expert`, `freeride`, `extreme`) or `null`.
- Only **named downhill** runs with LineString geometry are kept. Unnamed segments, nordic, and polygon-only area pistes are dropped. Elevation profiles / 3D coordinates are stripped.
- `lifts[]` is always present (empty array if none matched). Each row is a named lift LineString. `name` is OpenSkiData `properties.name`, or `properties.ref` if the name is empty; unnamed lifts are dropped. `type` is the OpenSkiData `liftType` string (`chair_lift`, `gondola`, `cable_car`, `mixed_lift`, `drag_lift`, `t-bar`, `j-bar`, `platter`, `rope_tow`, `magic_carpet`, `funicular`, `railway`) and is omitted only if missing. Occupancy, capacity, stations, and websites are not included.
- `liftCount` on the index is the ski-area statistic from OpenSkiData. `namedLiftCount` is `len(lifts[])` after filters. `runCount` is `len(runs[])`.
- A ski area with named runs but zero named lifts is still published (`lifts: []`). Areas with zero named downhill runs are still skipped.

## Join key (Shred Miles)

`ShredMiles/assets/resorts.json` has no OpenSkiData id. Each row is `{ n, la, lo, c, r, l }` (name, latitude, longitude, country, region, lift count).

Match a ski day to `index.json` by **name + lat/lon**, not by id:

1. Prefer a case-insensitive name match (treat punctuation/spacing loosely) within ~15 km of `(la, lo)`.
2. If names disagree, take the nearest index row within ~5 km.
3. Then `GET /pistes/{id}.json`.

Do not persist OpenSkiData content-hash ids. They change whenever the upstream feature changes.

App-side fetch, join, cache, and GPS matching: **[APP.md](APP.md)** (hand that file to a Shred Miles agent).

## Rebuild locally

Python 3.9+ and about 1.4 GB disk (raw dumps are gitignored).

```bash
pip install -r tools/pistes/requirements.txt
python3 tools/pistes/build.py
```

That writes every named downhill resort into `pistes/`. First run downloads:

- https://tiles.openskimap.org/metadata.json
- https://tiles.openskimap.org/geojson/ski_areas.geojson (~21 MB uncompressed)
- https://tiles.openskimap.org/geojson/runs.geojson (~850 MB uncompressed)
- https://tiles.openskimap.org/geojson/lifts.geojson (~120 MB uncompressed)

Automated download is at most once per day (the script reuses `tools/pistes/raw/` for 20 hours). Monthly is enough. Do not use `tiles.openskimap.org` vector tiles.

Sample-only (what is committed on `main`):

```bash
python3 tools/pistes/build.py --only "Whistler Blackcomb,Park City Mountain Resort,Snowbird"
```

`--force-download` refreshes the dumps even if raw files are complete.

Never commit `tools/pistes/raw/` (~1 GB). Full `pistes/*.json` is generated in GitHub Actions and uploaded with the Pages artifact. `main` only tracks three sample resorts (Whistler Blackcomb, Park City Mountain Resort, Snowbird) plus their `index.json`. Other generated JSON is gitignored.

## GitHub Actions

`.github/workflows/studio-site.yml` still publishes this repo as https://snowandsungames.com via **GitHub Actions** (not “deploy from branch”). There is no path filter that would skip a marketing-page edit.

On each Pages build it restores a monthly cache of the raw dumps, runs `build.py`, then uploads the marketing site **plus** the generated `pistes/` folder as one artifact. A monthly schedule and `workflow_dispatch` → “Rebuild pistes” force a fresh OpenSkiData download.

## Attribution

Derived from [OpenSkiData](https://openskidata.org/) / [OpenSkiMap](https://openskimap.org/). If you distribute this JSON, keep the ODbL notice.

> Data from OpenSkiData / OpenSkiMap.org, © OpenStreetMap contributors (ODbL), Skimap.org, Who's On First, © Mapterhorn
