# Shred Miles — named trails after a ski day

Hand this file to a Shred Miles agent. The piste JSON is already on
https://snowandsungames.com. Do **not** put trail files in the Flutter
assets (except maybe one tiny fixture for tests). Do **not** invent GPS
surveys. Do **not** use OpenSkiData content-hash ids.

## What already exists in the app

- Offline resort pins: `assets/resorts.json` rows `{ n, la, lo, c, r, l }` loaded by `ResortCatalog`.
- Nearest-pin match: `ResortDetector.detectFromPoints` / `detectFromLatLon` using `haversineMeters` and `Resort.matchRadiusM`.
- Day title is that pin’s `name` (`SkiSession.title`), set from `LocationController`, import, trim, and “redetect resort”.
- Descents are `TrackSegment` with `type == SegmentType.run` and a `points` list (`lib/detector/segment.dart`).
- Map is `flutter_map` in `lib/ui/widgets/segment_map.dart`.
- Days are local JSON under `shred_miles/sessions`. Stay local-first; trail names are additive. Offline without a cache = no names, not a failed day.

There is **no** OpenSkiData id on the pin. Join is **name + lat/lon**.

## Endpoints (live after Pages deploys this repo)

```
GET https://snowandsungames.com/pistes/index.json
GET https://snowandsungames.com/pistes/{id}.json
```

Samples you can code against today (also in this git tree under `pistes/`):

| `{id}` | name | ≈ Shred Miles pin |
| --- | --- | --- |
| `osm-way-1023308078` | Snowbird | `n=Snowbird`, 40.56645, -111.65258 |
| `osm-way-918681867` | Park City Mountain Resort | `n=Park City Mountain Resort`, 40.65339, -111.55393 |
| `osm-way-474288286` | Whistler Blackcomb | `n=Whistler Blackcomb`, 50.08479, -122.92569 |

Until the first successful Pages build of the full worldwide set, only these three exist on `main`. After that, `index.json` lists every named downhill area.

No API key. Native HTTP has no CORS. Send a short User-Agent, e.g. `ShredMiles/… (+https://snowandsungames.com)`.

## JSON

`index.json` — array of:

