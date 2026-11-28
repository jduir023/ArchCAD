"""Port module tests for door_styles.py (Premier Plan Studio, phase 1)."""

from door_styles import (
    DENNCAD_PRESETS,
    USB_PRESETS,
    DoorStyle,
    preset_for,
    swing_sign,
    validate_door_style,
)


def test_usb_presets_match_app_js():
    # app.js:126 doorPreset, in inches
    assert USB_PRESETS["interior"] == (32.0, 80.0)
    assert USB_PRESETS["storefront"] == (72.0, 80.0)
    assert USB_PRESETS["overhead"] == (120.0, 80.0)
    assert USB_PRESETS["entry"] == (36.0, 80.0)


def test_denncad_overhead_is_10x8():
    assert DENNCAD_PRESETS["overhead"] == (120.0, 96.0)
    w, h = preset_for("overhead")
    assert (w, h) == (120.0, 96.0)
    assert preset_for("overhead", source="usb") == (120.0, 80.0)


def test_validate_usb_and_unknown():
    s = validate_door_style({"doorStyle": "storefront", "swing": "right", "direction": "out"})
    assert s.style == "storefront"
    assert s.swing == "right"
    assert s.direction == "out"
    s2 = validate_door_style({"door_style": "bogus"})
    assert s2.style == "interior"
    assert s2.swing == "left"
    assert s2.direction == "in"


def test_garage_and_swing_flags():
    assert DoorStyle(style="overhead").is_garage
    assert not DoorStyle(style="overhead").has_swing
    assert not DoorStyle(style="open").has_swing
    assert DoorStyle(style="entry").has_swing
    assert "overhead" in DoorStyle(style="overhead").estimator_label().lower() or "Garage" in DoorStyle(style="overhead").estimator_label()


def test_swing_sign_flips():
    assert swing_sign("left", "in") == 1
    assert swing_sign("right", "in") == -1
    assert swing_sign("left", "out") == -1
    assert swing_sign("right", "out") == 1


def test_to_dict_omits_defaults():
    assert DoorStyle().to_dict() == {}
    assert DoorStyle(style="glass", swing="right").to_dict()["door_style"] == "glass"
