"""Seam between CQ's Phase 1 core (7d33917) and the passes (CP).

Passes read a `FrameView` built once per frame by `adapt(frame, state, gpu)` from the real
`render_api.Frame` that viewer3d_denngl.DennGLWidget._draw() returns, plus the real
`GpuHandle` (viewer3d_denngl) given to `setup()`: `.ctx`, `.scene` (denngl_scene.GpuScene),
`.tier`, `.settings` (gpu.settings), `.view` (the widget).  This is the only module that
knows those field names, so a contract change lands here, not in every pass.

Phase 1 facts this relies on (viewer3d_denngl.py / denngl_scene.py / gpu.py at 7d33917):
- Matrices: Frame.view/proj/view_proj = viewer3d_denngl.gl_mat(m) = row-major math matrix
  transposed (column-major memory).  So math = Frame.view.T, always (no detection).
- Mesh buffers: GpuHandle.scene.batches (one VBO + IBO per material key, STRIDE_F 14,
  Quick Y-up) + GpuHandle.scene.ground (the faded ground quad, ground_info).  Frame.visible
  is every mesh index (no culling), so per-batch bounds come from scene.meshes here.
- Sun: Frame.sun_dir = scene3d.sun_params()['sunDir'] (Quick frame); Frame.sun_color =
  '#fff4e0' x sunBright (1.65 day, 1.05 dusk, x0.35 at night), so it is used as a relative
  intensity (day = 1.0) on top of the elevation-based sun colour.
- Sky: Frame.sky is '' (default), 'day', 'dusk' or 'night' (viewer3d sky menu).
- Jitter: Frame.jitter stays (0, 0) in Phase 1, so adapt() applies Halton jitter for TAA tiers.
- Frame.edges / prev_view_proj / dt / frame_index (Phase 2 fields, CQ 2:58 PM) are used when
  set; AdaptState keeps its own copies for frames that do not carry them (headless checks).
- Frame.targets['still'] (render_image / Save Image): the still replays the screen's last
  still_frames() frames (targets['still_index'] 0..n-1): the same times (grass wind), frame
  indices (TAA jitter, GTAO rotation) and TAA blend, from a fresh history, so Save Image is
  what the screen shows.  Supersampled stills bias texture LOD by log2(scale).
- Forward pass: skipped by the widget while the passes run; it draws again if a pass fails.
- Output: Frame.targets['screen'] is the widget's FBO (device px, Frame.width x height);
  PresentPass copies the final LDR image there.
- Scatter: the widget fills Scene.scatter at build with `scene_scatter(scene)` (runtime only,
  never saved): a lawn ScatterSpec from Scene.ground (grass material) minus mesh footprints.
  adapt() derives the same lawn itself when Frame.scatter is empty.
Nothing here opens a window, touches QSettings or makes a network call.
"""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field

import numpy as np

SHADER_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'shaders')
GLSL_VERSION = '#version 330 core'
FORCE_FAIL_ENV = 'DENNCAD_DENNGL_PASS_FAIL'   # 'compile': every pass program fails to compile (fallback proof)
_INCLUDE = re.compile(r'^\s*#include\s+"([^"]+)"\s*$', re.M)


def shader_source(name: str, defines: dict | None = None) -> str:
    """Read shaders/<name>.glsl, resolve #include once per file, prepend #version + defines."""
    seen: set[str] = set()

    def load(fn):
        path = os.path.join(SHADER_DIR, fn if fn.endswith('.glsl') else fn + '.glsl')
        with open(path, encoding='utf-8') as fh:
            src = fh.read()

        def inc(m):
            dep = m.group(1)
            if dep in seen:
                return ''
            seen.add(dep)
            return load(dep)
        return _INCLUDE.sub(inc, src)

    body = load(name)
    head = [GLSL_VERSION]
    for k, v in (defines or {}).items():
        if v is True:
            head.append(f'#define {k} 1')
        elif v is False or v is None:
            continue
        else:
            head.append(f'#define {k} {v}')
    return '\n'.join(head) + '\n#line 1\n' + body