```json
{
  "id": "osm-way-1023308078",
  "name": "Snowbird",
  "lat": 40.57177,
  "lon": -111.6412,
  "country": "US",
  "region": "Utah",
  "liftCount": 14,
  "runCount": 191,
  "namedLiftCount": 14,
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

- `line` is `[lon, lat]` (GeoJSON order), 2D, simplified. Never a pin.
- `difficulty` is `novice` | `easy` | `intermediate` | `advanced` | `expert` | `freeride` | `extreme` | `null`.
- One signed trail is often **several** `runs[]` rows with the same `name` (branches / tag changes). Merge by name when showing a label; keep separate lines for overlay and GPS distance.
- `lifts[]` is always present on new files. Treat a **missing** `lifts` key on an old cached `{id}.json` as `[]` — that is not a failed day. Do not require `namedLiftCount`.
- Lift `name` is the OSM name, or the OSM `ref` when the name is empty. `type` is the OpenSkiData `liftType` (`chair_lift`, `gondola`, …) and may be absent.
- Ids look like `osm-way-…`, `osm-relation-…`, `wd-Q…`, `skimap-…`. Persist **that** id if you cache. Never persist OpenSkiData hashes (40-char hex).

## When to fetch

After a ski day has a resort pin, **not** at 1 Hz during recording.

Good hooks (already call `ResortDetector`):

1. Recording stop / session end (`LocationController`)
2. GPX/FIT import (`ImportRepository`)
3. Trim save (`TrimSessionScreen`)
4. Manual “redetect resort” (`SessionScreen._redetectResort`)

Skip if: no points, no pin match, or airplane mode with empty cache.

Refresh policy: download `index.json` at most once per calendar day when online. Reuse cached `{id}.json` unless `updated` on that index row changed. On any HTTP/parse error, keep the last good cache and show unnamed runs.

Do not download OpenSkiData bulk GeoJSON from the phone. Only these two JSON URLs. Lift geometry lives in `{id}.json` next to `runs[]`; the phone never fetches `lifts.geojson`.

## Join: pin → `id`

Input: a `Resort` (`name`, `latitude`, `longitude`) plus optional GPS centroid of the day (what `ResortDetector` already averages).

Against every `index.json` row:

1. **Name + nearby.** Normalize both names: lowercase, collapse whitespace, strip punctuation. If they are equal, or one contains the other (length ≥ 4), and haversine(pin, index lat/lon) ≤ **max(pin.matchRadiusM, 15 km)**, it is a candidate. Rank by name quality then distance.
2. **Nearby only.** If nothing named matches, take the closest index row within **5 km**.
3. If still nothing, stop. Day title from the offline pin is enough.

Same-name collisions (many “Black Mountain”s): step 1’s distance cap is the disambiguator. Prefer the GPS centroid of the day over the catalog pin if they disagree by more than ~2 km (drive-in vs mountain).

Do not require `country` / `liftCount` / `namedLiftCount` to match; they are hints only. Catalog `l` vs index `liftCount` should usually agree (Snowbird is 14 both sides).

## GPS match: descent → trail name; lift → lift name

Same corridor test for `TrackSegment` `type == SegmentType.run` against `runs[]` and `type == SegmentType.lift` against `lifts[]`. Do not mix the two lists.

1. Downsample `segment.points` to ≤ ~40 points (evenly).
2. For each named `line` in the matching list, compute the fraction of sample points whose distance to the **polyline** (point-to-segment, meters) is ≤ **40 m**. Also require the sample’s overall bearing to be within ~90° of the line direction — **test both directions**. Runs are one-way downhill; chairs are one-way uphill; OSM may be drawn either way.
3. Pick the line with the highest in-corridor fraction. Accept if that fraction ≥ **0.45** and median distance ≤ **60 m**.
4. Label the segment with that line’s `name` (and optional `difficulty` for runs). If several accepted lines share a name, use that name once.
5. Else leave the segment unnamed. Never guess from “nearest trail, 400 m away”.

Helpers already in `lib/detector/geo.dart`: `haversineMeters`, `bearingDegrees`. Add a small `distancePointToPolylineM` (project onto each segment, clamp t to [0,1], haversine to the projection). Keep it in `lib/` as pure Dart; unit-test with Snowbird `Chickadee` / `West 2nd Short` coordinates from the sample file.

TrailLabel / session JSON can reuse the same label records (`startIndex` / `endIndex` / `name` / `line`). Segment `type` is already on the `TrackSegment`; do not duplicate it in the label unless you already do.

A typical resort file is tens of KB; Whistler is ~106 KB. Fine to parse in one shot. Mega resorts stay under ~2 MB.

## Cache on disk

Suggested layout next to sessions:

```
shred_miles/pistes/index.json
shred_miles/pistes/{id}.json
```

Memory: keep the current day’s resort file; do not load the whole worldwide index’s geometries (index has no geometries). Evict other `{id}.json` if you want; they are cheap to refetch. Cached files from before lifts shipped omit `lifts[]`; parse that as empty lifts and still show named runs.

## UI (keep small)

- `SegmentList`: if a run has a matched name, show it instead of the generic “Run” title. Difficulty can be a muted subtitle. If a lift has a matched name, show `lifts[].name` instead of “Lift”. Hikes unchanged.
- `SegmentMap` (optional, same pass if cheap): draw the matched `line`s as a thin overlay under the GPS track. Do not draw every trail at the resort unless the user asks later.
- Do not add a marketing link to snowandsungames.com on the home screen.
- Do not block Start/Stop on network.

## Suggested types

```dart
class PisteIndexRow {
  final String id, name, country, region, updated;
  final double lat, lon;
  final int liftCount, runCount;
  final int? namedLiftCount; // optional; ignore if missing
}

class NamedPiste {
  final String name;
  final String? difficulty;
  final List<List<double>> line; // [lon, lat]
}

class NamedLift {
  final String name;
  final String? type; // chair_lift, gondola, …
  final List<List<double>> line; // [lon, lat]
}

class ResortPistes {
  final String id, name;
  final List<NamedPiste> runs;
  final List<NamedLift> lifts; // missing JSON key => const []
}
```

HTTP: `package:http` is fine (add it). No database, no Isolates unless parse of a 2 MB file janks the session screen.

## Tests

- Join: Snowbird pin (40.56645, −111.65258, name `Snowbird`) → `osm-way-1023308078`. Park City name must not win at Snowbird.
- Join: far ocean (0, 0) → no row.
- Match: a few points along `West 2nd Short` → that name; points in a parking lot → unnamed.
- Fetch failure: fake 500 → cached file still used.
- Fixture: copy `pistes/osm-way-1023308078.json` + a 3-row `index.json` into `test/fixtures/`; do not hit the network in unit tests.
- Old `{id}.json` without `lifts[]` parses as empty lifts, not a failed day.

## Out of scope for the first app pass

- Live naming while recording
- Nordic / polygon pistes (the server already dropped them)
- Bundling worldwide JSON in the APK
- Cloudflare, a new subdomain, or changing `resorts.json` schema
- Storing trail names as the session title (title stays the resort)

Attribution is on the website (`tools/pistes/README.md` + an HTML comment). No extra legal screen required for this pass.
