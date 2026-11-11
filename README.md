# Offline Farm Mapping

A local web app that turns a drone orthomosaic (GeoTIFF) into a checked object map
for field robots. Background and goals: `Projektplan_Farm_Mapping_KI.md`.

## Install and start (Linux/macOS)

You need Python 3.12 or newer (check with `python3 --version`). The first install needs internet:

```bash
git clone https://github.com/MemoonaHassan/Drone_to_map.git
cd Drone_to_map
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
farm-mapping
```

Then open http://127.0.0.1:8080 in your browser.

Optional settings:

- `FARM_PORT` changes the port.
- `FARM_HOST=0.0.0.0` makes the app reachable from other computers on the network.
- `FARM_DEV=1` shows an extra box for opening a file by its local path (used for tests).

Run the tests:

```bash
python -m pytest
```

## How the app works (2 steps)

1. **Open map**
   - Upload a GeoTIFF (`.tif`/`.tiff`) or a saved project (`.project.json`).
   - Fill in the flight details: Field and Flight date are required (the date has a
     calendar picker). Drone model, drone class and flight altitude are optional.
   - Add a description and tags, so the map is easy to find later.
2. **Draw & check areas**
   - Draw polygons with **+ Draw polygon**, or let **Detect areas** suggest them.
   - Click suggestions on the map to select them, then accept or reject them one by
     one or all at once.
   - Edit a selected polygon in the editor: category, subcategory, note, move corners
     (a blue midpoint adds a corner; right-click a corner to remove it).
     For holes, removing a corner when only three remain removes the entire hole.
     Undo restores it.
   - Use Undo/Redo, **Save project**, and **Export GeoJSON** (approves the map and
     downloads it).

Uploaded GeoTIFFs are stored in `data/`; projects and preview images in `workspace/`.
When you zoom in far enough, the map loads 256-pixel tiles straight from the original
GeoTIFF (`farm_mapping.tiles`), so 1–2 cm ground detail is visible.

## Automatic suggestions ("Detect areas")

Classic colour rules plus shape and pattern logic (orchards, crop rows, structure
groups, edge smoothing). It is **not** a trained AI model. Path suggestions default to drivability "traversable"; other suggestions default to
"unknown". Every suggestion gets a review note, and existing polygons always take priority.
Detected contours are automatically simplified with a fixed 0.50 m maximum boundary
deviation. Holes and shared boundaries are preserved, and new overlaps
are prevented. No extra contour settings are required.
Minimum area 4 m², analysis size 1600 pixels on the longest side, at most 300 polygons.
Details and limits: [detection.md](docs/detection.md).

## Status and limits

- Only the original obstacle outlines are saved and exported. Safety distances
  depend on the robot (meeting on 09.11.2026).
- The export is a neutral object GeoJSON (WGS84) with description and tags. It is
  not a confirmed Feldfreund navigation map. Approving the map means the map data
  was checked; it is not a safety certification.
- No online tile servers are used, but fully offline use has not yet been tested in
  a browser without network.
- RGB bands 1–3 are the current default; multispectral images are not supported yet.

Removed on 09.11.2026 because they were not used in the interface: the check-point /
accuracy tool (`farm-accuracy`, `templates/`, `examples/`), safety zones and the
experimental shadow option of the detection. The earlier version is still in Git
history (commit `10c45b4`).

## More documentation

- [Architecture and open questions](docs/implementation.md)
- [How detection works](docs/detection.md)
- [Project history and current status](docs/session-status.md)
- [Git and GitHub guide](docs/version-control.md)
- [CHANGELOG.md](CHANGELOG.md)

Drone images (`.tif`) and edited map projects are not stored in Git. Back them up separately.

Field outlines also use a fixed 2 m detail scale to remove small notches and spurs,
with at most 3% area change before final simplification. The editor offers a single
"Simplify outline" action for existing polygons, with Undo support.

Shared boundaries between touching work areas (including orchards) are simplified
together with a fixed 0.50 m scale. Both sides are updated in one undoable edit,
without changing their combined footprint. Obstacles and paths stay protected.

Repeated clicks on "Simplify outline" try stronger defaults (0.5, 1, 1.5,
then 2 m), skipping levels that remove no vertices. The level is saved per polygon
and restored by Undo/Redo. The automatic detection default remains 0.5 m.

Detection smooths field exteriors with a default 1.5 m close/open radius before
partitioning and contour simplification. Small notches and spikes are removed;
paths, obstacles, existing holes, and the valid image footprint constrain smoothing.
