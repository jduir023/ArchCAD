"""Door style presets, swing hand, and in/out direction for DennCad.

Ported from Premier Plan Studio app.js doorPreset (line 126) and the
doorStyle / swing / direction fields in validateProject (app.js:147).
Sizes are inches, matching items.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

# Keys stored in .acad. USB used the same strings.
#   interior, entry (solid exterior), glass, storefront, overhead, open
DOOR_STYLES = {
    "interior": "Interior door",
    "entry": "Solid exterior door",
    "glass": "Exterior glass door",
    "storefront": "72\" storefront glass doors",
    "overhead": "Overhead garage door",
    "open": "Open passage",
}

SWINGS = {
    "left": "Left-hand swing",
    "right": "Right-hand swing",
}

DIRECTIONS = {
    "in": "Opens in",
    "out": "Opens out",
}

# USB doorPreset (app.js:126), converted to inches:
#   width: interior 32/12 ft, storefront 6 ft, overhead 10 ft, else 3 ft
#   height: always 80/12 ft (6'-8"), even for overhead. Kept for fidelity.
USB_PRESETS = {
    "interior": (32.0, 80.0),
    "entry": (36.0, 80.0),
    "glass": (36.0, 80.0),
    "storefront": (72.0, 80.0),
    "overhead": (120.0, 80.0),
    "open": (36.0, 80.0),
}

# DennCad-friendly defaults. Overhead is a 10' × 8' door, which matches how
# estimator.py:4236 already treats a 72"+ or 'overhead'/'garage' label as a
# garage door with a sandwich header. Storefront is 7' tall, open passage 7'.
DENNCAD_PRESETS = {
    "interior": (32.0, 80.0),
    "entry": (36.0, 80.0),
    "glass": (36.0, 80.0),
    "storefront": (72.0, 84.0),
    "overhead": (120.0, 96.0),
    "open": (36.0, 84.0),
}

DEFAULT_STYLE = "interior"
DEFAULT_SWING = "left"
DEFAULT_DIRECTION = "in"

# Barndo walk bug 6: how a wall / room-edge door operates (separate from its style, which
# is the slab: interior, solid, glass...). Overhead is the overhead garage door style.
DOOR_TYPES = {
    "single": "Single (hinged)",
    "double": "Double (pair)",
    "slider": "Sliding / slider",
    "pocket": "Pocket",
    "bifold": "Bifold",
    "overhead": "Overhead",
}
DEFAULT_DOOR_TYPE = "single"


def door_type_of(d: dict) -> str:
    """Barndo walk bug 6: the door's type key; an overhead-style door is 'overhead'."""
    style = (d.get("door_style") or "") if isinstance(d, dict) else ""
    if style == "overhead":
        return "overhead"
    t = d.get("door_type") if isinstance(d, dict) else None
    return t if t in DOOR_TYPES and t != "overhead" else DEFAULT_DOOR_TYPE


@dataclass
class DoorStyle:
    style: str = DEFAULT_STYLE
    swing: str = DEFAULT_SWING
    direction: str = DEFAULT_DIRECTION

    def to_dict(self) -> dict:
        d = {}
        if self.style and self.style != DEFAULT_STYLE:
            d["door_style"] = self.style
        if self.swing and self.swing != DEFAULT_SWING:
            d["swing"] = self.swing
        if self.direction and self.direction != DEFAULT_DIRECTION:
            d["direction"] = self.direction
        return d

    @classmethod
    def from_dict(cls, d: Optional[dict]) -> "DoorStyle":
        return validate_door_style(d or {})

    @property
    def is_garage(self) -> bool:
        return self.style == "overhead"

    @property
    def has_swing(self) -> bool:
        """Overhead doors and open passages have no hinged swing arc."""
        return self.style not in ("overhead", "open")

    def preset_size(self, source: str = "denncad") -> tuple[float, float]:
        table = USB_PRESETS if source == "usb" else DENNCAD_PRESETS
        return table.get(self.style, table[DEFAULT_STYLE])

    def estimator_label(self) -> str:
        """A label estimator.py:4236 can key off for garage doors."""
        return DOOR_STYLES.get(self.style, DOOR_STYLES[DEFAULT_STYLE])