class Resources:
    """Per-context helpers the passes share (program cache, fullscreen VAO, 1x1 white).

    Hung on the real GpuHandle as `_cp_res` (refcounted by Pass.setup/release)."""

    def __init__(self, ctx):
        self.ctx = ctx
        self._programs = {}
        self._fs_vaos = {}
        self._white = None
        self.refs = 0

    def program(self, vs: str, fs: str, defines: dict | None = None):
        key = (vs, fs, tuple(sorted((defines or {}).items())))
        p = self._programs.get(key)
        if p is None:
            fsrc = shader_source(fs, defines)
            if os.environ.get(FORCE_FAIL_ENV, '').strip().lower() == 'compile':
                fsrc += '\n#error forced compile failure (' + FORCE_FAIL_ENV + '=compile)\n'
            p = self.ctx.program(vertex_shader=shader_source(vs, defines), fragment_shader=fsrc)
            self._programs[key] = p
        return p

    def fullscreen(self, prog):
        """Draw a fullscreen triangle with `prog` (attribute-less VAO, cached per program)."""
        v = self._fs_vaos.get(id(prog))
        if v is None:
            v = self._fs_vaos[id(prog)] = self.ctx.vertex_array(prog, [])
        v.render(mode=self.ctx.TRIANGLES, vertices=3)

    def white_tex(self):
        if self._white is None:
            self._white = self.ctx.texture((1, 1), 4, b'\xff\xff\xff\xff')
        return self._white

    def release(self):
        for v in self._fs_vaos.values():
            v.release()
        for p in self._programs.values():
            p.release()
        if self._white is not None:
            self._white.release()
        self._fs_vaos.clear()
        self._programs.clear()
        self._white = None


def resources(gpu):
    r = getattr(gpu, '_cp_res', None)
    if r is None or r.ctx is not gpu.ctx:
        r = Resources(gpu.ctx)
        try:
            gpu._cp_res = r
        except AttributeError:
            pass
    return r


@dataclass
class DrawItem:
    """One mesh draw: scene3d.MeshSpec buffers (STRIDE_F = 14 floats) + its MaterialSpec."""
    vbo: object
    ibo: object
    material: dict
    model: np.ndarray = field(default_factory=lambda: np.eye(4, dtype='f4'))
    bmin: tuple = (0, 0, 0)
    bmax: tuple = (0, 0, 0)
    cast_shadow: bool = True
    ground_fade: tuple = (0.0, 0.0, 0.0, 0.0)   # (cx, cz, radius, on) for the Phase 1 ground quad


@dataclass
class FrameView:
    """What the passes read; built from render_api.Frame by adapt()."""
    width: int
    height: int
    view: np.ndarray
    proj: np.ndarray
    cam_pos: np.ndarray
    near: float
    far: float
    sun_dir: np.ndarray
    sun_color: np.ndarray
    tier: object
    time: float = 0.0
    dt: float = 1 / 60
    frame_index: int = 0
    opaque: list = field(default_factory=list)
    glass: list = field(default_factory=list)
    grass: object = None              # GrassField (instances) or None
    jitter: tuple = (0.0, 0.0)        # NDC jitter (TAA)
    prev_view_proj: np.ndarray | None = None
    targets: dict = field(default_factory=dict)   # name -> texture / fbo, filled by passes
    sky: dict = field(default_factory=dict)       # mode, turbidity, hdri path, rotation
    fog_density: float = 0.0
    fog_color: tuple = (0.7, 0.75, 0.8)
    cards: object = None              # CardField (grass-card ring) or None
    edges: object = None              # widget edges toggle (True / False / None = unknown)
    ortho: bool = False
    lawn: object = None               # the lawn ScatterSpec (dirt mask for the ground shader) or None
    lod_bias: float = 0.0             # texture LOD bias (supersampled stills match the screen's mips)
    scene_gen: object = None          # gen_of(GpuScene): changes when the scene is rebuilt

    @property
    def view_proj(self):
        return (self.proj @ self.view).astype('f4')

    @property
    def jittered_proj(self):
        p = self.proj.copy()
        col = 3 if abs(p[3, 3] - 1.0) < 1e-6 else 2      # ortho: translate; perspective: skew
        sgn = 1.0 if col == 3 else -1.0
        p[0, col] += sgn * self.jitter[0]
        p[1, col] += sgn * self.jitter[1]
        return p.astype('f4')


