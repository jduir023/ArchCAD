"""Real grass blades (CP).  Plan section 4 row 9.

GPU-instanced 7-vertex curved blade strips.  Per-instance data from
grass_scatter.scatter_grass(ScatterSpec) (deterministic seed).  Wind sway + gusts in
the vertex shader.  LOD: 10 ft chunks, CPU frustum + distance cull per chunk; each
chunk's instances are rank-sorted so drawing a prefix is a density level, and the
vertex shader fades blades out by rank (no popping).  Shading: wrapped diffuse,
back-light translucency, CSM shadow, IBL irradiance, root AO / clump tint.

CardField: the far grass-card ring (Tier.grass_cards).  Camera-facing procedural tuft cards
(grass_card.vert/.frag, no texture asset) scattered at Tier.grass_card_density over
params['card_poly'] (or the lawn), 40 ft chunks.  Cards fade in over 0.75..1.0 x grass_lod_far
while blades shrink out over 0.8..1.0 x grass_lod_far, and fade out by grass_card_far
(dithered alpha test, so no sorting and no double cover).
Not yet: the optional GL 4.3 compute cull.
Input: scene3d.ScatterSpec from Frame.scatter / Scene.scatter or derived from Scene.ground (frame_view.derive_lawn).
"""
from __future__ import annotations

import math

from ._mgl import moderngl
import numpy as np

import logging

from .base import Pass, set_all, camera_uniforms, bind_lighting, bind_veg_mask
from .grass_scatter import scatter_grass, poly_area_ft2, INST_FLOATS, edge_band

# 7-vertex strip: (side, t) pairs root -> tip
BLADE = np.array([(-1, 0.0), (1, 0.0), (-1, 0.3), (1, 0.3), (-1, 0.62), (1, 0.62), (0, 1.0)], 'f4')
GRASS_ROOT = (0.035, 0.06, 0.018)
GRASS_TIP = (0.16, 0.27, 0.06)


LOG = logging.getLogger('denngl_passes.grass')
_BREAKUP_FAILED = []


def _jittered_vp(frame):
    jvp = getattr(frame, 'jittered_view_proj', None)
    if jvp is not None:
        return jvp
    jp = getattr(frame, 'jittered_proj', None)
    if jp is not None:
        return (jp @ frame.view).astype('f4')
    return frame.view_proj


def wind_uniforms(frame):
    """Shared yard wind (QB PROPOSE_TO_CP.md sec. 7).  Reads frame.targets['wind']
    when VegPrePass has published it; otherwise keeps today's dir/strength literals
    and sets u_gust2 to (0, 0) so an unset gust leaves blades and cards unchanged.
    When wind is published, u_gust2 is (gust_cell_in, gust_cells_per_s) with
    fallbacks 900 in / 0.5 cells per s."""
    targets = getattr(frame, 'targets', None) or {}
    w = targets.get('wind') or {}
    if not isinstance(w, dict):
        w = {}
    d = w.get('dir', (0.8, 0.6))
    try:
        wdir = (float(d[0]), float(d[1]))
    except (TypeError, ValueError, IndexError):
        wdir = (0.8, 0.6)
    try:
        wstr = float(w.get('strength', 0.35))
    except (TypeError, ValueError):
        wstr = 0.35
    if w:
        try:
            gust2 = (float(w.get('gust_cell_in', 900.0)), float(w.get('gust_cells_per_s', 0.5)))
        except (TypeError, ValueError):
            gust2 = (900.0, 0.5)
    else:
        gust2 = (0.0, 0.0)
    return {'u_wind_dir': wdir, 'u_wind_strength': wstr, 'u_gust2': gust2}


def veg_breakup(inst, spec, tier):
    """QB grass-breakup hook (qb-rend-veg PROPOSE_TO_CP.md sec. 1): veg_lib.breakup.apply(inst,
    spec) returns a copy with the same shape / dtype / row order, so chunk starts, counts and the
    rank-sorted LOD prefix stay valid.  Skipped when Tier.grass_breakup is False, when QB's module
    is not in the package, or (logged once) when it fails or changes the shape.  Whenever QB's
    breakup does not run, a mown lawn still gets its longer border grass from
    grass_scatter.edge_band (QB's 'tall' channel does that job when it runs)."""
    if not len(inst):
        return inst
    if not getattr(tier, 'grass_breakup', True):
        return edge_band(inst, spec)
    try:
        from .veg_lib import breakup
    except ImportError:
        return edge_band(inst, spec)
    try:
        out = np.asarray(breakup.apply(inst, spec), 'f4')
        if out.shape != inst.shape:
            raise ValueError(f'shape {out.shape} != {inst.shape}')
        return out
    except Exception as exc:
        if not _BREAKUP_FAILED:
            LOG.exception('grass breakup skipped: %s', exc)
        _BREAKUP_FAILED.append(repr(exc))
        return edge_band(inst, spec)