# UX1 (owner: garage doors open up and down, no hinges or knob): a door saved with no style
# (old files, the sample garage, doors the estimator pushes to the plan) that is named garage /
# overhead or is at least GARAGE_MIN_W_IN wide is an overhead door.  Catalog garage doors start
# at 8 ft; 7 ft (84 in) is the narrowest overhead size sold, and wider than any swing door leaf.
# UX1-fix (owner 2026-12-13): residential buildings infer overhead only at 96 in (8 ft) and wider;
# pole barns / shops keep 84 in (7 ft). A door hosted in an interior (non-exterior) wall is
# never inferred overhead. Only legacy doors with no saved door_style are inferred.
GARAGE_MIN_W_IN = 96.0
GARAGE_MIN_W_BARN_IN = 84.0
BARN_BUILDING_TYPES = frozenset({"pole_barn", "shop"})


def _is_exterior_wall_type(wall_type) -> bool:
    return str(wall_type or "").strip().lower().startswith("exterior")


def garage_min_width_in(building_type=None) -> float:
    bt = str(building_type or "").strip().lower()
    return GARAGE_MIN_W_BARN_IN if bt in BARN_BUILDING_TYPES else GARAGE_MIN_W_IN


def inferred_style(d: dict, building_type=None, wall_type=None) -> str:
    """The style a door with no explicit door_style is drawn, framed and listed as.

    building_type / wall_type default to the '_building_type' / '_host_wall_type'
    context keys with_door_context() adds. An unknown host wall counts as exterior.
    """
    d = d or {}
    if wall_type is None:
        wall_type = d.get("_host_wall_type")
    if building_type is None:
        building_type = d.get("_building_type")
    if wall_type is not None and str(wall_type).strip() and not _is_exterior_wall_type(wall_type):
        return DEFAULT_STYLE
    label = str(d.get("label", "") or d.get("name", "")).lower()
    if "garage" in label or "overhead" in label:
        return "overhead"
    try:
        w = float(d.get("width", 0) or 0)
    except (TypeError, ValueError):
        w = 0.0
    return "overhead" if w >= garage_min_width_in(building_type) else DEFAULT_STYLE


def with_door_context(items, building_type=None) -> list:
    """Item dicts with unstyled doors copied and tagged with '_host_wall_type' (from the
    wall their wall_id names) and '_building_type', for inferred_style(). Inputs are not
    changed; walls and styled doors are passed through as-is."""
    walls = {}
    geoms = []

    def scan(seq, top=False):
        for o in seq or []:
            if not isinstance(o, dict):
                continue
            if o.get("type") == "wall" and o.get("id") is not None:
                # WallItem.from_dict defaults a missing wall_type to 'interior'.
                walls[str(o["id"])] = o.get("wall_type") or "interior"
            if o.get("type") == "group":
                scan(o.get("children"))

    def host_by_geometry(o):
        """Doors on disk carry no wall_id; Canvas.bind_openings_in_place hosts them on open
        with wall_hosting.bind_in_place over the top-level walls. Same call, on the dicts."""
        if not geoms:
            return None
        try:
            from wall_hosting import OpeningHost, bind_in_place
            res = bind_in_place(OpeningHost.from_item_dict(o), geoms)
        except (KeyError, TypeError, ValueError):
            return None
        return res[0].wall_id if res else None

    def fix(o, top_level=False):
        if not isinstance(o, dict):
            return o
        t = o.get("type")
        if t == "group" and isinstance(o.get("children"), list):
            kids = [fix(c) for c in o["children"]]
            if any(a is not b for a, b in zip(kids, o["children"])):
                o = dict(o)
                o["children"] = kids
            return o
        if t != "door" or o.get("door_style") or o.get("doorStyle"):
            return o
        ctx = {}
        wid = o.get("wall_id") or o.get("wallId")
        if not wid and top_level:
            wid = host_by_geometry(o)
        if wid is not None and str(wid) in walls:
            ctx["_host_wall_type"] = walls[str(wid)]
        if building_type:
            ctx["_building_type"] = str(building_type)
        if not ctx:
            return o
        o = dict(o)
        o.update(ctx)
        return o

    if not isinstance(items, list):
        return items
    scan(items)
    try:
        from wall_hosting import walls_from_acad_items
        geoms.extend(walls_from_acad_items(
            [o for o in items if isinstance(o, dict) and o.get("type") == "wall"]))
    except (KeyError, TypeError, ValueError):
        geoms.clear()
    return [fix(o, True) for o in items]


