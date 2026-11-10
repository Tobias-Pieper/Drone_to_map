# Project history and current status

A diary of the work so far, newest first. Read this first when you continue the work.
Technical details: [detection.md](detection.md), [implementation.md](implementation.md).

## Where things are

| What | Where |
|---|---|
| Team repository (Tobias) | https://github.com/Tobias-Pieper/Drone_to_map (private) |
| New-UI working copy | `~/Downloads/Drone_to_map-ui`, branch `feature/new-ui` (on GitHub) |
| Design (Figma) | https://www.figma.com/design/Zx1j1TOA3zigUt5Eznawfy |
| Drone images | `data/` (not in Git, back up separately) |
| Saved projects, previews | `workspace/` (not in Git, back up separately) |

Start the app:

```bash
source .venv/bin/activate
farm-mapping
```

Then open http://127.0.0.1:8080. After code changes, restart the server and reload the page.

---

## 9 November 2026 – Meeting, new UI and clean-up

**Meeting with Zauberzeug (Florian, Pascal):**

- Add a free-text **description** to each map.
- Store only the **original obstacle outlines**; safety distances depend on the robot.
- Keep the GPS/RTK comparison in the software for now (Zauberzeug may split it out later).
- Map management: use **tags**, not customer-based selection (keep it simple).
- Detection results are **suggestions**: users select, edit, accept or reject each one.
- To-do: overlay surveyed reference data on the stitched images; move the code to the
  Zauberzeug repository; update the software.
- Accuracy below **10 cm** would be ideal. A **charging station** will always be on the map.

**Changes made in the new-UI copy:**

- 2-step layout from Figma: **Open map** (upload + flight details) → **Draw & check areas**,
  with **Export GeoJSON** directly from step 2.
- Flight details: Field and Flight date required (date picker, no future dates);
  drone model, drone class, altitude optional. New **Description** and **Tags**.
- Suggestions can be selected on the map and accepted/rejected one by one.
- Safety zones removed from map and export.
- Fixed: map stayed zoomed out when step 2 was opened from the step list.
- Clean-up of unused code: check-point/accuracy tool (`farm-accuracy`, `templates/`,
  `examples/`), safety zones, the experimental shadow option, review overlays and
  hidden settings. Everything is still in Git history (commit `10c45b4`).
- Docs translated to English.
- Status: 60 tests pass; full flow checked in the browser on macOS.

## 1 November 2026 – Detection improvements (v3 → v8)

The user said: better, but too many small pieces, jagged edges and dark shadow spots.
Step by step, each change was requested and then checked on two test images (Elies, Rodia):

| Version | What was added |
|---|---|
| v3 | Combine nearby field parts (3 m) and fill small holes |
| v4 | Outline simplification and an experimental shadow option (off by default; later removed) |
| v5 | Real edge smoothing that removes small notches and spikes |
| v6 | Bright spots judged by their position (soil inside a field vs. real path) |
| v7 | Crop-row detection (direction + spacing) so striped fields stay in one piece |
| v8 | Different row patterns kept as separate coloured structure groups |

Results and comparison pictures were saved under `workspace/*_check/`. The shadow
problem was never solved: RGB colour alone cannot reliably tell shadows from trees.

## 25 October 2026 – First working prototype (handover by Tobias)

**Working:**

- Separate Python core and local NiceGUI/Leaflet interface.
- Open GeoTIFFs, offline image background, image info (cm/pixel, area in ha, size, CRS).
- Draw, select, edit and delete polygons; move and add corners.
- Undo/Redo, safe project saving and reopening with history.
- Map approval (any edit removes it), neutral WGS84 GeoJSON export.
- First automatic detection (`rgb-structure-v2`): colour rules + orchard rule.

**Test data:**

- `elies_rgb.tif` and `rodia_rgb.tif`: EPSG:32634, about 5 cm/pixel, 1.75 ha and 4.09 ha.
- A hand-drawn reference project for Elies (12 polygons). The detected orchard matched
  it with IoU ≈ 0.80. This is one example only, not a general accuracy number.

**Agreed rule:** regular rows of trees with gaps form **one work area** (orchard).
Single trees, hedges and unstructured groups of trees are obstacles. Being a work
area does not mean the area is drivable; drivability of suggestions stays `unknown`.

**Still open since then:** pre-trained AI models, licence and hardware checks, an
independent reference comparison, area-of-interest analysis, image export,
offline/macOS final test and the robot target format.
