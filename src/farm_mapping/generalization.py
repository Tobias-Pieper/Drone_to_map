"""Simple field contours with explicit, atomic updates to provisional neighbors."""
from copy import deepcopy
from dataclasses import dataclass, field
import math

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.features import shapes
from rasterio.transform import Affine
from shapely.geometry import LineString, Polygon, MultiPolygon, shape, mapping
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from .core import project_geometry, validate_feature
from .simplification import metric_crs
from .simplification import SimplificationPreview, parts, vertex_count


@dataclass
class SimpleContourPreview(SimplificationPreview):
    updated_features: list = field(default_factory=list)
    adjusted_neighbor_ids: list = field(default_factory=list)
    removed_neighbor_ids: list = field(default_factory=list)
    mask_limited: bool = False


def _footprint(project, feature):
    project.verify_raster()
    with rasterio.open(project.raster_path) as src:
        size = feature['properties'].get('detection_metadata', {}).get('analysis_size')
        if size:
            width, height = size
        else:
            scale = min(1, 1600 / max(src.width, src.height))
            width, height = max(1, round(src.width * scale)), max(1, round(src.height * scale))
        valid = src.dataset_mask(out_shape=(height, width), resampling=Resampling.nearest) > 0
        t = src.transform
        sx, sy = src.width / width, src.height / height
        affine = Affine(t.a * sx, t.b * sy, t.c, t.d * sx, t.e * sy, t.f)
        return unary_union([shape(g) for g, _ in shapes(valid.astype('uint8'), mask=valid, transform=affine)])


def _fit_inside_mask(polygon, mask, detail):
    """Move only edge endpoints that cross the crop inward, retaining few nodes.

    Clipping a 24-point contour to a pixel staircase otherwise recreates a
    hundred vertices. Inward normals give a conservative fit without inventing
    field area outside the image. Fall back to exact clipping if needed.
    """
    if mask.covers(polygon):
        return polygon, False
    coordinates = np.asarray(orient(polygon, sign=1).exterior.coords[:-1]).copy()
    initial = coordinates.copy()
    for _ in range(20):
        offsets = np.zeros_like(coordinates)
        for i, start in enumerate(coordinates):
            j = (i + 1) % len(coordinates)
            end = coordinates[j]
            if not mask.covers(LineString([start, end])):
                dx, dy = end - start
                length = math.hypot(dx, dy)
                if length:
                    normal = np.array([-dy, dx]) / length * (detail / 40)
                    offsets[i] += normal
                    offsets[j] += normal
        if not offsets.any():
            break
        coordinates += offsets
        if np.max(np.linalg.norm(coordinates - initial, axis=1)) > detail / 2:
            break
        candidate = Polygon(coordinates)
        if candidate.is_valid and mask.covers(candidate):
            return candidate, True
    return polygon.intersection(mask), True


def _simple_geometry(original, mask, protected, detail):
    result = []
    mask_limited = False
    for polygon in parts(original):
        exterior = Polygon(polygon.exterior)
        holes = unary_union([Polygon(ring) for ring in polygon.interiors])
        chosen = polygon
        for attempt in range(8):
            radius = detail / 2**attempt
            closed = exterior.buffer(radius, join_style=2, mitre_limit=2).buffer(
                -radius, join_style=2, mitre_limit=2)
            # Limit new fill before opening, so a comb of thin spurs cannot
            # turn into a broad, invented extension of the field.
            closed = closed.intersection(exterior.buffer(radius / 2))
            opened = closed.buffer(-radius, join_style=2, mitre_limit=2).buffer(
                radius, join_style=2, mitre_limit=2)
            if opened.is_empty or opened.geom_type != 'Polygon':
                continue
            candidate = opened.simplify(radius * .75, preserve_topology=True)
            candidate, fitted = _fit_inside_mask(candidate, mask, radius)
            candidate = candidate.difference(holes).difference(protected)
            if (candidate.geom_type == 'Polygon' and not candidate.is_empty and candidate.is_valid
                    and len(candidate.interiors) == len(polygon.interiors)
                    and candidate.difference(exterior.buffer(2 * detail)).area <= 1e-8):
                chosen = candidate
                mask_limited |= fitted
                break
        result.append(chosen)
    geometry = MultiPolygon(result) if original.geom_type == 'MultiPolygon' else result[0]
    if not geometry.is_valid:
        raise ValueError('The simple contour would connect or overlap polygon parts.')
    return geometry, mask_limited

