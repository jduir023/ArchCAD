"""Wall-hosted doors and windows for DennCad.

An opening stores wall_id + offset_in (inches from the wall start to the
START of the opening) and follows the wall when it moves or is reshaped.
Overlap and end-clearance rules are a unit-converted port of
Premier Plan Studio app.js openingFits (app.js:19).

Units are inches, matching F:\\Free_apps\\ArchCAD\\items.py and canvas.py.
Existing free-placed openings (x/y or x1/y1/x2/y2, no wall_id) still load.
migrate_free_opening() binds one that sits within SNAP_REACH_IN of a wall.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Optional, Sequence

# USB openingFits uses 0.25 ft end clearance, 0.25 ft gap, min width 1 ft,
# max width 18 ft, min height 1 ft, and a 0.15 ft headroom under the wall.
END_CLEARANCE_IN = 3.0
GAP_IN = 3.0
MIN_WIDTH_IN = 12.0
MAX_WIDTH_IN = 18 * 12.0
MIN_HEIGHT_IN = 12.0
HEADROOM_IN = 1.8  # 0.15 ft
SNAP_REACH_IN = 36.0  # canvas.py:282
ALIGN_DEG = 12.0  # max angle error when inferring a host from a free opening
MIN_WALL_LEN_IN = 6.0  # canvas.py:302


@dataclass
class WallGeom:
    id: str
    x1: float
    y1: float
    x2: float
    y2: float
    height_in: float = 96.0
    thickness_in: float = 4.0
    story: int = 1

    @property
    def length(self) -> float:
        return math.hypot(self.x2 - self.x1, self.y2 - self.y1)

    @property
    def ux_uy(self) -> tuple[float, float]:
        L = self.length
        if L < 1e-9:
            return (1.0, 0.0)
        return ((self.x2 - self.x1) / L, (self.y2 - self.y1) / L)

    @property
    def angle_deg(self) -> float:
        return math.degrees(math.atan2(self.y2 - self.y1, self.x2 - self.x1))

    def point_at(self, along: float) -> tuple[float, float]:
        ux, uy = self.ux_uy
        return (self.x1 + ux * along, self.y1 + uy * along)

    def project(self, x: float, y: float) -> tuple[float, float, float, float]:
        """Return (along, qx, qy, distance) for a world point onto this segment."""
        L = self.length
        if L < 1e-9:
            return (0.0, self.x1, self.y1, math.hypot(x - self.x1, y - self.y1))
        ux, uy = self.ux_uy
        along = (x - self.x1) * ux + (y - self.y1) * uy
        clamped = max(0.0, min(L, along))
        qx, qy = self.x1 + ux * clamped, self.y1 + uy * clamped
        return (along, qx, qy, math.hypot(x - qx, y - qy))


@dataclass
class OpeningHost:
    id: str
    kind: str  # 'door' or 'window'
    width_in: float
    height_in: float
    wall_id: Optional[str] = None
    offset_in: float = 0.0  # start of opening, along the wall
    sill_in: float = 0.0
    # Preserved if the opening is (or becomes) free-placed.
    free_x: Optional[float] = None
    free_y: Optional[float] = None
    free_angle_deg: Optional[float] = None

    @property
    def hosted(self) -> bool:
        return bool(self.wall_id)

    def to_dict(self) -> dict:
        d = {}
        if self.wall_id:
            d["wall_id"] = self.wall_id
            d["offset_in"] = float(self.offset_in)
            d["sill_in"] = float(self.sill_in)
        return d

    @classmethod
    def from_item_dict(cls, d: dict) -> "OpeningHost":
        kind = d.get("type") or "door"
        if kind not in ("door", "window"):
            kind = "door"
        if kind == "door":
            width = float(d.get("width", d.get("door_width", 36)))
            height = float(d.get("height", d.get("door_height", 80)))
            x = d.get("x")
            y = d.get("y")
            angle = d.get("rotation")
        else:
            x1, y1 = float(d.get("x1", 0)), float(d.get("y1", 0))
            x2, y2 = float(d.get("x2", x1 + 36)), float(d.get("y2", y1))
            width = math.hypot(x2 - x1, y2 - y1) or float(d.get("width", 36))
            height = float(d.get("height", d.get("win_height", 36)))
            x, y = x1, y1
            angle = math.degrees(math.atan2(y2 - y1, x2 - x1))
        return cls(
            id=str(d.get("id", "")),
            kind=kind,
            width_in=width,
            height_in=height,
            wall_id=d.get("wall_id") or d.get("wallId"),
            offset_in=float(d.get("offset_in", d.get("offset", 0)) or 0),
            # USB offset was in feet when the key is 'offset' and no offset_in.
            sill_in=float(d.get("sill_in", d.get("sill", 0)) or 0),
            free_x=None if x is None else float(x),
            free_y=None if y is None else float(y),
            free_angle_deg=None if angle is None else float(angle),
        )


class OpeningError(ValueError):
    pass


def _usb_feet_if_needed(value: float, usb_key_present: bool, inch_key_present: bool) -> float:
    if usb_key_present and not inch_key_present and value <= 30:
        return value * 12.0
    return value


def opening_from_dict(d: dict) -> OpeningHost:
    """Build an OpeningHost, converting USB foot offsets when needed."""
    host = OpeningHost.from_item_dict(d)
    if "offset" in d and "offset_in" not in d:
        host.offset_in = _usb_feet_if_needed(float(d.get("offset") or 0), True, False)
    if "sill" in d and "sill_in" not in d:
        host.sill_in = _usb_feet_if_needed(float(d.get("sill") or 0), True, False)
    return host


def opening_fits(
    opening: OpeningHost,
    wall: Optional[WallGeom],
    others: Sequence[OpeningHost] = (),
) -> tuple[bool, str]:
    """Port of app.js:19 openingFits. Returns (ok, reason)."""
    if wall is None:
        return False, "No wall"
    if opening.wall_id and opening.wall_id != wall.id:
        return False, "Opening is hosted on a different wall"
    w, h, off, sill = opening.width_in, opening.height_in, opening.offset_in, opening.sill_in
    if not all(math.isfinite(v) for v in (w, h, off, sill)):
        return False, "Non-finite dimensions"
    if not (MIN_WIDTH_IN <= w <= MAX_WIDTH_IN):
        return False, "Width must be between 1 ft and 18 ft"
    if h < MIN_HEIGHT_IN:
        return False, "Height is too small"
    L = wall.length
    if off < END_CLEARANCE_IN or off + w > L - END_CLEARANCE_IN:
        return False, "Needs clear space at the wall ends"
    if sill < 0 or sill + h > wall.height_in - HEADROOM_IN:
        return False, "Does not fit the wall height"
    for b in others:
        if b.id == opening.id or not b.hosted or b.wall_id != wall.id:
            continue
        if (
            off < b.offset_in + b.width_in + GAP_IN
            and off + w + GAP_IN > b.offset_in
            and sill < b.sill_in + b.height_in + GAP_IN
            and sill + h + GAP_IN > b.sill_in
        ):
            return False, "Overlaps another opening on this wall"
    return True, ""


def clamp_offset(wall: WallGeom, width: float, offset: float) -> float:
    """Keep the opening on the wall, with end clearance when the wall is long enough."""
    L = wall.length
    max_start = L - width
    if max_start < 0:
        return 0.0
    lo = min(END_CLEARANCE_IN, max_start)
    hi = max(lo, max_start - END_CLEARANCE_IN)
    return max(lo, min(hi, offset))


def place_centered(
    opening: OpeningHost,
    wall: WallGeom,
    along_center: float,
    others: Sequence[OpeningHost] = (),
) -> OpeningHost:
    """Sit the opening on the wall, centered on along_center, then clamp."""
    start = clamp_offset(wall, opening.width_in, along_center - opening.width_in / 2.0)
    placed = OpeningHost(
        id=opening.id,
        kind=opening.kind,
        width_in=opening.width_in,
        height_in=opening.height_in,
        wall_id=wall.id,
        offset_in=start,
        sill_in=opening.sill_in,
        free_x=None,
        free_y=None,
        free_angle_deg=None,
    )
    ok, reason = opening_fits(placed, wall, others)
    if not ok:
        raise OpeningError(reason)
    return placed


def world_pose(opening: OpeningHost, wall: WallGeom) -> dict:
    """World position of a hosted opening: start point, end point, and angle.

    DoorItem in DennCad uses setPos(start) and setRotation(angle).
    WindowItem uses setPos(start) and dx/dy along the wall (canvas.py:355-358).
    """
    x, y = wall.point_at(opening.offset_in)
    x2, y2 = wall.point_at(opening.offset_in + opening.width_in)
    return {
        "x": x,
        "y": y,
        "x2": x2,
        "y2": y2,
        "dx": x2 - x,
        "dy": y2 - y,
        "angle_deg": wall.angle_deg,
        "wall_id": wall.id,
        "offset_in": opening.offset_in,
    }


def nearest_wall(
    x: float,
    y: float,
    walls: Sequence[WallGeom],
    reach: float = SNAP_REACH_IN,
    story: Optional[int] = None,
) -> Optional[tuple[WallGeom, float, float]]:
    """Closest wall within reach. Returns (wall, along, distance) or None.

    Same rule as canvas.py:282 _nearest_wall_hit.
    """
    best = None
    best_d = reach
    for wall in walls:
        if story is not None and wall.story != story:
            continue
        if wall.length < MIN_WALL_LEN_IN:
            continue
        along, _qx, _qy, dist = wall.project(x, y)
        if dist < best_d:
            best_d = dist
            best = (wall, along, dist)
    return best


def _angle_delta(a: float, b: float) -> float:
    d = abs((a - b + 180) % 360 - 180)
    return min(d, 180 - d) if d > 90 else d  # parallel or anti-parallel is fine


def migrate_free_opening(
    opening: OpeningHost,
    walls: Sequence[WallGeom],
    others: Sequence[OpeningHost] = (),
    reach: float = SNAP_REACH_IN,
) -> OpeningHost:
    """Bind a free-placed opening if it sits on (or very near) a wall.

    If it cannot be bound, it is returned unchanged (still free).
    """
    if opening.hosted:
        return opening
    if opening.free_x is None or opening.free_y is None:
        return opening
    # Prefer the midpoint of the opening, which is more stable than the start
    # when the stored angle is slightly off the wall.
    ux = math.cos(math.radians(opening.free_angle_deg or 0.0))
    uy = math.sin(math.radians(opening.free_angle_deg or 0.0))
    mid_x = opening.free_x + ux * (opening.width_in / 2.0)
    mid_y = opening.free_y + uy * (opening.width_in / 2.0)
    hit = nearest_wall(mid_x, mid_y, walls, reach=reach)
    if hit is None:
        return opening
    wall, along, _dist = hit
    if opening.free_angle_deg is not None:
        if _angle_delta(opening.free_angle_deg, wall.angle_deg) > ALIGN_DEG:
            return opening
    try:
        return place_centered(opening, wall, along, others)
    except OpeningError:
        # Still bind, but clamp; the user can fix overlaps in the UI later.
        start = clamp_offset(wall, opening.width_in, along - opening.width_in / 2.0)
        return OpeningHost(
            id=opening.id,
            kind=opening.kind,
            width_in=opening.width_in,
            height_in=opening.height_in,
            wall_id=wall.id,
            offset_in=start,
            sill_in=opening.sill_in,
        )


def sync_openings_to_wall(
    wall: WallGeom,
    openings: Sequence[OpeningHost],
) -> list[tuple[OpeningHost, str]]:
    """After a wall moves or is reshaped, update its hosted openings.

    Returns (opening, action) where action is 'moved', 'clamped', or 'detached'.
    Detach only when the wall is shorter than the opening plus end clearances.
    """
    results = []
    min_len = END_CLEARANCE_IN * 2 + 1.0
    for op in openings:
        if op.wall_id != wall.id:
            continue
        if wall.length < op.width_in + min_len:
            pose = world_pose(op, wall) if wall.length > 1 else {"x": wall.x1, "y": wall.y1, "angle_deg": wall.angle_deg}
            detached = OpeningHost(
                id=op.id,
                kind=op.kind,
                width_in=op.width_in,
                height_in=op.height_in,
                wall_id=None,
                offset_in=0.0,
                sill_in=op.sill_in,
                free_x=pose["x"],
                free_y=pose["y"],
                free_angle_deg=pose.get("angle_deg"),
            )
            results.append((detached, "detached"))
            continue
        new_off = clamp_offset(wall, op.width_in, op.offset_in)
        action = "clamped" if abs(new_off - op.offset_in) > 1e-6 else "moved"
        results.append((
            OpeningHost(
                id=op.id,
                kind=op.kind,
                width_in=op.width_in,
                height_in=op.height_in,
                wall_id=wall.id,
                offset_in=new_off,
                sill_in=op.sill_in,
            ),
            action,
        ))
    return results


def slide_opening(
    opening: OpeningHost,
    wall: WallGeom,
    new_offset: float,
    others: Sequence[OpeningHost] = (),
) -> OpeningHost:
    """User drag along the wall. Raises OpeningError on overlap."""
    if opening.wall_id != wall.id:
        raise OpeningError("Opening is not hosted on this wall")
    start = clamp_offset(wall, opening.width_in, new_offset)
    moved = OpeningHost(
        id=opening.id,
        kind=opening.kind,
        width_in=opening.width_in,
        height_in=opening.height_in,
        wall_id=wall.id,
        offset_in=start,
        sill_in=opening.sill_in,
    )
    ok, reason = opening_fits(moved, wall, others)
    if not ok:
        raise OpeningError(reason)
    return moved


# items.py WALL_TYPES thickness, without importing Qt.
WALL_TYPE_THICKNESS_IN = {
    "interior": 4.0,
    "exterior_6": 6.0,
    "exterior_8": 8.0,
    "structural": 12.0,
}


def story_of(d: dict, default: int = 1) -> int:
    """Story from an item dict. 0 is the basement and stays 0 (no `or 1`)."""
    raw = d.get("_story", d.get("story", default))
    if raw is None or raw == "":
        return int(default)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return int(default)


def wall_thickness_from_dict(d: dict) -> float:
    """Per-wall thickness_in override (2-24 in) if present, else the wall type."""
    raw = d.get("thickness_in")
    try:
        t = float(raw) if raw not in (None, "", 0, 0.0) else None
    except (TypeError, ValueError):
        t = None
    if t is not None and 2.0 <= t <= 24.0:
        return t
    return WALL_TYPE_THICKNESS_IN.get(d.get("wall_type", "interior"), 4.0)


def walls_from_acad_items(items: Iterable[dict], default_height_in: float = 96.0) -> list[WallGeom]:
    walls = []
    for d in items:
        if d.get("type") != "wall":
            continue
        height = d.get("height_in")
        try:
            height = float(height) if height not in (None, "", 0, 0.0) else default_height_in
        except (TypeError, ValueError):
            height = default_height_in
        walls.append(
            WallGeom(
                id=str(d.get("id", "")),
                x1=float(d["x1"]),
                y1=float(d["y1"]),
                x2=float(d["x2"]),
                y2=float(d["y2"]),
                height_in=height,
                thickness_in=wall_thickness_from_dict(d),
                story=story_of(d),
            )
        )
    return walls


# ── DennCad canvas helpers (bind in place, follow the wall) ─────────────────
#
# DennCad already clamps a placed opening to [0, length - width] along the
# wall (canvas.py _place_opening_on_wall). The helpers below keep that rule,
# so hosting never moves an existing drawing: binding an old file only
# records wall_id + offset_in for openings that already sit on a wall.

BIND_TOLERANCE_IN = 2.0  # past the wall face, for hand-placed old openings


def clamp_offset_flush(length: float, width: float, offset: float) -> float:
    """Keep the opening on the wall, ends allowed flush (DennCad placement rule)."""
    return max(0.0, min(float(offset), max(0.0, float(length) - float(width))))


def is_flipped(angle_deg: float, wall: WallGeom) -> bool:
    """True when the opening points against the wall direction (anti-parallel)."""
    d = abs((float(angle_deg) - wall.angle_deg + 180.0) % 360.0 - 180.0)
    return d > 90.0


def aligned_with(angle_deg: float, wall: WallGeom, tol_deg: float = ALIGN_DEG) -> bool:
    return _angle_delta(float(angle_deg), wall.angle_deg) <= tol_deg


def hosted_pose(opening: OpeningHost, wall: WallGeom, flipped: bool = False) -> dict:
    """World pose of a hosted opening, keeping which way it faces.

    Not flipped: the item origin (door hinge / window x1,y1) is at offset_in.
    Flipped: the origin is at offset_in + width and the angle is reversed,
    so a door that was turned 180 degrees keeps its swing side.
    """
    w = float(opening.width_in)
    if flipped:
        x, y = wall.point_at(opening.offset_in + w)
        ang = wall.angle_deg + 180.0
    else:
        x, y = wall.point_at(opening.offset_in)
        ang = wall.angle_deg
    ang = (ang + 180.0) % 360.0 - 180.0
    if ang == -180.0:
        ang = 180.0
    rad = math.radians(ang)
    return {
        "x": x,
        "y": y,
        "angle_deg": ang,
        "dx": math.cos(rad) * w,
        "dy": math.sin(rad) * w,
        "wall_id": wall.id,
        "offset_in": opening.offset_in,
    }


def offset_from_origin(wall: WallGeom, x: float, y: float, width: float, flipped: bool) -> float:
    """offset_in for an opening whose origin sits at (x, y), clamped flush."""
    along, _qx, _qy, _d = wall.project(x, y)
    start = along - width if flipped else along
    return clamp_offset_flush(wall.length, width, start)


def bind_in_place(
    opening: OpeningHost,
    walls: Sequence[WallGeom],
    tol_in: float = BIND_TOLERANCE_IN,
) -> Optional[tuple[OpeningHost, bool]]:
    """Host a free opening on the wall it already sits on, without moving it.

    Both ends must lie within the wall (half its thickness + tol_in of the
    centerline) and the opening must line up within ALIGN_DEG. Returns
    (hosted OpeningHost, flipped) or None to leave it free.
    """
    if opening.hosted or opening.free_x is None or opening.free_y is None:
        return None
    w = float(opening.width_in)
    if not math.isfinite(w) or w <= 0:
        return None
    ang = float(opening.free_angle_deg or 0.0)
    ux, uy = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    x0, y0 = float(opening.free_x), float(opening.free_y)
    x1, y1 = x0 + ux * w, y0 + uy * w
    best = None
    for wall in walls:
        L = wall.length
        if L < MIN_WALL_LEN_IN or L + 0.5 < w:
            continue
        if not aligned_with(ang, wall):
            continue
        a0, _qx0, _qy0, d0 = wall.project(x0, y0)
        a1, _qx1, _qy1, d1 = wall.project(x1, y1)
        reach = wall.thickness_in / 2.0 + tol_in
        if max(d0, d1) > reach:
            continue
        score = d0 + d1
        if best is None or score < best[0]:
            flipped = a1 < a0
            start = clamp_offset_flush(L, w, min(a0, a1))
            best = (score, wall, start, flipped)
    if best is None:
        return None
    _score, wall, start, flipped = best
    return (
        OpeningHost(
            id=opening.id,
            kind=opening.kind,
            width_in=w,
            height_in=opening.height_in,
            wall_id=wall.id,
            offset_in=start,
            sill_in=opening.sill_in,
        ),
        flipped,
    )
