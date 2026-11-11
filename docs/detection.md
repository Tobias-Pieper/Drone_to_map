# Automatic area detection ("Detect areas")

This document explains how the automatic suggestions work, what their limits are,
and how the method developed. The code lives in `src/farm_mapping/detection/`.

> **Short version:** it is *not* AI. It uses fixed colour rules on the drone image,
> then cleans up the shapes with geometry and pattern logic. Every result is only a
> **suggestion** that a person has to accept or reject.

## 1. How to use it

1. Open a GeoTIFF or a saved project (step 1) and go to **Draw & check areas** (step 2).
2. Click **Detect areas** on the map toolbar. The analysis runs in the background.
3. Suggestions appear on the map: dashed cyan outlines, or coloured areas for
   structure groups (see section 3, step 9).
4. Click a suggestion to select it (it turns **yellow**); click again to unselect.
5. In the **Suggestions** card:
   - **Accept** / **Reject**: only the selected suggestions.
   - **Accept all** / **Reject all**: every pending suggestion.
6. Accepted suggestions become normal polygons marked "Review needed". Edit them
   in the polygon editor if needed, then **Save project**.

Rules that protect your work:

- **Existing polygons always win.** A suggestion is cut around polygons you already
  have, so it never overwrites them. A suggestion that is completely covered is skipped.
- Each accept is **one Undo step**.
- Accepting removes an earlier map approval (the map must be checked again).
- The same suggestion cannot be added twice.
- Suggestions that are not accepted are kept only in memory. They disappear when
  the page is reloaded and are never saved.

## 2. Input requirements

- A GeoTIFF with a **projected coordinate system** (metres, e.g. UTM).
- At least 3 bands, **8-bit**, marked as Red, Green, Blue.
- The file must be unchanged since it was opened (checked with a SHA-256 checksum).
- Transparent / NoData borders are ignored.

Other files are rejected with a message.

## 3. The pipeline, step by step

File: `baseline.py` (`ColorBaseline.detect`). Method name: `rgb-groups-v9`.

| # | Step | What happens | Code |
|---|---|---|---|
| 1 | Shrink | The image is read at max **1600 px** on its longest side (fast overview, not full resolution). | `baseline.py` |
| 2 | Colour rules | After a 5×5 median filter (removes noise), every pixel gets one label (see table below). | `classify_rgb` |
| 3 | Remove small spots | Groups smaller than **4 m²** are removed, separately per label. | `sieve` |
| 4 | Pixels → polygons | Touching pixels with the same label become one polygon; outlines are simplified. | `shapes` |
| 5 | Orchards | Dark-green "tree crowns" in a regular 2-D grid (≥ 9 trees, spacing 2–12 m) become one **orchard** work area instead of many trees. One single row is not enough. | `structure.py` |
| 6 | Join pieces | Pieces of the same class closer than **1 m** are joined; holes up to 20 m² are filled. | `consolidate` |
| 7 | Bright spots inside fields | A small bright patch surrounded by field is probably dry soil, not a road, so it joins the field. Long bright strips, strips touching the image edge and areas next to buildings stay paths. | `resolve_bright_interiors` |
| 8 | Crop rows | Looks for repeating stripes (direction + spacing, 0.6–6 m) in ~12 m windows using a Fourier transform. Where rows are found, colour gaps inside the field are filled so it stays one piece. | `rows.py` |
| 9 | Combine & smooth | Nearby field parts are combined (radius 3 m); edges are smoothed (radius 1.5 m) to remove small notches and spikes. | `coherent_fields`, `smooth_fields` |
| 10 | Structure groups | A big field is split into parts with different row patterns (direction, spacing, colour). Each group gets its own colour. Green = vegetation without clear rows, brown = orchard, other colours = row groups. | `groups.py` |
| 11 | Output | Largest first, max **300** suggestions. Each gets a category, subcategory and a review reason. | `baseline.py` |

### The colour rules (step 2)

Colour values go from 0 to 1. Later rules overwrite earlier ones.

| Label | Rule | Becomes |
|---|---|---|
| 1 – vegetation | green > 1.08 × red **and** green > 1.12 × blue **and** green > 0.12 | Work area `field` |
| 2 – bright surface | brightness > 0.40 **and** colour spread < 0.16 **and** not vegetation | Path `path` |
| 3 – reddish | red > 1.25 × green **and** red > 1.3 × blue **and** red > 0.30 | Obstacle `building` |
| 4 – dark vegetation | vegetation **and** brightness < 0.25 **and** green > 1.18 × red | Obstacle `tree` |
| 0 – anything else | – | ignored (no polygon) |

Pixels that match no rule get no polygon. They are **not** treated as drivable.

### Settings (fixed defaults)

The settings live in `DetectionSettings` (`base.py`). The app always uses the
defaults; there are no buttons to change them.

