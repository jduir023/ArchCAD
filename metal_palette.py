"""Metal panel colors, wall cladding, and wainscot types for DennCad.

Faithful port of Premier Plan Studio palette.js and the finish keys in
app.js validatedWallFinish. Units for heights are inches.

These identifiers are the ones to store in .acad files. UI labels can change
without a format bump.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Optional


def is_json_int(raw) -> bool:
    """True when a JSON value was an integer (not bool, not 108.0)."""
    return isinstance(raw, int) and not isinstance(raw, bool)


def json_keep_num(value, keep_int):
    """Write value as a JSON int when it was loaded as one and is still whole."""
    f = float(value)
    if keep_int and f.is_integer() and abs(f) <= 2 ** 53:
        return int(f)
    return f

# palette.js — 21 named metal-panel colors, in listed order.
METAL_COLORS: tuple[tuple[str, str], ...] = (
    ("White", "#e3e3d8"),
    ("Bright White", "#f5f5ed"),
    ("Light Stone", "#c5bda0"),
    ("Gray", "#999d97"),
    ("Clay", "#a29b87"),
    ("Charcoal", "#535654"),
    ("Green", "#36564a"),
    ("Burnished Slate", "#625e50"),
    ("Buckskin", "#a28455"),
    ("Brown", "#59483a"),
    ("Tan", "#baaa84"),
    ("Gallery Blue", "#4a6b86"),
    ("Plum", "#533847"),
    ("Blue", "#3c6474"),
    ("Red", "#8e3e34"),
    ("Sapphire Blue", "#31598a"),
    ("Dark Red", "#652d2b"),
    ("Bright Red", "#b92b2d"),
    ("Black", "#292d2d"),
    ("Copper Penny", "#a16c45"),
    ("Galvalume", "#aeb6b3"),
)

METAL_COLORS_BY_HEX = {hexcode.lower(): name for name, hexcode in METAL_COLORS}
METAL_COLORS_BY_NAME = {name.lower(): hexcode for name, hexcode in METAL_COLORS}

# USB app.js validatedWallFinish material keys, with Plan Studio UI labels.
CLADDING = {
    "metal": "Vertical metal",
    "siding": "Lap siding",
    "stone": "Natural stone",
    "concrete": "Stucco / concrete",
    "plain": "Smooth",
}

# USB baseType values.
WAINSCOT_TYPES = {
    "none": "None",
    "metal": "Metal wainscoting",
    "stone": "Stone veneer",
}

STONE_STYLES = {
    "limestone": "Gray limestone",
    "fieldstone": "Mixed fieldstone",
    "sandstone": "Warm sandstone",
}

DEFAULT_WALL_COLOR = "#c5bda0"  # Light Stone, a common metal-building color
DEFAULT_ROOF_COLOR = "#535654"  # Charcoal
DEFAULT_TRIM_COLOR = "#292d2d"  # Black; dark corner / rake / fascia trim
DEFAULT_BASE_HEIGHT_IN = 36.0   # USB default 3 ft when a base is present
DEFAULT_CLADDING = "siding"     # DennCad's current vinyl default
HEX_RE_OK = None


def _is_hex_color(value: str) -> bool:
    if not isinstance(value, str):
        return False
    v = value.strip()
    if len(v) != 7 or not v.startswith("#"):
        return False
    try:
        int(v[1:], 16)
    except ValueError:
        return False
    return True


def normalize_metal_color(value: Optional[str], fallback: str = DEFAULT_WALL_COLOR) -> str:
    """Snap a color to the nearest named metal panel, else keep a valid hex.

    Matches app.js normalizeMetalColor: named palette first, then nearest
    RGB, then fallback. A valid #rrggbb that is not in the palette is
    snapped to the nearest palette color, same as the USB app.
    """
    if not value:
        return fallback
    raw = str(value).strip()
    by_name = METAL_COLORS_BY_NAME.get(raw.lower())
    if by_name:
        return by_name
    if not _is_hex_color(raw):
        return fallback
    n = int(raw[1:], 16)
    rgb = ((n >> 16) & 255, (n >> 8) & 255, n & 255)
    best_color = fallback
    best_d = float("inf")
    for _name, hexcode in METAL_COLORS:
        h = int(hexcode[1:], 16)
        hr = ((h >> 16) & 255, (h >> 8) & 255, h & 255)
        d = sum((a - b) ** 2 for a, b in zip(rgb, hr))
        if d < best_d:
            best_d = d
            best_color = hexcode
    return best_color


def color_name(hexcode: str) -> Optional[str]:
    return METAL_COLORS_BY_HEX.get((hexcode or "").lower())


@dataclass(frozen=True)
class WallFinish:
    """Per-wall finish stored on a WallItem / in a v3 .acad wall dict."""

    cladding: Optional[str] = None          # CLADDING key, or None = building default
    color: Optional[str] = None             # #rrggbb, or None = building default
    thickness_in: Optional[float] = None    # override of WALL_TYPES thickness
    wainscot: str = "none"                  # WAINSCOT_TYPES key
    wainscot_height_in: Optional[float] = None
    wainscot_color: Optional[str] = None
    stone_style: Optional[str] = None       # STONE_STYLES key, used when stone or stone wainscot
    # Remember the JSON integer type of loaded numeric fields (not saved).
    thickness_json_int: bool = field(default=False, compare=False, repr=False)
    wainscot_height_json_int: bool = field(default=False, compare=False, repr=False)

    def to_dict(self) -> dict:
        """Only write set fields, so old readers can ignore them."""
        d = {}
        if self.cladding:
            d["cladding"] = self.cladding
        if self.color:
            d["color"] = self.color
        if self.thickness_in is not None:
            d["thickness_in"] = json_keep_num(self.thickness_in, self.thickness_json_int)
        if self.wainscot and self.wainscot != "none":
            d["wainscot"] = self.wainscot
            if self.wainscot_height_in is not None:
                d["wainscot_height_in"] = json_keep_num(
                    self.wainscot_height_in, self.wainscot_height_json_int)
            if self.wainscot_color:
                d["wainscot_color"] = self.wainscot_color
        if self.stone_style:
            d["stone_style"] = self.stone_style
        return d

    @classmethod
    def from_dict(cls, d: Optional[dict], wall_height_in: float = 96.0) -> "WallFinish":
        if not d:
            return cls()
        return validate_wall_finish(d, wall_height_in=wall_height_in)


def validate_wall_finish(d: dict, wall_height_in: float = 96.0) -> WallFinish:
    """Port of app.js validatedWallFinish, in inches."""
    cladding = d.get("cladding") or d.get("material")  # USB used 'material'
    if cladding not in CLADDING:
        cladding = None
    color = None
    raw_color = d.get("color")
    if raw_color:
        color = normalize_metal_color(raw_color, fallback="")
        if not color:
            color = None
    thickness = d.get("thickness_in", d.get("thickness"))
    keep_thickness_int = "thickness_in" in d and is_json_int(d.get("thickness_in"))
    try:
        thickness = float(thickness) if thickness not in (None, "", 0, 0.0) else None
    except (TypeError, ValueError):
        thickness = None
    if thickness is not None and not (2.0 <= thickness <= 24.0):
        thickness = None
        keep_thickness_int = False
    wainscot = d.get("wainscot") or d.get("baseType") or "none"
    if wainscot not in WAINSCOT_TYPES:
        wainscot = "none"
    height = d.get("wainscot_height_in", d.get("baseHeight"))
    keep_height_int = "wainscot_height_in" in d and is_json_int(d.get("wainscot_height_in"))
    # USB baseHeight was in feet. Accept feet only when the key is baseHeight
    # and the value is clearly in feet (< 15 and wall is in inches).
    try:
        height = float(height) if height not in (None, "") else None
    except (TypeError, ValueError):
        height = None
    if height is not None and "baseHeight" in d and "wainscot_height_in" not in d and height <= 15:
        height = height * 12.0
        keep_height_int = False
    if wainscot != "none":
        if height is None or not (6.0 <= height < wall_height_in):
            height = min(DEFAULT_BASE_HEIGHT_IN, max(6.0, wall_height_in - 6.0))
            keep_height_int = False
    else:
        height = None
    wcolor = d.get("wainscot_color") or d.get("baseColor")
    if wcolor:
        wcolor = normalize_metal_color(wcolor, fallback="") or None
    else:
        wcolor = None
    stone = d.get("stone_style") or d.get("stoneStyle")
    if stone not in STONE_STYLES:
        stone = None
    return WallFinish(
        cladding=cladding,
        color=color,
        thickness_in=thickness,
        wainscot=wainscot,
        wainscot_height_in=height,
        wainscot_color=wcolor,
        stone_style=stone,
        thickness_json_int=bool(keep_thickness_int and thickness is not None),
        wainscot_height_json_int=bool(keep_height_int and height is not None),
    )


def palette_as_options() -> list[tuple[str, str]]:
    """(label, hex) pairs for a combo box, in palette order."""
    return list(METAL_COLORS)


def resolve_building_defaults(
    cladding: Optional[str] = None,
    color: Optional[str] = None,
) -> tuple[str, str]:
    return (
        cladding if cladding in CLADDING else DEFAULT_CLADDING,
        normalize_metal_color(color, DEFAULT_WALL_COLOR),
    )


def iter_cladding_labels() -> Iterable[tuple[str, str]]:
    return CLADDING.items()
