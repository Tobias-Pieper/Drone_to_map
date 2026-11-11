"""Coordinate shared work-area edges without changing their combined footprint."""
from shapely import coverage_is_valid, coverage_simplify, geos_version, STRtree
from shapely.geometry import shape
from shapely.ops import unary_union, polygonize
from shapely.errors import GEOSException
from .structure import polygon_parts

def _vertices(geometry):
    parts = list(geometry.geoms) if geometry.geom_type == 'MultiPolygon' else [geometry]
    return sum(len(r.coords) - 1 for p in parts for r in [p.exterior, *p.interiors])


def _topology(geometry):
    parts = list(geometry.geoms) if geometry.geom_type == 'MultiPolygon' else [geometry]
    return len(parts), sorted(len(p.interiors) for p in parts)


def _matched_coverage(original, factor):
    """Node shared edges at the same vertices; reject substantive overlaps.

    Raster clipping/union can leave T junctions with different intermediate
    vertices. Rebuilding the planar faces fixes that without a precision grid
    or any buffer that could move a road, mask edge or field corner.
    """
    union = unary_union(original)
    if (sum(g.area for g in original) - union.area) * factor**2 > 1e-6:
        return None
    tree = STRtree(original)
    owners = [[] for _ in original]
    for face in polygonize(unary_union([g.boundary for g in original])):
        matches = tree.query(face.representative_point(), predicate='covered_by')
        if len(matches):
            owners[int(min(matches))].append(face)
    matched = [unary_union(faces) for faces in owners]
    if (not all(not g.is_empty and g.geom_type in ('Polygon', 'MultiPolygon')
                and _topology(g) == _topology(old) for g, old in zip(matched, original))
            or not coverage_is_valid(matched)
            or union.symmetric_difference(unary_union(matched)).area * factor**2 > 1e-6):
        return None
    return matched


def _within_cleanup_scale(old, new, old_buffer, radius):
    if not old_buffer.covers(new.boundary):
        return False
    if new.boundary.buffer(radius).covers(old.boundary):
        return True
    # A long but narrow spur/notch is a width problem: its tip can be much
    # farther away than its width. Only permit that exception when neither
    # transferred area contains an interior disk of the cleanup radius.
    return (old.difference(new).buffer(-radius).is_empty
            and new.difference(old).buffer(-radius).is_empty)


def clean_group_boundaries(candidates, factor, radius_m, valid_footprint=None):
    """Simplify field boundaries together, conserving a shared partition.

    Roads, obstacles, orchards, existing holes and the valid image mask constrain
    the result. Without a footprint, only shared edges change, conserving union.
    New boundaries must stay near the original. A reverse-distance exception
    allows removal of long narrow spurs/notches at the selected width scale.
    Unsafe/unavailable coverage operations leave input intact.
    """
    indices = [i for i, (_, label, _) in enumerate(candidates) if label in (1, 5)]
    original = [candidates[i][0] for i in indices]
    count = sum(_vertices(g) for g in original)
    metadata = {'group_boundary_vertices_before': count, 'group_boundary_vertices_after': count,
                'group_boundary_cleanup': 'disabled' if not radius_m else 'no_shared_groups',
                'group_boundary_added_area_m2': 0.0, 'group_boundary_removed_area_m2': 0.0}
    if not radius_m or not original or (len(original) < 2 and valid_footprint is None):
        return candidates, metadata
    if geos_version < (3, 12, 0):
        metadata['group_boundary_cleanup'] = 'unsupported_geos'
        return candidates, metadata
    matched = original
    if not coverage_is_valid(original):
        try:
            matched = _matched_coverage(original, factor)
        except GEOSException:
            matched = None
        if matched is None:
            metadata['group_boundary_cleanup'] = 'invalid_input_coverage'
            return candidates, metadata
    radius = radius_m / factor
    buffers = [g.boundary.buffer(radius) for g in original]
    union = unary_union(original)
    protected = unary_union([g for g, label, _ in candidates if label not in (1, 5)]
                            + [shape({'type': 'Polygon', 'coordinates': [list(r.coords)]})
                               for p in polygon_parts(union) for r in p.interiors])
    tolerance = radius
    for _ in range(10):
        try:
            simplified = coverage_simplify(matched, tolerance, simplify_boundary=valid_footprint is not None)
            if valid_footprint is not None:
                simplified = [unary_union(polygon_parts(g.difference(protected).intersection(valid_footprint)))
                              for g in simplified]
            new_union = unary_union(simplified)
            accepted = (all(not g.is_empty and g.geom_type in ('Polygon', 'MultiPolygon')
                and g.is_valid and _topology(g) == _topology(old)
                and _within_cleanup_scale(old, g, buffer, radius)
                for old, g, buffer in zip(original, simplified, buffers))
                and coverage_is_valid(simplified)
                and (valid_footprint is not None or union.symmetric_difference(new_union).area * factor**2 <= 1e-6))
        except GEOSException:
            accepted = False
        if accepted:
            output = list(candidates)
            for i, geometry in zip(indices, simplified):
                _, label, properties = candidates[i]
                output[i] = (geometry, label, properties.copy())
            metadata.update(group_boundary_vertices_after=sum(_vertices(g) for g in simplified),
                            group_boundary_cleanup='applied',
                            group_boundary_added_area_m2=new_union.difference(union).area * factor**2,
                            group_boundary_removed_area_m2=union.difference(new_union).area * factor**2)
            return output, metadata
        tolerance /= 2
    metadata['group_boundary_cleanup'] = 'unchanged_after_validation'
    return candidates, metadata
