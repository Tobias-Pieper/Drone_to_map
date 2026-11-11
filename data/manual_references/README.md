# GPS reference surveys

Original field survey exports for Goldberg and H14, shared for use with this
mapping project. Source geometries have not been repaired or simplified.

| Survey | Polygons | Reference points |
| --- | ---: | ---: |
| Goldberg | 15 | 5 |
| H14 | 9 | 4 |

## Files and coordinates

Each shapefile consists of matching `.shp`, `.shx`, `.dbf`, and `.prj` files.
Keep these files together. KML exports and the original ZIP archives are also
included. All shapefile coordinate reference systems are WGS84 (EPSG:4326).
Polygons and reference points include Z coordinates; do not assume a vertical
datum without checking the survey settings.

## Names and categories

- `B`: Building (obstacle, building).
- `F`: Field (work area, field).
- `W`: Way (navigable area, path).
- `P`: Parcel; the intended land-use category still needs confirmation.
- `Road`: Path.
- `Obstacle`: Obstacle; the subtype still needs confirmation.
- `GCPs`: Reference points, separate from the surveyed polygons.

Polygon attribute tables contain names rather than explicit application
categories. Reference point tables additionally contain GPS status, standard
deviation fields, height, and survey date/time. These values do not by themselves
establish the absolute accuracy of the polygon boundaries.

## Known limitations

Initial geometry validation found self-intersections in:

- Goldberg: `B1`, `Obstacle`, `P1.1`.
- H14: `P2`, `W1`.

Review and repair working copies before using these polygons for area comparison
or importing them into an editor requiring valid polygons. Keep originals intact.
The relationship between `P1` and `P1.1` (Goldberg), and between `P4` and `P4.2`
(H14), still needs confirmation; do not assume they are independent parcels.

The local sample raster `data/elies_rgb.tif` covers a different location and
cannot be used to compare these surveys. Matching orthomosaics are required.
The application does not currently import these SHP/KML reference layers.