def validate_door_style(d: dict) -> DoorStyle:
    style = d.get("door_style") or d.get("doorStyle") or inferred_style(d)
    if style not in DOOR_STYLES:
        style = DEFAULT_STYLE
    swing = d.get("swing") or DEFAULT_SWING
    if swing not in SWINGS:
        swing = DEFAULT_SWING
    direction = d.get("direction") or DEFAULT_DIRECTION
    if direction not in DIRECTIONS:
        direction = DEFAULT_DIRECTION
    return DoorStyle(style=style, swing=swing, direction=direction)


def preset_for(style: str, source: str = "denncad") -> tuple[float, float]:
    """Return (width_in, height_in) for a style key."""
    return DoorStyle(style=style if style in DOOR_STYLES else DEFAULT_STYLE).preset_size(source)


def swing_sign(swing: str, direction: str) -> int:
    """+1 or -1 for which side of the wall the plan swing arc is drawn on.

    USB: left/right is 'viewed from the side shown by the plan swing arc';
    in/out flips the swing to the other side of the wall. This matches that
    product: start with left = +1 (above a left-to-right wall), and flip
    for right or for 'out'.
    """
    sign = 1 if swing != "right" else -1
    if direction == "out":
        sign *= -1
    return sign


# Cape Cod walk bug 4: Opens in / Opens out follow the room the door is on, not the
# door's drawn turn. A door on a Room-tool room edge with the room on its local +y
# side swung "out" into the room (the porch landed inside until it was turned 180).

_OPEN_AIR = ('deck', 'porch', 'patio')


def room_is_enclosed(d) -> bool:
    """A room dict that has walls (not a Deck / Porch / Patio Kind or name)."""
    if not isinstance(d, dict) or d.get('type', 'room') != 'room':
        return False
    if str(d.get('kind') or '').strip().lower() in _OPEN_AIR:
        return False
    low = str(d.get('label') or '').lower()
    return not any(w in low for w in _OPEN_AIR)


def door_outside_sign(x, y, rot_deg, width, rooms, probe=12.0) -> Optional[int]:
    """+1 when the door's local +y side is outside, -1 when its local -y side is,
    None when both or neither side is inside a room (an interior door, no rooms).

    rooms: (x0, y0, x1, y1) boxes of the enclosed rooms on the door's floor."""
    import math
    r = math.radians(float(rot_deg or 0.0))
    ux, uy = math.cos(r), math.sin(r)
    nx, ny = -uy, ux                       # local +y in plan coordinates
    w = float(width or 0.0)
    mx, my = float(x) + ux * w / 2.0, float(y) + uy * w / 2.0

    def inside(px, py):
        for x0, y0, x1, y1 in rooms:
            if min(x0, x1) + 0.5 < px < max(x0, x1) - 0.5 and min(y0, y1) + 0.5 < py < max(y0, y1) - 0.5:
                return True
        return False

    a = inside(mx + nx * probe, my + ny * probe)
    b = inside(mx - nx * probe, my - ny * probe)
    if a and not b:
        return -1
    if b and not a:
        return 1
    return None
