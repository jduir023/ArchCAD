"""Per-wall thickness, cladding, color, and wainscot.

Builds on metal_palette.WallFinish. Thickness keys match items.py WALL_TYPES
(items.py:169-175) but this module has no Qt dependency.
"""

from __future__ import annotations

from typing import Optional

from metal_palette import (
    CLADDING,
    DEFAULT_CLADDING,
    DEFAULT_WALL_COLOR,
    WallFinish,
    normalize_metal_color,
    validate_wall_finish,
)

# items.py:169-175 — display label, thickness in inches. Colors stay in Qt.
WALL_TYPE_THICKNESS = {
    "interior": 4.0,
    "exterior_6": 6.0,
    "exterior_8": 8.0,
    "structural": 12.0,
}

WALL_TYPE_LABELS = {
    "interior": 'Interior  (4")',
    "exterior_6": 'Exterior  (6")',
    "exterior_8": 'Exterior  (8")',
    "structural": 'Structural (12")',
}

DEFAULT_WALL_TYPE = "interior"


def default_thickness(wall_type: str) -> float:
    return WALL_TYPE_THICKNESS.get(wall_type, WALL_TYPE_THICKNESS[DEFAULT_WALL_TYPE])


def effective_thickness(wall_type: str, finish: Optional[WallFinish] = None) -> float:
    """Per-wall override if set, otherwise the wall-type thickness."""
    if finish is not None and finish.thickness_in is not None:
        return float(finish.thickness_in)
    return default_thickness(wall_type)


def merge_into_wall_dict(wall: dict, finish: WallFinish) -> dict:
    """Add finish fields to a wall to_dict payload. Does not remove old keys."""
    out = dict(wall)
    out.update(finish.to_dict())
    return out


def finish_from_wall_dict(wall: dict, default_height_in: float = 96.0) -> WallFinish:
    height = wall.get("height_in")
    try:
        height = float(height) if height not in (None, "", 0, 0.0) else default_height_in
    except (TypeError, ValueError):
        height = default_height_in
    return validate_wall_finish(wall, wall_height_in=height)


def resolve_visual(
    finish: Optional[WallFinish],
    building_cladding: Optional[str] = None,
    building_color: Optional[str] = None,
) -> tuple[str, str]:
    """Resolved (cladding, color) after applying building defaults."""
    clad = (finish.cladding if finish and finish.cladding else None) or building_cladding
    if clad not in CLADDING:
        clad = DEFAULT_CLADDING
    color = (finish.color if finish and finish.color else None) or building_color
    return clad, normalize_metal_color(color, DEFAULT_WALL_COLOR)
