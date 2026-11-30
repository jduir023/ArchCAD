"""CP: hooks QB's qb-rend-veg plug-ins need (bf4ed0b PROPOSE_TO_CP.md).  Offscreen, no GL."""
import inspect
import logging
import sys
import types
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import denngl_passes as dp  # noqa: E402
from denngl_passes import tiers, plugins, base, grass, shadow_csm  # noqa: E402


class _U:
    def __init__(self):
        self.value = None


class _Prog(dict):
    """Fake moderngl Program: iterates member names, prog[name].value is settable."""
    def __init__(self, names):
        super().__init__({n: _U() for n in names})

    def __iter__(self):
        return iter(self.keys())


class _Tex:
    def __init__(self):
        self.units = []

    def use(self, location=0):
        self.units.append(location)


# -- 3. bloom is QB's --------------------------------------------------------------------
def test_cp_bloom_off_on_every_tier():
    assert all(t.bloom is False for t in tiers.TIERS.values())
    from denngl_passes.tonemap import TonemapPass
    tp = TonemapPass()
    assert tp.bloom == [] and hasattr(tp, '_bloom_chain')       # chain only built behind Tier.bloom
    src = inspect.getsource(TonemapPass._run)
    assert 'if t.bloom:' in src and "0.04 if t.bloom else 0.0" in src


# -- 4. QB's 19 tier keys ----------------------------------------------------------------
def test_veg_tier_keys_exact():
    keys = tiers.VEG_TIER_KEYS
    assert set(keys) == set(tiers.TIER_NAMES)
    assert all(len(v) == 19 and set(v) == set(keys['high']) for v in keys.values())
    for n, t in tiers.TIERS.items():
        for k, v in keys[n].items():
            assert getattr(t, k) == v, (n, k)
    lo, me, hi, ul = (tiers.TIERS[n] for n in tiers.TIER_NAMES)
    assert not lo.veg_plants and lo.veg_max_plants == 0
    assert me.veg_plants and me.veg_max_plants == 60 and not me.veg_shadows
    assert hi.veg_max_plants == 140 and hi.veg_shadows and hi.atmos_shaft_samples == 24
    assert ul.veg_max_plants == 220 and ul.atmos_shaft_samples == 32
    assert all(t.grass_breakup for t in tiers.TIERS.values())


# -- 1. pre_opaque slot -------------------------------------------------------------
def test_pre_opaque_slot():
    assert plugins.SLOTS == ('pre_opaque', 'veg', 'post_hdr')
    assert dp.PLUGIN_ANCHORS['pre_opaque'] == (dp.OpaquePBRPass, 'before')


