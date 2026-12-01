"""CP task 6.4: roof shingles - parallax relief plus per-tab roughness / colour variation."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pbr_materials as pm  # noqa: E402
from denngl_passes import tiers  # noqa: E402


def test_shingle_relief_and_variation():
    m = pm.resolve({'key': 'shingle:#3a3d42', 'base': '#3a3d42'})
    assert m['set'] == 'RoofingTiles003' and m['tint_mode'] == 1
    assert 'height' in m['maps'] and 'normal' in m['maps'] and 'roughness' in m['maps']
    assert 0.0 < m['pom_scale'] <= 0.04                  # ~1 in of relief, not a cliff
    assert m['stochastic'] is False                      # keep the tab grid aligned
    av, rv, cols, rows = m['var']
    assert 0.0 < av <= 0.1 and 0.05 <= rv <= 0.2 and (cols, rows) == (8.0, 16.0)
    assert 0.0 < m['weather'] < 1.0


def test_high_tier_has_pom_and_shader_uses_var():
    assert tiers.TIERS['high'].pom_steps > 0 and tiers.TIERS['low'].pom_steps == 0
    mat = (ROOT / 'shaders' / 'material.glsl').read_text()
    assert 'parallax_uv' in mat and 'u_var' in mat and 'u_height_map' in mat


def test_assets_note_rechecked():
    lic = (ROOT / 'assets' / 'ASSETS.md').read_text(encoding='utf-8')
    assert 'task 6.4' in lic and 'RoofingTiles003' in lic
