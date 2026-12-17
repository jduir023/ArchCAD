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
    look: dict = field(default_factory=dict)      # look options (look_options(): contact, film, lights, glow, wet)
    night_k: float = 0.0              # 0 day .. 1 night (look.night_factor)
    lights_k: float = 0.0             # practical lights on (night_k unless the 'lights' option forces it)
    glow_k: float = 0.0               # window glow on (night_k unless 'window_glow' forces it)
    plights: list = field(default_factory=list)   # look.door_lights(scene): [(pos, out normal)]

    @property
    def view_proj(self):
        self._ensure_mats()
        return self._view_proj

    @property
    def jittered_proj(self):
        self._ensure_mats()
        return self._jittered_proj

    def _cache_mats(self):
        """Once per adapt() (or first read): view/proj products, inverses and the camera
        uniform dict.  Passes reuse these so a High frame is not 15x matrix multiplies
        and inverses.  Precision matches the previous properties (f4 products, f8 inverses)."""
        clear_gl_upload_cache()
        view = self.view
        proj = self.proj
        jx, jy = (float(self.jitter[0]), float(self.jitter[1])) if self.jitter else (0.0, 0.0)
        jp = proj.copy()
        col = 3 if abs(float(jp[3, 3]) - 1.0) < 1e-6 else 2
        sgn = 1.0 if col == 3 else -1.0
        jp[0, col] += sgn * jx
        jp[1, col] += sgn * jy
        self._jittered_proj = jp.astype('f4', copy=False) if jp.dtype == np.float32 else jp.astype('f4')
        self._view_proj = (proj @ view).astype('f4')
        self._jvp = (jp @ view).astype('f4')
        self._inv_view = np.linalg.inv(np.asarray(view, 'f8')).astype('f4')
        self._inv_jittered_proj = np.linalg.inv(np.asarray(jp, 'f8')).astype('f4')
        self._inv_view_proj = np.linalg.inv(np.asarray(self._view_proj, 'f8')).astype('f4')
        self._inv_jvp = np.linalg.inv(np.asarray(jp, 'f8') @ np.asarray(view, 'f8')).astype('f4')
        prev_attr = self.prev_view_proj
        prev = prev_attr if prev_attr is not None else self._view_proj
        self._camera_uniforms = {
            'u_view': view, 'u_view_proj': self._jvp, 'u_cur_view_proj': self._view_proj,
            'u_prev_view_proj': prev, 'u_cam_pos': tuple(float(x) for x in self.cam_pos),
            'u_screen': (float(self.width), float(self.height)),
            'u_fog_density': float(self.fog_density), 'u_fog_color': tuple(self.fog_color),
            'u_sun_dir': tuple(float(x) for x in self.sun_dir),
            'u_sun_color': tuple(float(x) for x in self.sun_color),
            'u_lod_bias': float(getattr(self, 'lod_bias', 0.0)),
        }
        self._mats_key = (id(view), id(proj), (jx, jy), id(prev_attr) if prev_attr is not None else 0)

    def _ensure_mats(self):
        j = tuple(self.jitter) if self.jitter else (0.0, 0.0)
        prev = self.prev_view_proj
        key = (id(self.view), id(self.proj), j, id(prev) if prev is not None else 0)
        if getattr(self, '_mats_key', None) != key:
            self._cache_mats()

    @property
    def jittered_view_proj(self):
        self._ensure_mats()
        return self._jvp

    @property
    def inv_view(self):
        self._ensure_mats()
        return self._inv_view

    @property
    def inv_jittered_proj(self):
        self._ensure_mats()
        return self._inv_jittered_proj

    @property
    def inv_view_proj(self):
        self._ensure_mats()
        return self._inv_view_proj

    @property
    def inv_jittered_view_proj(self):
        self._ensure_mats()
        return self._inv_jvp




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


_GL_UPLOAD_CACHE = {}


def clear_gl_upload_cache():
    """Drop the per-frame gl_mat / ndarray upload cache (called from _cache_mats)."""
    _GL_UPLOAD_CACHE.clear()


def gl_mat(m):
    """numpy row-major 4x4/3x3 -> bytes in GLSL column-major order.

    Identical array objects reuse the same bytes within a frame: each camera
    matrix is uploaded to many passes, and static item.model is uploaded in
    prepass + opaque.  Keyed by object identity only (no checksum: that
    allocated on every draw and lost the win).  The cache is cleared in
    _cache_mats each adapt(), so a new frame never sees a stale entry.
    In-place writes of a cached array in the same frame are not expected.
    """
    hit = _GL_UPLOAD_CACHE.get(id(m))
    if hit is not None and hit[0] is m:
        return hit[1]
    buf = np.ascontiguousarray(np.asarray(m, 'f4').T).tobytes()
    _GL_UPLOAD_CACHE[id(m)] = (m, buf)
    return buf


