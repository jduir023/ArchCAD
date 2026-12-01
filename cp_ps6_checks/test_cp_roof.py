"""CP task 6.4 -> 7.2: roof shingles - procedural asphalt 3-tab (granules, tab offsets,
keyways, shadow line, roughness variation) replacing the RoofingTiles003 slate stand-in."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pbr_materials as pm  # noqa: E402

MAT = (ROOT / 'shaders' / 'material.glsl').read_text()


def test_shingle_is_procedural_asphalt():
    m = pm.resolve({'key': 'shingle:#3a3d42', 'base': '#3a3d42', 'tile': (36.0, 33.75), 'normal_strength': 2.2})
    assert m['set'] == 'proc:asphalt3tab' and m['proc'] == 1 and m['maps'] == {}
    assert m['tint_mode'] == 1 and m['uv_scale'] == (1.0, 1.0)
    assert m['normal_strength'] == 1.0 and m['stochastic'] is False and 0.0 < m['weather'] < 1.0
    other = pm.resolve({'key': 'shingle:#3a3d42', 'base': '#3a3d42', 'tile': (72.0, 67.5)})
    assert other['uv_scale'] == (2.0, 2.0)
    assert pm.resolve({'key': 'paint:#ffffff', 'base': '#ffffff'})['proc'] == 0


def test_shader_has_the_asphalt_features():
    body = MAT.split('void proc_asphalt')[1].split('\n}\n')[0]
    for w in ('slot', 'shadow', 'gran', 'off', 'h1', 's.rough', 'fwidth'):
        assert w in body, w
    assert 'if (u_proc == 1) proc_asphalt(uv, tbn, s);' in MAT
    assert "'u_proc'" in (ROOT / 'denngl_passes' / 'base.py').read_text()


def test_assets_note():
    lic = (ROOT / 'assets' / 'ASSETS.md').read_text(encoding='utf-8')
    assert 'task 7.2' in lic and 'procedural' in lic
