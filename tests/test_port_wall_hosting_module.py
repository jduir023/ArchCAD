"""Port module tests for wall_hosting.py (Premier Plan Studio, phase 1)."""

import math
from pytest import approx, raises

from wall_hosting import (
    END_CLEARANCE_IN,
    GAP_IN,
    OpeningError,
    OpeningHost,
    WallGeom,
    clamp_offset,
    migrate_free_opening,
    nearest_wall,
    opening_fits,
    opening_from_dict,
    place_centered,
    slide_opening,
    sync_openings_to_wall,
    walls_from_acad_items,
    world_pose,
)


def wall(wid="w1", x1=0, y1=0, x2=240, y2=0, height=108, thick=6):
    return WallGeom(id=wid, x1=x1, y1=y1, x2=x2, y2=y2, height_in=height, thickness_in=thick)


def door(oid="d1", width=36, height=80, offset=12, wall_id="w1", sill=0):
    return OpeningHost(id=oid, kind="door", width_in=width, height_in=height,
                       wall_id=wall_id, offset_in=offset, sill_in=sill)


def test_place_centered_and_pose():
    w = wall()
    op = place_centered(door(wall_id=None, offset=0), w, along_center=120)
    assert op.hosted and op.wall_id == "w1"
    assert abs(op.offset_in - (120 - 18)) < 1e-9
    pose = world_pose(op, w)
    assert pose["x"] == approx(102)
    assert pose["x2"] == approx(138)
    assert pose["angle_deg"] == approx(0)
    assert pose["dx"] == approx(36)


def test_end_clearance_and_overlap():
    w = wall()  # 20 ft long
    ok, _ = opening_fits(door(offset=1), w)  # 1" from start, needs 3"
    assert not ok
    ok, _ = opening_fits(door(offset=3), w)
    assert ok
    a = door("a", offset=24)
    b = door("b", offset=24 + 36 + GAP_IN - 1)  # 1" short of the gap
    ok, reason = opening_fits(b, w, [a])
    assert not ok
    assert "Overlap" in reason
    c = door("c", offset=24 + 36 + GAP_IN)
    ok, _ = opening_fits(c, w, [a])
    assert ok


def test_height_and_sill():
    w = wall(height=96)
    tall = door(height=96, offset=12)
    ok, _ = opening_fits(tall, w)
    assert not ok
    win = OpeningHost(id="win", kind="window", width_in=48, height_in=36,
                      wall_id="w1", offset_in=12, sill_in=36)
    ok, _ = opening_fits(win, w)
    assert ok
    win.sill_in = 70  # 70+36 > 96-1.8
    ok, _ = opening_fits(win, w)
    assert not ok


def test_clamp_and_sync_shorten_detach():
    w = wall(x2=120)  # 10 ft
    off = clamp_offset(w, 36, 200)
    assert 0 <= off <= 120 - 36
    long_wall = wall(x2=240)
    hosted = door(offset=180, width=36)
    # shorten to 8 ft: too short for 36" + 6" clearance
    short = wall(x2=40)  # 40" < 36" + 6" end clearance
    actions = dict((o.id, a) for o, a in sync_openings_to_wall(short, [hosted]))
    assert actions["d1"] == "detached"
    # shorten but still fits: clamp
    mid = wall(x2=150)
    results = sync_openings_to_wall(mid, [hosted])
    assert results[0][1] in ("clamped", "moved")
    assert results[0][0].hosted
    assert results[0][0].offset_in + 36 <= 150 - END_CLEARANCE_IN + 1e-9


def test_slide_along_and_vertical_wall():
    w = WallGeom("v", 0, 0, 0, 192, height_in=108)
    op = place_centered(door(wall_id=None), w, along_center=96)
    pose = world_pose(op, w)
    assert pose["angle_deg"] == approx(90)
    assert pose["x"] == approx(0)
    moved = slide_opening(op, w, new_offset=20)
    assert moved.offset_in == approx(20)
    with raises(OpeningError):
        slide_opening(op, w, new_offset=20, others=[
            door("other", offset=20, width=36, wall_id="v")
        ])


def test_nearest_and_migrate_free_door():
    walls = [wall("w1", 0, 0, 240, 0), wall("w2", 0, 0, 0, 192)]
    # A door sitting on w1 at x=60, y=2 (2" off the wall), rotation 0, 36" wide
    free = OpeningHost(id="d", kind="door", width_in=36, height_in=80,
                       free_x=60, free_y=2, free_angle_deg=0)
    hit = nearest_wall(78, 2, walls)  # midpoint ~78
    assert hit is not None and hit[0].id == "w1"
    bound = migrate_free_opening(free, walls)
    assert bound.hosted and bound.wall_id == "w1"
    assert bound.offset_in == approx(60, abs=1.0)


def test_migrate_leaves_far_or_skewed_free():
    walls = [wall("w1", 0, 0, 240, 0)]
    far = OpeningHost(id="d", kind="door", width_in=36, height_in=80,
                      free_x=60, free_y=80, free_angle_deg=0)
    assert not migrate_free_opening(far, walls).hosted
    skew = OpeningHost(id="d2", kind="door", width_in=36, height_in=80,
                       free_x=60, free_y=1, free_angle_deg=45)
    assert not migrate_free_opening(skew, walls).hosted


def test_walls_from_acad_and_usb_offset_conversion():
    items = [{
        "type": "wall", "id": "abc", "x1": 0, "y1": 0, "x2": 480, "y2": 0,
        "wall_type": "exterior_6", "height_in": 96, "cladding": "metal",
    }]
    walls = walls_from_acad_items(items)
    assert walls[0].thickness_in == 6.0
    # USB opening in feet
    host = opening_from_dict({
        "type": "door", "id": "d", "width": 3, "height": 6.67,
        "wallId": "abc", "offset": 2.5, "sill": 0,
    })
    assert host.offset_in == approx(30.0)
    assert host.wall_id == "abc"
