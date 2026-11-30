"""CP: pass caches keyed by id() must check identity (offscreen, no GL).

A rebuilt scene's MaterialSpec / buffers can land on a freed object's id(); a stale entry gave
the polebarn the house's materials (CQ 4:23 PM: 'flat red-brown dirt', random wall colours)."""
import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from denngl_passes import base  # noqa: E402
from denngl_passes.pbr import OpaquePBRPass  # noqa: E402
from denngl_passes.tiers import TIERS  # noqa: E402


class _Obj:
    released = False

    def release(self):
        self.released = True


class _Ctx:
    def vertex_array(self, prog, *a, **k):
        return _Obj()


class _Prog:
    def __iter__(self):
        return iter(['in_pos', 'in_nrm'])


def test_mesh_vao_reused_only_for_the_same_objects():
    cache, p, vbo, ibo = {}, _Prog(), _Obj(), _Obj()
    a = base.mesh_vao(_Ctx(), p, vbo, ibo, cache)
    assert base.mesh_vao(_Ctx(), p, vbo, ibo, cache) is a
    k = next(iter(cache))
    cache[k] = (p, _Obj(), ibo, a)                 # same id() key, different buffer object
    b = base.mesh_vao(_Ctx(), p, vbo, ibo, cache)
    assert b is not a and a.released
    base.release_vaos(cache)
    assert b.released and not cache


def test_material_cache_checks_identity():
    pas = OpaquePBRPass()
    t = TIERS['high']
    lawn = NS(key='grass', base='#4b5744', albedo='grass', tile=(180.0, 180.0), roughness=0.92)
    m = pas.material(lawn, t)
    assert m['set'] == 'Grass004' and pas.material(lawn, t) is m
    brick = NS(key='paint:#7a3b2e', base='#7a3b2e', roughness=0.8)
    stale = pas.material(brick, t)
    pas._mats[(id(lawn), t.texture_res)] = (brick, stale)     # a freed spec's entry on lawn's id()
    again = pas.material(lawn, t)
    assert again is not stale and again['set'] == 'Grass004' and tuple(again['base']) == (1.0, 1.0, 1.0)