def ndarray_upload_bytes(value):
    """tobytes() for a non-matrix uniform array, cached like gl_mat."""
    hit = _GL_UPLOAD_CACHE.get(id(value))
    if hit is not None and hit[0] is value:
        return hit[1]
    buf = np.ascontiguousarray(value, dtype='f4').tobytes()
    _GL_UPLOAD_CACHE[id(value)] = (value, buf)
    return buf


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
        u.write(ndarray_upload_bytes(value))
    else:
        u.value = value
    return True


SKY_PRESETS = {
    '': {'turbidity': 2.6}, 'day': {'turbidity': 2.4}, 'clear': {'turbidity': 2.2},
    'hazy': {'turbidity': 5.0},
    'dusk': {'hdri': 'qwantani_dusk_2_puresky_2k.hdr', 'turbidity': 3.0, 'hdri_intensity': 0.5,
             'intensity': 0.4, 'zenith': (0.30, 0.36, 0.62, 1.0)},     # r5: darker toward the zenith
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
        fade = ground_fade_radius(hs, cx, cz, site_metrics(getattr(gscene, 'scene', None)))
        opaque.insert(0, DrawItem(g.vbo, g.ibo, spec, bmin=(cx - hs, y, cz - hs), bmax=(cx + hs, y, cz + hs),
                                  cast_shadow=False, ground_fade=(cx, cz, fade, 1.0)))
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


# -- site scale (task 8.3): the look follows what the owner drew, shed .. 80 x 60 ft, 1-2 stories,
# several buildings, roof or not.  Every size-dependent knob reads site_metrics() / site_scale().
SITE_SKIP_KINDS = ('foliage', 'bark', 'glass', 'grass', 'soil', 'dirt')
SITE_REF_HEIGHT_IN = 336.0        # wren test house (ground to ridge): the reference the look was tuned on
SITE_CLUSTER_GAP_IN = 60.0        # boxes closer than 5 ft belong to the same building


def site_metrics(sc):
    """Plan extent of the drawn structures (not the ground, trees or glass) in the Quick frame
    (x, y up, z): {'cx', 'cz', 'hx', 'hz', 'radius', 'gy', 'height', 'buildings', 'footprint_ft2',
    'roof'} or None.  Cached on the scene object."""
    if sc is None:
        return None
    c = getattr(sc, '_cp_site', None)
    if c is not None and c[0] == len(getattr(sc, 'meshes', []) or []):
        return c[1]
    boxes, roof, pts = [], False, []
    for m in getattr(sc, 'meshes', []) or []:
        if getattr(m, 'pick_only', False):
            continue
        kind = str(getattr(m, 'material', '') or '').partition(':')[0]
        if kind in SITE_SKIP_KINDS:
            continue
        lo, hi = np.asarray(m.bmin, 'f8'), np.asarray(m.bmax, 'f8')
        if not np.all(np.isfinite(lo)) or not np.any(hi - lo):
            continue
        roof = roof or kind in ('shingle', 'metalroof', 'membrane')
        boxes.append((lo, hi))
        v = getattr(m, 'verts', None)
        ix = getattr(m, 'index', None)
        if v is not None and len(v) and ix is not None and len(ix) >= 3:
            pts.append(_edge_samples(np.asarray(v, 'f4').reshape(len(v), -1)[:, :3],
                                     np.asarray(ix, np.int64).reshape(-1, 3)))
    out = None
    if boxes:
        lo = np.min([b[0] for b in boxes], axis=0)
        hi = np.max([b[1] for b in boxes], axis=0)
        g = getattr(sc, 'ground', None)
        gy = float(g.get('z', lo[1])) if isinstance(g, dict) else float(lo[1])
        gy = min(gy, float(lo[1])) if gy > hi[1] else gy
        groups = _vertex_clusters(np.concatenate(pts), gy) if pts else None
        if groups is not None:
            foot = sum(float((h[0] - l[0]) * (h[1] - l[1])) for l, h in groups) / 144.0
            hx, hz = float(hi[0] - lo[0]) * 0.5, float(hi[2] - lo[2]) * 0.5
            out = {'cx': float(lo[0] + hi[0]) * 0.5, 'cz': float(lo[2] + hi[2]) * 0.5, 'hx': hx, 'hz': hz,
                   'radius': math.hypot(hx, hz), 'gy': gy, 'height': max(float(hi[1]) - gy, 1.0),
                   'buildings': len(groups), 'footprint_ft2': foot, 'roof': bool(roof)}
            try:
                sc._cp_site = (len(getattr(sc, 'meshes', []) or []), out)
            except Exception:
                pass
            return out
        # no vertex data: union-find over plan boxes of the tall parts (>= 6 ft above the ground)
        tall = [(b[0], b[1]) for b in boxes if float(b[1][1]) - gy >= 72.0]
        parent = list(range(len(tall)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for i in range(len(tall)):
            for j in range(i + 1, len(tall)):
                a, b = tall[i], tall[j]
                if (a[0][0] - SITE_CLUSTER_GAP_IN <= b[1][0] and b[0][0] - SITE_CLUSTER_GAP_IN <= a[1][0]
                        and a[0][2] - SITE_CLUSTER_GAP_IN <= b[1][2] and b[0][2] - SITE_CLUSTER_GAP_IN <= a[1][2]):
                    parent[find(i)] = find(j)
        groups = {}
        for i, b in enumerate(tall):
            r = find(i)
            gl, gh = groups.get(r, (b[0], b[1]))
            groups[r] = (np.minimum(gl, b[0]), np.maximum(gh, b[1]))
        foot = sum(float((h[0] - l[0]) * (h[2] - l[2])) for l, h in groups.values()) / 144.0
        hx, hz = float(hi[0] - lo[0]) * 0.5, float(hi[2] - lo[2]) * 0.5
        out = {'cx': float(lo[0] + hi[0]) * 0.5, 'cz': float(lo[2] + hi[2]) * 0.5, 'hx': hx, 'hz': hz,
               'radius': math.hypot(hx, hz), 'gy': gy, 'height': max(float(hi[1]) - gy, 1.0),
               'buildings': len(groups), 'footprint_ft2': foot, 'roof': bool(roof)}
    try:
        sc._cp_site = (len(getattr(sc, 'meshes', []) or []), out)
    except Exception:
        pass
    return out


def _edge_samples(v, tri, step=18.0):
    """Points every `step` in along every triangle edge (CAD quads only have corner vertices)."""
    a = v[tri].astype('f8')                                   # (n, 3, 3)
    e0, e1 = a, np.roll(a, -1, axis=1)
    e0, e1 = e0.reshape(-1, 3), e1.reshape(-1, 3)
    k = np.clip(np.ceil(np.linalg.norm(e1 - e0, axis=1) / step), 1, 400).astype(np.int64)
    r = np.repeat(np.arange(len(k)), k)
    t = (np.arange(int(k.sum())) - np.repeat(np.cumsum(k) - k, k)) / np.repeat(k, k)
    return e0[r] + (e1[r] - e0[r]) * t[:, None]


def _vertex_clusters(p, gy, cell=24.0):
    """Buildings = connected groups of the tall (>= 6 ft above ground) vertices on a 2 ft plan
    grid dilated by 2 cells (parts < ~5 ft apart join).  Meshes are per material, so one mesh
    can hold the gables of every building: boxes cannot separate them, vertices can.
    -> [(plan min (x, z), plan max (x, z))] or None when nothing is tall."""
    q = p[p[:, 1] - gy >= 72.0][:, [0, 2]].astype('f8')
    if not len(q):
        return None
    o = q.min(0)
    ij = np.floor((q - o) / cell).astype(np.int64) + 2
    n = ij.max(0) + 3
    if int(n[0]) * int(n[1]) > 4_000_000:          # huge site: one group (bounded work)
        return [(q.min(0), q.max(0))]
    occ = np.zeros((int(n[0]), int(n[1])), bool)
    occ[ij[:, 0], ij[:, 1]] = True
    dil = occ.copy()
    for di in range(-2, 3):
        for dj in range(-2, 3):
            dil |= np.roll(np.roll(occ, di, 0), dj, 1)
    lab = np.zeros(dil.shape, np.int32)
    k = 0
    for s in zip(*np.nonzero(dil)):
        if lab[s]:
            continue
        k += 1
        st = [s]
        lab[s] = k
        while st:
            a, b = st.pop()
            for c in ((a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)):
                if 0 <= c[0] < dil.shape[0] and 0 <= c[1] < dil.shape[1] and dil[c] and not lab[c]:
                    lab[c] = k
                    st.append(c)
    pl = lab[ij[:, 0], ij[:, 1]]
    return [(q[pl == g].min(0), q[pl == g].max(0)) for g in range(1, k + 1) if np.any(pl == g)]


def site_scale(site):
    """Height scale vs the reference house, clamped 0.5 .. 1.6 (1.0 without a site)."""
    if not site:
        return 1.0
    return min(max(float(site['height']) / SITE_REF_HEIGHT_IN, 0.5), 1.6)


def lawn_dirt_in(site):
    """Worn-dirt strip width: drip / splash zone grows with the eave height (shed ~11 in,
    reference house 16 in, two stories ~19 in), 10 .. 24 in."""
    return min(max(LAWN_DIRT_IN * math.sqrt(site_scale(site)), 10.0), 24.0)


def lawn_rect(site, half_ft=(35.0, 70.0)):
    """(cx, cz, hx, hz) of the mown lawn in the Quick frame: the site's plan box grown by a margin
    of half its larger side (30 .. 60 ft, half_ft[1] - 10 ft cap), at least half_ft[0] each way."""
    m = min(max(0.5 * max(site['hx'], site['hz']), 360.0), max(360.0, (half_ft[1] - 10.0) * 12.0))
    lo = half_ft[0] * 12.0
    return site['cx'], site['cz'], max(site['hx'] + m, lo), max(site['hz'] + m, lo)


def ground_fade_radius(hs, cx, cz, site):
    """Ground-quad fog fade radius (pbr.frag fades over 0.45 .. 0.95 x it), task 8.4: the fade
    starts at least 60 ft past the far corner of the mown lawn, so a big or spread plan never has
    its yard fogged; never past the quad edge (0.95 x <= the quad's half size)."""
    if not site:
        return float(hs)
    lx, lz, hx, hz = lawn_rect(site)
    reach = math.hypot(abs(lx - cx) + hx, abs(lz - cz) + hz) + 720.0
    return float(min(max(hs, reach / 0.45), hs / 0.95))


def edge_band_in(hx, hz):
    """Unmown border band: 4% of the lawn's shorter half side, 24 .. 60 in."""
    return min(max(0.04 * min(hx, hz), 24.0), 60.0)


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

    Lawn = the drawn site's plan box grown by lawn_rect()'s margin (task 8.3; a square around the
    scene centre from the scene radius, clamped to `half_ft`, when nothing is drawn), minus the plan footprint of every mesh that reaches the ground (house, slabs,
    drives, decks).  params['card_poly'] = a larger square for the grass-card ring.
    Returns None when the ground is not a grass material."""
    if not _is_lawn(spec):
        return None
    from scene3d import ScatterSpec
    cx, gy, cz = float(gi.get('cx', 0.0)), float(gi.get('y', 0.0)), float(gi.get('cz', 0.0))
    gsize = float(gi.get('size', 4000.0)) / 2.0
    site = site_metrics(sc)
    if site is not None:                   # task 8.3: lawn follows the drawn site (size + shape)
        lx, lz, hx, hz = lawn_rect(site, half_ft)
        hx, hz = min(hx, gsize), min(hz, gsize)
    else:
        r_ft = float(getattr(sc, 'radius', 600.0)) / 12.0
        lx, lz = cx, cz
        hx = hz = min(min(max(r_ft * 1.5 + 15.0, half_ft[0]), half_ft[1]) * 12.0, gsize)
    px, py = lx, __import__('quick_frame').plan_y(lz)   # world (x, y, z) -> plan
    card = min(max(card_ft * 12.0, max(hx, hz) + 360.0), gsize)
    rects = []
    for m in getattr(sc, 'meshes', []) or []:
        if getattr(m, 'pick_only', False):
            continue
        lo, hi = m.bmin, m.bmax
        if float(lo[1]) > gy + 30.0 and not (str(getattr(m, 'part', '')) == 'floor' and float(lo[1]) <= gy + 60.0):
            continue                          # above the lawn (roof, eaves); a raised floor still shades it (QB-15v)
        rects.append(__import__('quick_frame').plan_rect(lo, hi, 2.0))
    sq = lambda h: [(px - h, py - h), (px + h, py - h), (px + h, py + h), (px - h, py + h)]
    lawn_poly = [(px - hx, py - hz), (px + hx, py - hz), (px + hx, py + hz), (px - hx, py + hz)]
    plan_z = gy + 0.05                       # ground quad sits at z - 0.05
    params = {'exclude_rects': np.asarray(rects, 'f8').reshape(-1, 4), 'card_poly': sq(card),
              'derived': True, 'height_in': LAWN_HEIGHT_IN, 'dirt_margin_in': lawn_dirt_in(site),
              'edge_band_in': edge_band_in(hx, hz),
              'width_in': LAWN_WIDTH_IN, 'mown': True,
              'mow_stripe_in': LAWN_MOW_STRIPE[0], 'mow_stripe_amp': LAWN_MOW_STRIPE[1]}
    _qb_yard(params, sc, gy)
    return ScatterSpec(kind='grass', ground_poly=tuple(lawn_poly), exclude_polys=(), z=plan_z,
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
    from .look import dusk_sun, dusk_sun_color
    sky_name = getattr(frame, 'sky', '')
    sd = np.asarray(dusk_sun(frame.sun_dir, sky_name), 'f4')       # r5: real low sun at dusk
    sd = sd / max(float(np.linalg.norm(sd)), 1e-6)
    scale = float(np.mean(frame.sun_color)) / SUN_COLOR_DAY_MEAN if frame.sun_color is not None else 1.0
    if not math.isfinite(scale):
        scale = 1.0
    gscene = getattr(gpu, 'scene', None) if gpu is not None else None
    opaque, glass = draw_items(gscene, state)
    fv = FrameView(int(frame.width), int(frame.height), view, proj, np.asarray(frame.eye, 'f4'),
                   float(near), float(far), sd, np.asarray(dusk_sun_color(sun_color(sd[1]) * scale, sky_name), 'f4'),
                   tier, time=t, dt=float(dt),
                   frame_index=fidx, opaque=opaque, glass=glass,
                   sky=sky_dict(frame.sky), fog_density=HAZE_DENSITY)
    fv.scene_gen = gen_of(gscene) if gscene is not None else None
    fv.targets = frame.targets if frame.targets is not None else {}
    from .look import look_options
    fv.look = look_options(fv.targets, gpu)
    if fv.look.get('wet', 0.0) > 0.0:                # r5: after-rain light, the wet sky reflections read
        from .look import WET_SUN_DIM
        fv.sun_color = (fv.sun_color * (1.0 - WET_SUN_DIM * float(fv.look['wet']))).astype('f4')
        from .look import wet_sky_grade
        fv.sky = dict(fv.sky, grey=wet_sky_grade(fv.look['wet']))   # r6: overcast after rain, not blue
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
    from .look import night_factor, door_lights, _mode_k
    fv.night_k = night_factor(sd, getattr(frame, 'sky', ''))
    if str(getattr(frame, 'sky', '') or '').lower() == 'dusk':   # r8: darker dusk sky background (eye-level sky < day)
        from .look import sky_bg
        fv.sky = dict(fv.sky, bg=sky_bg('dusk', fv.look))
    if fv.night_k > 0.0:                              # r6: dusk ambient fill (IBL only, not the sky background)
        from .look import dusk_fill
        f = dusk_fill(fv.night_k, fv.look)
        if f != 1.0:
            fv.sky = dict(fv.sky, ibl_intensity=float(fv.sky.get('ibl_intensity', 1.0)) * f)
    from .look import horizon_ring                   # r10: distant horizon (sky pass background only)
    fv.sky = dict(fv.sky, horizon=horizon_ring(getattr(frame, 'sky', ''), fv.look.get('wet', 0.0), fv.night_k, fv.look))
    fv.lights_k = _mode_k(fv.look.get('lights'), fv.night_k)
    fv.glow_k = _mode_k(fv.look.get('window_glow'), fv.night_k)
    fv.plights = door_lights(sc) if (sc is not None and fv.lights_k > 0.0) else []
    edges = getattr(frame, 'edges', None)
    if edges is None:
        edges = fv.targets.get('edges')
    if edges is None and gpu is not None:
        edges = getattr(getattr(gpu, 'view', None), '_edges', None)
    fv.edges = edges
    from .veg_lib.stage import display_key
    fv.display = display_key(frame, gpu)            # 'shaded' | 'clay' | 'lines'
    fv.targets['display'] = fv.display
    specs = [s for s in (frame.scatter or getattr(sc, 'scatter', None) or []) if getattr(s, 'kind', 'grass') == 'grass']
    if not specs and gscene is not None:
        lk = gen_of(gscene)
        if lk != state.lawn_key:
            state.lawn = derive_lawn(gscene)
            state.lawn_key = lk
        if state.lawn is not None:
            specs = [state.lawn]
    if fv.display != 'shaded':                       # Clay / Hidden lines: no blades, cards or dirt mask
        specs = []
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
    from .look import practical_uniforms
    fv._cache_mats()
    fv.pl_uniforms = practical_uniforms(fv.plights, fv.lights_k)
    if sc is not None:
        if 'scene_radius' not in fv.targets:
            fv.targets['scene_radius'] = float(getattr(sc, 'radius', 600.0)) * 1.5
        if 'site' not in fv.targets:
            fv.targets['site'] = site_metrics(sc)
    return fv
