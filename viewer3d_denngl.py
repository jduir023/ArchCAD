"""DennGL 3D view (CQ-14 Phase 1): QOpenGLWidget + moderngl, runtime GLSL 330.

Opt-in only until Phase 5: the dialog builds this view when
``DENNCAD_RENDERER=denngl`` (viewer3d.Viewer3DDialog._make_view).

* DennGLWidget is a viewer3d.Viewer3DWidget (same camera dict, menus, filters,
  walk and Save Image) with a child QOpenGLWidget canvas. The canvas is also
  ``self._quick`` so edit3d, the dialog sizing and the pick harness address
  it exactly as they address the Quick view.
* Scene: scene3d.build_scene (Quick Y-up frame) -> denngl_scene.GpuScene.
* Camera: scene3d.camera_params; ray_at / pick_at use the same numbers, so a
  click and the drawn pixel agree (pick = scene3d.cpu_pick on the CPU).
* Forward pass: sky gradient + sun, Lambert / Blinn-GGX-lite PBR-ready shading
  (base colour x albedo map, roughness, metalness, opacity), ACES tonemap.
  The forward pass draws no shadows; cascaded shadows come from CP's passes
  (denngl_passes.ShadowCSMPass), which plug in through denngl_passes.PASS_ORDER
  and read a render_api.Frame.
* Phase 2 (CP, CQ 2:58 PM): when the passes set up, they draw the whole frame
  and the forward pass is skipped; if any pass fails to set up, compile or run,
  every pass is released and the forward pass draws (this frame and after).
  render_image / save_png run the same passes, so Save Image matches the screen.
  scene3d.Scene.scatter is filled from the ground at build (runtime only).
* Any GL failure (no 3.3 context, shader compile, a draw error) emits
  ``failed(reason)`` once; the dialog swaps in Classic 3D.
  ``DENNCAD_DENNGL_FAIL`` forces that path: '1'/'construct' (on build),
  'init' (in initializeGL), 'paint' (first paintGL).

Nothing here writes QSettings or the registry.  One cache directory is written, by CP's
passes, not by this module: the IBL bake cache, denngl_passes/ibl_cache.py, at
%LOCALAPPDATA%\\DennTech\\DennCad\\ibl\\<version-hash>\\ (async .npz writes; rebuilt when
missing or corrupt; off with DENNCAD_IBL_CACHE=0, and off in tests unless the run proves
isolation).  Qt / GL driver shader caches are outside DennCad's control.
"""
from __future__ import annotations

import logging
import math
import os
import time

import numpy as np

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap, QSurfaceFormat
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QVBoxLayout

import gpu
import viewer3d as v3
from denngl_scene import GpuScene, hex_rgb
from render_api import Frame
from scene3d import build_scene, camera_params, cpu_pick, sun_params, to_quick

LOG = logging.getLogger('denncad.denngl')

ENV_FAIL = 'DENNCAD_DENNGL_FAIL'


def denngl_available():
    """(ok, why) without making a context: moderngl/glcontext importable and
    not forced off. The real check is initializeGL (GL >= 3.3)."""
    if os.environ.get('QT_QPA_PLATFORM', '').strip().lower() == 'offscreen':
        return False, 'offscreen platform (no GL window)'
    return gpu.moderngl_available()


def _fail_mode():
    v = os.environ.get(ENV_FAIL, '').strip().lower()
    if v in ('1', 'true', 'yes', 'construct'):
        return 'construct'
    return v if v in ('init', 'paint') else ''


# ── matrices (row-major numpy; upload .T for GL column-major) ─────────────────

def look_at(eye, target, up):
    eye = np.asarray(eye, np.float64)
    f = np.asarray(target, np.float64) - eye
    f /= (np.linalg.norm(f) or 1.0)
    s = np.cross(f, np.asarray(up, np.float64))
    s /= (np.linalg.norm(s) or 1.0)
    u = np.cross(s, f)
    m = np.identity(4)
    m[0, :3], m[1, :3], m[2, :3] = s, u, -f
    m[0, 3], m[1, 3], m[2, 3] = -s @ eye, -u @ eye, f @ eye
    return m


def perspective(fovy_deg, aspect, near, far):
    t = 1.0 / math.tan(math.radians(fovy_deg) / 2.0)
    m = np.zeros((4, 4))
    m[0, 0] = t / max(1e-6, aspect)
    m[1, 1] = t
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = 2.0 * far * near / (near - far)
    m[3, 2] = -1.0
    return m


def orthographic(half_w, half_h, near, far):
    m = np.identity(4)
    m[0, 0] = 1.0 / max(1e-6, half_w)
    m[1, 1] = 1.0 / max(1e-6, half_h)
    m[2, 2] = -2.0 / (far - near)
    m[2, 3] = -(far + near) / (far - near)
    return m


def camera_matrices(cam, w, h, aspect=None):
    """(view, proj, cp) for the camera dict at widget size w x h (logical px).

    ``aspect`` overrides w/h for off-size renders (render_image) while keeping
    the widget's field of view.
    """
    w, h = max(1, int(w)), max(1, int(h))
    cp = camera_params(cam, w, h)
    view = look_at(cp['eye'], cp['target'], cp['up'])
    a = float(aspect) if aspect else w / float(h)
    if cp['ortho']:
        mag = max(1e-6, float(cp['mag']))
        hh = (h / 2.0) / mag
        proj = orthographic(hh * a, hh, cp['near'], cp['far'] + 8000.0)
    else:
        proj = perspective(cp['fov'], a, cp['near'], cp['far'])
    return view, proj, cp


def gl_mat(m):
    """Row-major 4x4 -> column-major float32 bytes-ready array."""
    return np.ascontiguousarray(np.asarray(m, np.float32).T)


# ── shaders ───────────────────────────────────────────────────────────────────

MESH_VS = """
#version 330
uniform mat4 u_vp;
in vec3 in_pos;
in vec3 in_nrm;
in vec2 in_uv;
out vec3 v_pos;
out vec3 v_nrm;
out vec2 v_uv;
void main() {
    v_pos = in_pos;
    v_nrm = in_nrm;
    v_uv = in_uv;
    gl_Position = u_vp * vec4(in_pos, 1.0);
}
"""

