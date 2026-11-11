"""Preview and apply contour simplification without changing project data early."""
from copy import deepcopy
from dataclasses import dataclass
import math

from shapely.geometry import LineString, Polygon, MultiPolygon, shape, mapping
from shapely.ops import unary_union
from shapely.prepared import prep

from .core import project_geometry, validate_feature
from pyproj import CRS

def metric_crs(source_crs, geometry):
    """Use the source CRS if metric, otherwise a local azimuthal metric CRS."""
    source = CRS.from_user_input(source_crs)
    if source.is_projected and all(abs(axis.unit_conversion_factor - 1) < 1e-12
                                   for axis in source.axis_info[:2]):
        return source
    center = project_geometry(geometry, source, 'EPSG:4326').centroid
    return CRS.from_proj4(f'+proj=aeqd +lat_0={center.y} +lon_0={center.x} '
                         '+datum=WGS84 +units=m +no_defs')



def parts(geometry):
    return list(geometry.geoms) if geometry.geom_type == 'MultiPolygon' else [geometry]


def rings(geometry):
    return [ring for part in parts(geometry) for ring in [part.exterior, *part.interiors]]


def vertex_count(geometry):
    return sum(len(ring.coords) - 1 for ring in rings(geometry))


def _simplify_ring(ring, tolerance, fixed, preserve_corners=True):
    coordinates = list(ring.coords)
    count = len(coordinates) - 1
    line = LineString(coordinates * 3)
    perimeter = ring.length
    support = min(4 * tolerance, perimeter / 20)
    anchors = {0, *fixed}
    distance = 0.0
    for index, point in enumerate(coordinates[:-1]):
        # Judge corners over a longer section, rather than pixel-sized zigzags.
        before = line.interpolate(perimeter + distance - support)
        after = line.interpolate(perimeter + distance + support)
        incoming = (point[0] - before.x, point[1] - before.y)
        outgoing = (after.x - point[0], after.y - point[1])
        denominator = math.hypot(*incoming) * math.hypot(*outgoing)
        if preserve_corners and denominator and sum(a*b for a, b in zip(incoming, outgoing)) / denominator <= 0.5:
            anchors.add(index)  # at least 60 degrees of sustained turning
        distance += math.dist(point[:2], coordinates[index + 1][:2])
    # Split a closed ring at two distinct vertices, even if there are no corners.
    anchors.add(max(range(count), key=lambda i: math.dist(coordinates[0][:2], coordinates[i][:2])))
    ordered = sorted(anchors) + [count]
    result = []
    for start, end in zip(ordered, ordered[1:]):
        segment = LineString(coordinates[start:end + 1]).simplify(tolerance, preserve_topology=True)
        result.extend(list(segment.coords)[:-1])
    result.append(result[0])
    # Very small rings must not disappear, even at a very large tolerance.
    return result if len(set(result[:-1])) >= 3 else coordinates


def _candidate(original, tolerance, fixed, preserve_corners=True):
    result = []
    for part_index, part in enumerate(parts(original)):
        outlines = []
        for ring_index, ring in enumerate([part.exterior, *part.interiors]):
            locked = {index for p, r, index in fixed if p == part_index and r == ring_index}
            outlines.append(_simplify_ring(ring, tolerance, locked, preserve_corners))
        result.append(Polygon(outlines[0], outlines[1:]))
    return MultiPolygon(result) if original.geom_type == 'MultiPolygon' else result[0]


def _within_tolerance(original, changed, tolerance):
    # Buffer coverage tests the complete line segments in both directions,
    # rather than just a sampled/discrete Hausdorff distance at vertices.
    return all(a.buffer(tolerance).covers(b) and b.buffer(tolerance).covers(a)
               for a, b in zip(rings(original), rings(changed)))


def _shared_vertices(source, neighbors):
    """Keep edges touching shared boundaries, including holes and contact points."""
    shared = source.boundary.intersection(unary_union([g.boundary for g in neighbors]))
    if shared.is_empty:
        return set()
    contact = prep(shared)
    locked = set()
    for p, part in enumerate(parts(source)):
        for r, ring in enumerate([part.exterior, *part.interiors]):
            coordinates = list(ring.coords)
            count = len(coordinates) - 1
            for i in range(count):
                if contact.intersects(LineString(coordinates[i:i + 2])):
                    locked.update({(p, r, i), (p, r, (i + 1) % count)})
    return locked


def _new_overlap(original, changed, neighbors):
    # Existing overlap is allowed, but may not grow into any new area.
    added = changed.difference(original).intersection(neighbors)
    return added if added.area > 1e-8 else None


