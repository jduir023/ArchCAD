"""Lot props pass (QB, qb-rend-veg): AC condenser, mailbox, trash cans, satellite dish,
utility pole + street lines + service drop.  Procedural geometry (veg_lib.lot), one
static VBO, one draw, rebuilt only when the footprint seed or tier changes.  Runtime only.

Exported through veg_lot.PASSES (CP's loader only imports veg_*/atmos_*), slot 'veg',
order 20 (after veg_plants).  Budget (design, High 720p): 0.15 ms.
"""
from __future__ import annotations

import numpy as np

from ._mgl import moderngl
from .base import Pass, set_all, camera_uniforms, bind_lighting
from .veg_lib.common import veg_tier, site_for_gpu, BUDGET_MS_HIGH
from .veg_lib.lot import build_props
from .veg_lib.stage import stage_shows_yard

PROGRAMS = {'props_lot': ('props_lot.vert', 'props_lot.frag')}


def frame_wet(frame) -> float:
    """Rain wetness 0..1 for this frame: the look option exactly as pbr.py reads it (frame.look is
    rebuilt every frame), else CP's published Frame.targets['wet'].  Non-finite / missing = dry."""
    import math
    look = getattr(frame, 'look', None)
    w = look.get('wet') if isinstance(look, dict) and 'wet' in look else None
    if w is None:
        w = (getattr(frame, 'targets', None) or {}).get('wet', 0.0)
    try:
        w = float(w or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return min(max(w, 0.0), 1.0) if math.isfinite(w) else 0.0


def wet_uniforms(frame) -> dict:
    """u_wet + (when wet) CP's look.puddle_uniforms(look): exactly what pbr.py sets on paving."""
    wet = frame_wet(frame)
    out = {'u_wet': wet}
    if wet > 0.0:
        from .look import puddle_uniforms
        out.update(puddle_uniforms(getattr(frame, 'look', None)))
    return out


class PropsLotPass(Pass):
    name = 'props_lot'
    slot = 'veg'
    order = 20
    budget_ms = BUDGET_MS_HIGH['props_lot']

    def __init__(self):
        super().__init__()
        self._site_cache = {}
        self._key = None
        self.vbo = self.vao = None
        self.count = 0
        self.where = {}

    def geometry(self, frame):
        vt = veg_tier(frame.tier)
        site = site_for_gpu(self.gpu, frame, self._site_cache)
        key = (None if site is None else site.seed, id(site), bool(vt['props_on']), bool(vt['props_power_lines']),
               bool(vt.get('foliage', True)), bool(vt.get('yard_props', True)))
        if key != self._key:
            v, self.where = build_props(site, vt)
            self._release()
            self.count = len(v)
            if self.count:
                self.vbo = self.ctx.buffer(np.ascontiguousarray(v).tobytes())
            self._key = key
        return self.count

    def _run(self, frame):
        T = frame.targets
        # finished / furnished only: keep any cached VBO, skip rebuild and draw
        if not stage_shows_yard(frame, getattr(self, 'gpu', None)):
            T['props_lot'] = {'verts': int(self.count), 'skipped': True, **self.where}
            return
        n = self.geometry(frame)
        T['props_lot'] = {'verts': n, **self.where}
        if not n:
            return
        from . import tiers
        p = self.res.program('props_lot.vert', 'props_lot.frag', tiers.shader_defines(frame.tier))
        if self.vao is None or self._vao_prog is not p:
            if self.vao is not None:
                self.vao.release()
            self.vao = self.ctx.vertex_array(p, [(self.vbo, '3f 3f 3f 2f 4f', 'in_pos', 'in_nrm', 'in_col', 'in_rm', 'in_wet')])
            self._vao_prog = p
        ctx = self.ctx
        T['main_fbo'].use()
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.depth_func = '<='
        ctx.disable(moderngl.CULL_FACE)
        ctx.disable(moderngl.BLEND)
        set_all(p, camera_uniforms(frame))
        bind_lighting(p, frame, first_unit=8)
        set_all(p, wet_uniforms(frame))
        self.vao.render(moderngl.TRIANGLES)

    def _release(self):
        for o in (self.vao, self.vbo):
            if o is not None:
                o.release()
        self.vao = self.vbo = None
        self._vao_prog = None
