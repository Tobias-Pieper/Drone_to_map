# Architecture and open questions

How the code is organised, what the project file and the export look like, which
libraries are used, and what is still open.

## 1. The parts of the app

```
Browser (localhost)  ←→  app.py  ──→  core.py      (project data, undo, save, export)
                               ├──→  raster.py    (open GeoTIFF, preview, size/area)
                               ├──→  tiles.py     (sharp map tiles when zooming in)
                               ├──→  editing.py   (move / add polygon corners)
                               ├──→  paths.py     (check file paths)
                               └──→  detection/   ("Detect areas" suggestions)
```

| Module | Job |
|---|---|
| `app.py` | The user interface (NiceGUI + Leaflet map). Two steps: **Open map** (upload + flight details) and **Draw & check areas** (draw, detect, edit, export). Runs a local web server on 127.0.0.1. |
| `core.py` | The `Project`: polygons, flight details, description, tags, approval. Checks polygons, converts coordinates, keeps Undo/Redo history, saves/loads the project file and builds the GeoJSON. Has no UI code. |
| `raster.py` | Opens and checks a GeoTIFF, calculates resolution (cm/pixel) and image area (ha), makes the small preview picture. |
| `tiles.py` | Cuts 256×256 map tiles from the **original** GeoTIFF on demand, so you can zoom in to 1–2 cm detail without a pre-built tile pyramid. |
| `editing.py` | Moving a corner and inserting a corner on an edge (the blue **+**). |
| `paths.py` | Checks that a file exists and has the right type before opening it. |
| `detection/` | Automatic suggestions. See [detection.md](detection.md). |

## 2. Project file (`*.project.json`)

One JSON file per map, saved in `workspace/` (written safely: temp file, then replace).

| Field | Content |
|---|---|
| `name`, `raster_path` | Project name and path of the original GeoTIFF (the image is **referenced, not copied**) |
| `raster` | Image info: coordinate system (WKT), size, bounds, resolution, area, SHA-256 checksum |
| `features` | The polygons, stored in the **image's own coordinate system** |
| `flight` | `map_id`, `farm`, `flight_date`, `drone_model`, `drone_class`, `flight_altitude_m` |
| `description`, `tags` | Free text and tags for finding maps later |
| `approved`, `revision` | Approval state and a change counter |
| `_undo`, `_redo` | Undo/Redo history (kept when saving) |

Rules:

- If the original GeoTIFF is missing or changed (checksum differs), the project will not open.
- Every change (edit, accept, undo, redo) removes the approval.
- Older project files still open; old fields (`safety_distances`, `reference_points`,
  `measurements`) are ignored.

Each polygon has these properties: `id`, `category` (`work_area`, `navigable_area`,
`obstacle`), `subcategory` (free text, e.g. `field`, `tree`), `traversability` (set
automatically from the category), `review_status`, `review_flag`, optional `notes`
and, for suggestions, detection metadata.

## 3. Export (GeoJSON)

**Export GeoJSON** approves the map and downloads `<map_id>.geojson`:

- Coordinates in **WGS84** (longitude, latitude), as GeoJSON requires.
- Extra block `farm_mapping` with: description, tags, original coordinate system,
  approved, revision, format `neutral-draft-v1`, `robot_schema_verified: false`.
- Only the **original obstacle outlines** are exported. Safety distances depend on the
  robot and are not calculated here (decision of the meeting on 09.11.2026).
- This is a neutral format, **not** a confirmed Feldfreund navigation map.

## 4. Libraries and licences

| Library | Used for | Licence |
|---|---|---|
| NiceGUI | web UI and Leaflet map | MIT |
| Rasterio | reading GeoTIFFs, reprojection, tiles | BSD-3-Clause |
| PyProj | coordinate conversion | MIT |
| Shapely | polygon geometry | BSD-3-Clause |
| NumPy | image arrays | BSD-3-Clause |
| Pillow | PNG images, median filter | HPND |
| Pytest | tests | MIT |

This is a guide only. Before sharing the software, check the licences of the exact
installed versions and their dependencies. No AI model or model weights are used.

Useful API docs:

- https://nicegui.io/documentation/leaflet
- https://rasterio.readthedocs.io/en/stable/topics/reproject.html

## 5. Next steps

From the meeting on 09.11.2026:

1. Overlay manually surveyed reference data on the stitched images.
2. Move the code to the Zauberzeug repository.
3. Keep updating the software to the agreed changes.

Technical:

4. Add a **charging station** point type (it will always be on the map).
5. Compare pre-trained AI models against a hand-labelled reference set.
6. Test full offline use in a browser without network, on Linux and macOS.
7. Agree the target robot format (Feldfreund schema).

## 6. Open questions

- Which extra area types are needed (headlands, gates, no-go zones, …)?
- Target accuracy: the company named **< 10 cm** as ideal. How should it be measured?
  (The old check-point tool was removed on 09.11.2026; it is in Git history, commit `10c45b4`.)
- Hardware, real datasets, licence of any future model weights.
- Autosave vs. the manual **Save project** button.

## 7. Current status

- 60 automatic tests pass (`python -m pytest`).
- The full flow was checked in the browser on macOS on 09.11.2026: open map, flight
  form, draw, detect, accept, edit, undo, save.
- Not yet checked: real orthomosaics from the company, offline browser test, Linux.
