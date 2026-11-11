from copy import deepcopy
import math

import pytest
from shapely.geometry import Polygon, MultiPolygon, Point, box, shape

from farm_mapping.core import Project, make_feature, project_geometry
from farm_mapping.simplification import preview_simplification, apply_simplification, rings


def project(geometry, crs='EPSG:32632'):
    p = Project('Simplification', '/unused', {'crs': crs})
    p.edit([make_feature(geometry)])
    return p


def outline():
    return Polygon([(0, 0), (2, .02), (4, -.02), (5, .1), (6, -.02), (8, .02),
                    (10, 0), (10, 10), (0, 10)])


def test_default_preview_is_atomic_and_apply_undo_redo_save(tmp_path):
    p = project(outline())
    p.approve()
    before = deepcopy(p.features)
    revision, history = p.revision, len(p._undo)
    result = preview_simplification(p, p.features[0]['id'])
    assert result.tolerance_m == .20
    assert result.after_count == 4 < result.before_count
    assert p.features == before and p.approved
    assert p.revision == revision and len(p._undo) == history
    assert result.area_change_percent == pytest.approx((100 / outline().area - 1) * 100)
    assert apply_simplification(p, result)
    assert not p.approved
    assert p.features[0]['properties']['review_status'] == 'manually_edited'
    p.save(tmp_path / 'simplified.json')
    assert Project.load(tmp_path / 'simplified.json').features[0]['geometry']['coordinates']
    p.undo()
    assert p.features[0]['geometry'] == before[0]['geometry']
    p.redo()
    assert shape(p.features[0]['geometry']).equals(box(0, 0, 10, 10))


def test_variable_tolerance_and_exact_fixed_point():
    p = project(outline())
    identifier = p.features[0]['id']
    small = preview_simplification(p, identifier, .001)
    large = preview_simplification(p, identifier, .2)
    assert small.after_count > large.after_count
    fixed = preview_simplification(p, identifier, .2, [(0, 0, 3)])
    assert (5., .1) in shape(fixed.geometry).exterior.coords
    assert fixed.after_count > large.after_count
    # The real square corners survive even at a very large tolerance.
    huge = preview_simplification(p, identifier, 100)
    assert {(0., 0.), (10., 0.), (10., 10.), (0., 10.)} <= set(shape(huge.geometry).exterior.coords)


def test_curve_holes_and_parts_keep_complete_boundary_within_tolerance():
    outer = Point(0, 0).buffer(10, quad_segs=64)
    holed = Polygon(outer.exterior.coords, [Point(0, 0).buffer(2, quad_segs=32).exterior.coords])
    geometry = MultiPolygon([holed, Point(30, 0).buffer(4, quad_segs=32)])
    p = project(geometry)
    result = preview_simplification(p, p.features[0]['id'], .2)
    changed = shape(result.geometry)
    assert changed.is_valid and len(changed.geoms) == 2
    assert len(changed.geoms[0].interiors) == 1
    assert 12 < result.after_count < result.before_count
    for a, b in zip(rings(geometry), rings(changed)):
        assert a.buffer(.2).covers(b)
        assert b.buffer(.2).covers(a)


@pytest.mark.parametrize('crs', ['EPSG:4326', 'EPSG:2263'])
def test_meters_in_geographic_and_feet_crs_with_exact_fixed_coordinate(crs):
    # Local metre-scale geometry near New York, represented in each source CRS.
    metric = '+proj=aeqd +lat_0=40.7 +lon_0=-74 +datum=WGS84 +units=m'
    source = project_geometry(outline(), metric, crs)
    p = project(source, crs)
    result = preview_simplification(p, p.features[0]['id'], .2, [(0, 0, 3)])
    changed = shape(result.geometry)
    assert result.after_count < result.before_count
    assert source.exterior.coords[3] in changed.exterior.coords
    assert result.before_area_m2 == pytest.approx(outline().area, rel=1e-5)
    actual = project_geometry(changed, crs, metric)
    assert outline().boundary.buffer(.20001).covers(actual.boundary)
    assert actual.boundary.buffer(.20001).covers(outline().boundary)


def test_new_overlap_prevented_existing_overlap_allowed():
    geometry = Polygon([(0, 0), (5, 0), (5, 5), (3, 5), (2.5, 4.9), (2, 5), (0, 5)])
    p = project(geometry)
    identifier = p.features[0]['id']
    p.edit(p.features + [make_feature(box(2, 4.95, 3, 6))])
    before = p.snapshot()
    result = preview_simplification(p, identifier)
    changed = shape(result.geometry)
    assert result.neighbor_limited
    assert changed.intersection(shape(p.features[1]['geometry'])).difference(geometry).area <= 1e-8
    assert p.snapshot() == before
    # A neighboring area that already contains everything is not a new conflict.
    p.edit(p.features[:1] + [make_feature(box(-1, -1, 6, 4))])
    assert preview_simplification(p, identifier).after_count < 7


