"""Vegetation plug-in pass (QB, qb-rend-veg): instanced shade trees, palms and shrubs.

Slot 'veg' (CP's plugins.py): runs right after GrassPass on targets['main_fbo'], writing
all four MRT outputs like pbr.frag.  Plants come from veg_lib.scatter.place(site, knobs):
deterministic from the house footprint, runtime only (never stored in the Scene, the
document or a file).

LOD per plant (veg_lib.scatter.lod_split): procedural mesh near, CPU-baked impostor card
far, dithered cross-fade over a 15% band (no pop), culled past veg_cull_ft.  Draws per
frame: one instanced draw per mesh family in view (<= veg_lib.meshes.N_MESHES = 7; 10 species
share them, QB-15x7) + one card draw (far plants and the treeline, one impostor atlas) = at
most 8 draw calls, and <= 7 depth draws per shadow cascade; instance tables are a few hundred rows (CPU numpy).

VegPrePass (slot 'pre_opaque') publishes targets['veg_mask'] (grass breakup mask from the
lawn spec, the same Site CP's GrassField hook uses) before the ground and grass draw, and
registers `shadow_casters()` in targets['shadow_casters_extra'] for CP's CSM.
Budget (design, High 720p RTX 5060): 0.6 ms.  GPU timing pending.
"""
from __future__ import annotations

import numpy as np

from ._mgl import moderngl
from .base import Pass, set_all, bind_tex, camera_uniforms, bind_lighting
from .veg_lib.common import (veg_tier, site_for_gpu, frustum_planes, spheres_visible, plan_to_world,
                             world_to_plan, asset_path, BUDGET_MS_HIGH)
from .veg_lib import meshes as vm
from .veg_lib.scatter import (place, lod_split, bounds_radius, INST_FLOATS, TREELINE_SPECIES_FLAG, SPECIES_COL,
                              BASE_FLOATS, LEAN_COL, full)
from .veg_lib.lot import anchors
from .veg_lib import toggles
from .veg_lib.stage import stage_key, stage_shows_yard

# QB-15x16 draw row (4 vec4 per instance, veg_wind.glsl): i0 = (x, y, z, yaw), i1 = (scale, tint),
# i2 = (class, seed, species, LOD fade), i3 = (lean x, lean y, width mul, height mul).  The age
# column stays on the CPU (it is already in scale / proportions / tint).
DRAW_FLOATS = 16
I3 = 12


def draw_rows(inst, fade=None):
    """Instance rows -> (n, DRAW_FLOATS) GPU rows (fade None = 1, the shadow casters)."""
    inst = full(inst)
    rows = np.empty((len(inst), DRAW_FLOATS), 'f4')
    rows[:, :BASE_FLOATS] = inst[:, :BASE_FLOATS]
    rows[:, BASE_FLOATS] = 1.0 if fade is None else fade
    rows[:, I3:] = inst[:, LEAN_COL:LEAN_COL + 4]
    return rows
WIND_DIR = (0.8, 0.6)       # same plan wind as CP's grass
WIND_STRENGTH = 0.35
GUST = (900.0, 0.5)         # gust cell (inches), travel (cells / s): ~37 ft/s gust fronts
NSP = 16                    # u_sp_wind slots (veg_wind.glsl VEG_NSP)
# QB-15x5 per species: (tip sway in, flutter in, sway rate rad/s, frond wave rate).  Tip sway at
# full gust stays under 8% of the plant height (palms ~5%, shade tree 3%); flutter is a few inches (leaves) at most.
SP_WIND = {vm.TREE: (10.0, 1.2, 0.9, 0.0), vm.PALM: (16.0, 2.2, 1.1, 1.2), vm.SHRUB: (2.5, 0.6, 1.6, 0.0),
           vm.SABAL: (13.0, 2.0, 1.0, 1.4), vm.LIVE_OAK: (8.0, 1.0, 0.7, 0.0),      # oak: heavy limbs, moss flutters
           vm.CREPE: (6.0, 1.2, 1.1, 0.0), vm.HIBISCUS: (2.6, 0.8, 1.5, 0.0),
           vm.COONTIE: (1.2, 0.8, 1.8, 1.6), vm.FIREBUSH: (2.5, 0.7, 1.6, 0.0),
           vm.HAWTHORN: (1.8, 0.4, 1.7, 0.0)}                                  # stiff leathery leaves