MESH_FS = """
#version 330
uniform vec3 u_eye;
uniform vec3 u_view_dir;
uniform bool u_ortho;
uniform vec3 u_sun_dir;
uniform vec3 u_sun_col;
uniform vec3 u_fill_dir;
uniform vec3 u_fill_col;
uniform vec3 u_sky_top;
uniform vec3 u_sky_hor;
uniform vec3 u_gnd_col;
uniform vec3 u_ambient;
uniform vec3 u_fog;
uniform float u_fog_dist;
uniform float u_probe;
uniform float u_exposure;
uniform vec3 u_base;
uniform float u_rough;
uniform float u_metal;
uniform float u_opacity;
uniform vec3 u_emissive;
uniform bool u_has_albedo;
uniform sampler2D u_albedo;
uniform bool u_ground;
uniform vec3 u_ground_c;
uniform float u_ground_r;
uniform bool u_flat;
in vec3 v_pos;
in vec3 v_nrm;
in vec2 v_uv;
out vec4 f_color;

vec3 to_lin(vec3 c) { return pow(max(c, 0.0), vec3(2.2)); }
vec3 aces(vec3 x) {
    return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0);
}

void main() {
    vec3 N = normalize(v_nrm);
    vec3 V = u_ortho ? -u_view_dir : normalize(u_eye - v_pos);
    if (dot(N, V) < 0.0) {
        if (!u_ground) discard;      // two-sided meshes: keep the side facing us
        N = -N;
    }
    vec3 base = to_lin(u_base);
    if (u_has_albedo) base *= to_lin(texture(u_albedo, v_uv).rgb);
    float alpha = u_opacity;
    if (u_ground) {
        float r = length(v_pos.xz - u_ground_c.xz) / max(1.0, u_ground_r);
        float t = clamp((r - 0.45) / 0.5, 0.0, 1.0);
        alpha *= 1.0 - t * t * (3.0 - 2.0 * t);
    }
    if (u_flat) {
        float ndl = max(dot(N, normalize(vec3(0.3, 0.8, 0.5))), 0.0);
        f_color = vec4(pow(base * (0.72 + 0.28 * ndl), vec3(1.0 / 2.2)), alpha);
        return;
    }
    vec3 L = normalize(u_sun_dir);
    float ndl = max(dot(N, L), 0.0);
    float rough = clamp(u_rough, 0.04, 1.0);
    vec3 H = normalize(L + V);
    float ndh = max(dot(N, H), 0.0);
    float a2 = rough * rough * rough * rough;
    float d = ndh * ndh * (a2 - 1.0) + 1.0;
    float D = a2 / (3.14159 * d * d + 1e-5);
    vec3 F0 = mix(vec3(0.04), base, u_metal);
    float vdh = max(dot(V, H), 0.0);
    vec3 F = F0 + (1.0 - F0) * pow(1.0 - vdh, 5.0);
    float k = (rough + 1.0) * (rough + 1.0) / 8.0;
    float ndv = max(dot(N, V), 1e-3);
    float G = (ndv / (ndv * (1.0 - k) + k)) * (ndl / (ndl * (1.0 - k) + k));
    vec3 spec = D * F * G / max(4.0 * ndv * ndl, 1e-3);
    vec3 kd = (1.0 - F) * (1.0 - u_metal);
    vec3 sun = (kd * base / 3.14159 + spec) * u_sun_col * ndl * 3.14159;
    float hemi = N.y * 0.5 + 0.5;
    vec3 sky_amb = mix(to_lin(u_gnd_col), mix(to_lin(u_sky_hor), to_lin(u_sky_top), 0.5), hemi);
    vec3 amb = (sky_amb * u_probe * 0.55 + to_lin(u_ambient)) * base * (1.0 - u_metal * 0.6);
    float fl = max(dot(N, normalize(u_fill_dir)), 0.0);
    vec3 fill = kd * base * u_fill_col * fl * 0.35;
    vec3 col = sun + amb + fill + u_emissive;
    float dist = length(v_pos - u_eye);
    float fogk = 1.0 - exp(-max(0.0, dist - u_fog_dist * 0.25) / max(1.0, u_fog_dist));
    col = mix(col, to_lin(u_fog), clamp(fogk, 0.0, 0.85));
    col = aces(col * u_exposure);
    f_color = vec4(pow(col, vec3(1.0 / 2.2)), alpha);
}
"""

SKY_VS = """
#version 330
out vec2 v_ndc;
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2) * 2.0 - 1.0;
    v_ndc = p;
    gl_Position = vec4(p, 0.0, 1.0);
}
"""

SKY_FS = """
#version 330
uniform mat4 u_inv_vp;
uniform vec3 u_eye;
uniform vec3 u_view_dir;
uniform bool u_ortho;
uniform vec3 u_sky_top;
uniform vec3 u_sky_hor;
uniform vec3 u_fog;
uniform vec3 u_gnd_bot;
uniform vec3 u_sun_dir;
uniform vec3 u_sun_col;
uniform bool u_flat;
uniform vec3 u_flat_col;
in vec2 v_ndc;
out vec4 f_color;
void main() {
    if (u_flat) { f_color = vec4(u_flat_col, 1.0); return; }
    vec4 p = u_inv_vp * vec4(v_ndc, 1.0, 1.0);
    vec3 dir = u_ortho ? u_view_dir : normalize(p.xyz / p.w - u_eye);
    float y = dir.y;
    vec3 c;
    if (y >= 0.0) {
        float t = pow(clamp(y, 0.0, 1.0), 0.45);
        c = mix(u_sky_hor, u_sky_top, t);
        float haze = exp(-pow(y / 0.10, 2.0));
        c = mix(c, u_fog, 0.45 * haze);
        float s = max(dot(dir, normalize(u_sun_dir)), 0.0);
        c += u_sun_col * (pow(s, 900.0) * 1.5 + pow(s, 12.0) * 0.08);
    } else {
        float g = pow(clamp(-y, 0.0, 1.0), 0.6);
        c = mix(u_fog, u_gnd_bot, g);
    }
    f_color = vec4(clamp(c, 0.0, 1.0), 1.0);
}
"""


def _set(prog, name, value):
    if _has_uniform(prog, name):
        prog[name].value = value


def _has_uniform(prog, name):
    names = getattr(prog, '_dg_names', None)
    if names is None:
        names = frozenset(prog)      # Program has no __contains__: cache the member names
        try:
            prog._dg_names = names
        except AttributeError:
            pass
    return name in names


def _setm(prog, name, m):
    if _has_uniform(prog, name):
        prog[name].write(gl_mat(m).tobytes())


def _ground_scatter(scene):
    """Scene.scatter from the ground (CP's derive, runtime only: never saved)."""
    try:
        from denngl_passes.frame_view import scene_scatter
        return list(scene_scatter(scene))
    except Exception:
        LOG.exception('DennGL scatter from ground failed; no grass')
        return []


def _still_frames(tier):
    """Frames render_image accumulates (CP: jittered TAA frames, like the screen)."""
    try:
        from denngl_passes import still_frames
        return max(1, int(still_frames(tier)))
    except Exception:
        return 1