# -- matrix helpers (row-major numpy; upload with .T for GLSL column-major) --

def perspective(fov_y_deg, aspect, near, far):
    f = 1.0 / math.tan(math.radians(fov_y_deg) / 2)
    m = np.zeros((4, 4), 'f4')
    m[0, 0] = f / aspect
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = 2 * far * near / (near - far)
    m[3, 2] = -1
    return m


def ortho(l, r, b, t, n, f):
    m = np.eye(4, dtype='f4')
    m[0, 0] = 2 / (r - l)
    m[1, 1] = 2 / (t - b)
    m[2, 2] = -2 / (f - n)
    m[0, 3] = -(r + l) / (r - l)
    m[1, 3] = -(t + b) / (t - b)
    m[2, 3] = -(f + n) / (f - n)
    return m


def look_at(eye, target, up=(0, 1, 0)):
    eye, target, up = (np.asarray(x, 'f8') for x in (eye, target, up))
    f = target - eye
    f /= np.linalg.norm(f)
    if abs(np.dot(f, up / np.linalg.norm(up))) > 0.999:
        up = np.array([0, 0, -1.0]) if abs(up[1]) > 0.5 else np.array([0, 1.0, 0])
    s = np.cross(f, up)
    s /= np.linalg.norm(s)
    u = np.cross(s, f)
    m = np.eye(4)
    m[0, :3], m[1, :3], m[2, :3] = s, u, -f
    m[:3, 3] = -m[:3, :3] @ eye
    return m.astype('f4')


def gl_mat(m):
    """numpy row-major 4x4/3x3 -> bytes in GLSL column-major order."""
    return np.ascontiguousarray(np.asarray(m, 'f4').T).tobytes()


# DennGL default sun (no hour set).  Classic/Quick keep viewer3d._LIGHT, a key light that in
# the Quick frame sits ~16 deg from the default Corner camera (azimuth -40 vs -56), so every
# cast shadow fell straight behind the model.  This sun is world-fixed (orbits keep the
# shadow cache) and side-lit for the Corner view: 75 deg round from the camera, 40 deg up.
DEFAULT_SUN_AZ_EL = (19.0, 40.0)     # Quick frame: azimuth = atan2(x, z) in degrees, elevation


def default_sun_dir():
    """Toward-the-sun unit vector (Quick frame) for DennGL when no hour is set.
    DENNCAD_DENNGL_SUN='az,el' (degrees) overrides it (look tuning only)."""
    import os
    az, el = DEFAULT_SUN_AZ_EL
    env = os.environ.get('DENNCAD_DENNGL_SUN', '').strip()
    if env:
        try:
            az, el = (float(x) for x in env.split(','))
        except ValueError:
            pass
    a, e = math.radians(az), math.radians(max(5.0, min(89.0, el)))
    return (math.cos(e) * math.sin(a), math.sin(e), math.cos(e) * math.cos(a))


def has_uniform(prog, name):
    """``name in prog`` without the linear scan: moderngl 5 Program has no
    __contains__, so ``in`` iterates every member (CQ perf, 3:43 PM profile:
    ~37k member iterations per frame).  Member names are fixed at link time,
    so they are cached on the program object."""
    names = getattr(prog, '_dg_names', None)
    if names is None:
        names = frozenset(prog)
        try:
            prog._dg_names = names
        except AttributeError:      # pragma: no cover - slotted Program
            pass
    return name in names


def set_uniform(prog, name, value):
    """Set a uniform if the program uses it (unused uniforms are optimised out)."""
    if not has_uniform(prog, name):
        return False
    u = prog[name]
    dim = getattr(u, 'dimension', 0)
    if isinstance(value, np.ndarray) and value.ndim == 3:      # array of matrices
        u.write(b''.join(gl_mat(m) for m in value))
    elif isinstance(value, np.ndarray) and value.ndim == 2 and dim in (9, 16) and value.shape[0] * value.shape[1] == dim:
        u.write(gl_mat(value))
    elif isinstance(value, np.ndarray):
        u.write(np.ascontiguousarray(value, dtype='f4').tobytes())
    else:
        u.value = value
    return True