# QB-15x6 leaf transmission per species (veg_leaf.glsl u_sp_leaf.x): thin broad leaves glow
# most, leathery / waxy ones least.  (bloom density, bloom size) come with the species (x7).
# (translucency, bloom density 0..1, bloom cells across a leaf card, impostor cell = mesh family)
SP_LEAF = {vm.TREE: (0.5, 0.0, 0.0), vm.PALM: (0.6, 0.0, 0.0), vm.SHRUB: (0.4, 0.0, 0.0),
           vm.SABAL: (0.45, 0.0, 0.0), vm.LIVE_OAK: (0.35, 0.0, 0.0), vm.CREPE: (0.55, 0.30, 9.0),
           vm.HIBISCUS: (0.6, 0.10, 5.0), vm.COONTIE: (0.3, 0.0, 0.0), vm.FIREBUSH: (0.5, 0.22, 11.0),
           vm.HAWTHORN: (0.3, 0.18, 12.0)}
# bloom colour (sRGB): crepe myrtle pink, hibiscus red, firebush red-orange, Indian hawthorn
# pale pink-white.  Converted to linear for u_sp_bloom.
SP_BLOOM = {vm.CREPE: (0.86, 0.42, 0.62), vm.HIBISCUS: (0.85, 0.12, 0.15), vm.FIREBUSH: (0.90, 0.30, 0.10),
            vm.HAWTHORN: (0.95, 0.86, 0.88)}
BLOOM_MAX = 0.35            # bloom density cap (tests)
SWAY_FRAC_MAX = 0.08        # tip sway / nominal height, every species (tests)
FLUTTER_MAX_IN = 3.0


def sp_wind_array():
    """(NSP, 4) float32 u_sp_wind table; unused slots = shrub-like."""
    a = np.tile(np.asarray(SP_WIND[vm.SHRUB], 'f4'), (NSP, 1))
    for sp, v in SP_WIND.items():
        a[sp] = v
    return a


def sp_leaf_array():
    a = np.zeros((NSP, 4), 'f4')
    a[:, 0] = SP_LEAF[vm.SHRUB][0]
    a[:, 3] = vm.M_DOME
    for sp, v in SP_LEAF.items():
        a[sp, :3] = v
        a[sp, 3] = vm.MESH_OF[sp]
    return a


def sp_bloom_array():
    a = np.zeros((NSP, 3), 'f4')
    for sp, c in SP_BLOOM.items():
        c = np.asarray(c, 'f8')
        a[sp] = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return a


MESH_OF_ARR = np.array([vm.MESH_OF.get(s, vm.M_DOME) for s in range(NSP)], 'i4')


def family_col(inst):
    """Mesh family per instance row (from the species column)."""
    return MESH_OF_ARR[np.clip(inst[:, SPECIES_COL].astype(int), 0, NSP - 1)]


def trans_haze(sky) -> float:
    """Transmission scale for CP's sky turbidity (atmos_fog.haze_scale, 1.0 at 2.6): thick
    haze turns more of the sun into diffuse sky light, so back-lit leaves glow less."""
    from .atmos_fog import haze_scale
    return float(min(max(1.15 - 0.15 * haze_scale(sky), 0.6), 1.0))


def transmission(n_dot_l, v_dot_l, thick, haze=1.0):
    """Python mirror of veg_leaf.glsl veg_transmission (n_dot_l = dot(N, L), v_dot_l = dot(V, L))."""
    back = min(max(-0.6 * n_dot_l + 0.4, 0.0), 1.0)
    lobe = 0.35 + 0.65 * max(-v_dot_l, 0.0) ** 4
    return back * lobe * thick * haze


def wind_state():
    """The yard wind QB's plants use, published as frame.targets['wind'] so CP's grass can
    sway with the same gusts (PROPOSE_TO_CP.md sec. 7)."""
    return {'dir': WIND_DIR, 'strength': WIND_STRENGTH, 'gust_cell_in': GUST[0], 'gust_cells_per_s': GUST[1]}


