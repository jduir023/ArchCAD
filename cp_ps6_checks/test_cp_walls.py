"""CP task 6.3: siding and stucco - normal maps, AO, weathering; CC0 assets listed in ASSETS.md."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pbr_materials as pm  # noqa: E402


def test_stucco_set_is_cc0_and_listed():
    e = pm.manifest()['WhiteStucco02']
    assert e['license'] == 'CC0-1.0' and 'polyhaven.com' in e['source']
    assert set(e['maps']) >= {'albedo', 'normal', 'roughness', 'ao', 'height'}
    lic = (ROOT / 'assets' / 'ASSETS.md').read_text(encoding='utf-8')
    for fn in e['maps'].values():
        p = ROOT / 'assets' / 'pbr' / 'WhiteStucco02' / fn
        assert p.is_file()
        assert fn in lic and hashlib.sha256(p.read_bytes()).hexdigest() in lic


def test_siding_and_stucco_get_normal_ao_and_weathering():
    stucco = pm.resolve({'key': 'stucco:#e8e0d0', 'base': '#e8e0d0'})
    assert stucco['set'] == 'WhiteStucco02' and {'normal', 'ao'} <= set(stucco['maps'])
    assert stucco['weather'] == 1.0 and stucco['tint_mode'] == 1
    for alb in ('shake:#ffffff', 'stucco:#ffffff'):
        m = pm.resolve({'key': 'siding:x', 'albedo': alb, 'base': '#ffffff'})
        assert m['weather'] > 0.0 and 'normal' in m['maps'] and 'ao' in m['maps'], alb
    mb = pm.resolve({'key': 'siding:x', 'albedo': 'batten:12:2.5', 'base': '#ffffff'})
    assert mb['weather'] > 0.0 and 'normal' in mb['maps'] and mb['set'] is None
    # CP r9: lap siding is procedural vinyl - flat colour, no maps (no grain / nails / seams), light weathering
    m = pm.resolve({'key': 'siding:x', 'albedo': 'lap:#ffffff', 'base': '#ffffff'})
    assert m['set'] == 'proc:vinyl_lap' and m['maps'] == {} and 0.0 < m['weather'] <= 0.5
    paint = pm.resolve({'key': 'paint:#7a3b2e', 'base': '#7a3b2e'})
    assert paint['weather'] == 0.0                       # interior / trim paint stays clean
    assert paint['var'] == (0.0, 0.0, 1.0, 1.0) and paint['stochastic'] is True


def test_shader_weathering_and_binder():
    frag = (ROOT / 'shaders' / 'pbr.frag.glsl').read_text()
    for w in ('u_weather', 'u_ground_y', 'foot', 'streak', 'blot'):
        assert w in frag
    mat = (ROOT / 'shaders' / 'material.glsl').read_text()
    assert 'uniform float u_weather;' in mat
    src = (ROOT / 'denngl_passes' / 'base.py').read_text()
    assert "'u_weather'" in src and "m.get('stochastic', True)" in src