SKY_PRESETS = {
    '': {'turbidity': 2.6}, 'day': {'turbidity': 2.4}, 'clear': {'turbidity': 2.2},
    'hazy': {'turbidity': 5.0},
    'dusk': {'hdri': 'qwantani_dusk_2_puresky_2k.hdr', 'turbidity': 3.0, 'hdri_intensity': 1.0},
    'overcast': {'hdri': 'kloofendal_48d_partly_cloudy_puresky_2k.hdr', 'turbidity': 6.0},
    'night': {'turbidity': 2.0, 'intensity': 0.02},
}


def sky_dict(name):
    import os
    d = dict(SKY_PRESETS.get(name or '', SKY_PRESETS['']))
    if d.get('hdri'):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        d['hdri'] = os.path.join(root, 'assets', 'hdri', d['hdri'])
    return d


def near_far(proj):
    p = proj
    if abs(p[3, 3] - 1.0) < 1e-6:          # ortho
        a, b = p[2, 2], p[2, 3]
        return (b + 1) / a, (b - 1) / a
    a, b = p[2, 2], p[2, 3]
    return b / (a - 1.0), b / (a + 1.0)


SUN_COLOR_DAY_MEAN = (1.0 + 0xf4 / 255.0 + 0xe0 / 255.0) / 3.0 * 1.65   # '#fff4e0' x sunBright 1.65


class AdaptState:
    """Per-widget state the Frame does not carry (CQ request: prev_view_proj, dt, frame_index)."""

    def __init__(self):
        self.frame_index = 0
        self.prev_vp = None
        self.prev_t = None
        self.grass = None
        self.grass_key = None
        self.items_key = None
        self.items = ([], [])
        self.cards = None
        self.cards_key = None
        self.lawn_key = None
        self.lawn = None
        self.current = None
        self.screen_t = None           # last on-screen frame: time, width, index, dt (render_image
        self.screen_w = None           # replays the screen's recent frames from these)
        self.screen_fidx = None
        self.screen_dt = 1.0 / 60.0

    def release(self):
        for o in (self.grass, self.cards):
            if o is not None:
                o.release()
        self.grass = self.cards = None
        self.grass_key = self.cards_key = None

    def end_frame(self, fv):
        self.prev_vp = fv.view_proj
        self.prev_t = fv.time
        self.frame_index += 1




def _is_glass(spec, blend=False):
    key = str(getattr(spec, 'key', '') or '')
    return (key == 'glass' or key.startswith('glass')
            or float(getattr(spec, 'transmission', 0.0) or 0.0) > 0.0
            or (blend and float(getattr(spec, 'opacity', 1.0) or 1.0) < 0.999))


def _bounds_by_material(scene):
    """material key -> (bmin, bmax) over scene.meshes (Quick frame), for cascade fit / culling."""
    out = {}
    for m in getattr(scene, 'meshes', []) or []:
        if getattr(m, 'pick_only', False):
            continue
        lo, hi = np.asarray(m.bmin, 'f4'), np.asarray(m.bmax, 'f4')
        k = m.material
        if k in out:
            out[k] = (np.minimum(out[k][0], lo), np.maximum(out[k][1], hi))
        else:
            out[k] = (lo, hi)
    return out


_GEN = iter(range(1, 1 << 62))


def gen_of(obj):
    """A process-unique tag for `obj` (set once on it).  Cache keys use this, not id(), so a
    new scene that lands on a freed object's address never matches the old cache."""
    g = getattr(obj, '_cp_gen', None)
    if g is None:
        g = next(_GEN)
        try:
            obj._cp_gen = g
        except Exception:
            return ('id', id(obj))
    return g