BARK_TINT = {vm.M_TREE: (0.95, 0.9, 0.85), vm.M_PALM: (0.95, 0.92, 0.88), vm.M_DOME: (0.8, 0.7, 0.6),
             vm.M_SABAL: (0.85, 0.80, 0.72), vm.M_OAK: (0.62, 0.58, 0.54),      # live oak: dark furrowed
             vm.M_CREPE: (1.25, 0.95, 0.72), vm.M_COONTIE: (0.8, 0.7, 0.6)}      # crepe: smooth cinnamon
ALPHA_CUT = 0.5


def bark_tint_array():
    """(8, 3) float32 u_bark_tints, per mesh family."""
    a = np.ones((8, 3), 'f4')
    for m, c in BARK_TINT.items():
        a[m] = c
    return a


_STATIC: dict = {}


def static_tables():
    """QB-15x13: the constant uniform tables, built once per process (were rebuilt every frame)."""
    if not _STATIC:
        ext = np.zeros((8, 2), 'f4')                       # u_card_ext[8] (N_MESHES used)
        ext[:vm.N_MESHES] = [vm.impostor_extent(m) for m in range(vm.N_MESHES)]
        uv = np.zeros((8, 4), 'f4')                        # u_card_uv[8]: aspect-fit cells (QB-15x10)
        uv[:vm.N_MESHES] = [vm.impostor_uv(m) for m in range(vm.N_MESHES)]
        step = np.zeros(8, 'f4')                           # u_card_step[8]: view to view (QB-15x16)
        step[:vm.N_MESHES] = [vm.impostor_step_u(m) for m in range(vm.N_MESHES)]
        _STATIC.update({
            'u_wind_dir': WIND_DIR, 'u_wind_strength': WIND_STRENGTH, 'u_alpha_cut': ALPHA_CUT,
            'u_sp_leaf': sp_leaf_array(), 'u_sp_bloom': sp_bloom_array(), 'u_gust': GUST,
            'u_sp_wind': sp_wind_array(), 'u_bark_tints': bark_tint_array(),
            'u_card_ext': ext, 'u_card_uv': uv, 'u_card_step': step, 'u_card_inset': vm.impostor_inset_uv()})
    return _STATIC


PROGRAMS = {
    'veg_plant': ('veg_plant.vert', 'veg_plant.frag'),
    'veg_shadow': ('veg_plant.vert', 'veg_shadow.frag'),
    'veg_card': ('veg_card.vert', 'veg_card.frag'),
}
TEXTURES = ('veg_leaf_atlas.png', 'veg_bark.jpg', 'veg_impostors.png')


def _vao(ctx, prog, parts, ibo=None, cache=None, key=None):
    """VAO with attributes the program dropped turned into padding."""
    if cache is not None and key in cache:
        return cache[key]
    content = []
    for buf, layout, names in parts:
        fmt, used = [], []
        div = '/i' if layout.endswith('/i') else ''
        comps = layout.replace('/i', '').split()
        for c, n in zip(comps, names):
            if n in prog:
                fmt.append(c)
                used.append(n)
            else:
                fmt.append(f'{int(c[:-1]) * 4}x')
        if used:
            content.append((buf, ' '.join(fmt) + div, *used))
    v = ctx.vertex_array(prog, content, index_buffer=ibo, index_element_size=4) if ibo is not None \
        else ctx.vertex_array(prog, content)
    if cache is not None:
        cache[key] = v
    return v


AC_SHRUB_CLEAR = 18.0      # QB-A23: in, shrub canopy to the AC pad corner (12-24 in service clearance)

