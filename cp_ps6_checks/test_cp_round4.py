"""CP round 4 (tasks 9.1-9.4): look options, tier toggles and pass order (no GL)."""
from __future__ import annotations

import math

from denngl_passes import PASS_ORDER, PROGRAMS, tiers
from denngl_passes.look import LOOK_DEFAULTS, look_options


class _V:
    pass


def _gpu(d):
    v = _V()
    v._denngl_look = d
    g = _V()
    g.view = v
    return g


def test_contact_tier_toggle():
    assert not tiers.TIERS['low'].contact_shadows
    for n in ('medium', 'high', 'ultra'):
        t = tiers.TIERS[n]
        assert t.contact_shadows and t.contact_steps >= 8 and t.contact_len_in > 0
        assert tiers.shader_defines(t)['CONTACT_STEPS'] == t.contact_steps
    assert tiers.shader_defines(tiers.TIERS['low'])['CONTACT_STEPS'] >= 1   # still compiles


def test_contact_pass_after_resolve_before_ssr():
    names = [c.__name__ for c in PASS_ORDER]
    i = names.index('ContactShadowPass')
    assert names[i - 1] == 'ResolvePass' or names.index('ResolvePass') < i
    assert i < names.index('SSRPass') and i < names.index('GlassPass')
    assert 'contact' in PROGRAMS


def test_look_options_defaults_and_priority():
    assert look_options() == LOOK_DEFAULTS
    o = look_options({'look': {'contact': 'off', 'bogus': 1}}, _gpu({'contact': True}))
    assert o['contact'] is False and 'bogus' not in o
    o = look_options({}, _gpu({'contact': 0}))
    assert o['contact'] is False


def test_film_tier_toggle_off_on_low():
    assert tiers.TIERS['low'].film_grain == 0.0 and tiers.TIERS['low'].vignette == 0.0
    for n in ('medium', 'high', 'ultra'):
        t = tiers.TIERS[n]
        assert 0.0 < t.film_grain <= 0.02 and 0.0 < t.vignette <= 0.2      # subtle


def test_exposure_compensation_is_clamped():
    assert look_options({'look': {'ev': 9}})['ev'] == 4.0
    assert look_options({'look': {'ev': '-12'}})['ev'] == -4.0
    assert look_options({'look': {'ev': float('nan')}})['ev'] == 0.0
    assert look_options({'look': {'ev': 'junk'}})['ev'] == 0.0
    assert look_options({'look': {'film': 'off'}})['film'] is False