def draw_items(gscene, state):
    """GpuScene batches (+ ground quad) -> (opaque, glass) DrawItem lists, cached per GpuScene."""
    if gscene is None:
        return [], []
    key = (gen_of(gscene), len(gscene.batches), gscene.ground is not None)
    if key == state.items_key:
        return state.items
    bounds = _bounds_by_material(gscene.scene)
    opaque, glass = [], []
    for b in gscene.batches:
        spec = b.spec if b.spec is not None else {'key': b.key}
        lo, hi = bounds.get(b.key, ((0, 0, 0), (0, 0, 0)))
        is_glass = b.spec is not None and _is_glass(b.spec, b.blend)
        it = DrawItem(b.vbo, b.ibo, spec, bmin=tuple(map(float, lo)), bmax=tuple(map(float, hi)),
                      cast_shadow=not is_glass)
        (glass if is_glass else opaque).append(it)
    if gscene.ground is not None:
        g = gscene.ground
        gi = getattr(gscene, 'ground_info', {}) or {}
        hs = float(gi.get('size', 4000.0)) / 2.0
        cx, cz, y = float(gi.get('cx', 0.0)), float(gi.get('cz', 0.0)), float(gi.get('y', 0.0))
        spec = g.spec if g.spec is not None else {'key': 'grass', 'base': '#5a6b44', 'roughness': 0.92}
        opaque.insert(0, DrawItem(g.vbo, g.ibo, spec, bmin=(cx - hs, y, cz - hs), bmax=(cx + hs, y, cz + hs),
                                  cast_shadow=False, ground_fade=(cx, cz, hs, 1.0)))
    state.items_key, state.items = key, (opaque, glass)
    return opaque, glass


def _is_lawn(spec):
    if spec is None:                         # no ground material: the DennGL default ground is lawn
        return True
    if getattr(spec, 'grass', False):
        return True
    k = str(getattr(spec, 'key', '') or '').lower()
    return k.startswith('grass') or str(getattr(spec, 'albedo', '') or '') == 'grass'


def scene_scatter(scene):
    """Scene.scatter for a scene3d.Scene, from its ground (CPU only, no GL): [lawn] or [].

    Called by viewer3d_denngl at scene build.  Runtime only: the .acad file never sees it."""
    if scene is None or not getattr(scene, 'ground', None):
        return []
    from denngl_scene import ground_quad
    gq = ground_quad(scene)
    if gq is None:
        return []
    info = gq[2]
    spec = (getattr(scene, 'materials', {}) or {}).get(info.get('key'))
    lawn = _lawn(scene, info, spec)
    return [lawn] if lawn is not None else []


def derive_lawn(gscene, half_ft=(35.0, 70.0), card_ft=160.0):
    """The lawn ScatterSpec for an uploaded GpuScene (same result as scene_scatter)."""
    if gscene is None or gscene.ground is None:
        return None
    return _lawn(gscene.scene, getattr(gscene, 'ground_info', {}) or {}, gscene.ground.spec,
                 half_ft, card_ft)


LAWN_HEIGHT_IN = (2.5, 3.4)       # mown lawn (~3 in) blade height range before clump variation
LAWN_WIDTH_IN = (0.07, 0.12)      # fine blades (the old default was 0.12..0.22)
LAWN_MOW_STRIPE = (42.0, 0.05)    # optional mow stripes: band width (in), +/- brightness (0 = off)
# task 6.5 haze balance: CP's grey distance haze per inch (was 1.2e-5); QB's height fog
# (atmos_fog) adds the near-ground Florida humidity on top, so CP's share is lighter
HAZE_DENSITY = 1.0e-5
LAWN_DIRT_IN = 16.0               # worn-dirt strip around footprints / slabs / paths (x 0.35..1.65 noise)


