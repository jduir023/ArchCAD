"""Task 8.1: the material binder skips a re-bind for consecutive items with the same material
(only inside a draw loop's begin()/end()), caches per-(program, material, tier) uniform values,
and the CSM only calls plug-in casters for cascades starting inside the veg near ring."""
import inspect
import types

from denngl_passes import base, shadow_csm, pbr
from denngl_passes.tiers import TIERS


class U:
    def __init__(self):
        self.value, self.writes = None, 0

    def __setattr__(self, k, v):
        if k == 'value':
            object.__setattr__(self, 'writes', getattr(self, 'writes', 0) + 1)
        object.__setattr__(self, k, v)


class Prog(dict):
    def __missing__(self, k):
        u = self[k] = U()
        return u


class Tex:
    def __init__(self):
        self.uses = 0

    def use(self, location=0):
        self.uses += 1


def _binder(monkeypatch):
    monkeypatch.setattr(base, 'has_uniform', lambda p, k: True)
    t = Tex()
    res = types.SimpleNamespace(white_tex=lambda: t)
    cache = types.SimpleNamespace(get=lambda path, size: t)
    return base.MaterialBinder(res, cache), t


def _mat(r):
    return {'base': (r, 0.5, 0.5), 'roughness': 0.5, 'metalness': 0.0, 'specular': 0.5,
            'normal_strength': 1.0, 'uv_scale': (1.0, 1.0), 'tint_mode': 0, 'tint_ref': 1.0,
            'pom_scale': 0.0, 'emissive': (0, 0, 0), 'opacity': 1.0, 'maps': {}}


def test_same_material_skips_inside_loop_only(monkeypatch):
    b, tex = _binder(monkeypatch)
    p, m1, m2, tier = Prog(), _mat(0.1), _mat(0.9), TIERS['high']
    b.begin()
    for m in (m1, m1, m1, m2, m2, m1):
        b.bind(p, m, tier)
    b.end()
    assert (b.binds, b.skips) == (3, 3) and tex.uses == 18
    assert p['u_base_color'].value == (0.1, 0.5, 0.5)
    b.bind(p, m1, tier)
    b.bind(p, m1, tier)                       # outside a loop: never skipped (other passes own the units)
    assert b.binds == 5


def test_cached_values_match_uniform_table(monkeypatch):
    b, _ = _binder(monkeypatch)
    p, m, tier = Prog(), _mat(0.3), TIERS['high']
    b.bind(p, m, tier)
    want = base.MaterialBinder.uniforms(m, tier, 0)
    for k, v in want.items():
        assert p[k].value == v, k
    assert p['u_albedo_map'].value == 0 and p['u_rough_map'].value == 2


def test_draw_items_brackets_binder_and_extra_casters_are_ring_limited():
    src = inspect.getsource(pbr.OpaquePBRPass.draw_items)
    assert 'self.binder.begin()' in src and 'self.binder.end()' in src
    for name in ('low', 'medium', 'high', 'ultra'):
        assert 12 * 100 <= shadow_csm._extra_near_in(TIERS[name]) <= 12 * 170
    assert 'starts[i] < extra_near' in inspect.getsource(shadow_csm)
