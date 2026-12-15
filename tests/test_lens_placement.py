import math

import pytest

from optlab.model.component import make_component
from optlab.model.lens_placement import lens_move_plan, traced_lens_routes
from optlab.model.scene import DistanceConstraint, Scene


def make_chain():
    scene = Scene()
    previous = scene.add(make_component("collimated_source", 0.1, 0.2))
    lens = scene.add(make_component("thin_lens_pos", 0.25, 0.2))
    folding = scene.add(make_component("plane_mirror", 0.4, 0.2, 135))
    detector = scene.add(make_component("camera", 0.4, 0.42, 90))
    route, = traced_lens_routes(scene, lens.id)
    return scene, route, previous, lens, folding, detector


def test_set_both_gaps_translates_folded_chain():
    scene, route, previous, lens, mirror, detector = make_chain()
    assert route.previous == previous.id and route.following == mirror.id
    moves = lens_move_plan(scene, route, 0.17, 0.18, carry=True)
    assert previous.id not in moves
    assert moves[lens.id] == pytest.approx((0.27, 0.2))
    assert moves[mirror.id] == pytest.approx((0.45, 0.2))
    assert moves[detector.id] == pytest.approx((0.45, 0.42))
    assert math.dist(moves[mirror.id], moves[detector.id]) == pytest.approx(math.dist(mirror.pos, detector.pos))
    assert lens.pos == (0.25, 0.2)


def test_move_checks_locked_optics_and_crossing_constraints():
    scene, route, previous, lens, mirror, detector = make_chain()
    detector.locked = True
    with pytest.raises(ValueError, match="locked"):
        lens_move_plan(scene, route, 0.17, 0.18, carry=True)
    detector.locked = False
    scene.constraints.append(DistanceConstraint("fixed", previous.id, lens.id, 0.15, "ref", True))
    with pytest.raises(ValueError, match="constraint"):
        lens_move_plan(scene, route, 0.17, 0.18, carry=True)


def test_keep_all_forward_branches_of_splitter():
    scene = Scene()
    scene.add(make_component("collimated_source", 0.1, 0.2))
    lens = scene.add(make_component("thin_lens_pos", 0.25, 0.2))
    splitter = scene.add(make_component("plate_bs", 0.4, 0.2, 135))
    up = scene.add(make_component("camera", 0.4, 0.42, 90))
    straight = scene.add(make_component("camera", 0.63, 0.2, 0))
    route, = traced_lens_routes(scene, lens.id)
    assert route.following == splitter.id
    moves = lens_move_plan(scene, route, 0.15, 0.18, carry=True)
    assert moves[up.id] == pytest.approx((0.43, 0.42))
    assert moves[straight.id] == pytest.approx((0.66, 0.2))


def test_turning_off_carry_leaves_later_optics_in_place():
    scene, route, previous, lens, mirror, detector = make_chain()
    moves = lens_move_plan(scene, route, 0.17, 0.18, carry=False)
    assert set(moves) == {lens.id, mirror.id}
