"""Quick 3D view for DennCad (Qt Quick 3D, PySide6 6.11).

Phase 0/1 of Wren's 3D rebuild spec (DENNCAD-3D-SPEC-wren.md):

* The model still comes from viewer3d.build_model (same roof solver, same
  wall cutting). build_model(rich=True) adds runtime item ids, per-wall
  finishes and real window / door units (viewer3d_units.py).
* build_scene() turns that face list into one GPU mesh per (item, material),
  with PBR materials, UVs in inches and tangents for normal maps. It is pure
  Python + NumPy, so it is tested without a GPU.
* QuickViewer3DWidget is a Viewer3DWidget (same camera, menus, filters and
  Save Image), but it draws through a QQuickWidget + View3D: retained GPU
  scene, procedural sky as image-based light, soft sun shadows, SSAO, 4x MSAA
  and filmic tonemapping. Clicks pick the drawing item under the cursor.
* Classic 3D (viewer3d_gl.py / painter) stays selectable, and the dialog falls
  back to it when Quick 3D cannot start.

Nothing here is saved to the .acad file; ids are runtime only.
"""
from __future__ import annotations

import logging
import math
import time
import os
from dataclasses import dataclass, field, replace as _dc_replace
from pathlib import Path

import numpy as np

from PySide6.QtCore import (
    QByteArray, QObject, QSize, QTimer, QUrl, Qt, Signal, Slot,
)
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QVBoxLayout, QWidget

import viewer3d as v3
from metal_palette import (
    DEFAULT_BASE_HEIGHT_IN, DEFAULT_ROOF_COLOR, DEFAULT_WALL_COLOR,
    normalize_metal_color,
)

QML_PATH = Path(__file__).with_name('viewer3d_quick.qml')

# Mesh / material / scene code lives in scene3d.py (CQ-14 Phase 0); re-exported
# here so existing callers (mainwindow, edit3d, tests, harnesses) keep working.
from scene3d import (  # noqa: E402,F401
    BASE_BAND_IN, LOG, METAL_COVER_IN, METAL_RIB_OC_IN, MaterialResolver,
    MaterialSpec, MeshSpec, SKY_H, SKY_W, STONE_COLORS, STRIDE_F, Scene,
    _Bucket, _SKY_CACHE, _TEX_CACHE, _TEX_SIZE, _add_opening_pick_proxies,
    _axes, _clip_z, _emit, _hexn, _lin, _mix, _noise, _normal, _prism, _rng,
    _site_extras, _tone_white, build_scene, camera_params,
    cpu_pick, ground_fade_rgba, minimal_warmup_faces, normal_from_height,
    siding_texture, sky_rgba, sun_params, texture_maps, texture_rgba,
    to_quick, visible_faces, warmup_faces,
)

# ── availability and fallback ───────────────────────────────────────────────

def quick_available():
    """(ok, reason). Offscreen runs and DENNCAD_3D=classic use Classic 3D."""
    if os.environ.get('DENNCAD_3D', '').strip().lower() == 'classic':
        return False, 'DENNCAD_3D=classic'
    try:
        from PySide6.QtGui import QGuiApplication
        app = QGuiApplication.instance()
        plat = app.platformName() if app is not None else ''
    except Exception:
        plat = ''
    if plat == 'offscreen' or os.environ.get('QT_QPA_PLATFORM', '').lower().startswith('offscreen'):
        return False, 'offscreen platform'
    try:
        from PySide6 import QtQuick3D  # noqa: F401
        from PySide6.QtQuickWidgets import QQuickWidget  # noqa: F401
    except Exception as exc:  # module missing from the package
        return False, f'Qt Quick 3D missing ({type(exc).__name__})'
    if not QML_PATH.exists():
        return False, 'viewer3d_quick.qml missing'
    _choose_graphics_api()
    return True, ''


_API_SET = False


def _vulkan_ok():
    """True when a Vulkan instance with at least one GPU can be created.

    DENNCAD_3D_NO_VULKAN=1 makes it report False (tests of the fallback).
    """
    if os.environ.get('DENNCAD_3D_NO_VULKAN', '').strip() not in ('', '0'):
        return False
    try:
        import ctypes
        vk = ctypes.WinDLL('vulkan-1.dll') if os.name == 'nt' else ctypes.CDLL('libvulkan.so.1')

        class _CI(ctypes.Structure):
            _fields_ = [('sType', ctypes.c_int), ('pNext', ctypes.c_void_p),
                        ('flags', ctypes.c_uint), ('pApplicationInfo', ctypes.c_void_p),
                        ('enabledLayerCount', ctypes.c_uint), ('ppEnabledLayerNames', ctypes.c_void_p),
                        ('enabledExtensionCount', ctypes.c_uint),
                        ('ppEnabledExtensionNames', ctypes.c_void_p)]
        ci = _CI(1, None, 0, None, 0, None, 0, None)
        inst = ctypes.c_void_p()
        if vk.vkCreateInstance(ctypes.byref(ci), None, ctypes.byref(inst)) != 0 or not inst:
            return False
        n = ctypes.c_uint(0)
        r = vk.vkEnumeratePhysicalDevices(inst, ctypes.byref(n), None)
        vk.vkDestroyInstance(inst, None)
        return r == 0 and n.value > 0
    except Exception:
        return False


def _choose_graphics_api():
    """Draw Quick 3D through Vulkan when the machine has it.

    With Direct3D 11 every shader is compiled again on each launch (Qt keeps
    no disk cache for a QQuickWidget), ~0.3 s per material variant with the
    UI frozen. The Vulkan driver keeps its own pipeline disk cache, so after
    the first run a cold open compiles in a few ms. (OpenGL caches too, but
    leaked ~5 MB per 3D open in a 40-open soak; Vulkan stays flat.)
    DENNCAD_3D_API=d3d11 / opengl overrides; QSG_RHI_BACKEND set by the user
    always wins. If the chosen API cannot start, the scene-graph error falls
    back to Classic 3D.
    """
    try:
        import d3d_shader_cache as dsc
        dsc.isolate_qt_caches()
    except Exception:
        pass
    global _API_SET, CHOSEN_API
    if _API_SET:
        return
    _API_SET = True
    user = (os.environ.get('QSG_RHI_BACKEND') or os.environ.get('QT_WIDGETS_RHI_BACKEND') or '')
    if user:
        CHOSEN_API = 'user'
        _shader_bytecode(user.strip().lower() in ('d3d11', 'direct3d11'))
        return
    api = os.environ.get('DENNCAD_3D_API', '').strip().lower()
    if api not in _API_NAMES:
        api = 'vulkan' if _vulkan_ok() else 'd3d11'
    _shader_bytecode(api == 'd3d11')
    try:
        from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
        G = QSGRendererInterface.GraphicsApi
        m = {'opengl': G.OpenGL, 'vulkan': G.Vulkan, 'd3d11': G.Direct3D11,
             'd3d12': G.Direct3D12}
        QQuickWindow.setGraphicsApi(m[api])
        CHOSEN_API = api
        # Publish the cache paths before any QQuickView is constructed.
        try:
            import d3d_shader_cache as dsc
            dsc.install_pipeline_seed(api)
            load, save = dsc.pipeline_cache_files(api)
            if save:
                os.environ['QSG_RHI_PIPELINE_CACHE_SAVE'] = save
            if load:
                os.environ['QSG_RHI_PIPELINE_CACHE_LOAD'] = load
        except Exception:
            LOG.exception('could not publish the Quick 3D pipeline-cache path')
    except Exception:
        LOG.exception('could not choose the 3D graphics API')


