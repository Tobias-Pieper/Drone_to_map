"""Fixed contour defaults for detection; no additional UI settings."""
from shapely.geometry import shape
from ..core import Project, make_feature, project_geometry
from ..generalization import _simple_geometry
from ..simplification import metric_crs
from shapely.geometry import mapping
from shapely.ops import unary_union
from ..simplification import preview_simplification, vertex_count

from .shared import clean_group_boundaries

CONTOUR_TOLERANCE_M = 0.50


def simplify_candidates(candidates, source_crs, footprint):
    categories = {1: ('work_area', 'field'), 2: ('navigable_area', 'path'),
                  3: ('obstacle', 'building'), 4: ('obstacle', 'tree'),
                  5: ('work_area', 'orchard')}
    features = [make_feature(geometry, *categories[label]) for geometry, label, _ in candidates]
    draft = Project('Contour defaults', '', {'crs': source_crs}, features=features)
    before = sum(vertex_count(shape(f['geometry'])) for f in features)
    for feature, (_, label, _) in zip(features, candidates):
        if label != 1:
            continue
        source = shape(feature['geometry'])
        metric = metric_crs(source_crs, source)
        original = project_geometry(source, source_crs, metric)
        mask = project_geometry(footprint, source_crs, metric)
        neighbors = unary_union([project_geometry(shape(f['geometry']), source_crs, metric)
                                 for f in features if f is not feature])
        changed, _ = _simple_geometry(original, mask, neighbors.difference(original), 2.0)
        if (vertex_count(changed) < vertex_count(original)
                and abs(changed.area / original.area - 1) <= .03):
            feature['geometry'] = mapping(project_geometry(changed, metric, source_crs))
    for feature in features:
        preview = preview_simplification(draft, feature['id'], CONTOUR_TOLERANCE_M, preserve_corners=False)
        changed = shape(preview.geometry)
        original = shape(feature['geometry'])
        # Keep original outlines rather than clipping them back to pixel edges.
        if (preview.after_count < preview.before_count
                and changed.difference(footprint).difference(original).area <= 1e-8):
            feature['geometry'] = preview.geometry
    output = [(shape(f['geometry']), label, props)
              for f, (_, label, props) in zip(features, candidates)]
    output = simplify_shared(output, source_crs)
    return output, {'contour_tolerance_m': CONTOUR_TOLERANCE_M, 'field_contour_detail_m': 2.0,
                    'contour_vertices_before': before,
                    'contour_vertices_after': sum(vertex_count(g) for g, _, _ in output)}


def simplify_selected(candidates, index, source_crs, footprint=None, tolerance_m=CONTOUR_TOLERANCE_M):
    """Simplify one saved polygon while preserving all its neighbors."""
    geometry, label, props = candidates[index]
    features = [make_feature(g, 'work_area') for g, _, _ in candidates]
    metric = metric_crs(source_crs, geometry)
    original = project_geometry(geometry, source_crs, metric)
    neighbors = unary_union([project_geometry(g, source_crs, metric)
                             for i, (g, _, _) in enumerate(candidates) if i != index])
    if label == 1:
        # Saved outlines define the extent; allow only local contour movement.
        mask = (original.buffer(4 * tolerance_m) if footprint is None
                else project_geometry(footprint, source_crs, metric))
        changed, _ = _simple_geometry(original, mask, neighbors.difference(original), 4 * tolerance_m)
        if (vertex_count(changed) < vertex_count(original)
                and abs(changed.area / original.area - 1) <= .03):
            features[index]['geometry'] = mapping(project_geometry(changed, metric, source_crs))
    draft = Project('Simplify outline', '', {'crs': source_crs}, features=features)
    preview = preview_simplification(draft, features[index]['id'], tolerance_m,
                                     preserve_corners=False)
    result = shape(preview.geometry)
    if footprint is not None and result.difference(footprint).difference(geometry).area > 1e-8:
        return shape(features[index]['geometry'])
    return result


def simplify_shared(candidates, source_crs, selected_index=None, tolerance_m=CONTOUR_TOLERANCE_M):
    """Update both sides of shared work-area edges in a single operation."""
    work = [i for i, (_, label, _) in enumerate(candidates) if label in (1, 5)]
    if selected_index is not None:
        if selected_index not in work:
            return candidates
        connected = {selected_index}
        while True:
            added = {i for i in work if i not in connected and any(
                candidates[i][0].boundary.intersection(candidates[j][0].boundary).length > 1e-8
                for j in connected)}
            if not added:
                break
            connected.update(added)
        work = sorted(connected)
    if len(work) < 2:
        return candidates
    metric = metric_crs(source_crs, candidates[work[0]][0])
    projected = [(project_geometry(g, source_crs, metric), label if i in work else 3, props)
                 for i, (g, label, props) in enumerate(candidates)]
    cleaned, metadata = clean_group_boundaries(projected, 1.0, tolerance_m)
    if metadata['group_boundary_cleanup'] != 'applied':
        return candidates
    result = list(candidates)
    for i in work:
        old, label, props = candidates[i]
        result[i] = (project_geometry(cleaned[i][0], metric, source_crs), label, props)
    return result


def simplify_project_outline(project, feature_id, footprint):
    """Try progressively stronger defaults; record only edits removing vertices."""
    from copy import deepcopy
    labels = {'field': 1, 'orchard': 5, 'path': 2, 'building': 3, 'tree': 4}
    index = next(i for i, f in enumerate(project.features) if f['id'] == feature_id)
    target = project.features[index]
    previous = target['properties'].get('outline_simplification_tolerance_m', 0)
    before = vertex_count(shape(target['geometry']))
    candidates = [(shape(f['geometry']), labels.get(f['properties']['subcategory'],
                   {'work_area': 1, 'navigable_area': 2, 'obstacle': 3}[f['properties']['category']]), {})
                  for f in project.features]
    for tolerance in (.5, 1.0, 1.5, 2.0):
        if tolerance <= previous:
            continue
        proposed = simplify_shared(candidates, project.raster['crs'], index, tolerance)
        geometry = simplify_selected(proposed, index, project.raster['crs'], footprint, tolerance)
        after = vertex_count(geometry)
        if after >= before:
            continue
        proposed[index] = (geometry, proposed[index][1], proposed[index][2])
        features = deepcopy(project.features)
        for f, (outline, _, _) in zip(features, proposed):
            if not shape(f['geometry']).equals_exact(outline, 0):
                f['geometry'] = mapping(outline)
                f['properties'].update(review_status='manually_edited',
                                       outline_simplification_tolerance_m=tolerance)
        project.edit(features)
        return before, after, tolerance
    return before, before, previous