def _lawn(sc, gi, spec, half_ft=(35.0, 70.0), card_ft=160.0):
    """A grass ScatterSpec (plan inches) from the ground quad info.

    Lawn = square around the scene centre (half size from the scene radius, clamped to
    `half_ft`), minus the plan footprint of every mesh that reaches the ground (house, slabs,
    drives, decks).  params['card_poly'] = a larger square for the grass-card ring.
    Returns None when the ground is not a grass material."""
    if not _is_lawn(spec):
        return None
    from scene3d import ScatterSpec
    cx, gy, cz = float(gi.get('cx', 0.0)), float(gi.get('y', 0.0)), float(gi.get('cz', 0.0))
    px, py = cx, -cz                       # Quick (x, y, z) -> plan (x, -z)
    r_ft = float(getattr(sc, 'radius', 600.0)) / 12.0
    half = min(max(r_ft * 1.5 + 15.0, half_ft[0]), half_ft[1]) * 12.0
    gsize = float(gi.get('size', 4000.0)) / 2.0
    half = min(half, gsize)
    card = min(max(card_ft * 12.0, half), gsize)
    rects = []
    for m in getattr(sc, 'meshes', []) or []:
        if getattr(m, 'pick_only', False):
            continue
        lo, hi = m.bmin, m.bmax
        if float(lo[1]) > gy + 30.0 and not (str(getattr(m, 'part', '')) == 'floor' and float(lo[1]) <= gy + 60.0):
            continue                          # above the lawn (roof, eaves); a raised floor still shades it (QB-15v)
        rects.append((float(lo[0]) - 2.0, -float(hi[2]) - 2.0, float(hi[0]) + 2.0, -float(lo[2]) + 2.0))
    sq = lambda h: [(px - h, py - h), (px + h, py - h), (px + h, py + h), (px - h, py + h)]
    plan_z = gy + 0.05                       # ground quad sits at z - 0.05
    params = {'exclude_rects': np.asarray(rects, 'f8').reshape(-1, 4), 'card_poly': sq(card),
              'derived': True, 'height_in': LAWN_HEIGHT_IN, 'dirt_margin_in': LAWN_DIRT_IN,
              'width_in': LAWN_WIDTH_IN, 'mown': True,
              'mow_stripe_in': LAWN_MOW_STRIPE[0], 'mow_stripe_amp': LAWN_MOW_STRIPE[1]}
    _qb_yard(params, sc, gy)
    return ScatterSpec(kind='grass', ground_poly=tuple(sq(half)), exclude_polys=(), z=plan_z,
                       density_per_ft2=30.0, seed=11, params=params)


def _qb_yard(params, sc, gy):
    """QB hook (qb-rend-veg): params['qb_yard'] = the plan's wall/room footprints
    (veg_lib.yard.plan_layout), so QB's grass breakup on this spec and its scene Site agree on
    the foundation beds.  Plain floats, runtime only; skipped when QB's module is absent."""
    try:
        from .veg_lib.yard import plan_layout, PLAN_KEY
    except ImportError:
        return
    try:
        lay = plan_layout(sc, gy)
    except Exception as exc:                 # never cost the lawn
        import logging
        logging.getLogger(__name__).exception('qb_yard skipped: %s', exc)
        return
    if lay:
        params[PLAN_KEY] = lay


def _veg_switches():
    """QB hook (qb-rend-veg): the owner's Foliage / Yard props switches (veg_lib.toggles), part
    of the grass-field keys so the blades under beds / props regrow or clear on a toggle."""
    try:
        from .veg_lib.toggles import state
    except ImportError:
        return None
    return state()