def frustum_planes(vp):
    m = np.asarray(vp, 'f8')
    planes = [m[3] + m[0], m[3] - m[0], m[3] + m[1], m[3] - m[1], m[3] + m[2], m[3] - m[2]]
    return [p / np.linalg.norm(p[:3]) for p in planes]


def aabb_visible(planes, bmin, bmax):
    for p in planes:
        x = bmax[0] if p[0] >= 0 else bmin[0]
        y = bmax[1] if p[1] >= 0 else bmin[1]
        z = bmax[2] if p[2] >= 0 else bmin[2]
        if p[0] * x + p[1] * y + p[2] * z + p[3] < 0:
            return False
    return True


def aabbs_visible(planes, bmin, bmax):
    """Vectorised aabb_visible: bmin / bmax (n, 3) -> bool (n,).  A big plan's lawn has
    thousands of chunks; a Python loop over them cost ~19 ms a frame (task 8.5)."""
    P = np.asarray(planes, 'f8').reshape(-1, 4)
    lo, hi = np.asarray(bmin, 'f8').reshape(-1, 3), np.asarray(bmax, 'f8').reshape(-1, 3)
    ok = np.ones(len(lo), bool)
    for p in P:
        v = np.where(p[:3] >= 0, hi, lo)
        ok &= (v @ p[:3] + p[3]) >= 0
    return ok


def _chunk_arrays(chunks):
    if not chunks:
        z = np.zeros((0, 3))
        return z, z, np.zeros(0, int)
    return (np.array([c['bmin'] for c in chunks], 'f8'), np.array([c['bmax'] for c in chunks], 'f8'),
            np.array([c['n'] for c in chunks], int))


class GrassField:
    def __init__(self, ctx, spec, tier):
        self.ctx = ctx
        # Tier density wins (the LOD budget is per tier); ScatterSpec density scales it (30 = nominal).
        sd = spec.get('density_per_ft2', 0.0) if isinstance(spec, dict) else getattr(spec, 'density_per_ft2', 0.0)
        dens = tier.grass_density_ft2 * ((float(sd) / 30.0) if sd else 1.0)
        poly = spec.get('ground_poly') if isinstance(spec, dict) else getattr(spec, 'ground_poly', ())
        cap = tier.grass_max_instances * 2.0            # memory cap; the per-frame budget is grass_max_instances
        est = dens * poly_area_ft2(poly or ())
        if est > cap:
            dens *= cap / est
        inst, chunks = scatter_grass(spec, density_override=dens)
        inst = veg_breakup(inst, spec, tier)
        self.count = len(inst)
        self.blade = ctx.buffer(BLADE.tobytes())
        self.chunks = []
        for pmin, pmax, start, n in chunks:
            # plan (x, y, z) box -> Quick-frame box (x, z, -y); top from the final heights
            # (breakup / edge_band may have grown the border blades)
            top = pmin[2] + float(inst[start:start + n, 4].max()) * 1.05 if n else pmax[2]
            _za, _zb = sorted((__import__('quick_frame').world_z(pmin[1]), __import__('quick_frame').world_z(pmax[1])))
            bmin = (pmin[0], pmin[2], _za)
            bmax = (pmax[0], max(pmax[2], top), _zb)
            buf = ctx.buffer(np.ascontiguousarray(inst[start:start + n]).tobytes())
            self.chunks.append({'bmin': bmin, 'bmax': bmax, 'n': n, 'buf': buf})
        self._vaos = {}
        self.drawn = 0
        self.tier = tier

    def _vao(self, prog, i):
        k = (id(prog), i)
        v = self._vaos.get(k)
        if v is None:
            c = self.chunks[i]
            v = self.ctx.vertex_array(prog, [(self.blade, '2f', 'in_blade'),
                                            (c['buf'], '3f 4f 4f/i', 'in_ipos', 'in_iparam', 'in_itint')])
            self._vaos[k] = v
        return v

    def visible_order(self, planes, cam, lod_far):
        """[(dmin, i)] of the chunks in the frustum and inside the blade LOD distance, nearest
        first.  Blades are zero past lod_far in the shader, so farther chunks are skipped
        (the draw count no longer grows with the lawn).  Vectorised over all chunks."""
        if getattr(self, '_arr', None) is None or len(self._arr[2]) != len(self.chunks):
            self._arr = _chunk_arrays(self.chunks)
        lo, hi, n = self._arr
        if not len(n):
            return []
        centre = (lo + hi) * 0.5
        half = float(np.max(np.hypot(hi[:, 0] - lo[:, 0], hi[:, 2] - lo[:, 2]))) * 0.5
        dmin = np.maximum(0.0, np.linalg.norm(centre - np.asarray(cam, 'f8'), axis=1) - half)
        ok = (dmin <= float(lod_far)) & (n > 0)
        idx = np.nonzero(ok)[0]
        if len(idx):
            idx = idx[aabbs_visible(planes, lo[idx], hi[idx])]
        idx = idx[np.argsort(dmin[idx], kind='stable')]
        return [(float(dmin[i]), int(i)) for i in idx]

    def density_at(self, d):
        t = self.tier
        k = min(max((d - t.grass_lod_near) / max(t.grass_lod_far - t.grass_lod_near, 1.0), 0.0), 1.0)
        return 1.0 + (t.grass_lod_min_density - 1.0) * (k * k * (3 - 2 * k))

    def draw(self, prog, frame, view_proj=None, shadow=False, max_instances=None):
        t = frame.tier
        vp = view_proj if view_proj is not None else frame.view_proj
        planes = frustum_planes(vp)
        cam = np.asarray(frame.cam_pos, 'f8')
        set_all(prog, {
            'u_view_proj': vp if shadow else _jittered_vp(frame),
            'u_cur_view_proj': frame.view_proj, 'u_prev_view_proj': frame.prev_view_proj if frame.prev_view_proj is not None else frame.view_proj,
            'u_cam_pos': tuple(float(x) for x in cam), 'u_time': float(frame.time),
            'u_prev_time': float(frame.time - frame.dt), **wind_uniforms(frame),
            'u_wind_gust_scale': 90.0, 'u_lod_dist': (t.grass_lod_near, t.grass_lod_far),
            'u_lod_min_density': t.grass_lod_min_density, 'u_lod_fade': 0.06,
        })
        budget = t.grass_max_instances if max_instances is None else min(t.grass_max_instances, int(max_instances))
        drawn = 0
        order = self.visible_order(planes, cam, t.grass_lod_far)
        for dmin, i in order:
            c = self.chunks[i]
            n = min(c['n'], int(math.ceil(c['n'] * min(1.0, self.density_at(dmin) + 0.06))))
            if drawn + n > budget:
                n = max(0, budget - drawn)
            if n <= 0:
                break
            self._vao(prog, i).render(moderngl.TRIANGLE_STRIP, vertices=7, instances=n)
            drawn += n
        if not shadow:
            self.drawn = drawn
        return drawn

    def release(self):
        for v in self._vaos.values():
            v.release()
        for c in self.chunks:
            c['buf'].release()
        self.blade.release()


