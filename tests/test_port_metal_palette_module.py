"""Port module tests for metal_palette.py (Premier Plan Studio, phase 1)."""

from metal_palette import (
    CLADDING,
    METAL_COLORS,
    STONE_STYLES,
    WAINSCOT_TYPES,
    WallFinish,
    color_name,
    normalize_metal_color,
    validate_wall_finish,
)


def test_palette_has_21_colors():
    assert len(METAL_COLORS) == 21
    assert METAL_COLORS[0] == ("White", "#e3e3d8")
    assert METAL_COLORS[-1] == ("Galvalume", "#aeb6b3")
    assert color_name("#535654") == "Charcoal"
    assert color_name("#a16c45") == "Copper Penny"


def test_normalize_named_and_hex():
    assert normalize_metal_color("Galvalume") == "#aeb6b3"
    assert normalize_metal_color("#A16C45") == "#a16c45"
    # nearest: slightly off charcoal snaps to Charcoal
    assert normalize_metal_color("#525755") == "#535654"
    assert normalize_metal_color("not-a-color") == "#c5bda0"
    assert normalize_metal_color(None) == "#c5bda0"


def test_validate_finish_usb_keys_in_feet():
    f = validate_wall_finish(
        {
            "material": "metal",
            "color": "#a16c45",
            "baseType": "stone",
            "baseHeight": 3,  # feet, USB key
            "stoneStyle": "fieldstone",
        },
        wall_height_in=96.0,
    )
    assert f.cladding == "metal"
    assert f.color == "#a16c45"
    assert f.wainscot == "stone"
    assert f.wainscot_height_in == 36.0
    assert f.stone_style == "fieldstone"


def test_validate_rejects_bad_keys_and_fills_base_height():
    f = validate_wall_finish({"cladding": "brick", "wainscot": "metal", "thickness_in": 99})
    assert f.cladding is None
    assert f.wainscot == "metal"
    assert f.wainscot_height_in == 36.0
    assert f.thickness_in is None


def test_to_dict_omits_defaults():
    empty = WallFinish().to_dict()
    assert empty == {}
    written = WallFinish(cladding="metal", color="#292d2d", wainscot="metal", wainscot_height_in=24).to_dict()
    assert written["cladding"] == "metal"
    assert "stone_style" not in written


def test_registries_complete():
    assert set(CLADDING) == {"metal", "siding", "stone", "concrete", "plain"}
    assert set(WAINSCOT_TYPES) == {"none", "metal", "stone"}
    assert set(STONE_STYLES) == {"limestone", "fieldstone", "sandstone"}