@pytest.mark.parametrize('tolerance', [.001, .2, .5])
def test_shared_wavy_boundary_kept_while_free_edge_simplifies(tolerance):
    bottom = list(outline().exterior.coords)[:7]
    # Very small wiggles also exercise the user's 0.001 m setting.
    top = [(10, 10), (8, 10.0001), (6, 9.9999), (5, 9.9998),
           (4, 9.9999), (2, 10.0001), (0, 10)]
    geometry = Polygon(bottom + top)
    neighbor = Polygon(bottom + [(10, -5), (0, -5)])
    p = project(geometry)
    p.edit(p.features + [make_feature(neighbor)])
    before = p.snapshot()
    result = preview_simplification(p, p.features[0]['id'], tolerance)
    changed = shape(result.geometry)
    assert result.neighbor_limited
    assert result.after_count < result.before_count
    shared = geometry.boundary.intersection(neighbor.boundary)
    assert changed.boundary.intersection(neighbor.boundary).equals(shared)
    assert changed.intersection(neighbor).area <= 1e-8
    assert geometry.boundary.buffer(tolerance).covers(changed.boundary)
    assert changed.boundary.buffer(tolerance).covers(geometry.boundary)
    assert p.snapshot() == before


def test_nearby_neighbor_restores_only_conflicting_span():
    geometry = Polygon([(0, 0), (2, .02), (4, -.02), (5, .1), (6, -.02), (8, .02),
                        (10, 0), (10, 10), (8, 10), (6, 10), (5, 9.9), (4, 10), (2, 10), (0, 10)])
    # No shared boundary: the neighbor is entirely inside the little top notch.
    neighbor = box(4.95, 9.95, 5.05, 10.05)
    p = project(geometry)
    p.edit(p.features + [make_feature(neighbor)])
    result = preview_simplification(p, p.features[0]['id'])
    changed = shape(result.geometry)
    assert result.neighbor_limited
    assert result.after_count < result.before_count
    assert changed.intersection(neighbor).difference(geometry).area <= 1e-8
    assert (5., 9.9) in changed.exterior.coords
    assert (5., .1) not in changed.exterior.coords


def test_fully_surrounded_polygon_is_a_safe_noop():
    geometry = Point(0, 0).buffer(10, quad_segs=32)
    surrounding = Polygon(box(-20, -20, 20, 20).exterior.coords, [geometry.exterior.coords])
    p = project(geometry)
    p.edit(p.features + [make_feature(surrounding)])
    result = preview_simplification(p, p.features[0]['id'])
    assert result.neighbor_limited
    assert result.after_count == result.before_count
    assert shape(result.geometry).equals_exact(geometry, 0)
    history = len(p._undo)
    assert not apply_simplification(p, result)
    assert len(p._undo) == history


def test_tiny_hole_survives_and_noop_does_not_change_history():
    p = project(Polygon(box(0, 0, 10, 10).exterior.coords,
                        [box(4, 4, 4.01, 4.01).exterior.coords]))
    result = preview_simplification(p, p.features[0]['id'], 5)
    assert len(shape(result.geometry).interiors) == 1
    before, history = p.snapshot(), len(p._undo)
    assert not apply_simplification(p, result)
    assert p.snapshot() == before and len(p._undo) == history


@pytest.mark.parametrize('tolerance', [0, -1, math.nan, math.inf, None, 'abc'])
def test_invalid_tolerance_is_atomic(tolerance):
    p = project(outline())
    before = p.snapshot()
    with pytest.raises(ValueError):
        preview_simplification(p, p.features[0]['id'], tolerance)
    assert p.snapshot() == before


def test_stale_preview_and_invalid_fixed_vertex_rejected():
    p = project(outline())
    identifier = p.features[0]['id']
    with pytest.raises(ValueError, match='select'):
        preview_simplification(p, 'missing')
    with pytest.raises(ValueError, match='fixed'):
        preview_simplification(p, identifier, fixed_vertices=[(0, 0, 999)])
    result = preview_simplification(p, identifier)
    p.edit(p.features + [make_feature(box(20, 20, 21, 21))])
    before = p.snapshot()
    with pytest.raises(ValueError, match='changed'):
        apply_simplification(p, result)
    assert p.snapshot() == before
