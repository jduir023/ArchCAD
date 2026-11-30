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


