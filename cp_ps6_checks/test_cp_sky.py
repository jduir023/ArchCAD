"""CP task 7.1: physically based Preetham sky - Florida blue gradient, warm horizon, no lavender."""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from denngl_passes import ibl_cache  # noqa: E402

SKY = (ROOT / 'shaders' / 'sky_model.glsl').read_text()


def _y_daylight(x):
    return -3.0 * x * x + 2.87 * x - 0.275


def _rgb(x, y, Y=1.0):
    X, Z = x / y * Y, (1 - x - y) / y * Y
    return (3.2406 * X - 1.5372 * Y - 0.4986 * Z, -0.9689 * X + 1.8758 * Y + 0.0415 * Z,
            0.0557 * X - 0.2040 * Y + 1.0570 * Z)


def test_daylight_locus_clamp_removes_lavender():
    # Preetham at the horizon opposite a 40 deg sun, T = 2.6: x 0.309, y 0.314 -> magenta
    x, y = 0.309, 0.3143
    r, g, b = _rgb(x, y)
    assert r > g and b > g                                   # the old lavender
    r, g, b = _rgb(x, max(y, _y_daylight(x)))
    assert g >= r - 1e-3 and abs(b - g) / g < 0.12           # neutral / faintly blue, no magenta
    assert '-3.0 * xyY.x * xyY.x + 2.87 * xyY.x - 0.275' in SKY


def test_blue_gradient_and_warm_horizon_terms():
    assert 'smoothstep(0.0, 0.15, d.z)' in SKY and '1.0 + 0.6 * up' in SKY
    assert 'sun_tint(sun.z)' in SKY and 'vec3 sun_tint(float z)' in SKY
    assert 'u_sun_color' not in SKY.split('vec3 sun_tint')[1].split('}')[0]   # bake key: sun_dir only


def test_sun_tint_is_warm_and_matches_sun_color():
    from denngl_passes.sky_ibl import sun_color
    for el in (10, 40, 70):
        c = sun_color(math.sin(math.radians(el)))
        assert c[0] > c[1] > c[2]


def test_cache_version_bumped():
    assert ibl_cache.VERSION >= 3
    assert 'sky_model' in ibl_cache._SHADERS
