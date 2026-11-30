"""Seam between CQ's Phase 0 contract (render_api.Frame, 8d28faf) and the passes (CP).

Passes read a `FrameView` built by `adapt(frame, state)` from a real
`render_api.Frame`.  This is the only module that knows the Frame field names, so a
contract change lands here, not in every pass.

What adapt() maps (render_api.Frame -> FrameView):
- view/proj/view_proj: Frame docs say "column-major for GL upload"; adapt() detects the
  layout from proj (row-major math has proj[3,2] == -1, GL layout has proj[2,3] == -1) and
  keeps row-major math matrices internally (uploaded with .T).
- eye -> cam_pos; near/far are recovered from proj; tier str -> tiers.Tier; time_s -> time,
  dt / frame_index / prev_view_proj are kept in `state` (Frame has no such fields: CQ request).
- jitter: Frame.jitter if non-zero, else Halton jitter when the tier uses TAA.
- Draw lists: frame.visible (mesh indices into frame.scene.meshes) + GPU buffers from
  frame.targets['mesh_buffers'][i] = (vbo, ibo) (denngl_scene, CQ) -> DrawItem; glass by
  material (key 'glass' / transmission > 0); pick_only meshes skipped.
- scatter (list[scene3d.ScatterSpec]) -> grass.GrassField, cached in `state`.
- sky str -> sky dict ('' / 'day' analytic clear; 'dusk' / 'overcast' -> CC0 HDRI).
World frame = Quick Y-up inches (errata E1).  `LocalGPU` stands in for gpu.py (not in 8d28faf).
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


class LocalGPU:
    """Minimal stand-in for CQ's gpu.py (not in the Phase 0 commit; plan section 3.3)."""

    def __init__(self, ctx):
        self.ctx = ctx
        self._programs = {}
        self.empty_vao = None
        self._white = None
        self._black_cube = None

    def program(self, vs: str, fs: str, defines: dict | None = None):
        key = (vs, fs, tuple(sorted((defines or {}).items())))
        p = self._programs.get(key)
        if p is None:
            p = self.ctx.program(vertex_shader=shader_source(vs, defines),
                                 fragment_shader=shader_source(fs, defines))
            self._programs[key] = p
        return p

    def fullscreen(self, prog):
        """Draw a fullscreen triangle with `prog` (attribute-less VAO)."""
        vao = self.ctx.vertex_array(prog, [])
        vao.render(mode=self.ctx.TRIANGLES, vertices=3)
        vao.release()

    def white_tex(self):
        if self._white is None:
            self._white = self.ctx.texture((1, 1), 4, b'\xff\xff\xff\xff')
        return self._white

    def release(self):
        for p in self._programs.values():
            p.release()
        self._programs.clear()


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


def set_uniform(prog, name, value):
    """Set a uniform if the program uses it (unused uniforms are optimised out)."""
    if name not in prog:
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


LocalFrame = FrameView   # older name used in the local pipeline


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


def as_math(m, gl_layout):
    a = np.asarray(m, 'f4').reshape(4, 4)
    return a.T.copy() if gl_layout else a.copy()


def detect_gl_layout(proj):
    p = np.asarray(proj, 'f4').reshape(4, 4)
    if abs(p[3, 2] + 1.0) < 1e-4 and abs(p[2, 3] + 1.0) > 1e-4:
        return False
    if abs(p[2, 3] + 1.0) < 1e-4 and abs(p[3, 2] + 1.0) > 1e-4:
        return True
    # ortho: translation in the last column (math) or last row (GL)
    return bool(np.abs(p[3, :3]).sum() > np.abs(p[:3, 3]).sum())


def near_far(proj):
    p = proj
    if abs(p[3, 3] - 1.0) < 1e-6:          # ortho
        a, b = p[2, 2], p[2, 3]
        return (b + 1) / a, (b - 1) / a
    a, b = p[2, 2], p[2, 3]
    return b / (a - 1.0), b / (a + 1.0)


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

    def end_frame(self, fv):
        self.prev_vp = fv.view_proj
        self.prev_t = fv.time
        self.frame_index += 1


def _is_glass(spec):
    key = str(getattr(spec, 'key', '') or '')
    return key == 'glass' or key.startswith('glass') or float(getattr(spec, 'transmission', 0.0) or 0.0) > 0.0


def draw_items(frame, state):
    scene = frame.scene
    bufs = (frame.targets or {}).get('mesh_buffers')
    if scene is None or not bufs:
        return [], []
    key = (id(scene), id(bufs), tuple(frame.visible or ()))
    if key == state.items_key:
        return state.items
    opaque, glass = [], []
    idx = frame.visible if frame.visible else range(len(scene.meshes))
    for i in idx:
        m = scene.meshes[i]
        if getattr(m, 'pick_only', False) or i not in bufs:
            continue
        vbo, ibo = bufs[i]
        spec = scene.materials.get(m.material)
        it = DrawItem(vbo, ibo, spec if spec is not None else {'key': m.material},
                      bmin=tuple(m.bmin), bmax=tuple(m.bmax), cast_shadow=not _is_glass(spec))
        (glass if spec is not None and _is_glass(spec) else opaque).append(it)
    state.items_key, state.items = key, (opaque, glass)
    return opaque, glass


def adapt(frame, state, ctx=None):
    """render_api.Frame -> FrameView (see module doc)."""
    from . import tiers
    from .base import taa_jitter
    from .sky_ibl import sun_color
    gl = detect_gl_layout(frame.proj)
    view, proj = as_math(frame.view, gl), as_math(frame.proj, gl)
    near, far = near_far(proj.astype('f8'))
    tier = tiers.tier(frame.tier or 'high')
    t = float(frame.time_s or 0.0)
    dt = (t - state.prev_t) if state.prev_t is not None and t > state.prev_t else 1.0 / 60.0
    sd = np.asarray(frame.sun_dir, 'f4')
    sd = sd / max(float(np.linalg.norm(sd)), 1e-6)
    scale = float(np.mean(frame.sun_color)) if frame.sun_color is not None else 1.0
    opaque, glass = draw_items(frame, state)
    fv = FrameView(int(frame.width), int(frame.height), view, proj, np.asarray(frame.eye, 'f4'),
                   float(near), float(far), sd, sun_color(sd[1]) * scale, tier, time=t, dt=float(dt),
                   frame_index=state.frame_index, opaque=opaque, glass=glass,
                   sky=sky_dict(frame.sky), fog_density=1.2e-5)
    fv.targets = frame.targets if frame.targets is not None else {}
    j = tuple(frame.jitter or (0.0, 0.0))
    fv.jitter = j if any(j) else (taa_jitter(state.frame_index, fv.width, fv.height) if tier.taa else (0.0, 0.0))
    fv.prev_view_proj = state.prev_vp if state.prev_vp is not None else fv.view_proj
    if frame.scene is not None:
        fv.targets.setdefault('scene_radius', float(getattr(frame.scene, 'radius', 600.0)) * 1.5)
    sc = [s for s in (frame.scatter or getattr(frame.scene, 'scatter', None) or []) if getattr(s, 'kind', 'grass') == 'grass']
    if sc and ctx is not None and tier.grass_blades:
        gk = (tuple(id(s) for s in sc), tier.name)
        if gk != state.grass_key:
            from .grass import GrassField
            if state.grass is not None:
                state.grass.release()
            state.grass = GrassField(ctx, sc[0], tier)
            state.grass_key = gk
        fv.grass = state.grass
    return fv
