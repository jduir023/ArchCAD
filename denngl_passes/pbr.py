"""Opaque PBR (CP).  Plan section 4 rows 1-2, 8.

DepthNormalPrepass: depth + view normals (feeds SSAO; the opaque pass reuses the depth, LEQUAL).
OpaquePBRPass: Cook-Torrance GGX metal/rough with CC0 texture sets (pbr_materials), CSM sun,
               split-sum IBL, SSAO, fog.  MRT: hdr, normal+rough, velocity, spec weight.
               Ultra: 4x MSAA scene targets (resolved by ResolvePass after grass + sky).
ResolvePass:   MSAA resolve of every MRT attachment (no-op when MSAA is off).

Draw list: FrameView.opaque, built by frame_view.adapt() from GpuHandle.scene (denngl_scene.GpuScene)
batches + ground quad; materials via pbr_materials.resolve().
"""
from __future__ import annotations

from ._mgl import moderngl
import numpy as np

from .base import (Pass, mesh_vao, set_all, camera_uniforms, bind_lighting, bind_tex, MaterialBinder, release_vaos,
                   bind_veg_mask)
from .textures import TextureCache
from .frame_view import has_uniform, set_uniform

DIRT_TILE_IN = 54.0        # world inches per repeat of the Ground037 dirt albedo on the worn strip


def mow_uniform(lawn):
    """u_mow for the ground: (stripe width in, +/- brightness) from the lawn ScatterSpec params
    'mow_stripe_in' / 'mow_stripe_amp' (frame_view.LAWN_MOW_STRIPE); (1, 0) = no stripes."""
    params = (lawn.get('params') if isinstance(lawn, dict) else getattr(lawn, 'params', None)) if lawn is not None else None
    if not isinstance(params, dict):
        return (1.0, 0.0)
    w = float(params.get('mow_stripe_in', 0.0) or 0.0)
    a = float(params.get('mow_stripe_amp', 0.0) or 0.0)
    return (w, a) if w > 0.0 and a > 0.0 else (1.0, 0.0)


class DepthNormalPrepass(Pass):
    name = 'prepass'
    budget_ms = 0.8

    def __init__(self):
        super().__init__()
        self.depth = self.normal = self.fbo = None
        self._vaos = {}

    def resize(self, w, h):
        super().resize(w, h)
        for o in (self.fbo, self.depth, self.normal):
            if o is not None:
                o.release()
        self.depth = self.ctx.depth_texture((w, h))
        self.depth.compare_func = ''
        self.depth.filter = (moderngl.NEAREST, moderngl.NEAREST)
        self.depth.repeat_x = self.depth.repeat_y = False
        self.normal = self.ctx.texture((w, h), 4, dtype='f1')
        self.normal.repeat_x = self.normal.repeat_y = False
        self.fbo = self.ctx.framebuffer([self.normal], self.depth)

    def _run(self, frame):
        ctx = self.ctx
        self.fbo.use()
        self.fbo.clear(0.5, 0.5, 1.0, 0.0, depth=1.0)
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.depth_func = '<'
        p = self.prog('depth_normal', frame)
        set_all(p, camera_uniforms(frame))
        for it in frame.opaque:
            set_all(p, {'u_model': it.model})
            mesh_vao(ctx, p, it.vbo, it.ibo, self._vaos).render(moderngl.TRIANGLES)
        ctx.disable(moderngl.DEPTH_TEST)
        frame.targets.update(depth=self.depth, vnormal=self.normal)

    def _release(self):
        release_vaos(self._vaos)
        for o in (self.fbo, self.depth, self.normal):
            if o is not None:
                o.release()