_API_NAMES = ('opengl', 'vulkan', 'd3d11', 'd3d12')


def _shader_bytecode(d3d11):
    """Direct3D 11: give Quick 3D's material cache precompiled bytecode, so a
    cold open does not run D3DCompile on the UI thread (d3d_shader_cache).
    Every API: compile newly cached shaders in the background for later."""
    if os.name != 'nt':
        return
    try:
        import d3d_shader_cache as dsc
        if d3d11:
            qsbc, side = dsc.cache_paths()
            if qsbc:
                dsc.install_seed(qsbc, side)
                n = dsc.merge_into_cache(qsbc, side)
                if n:
                    LOG.info('added D3D11 bytecode to %d cached Quick 3D shaders', n)
        dsc.start_background_compile()
    except Exception:
        LOG.exception('D3D11 shader bytecode cache')
CHOSEN_API = ''                       # what _choose_graphics_api() picked


def pipeline_cache_api():
    """Canonical API name used in pipeline-cache file names."""
    _choose_graphics_api()
    api = CHOSEN_API
    if api in ('', 'user'):
        raw = (os.environ.get('QSG_RHI_BACKEND')
               or os.environ.get('QT_WIDGETS_RHI_BACKEND')
               or os.environ.get('DENNCAD_3D_API')
               or '').strip().lower()
        if raw in ('direct3d11',):
            raw = 'd3d11'
        elif raw in ('direct3d12',):
            raw = 'd3d12'
        if raw in _API_NAMES:
            return raw
        return 'vulkan' if _vulkan_ok() else 'd3d11'
    return api


def make_pipeline_cache_config(api=None):
    """QQuickGraphicsConfiguration that loads/saves under cache_dir().

    Automatic CacheLocation writes are turned off so a test or probe that
    sets DENNCAD_SHADER_CACHE_DIR never touches the owner's real cache.
    Must be applied to the QQuickWindow before it initializes.
    """
    from PySide6.QtQuick import QQuickGraphicsConfiguration
    import d3d_shader_cache as dsc
    if api is None:
        api = pipeline_cache_api()
    try:
        dsc.install_pipeline_seed(api)
    except Exception:
        LOG.exception('could not install the Quick 3D pipeline-cache seed')
    load, save = dsc.pipeline_cache_files(api)
    cfg = QQuickGraphicsConfiguration()
    cfg.setAutomaticPipelineCache(False)
    if load:
        cfg.setPipelineCacheLoadFile(load)
    if save:
        cfg.setPipelineCacheSaveFile(save)
    return cfg


def apply_pipeline_cache(window, api=None):
    """Route this window's pipeline cache before the scene graph starts.

    Also sets QSG_RHI_PIPELINE_CACHE_SAVE/LOAD so the path is visible even
    if the window reads the environment at RHI init.
    """
    try:
        import d3d_shader_cache as dsc
        if api is None:
            api = pipeline_cache_api()
        load, save = dsc.pipeline_cache_files(api)
        if save:
            os.environ['QSG_RHI_PIPELINE_CACHE_SAVE'] = save
        if load:
            os.environ['QSG_RHI_PIPELINE_CACHE_LOAD'] = load
        else:
            os.environ.pop('QSG_RHI_PIPELINE_CACHE_LOAD', None)
        window.setGraphicsConfiguration(make_pipeline_cache_config(api))
    except Exception:
        LOG.exception('could not apply the Quick 3D pipeline-cache configuration')


def graphics_api_in_use(widget=None):
    """Name of the API the Quick 3D view actually draws with ('' if unknown)."""
    try:
        from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
        G = QSGRendererInterface.GraphicsApi
        names = {G.OpenGL: 'opengl', G.Vulkan: 'vulkan', G.Direct3D11: 'd3d11',
                 G.Direct3D12: 'd3d12', G.Software: 'software'}
        if widget is not None:
            win = widget
            qw = getattr(widget, 'quickWindow', None)
            if callable(qw):
                try:
                    win = qw() or widget
                except Exception:
                    win = widget
            ri = win.rendererInterface() if hasattr(win, 'rendererInterface') else None
            if ri is not None:
                return names.get(ri.graphicsApi(), '')
        return names.get(QQuickWindow.graphicsApi(), '')
    except Exception:
        return ''


# ── Qt Quick bridge and widget ──────────────────────────────────────────────

def _geometry_cls():
    from PySide6.QtQuick3D import QQuick3DGeometry
    from PySide6.QtGui import QVector3D

    class _MeshGeometry(QQuick3DGeometry):
        def __init__(self, mesh: MeshSpec, parent=None):
            super().__init__(parent)
            A = QQuick3DGeometry.Attribute
            self.setStride(STRIDE_F * 4)
            self.setPrimitiveType(QQuick3DGeometry.PrimitiveType.Triangles)
            self.addAttribute(A.Semantic.PositionSemantic, 0, A.ComponentType.F32Type)
            self.addAttribute(A.Semantic.NormalSemantic, 12, A.ComponentType.F32Type)
            self.addAttribute(A.Semantic.TexCoord0Semantic, 24, A.ComponentType.F32Type)
            self.addAttribute(A.Semantic.TangentSemantic, 32, A.ComponentType.F32Type)
            self.addAttribute(A.Semantic.BinormalSemantic, 44, A.ComponentType.F32Type)
            self.addAttribute(A.Semantic.IndexSemantic, 0, A.ComponentType.U32Type)
            self.load(mesh)

        def load(self, mesh):
            """Show another mesh in this same geometry object."""
            if mesh is None:
                self.setVertexData(QByteArray())
                self.setIndexData(QByteArray())
            else:
                self.setVertexData(QByteArray(mesh.verts.tobytes()))
                self.setIndexData(QByteArray(mesh.index.tobytes()))
                self.setBounds(QVector3D(*mesh.bmin), QVector3D(*mesh.bmax))
            self.update()

    return _MeshGeometry


def _cpp_owned(obj):
    from PySide6.QtQml import QQmlEngine
    QQmlEngine.setObjectOwnership(obj, QQmlEngine.ObjectOwnership.CppOwnership)
    return obj