def adapt(frame, state, gpu=None):
    """render_api.Frame (+ GpuHandle) -> FrameView (see module doc)."""
    from . import tiers
    from .base import taa_jitter
    from .sky_ibl import sun_color
    view = np.asarray(frame.view, 'f4').reshape(4, 4).T.copy()     # gl_mat(m) == m.T
    proj = np.asarray(frame.proj, 'f4').reshape(4, 4).T.copy()
    near, far = near_far(proj.astype('f8'))
    tier = tiers.tier(frame.tier or 'high')
    t = float(frame.time_s or 0.0)
    still = bool((frame.targets or {}).get('still'))
    si = int((frame.targets or {}).get('still_index', 0) or 0) if still else 0
    if still:
        from . import still_frames
        back = still_frames(frame.tier or 'high') - 1 - si      # frames before the screen's last
        if state.screen_t is not None:                           # replay the screen's recent past
            t = state.screen_t - back * state.screen_dt
    f_dt = getattr(frame, 'dt', None)
    if f_dt is not None:
        dt = float(f_dt)
    else:
        dt = (t - state.prev_t) if state.prev_t is not None and t > state.prev_t else 1.0 / 60.0
    dt = min(max(dt, 1e-4), 0.25)
    f_idx = getattr(frame, 'frame_index', None)
    fidx = int(f_idx) if f_idx is not None else state.frame_index
    if still:                         # the screen's frame index for that moment (jitter, GTAO)
        fidx = (state.screen_fidx if state.screen_fidx is not None else fidx) - back
    sd = np.asarray(frame.sun_dir, 'f4')
    sd = sd / max(float(np.linalg.norm(sd)), 1e-6)
    scale = float(np.mean(frame.sun_color)) / SUN_COLOR_DAY_MEAN if frame.sun_color is not None else 1.0
    gscene = getattr(gpu, 'scene', None) if gpu is not None else None
    opaque, glass = draw_items(gscene, state)
    fv = FrameView(int(frame.width), int(frame.height), view, proj, np.asarray(frame.eye, 'f4'),
                   float(near), float(far), sd, sun_color(sd[1]) * scale, tier, time=t, dt=float(dt),
                   frame_index=fidx, opaque=opaque, glass=glass,
                   sky=sky_dict(frame.sky), fog_density=HAZE_DENSITY)
    fv.scene_gen = gen_of(gscene) if gscene is not None else None
    fv.targets = frame.targets if frame.targets is not None else {}
    if still:
        sw = state.screen_w or fv.width
        fv.lod_bias = math.log2(max(fv.width, 1) / float(max(sw, 1))) if fv.width > sw else 0.0
    else:
        state.screen_t, state.screen_w, state.screen_fidx, state.screen_dt = t, fv.width, fidx, dt
    fv.ortho = bool(getattr(frame, 'ortho', False))
    j = tuple(frame.jitter or (0.0, 0.0))
    if still:
        fv.jitter = taa_jitter(fidx, fv.width, fv.height) if tier.taa else (0.0, 0.0)
        if still and state.screen_dt:
            fv.dt = float(state.screen_dt)
    else:
        fv.jitter = j if any(j) else (taa_jitter(fidx, fv.width, fv.height) if tier.taa else (0.0, 0.0))
    f_prev = getattr(frame, 'prev_view_proj', None)
    if still:
        fv.prev_view_proj = fv.view_proj
    elif f_prev is not None:
        fv.prev_view_proj = np.asarray(f_prev, 'f4').reshape(4, 4).T.copy()   # gl_mat layout
    else:
        fv.prev_view_proj = state.prev_vp if state.prev_vp is not None else fv.view_proj
    sc = frame.scene if frame.scene is not None else getattr(gscene, 'scene', None)
    if sc is not None:
        fv.targets.setdefault('scene_radius', float(getattr(sc, 'radius', 600.0)) * 1.5)
    edges = getattr(frame, 'edges', None)
    if edges is None:
        edges = fv.targets.get('edges')
    if edges is None and gpu is not None:
        edges = getattr(getattr(gpu, 'view', None), '_edges', None)
    fv.edges = edges
    specs = [s for s in (frame.scatter or getattr(sc, 'scatter', None) or []) if getattr(s, 'kind', 'grass') == 'grass']
    if not specs and gscene is not None:
        lk = gen_of(gscene)
        if lk != state.lawn_key:
            state.lawn = derive_lawn(gscene)
            state.lawn_key = lk
        if state.lawn is not None:
            specs = [state.lawn]
    fv.lawn = specs[0] if specs else None
    ctx = gpu.ctx if gpu is not None else None
    if specs and ctx is not None and tier.grass_blades:
        gk = (tuple(gen_of(s) for s in specs), tier.name, _veg_switches())
        if gk != state.grass_key:
            from .grass import GrassField
            if state.grass is not None:
                state.grass.release()
            state.grass = GrassField(ctx, specs[0], tier)
            state.grass_key = gk
        fv.grass = state.grass
    if specs and ctx is not None and tier.grass_cards:
        ck = (tuple(gen_of(s) for s in specs), tier.name, _veg_switches())
        if ck != state.cards_key:
            from .grass import CardField
            if state.cards is not None:
                state.cards.release()
            state.cards = CardField(ctx, specs[0], tier)
            state.cards_key = ck
        fv.cards = state.cards
    return fv