def _conflict_vertices(original, changed, overlap):
    """Restore only simplified spans whose envelopes meet a new overlap.

    Every replacement chord and the area swept by it lie inside the envelope
    of its original vertex chain. Envelopes are deliberately conservative:
    false positives keep extra vertices instead of admitting an overlap.
    """
    locked = set()
    for p, (old_part, new_part) in enumerate(zip(parts(original), parts(changed))):
        for r, (old, new) in enumerate(zip([old_part.exterior, *old_part.interiors],
                                          [new_part.exterior, *new_part.interiors])):
            coordinates = list(old.coords)
            retained = set(new.coords)
            indices = [i for i, coordinate in enumerate(coordinates[:-1]) if coordinate in retained]
            indices.append(len(coordinates) - 1)
            for start, end in zip(indices, indices[1:]):
                if end > start + 1 and overlap.intersects(LineString(coordinates[start:end + 1]).envelope):
                    locked.update((p, r, i) for i in range(start + 1, end))
    return locked


@dataclass
class SimplificationPreview:
    feature_id: str
    revision: int
    source_crs: str
    original_features: list
    geometry: dict
    tolerance_m: float
    before_count: int
    after_count: int
    before_area_m2: float
    after_area_m2: float
    neighbor_limited: bool = False

    @property
    def area_change_percent(self):
        return (self.after_area_m2 / self.before_area_m2 - 1) * 100


def preview_simplification(project, feature_id, tolerance_m=0.20, fixed_vertices=(), preserve_corners=True):
    try:
        tolerance = float(tolerance_m)
    except (ValueError, TypeError):
        raise ValueError('Tolerance must be a positive number in meters.') from None
    if not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError('Tolerance must be finite and greater than zero meters.')
    feature = next((f for f in project.features if f['id'] == feature_id), None)
    if feature is None:
        raise ValueError('Please select a polygon.')
    validate_feature(feature)
    source = shape(feature['geometry'])
    metric = metric_crs(project.raster['crs'], source)
    original = project_geometry(source, project.raster['crs'], metric)
    valid_indices = {(p, r, i) for p, part in enumerate(parts(original))
                     for r, ring in enumerate([part.exterior, *part.interiors])
                     for i in range(len(ring.coords) - 1)}
    fixed = set(fixed_vertices)
    if not fixed <= valid_indices:
        raise ValueError('A fixed vertex is no longer present.')

    neighbors = [shape(f['geometry']) for f in project.features if f['id'] != feature_id]
    shared = _shared_vertices(source, neighbors)
    neighbor_limited = bool(shared - fixed)
    fixed.update(shared)
    metric_neighbors = unary_union([project_geometry(g, project.raster['crs'], metric) for g in neighbors])

    # Invalid candidates are retried conservatively. This never repairs geometry
    # by dropping holes or parts, or by creating new vertices with buffer(0).
    changed = original
    effective_tolerance = tolerance
    for _ in range(24):
        candidate = _candidate(original, effective_tolerance, fixed, preserve_corners)
        if not candidate.is_valid or candidate.is_empty or not _within_tolerance(original, candidate, tolerance):
            effective_tolerance /= 2
            continue
        overlap = _new_overlap(original, candidate, metric_neighbors)
        if overlap is None:
            changed = candidate
            break
        neighbor_limited = True
        additional = _conflict_vertices(original, candidate, overlap) - fixed
        if not additional:
            break  # fallback to the unchanged original rather than a conflicting contour
        fixed.update(additional)
    # Retained vertices use their exact SOURCE coordinates (including fixed
    # points), avoiding round-trip projection noise in geographic/foot CRSs.
    coordinates = {tuple(m): tuple(s) for mr, sr in zip(rings(original), rings(source))
                   for m, s in zip(mr.coords, sr.coords)}
    restored = []
    for part in parts(changed):
        outlines = [[coordinates[tuple(c)] for c in ring.coords]
                    for ring in [part.exterior, *part.interiors]]
        restored.append(Polygon(outlines[0], outlines[1:]))
    output = MultiPolygon(restored) if source.geom_type == 'MultiPolygon' else restored[0]
    if not output.is_valid:
        raise ValueError('The simplified geometry is invalid in the project CRS.')
    return SimplificationPreview(feature_id, project.revision, project.raster['crs'],
                                 deepcopy(project.features), mapping(output), tolerance,
                                 vertex_count(original), vertex_count(changed), original.area, changed.area,
                                 neighbor_limited)


def apply_simplification(project, preview):
    if (preview.revision != project.revision or preview.source_crs != project.raster['crs']
            or preview.original_features != project.features):
        raise ValueError('The map has changed. Please create a new simplification preview.')
    if preview.after_count >= preview.before_count:
        return False
    features = deepcopy(project.features)
    feature = next(f for f in features if f['id'] == preview.feature_id)
    feature['geometry'] = deepcopy(preview.geometry)
    feature['properties']['review_status'] = 'manually_edited'
    project.edit(features)
    return True
