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
GARAGE_MIN_W_IN = 84.0


def inferred_style(d: dict) -> str:
    """The style a door with no explicit door_style is drawn, framed and listed as."""
    label = str((d or {}).get("label", "") or (d or {}).get("name", "")).lower()
    if "garage" in label or "overhead" in label:
        return "overhead"
    try:
        w = float((d or {}).get("width", 0) or 0)
    except (TypeError, ValueError):
        w = 0.0
    return "overhead" if w >= GARAGE_MIN_W_IN else DEFAULT_STYLE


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