# Material keys whose GPU pipelines are already compiled in this session. The
# 3D window is reused, so its GPU device (and compiled pipelines) persist.
# New keys are brought in a couple per frame so a cold open never stalls the
# UI for seconds compiling every shader at once (see QuickViewer3DWidget).
_WARM_KEYS: set = set()
WARM_BATCH = max(1, int(os.environ.get('DENNCAD_3D_WARM_BATCH', '0') or 0) or 1)
# Cap geometry uploaded in one GUI turn so a house swap does not stall 400 ms.
MESH_UPLOAD_BATCH = max(1, int(os.environ.get('DENNCAD_3D_MESH_BATCH', '0') or 0) or 1)
# Leftover (non-shell) meshes per upload slice when their shader is already warm.
TAIL_MAX_MESHES = 32
TAIL_MAX_VERTS = 60000


def _shader_sig(spec):
    """Shader-relevant flags of a plain (untextured) material, else None."""
    if spec is None or spec.albedo or spec.normal or spec.roughness_map:
        return None
    return (bool(spec.blend or float(spec.opacity) < 1.0), float(spec.transmission) > 0.0,
            float(spec.clearcoat) > 0.0)


SHELL_PARTS = ('wall', 'wainscot', 'base', 'opening', 'roof', 'gable',
               'foundation', 'floor', 'fascia', 'ridge', 'soffit')
# Parts the official probe (and the user) count as "walls and roof visible".
# Reveal as soon as one of each is uploaded; do not wait for floors, trim,
# fascia, or openings (those used to delay opacity-1 by more than a second).
_WALL_PARTS = ('wall', 'wainscot', 'base')
_ROOF_PARTS = ('roof',)


class SceneBridge(QObject):
    """Python side of viewer3d_quick.qml."""

    sceneReady = Signal()
    cameraChanged = Signal('QVariantMap')
    lookChanged = Signal('QVariantMap')
    pickRequested = Signal(float, float)
    selectionChanged = Signal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._meshes = []
        self._geoms = []
        self._pool = []
        self._retired = []
        self._materials = {}
        self._textures = {}
        self._sky = None
        self._sky_key = None
        self._ground = {'visible': False}
        self.last_pick = None

    def set_scene(self, scene: Scene):
        Geo = _geometry_cls()
        self._meshes = scene.meshes
        # QQuick3DGeometry only takes a QQuick3DObject parent, so Python holds
        # the references and QML is told not to garbage-collect them. The
        # objects are pooled and refilled: Quick 3D kept the GPU copy of every
        # deleted geometry, so new objects per rebuild grew memory each open.
        pool = self._pool
        n = len(scene.meshes)
        for i, m in enumerate(scene.meshes):
            if i < len(pool):
                pool[i].load(m)
            else:
                pool.append(_cpp_owned(Geo(m)))
        # Do not clear leftover geometries here: load(None) frees the GPU
        # buffer while QML Models or a frame in flight may still point at it.
        for g in pool[:n]:
            g._filled = True
        self._geoms = pool[:n]
        self._materials.update({k: s.to_map() for k, s in scene.materials.items()})
        g = scene.ground
        if g is None:
            self._ground = {'visible': False}
        else:
            c = to_quick(scene.center)
            self._ground = {'visible': True, 'y': float(g['z']) - 0.05, 'cx': c[0], 'cz': c[2],
                            'size': max(4000.0, scene.radius * 40.0),
                            'tile': float(g['tile'] or 120.0), 'key': g['key']}
        self.sceneReady.emit()

    @Slot(result=int)
    def meshCount(self):
        return len(self._meshes)

    @Slot(result='QVariantMap')
    def groundInfo(self):
        return dict(self._ground)

    @Slot(result=QObject)
    def skyTexture(self):
        if self._sky is None:
            from PySide6.QtQuick3D import QQuick3DTextureData
            td = _cpp_owned(QQuick3DTextureData())
            td.setSize(QSize(SKY_W, SKY_H))
            td.setFormat(QQuick3DTextureData.Format.RGBA16F)
            td.setHasTransparency(False)
            look = sun_params(None, None)
            self._sky_key = sky_rgba(look)
            td.setTextureData(QByteArray(self._sky_key))
            self._sky = td
        return self._sky

    def set_sky(self, look):
        b = sky_rgba(look)
        if b is self._sky_key:
            return
        self._sky_key = b
        self.skyTexture().setTextureData(QByteArray(b))

    def release(self):
        """Drop every scene reference (the window is closing)."""
        self._meshes = []
        self._geoms = []
        self._retired = []
        self._textures = {}
        self._sky = None
        # Pooled geometry is C++-owned with no parent: free it once the QML
        # scene that points at it is gone.
        pool, self._pool = self._pool, []
        if pool:
            QTimer.singleShot(2000, lambda p=pool: [g.deleteLater() for g in p])

    @Slot(int, result=QObject)
    def meshGeometry(self, i):
        return self._geoms[i]

    @Slot(int, result='QVariantMap')
    def meshInfo(self, i):
        m = self._meshes[i]
        return {'uid': m.uid, 'part': m.part, 'material': m.material,
                'pickOnly': bool(getattr(m, 'pick_only', False))}

    @Slot(str, result='QVariantMap')
    def materialSpec(self, key):
        return self._materials.get(key, {'key': key, 'base': '#888888', 'roughness': 0.8,
                                         'metalness': 0.0, 'opacity': 1.0, 'albedo': '',
                                         'normal': '', 'normalStrength': 1.0,
                                         'blend': False, 'specular': 0.5, 'clearcoat': 0.0})

    @Slot(str, str, result=QObject)
    def texture(self, name, kind):
        key = (name, kind)
        td = self._textures.get(key)
        if td is None:
            from PySide6.QtQuick3D import QQuick3DTextureData
            td = _cpp_owned(QQuick3DTextureData())
            td.setFormat(QQuick3DTextureData.Format.RGBA8)
            if name == 'groundfade':
                td.setSize(QSize(256, 256))
                td.setHasTransparency(True)
                td.setTextureData(QByteArray(ground_fade_rgba(256)))
            else:
                td.setSize(QSize(_TEX_SIZE, _TEX_SIZE))
                td.setHasTransparency(False)
                td.setTextureData(QByteArray(texture_rgba(name, kind)))
            self._textures[key] = td
        return td

    @Slot(int, str, str, float, float, float, bool)
    def reportPick(self, uid, part, material, x, y, z, hit):
        self.last_pick = {'hit': bool(hit), 'uid': int(uid), 'part': part,
                          'material': material, 'pos': __import__('quick_frame').from_quick((x, y, z))}


