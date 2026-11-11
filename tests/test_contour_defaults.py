from shapely.geometry import Polygon, box
from farm_mapping.detection.contours import simplify_candidates


def test_fixed_defaults_reduce_vertices_and_preserve_properties():
    geometry = Polygon([(0, 0), (2, .02), (4, -.02), (5, .1), (6, -.02),
                        (8, .02), (10, 0), (10, 10), (0, 10)])
    properties = {'structure_group': 'rows-1'}
    candidates = [(geometry, 1, properties)]
    result, metadata = simplify_candidates(candidates, 'EPSG:32634', box(-1, -1, 11, 11))
    changed, label, props = result[0]
    assert metadata['contour_tolerance_m'] == .5
    assert metadata['contour_vertices_after'] < metadata['contour_vertices_before']
    assert changed.is_valid
    assert label == 1 and props == properties
    assert candidates[0][0].equals_exact(geometry, 0)


def test_simplification_does_not_expand_outside_valid_image():
    geometry = Polygon([(0, 0), (5, .1), (10, 0), (10, 10), (0, 10)])
    result, metadata = simplify_candidates([(geometry, 2, {})], 'EPSG:32634', geometry)
    assert result[0][0].equals_exact(geometry, 0)
    assert metadata['contour_vertices_after'] == metadata['contour_vertices_before']


def test_simple_field_contour_removes_pixel_notches_without_changing_neighbor():
    from copy import deepcopy
    from farm_mapping.detection.contours import simplify_selected
    # A comb of shallow notches along a long field edge.
    edge = [(i, .3 if i % 2 else 0) for i in range(31)]
    field = Polygon(edge + [(30, 20), (0, 20)])
    neighbor = box(31, 0, 35, 20)
    candidates = [(field, 1, {}), (neighbor, 3, {})]
    before = deepcopy(candidates)
    result = simplify_selected(candidates, 0, 'EPSG:32634', box(-1, -1, 40, 30))
    assert result.is_valid
    assert len(result.exterior.coords) < 10
    assert result.intersection(neighbor).area == 0
    assert abs(result.area / field.area - 1) < .03
    assert candidates == before


def test_shared_field_orchard_boundary_is_simplified_on_both_sides():
    from shapely.ops import unary_union
    from farm_mapping.detection.contours import simplify_shared
    shared = [(10 + (.05 if i % 2 else 0), i) for i in range(21)]
    left = Polygon([(0, 0), *shared, (0, 20)])
    right = Polygon([*reversed(shared), (20, 0), (20, 20)])
    distant = box(100, 100, 110, 110)
    candidates = [(left, 1, {}), (right, 5, {}), (distant, 1, {})]
    result = simplify_shared(candidates, 'EPSG:32634', 0)
    a, b = result[0][0], result[1][0]
    assert len(a.exterior.coords) < len(left.exterior.coords) / 2
    assert len(b.exterior.coords) < len(right.exterior.coords) / 2
    assert a.intersection(b).area == 0
    assert unary_union([a, b]).equals(unary_union([left, right]))
    assert 20 <= a.boundary.intersection(b.boundary).length < 20.01
    assert result[2][0].equals_exact(distant, 0)


def test_shared_cleanup_keeps_building_boundary_exact():
    from farm_mapping.detection.contours import simplify_shared
    shared = [(10 + (.05 if i % 2 else 0), i) for i in range(21)]
    left = Polygon([(0, 0), *shared, (0, 20)])
    building = Polygon([*reversed(shared), (20, 0), (20, 20)])
    result = simplify_shared([(left, 1, {}), (building, 3, {})], 'EPSG:32634', 0)
    assert result[0][0].equals_exact(left, 0)
    assert result[1][0].equals_exact(building, 0)


def test_repeat_simplification_is_stronger_and_undo_restores_previous_level(tmp_path):
    from shapely.geometry import Point, shape
    from farm_mapping.core import Project, make_feature
    from farm_mapping.detection.contours import simplify_project_outline
    from farm_mapping.simplification import vertex_count
    feature = make_feature(Point(0, 0).buffer(20, quad_segs=64), 'obstacle', 'building')
    project = Project('Repeated simplification', '', {'crs': 'EPSG:32634'}, features=[feature])
    footprint = box(-30, -30, 30, 30)
    first = simplify_project_outline(project, feature['id'], footprint)
    second = simplify_project_outline(project, feature['id'], footprint)
    assert second[1] < first[1] < first[0]
    assert second[2] > first[2]
    project.undo()
    assert vertex_count(shape(project.features[0]['geometry'])) == first[1]
    assert project.features[0]['properties']['outline_simplification_tolerance_m'] == first[2]
    project.redo()
    project.save(tmp_path / 'repeat.json')
    restored = Project.load(tmp_path / 'repeat.json')
    assert restored.features[0]['properties']['outline_simplification_tolerance_m'] == second[2]
    for _ in range(5):
        simplify_project_outline(restored, feature['id'], footprint)
    history = len(restored._undo)
    before, after, _ = simplify_project_outline(restored, feature['id'], footprint)
    assert before == after
    assert len(restored._undo) == history
