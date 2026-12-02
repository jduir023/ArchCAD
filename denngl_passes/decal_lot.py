"""Lot decals pass (QB, qb-rend-veg): oil stains, tire tracks and cracks on the driveway, rust
streaks under the eave (real wall bodies only), a dirt-splash band along the wall base (faces
that meet grade; a wall on piers gets none).  Atlas assets/veg/decal_atlas.png
(procedural, CC0 by QB).  One instanced draw of multiplicative quads (DST_COLOR, ZERO):
only the HDR colour changes; normals / velocity / spec weight are written as 1.0 and so
kept.  Depth test on, depth writes off.  Capped by tier key decal_max.  Runtime only.

Exported through veg_lot.PASSES, slot 'veg', order 30 (after props).  Budget: 0.10 ms.
"""
from __future__ import annotations

import numpy as np

from ._mgl import moderngl
from .base import Pass, set_all, bind_tex, camera_uniforms
from .veg_lib.common import veg_tier, site_for_gpu, asset_path, BUDGET_MS_HIGH
from .veg_lib.lot import place_decals
from .veg_lib.stage import stage_shows_decals

PROGRAMS = {'decal_lot': ('decal_lot.vert', 'decal_lot.frag')}
CORNERS = np.array([-1, -1, 1, -1, 1, 1, -1, -1, 1, 1, -1, 1], 'f4')


class DecalLotPass(Pass):
    name = 'decal_lot'
    slot = 'veg'
    order = 30
    budget_ms = BUDGET_MS_HIGH['decal_lot']

    def __init__(self):
        super().__init__()
        self._site_cache = {}
        self._key = None
        self.rows = np.zeros((0, 11), 'f4')
        self._gl = None
        self.vao = None
        self._vao_prog = None

    def decals(self, frame):
        vt = veg_tier(frame.tier)
        site = site_for_gpu(self.gpu, frame, self._site_cache)
        key = (None if site is None else site.seed, id(site), vt['name'], vt['decal_max'], bool(vt['decals_on']))
        if key != self._key:
            self.rows = place_decals(site, vt)
            self._key = key
            if self._gl is not None:
                d = self.rows.tobytes()
                if len(d) > self._gl['inst'].size:
                    self._gl['inst'].orphan(len(d))
                if d:
                    self._gl['inst'].write(d)
        return self.rows

    def _run(self, frame):
        T = frame.targets
        if not stage_shows_decals(frame, getattr(self, 'gpu', None)):
            T['decal_lot'] = 0  # drawn count; cache (_key / rows / VBO) is kept
            return
        rows = self.decals(frame)
        T['decal_lot'] = len(rows)
        if not len(rows):
            return
        ctx = self.ctx
        if self._gl is None:
            from .textures import TextureCache
            tc = TextureCache(ctx, aniso=8.0)
            tex = tc.get(asset_path('decal_atlas.png'))
            tex.repeat_x = tex.repeat_y = False
            inst = ctx.buffer(reserve=max(len(rows.tobytes()), 11 * 4 * 16), dynamic=True)
            inst.write(rows.tobytes())
            self._gl = {'tc': tc, 'tex': tex, 'vbo': ctx.buffer(CORNERS.tobytes()), 'inst': inst}
        g = self._gl
        p = self.res.program('decal_lot.vert', 'decal_lot.frag', None)
        if self.vao is None or self._vao_prog is not p:
            if self.vao is not None:
                self.vao.release()
            self.vao = ctx.vertex_array(p, [(g['vbo'], '2f', 'in_corner'),
                                            (g['inst'], '3f 3f 3f 2f/i', 'in_c', 'in_u', 'in_v', 'in_cell_k')])
            self._vao_prog = p
        fbo = T['main_fbo']
        fbo.use()
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.depth_func = '<='
        ctx.disable(moderngl.CULL_FACE)
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.DST_COLOR, moderngl.ZERO
        fbo.depth_mask = False
        try:
            set_all(p, camera_uniforms(frame))
            bind_tex(p, 'u_decals', g['tex'], 0)
            self.vao.render(moderngl.TRIANGLES, instances=len(rows))
        finally:
            fbo.depth_mask = True
            ctx.disable(moderngl.BLEND)
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA

    def _release(self):
        if self.vao is not None:
            self.vao.release()
        if self._gl is not None:
            self._gl['vbo'].release()
            self._gl['inst'].release()
            self._gl['tc'].release()
        self.vao = self._gl = self._vao_prog = None