| Setting | Default | Meaning |
|---|---|---|
| `max_dimension` | 1600 px | analysis size (longest side) |
| `minimum_area_m2` | 4 m² | smaller pieces are dropped |
| `max_features` | 300 | max number of suggestions |
| `grouping_distance_m` | 1 m | join pieces closer than this |
| `field_context_radius_m` | 3 m | combine field parts / judge bright spots |
| `outline_smoothing_m` | 1.5 m | edge smoothing radius |
| `detect_orchards` | on | orchard rule (step 5) |
| `reconsider_bright_interiors` | on | bright-spot rule (step 7) |
| `detect_rows` | on | crop-row rule (step 8) |
| `separate_structure_groups` | on | structure groups (step 10) |

## 4. What is stored with each suggestion

- `review_status = auto_detected`, `review_flag = true`. Paths default to
  `traversability = traversable`; other suggestions default to `unknown`.
- A **review reason** (currently in German), e.g. "Rötliche Fläche; Dach nur vermutet"
  (reddish area; roof only assumed).
- Structure group info: `structure_group`, `structure_type`, `structure_color`,
  and for rows `row_direction_deg`, `row_spacing_m`.
- Run metadata: file checksum, method and software versions, settings, analysis size,
  coordinate system, a run ID, and how many suggestions were left out by the limit.

There is **no confidence percentage**, because the rules are not calibrated.

## 5. Known limits

- **Colour only.** Bare/brown soil is mostly missed (it is neither green, grey nor red
  enough). Dry grass, shadows and seasons change results.
- Mix-ups: tree crowns vs. crops, shadows vs. trees, soil vs. roofs, bright soil vs. paths.
- Fences, ditches, water, agri-PV and charging stations are not detected reliably.
- Works on a shrunken image, so small or narrow objects can disappear.
- The 300 limit can leave out many small obstacles.
- Group borders are approximate and can look blocky (≈ 1 m grid).
- It knows nothing about farm borders: neighbours' gardens and streets also get suggestions.
- The thresholds were tuned on very few images (Elies, Rodia) and are not validated.

## 6. Next step: towards a real AI model

- Collect a **hand-labelled reference set**: work areas, paths, trees, buildings, in a
  clearly defined, fully labelled area. Unlabelled areas must not count as "negative".
- Measure IoU and area-based precision/recall, then compare pre-trained models.
- Check model licence, local installation and hardware needs before using any weights.
  (SAM alone does not give farm classes.)
- The maps that users correct with Accept/Reject in this app are exactly the data a
  trained model would need later.

## 7. How the method developed (history)

All numbers are from the two development images and are **not** accuracy figures.

| Version | Change | Effect on test images |
|---|---|---|
| v1 baseline | Colour rules, small-spot removal, polygon limit, preview + accept/discard | Elies 176 / Rodia 300 candidates (limit reached) |
| v2 `rgb-structure` | Orchard rule (trees in a regular grid) + join pieces | Elies orchard found, IoU ≈ 0.80 vs. hand drawing |
| v3 `rgb-context` | Combine nearby field parts (3 m), fill holes ≤ 100 m² | Elies 72 → 60, Rodia 234 → 141 suggestions |
| v4 `rgb-appearance` | Outline simplification + experimental shadow option | Shadow option later **removed** (never reachable in the UI) |
| v5 `rgb-boundaries` | Real edge smoothing (close/open) instead of simplification | Elies edge length 2350 → 1953 m |
| v6 `rgb-interiors` | Bright spots judged by their position in the field | Elies paths 15 → 8, Rodia 54 → 28 |
| v7 `rgb-rows` | Crop-row detection with Fourier transform | Rodia field polygons 62 → 8 |
| v8 `rgb-groups` (current) | Keep different row patterns as separate coloured groups | Elies 4 groups, Rodia 8 groups |

Removed on 09.11.2026 because they were never used by the app: the shadow option
(`appearance.py`), the orange "review overlay" layer and the unused `Detector` interface.
They are still in Git history (commit `10c45b4`).

## Automatic contour simplification

Detection uses a fixed 0.50 m boundary tolerance to reduce redundant vertices.
The simplifier preserves holes, polygon parts, and shared
boundaries, and prevents new overlaps and expansion outside valid raster data.
When these constraints prevent simplification, the original outline is retained.
The detection metadata records the tolerance and vertex counts before and after.
This applies to new proposals; existing saved projects are not rewritten.

Field outlines also use a fixed 2 m detail scale to remove small notches and spurs,
with at most 3% area change before final simplification. The editor offers a single
"Simplify outline" action for existing polygons, with Undo support.

Shared boundaries between touching work areas (including orchards) are simplified
together with a fixed 0.50 m scale. Both sides are updated in one undoable edit,
without changing their combined footprint. Obstacles and paths stay protected.