CARD = np.array([(-1, 0.0), (1, 0.0), (-1, 1.0), (1, 1.0)], 'f4')
CARD_CHUNK_IN = 480.0      # 40 ft
OUTSIDE_FADE = (4 * 12.0, 10 * 12.0)   # card fade-in outside the blade lawn (inches)
CARD_SIZE_IN = (9.0, 3.6)              # tuft card (width, height) for a ~3 in mown blade (task 6.1)


class CardField(GrassField):
    """Grass-card ring past the blade LOD distance (see module doc)."""

    def __init__(self, ctx, spec, tier):
        self.ctx = ctx
        self.tier = tier
        params = (spec.get('params') if isinstance(spec, dict) else getattr(spec, 'params', None)) or {}
        poly = params.get('card_poly') or (spec.get('ground_poly') if isinstance(spec, dict) else getattr(spec, 'ground_poly', ()))
        inst, chunks = scatter_grass(spec, density_override=tier.grass_card_density, poly=poly, chunk_in=CARD_CHUNK_IN)
        inst = veg_breakup(inst, spec, tier)
        # alpha channel = 1 where blades grow (cards wait for the blade LOD ring), 0 outside the
        # blade lawn (cards start near the camera there, so the lawn edge is never bare)
        from .grass_scatter import points_in_poly
        lawn = (spec.get('ground_poly') if isinstance(spec, dict) else getattr(spec, 'ground_poly', ())) or ()
        if len(inst):
            inst[:, 10] = points_in_poly(inst[:, 0].astype('f8'), inst[:, 1].astype('f8'), lawn).astype('f4') if len(lawn) >= 3 else 0.0
        self.count = len(inst)
        self.blade = ctx.buffer(CARD.tobytes())
        self.chunks = []
        for pmin, pmax, start, n in chunks:
            _za, _zb = sorted((__import__('quick_frame').world_z(pmin[1]), __import__('quick_frame').world_z(pmax[1])))
            bmin = (pmin[0] - 12.0, pmin[2], _za - 12.0)
            bmax = (pmax[0] + 12.0, pmax[2] + 12.0, _zb + 12.0)
            buf = ctx.buffer(np.ascontiguousarray(inst[start:start + n]).tobytes())
            self.chunks.append({'bmin': bmin, 'bmax': bmax, 'n': n, 'buf': buf})
        self._vaos = {}
        self.drawn = 0

    def _vao(self, prog, i):
        k = (id(prog), i)
        v = self._vaos.get(k)
        if v is None:
            c = self.chunks[i]
            v = self.ctx.vertex_array(prog, [(self.blade, '2f', 'in_corner'),
                                            (c['buf'], '3f 4f 4f/i', 'in_ipos', 'in_iparam', 'in_itint')])
            self._vaos[k] = v
        return v

    def ring_chunks(self, planes, cam, r3):
        """Indices of the card chunks to draw: reach the ring (nearest point <= r3), not wholly
        inside the outside-fade radius, in the frustum.  Vectorised (task 8.5)."""
        if getattr(self, '_arr', None) is None or len(self._arr[2]) != len(self.chunks):
            self._arr = _chunk_arrays(self.chunks)
        lo, hi, n = self._arr
        if not len(n):
            return []
        cam = np.asarray(cam, 'f8')
        dmin = np.linalg.norm(np.clip(cam, lo, hi) - cam, axis=1)
        far = np.linalg.norm(np.maximum(np.abs(lo - cam), np.abs(hi - cam)), axis=1)
        idx = np.nonzero((far >= OUTSIDE_FADE[0]) & (dmin <= r3))[0]
        if len(idx):
            idx = idx[aabbs_visible(planes, lo[idx], hi[idx])]
        return [int(i) for i in idx]

    def ring(self):
        t = self.tier
        return (0.75 * t.grass_lod_far, t.grass_lod_far, 0.45 * t.grass_card_far, t.grass_card_far)

    def draw(self, prog, frame, view_proj=None, shadow=False):
        vp = view_proj if view_proj is not None else frame.view_proj
        planes = frustum_planes(vp)
        cam = np.asarray(frame.cam_pos, 'f8')
        r0, r1, r2, r3 = self.ring()
        set_all(prog, {
            'u_view_proj': _jittered_vp(frame),
            'u_cur_view_proj': frame.view_proj,
            'u_prev_view_proj': frame.prev_view_proj if frame.prev_view_proj is not None else frame.view_proj,
            'u_cam_pos': tuple(float(x) for x in cam), 'u_time': float(frame.time),
            **wind_uniforms(frame), 'u_ring': (r0, r1, r2, r3),
            'u_card_size': CARD_SIZE_IN, 'u_outside_fade': OUTSIDE_FADE,
        })
        drawn = 0
        for i in self.ring_chunks(planes, cam, r3):
            c = self.chunks[i]
            self._vao(prog, i).render(moderngl.TRIANGLE_STRIP, vertices=4, instances=c['n'])
            drawn += c['n']
        self.drawn = drawn
        return drawn


