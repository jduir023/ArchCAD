"""CP task 7.3: stronger lawn bounce - the ground probe replaces the env's grey lower half,
more / longer SSGI rays, and a soft energy cap so nothing blows out."""
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from denngl_passes import base, tiers, ssao  # noqa: E402


def test_probe_replaces_the_lower_half():
    src = (ROOT / 'shaders' / 'ibl.glsl').read_text()
    assert 'e = max(e + (gb - dn) * gv, vec3(0.0));' in src
    assert 'max(1.0, luminance(dn) / max(luminance(u_bounce.rgb), 1e-5))' in src   # no darkening
    assert 'max(u_bounce.rgb - env_irradiance(-WORLD_UP), vec3(0.0))' not in src


def test_lawn_bounce_is_green_warm_and_energy_sane():
    f = NS(sun_dir=np.array([0.5, 0.64, 0.58], 'f4'), sun_color=np.array([2.9, 2.6, 2.1], 'f4'), lawn=object(),
           targets={'ibl': {'sh': np.zeros((9, 3), 'f4'), 'intensity': 1.0}})
    r, g, b, on = base.bounce_uniform(f)
    assert on == 1.0 and g > r > b                                   # green, warm (r > b)
    # never more than a white (albedo 1) ground under the same sun could send back
    sun_e = float(np.max(f.sun_color)) * 0.64 / np.pi
    assert max(r, g, b) < sun_e * 0.2


def test_ssgi_stronger_and_capped():
    assert ssao.SSGI_RADIUS_IN == 192.0 and 2.0 <= ssao.SSGI_GAIN <= 3.0
    assert tiers.TIERS['high'].ssgi_samples == 12 and tiers.TIERS['ultra'].ssgi_samples == 16
    frag = (ROOT / 'shaders' / 'pbr.frag.glsl').read_text()
    assert 'SSGI_CAP' in frag and '1.0 - exp(-gl / cap)' in frag


def test_retint_keeps_luminance():
    w = np.array([0.2126, 0.7152, 0.0722])
    dn = np.array([0.17, 0.20, 0.14])                     # the sky model's grey ground (40 deg sun)
    b = np.array([0.03, 0.045, 0.016])                    # lit lawn probe
    gb = b * max(1.0, (dn @ w) / (b @ w))
    assert abs(gb @ w - dn @ w) < 1e-9 and gb[1] > gb[0] > gb[2]    # same energy, green-warm


def test_soft_cap_math():
    cap = 1.5 * 0.2
    for gl in (0.01, 0.1, 0.3, 1.0, 10.0):
        out = cap * (1.0 - np.exp(-gl / cap))
        assert out <= min(gl, cap) + 1e-9                             # never adds energy, never > cap
    assert cap * (1.0 - np.exp(-0.01 / cap)) > 0.0098                 # small bounce passes ~unchanged