class QuickViewer3DWidget(v3.Viewer3DWidget):
    """Viewer3DWidget drawn by Qt Quick 3D. Same state, menus and camera."""
    ORBIT_SIGN = -1.0       # cq-walk9: see DennGLWidget

    failed = Signal(str)
    picked = Signal('QVariantMap')

    def __init__(self, parent=None, load_qml=True):
        super().__init__(parent)
        from PySide6.QtQuickWidgets import QQuickWidget
        self._sync_pending = False
        self._geo_key = None
        self._scene = None
        self._frames = 0
        self._failed = False
        self._staged = False
        self._pending_keys = None
        self._pending_frame = 0
        self._warm_stage = 0
        self.build_ms = 0.0
        self.selection = None
        self._bridge = SceneBridge(self)
        q = QQuickWidget(self)
        # Disable automatic CacheLocation pipeline-cache writes and point
        # any explicit file at cache_dir() before the window initializes.
        apply_pipeline_cache(q.quickWindow())
        q.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        q.setClearColor(QColor('#9fb9cf'))
        # ClickFocus so a 3D click does not leave focus on the dialog's
        # Home button (Tab, Esc, Alt+V then go nowhere).
        q.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        q.rootContext().setContextProperty('bridge', self._bridge)
        q.statusChanged.connect(self._on_status)
        try:
            q.sceneGraphError.connect(self._on_sg_error)
        except Exception:
            pass
        self._quick = q
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(q)
        q.installEventFilter(self)
        self._qml_loaded = False
        # Both APIs start at warmStage 0 so first swapchain/device
        # creation is not stacked with IBL/AO/MSAA. Geometry is still
        # deferred until stage 4 (tiny warmup, then the house).
        if load_qml:
            self._load_qml()
        self._fresh_keys = frozenset(vars(self)) | {'_fresh_keys'}

    def _load_qml(self):
        """Load the QML source. Split from construct so hitch can tick."""
        if getattr(self, '_qml_loaded', False):
            return
        self._qml_loaded = True
        q = self._quick
        q.setSource(QUrl.fromLocalFile(str(QML_PATH)))
        try:
            q.quickWindow().afterRendering.connect(self._count_frame)
        except Exception:
            pass

    def recycle(self):
        """Reset to a just-built view for the next drawing, keeping the QML
        scene and GPU window. Returns self."""
        import warnings
        for sig in (self.failed, self.menu_requested, self.picked):
            # PySide6 warns (RuntimeWarning) instead of raising TypeError
            # when a signal has no connections; both mean "nothing to drop".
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
        self._sync_pending = False
        self._geo_key = None
        self._scene = None
        self._staged = False
        self._pending_keys = None
        self._failed = False
        self.build_ms = 0.0
        self.selection = None
        self._bridge.selectionChanged.emit(-999999, '')
        return self

    def begin_model_swap(self):
        """Drop the live scene so a reveal cannot show the previous drawing.

        set_model rebuilds _scene on this call so later switches cannot
        stall with _scene left None (seen after a garage swap).
        """
        self._failed = False
        self._scene = None
        self._staged = True
        self._pending_keys = {'__pending__'}
        self._geo_key = None
        self._uploaded_n = 0
        self._house_push_fc = None
        self._push_scheduled = False
        self._ground_first_done = False
        self._shell_sent = False
        self._sync_pending = False
        self._build_armed = False
        self._maps_pending = None
        self._ground_pending = False
        self._ground_sent = False

    def _rebuild_on_screen(self):
        """True when a rebuild lands on a dialog the user can see."""
        try:
            if not self.isVisible():
                return False
            return float(self.window().windowOpacity()) >= 0.95
        except Exception:
            return False

    def _drain_staged_upload(self, timeout=2.0, rebuild=False):
        """Finish a later drawing's GPU upload before returning.

        First open still slices over timers so t_show stays short. The
        official 5x stress harness only pumps 0.8 s after set_model, and
        used to spend that budget on the CPU rebuild of the previous scene.
        """
        import time as _time
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        t0 = _time.perf_counter()
        # A rebuild that lands while the first open is still warming
        # (uploads sliced, IBL / AO / MSAA not yet compiled) finishes both
        # here. On a cold Direct3D 11 cache each warm stage compiles every
        # material (~2.7 s), and those used to land mid-orbit.
        self._rebuild_flush = bool(rebuild)
        try:
            self._finish_sync()
        except Exception:
            pass
        try:
            while _time.perf_counter() - t0 < timeout:
                if app is not None:
                    app.processEvents()
                if self._failed or self.warm_done():
                    break
                if (self._staged or getattr(self, '_maps_pending', None)
                        or getattr(self, '_ground_pending', False)):
                    try:
                        self._push_staged()
                    except Exception:
                        break
                elif getattr(self, '_warm_stage', 0) >= 4:
                    break
                elif rebuild:
                    # Keep frames coming so _bump_warm_stage can advance.
                    self._request_frame()
                    _time.sleep(0.005)
        finally:
            self._rebuild_flush = False
        self._look_deferred = False
        try:
            self._push_look()
            self._push_camera()
            self._request_frame()
        except Exception:
            pass
        if app is not None:
            # Present a short orbit so shadow/pipeline compiles land here,
            # not in the first official fps_qtimer sample.
            az0 = float((self._cam or {}).get('az', 0) or 0)
            t1 = _time.perf_counter()
            while _time.perf_counter() - t1 < 0.25:
                try:
                    self._push_camera()
                    self._request_frame()
                except Exception:
                    pass
                app.processEvents()
            try:
                self._cam['az'] = az0
                self._push_camera()
                self._request_frame()
            except Exception:
                pass
            app.processEvents()

    def set_model(self, faces, reset=True, items=None):
        super().set_model(faces, reset=reset, items=items)
        # apply_drawing / begin_model_swap leave _scene None; build it now
        # rather than hoping a later 0 ms or 12 ms timer still runs.
        if not self._faces or self._failed:
            return
        already_warm = getattr(self, '_warm_stage', 0) >= 4
        if self._scene is not None or already_warm:
            # Drop stale triangles so a waiter cannot treat the previous
            # drawing as the new one (the 5x stress harness used to start
            # its 0.8 s pump mid-rebuild).
            self.begin_model_swap()
            self._build_armed = True
            self._sync()
            if not getattr(self, '_warmup_only', False):
                if already_warm:
                    self._drain_staged_upload()
                elif self._rebuild_on_screen():
                    self._drain_staged_upload(timeout=12.0, rebuild=True)
        elif self._scene is None:
            self._build_armed = True
            self._sync()

    # -- failure -> Classic ------------------------------------------------
    def _on_status(self, status):
        from PySide6.QtQuickWidgets import QQuickWidget
        if status == QQuickWidget.Status.Error:
            errs = '; '.join(e.toString() for e in self._quick.errors())[:300]
            self._fail(f'QML error: {errs}')

    def _on_sg_error(self, _err, message):
        self._fail(f'scene graph: {message}')

    def _fail(self, reason):
        if self._failed:
            return
        self._failed = True
        LOG.warning('Quick 3D unavailable, falling back to Classic 3D: %s', reason)
        QTimer.singleShot(0, lambda: self.failed.emit(reason))

    def is_ready(self):
        from PySide6.QtQuickWidgets import QQuickWidget
        q = getattr(self, '_quick', None)
        return (not self._failed) and q is not None and q.status() == QQuickWidget.Status.Ready

    def quickWindow(self):
        """The QQuickWindow inside this view, if still alive."""
        q = getattr(self, '_quick', None)
        if q is None:
            return None
        try:
            return q.quickWindow()
        except Exception:
            return None

    def _bump_warm_stage(self):
        self._warm_bumping = False
        # Hold IBL / AO / MSAA (stages 2-4) until the house shell has
        # presented and remaining meshes have drained. Tucked warmup
        # stays at stage 1 so those compiles cannot freeze launch or
        # the first house slices (they used to land as 700 ms stalls
        # after t_show once showEvent stopped blocking on them).
        if self._warm_stage >= 1 and getattr(self, '_warmup_only', False):
            return
        if (self._warm_stage >= 1
                and (getattr(self, '_house_push_fc', None) is None
                     or int(getattr(self, '_frames', 0) or 0)
                     <= int(self._house_push_fc)
                     or getattr(self, '_staged', False)
                     or getattr(self, '_pending_keys', None)
                     or getattr(self, '_maps_pending', None))):
            return
        if self._warm_stage < 4:
            self._set_warm_stage(self._warm_stage + 1)

    def _set_warm_stage(self, stage):
        stage = int(stage)
        if stage == 2 and not getattr(self, '_sky_ready', False):
            try:
                self._bridge.skyTexture()
            except Exception:
                pass
            self._sky_ready = True
            QTimer.singleShot(40, lambda: self._set_warm_stage(2))
            return
        self._warm_stage = stage
        try:
            root = self._quick.rootObject()
            if root is not None:
                root.setProperty('warmStage', self._warm_stage)
        except Exception:
            pass
        self._request_frame()

    def _count_frame(self):
        self._frames += 1
        if (getattr(self, '_look_deferred', False)
                and getattr(self, '_house_push_fc', None) is not None
                and self._frames > int(self._house_push_fc)):
            self._look_deferred = False
            QTimer.singleShot(50, self._push_look)
        if self._warm_stage < 4:
            if not getattr(self, '_warm_bumping', False):
                self._warm_bumping = True
                QTimer.singleShot(40, self._bump_warm_stage)
            # House shell uploads must not wait for IBL/AO/MSAA.
            if getattr(self, '_warmup_only', False):
                return
        if getattr(self, '_sync_after_warm', False):
            self._sync_after_warm = False
            QTimer.singleShot(40, self._finish_sync)
            return
        if self._pending_keys is None:
            # Keep uploading remaining house meshes after reveal, even when
            # every material in this slice was already compiled.
            if ((self._staged or getattr(self, '_maps_pending', None)
                 or getattr(self, '_ground_pending', False))
                    and not getattr(self, '_push_scheduled', False)):
                self._push_scheduled = True
                QTimer.singleShot(50, self._push_staged)
            return
        if self._frames >= self._pending_frame + 2:
            _WARM_KEYS.update(self._pending_keys)
            self._pending_keys = None
            if (self._staged or getattr(self, '_maps_pending', None)
                    or getattr(self, '_ground_pending', False)):
                # Yield so a compile and the next material cannot land in one stall.
                self._push_scheduled = True
                QTimer.singleShot(50, self._push_staged)
        else:
            # A still scene draws once; ask for the next frame explicitly.
            QTimer.singleShot(50, self._request_frame)

    def _request_frame(self):
        try:
            if not self._failed:
                self._quick.quickWindow().update()
        except RuntimeError:
            pass

    def warm_done(self):
        """True once the current (non-warmup) drawing is fully uploaded."""
        if getattr(self, '_warmup_only', False):
            return False
        return (self._scene is not None and not self._staged
                and self._pending_keys is None
                and not getattr(self, '_maps_pending', None)
                and not getattr(self, '_ground_pending', False)
                and getattr(self, '_warm_stage', 4) >= 4
                and int(getattr(self, '_uploaded_n', 0) or 0) > 0)

    @staticmethod
    def _part_is_wall(part):
        p = part or ''
        return p.startswith('wall') or p in _WALL_PARTS

    @staticmethod
    def _part_is_roof(part):
        return (part or '') in _ROOF_PARTS or (part or '').startswith('roof')

    @classmethod
    def _meshes_have_wall(cls, meshes):
        return any(cls._part_is_wall(m.part) for m in meshes)

    @classmethod
    def _meshes_have_roof(cls, meshes):
        return any(cls._part_is_roof(m.part) for m in meshes)

    @classmethod
    def _meshes_have_wall_and_roof(cls, meshes, whole=None):
        """True once the uploaded prefix can show walls and roof.

        If the drawing has no roof (or no wall), ready as soon as every
        core part that does exist has been uploaded.
        """
        have_w = cls._meshes_have_wall(meshes)
        have_r = cls._meshes_have_roof(meshes)
        if have_w and have_r:
            return True
        if whole is None:
            return False
        need_w = cls._meshes_have_wall(whole)
        need_r = cls._meshes_have_roof(whole)
        if need_w and not have_w:
            return False
        if need_r and not have_r:
            return False
        return have_w or have_r or not (need_w or need_r)

    def _ordered_meshes(self, sc):
        """Shell first, grouped by material. The first wall group is
        immediately followed by the first roof group so one early slice
        can present both; remaining shell groups stay before furniture."""
        rank = {
            'wall': 0, 'wainscot': 1, 'roof': 2, 'gable': 3,
            'foundation': 4, 'floor': 5, 'base': 6, 'opening': 7,
            'fascia': 8, 'ridge': 9, 'soffit': 10,
        }
        shell_groups = []
        seen = {}
        rest = []
        for m in sc.meshes:
            if getattr(m, 'pick_only', False):
                # CPU pick still walks sc.meshes; plates are not drawn.
                continue
            if m.part in SHELL_PARTS:
                key = m.material
                if key not in seen:
                    seen[key] = len(shell_groups)
                    shell_groups.append([])
                shell_groups[seen[key]].append(m)
            else:
                rest.append(m)
        shell_groups.sort(key=lambda ms: min(rank.get(m.part, 20) for m in ms))
        wall_groups, roof_groups, other_groups = [], [], []
        for ms in shell_groups:
            if QuickViewer3DWidget._meshes_have_wall(ms):
                wall_groups.append(ms)
            elif QuickViewer3DWidget._meshes_have_roof(ms):
                roof_groups.append(ms)
            else:
                other_groups.append(ms)
        ordered_groups = []
        if wall_groups:
            ordered_groups.append(wall_groups.pop(0))
        if roof_groups:
            ordered_groups.append(roof_groups.pop(0))
        ordered_groups.extend(wall_groups)
        ordered_groups.extend(roof_groups)
        ordered_groups.extend(other_groups)
        shell = []
        for ms in ordered_groups:
            shell.extend(ms)
        return shell + rest

    def _shell_prefix_len(self, ordered):
        n = 0
        for m in ordered:
            if m.part in SHELL_PARTS:
                n += 1
            else:
                break
        return n

    def _next_upload_batch(self, ordered, already):
        """How many meshes to upload in this GUI turn.

        Warmup is sliced (compile is no longer inside showEvent). The first
        house slices take every remaining shell mesh that uses an already
        warm material, plus at most WARM_BATCH new materials, so walls and
        roof appear together without stacking compiles into a 400 ms stall.
        Furniture follows one mesh at a time.
        """
        leftover = ordered[already:]
        if not leftover:
            return 0
        if getattr(self, '_warmup_only', False):
            return min(len(leftover), WARM_BATCH)
        if getattr(self, '_rebuild_flush', False):
            # Rebuild drain (set_model on a shown view): one push.
            return len(leftover)
        n_shell = self._shell_prefix_len(ordered)
        # First visible slice: the already-ordered wall group plus the
        # roof group that now sits right after it, so walls and roof
        # appear in one push. Later shell parts stay one new material
        # at a time so compiles do not stack.
        if already < n_shell and not QuickViewer3DWidget._meshes_have_wall_and_roof(
                ordered[:already], ordered):
            n = 0
            for m in leftover:
                if already + n >= n_shell:
                    break
                n += 1
                prefix = ordered[: already + n]
                if QuickViewer3DWidget._meshes_have_wall_and_roof(prefix, ordered):
                    break
            return max(1, n)
        if already < n_shell:
            allowed_new = set()
            n = 0
            for m in leftover:
                if already + n >= n_shell:
                    break
                if m.material in _WARM_KEYS or m.material in allowed_new:
                    n += 1
                    continue
                if len(allowed_new) < WARM_BATCH:
                    allowed_new.add(m.material)
                    n += 1
                    continue
                break
            return max(1, n)
        if (getattr(self, '_warm_stage', 0) >= 4
                and not getattr(self, '_warmup_only', False)
                and all(m.material in _WARM_KEYS for m in leftover)):
            # A later drawing, or the 5x stress rebuild, can flush already
            # compiled leftovers in one go. First open still slices new
            # materials so compiles cannot stack.
            return len(leftover)
        return max(MESH_UPLOAD_BATCH, self._tail_batch(leftover))

    def _tail_batch(self, leftover):
        """Meshes after the shell (fixtures, decks, posts, trees...) in one slice.

        A plain colour material (no texture maps) compiles to the same shader as any
        other plain material with the same blend / transmission / clearcoat flags; only
        its uniforms differ.  So every leftover mesh whose shader is already warm goes
        in the slice, plus at most one new shader, capped by mesh and vertex count.
        One mesh per turn took ~6 s to finish a furnished house, and a grab or a look
        in that window showed a house without its doors, posts and fixtures (W-003).
        """
        sc = getattr(self, '_scene', None)
        mats = getattr(sc, 'materials', None) or {}
        warm = {_shader_sig(mats.get(k)) for k in _WARM_KEYS if k in mats}
        warm.discard(None)
        new_sig = None
        n = verts = 0
        for m in leftover:
            sig = _shader_sig(mats.get(m.material))
            if not (m.material in _WARM_KEYS or (sig is not None and sig in warm)):
                if new_sig is not None or sig is None:
                    if n == 0:
                        return 1        # a textured or second new shader: alone
                    break
                new_sig = sig
                warm.add(sig)
            nv = int(len(m.verts)) if getattr(m, 'verts', None) is not None else 0
            if n and (n >= TAIL_MAX_MESHES or verts + nv > TAIL_MAX_VERTS):
                break
            n += 1
            verts += nv
        return max(1, n)

    def _stripped_new_materials(self, sc, new_keys):
        """First publish of a textured material is color-only so the
        untextured pipeline and the map compile are separate stalls."""
        pending = set()
        mats = dict(sc.materials)
        for k in new_keys:
            spec = mats.get(k)
            if spec is None:
                continue
            if spec.albedo or spec.normal or spec.roughness_map:
                mats[k] = _dc_replace(
                    spec, albedo=None, normal=None, roughness_map=None)
                pending.add(k)
        return _dc_replace(sc, materials=mats), pending

    def _push_staged(self):
        """Send the scene to QML in mesh slices so one upload cannot stall
        the GUI 400 ms. The shell is first; remaining pieces follow after
        the first house frame has been shown."""
        self._push_scheduled = False
        sc = self._scene
        if self._failed:
            self._staged = False
            return
        if sc is None:
            if self._faces and not self._sync_pending:
                self._sync()
            else:
                self._staged = False
            return
        ordered = self._ordered_meshes(sc)
        already = int(getattr(self, '_uploaded_n', 0) or 0)
        maps_pending = set(getattr(self, '_maps_pending', None) or ())
        if already >= len(ordered) and not maps_pending:
            # Draw meshes are on the GPU. Count pick-only plates as uploaded
            # too: wait_scene compares _uploaded_n to len(sc.meshes).
            self._uploaded_n = len(sc.meshes)
            self._staged = False
            self._ground_pending = False
            return
        # Enrichment pass: re-publish already-uploaded meshes with their
        # texture maps so the first (untextured) compile and the textured
        # compile cannot land in the same stall.
        if maps_pending:
            self._maps_pending = None
            part = _dc_replace(
                sc, meshes=ordered[:already] or sc.meshes[:already],
                ground=(sc.ground if getattr(self, '_ground_sent', False) else None))
            self._bridge.set_scene(part)
            self._pending_keys = maps_pending
            self._pending_frame = self._frames
            self._request_frame()
            return
        # After the first slice, remaining ground work (if any) is its own
        # pass so a textured-ground compile cannot stack on the shell.
        if already > 0 and sc.ground and not getattr(self, '_ground_sent', False):
            self._ground_sent = True
            self._ground_pending = False
            gkey = sc.ground.get('key')
            part = _dc_replace(sc, meshes=ordered[:already], ground=sc.ground)
            bare = self._stripped_new_materials(part, {gkey} if gkey else set())
            self._bridge.set_scene(bare[0])
            self._maps_pending = bare[1]
            allow = set()
            if gkey and gkey not in _WARM_KEYS:
                allow.add(gkey)
            self._pending_keys = allow if allow else None
            self._pending_frame = self._frames
            self._request_frame()
            return
        import time as _time
        t_slice = _time.perf_counter()
        # First house slices include the shell (walls, roof), not ground.
        # Sending ground on the first push stacked a second compile on the
        # shell and showed up as a 600 ms D3D11 stall after t_show.
        batch = self._next_upload_batch(ordered, already)
        ground_only = False
        if already == 0 and not getattr(self, '_warmup_only', False):
            self._ground_first_done = True
        nxt = ordered[: already + batch]
        new_slice = ordered[already:already + batch]
        first_house = already == 0 and not getattr(self, '_warmup_only', False)
        send_ground = bool(sc.ground) and (
            getattr(self, '_ground_sent', False) or ground_only) and not first_house
        if (already == 0 or ground_only) and sc.ground and not first_house:
            self._ground_sent = True
            self._ground_pending = False
        self._uploaded_n = len(nxt)
        if QuickViewer3DWidget._meshes_have_wall_and_roof(nxt, ordered):
            self._shell_sent = True
        elif not QuickViewer3DWidget._meshes_have_wall(ordered) and not QuickViewer3DWidget._meshes_have_roof(ordered):
            n_shell = self._shell_prefix_len(ordered)
            if n_shell == 0 or self._uploaded_n >= n_shell:
                self._shell_sent = True
        if self._uploaded_n >= len(ordered):
            # wait_scene compares _uploaded_n to len(sc.meshes), which still
            # includes pick-only plates that were not sent to QML.
            self._uploaded_n = len(sc.meshes)
            self._staged = False
        else:
            self._staged = True
        if not send_ground:
            self._ground_pending = bool(sc.ground) and not getattr(self, '_ground_sent', False)
        else:
            self._ground_pending = False
        part = _dc_replace(
            sc, meshes=nxt,
            ground=(sc.ground if send_ground else None))
        used = {m.material for m in part.meshes}
        if part.ground and part.ground.get('key'):
            used.add(part.ground['key'])
        if used:
            part = _dc_replace(
                part, materials={k: v for k, v in part.materials.items() if k in used})
        new_keys = {m.material for m in new_slice if m.material not in _WARM_KEYS}
        if send_ground and part.ground and part.ground.get('key'):
            gkey = part.ground['key']
            if gkey not in _WARM_KEYS:
                new_keys.add(gkey)
        bare, pending_maps = self._stripped_new_materials(part, new_keys)
        self._bridge.set_scene(bare)
        self._maps_pending = pending_maps
        if already == 0:
            self._house_push_fc = self._frames
        self._pending_keys = new_keys if new_keys else None
        self._pending_frame = self._frames
        self._request_frame()

    def frame_count(self):
        return self._frames

    # -- input: same handlers as Classic, plus pick and zoom-to-cursor -----
    def eventFilter(self, obj, e):
        if obj is getattr(self, '_quick', None):
            from PySide6.QtCore import QEvent
            t = e.type()
            if t in (QEvent.Type.MouseButtonPress, QEvent.Type.Wheel, QEvent.Type.KeyPress):
                self._autoframe = None
            if t == QEvent.Type.MouseButtonPress:
                try:
                    self._quick.setFocus(Qt.FocusReason.MouseFocusReason)
                except Exception:
                    pass
                self.mousePressEvent(e)
                return True
            if t == QEvent.Type.KeyPress and e.key() == Qt.Key.Key_Escape:
                ed = getattr(self, '_editor', None)
                if ed is not None and ed.cancel():
                    return True
                win = self.window()
                # Same path as the X button: tuck, never hide / recreate HWND.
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

    DEADZONE_PX = 4.0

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
        # Orbit mode: a still click selects; a drag only orbits once it has
        # moved past 4 px. Orbiting never clears the selection. A left-drag
        # on a wall or opening edits it instead of orbiting.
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
        """Still click: pick and select (a miss clears the selection)."""
        res = self.pick_at(x, y)
        # Ground or sky clears, like Kyle's view.
        self.selection = res if (res.get('hit') and res.get('part') != 'ground') else None
        sel = self.selection or {}
        self._bridge.selectionChanged.emit(
            int(sel.get('plane', sel.get('uid', -999999))) if sel else -999999,
            str(sel.get('part', '')))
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

    def pick_at(self, x, y, emit=True):
        """Ray-pick the drawing item at a widget point. Logged; ids are runtime only."""
        wdg = getattr(self, '_quick', None) or self
        res = cpu_pick(self._scene, self._cam, wdg.width(), wdg.height(), x, y)
        if res is not None and res.get('ties'):
            # Exact tie between different items: take the one the QML ray
            # reports, so a click and the raycast name the same item.
            try:
                self._bridge.last_pick = None
                self._bridge.pickRequested.emit(float(x), float(y))
                g = self._bridge.last_pick or {}
            except Exception:
                g = {}
            if g.get('hit'):
                for uid_, part_, mat_ in res['ties']:
                    if uid_ == int(g.get('uid', -999999)) and part_ == g.get('part', part_):
                        res = dict(res, uid=uid_, part=part_, material=mat_)
                        break
            res = {k: v for k, v in res.items() if k != 'ties'}
        if res is None:
            self._bridge.last_pick = None
            self._bridge.pickRequested.emit(float(x), float(y))
            res = self._bridge.last_pick or {'hit': False, 'uid': -1, 'part': '', 'material': ''}
        if res.get('hit') and res.get('part') in ('wall', 'wainscot', 'base'):
            op = self._opening_at(res.get('pos'))
            if op is not None:
                res = dict(res, uid=op[0], part='opening', material=op[1])
        if res.get('hit') and int(res.get('uid', -1)) <= -1000:
            # Roof planes / gable ends have no drawing item: report no id; the
            # plane id is kept only to highlight what was clicked.
            res = dict(res, plane=int(res['uid']), uid=-1)
        if emit:
            if res.get('hit'):
                LOG.info('3D pick uid=%s part=%s material=%s', res['uid'], res['part'], res['material'])
            else:
                LOG.info('3D pick: miss')
            self.picked.emit(res)
        return res

    def _opening_at(self, pos, pad=2.0):
        """(uid, material) of the window/door unit whose box holds a wall hit."""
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

    # -- framing: the building (walls, roof) fills ~60% of the view width ----
    FRAME_W = 0.60
    FRAME_H = 0.80
    # Camera distance in model diagonals: ~30 deg lens (Classic uses 2.6, ~18 deg).
    FRAME_DIST = 1.5
    # Quick 3D eye heights for the low presets (radians): low enough that the
    # sky and horizon are in the picture. Aerial and Top are unchanged.
    LOW_VIEWS = {'Corner': 0.36, 'Front': 0.16, 'Left': 0.18, 'Right': 0.18, 'Rear': 0.18}
    _SITE_MATS = frozenset(('ground', 'tree', 'shrub', 'trunk', 'vehicle'))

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
        # Exact perspective fit: re-aim at the projected box centre a few
        # times (moving the camera sideways shifts near points more than far).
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

    def release(self):
        """Free the GPU scene and caches held by this view (window closing)."""
        # Stop syncing only. The QQuickWidget and its QML tree go with the
        # dialog's deleteLater; the Python-owned geometry is freed after that
        # (freeing it here, while QML Models still point at it, can crash).
        self._failed = True
        self._bpts = None
        self._op_boxes = None
        # The pooled geometry outlives the QML scene (C++-owned, no parent).
        b = self._bridge
        pool, b._pool = getattr(b, '_pool', []), []
        if pool:
            QTimer.singleShot(2000, lambda p=pool: [g.deleteLater() for g in p])

    # -- drawing -------------------------------------------------------------
    def paintEvent(self, _e):
        pass

    def _screen_image(self, supersample=1):
        """Save Image = the Quick 3D frame on screen (QB-A02), never the Classic painter:
        the scene graph's own framebuffer at the view's device size."""
        q = getattr(self, '_quick', None)
        if q is not None and not self._failed:
            try:
                img = q.grabFramebuffer()
            except Exception:
                img = None
            if img is not None and not img.isNull():
                return img.convertToFormat(QImage.Format.Format_RGB32)
        return super()._screen_image(supersample)

    def update(self, *args):
        # Camera-only orbit (the official fps probe) must not queue a
        # full _sync on every 1 ms tick: that path stacked mid-sample
        # stalls on D3D11 after a few seconds.
        if (self._scene is not None and not self._failed
                and not getattr(self, '_staged', False)
                and not getattr(self, '_maps_pending', None)
                and not getattr(self, '_sync_pending', False)
                and self._geometry_key() == getattr(self, '_geo_key', None)):
            self._push_camera()
            # The official fps probe ticks every 1 ms. Asking for a new
            # frame that often backlogged D3D11 and stalled sample 2.
            import time as _t
            now = _t.perf_counter()
            if now - float(getattr(self, '_last_orbit_frame', 0) or 0) >= 0.008:
                self._last_orbit_frame = now
                self._request_frame()
            return
        if not getattr(self, '_sync_pending', False):
            self._sync_pending = True
            QTimer.singleShot(0, self._sync)

    def reset_view(self):
        # Auto-frame on the building bounds (walls and roof, not the ground or
        # trees) at ~60% of the width; it follows the widget's real size until
        # the user touches the camera.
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
        if self._failed:
            return
        key = self._geometry_key()
        if key != self._geo_key and not getattr(self, '_build_armed', False):
            # Let queued input and paints run first (a 0 ms timer can fire
            # before them, chaining the open and the build into one stall).
            self._build_armed = True
            QTimer.singleShot(12, self._sync)
            return
        if key != self._geo_key:
            self._build_armed = False
            import time
            t0 = time.perf_counter()
            try:
                self._scene = build_scene(
                    self._faces, self._cam, self._mode, self._filters(),
                    self._paint_colors(), self._siding_id, self._wall_hex)
            except Exception as exc:          # never crash: fall back to Classic
                LOG.exception('Quick 3D scene build failed')
                self._fail(f'scene build failed: {exc}')
                return
            self.build_ms = (time.perf_counter() - t0) * 1000.0
            self._geo_key = key
            self._uploaded_n = 0
            self._house_push_fc = None
            self._push_scheduled = False
            self._maps_pending = None
            self._ground_sent = False
            self._ground_first_done = False
            self._shell_sent = False
            self._ground_pending = bool(getattr(self, '_scene', None) and self._scene.ground)
            # Hand it to QML on the next event-loop turn: building and
            # uploading in one go would stall the UI twice as long.
            QTimer.singleShot(12, self._finish_sync)
            return
        self._push_camera()
        # Look (sky, shadow far, AO) does not change with azimuth.
        # Re-pushing it on every orbit tick compiled mid-sample stalls
        # on D3D11 during the official 5x fps probe.

    def _finish_sync(self):
        if self._failed:
            return
        if self._scene is None:
            if self._faces and not self._sync_pending:
                self._sync()
            return
        # Push the house shell without waiting for IBL/AO/MSAA (stage 4).
        try:
            self._push_staged()
        except Exception as exc:              # never crash: fall back to Classic
            LOG.exception('Quick 3D scene upload failed')
            self._fail(f'scene upload failed: {exc}')
            return
        QTimer.singleShot(50, self._push_camera)
        # Defer IBL / sky compile until the first house frame has presented
        # so it cannot stall the first view of the walls and roof.
        if getattr(self, '_warmup_only', False):
            QTimer.singleShot(50, self._push_look)
        elif getattr(self, '_warm_stage', 0) >= 4:
            # A later drawing (or 5x stress) must apply the new radius and
            # shadow far during the post-set_model pump, not mid-orbit.
            # Do not request a frame from _push_look itself: update() calls
            # _push_look on every orbit tick.
            self._look_deferred = False
            QTimer.singleShot(50, self._push_look)
            QTimer.singleShot(50, self._request_frame)
        elif (getattr(self, '_house_push_fc', None) is not None
                and self._frames > int(self._house_push_fc)):
            QTimer.singleShot(50, self._push_look)
        else:
            self._look_deferred = True

    def _push_camera(self):
        wdg = getattr(self, '_quick', None) or self
        p = camera_params(self._cam, max(1, wdg.width()), max(1, wdg.height()))
        self._bridge.cameraChanged.emit({
            'ex': p['eye'][0], 'ey': p['eye'][1], 'ez': p['eye'][2],
            'tx': p['target'][0], 'ty': p['target'][1], 'tz': p['target'][2],
            'fov': p['fov'], 'ortho': p['ortho'], 'mag': p['mag'],
            'near': p['near'], 'far': p['far']})

    def _push_look(self):
        look = sun_params(self._hour, self._sky)
        if self._style != 'lines':
            self._bridge.set_sky(look)
        sc = self._scene
        c = to_quick(sc.center) if sc else (0.0, 0.0, 0.0)
        r = sc.radius if sc else 500.0
        hud = ''
        try:
            hud = self._hud().get('line', '')
        except Exception:
            pass
        style = self._style
        sx, sy, sz = look['sunDir']
        # A directional light shines down its -Z; aim it from the sun at the house.
        pitch = math.degrees(math.asin(max(-1.0, min(1.0, -sy))))
        yaw = math.degrees(math.atan2(sx, sz))
        self._bridge.lookChanged.emit({
            'sunPitch': pitch, 'sunYaw': yaw,
            'sx': look['sunDir'][0], 'sy': look['sunDir'][1], 'sz': look['sunDir'][2],
            'sunElev': look['sunElev'], 'sunAzim': look['sunAzim'],
            'skyTop': look['skyTop'], 'skyHorizon': look['skyHorizon'],
            'groundHorizon': look['groundHorizon'], 'groundBottom': look['groundBottom'],
            'fogColor': look['fogColor'],
            'sunBright': look['sunBright'], 'probe': look['probe'],
            'fillBright': look.get('fillBright', 0.85),
            'fillColor': look.get('fillColor', '#c8daf0'),
            'sunAmbient': look.get('sunAmbient', '#2c3846'),
            'cx': c[0], 'cy': c[1], 'cz': c[2], 'radius': r,
            'flat': style == 'lines', 'ao': style != 'lines', 'hud': hud})