class OpaquePBRPass(Pass):
    name = 'opaque'
    budget_ms = 4.0

    def __init__(self):
        super().__init__()
        self.tex = None
        self.binder = None
        self._vaos = {}
        self._mats = {}
        self._dirt_spec = {'key': 'dirt', 'base': '#ffffff', 'roughness': 0.95}
        self._dirt = None          # (lawn spec, mask texture, plan rect) for the ground's worn-dirt strip
        self._alloc_key = None
        self.ss = {}
        self.ms = {}

    def setup(self, gpu):
        super().setup(gpu)
        self.tex = TextureCache(self.ctx)
        self.binder = MaterialBinder(self.res, self.tex)

    def resize(self, w, h):
        super().resize(w, h)
        self._alloc_key = None

    def _alloc(self, frame):
        w, h = self.size
        samples = frame.tier.msaa if frame.tier.msaa > 1 else 0
        key = (w, h, samples)
        if key == self._alloc_key:
            return
        for d in (self.ss, self.ms):
            for o in d.values():
                if hasattr(o, 'release'):
                    o.release()
        ctx = self.ctx
        mk = lambda c, dt: ctx.texture((w, h), c, dtype=dt)
        self.ss = {'hdr': mk(4, 'f2'), 'normal_rough': mk(4, 'f2'), 'velocity': mk(2, 'f2'), 'specw': mk(4, 'f2')}
        for t in self.ss.values():
            t.repeat_x = t.repeat_y = False
        self.ms = {}
        if samples:
            rb = lambda c, dt: ctx.renderbuffer((w, h), c, samples=samples, dtype=dt)
            self.ms = {'hdr': rb(4, 'f2'), 'normal_rough': rb(4, 'f2'), 'velocity': rb(2, 'f2'),
                       'specw': rb(4, 'f2'), 'depth': ctx.depth_renderbuffer((w, h), samples=samples)}
            self.ms['fbo'] = ctx.framebuffer([self.ms[k] for k in ('hdr', 'normal_rough', 'velocity', 'specw')],
                                             self.ms['depth'])
            self.ms['sky_fbo'] = ctx.framebuffer([self.ms['hdr']], self.ms['depth'])
            for k in ('hdr', 'normal_rough', 'velocity', 'specw'):
                self.ms['src_' + k] = ctx.framebuffer([self.ms[k]])
                self.ss['dst_' + k] = ctx.framebuffer([self.ss[k]])
            # hdr + MSAA depth: resolve() blits both, so T['depth'] gets grass / veg (Ultra)
            self.ms['src_hdr_depth'] = ctx.framebuffer([self.ms['hdr']], self.ms['depth'])
        self._alloc_key = key
        self._depth_for = None
        if getattr(self, '_resolve_depth', None) is not None:
            self._resolve_depth[1].release()
        self._resolve_depth = None     # (depth texture, dst fbo [ss hdr] + depth) for the MSAA depth resolve

    def material(self, spec_or_dict, tier):
        from pbr_materials import resolve
        if isinstance(spec_or_dict, dict) and 'uv_scale' in spec_or_dict:
            return spec_or_dict
        # Keyed by id() for speed, but the entry keeps the spec and is checked by identity: a
        # rebuilt scene's MaterialSpec can land on a freed spec's id(), and the stale entry gave
        # the polebarn ground / walls the previous scene's materials (CQ 4:23 PM 'red-brown dirt').
        k = (id(spec_or_dict), tier.texture_res)
        e = self._mats.get(k)
        if e is not None and e[0] is spec_or_dict:
            return e[1]
        if len(self._mats) > 4096:
            self._mats.clear()
        m = resolve(spec_or_dict, tier.texture_res)
        self._mats[k] = (spec_or_dict, m)
        return m

    def _run(self, frame):
        ctx = self.ctx
        self._alloc(frame)
        depth = frame.targets['depth']
        self._frame_depth = depth
        if self.ms:
            fbo = self.ms['fbo']
            sky_fbo = self.ms['sky_fbo']
        else:
            if self._depth_for is not depth:
                for k in ('fbo', 'sky_fbo'):
                    if self.ss.get(k) is not None:
                        self.ss[k].release()
                self.ss['fbo'] = ctx.framebuffer([self.ss[k] for k in ('hdr', 'normal_rough', 'velocity', 'specw')], depth)
                self.ss['sky_fbo'] = ctx.framebuffer([self.ss['hdr']], depth)
                self._depth_for = depth
            fbo, sky_fbo = self.ss['fbo'], self.ss['sky_fbo']
        fbo.use()
        if self.ms:
            fbo.clear(0, 0, 0, 0, depth=1.0)
            ctx.depth_func = '<'
        else:
            # clear colour only; keep the prepass depth
            fbo.depth_mask = False
            fbo.clear(0.0, 0.0, 0.0, 0.0)
            fbo.depth_mask = True
            ctx.depth_func = '<='
        ctx.enable(moderngl.DEPTH_TEST)
        self.draw_items(frame, frame.opaque, 'pbr')
        ctx.disable(moderngl.DEPTH_TEST)
        # next frame's SSGI (SSAOPass runs before this pass) bounces this HDR target, which
        # by then holds the finished frame (grass, sky, SSR, MSAA resolve)
        self.res.cp_prev_hdr = self.ss['hdr']
        frame.targets.update(main_fbo=fbo, sky_fbo=sky_fbo, hdr=self.ss['hdr'], normal_rough=self.ss['normal_rough'],
                             velocity=self.ss['velocity'], specw=self.ss['specw'], resolve=self.resolve)

    def draw_items(self, frame, items, prog_key, extra_uniforms=None):
        ctx = self.ctx
        p = self.prog(prog_key, frame)
        set_all(p, camera_uniforms(frame))
        if extra_uniforms:
            set_all(p, extra_uniforms)
        unit = bind_lighting(p, frame, first_unit=8)
        ao = frame.targets.get('ao') or self.res.white_tex()
        bind_tex(p, 'u_ssao', ao, unit)
        veg_unit = unit + 1
        gi = frame.targets.get('ssgi')
        if has_uniform(p, 'u_ssgi'):
            bind_tex(p, 'u_ssgi', gi if gi is not None else self.res.white_tex(), unit + 2)
            set_all(p, {'u_ssgi_gain': float(frame.targets.get('ssgi_gain', 1.0)) if gi is not None else 0.0})
        dirt = self.dirt_binding(frame) if has_uniform(p, 'u_dirt_on') else None
        gy = next((float(it.bmin[1]) for it in items if tuple(getattr(it, 'ground_fade', (0, 0, 0, 0)))[3] > 0.5), 0.0)
        wet = float((getattr(frame, 'look', None) or {}).get('wet', 0.0) or 0.0)
        frame.targets['wet'] = wet            # task 9.4: published for plug-ins (QB's hardscape / props)
        set_all(p, {'u_wet': wet})
        if wet > 0.0:                         # r6: puddles mirror the sky
            from .look import puddle_uniforms
            set_all(p, puddle_uniforms(getattr(frame, 'look', None)))
        if has_uniform(p, 'u_facade_fill'):   # r7: dusk facade-only sky fill (0 in daylight)
            from .look import facade_fill
            set_all(p, {'u_facade_fill': facade_fill(getattr(frame, 'night_k', 0.0), getattr(frame, 'look', None))})
        if has_uniform(p, 'u_facade_away'):   # r10: less dusk facade fill on walls facing away from the sun
            from .look import facade_away
            set_all(p, {'u_facade_away': facade_away(getattr(frame, 'night_k', 0.0), getattr(frame, 'look', None))})
        if has_uniform(p, 'u_ground_fill'):   # r8: dusk ground / lawn sky fill (0 in daylight)
            from .look import ground_fill
            set_all(p, {'u_ground_fill': ground_fill(getattr(frame, 'night_k', 0.0), getattr(frame, 'look', None))})
        if has_uniform(p, 'u_wall_neutral'):  # r9: daylight walls keep their own colour (0 at dusk)
            from .look import wall_neutral
            set_all(p, {'u_wall_neutral': wall_neutral(getattr(frame, 'night_k', 0.0), getattr(frame, 'look', None))})
        if has_uniform(p, 'u_pl_count'):      # task 9.3: porch / wall lights (0 in daylight)
            pu = getattr(frame, 'pl_uniforms', None)
            if pu is None:
                from .look import practical_uniforms
                pu = practical_uniforms(getattr(frame, 'plights', None) or [],
                                        float(getattr(frame, 'lights_k', 0.0) or 0.0))
            set_all(p, pu)
        set_all(p, {'u_ground_y': gy})
        lawn_spec = getattr(frame, 'lawn', None)
        lawn = lawn_spec is not None
        mow = mow_uniform(lawn_spec)
        ground_set = True                     # u_lawn_on / u_dirt_on may be left on from the last frame
        self.binder.begin()                   # task 8.1: same material as the last item -> no re-bind
        try:
            self._draw_loop(frame, items, p, lawn, mow, dirt, veg_unit, ground_set)
        finally:
            self.binder.end()
        return p

    def _draw_loop(self, frame, items, p, lawn, mow, dirt, veg_unit, ground_set):
        ctx = self.ctx
        tier = frame.tier
        u_model = p['u_model'] if has_uniform(p, 'u_model') else None
        u_gf = p['u_ground_fade'] if has_uniform(p, 'u_ground_fade') else None
        last_gf = None
        for it in items:
            m = self.material(it.material, tier)
            self.binder.bind(p, m, tier)
            gf = tuple(getattr(it, 'ground_fade', (0.0, 0.0, 0.0, 0.0)))
            if u_model is not None:
                set_uniform(p, 'u_model', it.model)
            if u_gf is not None and gf != last_gf:
                u_gf.value = gf
                last_gf = gf
            if gf[3] > 0.5:
                set_all(p, {'u_lawn_on': 1.0 if lawn else 0.0, 'u_dirt_on': 0.0, 'u_mow': mow})
                bind_veg_mask(p, frame, veg_unit)
                if dirt is not None:
                    dirt[0].use(location=6)
                    dirt[1].use(location=7)
                    set_all(p, {'u_dirt_mask': 6, 'u_dirt_albedo': 7, 'u_dirt_rect': dirt[2],
                                'u_dirt_uv': dirt[3], 'u_dirt_on': 1.0})
                ground_set = True
            elif ground_set:
                set_all(p, {'u_lawn_on': 0.0, 'u_dirt_on': 0.0, 'u_veg_mask_on': 0.0})
                ground_set = False
            mesh_vao(ctx, p, it.vbo, it.ibo, self._vaos).render(moderngl.TRIANGLES)

    def dirt_binding(self, frame):
        """(mask tex, dirt albedo tex, u_dirt_rect, u_dirt_uv) for frame.lawn, or None.

        The mask is grass_scatter.lawn_dirt_mask (R8, linear, clamped), rebuilt only when the lawn
        spec object changes.  u_dirt_rect = (plan x0, plan y0, 1/width, 1/height); the shader maps
        world (x, z) -> plan (x, -z).  The dirt albedo is the Ground037 'dirt' set (CC0)."""
        lawn = getattr(frame, 'lawn', None)
        if lawn is None:
            return None
        d = self._dirt
        if d is None or d[0] is not lawn:
            from .grass_scatter import lawn_dirt_mask
            if d is not None and d[1] is not None:
                d[1].release()
            mr = lawn_dirt_mask(lawn)
            tex, rect = None, None
            if mr is not None:
                mask, (x0, y0, x1, y1) = mr
                tex = self.ctx.texture((mask.shape[1], mask.shape[0]), 1,
                                       (np.clip(mask, 0, 1) * 255 + 0.5).astype('u1').tobytes())
                tex.repeat_x = tex.repeat_y = False
                tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
                rect = (x0, y0, 1.0 / max(x1 - x0, 1e-6), 1.0 / max(y1 - y0, 1e-6))
            d = self._dirt = (lawn, tex, rect)
        if d[1] is None:
            return None
        dm = self.material(self._dirt_spec, frame.tier)
        path = dm.get('maps', {}).get('albedo')
        alb = self.tex.get(path, min(frame.tier.texture_res, dm.get('max_size', 2048))) if path else self.res.white_tex()
        return d[1], alb, d[2], (1.0 / DIRT_TILE_IN, 1.0 / DIRT_TILE_IN)

    def resolve(self):
        """MSAA (Ultra): resolve the MRT set, and the MSAA depth into T['depth'] (the prepass
        depth texture, unused by then).  ResolvePass runs after GrassPass and the 'veg' plug-in
        slot, so the resolved depth holds the scene, grass, plants and props for SSR, glass,
        edges and QB's atmos_fog.  Single-sample tiers draw grass / veg straight into T['depth'].
        moderngl's copy_framebuffer blits depth only alongside a colour attachment, hence the
        hdr + depth pair."""
        if not self.ms:
            return
        depth = getattr(self, '_frame_depth', None)
        for k in ('normal_rough', 'velocity', 'specw'):
            self.ctx.copy_framebuffer(self.ss['dst_' + k], self.ms['src_' + k])
        if depth is None:
            self.ctx.copy_framebuffer(self.ss['dst_hdr'], self.ms['src_hdr'])
            return
        rd = self._resolve_depth
        if rd is None or rd[0] is not depth:
            if rd is not None:
                rd[1].release()
            rd = self._resolve_depth = (depth, self.ctx.framebuffer([self.ss['hdr']], depth))
        self.ctx.copy_framebuffer(rd[1], self.ms['src_hdr_depth'])

    def _release(self):
        release_vaos(self._vaos)
        res = getattr(self, 'res', None)
        if res is not None and getattr(res, 'cp_prev_hdr', None) is self.ss.get('hdr'):
            res.cp_prev_hdr = None
        if getattr(self, '_resolve_depth', None) is not None:
            self._resolve_depth[1].release()
            self._resolve_depth = None
        for d in (self.ss, self.ms):
            for o in d.values():
                if hasattr(o, 'release'):
                    o.release()
        if self.tex:
            self.tex.release()
        if self._dirt is not None and self._dirt[1] is not None:
            self._dirt[1].release()
        self._dirt = None


class ResolvePass(Pass):
    name = 'resolve'
    budget_ms = 0.2

    def _run(self, frame):
        r = frame.targets.get('resolve')
        if r:
            r()
        # T['depth'] now holds everything drawn so far (scene, grass, 'veg' slot) on every tier
        if frame.targets.get('depth') is not None:
            frame.targets['depth_full'] = frame.targets['depth']
