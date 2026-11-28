"""Port module tests for wall_finish.py (Premier Plan Studio, phase 1)."""

from wall_finish import (
    WALL_TYPE_THICKNESS,
    default_thickness,
    effective_thickness,
    finish_from_wall_dict,
    merge_into_wall_dict,
    resolve_visual,
)
from metal_palette import WallFinish


def test_wall_type_thickness_matches_items_py():
    assert WALL_TYPE_THICKNESS == {
        "interior": 4.0,
        "exterior_6": 6.0,
        "exterior_8": 8.0,
        "structural": 12.0,
    }
    assert default_thickness("exterior_8") == 8.0
    assert default_thickness("unknown") == 4.0


def test_effective_thickness_prefers_override():
    fin = WallFinish(thickness_in=5.5)
    assert effective_thickness("exterior_8", fin) == 5.5
    assert effective_thickness("exterior_8", WallFinish()) == 8.0


def test_merge_and_round_trip():
    wall = {"type": "wall", "id": "w1", "x1": 0, "y1": 0, "x2": 120, "y2": 0, "wall_type": "exterior_6"}
    fin = WallFinish(cladding="metal", color="#a16c45", thickness_in=6.0, wainscot="metal", wainscot_height_in=36)
    merged = merge_into_wall_dict(wall, fin)
    assert merged["wall_type"] == "exterior_6"
    assert merged["cladding"] == "metal"
    back = finish_from_wall_dict(merged)
    assert back.cladding == "metal"
    assert back.color == "#a16c45"
    assert back.wainscot == "metal"


def test_resolve_visual_building_default():
    clad, color = resolve_visual(WallFinish(), building_cladding="metal", building_color="#292d2d")
    assert clad == "metal"
    assert color == "#292d2d"
    clad2, _ = resolve_visual(WallFinish(cladding="stone"))
    assert clad2 == "stone"