class GpuHandle:
    """What a DennGL pass gets in setup(): the context and the view."""

    def __init__(self, view):
        self.view = view

    @property
    def ctx(self):
        return self.view._ctx

    @property
    def scene(self):
        return self.view._gpu_scene

    @property
    def tier(self):
        return self.view._tier

    @property
    def settings(self):
        return gpu.settings(self.view._tier)


# ── the canvas ────────────────────────────────────────────────────────────────

class DennGLCanvas(QOpenGLWidget):
    """The QOpenGLWidget; all state lives on the owning DennGLWidget."""

    def __init__(self, view, samples=4):
        super().__init__(view)
        self._view = view
        fmt = QSurfaceFormat()
        fmt.setVersion(3, 3)
        fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
        fmt.setDepthBufferSize(24)
        fmt.setStencilBufferSize(8)
        fmt.setSamples(int(samples))
        fmt.setSwapInterval(1)
        self.setFormat(fmt)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMouseTracking(True)

    def initializeGL(self):
        self._view._gl_init()

    def resizeGL(self, w, h):
        self._view._gl_resize(w, h)

    def paintGL(self):
        self._view._gl_paint()


# ── the widget ──────────────────────────────────────────────────────────────────

class DennGLWidget(v3.Viewer3DWidget):
    """Viewer3DWidget drawn by DennGL. Same state, menus and camera as Quick."""
    # cq-walk9: the 3D is no longer a mirror of the plan, so a drag right turns the
    # house the same way on screen as before (quick_frame).
    ORBIT_SIGN = -1.0

    failed = Signal(str)
    picked = Signal('QVariantMap')

    renderer_name = 'denngl'
    DEADZONE_PX = 4.0
    FRAME_W = 0.60
    FRAME_H = 0.80
    FRAME_DIST = 1.5
    LOW_VIEWS = {'Corner': 0.36, 'Front': 0.16, 'Left': 0.18, 'Right': 0.18, 'Rear': 0.18}
    _SITE_MATS = frozenset(('ground', 'tree', 'shrub', 'trunk', 'vehicle'))

    def __init__(self, parent=None, tier=None):
        super().__init__(parent)
        self._failed = False
        self._fail_reason = ''
        self._ctx = None
        self._gl_info = {}
        self._tier = gpu.forced_tier() or (tier if tier in gpu.QUALITY_TIERS else 'high')
        self._tier_forced = bool(gpu.forced_tier() or tier in gpu.QUALITY_TIERS)
        self._progs = {}
        self._sky_vao = None
        self._fbo = None
        self._fbo_key = None
        self._cur_fbo = None
        self._gpu_scene = None
        self._passes = None
        self._pass_ms = {}
        self._forward_only = False      # passes failed: forward pass draws
        self._pass_fail = ''
        self._frame_index = 0
        self._frames = 0
        self._frame_ms = 0.0
        self._fps_ema = 0.0
        self._last_paint_t = None
        self._draws = 0
        self._t0 = time.perf_counter()
        self._reset_scene_state()
        self.selection = None
        self._msaa_req = int(gpu.settings(self._tier)['msaa'])
        canvas = DennGLCanvas(self, samples=self._msaa_req)
        self._canvas = canvas
        self._quick = canvas          # same handle Quick exposes (edit3d, harness, sizing)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(canvas)
        canvas.installEventFilter(self)
        self._fresh_keys = frozenset(vars(self)) | {'_fresh_keys'}
        if _fail_mode() == 'construct':
            self._fail(f'forced failure ({ENV_FAIL}=construct)')

    def _reset_scene_state(self):
        self._prev_vp_gl = None
        self._prev_frame_t = None
        self._sync_pending = False
        self._geo_key = None
        self._scene = None
        self._uploaded_n = 0
        self._shell_sent = False
        self._house_push_fc = None
        self._pending_keys = None
        self._staged = False
        self.build_ms = 0.0
        self._warm_stage = 4          # no QML warm stages; mainwindow reads this

    # -- model -----------------------------------------------------------------
    def recycle(self):
        """Reset to a just-built view for the next drawing, keeping the GL
        context. Returns self."""
        import warnings
        for sig in (self.failed, self.menu_requested, self.picked):
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore', RuntimeWarning)
                    sig.disconnect()
            except (TypeError, RuntimeError):
                pass
        if getattr(self, '_walk', False):
            try:
                self.set_walk(False)
            except Exception:
                pass
        for k in [k for k in vars(self) if k not in self._fresh_keys]:
            delattr(self, k)
        self._init_state()
        self._reset_scene_state()
        self._failed = False
        self.selection = None
        return self

    def begin_model_swap(self):
        """Drop the live scene so a reveal cannot show the previous drawing."""
        if not self._fail_reason:
            self._failed = False
        self._reset_scene_state()

    def set_model(self, faces, reset=True, items=None):
        super().set_model(faces, reset=reset, items=items)
        if not self._faces or self._failed:
            return
        # Build now (not on a later timer): callers wait on _scene.triangles.
        self._geo_key = None
        self._sync()

    def release(self):
        """Free the GPU scene and passes (window closing)."""
        self._failed = True
        self._bpts = None
        self._op_boxes = None
        self._gl_cleanup()

    # -- failure -> Classic ------------------------------------------------------
    def _fail(self, reason):
        if self._failed:
            return
        self._failed = True
        self._fail_reason = str(reason)
        LOG.warning('DennGL unavailable, falling back to Classic 3D: %s', reason)
        QTimer.singleShot(0, lambda: self.failed.emit(str(reason)))

    # -- readiness ---------------------------------------------------------------
    def is_ready(self):
        return (not self._failed) and self._ctx is not None

    def frame_count(self):
        return self._frames

    def _request_frame(self):
        c = getattr(self, '_canvas', None)
        if c is not None and not self._failed:
            c.update()

    def warm_done(self):
        g = self._gpu_scene
        return bool(self._scene is not None and g is not None and g.scene is self._scene
                    and self._frames > int(self._house_push_fc or 0))

    # -- GL lifecycle --------------------------------------------------------------
    def _gl_init(self):
        if self._failed:
            return
        try:
            if _fail_mode() == 'init':
                raise RuntimeError(f'forced failure ({ENV_FAIL}=init)')
            import moderngl
            self._ctx = moderngl.create_context(require=330)
            self._gl_info = gpu.probe(self._ctx)
            if not self._tier_forced:
                self._tier = gpu.detect_tier(self._gl_info)
            self._progs['mesh'] = self._ctx.program(vertex_shader=MESH_VS, fragment_shader=MESH_FS)
            self._progs['sky'] = self._ctx.program(vertex_shader=SKY_VS, fragment_shader=SKY_FS)
            self._sky_vao = self._ctx.vertex_array(self._progs['sky'], [])
            try:
                self._canvas.context().aboutToBeDestroyed.connect(self._gl_cleanup)
            except Exception:
                pass
            LOG.info('DennGL context: %s | %s | %s | tier %s', self._gl_info.get('vendor'),
                     self._gl_info.get('renderer'), self._gl_info.get('version'), self._tier)
        except Exception as exc:
            self._ctx = None
            self._fail(f'GL init failed: {type(exc).__name__}: {exc}')

    def _gl_resize(self, w, h):
        self._fbo_key = None
        for p in self._passes or ():
            try:
                p.resize(int(w), int(h))
            except Exception:
                LOG.exception('DennGL pass resize failed')

    def _gl_cleanup(self):
        """Release every GL object (context still current or made current)."""
        if self._ctx is None:
            return
        c = getattr(self, '_canvas', None)
        made = False
        try:
            if c is not None and c.context() is not None:
                c.makeCurrent()
                made = True
        except Exception:
            made = False
        try:
            for p in self._passes or ():
                try:
                    p.release()
                except Exception:
                    pass
            self._passes = None
            self._forward_only = False
            self._pass_fail = ''
            if self._gpu_scene is not None:
                self._gpu_scene.release()
                self._gpu_scene = None
            for o in [self._sky_vao] + list(self._progs.values()):
                try:
                    if o is not None:
                        o.release()
                except Exception:
                    pass
            self._progs = {}
            self._sky_vao = None
            self._fbo = None
        finally:
            self._ctx = None
            if made:
                try:
                    c.doneCurrent()
                except Exception:
                    pass

    def _screen_fbo(self):
        c = self._canvas
        dpr = float(c.devicePixelRatioF() or 1.0)
        fw, fh = max(1, int(round(c.width() * dpr))), max(1, int(round(c.height() * dpr)))
        glo = int(c.defaultFramebufferObject())
        key = (glo, fw, fh)
        if self._fbo is None or self._fbo_key != key:
            self._fbo = self._ctx.detect_framebuffer(glo)
            self._fbo_key = key
        return self._fbo, fw, fh, dpr

    def _ensure_uploaded(self):
        sc = self._scene
        g = self._gpu_scene
        if sc is None:
            return
        if g is not None and g.scene is sc:
            return
        if g is not None:
            g.release()
            self._gpu_scene = None
        self._gpu_scene = GpuScene(self._ctx, sc, textures=True)
        self._uploaded_n = max(1, self._gpu_scene.uploaded_meshes)
        self._shell_sent = True
        self._house_push_fc = self._frames
        self._pending_keys = None
        self._staged = False

    def _load_passes(self):
        if self._passes is not None:
            return self._passes
        self._passes = []
        try:
            import denngl_passes
            order = list(getattr(denngl_passes, 'PASS_ORDER', []) or [])
        except Exception:
            order = []
        h = GpuHandle(self)
        for cls in order:
            try:
                p = cls()
                p.setup(h)
                self._passes.append(p)
            except Exception as exc:
                LOG.exception('DennGL pass %r failed to set up', cls)
                self._drop_passes(f'setup {getattr(cls, "__name__", cls)}: {type(exc).__name__}: {exc}')
                break
        return self._passes

    def _drop_passes(self, reason):
        """Release every pass; the forward pass draws from now on (this context)."""
        LOG.warning('DennGL passes off, forward pass draws: %s', reason)
        for p in self._passes or ():
            try:
                p.release()
            except Exception:
                pass
        self._passes = []
        self._forward_only = True
        self._pass_fail = str(reason)[:500]

    def _active_passes(self):
        if self._forward_only:        # passes failed: the forward pass draws (Hidden lines stays flat there)
            return []
        return self._load_passes()

    def _refine(self, passes):
        """TAA static refinement (CP): once the view holds still, keep asking for frames
        until TAA has converged (~48 frames), then idle.  While the camera moves only a
        debounced timer is (re)armed, so interaction never draws extra frames."""
        taa = next((p for p in passes if hasattr(p, 'converging')), None)
        if taa is None or not taa.converging:
            return
        if getattr(taa, 'static_n', 0) >= 1:
            QTimer.singleShot(0, self._request_frame)
            return
        t = getattr(self, '_refine_timer', None)
        if t is None:
            t = self._refine_timer = QTimer(self)
            t.setSingleShot(True)
            t.setInterval(80)
            t.timeout.connect(self._request_frame)
        t.start()

    def _run_passes(self, frame):
        """Run every pass on ``frame``. False (passes dropped) when one fails
        (compile errors surface here, on first use) or nothing was presented."""
        for p in list(self._passes or ()):
            tp = time.perf_counter()
            try:
                p.run(frame)
            except Exception as exc:
                LOG.exception('DennGL pass %s failed', getattr(p, 'name', p))
                self._drop_passes(f'run {getattr(p, "name", type(p).__name__)}: {type(exc).__name__}: {exc}')
                return False
            self._pass_ms[getattr(p, 'name', type(p).__name__)] = (time.perf_counter() - tp) * 1000.0
        if not (frame.targets or {}).get('presented'):
            self._drop_passes('passes presented nothing')
            return False
        return True

    def _gl_paint(self):
        if self._failed or self._ctx is None:
            return
        t0 = time.perf_counter()
        try:
            if _fail_mode() == 'paint':
                raise RuntimeError(f'forced failure ({ENV_FAIL}=paint)')
            fbo, fw, fh, dpr = self._screen_fbo()
            self._ensure_uploaded()
            c = self._canvas
            cw, ch = max(1, c.width()), max(1, c.height())
            passes = self._active_passes()
            frame = self._draw(fbo, fw, fh, dpr, cw, ch, forward=not passes)
            if passes and not self._run_passes(frame):
                frame = self._draw(fbo, fw, fh, dpr, cw, ch, forward=True)
            elif passes:
                self._refine(passes)
            self._prev_vp_gl = frame.view_proj
            self._frame_index += 1
        except Exception as exc:
            LOG.exception('DennGL paint failed')
            self._fail(f'GL draw failed: {type(exc).__name__}: {exc}')
            return
        self._frames += 1
        now = time.perf_counter()
        self._frame_ms = (now - t0) * 1000.0
        if self._last_paint_t is not None:
            dt = now - self._last_paint_t
            if dt > 0:
                inst = 1.0 / dt
                self._fps_ema = inst if self._fps_ema <= 0 else self._fps_ema * 0.9 + inst * 0.1
        self._last_paint_t = now

    # -- drawing ---------------------------------------------------------------
    def _look(self):
        look = sun_params(self._hour, self._sky)
        if self._hour is None:
            # DennGL default sun (CP, CQ-authorised): the Classic/Quick key light sits behind
            # the default camera and hid every cast shadow; use a side-lit world-fixed sun.
            from denngl_passes.frame_view import default_sun_dir
            d = default_sun_dir()
            look = dict(look, sunDir=d, sunElev=math.degrees(math.asin(d[1])),
                        sunAzim=math.degrees(math.atan2(d[0], d[2])))
        return look

    def _draw(self, fbo, fw, fh, dpr, w, h, aspect=None, forward=True, still=False):
        """Sky + forward pass into ``fbo`` (fw x fh device px). Returns the Frame.

        ``forward=False`` only clears and builds the Frame (the passes draw).
        ``still`` marks a render_image frame (no TAA history, no frame step)."""
        import moderngl
        ctx = self._ctx
        view, proj, cp = camera_matrices(self._cam, w, h, aspect=aspect)
        vp = proj @ view
        look = self._look()
        flat = self._style == 'lines'
        eye = np.asarray(cp['eye'], float)
        tgt = np.asarray(cp['target'], float)
        vdir = tgt - eye
        vdir /= (np.linalg.norm(vdir) or 1.0)
        fbo.use()
        ctx.viewport = (0, 0, fw, fh)
        ctx.enable_only(moderngl.NOTHING)
        self._cur_fbo = fbo
        fbo.depth_mask = True
        fbo.clear(0.62, 0.72, 0.81, 1.0, depth=1.0)
        sun_col = np.asarray(hex_rgb('#fff4e0'), float) * float(look.get('sunBright', 1.65))
        if look.get('night'):
            sun_col = sun_col * 0.35
        sd = tuple(float(x) for x in look['sunDir'])
        draws = 0
        g = self._gpu_scene
        sc = self._scene
        if forward:
            # Sky.
            sky = self._progs['sky']
            _setm(sky, 'u_inv_vp', np.linalg.inv(vp))
            _set(sky, 'u_eye', tuple(eye))
            _set(sky, 'u_view_dir', tuple(vdir))
            _set(sky, 'u_ortho', bool(cp['ortho']))
            _set(sky, 'u_sky_top', hex_rgb(look['skyTop']))
            _set(sky, 'u_sky_hor', hex_rgb(look['skyHorizon']))
            _set(sky, 'u_fog', hex_rgb(look['fogColor']))
            _set(sky, 'u_gnd_bot', hex_rgb(look['groundBottom']))
            _set(sky, 'u_sun_dir', sd)
            _set(sky, 'u_sun_col', tuple(np.clip(sun_col / 2.0, 0, 1)))
            _set(sky, 'u_flat', bool(flat))
            _set(sky, 'u_flat_col', (0.93, 0.94, 0.95))
            self._sky_vao.render(moderngl.TRIANGLES, vertices=3)
            draws += 1
            # Meshes.
            if g is not None:
                prog = self._progs['mesh']
                _setm(prog, 'u_vp', vp)
                _set(prog, 'u_eye', tuple(eye))
                _set(prog, 'u_view_dir', tuple(vdir))
                _set(prog, 'u_ortho', bool(cp['ortho']))
                _set(prog, 'u_sun_dir', sd)
                _set(prog, 'u_sun_col', tuple(sun_col))
                _set(prog, 'u_fill_dir', (-sd[0], 0.35, -sd[2]))
                _set(prog, 'u_fill_col', tuple(np.asarray(hex_rgb(look.get('fillColor', '#c8daf0')))
                                               * float(look.get('fillBright', 0.85))))
                _set(prog, 'u_sky_top', hex_rgb(look['skyTop']))
                _set(prog, 'u_sky_hor', hex_rgb(look['skyHorizon']))
                _set(prog, 'u_gnd_col', hex_rgb(look['groundHorizon']))
                _set(prog, 'u_ambient', hex_rgb(look.get('sunAmbient', '#2c3846')))
                _set(prog, 'u_fog', hex_rgb(look['fogColor']))
                _set(prog, 'u_fog_dist', float(max(2000.0, (sc.radius if sc else 500.0) * 30.0)))
                _set(prog, 'u_probe', float(look.get('probe', 1.0)))
                _set(prog, 'u_exposure', 1.0)
                _set(prog, 'u_flat', bool(flat))
                _set(prog, 'u_albedo', 0)
                ctx.enable_only(moderngl.DEPTH_TEST)
                ctx.depth_func = '<='
                gi = getattr(g, 'ground_info', None) or {}
                if g.ground is not None and not flat:
                    draws += self._draw_batch(prog, g, g.ground, ground=gi)
                for b in g.batches:
                    if b.blend:
                        continue
                    draws += self._draw_batch(prog, g, b)
                blended = [b for b in g.batches if b.blend]
                if blended:
                    ctx.enable_only(moderngl.DEPTH_TEST | moderngl.BLEND)
                    ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA
                    for b in blended:
                        draws += self._draw_batch(prog, g, b, depth_write=False)
                ctx.enable_only(moderngl.NOTHING)
        self._draws = draws
        now = time.perf_counter()
        dt = (1.0 / 60.0 if still or self._prev_frame_t is None
              else min(0.25, max(1e-4, now - self._prev_frame_t)))
        if not still:
            self._prev_frame_t = now
        return Frame(width=fw, height=fh, dpr=dpr, view=gl_mat(view), proj=gl_mat(proj),
                     view_proj=gl_mat(vp), eye=tuple(eye), ortho=bool(cp['ortho']),
                     sun_dir=sd, sun_color=tuple(sun_col),
                     hour=float(self._hour) if self._hour is not None else 14.0,
                     sky=str(self._sky or ''), tier=self._tier,
                     time_s=time.perf_counter() - self._t0, stage=str(self._stage),
                     visible=list(range(len(sc.meshes))) if sc else [],
                     scatter=list(getattr(sc, 'scatter', []) or []) if sc else [],
                     targets={'screen': fbo, 'size': (fw, fh), 'still': bool(still)}, scene=sc,
                     edges=getattr(self, '_edges', None),
                     prev_view_proj=(gl_mat(vp) if still or self._prev_vp_gl is None
                                     else self._prev_vp_gl),
                     dt=float(dt),
                     frame_index=int(self._frame_index))

    def _draw_batch(self, prog, g, b, ground=None, depth_write=True):
        import moderngl
        spec = b.spec
        if ground is not None:
            base = getattr(spec, 'base', '#5a6b44') if spec is not None else '#5a6b44'
            _set(prog, 'u_ground', True)
            _set(prog, 'u_ground_c', (float(ground.get('cx', 0.0)), float(ground.get('y', 0.0)),
                                      float(ground.get('cz', 0.0))))
            _set(prog, 'u_ground_r', float(ground.get('size', 4000.0)) / 2.0)
            self._ctx.enable_only(moderngl.DEPTH_TEST | moderngl.BLEND)
            self._ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA
            depth_write = True
        else:
            base = getattr(spec, 'base', '#888888') if spec is not None else '#888888'
            _set(prog, 'u_ground', False)
        _set(prog, 'u_base', hex_rgb(base))
        _set(prog, 'u_rough', float(getattr(spec, 'roughness', 0.8) if spec is not None else 0.8))
        _set(prog, 'u_metal', float(getattr(spec, 'metalness', 0.0) if spec is not None else 0.0))
        _set(prog, 'u_opacity', float(getattr(spec, 'opacity', 1.0) if spec is not None else 1.0))
        em = getattr(spec, 'emissive', (0.0, 0.0, 0.0)) if spec is not None else (0.0, 0.0, 0.0)
        _set(prog, 'u_emissive', tuple(float(x) for x in em))
        tex = g.texture(b.albedo) if b.albedo else None
        _set(prog, 'u_has_albedo', tex is not None)
        if tex is not None:
            tex.use(0)
        fbo = self._cur_fbo
        fbo.depth_mask = bool(depth_write)
        g.vao(b, prog).render(moderngl.TRIANGLES)
        if ground is not None:
            self._ctx.enable_only(moderngl.DEPTH_TEST)
        fbo.depth_mask = True
        return 1

    # -- update / sync -----------------------------------------------------------
    def paintEvent(self, _e):
        pass

    def update(self, *args):
        if getattr(self, '_canvas', None) is None or self._failed:
            return
        if self._scene is not None and self._geometry_key() == self._geo_key:
            self._request_frame()
            return
        if not self._sync_pending:
            self._sync_pending = True
            QTimer.singleShot(0, self._sync)

    def set_site_hints(self, hints):
        """QB-5b A23: read-only climate hints for the yard's planting region (veg_lib.region)."""
        hints = dict(hints or {})
        if hints != getattr(self, '_site_hints', {}):
            self._site_hints = hints
            if self._scene is not None:
                self._geo_key = None                  # rebuild: the yard is planted per scene
                if not self._sync_pending:
                    self._sync_pending = True
                    QTimer.singleShot(0, self._sync)

    def _geometry_key(self):
        f = self._filters()
        sec = f.get('section')
        cam = self._cam
        key = [id(self._faces), len(self._faces), self._mode, f.get('cutaway'),
               f.get('framing'), f.get('framing_ghost'), f.get('subfloor', True), f.get('sel_mats'), repr(f.get('deck_look')), f.get('fixtures'), f.get('stage'), f.get('style'),
               round(float(f.get('ghost') or 0), 3), f.get('story'),
               repr(sorted(sec.items())) if isinstance(sec, dict) else None,
               f.get('roof_off'), f.get('foliage'), round(float(cam.get('explode', 0) or 0), 2),
               repr(sorted(self._paint_colors().items())), self._wall_hex,
               self._siding_id]
        if self._mode == 'interior' or f.get('cutaway'):
            key += list(self._cut_cam_key())     # held while an orbit drag is live (CQ-22)
        return tuple(key)

    def _sync(self):
        self._sync_pending = False
        if self._failed or not self._faces:
            return
        key = self._geometry_key()
        if key != self._geo_key:
            t0 = time.perf_counter()
            try:
                self._scene = build_scene(
                    self._faces, self._cam, self._mode, self._filters(),
                    self._paint_colors(), self._siding_id, self._wall_hex, plants=True)
            except Exception as exc:          # never crash: fall back to Classic
                LOG.exception('DennGL scene build failed')
                self._fail(f'scene build failed: {exc}')
                return
            self._scene.site_hints = dict(getattr(self, '_site_hints', None) or {})
            self._scene.scatter = _ground_scatter(self._scene)
            self.build_ms = (time.perf_counter() - t0) * 1000.0
            self._geo_key = key
            self._uploaded_n = 0
            self._shell_sent = False
            self._house_push_fc = None
            self._op_boxes = None
        self._request_frame()

    # -- input: same handlers as Quick ---------------------------------------------
    def eventFilter(self, obj, e):
        if obj is getattr(self, '_canvas', None):
            t = e.type()
            if t in (QEvent.Type.MouseButtonPress, QEvent.Type.Wheel, QEvent.Type.KeyPress):
                self._autoframe = None
            if t == QEvent.Type.MouseButtonPress:
                try:
                    self._canvas.setFocus(Qt.FocusReason.MouseFocusReason)
                except Exception:
                    pass
                self.mousePressEvent(e)
                return True
            if t == QEvent.Type.KeyPress and e.key() == Qt.Key.Key_Escape:
                ed = getattr(self, '_editor', None)
                if ed is not None and ed.cancel():
                    return True
                win = self.window()
                if win is not None and hasattr(win, 'reject'):
                    win.reject()
                    return True
                if win is not None:
                    win.close()
                    return True
            if t in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride):
                win = self.window()
                is_alt_v = (e.key() == Qt.Key.Key_V
                            and bool(e.modifiers() & Qt.KeyboardModifier.AltModifier))
                is_armed = (t == QEvent.Type.KeyPress
                            and getattr(win, '_is_alt_then_v', None) is not None
                            and win._is_alt_then_v(e))
                if is_alt_v or is_armed:
                    fn = getattr(win, '_forward_alt_v', None)
                    if fn is not None:
                        fn()
                        return True
            if t == QEvent.Type.KeyRelease and e.key() in (
                    Qt.Key.Key_Alt, Qt.Key.Key_AltGr) and not e.isAutoRepeat():
                win = self.window()
                if win is not None:
                    win._alt_menu_armed = True
            if t == QEvent.Type.MouseMove:
                self.mouseMoveEvent(e)
                return True
            if t == QEvent.Type.MouseButtonRelease:
                self.mouseReleaseEvent(e)
                return True
            if t == QEvent.Type.Wheel:
                self.wheelEvent(e)
                return True
            if t == QEvent.Type.KeyPress:
                self.keyPressEvent(e)
                return True
        return super().eventFilter(obj, e)

    def bind_edit_host(self, host):
        """Attach the main window so left-drag can edit walls and openings."""
        if getattr(self, '_editor', None) is None:
            from edit3d import Drag3DController
            self._editor = Drag3DController(self)
        self._editor.bind_host(host)

    def mousePressEvent(self, e):
        super().mousePressEvent(e)
        ed = getattr(self, '_editor', None)
        if ed is not None:
            ed.on_press(e)

    def mouseMoveEvent(self, e):
        ed = getattr(self, '_editor', None)
        if ed is not None and ed.on_move(e):
            if ed.is_editing():
                self._dragged = True
            return
        if (self._press is not None and not self._dragged
                and self._btn == Qt.MouseButton.LeftButton):
            moved = math.hypot(e.position().x() - self._press.x(),
                               e.position().y() - self._press.y())
            if moved < self.DEADZONE_PX:
                return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        ed = getattr(self, '_editor', None)
        edited = bool(ed is not None and ed.on_release(e))
        click = (self._btn == Qt.MouseButton.LeftButton and not self._dragged
                 and not self._walk and not edited)
        pos = e.position()
        super().mouseReleaseEvent(e)
        if click:
            self.select_at(pos.x(), pos.y())

    def select_at(self, x, y):
        """Still click: pick and select (a miss or the ground clears it)."""
        res = self.pick_at(x, y)
        self.selection = res if (res.get('hit') and res.get('part') != 'ground') else None
        self._request_frame()
        return res

    def wheelEvent(self, e):
        """Zoom toward the cursor: the point under it stays put."""
        w, h = max(1, self.width()), max(1, self.height())
        px = e.position().x() - w / 2.0
        py = e.position().y() - h / 2.0
        from viewer3d import wheel_zoom_delta
        steps = wheel_zoom_delta(e)              # Tudor walk bug 7: x / pixel deltas too
        if not steps:
            e.ignore()
            return
        e.accept()
        f = self._zoom_by(1.0015 ** steps)       # clamped (QB-A12)
        self._cam['panx'] = px - (px - self._cam.get('panx', 0.0)) * f
        self._cam['pany'] = py - (py - self._cam.get('pany', 0.0)) * f
        self.update()

    # -- rays and picking ----------------------------------------------------------
    def _wh(self):
        c = getattr(self, '_canvas', None) or self
        return max(1, c.width()), max(1, c.height())

    def ray_at(self, x, y):
        """(origin, direction) in the Quick Y-up frame (inches) for widget point
        (x, y); the same camera as pick_at and the drawn frame."""
        w, h = self._wh()
        cp = camera_params(self._cam, w, h)
        eye = np.asarray(cp['eye'], float)
        fw = np.asarray(cp['target'], float) - eye
        fw /= (np.linalg.norm(fw) or 1.0)
        rt = np.cross(fw, np.asarray(cp['up'], float))
        rt /= (np.linalg.norm(rt) or 1.0)
        uu = np.cross(rt, fw)
        dx, dy = float(x) - w / 2.0, float(y) - h / 2.0
        if cp['ortho']:
            mag = max(1e-6, float(cp['mag']))
            o = eye + rt * (dx / mag) - uu * (dy / mag)
            return tuple(o.tolist()), tuple(fw.tolist())
        ph = (h / 2.0) / math.tan(math.radians(max(1.0, float(cp['fov']))) / 2.0)
        d = fw * ph + rt * dx - uu * dy
        d /= (np.linalg.norm(d) or 1.0)
        return tuple(eye.tolist()), tuple(d.tolist())

    def pick_at(self, x, y, emit=True):
        """Ray-pick the drawing item at a widget point. Logged; ids are runtime only."""
        w, h = self._wh()
        res = cpu_pick(self._scene, self._cam, w, h, x, y)
        if res is not None and res.get('ties'):
            # Exact tie between different items: keep cpu_pick's first (no QML ray here).
            res = {k: v for k, v in res.items() if k != 'ties'}
        if res is None:
            res = {'hit': False, 'uid': -1, 'part': '', 'material': ''}
        if res.get('hit') and res.get('part') in ('wall', 'wainscot', 'base'):
            op = self._opening_at(res.get('pos'))
            if op is not None:
                res = dict(res, uid=op[0], part='opening', material=op[1])
        if res.get('hit') and int(res.get('uid', -1)) <= -1000:
            res = dict(res, plane=int(res['uid']), uid=-1)
        if emit:
            if res.get('hit'):
                LOG.info('3D pick uid=%s part=%s material=%s', res['uid'], res['part'], res['material'])
            else:
                LOG.info('3D pick: miss')
            self.picked.emit(res)
        return res

    def _opening_at(self, pos, pad=2.0):
        """(uid, material) of the smallest opening box around model point ``pos``."""
        sc = self._scene
        if sc is None or pos is None:
            return None
        q = to_quick(pos)
        boxes = getattr(self, '_op_boxes', None)
        if boxes is None or boxes[0] is not sc:
            acc = {}
            for m in sc.meshes:
                if m.part != 'opening' or m.uid < 0:
                    continue
                b = acc.get(m.uid)
                if b is None:
                    acc[m.uid] = [list(m.bmin), list(m.bmax), m.material]
                else:
                    b[0] = [min(a, c) for a, c in zip(b[0], m.bmin)]
                    b[1] = [max(a, c) for a, c in zip(b[1], m.bmax)]
            boxes = self._op_boxes = (sc, acc)
        best = None
        for uid, (lo, hi, mat) in boxes[1].items():
            if all(lo[k] - pad <= q[k] <= hi[k] + pad for k in range(3)):
                vol = (hi[0] - lo[0]) * (hi[1] - lo[1]) * (hi[2] - lo[2])
                if best is None or vol < best[0]:
                    best = (vol, uid, mat)
        return None if best is None else (best[1], best[2])

    # -- framing (same numbers as Quick so views and pick targets match) -----------
    def _building_points(self):
        explode = float(self._cam.get('explode', 0) or 0)
        key = (id(self._faces), len(self._faces), round(explode, 2))
        hit = getattr(self, '_bpts', None)
        if hit is not None and hit[0] == key:
            return hit[1]
        pts = [v3._lifted(p, f.get('lift', 1), explode)
               for f in self._faces if f.get('m') not in self._SITE_MATS and not f.get('nofit')
               for p in f['v']]
        if not pts:
            pts = [v3._lifted(p, f.get('lift', 1), explode) for f in self._faces for p in f['v']]
        arr = np.asarray(pts, float).reshape(-1, 3) if pts else np.zeros((1, 3))
        self._bpts = (key, arr)
        return arr

    def _fit(self, az, el):
        """Aim at the building bounds and zoom so it spans FRAME_W of the width."""
        w, h = max(1, self.width()), max(1, self.height())
        pts = self._building_points()
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        center = (lo + hi) / 2.0
        diag = float(np.linalg.norm(hi - lo)) or 1.0
        R = v3._camera_matrix(az, el)
        right = R.T @ np.array([1.0, 0.0, 0.0])
        fwd = R.T @ np.array([0.0, 1.0, 0.0])
        up = R.T @ np.array([0.0, 0.0, 1.0])
        dist = self.FRAME_DIST * diag
        focal = 1.0
        for _ in range(4):
            d = pts - (center - fwd * dist)
            z = np.maximum(d @ fwd, dist * 0.05)
            x = (d @ right) / z
            y = (d @ up) / z
            sx = float(x.max() - x.min())
            sy = float(y.max() - y.min())
            if sx < 1e-6 and sy < 1e-6:
                focal = 0.60 * min(w, h) / diag * dist
                break
            focal = min(self.FRAME_W * w / max(sx, 1e-9), self.FRAME_H * h / max(sy, 1e-9))
            xc = float(x.max() + x.min()) / 2.0
            yc = float(y.max() + y.min()) / 2.0
            if abs(xc) * focal < 0.5 and abs(yc) * focal < 0.5:
                break
            center = center + right * (xc * dist) + up * (yc * dist)
        self._cam.update({'az': az, 'el': el, 'center': center, 'scale': focal / dist,
                          'dist': dist, 'panx': 0.0, 'pany': 0.0,
                          'proj': 'persp', 'fov': 1.0})

    def framing(self):
        """(width fraction, height fraction) the building fills right now."""
        w, h = max(1, self.width()), max(1, self.height())
        p = camera_params(self._cam, w, h)
        pts = np.array([to_quick(q) for q in self._building_points()])
        eye, tgt, upv = (np.array(p[k]) for k in ('eye', 'target', 'up'))
        fw = tgt - eye
        fw /= np.linalg.norm(fw)
        rt = np.cross(fw, upv)
        rt /= np.linalg.norm(rt)
        uu = np.cross(rt, fw)
        ph = (h / 2.0) / math.tan(math.radians(p['fov']) / 2.0)
        d = pts - eye
        zz = np.maximum(d @ fw, 1e-3)
        sx = (d @ rt) / zz * ph
        sy = (d @ uu) / zz * ph
        return float(sx.max() - sx.min()) / w, float(sy.max() - sy.min()) / h

    def _quick_el(self, az, el):
        for name, low in self.LOW_VIEWS.items():
            a, e = v3.CAMERA_VIEWS.get(name, (None, None))
            # Barndo walk bug 3: presets are turned to the front entry, so match the
            # preset by its elevation (each low view has its own; Left / Rear share one).
            if e is not None and abs(e - el) < 1e-3:
                return low
        return el

    def set_view(self, az, el):
        self._fit(az, self._quick_el(az, el))
        self._autoframe = (max(1, self.width()), max(1, self.height()))
        self.update()

    def reset_view(self):
        self._fit(v3.camera_view('Corner', self.front_az())[0], self.LOW_VIEWS['Corner'])
        self._autoframe = (max(1, self.width()), max(1, self.height()))
        self.update()
        self._view_was_reset()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        af = getattr(self, '_autoframe', None)
        if af and (self._cam.get('proj') or 'persp') == 'persp':
            self._fit(self._cam['az'], self._cam['el'])
            self._autoframe = (max(1, self.width()), max(1, self.height()))
        self.update()

    # -- images, stats, quality ------------------------------------------------------
    def render_image(self, w, h):
        """Offscreen frame at w x h device px with the view's camera (QImage or None)."""
        if self._failed or self._ctx is None:
            return None
        c = self._canvas
        w, h = max(1, int(w)), max(1, int(h))
        try:
            c.makeCurrent()
        except Exception:
            return None
        ctx = self._ctx
        col = dep = fbo = None
        try:
            self._ensure_uploaded()
            col = ctx.renderbuffer((w, h), 4)
            dep = ctx.depth_renderbuffer((w, h))
            fbo = ctx.framebuffer(color_attachments=[col], depth_attachment=dep)
            cw, ch = self._wh()
            passes = self._active_passes()
            for i in range(_still_frames(self._tier) if passes else 1):
                frame = self._draw(fbo, w, h, 1.0, cw, ch, aspect=w / float(h),
                                   forward=not passes, still=True)
                frame.targets['still_index'] = i
                if passes and not self._run_passes(frame):
                    self._draw(fbo, w, h, 1.0, cw, ch, aspect=w / float(h), still=True)
                    break
            data = fbo.read(components=4, alignment=1)
            img = QImage(data, w, h, w * 4, QImage.Format.Format_RGBA8888).mirrored(False, True)
            return img.convertToFormat(QImage.Format.Format_RGB32)
        except Exception:
            LOG.exception('DennGL render_image failed')
            return None
        finally:
            for o in (fbo, col, dep):
                if o is not None:
                    try:
                        o.release()
                    except Exception:
                        pass
            self._fbo_key = None
            try:
                c.doneCurrent()
            except Exception:
                pass
            self._request_frame()   # passes were resized for the still: settle the screen again

    def save_png(self, path, supersample=2):
        """Save Image: the view's frame at the view's size.  supersample > 1 renders the
        still at N x and filters it back down (anti-aliasing), so the file is the size and
        framing on screen, not N x larger (QB-A18).  Falls back to the screen grab."""
        ss = max(1, int(supersample or 1))
        vw, vh = self._view_px()
        img = self.render_image(vw * ss, vh * ss)
        if img is None or img.isNull():
            return super().save_png(path, supersample=supersample)
        if ss > 1:
            img = img.scaled(vw, vh, Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        return bool(img.save(path))

    def grab(self, *args):
        if not args and not self._failed and self._ctx is not None:
            try:
                return QPixmap.fromImage(self._canvas.grabFramebuffer())
            except Exception:
                pass
        return super().grab(*args)

    def stats(self):
        g = self._gpu_scene
        return {'fps': round(float(self._fps_ema), 2), 'frame_ms': round(float(self._frame_ms), 3),
                'pass_ms': dict(self._pass_ms), 'tris': int(g.tris if g is not None else 0),
                'draws': int(self._draws), 'tier': self._tier, 'frames': int(self._frames),
                'msaa': int(self._msaa_req),
                'passes': len(self._passes or ()), 'forward': bool(self._forward_only or not self._passes),
                'pass_fail': self._pass_fail,
                'gl': dict(self._gl_info), 'failed': self._fail_reason}

    def set_quality(self, tier):
        """'ultra' | 'high' | 'medium' | 'low' | 'auto' (auto = detect from GL).

        MSAA is fixed when the canvas is created; the rest applies next frame."""
        t = str(tier or 'auto').lower()
        if t == 'auto':
            self._tier_forced = False
            self._tier = gpu.detect_tier(self._gl_info) if self._gl_info else 'high'
        elif t in gpu.QUALITY_TIERS:
            self._tier_forced = True
            self._tier = t
        else:
            raise ValueError(f'unknown quality tier: {tier!r}')
        self._request_frame()
        return self._tier


# Older name used in early Phase 1 notes.
DennGLView = DennGLWidget
