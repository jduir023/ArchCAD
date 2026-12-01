"""CP round 7: dusk facade fill, QB wet API (mulch / foliage kinds, film / gloss scale, pool grade),
wet paving darker at grazing angles (specular-weight cap, puddle Fresnel ceiling)  (no GL)."""
from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from denngl_passes import look as LK  # noqa: E402,F401

NAN = float('nan')


def _src(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


def _define(src, name):
    line = next(l for l in src.splitlines() if l.startswith('#define ' + name + ' '))
    return float(line.split()[2])


def test_r7_wet_paving_specw_cap_wired():
    ibl = _src('shaders/ibl.glsl')
    assert 'float cp_specw_cap = 1.0;' in ibl                       # default off for every other shader
    assert 'bad_f(cp_specw_cap) ? 1.0 : clamp(cp_specw_cap, 0.0, 1.0)' in ibl
    assert 'spec_weight = min(spec_weight, vec3(cap));' in ibl
    assert ibl.index('spec_weight = min(spec_weight, vec3(cap));') < ibl.index('vec3 specular = env_specular(')
    w = _src('shaders/wet.glsl')
    assert 0.02 <= _define(w, 'WET_REFL_CAP') <= 0.2 and 0.0 < _define(w, 'WET_DARKEN_PAVE') <= 0.3
    assert 'cp_specw_cap = min(cp_specw_cap, mix(1.0, WET_REFL_CAP, pave));' in w
    assert '(1.0 - pm)' in w.split('float pave =')[1].split(';')[0]   # puddles keep their mirror
    assert 0.3 <= _define(w, 'PUDDLE_F_MAX') <= 0.6 and 'min(F, PUDDLE_F_MAX)' in w