class GrassPass(Pass):
    name = 'grass'
    budget_ms = 2.5

    def _run(self, frame):
        g = frame.grass
        if g is None or not frame.tier.grass_blades:
            return
        ctx = self.ctx
        fbo = frame.targets['main_fbo']
        fbo.use()
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.depth_func = '<='
        ctx.disable(moderngl.CULL_FACE)
        p = self.prog('grass', frame)
        set_all(p, camera_uniforms(frame))
        bind_lighting(p, frame, first_unit=8)
        wet = float((getattr(frame, 'look', None) or {}).get('wet', 0.0) or 0.0)   # r6: wet blades
        from .look import ground_fill                      # r8: dusk sky fill on the blades
        gfill = ground_fill(getattr(frame, 'night_k', 0.0), getattr(frame, 'look', None))
        set_all(p, {'u_grass_root': GRASS_ROOT, 'u_grass_tip': GRASS_TIP, 'u_translucency': 0.6, 'u_wet': wet,
                    'u_ground_fill': gfill})
        g.draw(p, frame)
        frame.targets['grass_drawn'] = g.drawn
        cf = getattr(frame, 'cards', None)
        if cf is not None and frame.tier.grass_cards:
            pc = self.prog('grass_card', frame)
            set_all(pc, camera_uniforms(frame))
            vu = bind_lighting(pc, frame, first_unit=8)
            bind_veg_mask(pc, frame, vu)
            set_all(pc, {'u_grass_root': GRASS_ROOT, 'u_grass_tip': GRASS_TIP, 'u_translucency': 0.6, 'u_wet': wet,
                         'u_ground_fill': gfill})
            cf.draw(pc, frame)
            frame.targets['cards_drawn'] = cf.drawn
        ctx.disable(moderngl.DEPTH_TEST)