class VegPlantsPass(Pass):
    # class-level defaults so stub / __new__-built passes (tests) work before __init__ state exists
    _vt_memo = _lod_memo = _draw_memo = None

    name = 'veg_plants'
    slot = 'veg'
    order = 10
    budget_ms = BUDGET_MS_HIGH['veg_plants']

    def __init__(self):
        super().__init__()
        self._site_cache = {}
        self.inst = np.zeros((0, INST_FLOATS), 'f4')
        self._inst_key_raw = None
        self._gl = None
        self._vaos = {}
        self.drawn = {'near': 0, 'far': 0, 'draws': 0}
        self.mask = None
        self._uploaded = {}          # (buffer, species) -> bytes last written (skip identical uploads)
        self.uploads = 0             # buffer writes (tests / profiling)
        self._progs = {}             # (key, tier name, defines) -> program
        self._spec_site = None       # (lawn spec, Site) for the published mask
        self._shadow_rows = None     # (frame key, [(species, count)]) shared by the cascades
        self._static_done = {}       # id(program) -> (program, flutter) whose constant uniforms are set
        self._dyn = {}               # id(program) -> last per-sky uniform values written
        self._vt_memo = None         # (frame, tier, switch generation, veg_tier dict): once per frame
        self._lod_memo = None        # (key, near, nf, far, ff): one LOD split per frame (main + cascades)
        self._draw_memo = None       # (key, near draws [(family, count)], far count): static camera

    # -- GL resources -----------------------------------------------------------------
    def _ensure_gl(self):
        if self._gl is not None:
            return self._gl
        from .textures import TextureCache
        ctx = self.ctx
        g = {'mesh': {}, 'ibuf': {}, 'sbuf': {}, 'tex': TextureCache(ctx, aniso=8.0)}
        for sp in vm.BUILDERS:
            v, i = vm.species_mesh(sp)
            g['mesh'][sp] = (ctx.buffer(np.ascontiguousarray(v).tobytes()), ctx.buffer(i.tobytes()), len(i))
            g['ibuf'][sp] = ctx.buffer(reserve=DRAW_FLOATS * 4 * 64, dynamic=True)
            g['sbuf'][sp] = ctx.buffer(reserve=DRAW_FLOATS * 4 * 64, dynamic=True)   # shadow casters
        g['card_vbo'] = ctx.buffer(vm.CARD_CORNERS.tobytes())
        g['card_ibo'] = ctx.buffer(vm.CARD_INDEX.tobytes())
        g['card_ibuf'] = ctx.buffer(reserve=DRAW_FLOATS * 4 * 64, dynamic=True)
        tex = {}
        for fn in TEXTURES:
            t = g['tex'].get(asset_path(fn))
            t.repeat_x = t.repeat_y = fn == 'veg_bark.jpg'
            tex[fn] = t
        g['textures'] = tex
        self._gl = g
        return g

    def _upload(self, buf_key, sp, rows):
        """Write instance rows to their buffer unless the same bytes are already there
        (placement and LOD rows only change with the scene, the tier or a camera move)."""
        g = self._gl
        data = np.ascontiguousarray(rows, 'f4').tobytes()
        if buf_key == 'near':
            buf = g['ibuf'][sp]
        elif buf_key == 'shadow':
            buf = g['sbuf'][sp]
        else:
            buf = g['card_ibuf']
        k = (buf_key, sp)
        if self._uploaded.get(k) == data:
            return buf
        if len(data) > buf.size:
            buf.orphan(max(len(data), buf.size * 2))     # same GL buffer name: VAOs stay valid
        buf.write(data)
        self._uploaded[k] = data
        self.uploads += 1
        return buf

    def program(self, key, frame, extra=None):
        t = frame.tier
        ck = (key, id(t), None if not extra else tuple(sorted(extra.items())))
        hit = self._progs.get(ck)
        if hit is not None and hit[0] is t:
            return hit[1]
        from . import tiers
        d = tiers.shader_defines(t)
        if extra:
            d.update(extra)
        vs, fs = PROGRAMS[key]
        p = self.res.program(vs, fs, d)
        if len(self._progs) > 32:                   # tier objects rebuilt: keep the cache small
            self._progs.clear()
        self._progs[ck] = (t, p)
        return p

    @property
    def _inst_key(self):
        """Placement key + the owner-switch generation (veg_lib.toggles) + the build
        stage: CP's ShadowCSMPass keys its static cache on this, so a Foliage toggle
        or a stage change re-renders the shadow maps (casters return 0 while hidden).
        Placement itself (_inst_key_raw) does not include the stage, so hiding the
        yard does not rebuild instances."""
        return (self._inst_key_raw, toggles.generation(), getattr(self, '_stage_key', 'furnished'))

    # -- placement -----------------------------------------------------------------
    def instances(self, frame):
        vt = self._vt(frame)
        site = site_for_gpu(self.gpu, frame, self._site_cache)
        key = (None if site is None else site.seed, vt['name'], id(site), vt['foliage'], vt.get('veg_plants'))
        if key != self._inst_key_raw:
            keep = []
            ac = anchors(site).get('ac') if site is not None else None
            if ac:
                # QB-A23: the condenser needs 12-24 in of open air round it; the shrub's
                # canopy (not just its stem) stays AC_SHRUB_CLEAR off the pad's corners.
                from .veg_lib.lot import AC_PAD_HALF
                keep.append((ac[0], ac[1], AC_PAD_HALF * 2 ** 0.5 + AC_SHRUB_CLEAR, True))
            for x, y, _k in ((getattr(site, 'hard', None) or {}).get('accents') or ()):
                keep.append((x, y, 42.0))                    # corner accent plant + mulch ring
            if site is not None:
                from .veg_lib.clutter import keepouts
                keep.extend(keepouts(site))                  # pots, splash blocks, hose reel
                from .veg_lib.yard import access_keepouts
                keep.extend(access_keepouts(site))           # 36 in off every door's stairs / deck / porch
            self.inst = place(site, vt, keep)
            from .veg_lib.scatter import plan_plant_rows
            extra = plan_plant_rows(site, vt)          # plan-drawn trees / shrubs: real veg assets
            if len(extra):
                self.inst = np.concatenate([self.inst, extra]) if len(self.inst) else extra
            self._inst_key_raw = key
        return site, vt, self.inst

    def _vt(self, frame):
        """veg_tier(frame.tier) once per frame (it was rebuilt by every caller: pre-pass, the
        placement check, each shadow cascade, the draw)."""
        m = self._vt_memo
        gen = toggles.generation()
        if m is not None and m[0] is frame and m[1] is frame.tier and m[2] == gen:
            return m[3]
        vt = veg_tier(frame.tier)
        self._vt_memo = (frame, frame.tier, gen, vt)
        return vt

    def _lod(self, frame, inst, vt):
        """One LOD split per camera position and placement, shared by the main draw and every
        shadow cascade (each used to run lod_split itself)."""
        cam = world_to_plan(np.asarray(frame.cam_pos, 'f8'))
        key = (self._inst_key, cam.tobytes(), vt['veg_lod_near_ft'], vt['veg_cull_ft'])
        m = self._lod_memo
        if m is None or m[0] != key:
            m = self._lod_memo = (key, *lod_split(inst, cam, vt['veg_lod_near_ft'] * 12.0, vt['veg_cull_ft'] * 12.0))
        return m[1:]

    def _rows(self, frame):
        site, vt, inst = self.instances(frame)
        if not len(inst):
            return None
        near, nf, far, ff = self._lod(frame, inst, vt)
        planes = frustum_planes(frame.view_proj)
        rad = self._radius(inst)
        ctr = self._centres
        vis = spheres_visible(planes, ctr, rad)
        return inst, near[vis[near]], nf[vis[near]], far[vis[far]], ff[vis[far]]

    def _radius(self, inst):
        """Cull radius + world-space sphere centres per row, once per placement."""
        if getattr(self, '_rad_key', None) != self._inst_key_raw:
            rad = bounds_radius(inst)
            ctr = inst[:, :3].astype('f8').copy()
            ctr[:, 2] += rad * 0.8
            self._rad, self._centres = rad, plan_to_world(ctr)
            self._rad_key = self._inst_key_raw
        return self._rad

    def _set_static(self, p, flutter):
        """Constant uniforms once per program object (GL keeps them in the program)."""
        hit = self.__dict__.setdefault('_static_done', {}).get(id(p))
        if hit is not None and hit[0] is p and hit[1] == flutter:
            return
        st = static_tables()
        set_all(p, st)
        set_all(p, {'u_flutter_mul': flutter})
        self._static_done[id(p)] = (p, flutter)
        self.__dict__.setdefault('_dyn', {}).pop(id(p), None)

    def _set_sky(self, p, frame):
        th = trans_haze(frame.sky)
        d = self.__dict__.setdefault('_dyn', {}).get(id(p))
        if d is None or d[0] is not p or d[1] != th:
            set_all(p, {'u_trans_haze': th})
            self._dyn[id(p)] = (p, th)

    def _near_draws(self, inst, near, nf):
        """[(family, count)] for the near meshes with their instance buffers uploaded: one stable
        sort by family and one row build instead of a mask + hstack per family."""
        fam = family_col(inst)[near]
        order = np.argsort(fam, kind='stable')
        rows = draw_rows(inst[near[order]], nf[order])
        counts = np.bincount(fam, minlength=vm.N_MESHES)
        out, o = [], 0
        for sp in range(vm.N_MESHES):
            c = int(counts[sp])
            if c:
                self._upload('near', sp, rows[o:o + c])
                out.append((sp, c))
            o += c
        return out

    # -- draw ------------------------------------------------------------------------
    def setup(self, gpu):
        super().setup(gpu)
        try:
            self.res._qb_veg_plants = self          # VegPrePass ('pre_opaque') finds us here
        except AttributeError:
            pass

    def _run(self, frame):
        T = frame.targets
        self._stage_key = stage_key(frame, getattr(self, 'gpu', None))
        T['build_stage'] = self._stage_key
        vt = self._vt(frame)
        if 'veg_mask' not in T:                     # VegPrePass normally published it already
            self._publish_mask(frame)
        self.drawn = {'near': 0, 'far': 0, 'draws': 0}
        T['veg_drawn'] = self.drawn
        # finished / furnished only: skip draw and instance rebuilds when hidden
        if not stage_shows_yard(frame, getattr(self, 'gpu', None)) or not vt['veg_plants']:
            return
        site, vt, inst = self.instances(frame)
        if not len(inst):
            return
        g = self._ensure_gl()
        # QB-15x13: a camera that did not move (same view_proj, placement, switches) reuses last
        # frame's draw list and instance buffers: no LOD / cull / row work and no uploads
        dkey = (self._inst_key, np.asarray(frame.view_proj, 'f4').tobytes(), np.asarray(frame.cam_pos, 'f4').tobytes(),
                vt['veg_lod_near_ft'], vt['veg_cull_ft'])
        dm = self._draw_memo
        if dm is not None and dm[0] == dkey:
            near_draws, n_far = dm[1], dm[2]
        else:
            inst, near, nf, far, ff = self._rows(frame)
            near_draws = self._near_draws(inst, near, nf) if len(near) else []
            n_far = len(far)
            if n_far:
                rows = draw_rows(inst[far], ff)
                self._upload('far', 0, rows)
            self._draw_memo = (dkey, near_draws, n_far)
        if not near_draws and not n_far:
            return
        ctx = self.ctx
        T['main_fbo'].use()
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.depth_func = '<='
        ctx.disable(moderngl.CULL_FACE)
        ctx.disable(moderngl.BLEND)
        cu = camera_uniforms(frame)
        tm = {'u_time': float(frame.time), 'u_prev_time': float(frame.time - frame.dt)}
        if near_draws:
            p = self.program('veg_plant', frame)
            self._set_static(p, 1.0)
            self._set_sky(p, frame)
            set_all(p, cu)
            set_all(p, tm)
            bind_lighting(p, frame, first_unit=8)
            bind_tex(p, 'u_leaf_atlas', g['textures']['veg_leaf_atlas.png'], 0)
            bind_tex(p, 'u_bark', g['textures']['veg_bark.jpg'], 1)
            for sp, cnt in near_draws:
                vbo, ibo, _n = g['mesh'][sp]
                v = _vao(ctx, p, [(vbo, '3f 3f 2f 3f', ('in_pos', 'in_nrm', 'in_uv', 'in_attr')),
                                  (g['ibuf'][sp], '4f 4f 4f 4f/i', ('in_i0', 'in_i1', 'in_i2', 'in_i3'))], ibo, self._vaos,
                         (id(p), ('near', sp)))
                v.render(moderngl.TRIANGLES, instances=cnt)
                self.drawn['near'] += cnt
                self.drawn['draws'] += 1
        if n_far:
            p = self.program('veg_card', frame)
            self._set_static(p, 1.0)
            self._set_sky(p, frame)
            set_all(p, cu)
            set_all(p, tm)
            bind_lighting(p, frame, first_unit=8)
            bind_tex(p, 'u_impostors', g['textures']['veg_impostors.png'], 0)
            v = _vao(ctx, p, [(g['card_vbo'], '2f', ('in_corner',)),
                              (g['card_ibuf'], '4f 4f 4f 4f/i', ('in_i0', 'in_i1', 'in_i2', 'in_i3'))], g['card_ibo'], self._vaos,
                     (id(p), ('far', 0)))
            v.render(moderngl.TRIANGLES, instances=n_far)
            self.drawn['far'] = n_far
            self.drawn['draws'] += 1
        ctx.disable(moderngl.DEPTH_TEST)

    def shadow_casters(self, frame, view_proj, max_dist_in=None):
        """Depth-only near plants for one shadow cascade (CP's ShadowCSMPass calls this with
        its cascade view_proj while the cascade FBO/viewport is bound; see PROPOSE_TO_CP.md).
        Returns the instances drawn."""
        self._stage_key = stage_key(frame, getattr(self, 'gpu', None))
        vt = self._vt(frame)
        if not stage_shows_yard(frame, getattr(self, 'gpu', None)) or not vt['veg_plants'] or not vt.get('veg_shadows'):
            return 0
        site, vt, inst = self.instances(frame)
        if not len(inst):
            return 0
        g = self._ensure_gl()
        fk = (self._inst_key, tuple(float(x) for x in frame.cam_pos), getattr(frame, 'frame_index', None))
        if self._shadow_rows is None or self._shadow_rows[0] != fk:
            # once per frame for every cascade: near meshes (no treeline), own buffers; the LOD
            # split is shared with the main draw (_lod) and the upload is skipped when the caster
            # set did not change (same rows: compared by index, not by bytes)
            near = self._lod(frame, inst, vt)[0]
            near = near[inst[near, 8] < TREELINE_SPECIES_FLAG]
            skey = (self._inst_key, near.tobytes())
            if self._shadow_rows is not None and self._shadow_rows[2] == skey:
                todo = self._shadow_rows[1]
            else:
                fam = family_col(inst)[near]
                order = np.argsort(fam, kind='stable')
                rows = draw_rows(inst[near[order]])
                counts = np.bincount(fam, minlength=vm.N_MESHES)
                todo, o = [], 0
                for sp in range(vm.N_MESHES):
                    c = int(counts[sp])
                    if c:
                        self._upload('shadow', sp, rows[o:o + c])
                        todo.append((sp, c))
                    o += c
            self._shadow_rows = (fk, todo, skey)
        todo = self._shadow_rows[1]
        if not todo:
            return 0
        p = self.program('veg_shadow', frame)
        self._set_static(p, 0.0)
        vp = np.asarray(view_proj, 'f4')
        set_all(p, {'u_view_proj': vp, 'u_cur_view_proj': vp, 'u_prev_view_proj': vp, 'u_time': float(frame.time),
                    'u_prev_time': float(frame.time), 'u_cam_pos': tuple(float(x) for x in frame.cam_pos)})
        bind_tex(p, 'u_leaf_atlas', g['textures']['veg_leaf_atlas.png'], 0)
        n = 0
        for sp, cnt in todo:
            vbo, ibo, _ = g['mesh'][sp]
            v = _vao(self.ctx, p, [(vbo, '3f 3f 2f 3f', ('in_pos', 'in_nrm', 'in_uv', 'in_attr')),
                                   (g['sbuf'][sp], '4f 4f 4f 4f/i', ('in_i0', 'in_i1', 'in_i2', 'in_i3'))], ibo, self._vaos,
                     (id(p), ('shadow', sp)))
            v.render(moderngl.TRIANGLES, instances=cnt)
            n += cnt
        return n

    def _publish_mask(self, frame):
        vt = self._vt(frame)
        if not vt.get('grass_breakup'):
            return
        from .veg_lib import breakup
        # same Site as CP's GrassField hook (breakup.apply(inst, lawn spec)), so the ground
        # tint and the blades agree on dirt and beds; scene Site only without a lawn spec
        lawn = getattr(frame, 'lawn', None)
        site = None
        if lawn is not None:
            c = self._spec_site
            if c is None or c[0] is not lawn:            # once per lawn spec, not per frame
                c = self._spec_site = (lawn, breakup.site_from_spec(lawn))
            site = c[1]
        if site is None:
            site = site_for_gpu(self.gpu, frame, self._site_cache)
        if site is None:
            return
        if self.mask is None or self.mask.seed != site.seed or getattr(self.mask, 'flags', None) != toggles.state():
            if self.mask is not None:
                self.mask.release()
            self.mask = breakup.MaskTexture(self.ctx, site)
        frame.targets['veg_mask'] = self.mask.as_target()
        frame.targets['veg_pass'] = self

    def _release(self):
        for v in self._vaos.values():
            v.release()
        self._vaos = {}
        g = self._gl
        if g is not None:
            for vbo, ibo, _ in g['mesh'].values():
                vbo.release()
                ibo.release()
            for b in list(g['ibuf'].values()) + list(g['sbuf'].values()):
                b.release()
            for k in ('card_vbo', 'card_ibo', 'card_ibuf'):
                g[k].release()
            g['tex'].release()
        self._gl = None
        self._uploaded = {}
        self._progs = {}
        self._shadow_rows = None
        self._static_done = {}
        self._dyn = {}
        self._lod_memo = self._draw_memo = self._vt_memo = None
        self._rad_key = None
        if self.mask is not None:
            self.mask.release()
            self.mask = None


