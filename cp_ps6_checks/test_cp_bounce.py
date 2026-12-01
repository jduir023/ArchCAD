"""CP task 6.2: sky / ground bounce probe (all tiers) + screen-space one-bounce GI (High/Ultra)."""
import math
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from denngl_passes import tiers, base, PROGRAMS  # noqa: E402


def _frame(sun=(0.4, 0.7, 0.3), lawn=True, sh=None):
    sh = np.zeros((9, 3), 'f4') if sh is None else sh
    return NS(sun_dir=np.asarray(sun, 'f4'), sun_color=np.array([3.0, 2.8, 2.5], 'f4'), lawn=object() if lawn else None,
              targets={'ibl': {'sh': sh, 'intensity': 1.0}})


def test_bounce_probe_follows_sun_sky_and_ground():
    assert base.bounce_uniform(NS(targets={}, lawn=None, sun_dir=(0, 1, 0), sun_color=(1, 1, 1))) == (0.0, 0.0, 0.0, 0.0)
    lawn = base.bounce_uniform(_frame())
    assert lawn[3] == 1.0 and lawn[1] > lawn[0] > lawn[2] > 0.0           # green lawn bounce
    paved = base.bounce_uniform(_frame(lawn=False))
    assert paved[0] > lawn[0] and paved[0] / paved[1] < 1.2           # neutral ground, warm sun
    low = base.bounce_uniform(_frame(sun=(0.9, 0.1, 0.0)))
    assert low[1] < lawn[1]                                                # low sun: less bounce
    night = base.bounce_uniform(_frame(sun=(0.0, -1.0, 0.0)))
    assert night[:3] == (0.0, 0.0, 0.0)
    sh = np.zeros((9, 3), 'f4'); sh[0] = 1.0
    sky = base.bounce_uniform(_frame(sun=(0.0, -1.0, 0.0), sh=sh))
    assert sky[1] > 0.0                                                    # sky-lit ground still bounces


def test_ibl_irradiance_takes_the_lower_half_from_the_probe():
    src = (ROOT / 'shaders' / 'ibl.glsl').read_text()
    assert 'uniform vec4 u_bounce;' in src and 'env_irradiance(-WORLD_UP)' in src
    assert '0.5 - 0.5 * N.y' in src                                        # ground view factor


def test_ssgi_tiers_programs_and_pbr_hook():
    assert tiers.TIERS['high'].ssgi and tiers.TIERS['ultra'].ssgi
    assert not tiers.TIERS['low'].ssgi and not tiers.TIERS['medium'].ssgi
    assert tiers.TIERS['ultra'].ssgi_samples >= tiers.TIERS['high'].ssgi_samples
    assert tiers.shader_defines(tiers.TIERS['high'])['SSGI_SAMPLES'] == 12
    assert PROGRAMS['ssgi'] == ('fullscreen.vert', 'ssgi.frag')
    assert PROGRAMS['ssgi_blur'] == ('fullscreen.vert', 'ssgi_blur.frag')
    frag = (ROOT / 'shaders' / 'pbr.frag.glsl').read_text()
    assert 'u_ssgi_gain' in frag and 'texture(u_ssgi' in frag
    src = (ROOT / 'denngl_passes' / 'pbr.py').read_text()
    assert 'cp_prev_hdr' in src
    from denngl_passes.ssao import SSAOPass, SSGI_RADIUS_IN
    assert 72.0 <= SSGI_RADIUS_IN <= 192.0
    assert 'SSGI_STEPS' in (ROOT / 'shaders' / 'ssgi.frag.glsl').read_text()
    p = SSAOPass()
    fr = NS(tier=tiers.TIERS['low'], targets={})
    p.res = NS()                                  # no previous frame, Low: SSGI stays off
    p._ssgi(fr, None, None)
    assert fr.targets['ssgi'] is None
