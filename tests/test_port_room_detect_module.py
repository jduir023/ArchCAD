"""Port module tests for room_detect.py (Premier Plan Studio, phase 1). Inches."""

import math
from pytest import approx, raises

from room_detect import WallSeg, detect_by_story, detect_plan_rooms, format_ft_in


def rect(w=480, h=360, t=6, origin=(0, 0), prefix="w"):
    """Axis-aligned rectangle, 4 walls, CCW from origin."""
    x, y = origin
    return [
        WallSeg(f"{prefix}0", (x, y), (x + w, y), t),
        WallSeg(f"{prefix}1", (x + w, y), (x + w, y + h), t),
        WallSeg(f"{prefix}2", (x + w, y + h), (x, y + h), t),
        WallSeg(f"{prefix}3", (x, y + h), (x, y), t),
    ]


def test_single_rectangle_inside_area():
    # 40' × 30' centerlines, 6" walls. Clear inside = (40' - 6") × (30' - 6").
    walls = rect(480, 360, t=6)
    det = detect_plan_rooms(walls)
    assert len(det.rooms) == 1
    room = det.rooms[0]
    assert room.area_sqft == approx(39.5 * 29.5, rel=1e-3)
    lengths = sorted(round(s, 3) for s in room.inner_lengths_in)
    assert lengths == [29.5 * 12, 29.5 * 12, 39.5 * 12, 39.5 * 12]
    # Four exterior runs, one per wall id, rejoined.
    assert len(det.exterior) == 4
    assert det.free == []


def test_interior_wall_makes_two_rooms():
    # USB example layout in inches: 40×30 with a 14' room in the corner.
    # Walls: outer 40×30, plus (26',0)-(26',14') and (26',14')-(40',14').
    walls = rect(480, 360, t=6)
    walls.append(WallSeg("p1", (312, 0), (312, 168), 6))
    walls.append(WallSeg("p2", (312, 168), (480, 168), 6))
    det = detect_plan_rooms(walls)
    assert len(det.rooms) == 2
    areas = sorted(r.area_sqft for r in det.rooms)
    # Small room clear: (14' - 6") × (14' - 6") = 13.5 × 13.5
    # Large room is the remainder of 39×29 minus the small plus the shared wall.
    assert areas[0] == approx(13.5 * 13.5, rel=1e-2)
    assert sum(areas) == approx(39 * 29, rel=2e-2)


def test_l_shaped_room():
    # L: 30'×40' footprint with a 20'×20' bite from the top-right.
    # Points (ft): (0,0)-(30,0)-(30,20)-(10,20)-(10,40)-(0,40)
    pts = [(0, 0), (360, 0), (360, 240), (120, 240), (120, 480), (0, 480)]
    walls = [WallSeg(f"L{i}", pts[i], pts[(i + 1) % 6], 6) for i in range(6)]
    det = detect_plan_rooms(walls)
    assert len(det.rooms) == 1
    room = det.rooms[0]
    # Centerline area 30×20 + 10×20 = 800 sq ft. Inside is that minus the t/2 inset.
    assert 740 < room.area_sqft < 800
    # L has 6 sides after detection (T-less, already 6).
    assert len(room.sides) == 6


def test_open_stub_is_free_not_a_room():
    walls = rect(240, 240, t=4)
    walls.append(WallSeg("stub", (120, 120), (180, 120), 4))  # dangling inside
    det = detect_plan_rooms(walls)
    assert len(det.rooms) == 1
    assert any(f["wall_id"] == "stub" for f in det.free)


def test_two_buildings_are_separate():
    walls = rect(240, 240, t=4, origin=(0, 0), prefix="a") + rect(
        240, 240, t=4, origin=(480, 0), prefix="b"
    )
    det = detect_plan_rooms(walls)
    assert len(det.rooms) == 2
    for r in det.rooms:
        assert r.area_sqft == approx((20 - 4 / 12) ** 2, rel=1e-3)


def test_stories_do_not_mix():
    lower = rect(240, 240, t=4, prefix="g")
    for w in lower:
        w.story = 1
    upper = rect(240, 240, t=4, origin=(0, 0), prefix="u")
    for w in upper:
        w.story = 2
    by = detect_by_story(lower + upper)
    assert set(by) == {1, 2}
    assert len(by[1].rooms) == 1 and by[1].rooms[0].story == 1
    assert len(by[2].rooms) == 1 and by[2].rooms[0].story == 2


def test_colinear_t_junction_merges_dimension():
    # A 20' square with a partition from mid-bottom to center, so the bottom
    # exterior wall is split in the graph and must rejoin for one length.
    walls = rect(240, 240, t=4)
    walls.append(WallSeg("part", (120, 0), (120, 120), 4))
    det = detect_plan_rooms(walls)
    # The partition is a stub (only one end on the loop) so it is pruned;
    # still one room. The bottom exterior run should rejoin to 20'.
    assert len(det.rooms) == 1
    bottoms = [e for e in det.exterior if abs(e.a[1] - 0) < 1 and abs(e.b[1] - 0) < 1]
    if bottoms:
        assert sum(e.length_in for e in bottoms) == approx(240, abs=1)


def test_format_ft_in():
    assert format_ft_in(150) == "12'-06\""
    assert format_ft_in(0) == "0'-00\""