class VegPrePass(Pass):
    """Slot 'pre_opaque' (CP 96536c4): before OpaquePBRPass, so the ground and the grass
    cards sample this frame's breakup mask (no 1-frame lag), and the plants' depth casters
    are registered in frame.targets['shadow_casters_extra'] (CP 2d861f6; ShadowCSMPass has
    already run this frame, so it draws them from the next frame and keys its cache on
    VegPlantsPass._inst_key).  Refreshes the placement first so a tier change re-keys the
    shadow cache in the same frame.  Draws nothing."""
    name = 'veg_pre'
    slot = 'pre_opaque'
    order = 0
    budget_ms = 0.0

    def _run(self, frame):
        plants = getattr(getattr(self, 'res', None), '_qb_veg_plants', None)
        T = frame.targets
        if plants is None:
            return
        plants._stage_key = stage_key(frame, getattr(self, 'gpu', None) or getattr(plants, 'gpu', None))
        T['build_stage'] = plants._stage_key
        plants._publish_mask(frame)                 # grass / ground mask: every stage
        vt = plants._vt(frame) if hasattr(plants, '_vt') else veg_tier(frame.tier)
        # skip instance rebuilds when the yard is hidden (not furnished)
        if vt['veg_plants'] and stage_shows_yard(frame, getattr(self, 'gpu', None) or getattr(plants, 'gpu', None)):
            plants.instances(frame)
        # registered while Foliage is off or the stage is not finished too
        # (shadow_casters() then returns 0 at once): generation + stage in
        # _inst_key re-keys CP's shadow cache in the toggle frame
        if vt.get('veg_shadows_tier'):
            reg = T.get('shadow_casters_extra')
            if isinstance(reg, list):
                cb = plants.shadow_casters
                if not any(getattr(c, '__self__', None) is plants and getattr(c, '__name__', '') == cb.__name__
                           for c in reg):
                    reg.append(cb)
        T['wind'] = wind_state()
        T['veg_pre'] = True

    def _release(self):
        pass


PASSES = [VegPrePass, VegPlantsPass]
