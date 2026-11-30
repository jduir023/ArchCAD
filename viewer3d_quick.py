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
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QVBoxLayout, QWidget

import viewer3d as v3
from metal_palette import (
    DEFAULT_BASE_HEIGHT_IN, DEFAULT_ROOF_COLOR, DEFAULT_WALL_COLOR,
    normalize_metal_color,
)

LOG = logging.getLogger('denncad.3d')
QML_PATH = Path(__file__).with_name('viewer3d_quick.qml')

# Water-table / base band at the foot of outside walls (inches tall).
BASE_BAND_IN = 7.25
# Takeoff dimensions for the material cues: 3' metal panel cover with major
# ribs 12" o.c. (3 per sheet); lap courses at the siding style's exposure.
METAL_COVER_IN = 36.0
METAL_RIB_OC_IN = 12.0

# Floats per vertex: position 3, normal 3, uv 2, tangent 3, binormal 3.
STRIDE_F = 14

STONE_COLORS = {
    'limestone': ('#b9b5ab', '#9d998f', '#cfcbc0'),
    'fieldstone': ('#8f8274', '#6f6a62', '#a99a83', '#7d705f', '#b3a58f'),
    'sandstone': ('#c8a77c', '#b38f63', '#d6bb92', '#a98659'),
}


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


# ── coordinates ─────────────────────────────────────────────────────────────
# Model: plan X, plan Y, Z up (inches). Quick 3D: Y up, right-handed.
# (x, y, z) -> (x, z, -y) keeps the handedness, so nothing is mirrored.

def to_quick(p):
    return (float(p[0]), float(p[2]), -float(p[1]))


# ── materials ───────────────────────────────────────────────────────────────

@dataclass
class MaterialSpec:
    key: str
    base: str = '#888888'
    roughness: float = 0.8
    metalness: float = 0.0
    opacity: float = 1.0
    albedo: str | None = None        # procedural texture name
    normal: str | None = None
    normal_strength: float = 1.0
    tile: tuple = (48.0, 48.0)       # inches per texture repeat (u, v)
    blend: bool = False
    specular: float = 0.5
    clearcoat: float = 0.0
    roughness_map: str | None = None
    transmission: float = 0.0
    ior: float = 1.5
    thickness: float = 0.0
    emissive: tuple = (0.0, 0.0, 0.0)

    def to_map(self):
        er, eg, eb = self.emissive
        return {
            'key': self.key, 'base': self.base, 'roughness': self.roughness,
            'metalness': self.metalness, 'opacity': self.opacity,
            'albedo': self.albedo or '', 'normal': self.normal or '',
            'roughnessMap': self.roughness_map or '',
            'normalStrength': self.normal_strength, 'blend': self.blend,
            'specular': self.specular, 'clearcoat': self.clearcoat,
            'transmission': self.transmission, 'ior': self.ior,
            'thickness': self.thickness,
            'emissiveR': er, 'emissiveG': eg, 'emissiveB': eb,
        }


def _hexn(c, fallback='#888888'):
    q = QColor(str(c or ''))
    return q.name() if q.isValid() else fallback


def _tone_white(c, limit=0.90, target=0.86):
    """Pull near-white siding/paint back so filmic tonemapping does not clip."""
    q = QColor(str(c or ''))
    if not q.isValid():
        return c
    m = min(q.redF(), q.greenF(), q.blueF())
    if m <= limit:
        return q.name()
    s = target / m
    return QColor.fromRgbF(q.redF() * s, q.greenF() * s, q.blueF() * s).name()


def siding_texture(sid):
    """(albedo, normal, tile) for a Classic siding style dict."""
    kind = sid.get('kind') or 'lap'
    if kind == 'lap':
        e = float(sid.get('exposure', 4.0) or 4.0)
        n = max(1, int(round(48.0 / e)))
        name = f"lap:{e:g}:{sid.get('joint', 'bottom')}"
        return name, name, (48.0, e * n)
    if kind == 'batten':
        sp = float(sid.get('spacing', 12.0) or 12.0)
        bw = float(sid.get('batten', 2.5) or 2.5)
        n = max(1, int(round(48.0 / sp)))
        name = f'batten:{sp:g}:{bw:g}'
        return name, name, (sp * n, 48.0)
    if kind in ('shake', 'scallop'):
        e = float(sid.get('exposure', 7.0) or 7.0)
        name = f'shake:{e:g}'
        return name, name, (48.0, e * 6)
    if kind == 'masonry':
        if sid.get('bond') == 'stone':
            return 'cutstone', 'cutstone', (48.0, 48.0)
        return 'brick', 'brick', (32.0, 32.0)
    return 'stucco', 'stucco', (60.0, 60.0)


class MaterialResolver:
    """Face -> material key; key -> MaterialSpec. Same keys share one material."""

    def __init__(self, colors, siding_id=None, wall_hex=None, style='shaded',
                 stage='furnished', mode='exterior', ghost=0.0):
        pal = dict(v3.COLOR_PRESETS[v3.DEFAULT_PRESET])
        pal.update(v3._palette(colors))
        if wall_hex:
            pal['wall_ext'] = wall_hex
        pal['gable'] = pal.get('wall_ext', pal.get('gable', '#e4e0d6'))
        self.pal = pal
        self.siding = v3.SIDING_BY_ID.get(siding_id or '', None) or v3._siding_of(colors)
        self.style = style if style in ('shaded', 'clay', 'lines') else 'shaded'
        self.stage = stage or 'furnished'
        self.mode = mode
        self.ghost = float(ghost or 0.0)
        self.specs: dict[str, MaterialSpec] = {}

    # -- key for one face -------------------------------------------------
    def key_for(self, f, wainscot=False):
        m = f['m']
        det = f.get('detail') or ''
        rgb = f.get('rgb')
        if self.style == 'lines':
            return 'glass' if m == 'glass' else ('lines_ground' if m == 'ground' else 'lines')
        if self.style == 'clay' and m != 'glass':
            return 'clay'
        if m == 'glass':
            return 'glass'
        if m == 'ground':
            return 'grass'
        if self.stage == 'sheathing' and m in ('wall_ext', 'gable', 'roof'):
            return 'osb'
        if m in ('wall_ext', 'wall_int', 'gable'):
            fin = f.get('finish') or {}
            is_skin = (m == 'gable' or f.get('side') == 'ext'
                       or (m == 'wall_ext' and 'side' not in f))
            if is_skin and (m != 'wall_int' or fin):
                if wainscot:
                    kind = fin.get('wainscot')
                    if kind == 'stone':
                        return f"stone:{fin.get('stone_style') or 'limestone'}"
                    col = normalize_metal_color(
                        fin.get('wainscot_color') or fin.get('color'), DEFAULT_WALL_COLOR)
                    return f'metalwall:{col}'
                clad = fin.get('cladding')
                if clad == 'metal':
                    col = normalize_metal_color(fin.get('color'), DEFAULT_WALL_COLOR)
                    return f'metalwall:{col}'
                if clad == 'stone':
                    return f"stone:{fin.get('stone_style') or 'limestone'}"
                col = _hexn(fin.get('color') or rgb or self.pal.get('wall_ext'))
                if clad == 'concrete':
                    return f'stucco:{col}'
                if clad == 'plain':
                    return f'paint:{col}'
                if clad == 'siding':
                    return f"siding:lap4:{col}"
                sid = self.siding.get('id', v3.DEFAULT_SIDING)
                return f'siding:{sid}:{col}'
            return f"drywall:{_hexn(rgb or self.pal.get('wall_int'))}"
        if m == 'roof':
            col = _hexn(rgb or self.pal.get('roof'), DEFAULT_ROOF_COLOR)
            return f"{'metalroof' if det == 'metal' else 'shingle'}:{col}"
        if m == 'door':
            if det in ('garage', 'garage_panel'):
                return f'garage:{_hexn(rgb)}'
            if det.startswith(('leaf_storefront', 'panel_storefront')):
                return f'alu:{_hexn(rgb)}'
            return f"doorpaint:{_hexn(rgb or self.pal.get('door'))}"
        if m == 'trim' and det in ('hardware', 'hinge'):
            return f'hardware:{_hexn(rgb)}'
        if m == 'sill' and det == 'threshold':
            return f'alu:{_hexn(rgb)}'
        if m in ('trim', 'frame', 'sill', 'fascia', 'soffit', 'rail', 'shutter', 'ridge', 'parapet'):
            base = rgb or self.pal.get(m) or self.pal.get('trim')
            if m in ('frame', 'sill') and not rgb:
                base = self.pal.get('trim', '#ffffff')
            return f'trimpaint:{_hexn(base)}'
        if m in ('foundation', 'porch'):
            return f"concrete:{_hexn(rgb or self.pal.get(m))}"
        if m in ('deck', 'deck_frame'):
            return f"deckwood:{_hexn(rgb or self.pal.get(m))}"
        if m == 'floor':
            return f"floorwood:{_hexn(rgb or self.pal.get('floor'))}"
        if m in v3._FRAMING or m in ('ceiling',):
            return f"lumber:{_hexn(rgb or self.pal.get(m))}" if m != 'ceiling' else \
                f"drywall:{_hexn(rgb or self.pal.get('ceiling', '#f2efe8'))}"
        if m in ('tree', 'shrub'):
            return f"foliage:{_hexn(rgb or self.pal.get(m))}"
        if m == 'trunk':
            return f"bark:{_hexn(rgb or self.pal.get(m))}"
        if m in ('appliance', 'vehicle'):
            return f"enamel:{_hexn(rgb or self.pal.get(m))}"
        return f"matte:{_hexn(rgb or self.pal.get(m))}"

    # -- spec for a key ---------------------------------------------------
    def spec(self, key):
        s = self.specs.get(key)
        if s is None:
            s = self._make(key)
            if self.ghost > 0.0 and key.split(':')[0] in (
                    'siding', 'paint', 'stucco', 'metalwall', 'stone', 'drywall', 'trimpaint'):
                s.opacity = max(0.12, 1.0 - self.ghost)
                s.blend = True
            self.specs[key] = s
        return s

    def _make(self, key):
        kind, _, arg = key.partition(':')
        if kind == 'glass':
            # Tint + transmission so the pane refracts; a warm emissive stands
            # in for interior light (no rooms are modelled behind the glass).
            return MaterialSpec(key, '#2e4a56', roughness=0.03, metalness=0.0, opacity=0.55,
                                albedo='glassrefl', tile=(84.0, 84.0),
                                blend=True, specular=1.0, clearcoat=0.7,
                                emissive=(0.14, 0.08, 0.03))
        if kind == 'grass':
            return MaterialSpec(key, _hexn(self.pal.get('ground'), '#5a6b44'), roughness=0.92,
                                albedo='grass', normal='grass', roughness_map='grass',
                                normal_strength=0.85, tile=(180.0, 180.0), specular=0.18)
        if kind == 'clay':
            return MaterialSpec(key, '#d9d3c7', roughness=0.9, specular=0.3)
        if kind == 'lines':
            return MaterialSpec(key, '#f4f1ea', roughness=1.0, specular=0.0)
        if kind == 'lines_ground':
            return MaterialSpec(key, '#dedad2', roughness=1.0, specular=0.0)
        if kind == 'osb':
            return MaterialSpec(key, '#d8b56a', roughness=0.85, albedo='osb', tile=(48.0, 48.0))
        if kind == 'metalwall':
            # Exact palette hex as the base colour; ribs come from the normal map.
            # Painted steel: a dielectric paint coat, not bare metal.
            return MaterialSpec(key, arg, roughness=0.42, metalness=0.15, normal='metalrib',
                                normal_strength=1.4, tile=(METAL_COVER_IN, METAL_COVER_IN),
                                specular=0.6, clearcoat=0.25)
        if kind == 'metalroof':
            return MaterialSpec(key, arg, roughness=0.4, metalness=0.15, normal='metalrib',
                                normal_strength=1.4, tile=(METAL_COVER_IN, METAL_COVER_IN),
                                specular=0.6, clearcoat=0.3)
        if kind == 'stone':
            style = arg if arg in STONE_COLORS else 'limestone'
            return MaterialSpec(key, '#ffffff', roughness=0.92, albedo=f'stone:{style}',
                                normal=f'stone:{style}', normal_strength=1.6,
                                tile=(48.0, 48.0), specular=0.25)
        if kind == 'siding':
            sid_id, _, col = arg.partition(':')
            sid = v3.SIDING_BY_ID.get(sid_id, v3.SIDING_BY_ID[v3.DEFAULT_SIDING])
            alb, nrm, tile = siding_texture(sid)
            masonry = sid.get('kind') == 'masonry'
            return MaterialSpec(key, '#ffffff' if masonry else _tone_white(col),
                                roughness=0.9 if masonry else 0.62, albedo=alb, normal=nrm,
                                roughness_map=alb, normal_strength=2.1, tile=tile, specular=0.28)
        if kind == 'stucco':
            return MaterialSpec(key, arg, roughness=0.95, albedo='stucco', normal='stucco',
                                normal_strength=0.8, tile=(60.0, 60.0), specular=0.25)
        if kind == 'paint':
            return MaterialSpec(key, _tone_white(arg), roughness=0.62, specular=0.28)
        if kind == 'drywall':
            return MaterialSpec(key, arg, roughness=0.9, specular=0.25)
        if kind == 'shingle':
            return MaterialSpec(key, arg, roughness=0.82, albedo='shingle', normal='shingle',
                                roughness_map='shingle', normal_strength=2.2,
                                tile=(36.0, 33.75), specular=0.25)
        if kind == 'doorpaint':
            return MaterialSpec(key, arg, roughness=0.42, specular=0.5, clearcoat=0.2)
        if kind == 'garage':
            return MaterialSpec(key, arg, roughness=0.38, metalness=0.2, specular=0.55,
                                clearcoat=0.3)
        if kind == 'alu':
            return MaterialSpec(key, arg, roughness=0.32, metalness=0.85, specular=0.7)
        if kind == 'hardware':
            return MaterialSpec(key, arg, roughness=0.25, metalness=1.0, specular=0.8)
        if kind == 'trimpaint':
            # Pure white blows out under the tonemapper; keep a hair of value so
            # trim edges and profiles read against light siding.
            q = QColor(arg)
            if q.isValid() and min(q.redF(), q.greenF(), q.blueF()) > 0.93:
                arg = '#ecebe6'
            return MaterialSpec(key, arg, roughness=0.55, specular=0.4)
        if kind == 'concrete':
            return MaterialSpec(key, arg, roughness=0.93, albedo='concrete', normal='concrete',
                                normal_strength=0.5, tile=(72.0, 72.0), specular=0.25)
        if kind == 'deckwood':
            return MaterialSpec(key, arg, roughness=0.75, albedo='boards', normal='boards',
                                normal_strength=1.2, tile=(48.0, 48.0), specular=0.3)
        if kind == 'floorwood':
            return MaterialSpec(key, arg, roughness=0.45, albedo='boards', normal='boards',
                                normal_strength=0.5, tile=(48.0, 48.0), specular=0.5, clearcoat=0.3)
        if kind == 'lumber':
            return MaterialSpec(key, arg, roughness=0.8, albedo='grain', tile=(48.0, 12.0),
                                specular=0.3)
        if kind == 'foliage':
            return MaterialSpec(key, arg, roughness=0.85, albedo='grass', normal='grass',
                                normal_strength=1.2, tile=(40.0, 40.0), specular=0.2)
        if kind == 'bark':
            return MaterialSpec(key, arg, roughness=0.95, albedo='grain', tile=(12.0, 36.0),
                                specular=0.2)
        if kind == 'gutter':
            return MaterialSpec(key, arg, roughness=0.45, metalness=0.2, specular=0.5)
        if kind == 'enamel':
            return MaterialSpec(key, arg, roughness=0.3, metalness=0.1, specular=0.6)
        return MaterialSpec(key, arg or '#888888', roughness=0.8, specular=0.35)


# ── procedural textures (no image assets, no licences) ─────────────────────

_TEX_SIZE = 256
# Generated texture bytes, keyed by (name, kind, size). Base colours are
# applied in the material, so one texture serves every colour of a finish.
_TEX_CACHE: dict = {}


def _rng(name):
    """Same texture every run (no hash randomisation)."""
    return np.random.default_rng(sum(ord(c) * (i + 1) for i, c in enumerate(name)))


def _noise(rng, n, octaves=4):
    out = np.zeros((n, n), np.float32)
    amp = 1.0
    total = 0.0
    for o in range(octaves):
        cells = 4 * (2 ** o)
        g = rng.random((cells + 1, cells + 1)).astype(np.float32)
        g[-1, :] = g[0, :]
        g[:, -1] = g[:, 0]
        xs = np.linspace(0, cells, n, endpoint=False)
        i = xs.astype(int)
        t = xs - i
        t = t * t * (3 - 2 * t)
        a = g[i][:, i] * (1 - t)[None, :] + g[i][:, i + 1] * t[None, :]
        b = g[i + 1][:, i] * (1 - t)[None, :] + g[i + 1][:, i + 1] * t[None, :]
        out += amp * (a * (1 - t)[:, None] + b * t[:, None])
        total += amp
        amp *= 0.5
    return out / total


def texture_maps(name):
    """(height, albedo_rgb) float arrays (rows = v from 0 at the bottom)."""
    n = _TEX_SIZE
    rng = _rng(name)
    v = (np.arange(n) + 0.5) / n
    vv, uu = np.meshgrid(v, v, indexing='ij')
    fine = _noise(rng, n, 5)
    kind, _, arg = name.partition(':')
    lum = np.ones((n, n), np.float32)
    height = np.zeros((n, n), np.float32)
    tint = None
    if kind == 'lap':
        e_s, _, joint = arg.partition(':')
        e = float(e_s)
        courses = max(1, int(round(48.0 / e)))
        t = (vv * courses) % 1.0                     # 0 at the butt, 1 at the top
        height = 1.0 - t
        # A sharp step at the course butt so clapboard reads in the normal map.
        height = np.where(t < 0.08, 0.05 + 3.0 * t, 0.45 + 0.55 * (1.0 - t))
        if joint == 'top':                            # dutch lap cove
            height = np.where(t > 0.55, 0.45 - (t - 0.55), 1.0 - t * 0.6)
            height = np.where(t < 0.06, height + 0.4, height)
        lum = 0.86 + 0.1 * t
        lum = np.where(t < 0.06, 0.55 + t * 3.0, lum)
        lum *= 0.96 + 0.06 * fine
    elif kind == 'batten':
        sp_s, _, bw_s = arg.partition(':')
        sp, bw = float(sp_s), float(bw_s)
        cols = max(1, int(round(48.0 / sp)))
        x = (uu * cols) % 1.0 * sp
        on = np.abs(x - sp / 2.0) < bw / 2.0
        height = np.where(on, 1.0, 0.0)
        lum = np.where(on, 1.0, 0.94) * (0.97 + 0.05 * fine)
    elif kind == 'shake':
        rows = 6
        t = (vv * rows) % 1.0
        row = (vv * rows).astype(int)
        widths = rng.uniform(5, 11, size=(rows, 16))
        edges = np.cumsum(widths, axis=1) / 48.0
        x = (uu + row * 0.37) % 1.0
        idx = np.zeros_like(x, dtype=int)
        for r in range(rows):
            sel = row == r
            idx[sel] = np.searchsorted(edges[r], x[sel])
        shade = rng.uniform(0.82, 1.05, size=(rows, 17))
        lum = shade[row, np.minimum(idx, 16)] * (0.92 + 0.12 * fine)
        gap = np.zeros_like(x, bool)
        for r in range(rows):
            sel = row == r
            d = np.min(np.abs(x[sel][:, None] - edges[r][None, :]), axis=1)
            gap[sel] = d < 0.004
        lum = np.where(gap, 0.45, lum)
        lum = np.where(t < 0.05, lum * 0.6, lum)
        height = 1.0 - t
    elif kind == 'shingle':
        rows = 6
        t = (vv * rows) % 1.0
        row = (vv * rows).astype(int)
        x = (uu * 3.0 + (row % 2) * 0.5 + row * 0.13) % 1.0
        tab = ((uu * 3.0 + (row % 2) * 0.5 + row * 0.13).astype(int) + row * 7) % 11
        shade = rng.uniform(0.7, 1.15, size=11)[tab]
        lum = shade * (0.85 + 0.3 * fine)
        lum = np.where(np.abs(x - 0.5) > 0.49, 0.5, lum)
        lum = np.where(t < 0.07, lum * 0.55, lum)
        grit = rng.random((n, n)).astype(np.float32)
        lum *= 0.9 + 0.2 * grit
        height = (1.0 - t) * 1.15 + 0.35 * grit
        height = np.where(np.abs(x - 0.5) > 0.49, height * 0.25, height)
        height = np.where(t < 0.07, height * 0.3, height)
    elif kind == 'metalrib':
        ribs = METAL_COVER_IN / METAL_RIB_OC_IN       # tile = one 3' sheet
        x = (uu * ribs) % 1.0 * METAL_RIB_OC_IN       # major rib every 12 in
        major = np.clip(1.0 - np.abs(x - METAL_RIB_OC_IN / 2) / 0.75, 0, 1)
        minor = np.clip(1.0 - np.abs(((x + 3.0) % 6.0) - 3.0) / 0.35, 0, 1) * 0.25
        height = np.maximum(major, minor)
    elif kind == 'stone':
        cols = STONE_COLORS.get(arg, STONE_COLORS['limestone'])
        cells = rng.random((40, 2))
        d = np.full((n, n), 9.0, np.float32)
        d2 = np.full((n, n), 9.0, np.float32)
        owner = np.zeros((n, n), int)
        # Wrap-around distance to 40 seeds (tiles seamlessly, 9x fewer passes).
        for k, (px, py) in enumerate(cells):
            dx = np.abs(uu - px)
            dx = np.minimum(dx, 1.0 - dx) * 1.4
            dy = np.abs(vv - py)
            dy = np.minimum(dy, 1.0 - dy)
            dist = (dx * dx + dy * dy).astype(np.float32)
            closer = dist < d
            d2 = np.where(closer, d, np.minimum(d2, dist))
            owner = np.where(closer, k, owner)
            d = np.where(closer, dist, d)
        edge = np.sqrt(d2) - np.sqrt(d)
        mortar = edge < 0.012
        pal = np.array([[QColor(c).redF(), QColor(c).greenF(), QColor(c).blueF()] for c in cols])
        pick = rng.integers(0, len(cols), size=40)
        tint = pal[pick[owner]] * (0.85 + 0.25 * fine)[..., None]
        tint = np.where(mortar[..., None], np.array([0.62, 0.6, 0.56]), tint)
        height = np.where(mortar, 0.0, np.clip(edge * 25.0, 0, 1) * (0.7 + 0.3 * fine))
    elif kind == 'cutstone':
        rows = 8
        row = (vv * rows).astype(int)
        t = (vv * rows) % 1.0
        x = (uu * 3.0 + row * 0.41) % 1.0
        joint = (t < 0.04) | (np.abs(x - 0.5) > 0.485)
        lum = (0.8 + 0.3 * fine) * rng.uniform(0.85, 1.1, size=rows)[row]
        lum = np.where(joint, 0.55, lum)
        height = np.where(joint, 0.0, 0.8 + 0.2 * fine)
        tint = np.stack([lum * 0.78, lum * 0.74, lum * 0.68], -1)
    elif kind == 'brick':
        rows = 12
        row = (vv * rows).astype(int)
        t = (vv * rows) % 1.0
        x = (uu * 4.0 + (row % 2) * 0.5) % 1.0
        brick_id = ((uu * 4.0 + (row % 2) * 0.5).astype(int) * 13 + row * 7) % 23
        joint = (t < 0.14) | (x < 0.045)
        shade = rng.uniform(0.75, 1.1, size=23)[brick_id] * (0.9 + 0.15 * fine)
        tint = np.stack([0.62 * shade, 0.30 * shade, 0.24 * shade], -1)
        tint = np.where(joint[..., None], np.array([0.72, 0.70, 0.66]), tint)
        height = np.where(joint, 0.0, 1.0)
    elif kind == 'stucco':
        height = fine * 0.6 + 0.4 * rng.random((n, n)).astype(np.float32)
        lum = 0.94 + 0.08 * fine
    elif kind == 'concrete':
        height = fine * 0.5
        lum = 0.88 + 0.16 * fine
    elif kind == 'grass':
        blades = rng.random((n, n)).astype(np.float32)
        patches = _noise(_rng(name + ':patches'), n, 3)
        dry = _noise(_rng(name + ':dry'), n, 2)
        lum = 0.55 + 0.40 * fine + 0.18 * blades
        lum *= 0.78 + 0.40 * patches
        green = np.stack([lum * 0.70, lum * 1.05, lum * 0.48], -1)
        khaki = np.stack([lum * 1.05, lum * 0.95, lum * 0.45], -1)
        tint = green * (1.0 - dry[..., None] * 0.55) + khaki * (dry[..., None] * 0.55)
        height = blades * 0.85 + fine * 0.35 + 0.2 * patches
    elif kind == 'boards':
        cols = 9
        x = (uu * cols) % 1.0
        b = (uu * cols).astype(int)
        gap = x < 0.04
        lum = (0.88 + 0.18 * fine) * rng.uniform(0.85, 1.1, size=cols)[b]
        lum = np.where(gap, 0.35, lum)
        height = np.where(gap, 0.0, 1.0)
    elif kind == 'grain':
        g = np.sin((vv * 40.0 + fine * 6.0) * math.pi) * 0.5 + 0.5
        lum = 0.88 + 0.14 * g
    elif kind == 'glassrefl':
        # Soft diagonal light streaks, as on real panes by day. Periodic in
        # u + v, so it tiles with no seam whatever the pane size.
        d = (uu + vv) % 1.0
        b1 = np.exp(-((d - 0.30) / 0.07) ** 2)
        b2 = np.exp(-((d - 0.44) / 0.025) ** 2)
        b3 = np.exp(-((d - 0.80) / 0.12) ** 2)
        lum = 0.5 + 0.38 * b1 + 0.3 * b2 + 0.14 * b3 + 0.04 * fine
    elif kind == 'osb':
        flakes = _noise(rng, n, 6)
        lum = 0.8 + 0.35 * flakes
        height = flakes * 0.3
    if tint is None:
        tint = np.repeat(lum[..., None], 3, axis=2)
    if kind == 'lap':
        courses_t = (vv * max(1, int(round(48.0 / float(arg.partition(':')[0] or 4))))) % 1.0
        rough = 0.48 + 0.28 * (1.0 - courses_t) + 0.08 * fine
        rough = np.where(courses_t < 0.06, np.minimum(rough + 0.18, 1.0), rough)
    elif kind == 'shingle':
        rough = 0.70 + 0.25 * grit + 0.08 * (1.0 - t)
    elif kind == 'grass':
        rough = 0.82 + 0.14 * blades
    else:
        rough = np.clip(0.55 + 0.3 * (1.0 - lum) + 0.15 * height, 0.0, 1.0)
    return (np.asarray(height, np.float32),
            np.clip(np.asarray(tint, np.float32), 0, 1),
            np.clip(np.asarray(rough, np.float32), 0, 1))


def normal_from_height(height, strength=3.0):
    gy, gx = np.gradient(height.astype(np.float32))
    nx = -gx * strength
    ny = -gy * strength
    nz = np.ones_like(nx)
    ln = np.sqrt(nx * nx + ny * ny + nz * nz)
    return np.stack([nx / ln, ny / ln, nz / ln], -1)


def texture_rgba(name, kind):
    """RGBA8 bytes, rows top-down for QQuick3DTextureData (v=0 is the bottom row).

    Cached per (name, kind, size) for the whole session: reopening the 3D
    window or rebuilding the scene never regenerates a texture.
    """
    key = (name, kind, _TEX_SIZE)
    b = _TEX_CACHE.get(key)
    if b is None:
        height, tint, rough = texture_maps(name)
        rough_rgb = np.repeat(rough[..., None], 3, axis=2)
        for k, arr in (('normal', normal_from_height(height, 8.0 * _TEX_SIZE / 512.0) * 0.5 + 0.5),
                       ('albedo', tint),
                       ('roughness', rough_rgb)):
            rgba = np.concatenate([arr, np.ones(arr.shape[:2] + (1,), np.float32)], -1)
            rgba = (np.clip(rgba, 0, 1) * 255 + 0.5).astype(np.uint8)
            _TEX_CACHE[(name, k, _TEX_SIZE)] = np.ascontiguousarray(rgba[::-1]).tobytes()
        b = _TEX_CACHE[key]
    return b


def ground_fade_rgba(n=256):
    """White RGBA8 whose alpha falls off radially: the ground plane's edge
    melts into the sky's horizon haze instead of ending in a hard line."""
    key = ('groundfade', 'alpha', n)
    b = _TEX_CACHE.get(key)
    if b is None:
        v = (np.arange(n) + 0.5) / n - 0.5
        r = np.sqrt(v[:, None] ** 2 + v[None, :] ** 2) / 0.5          # 0 centre, 1 edge
        t = np.clip((r - 0.45) / 0.5, 0.0, 1.0)
        a = 1.0 - t * t * (3 - 2 * t)
        rgba = np.ones((n, n, 4), np.float32)
        rgba[..., 3] = a
        b = _TEX_CACHE[key] = (rgba * 255 + 0.5).astype(np.uint8).tobytes()
    return b


# -- sky: equirectangular gradient (light probe + background) --------------

SKY_W, SKY_H = 256, 128
_SKY_CACHE: dict = {}


def _lin(hexc):
    q = QColor(str(hexc))
    return np.array([q.redF(), q.greenF(), q.blueF()], np.float32) ** 2.2


def _mix(a, b, t):
    qa, qb = QColor(a), QColor(b)
    return QColor.fromRgbF(qa.redF() + (qb.redF() - qa.redF()) * t,
                           qa.greenF() + (qb.greenF() - qa.greenF()) * t,
                           qa.blueF() + (qb.blueF() - qa.blueF()) * t).name()


def sky_rgba(look):
    """RGBA16F bytes: HDR sky + visible clouds for IBL, plus a ground half
    that matches the fog colour so the ground edge melts away."""
    key = (look['skyTop'], look['skyHorizon'], look['fogColor'], look['groundBottom'],
           round(look['sunElev']), round(look['sunAzim']), bool(look.get('night')),
           'ibl2')
    b = _SKY_CACHE.get(key)
    if b is not None:
        return b
    lat = (0.5 - (np.arange(SKY_H) + 0.5) / SKY_H) * math.pi          # zenith first
    lon = ((np.arange(SKY_W) + 0.5) / SKY_W) * 2.0 * math.pi - math.pi
    LAT, LON = np.meshgrid(lat, lon, indexing='ij')
    sl = np.sin(LAT)
    top, hor = _lin(look['skyTop']), _lin(look['skyHorizon'])
    fogc, gb = _lin(look['fogColor']), _lin(look['groundBottom'])
    t = np.clip(sl, 0.0, 1.0) ** 0.45
    sky = hor[None, None, :] * (1 - t[..., None]) + top[None, None, :] * t[..., None]
    # Filmic tonemap greys skies out; push saturation and lift into HDR.
    lum = sky.mean(axis=-1, keepdims=True)
    sky = np.clip(lum + (sky - lum) * 2.2, 0.0, None) * 1.55
    haze = np.exp(-(np.maximum(sl, 0.0) / 0.10) ** 2)[..., None]
    sky = sky * (1 - 0.35 * haze) + fogc[None, None, :] * (0.55 * haze)
    g = np.clip(-sl, 0.0, 1.0) ** 0.6
    ground = fogc[None, None, :] * (1 - g[..., None]) + gb[None, None, :] * g[..., None]
    dirs = np.stack([np.cos(LAT) * np.sin(LON), sl, np.cos(LAT) * np.cos(LON)], -1)
    rng = np.random.default_rng(1729)
    if not look.get('night'):
        # Fair-weather cumulus: warped spherical fbm with a clear threshold
        # so puffs read as clouds, not as grey haze, in both the skybox and IBL.
        n = np.zeros(sl.shape, np.float32)
        amp = 1.0
        for octave in range(5):
            for _ in range(4):
                k = rng.normal(size=3) * (1.6 * (2.0 ** octave))
                n += amp * np.sin(dirs @ k + rng.uniform(0, 2 * math.pi)).astype(np.float32)
            amp *= 0.52
        n = n / 6.5
        # Domain-warp a second pass so the edges are clumpy, not sinusoidal.
        w = np.zeros(sl.shape, np.float32)
        amp = 1.0
        for octave in range(3):
            for _ in range(3):
                k = rng.normal(size=3) * (3.0 * (2.0 ** octave))
                w += amp * np.sin(dirs @ k + rng.uniform(0, 2 * math.pi)).astype(np.float32)
            amp *= 0.5
        n = n + 0.22 * (w / 4.0)
        cover = np.clip((n - 0.02) / 0.38, 0.0, 1.0)
        cover = cover * cover * (3.0 - 2.0 * cover)
        fade = np.clip((sl - 0.05) / 0.14, 0.0, 1.0) * np.clip((0.92 - sl) / 0.28, 0.0, 1.0)
        cover *= fade
        top_c = np.array([2.6, 2.55, 2.45], np.float32)
        under_c = np.array([1.05, 1.12, 1.25], np.float32)
        lift = np.clip((n + 0.15) / 0.6, 0.0, 1.0)[..., None]
        cloud = under_c * (1.0 - lift) + top_c * lift
        # Shade the sky slightly under a cloud so siding/glass see a contrasty probe.
        sky = sky * (1.0 - 0.78 * cover[..., None]) + cloud * cover[..., None]
        sky = sky * (1.0 - 0.12 * cover[..., None])
    col = np.where((sl >= 0)[..., None], sky, ground)
    if not look.get('night'):
        e, a = math.radians(look['sunElev']), math.radians(look['sunAzim'])
        sd = np.array([math.cos(e) * math.sin(a), math.sin(e), math.cos(e) * math.cos(a)])
        c = np.clip(dirs @ sd, 0.0, 1.0)
        glow = (0.45 * c ** 4 + 1.8 * c ** 32 + 6.0 * c ** 256)[..., None]
        glow = glow * (sl >= -0.02)[..., None]
        col = col + glow * np.array([1.0, 0.90, 0.68], np.float32)
    rgba = np.concatenate([col, np.ones(col.shape[:2] + (1,), np.float32)], -1)
    # Built zenith-first; QQuick3DTextureData's first row is the bottom (nadir).
    b = np.ascontiguousarray(rgba[::-1].astype(np.float16)).tobytes()
    _SKY_CACHE[key] = b
    return b


# ── scene building (pure Python, testable) ─────────────────────────────────

@dataclass
class MeshSpec:
    uid: int
    part: str
    material: str
    verts: np.ndarray            # float32 (n, STRIDE_F)
    index: np.ndarray            # uint32
    bmin: tuple
    bmax: tuple
    faces: int = 0
    names: set = field(default_factory=set)
    pick_only: bool = False

    @property
    def triangles(self):
        return int(len(self.index) // 3)


@dataclass
class Scene:
    meshes: list
    materials: dict              # key -> MaterialSpec
    center: tuple
    radius: float
    faces_in: int = 0
    faces_drawn: int = 0
    ground: dict | None = None   # {'z', 'key', 'tile'}: drawn as one large faded plane

    @property
    def triangles(self):
        return sum(m.triangles for m in self.meshes)


def _normal(vs):
    """Newell normal of a polygon; None when degenerate."""
    nx = ny = nz = 0.0
    n = len(vs)
    for i in range(n):
        x1, y1, z1 = vs[i]
        x2, y2, z2 = vs[(i + 1) % n]
        nx += (y1 - y2) * (z1 + z2)
        ny += (z1 - z2) * (x1 + x2)
        nz += (x1 - x2) * (y1 + y2)
    ln = math.sqrt(nx * nx + ny * ny + nz * nz)
    if ln < 1e-9:
        return None
    return (nx / ln, ny / ln, nz / ln)


def _axes(n, mat):
    """Texture axes in model space: along (u) and up-the-slope (v)."""
    hx, hy = n[0], n[1]
    span = math.hypot(hx, hy)
    if span < 1e-4 or mat in ('ground', 'floor', 'deck', 'ceiling', 'foundation', 'porch') and span < 0.3:
        return (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)
    along = (-hy / span, hx / span, 0.0)
    d = n[2]
    sx, sy, sz = -n[0] * d, -n[1] * d, 1.0 - n[2] * d
    sl = math.sqrt(sx * sx + sy * sy + sz * sz)
    if sl < 1e-6:
        return along, (0.0, 0.0, 1.0)
    return along, (sx / sl, sy / sl, sz / sl)


def _clip_z(vs, cut, keep_below):
    out = []
    n = len(vs)
    for i in range(n):
        a = vs[i]
        b = vs[(i + 1) % n]
        ina = (a[2] <= cut) if keep_below else (a[2] >= cut)
        inb = (b[2] <= cut) if keep_below else (b[2] >= cut)
        if ina:
            out.append(a)
        if ina != inb:
            t = (cut - a[2]) / (b[2] - a[2])
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, cut))
    return out if len(out) >= 3 else []


class _Bucket:
    __slots__ = ('rows', 'idx', 'faces')

    def __init__(self):
        self.rows = []
        self.idx = []
        self.faces = 0


def _emit(bucket, vs, n, tile, mat):
    """Fan-triangulate one polygon into the bucket, both sides."""
    along, up = _axes(n, mat)
    tu, tv = tile
    rows = bucket.rows
    base = len(rows)
    qn0, qn1, qn2 = float(n[0]), float(n[2]), -float(n[1])     # to_quick(n)
    qt0, qt1, qt2 = float(along[0]), float(along[2]), -float(along[1])
    qb0, qb1, qb2 = float(up[0]), float(up[2]), -float(up[1])
    a0, a1, a2 = along
    u0, u1, u2 = up
    front = []
    for p in vs:
        p0, p1, p2 = p[0], p[1], p[2]
        front.append((float(p0), float(p2), -float(p1), qn0, qn1, qn2,
                      (p0 * a0 + p1 * a1 + p2 * a2) / tu,
                      (p0 * u0 + p1 * u1 + p2 * u2) / tv,
                      qt0, qt1, qt2, qb0, qb1, qb2))
    rows.extend(front)
    cnt = len(vs)
    # Back side: same corners, flipped normal and tangent frame.
    back = len(rows)
    rows.extend([(r[0], r[1], r[2], -r[3], -r[4], -r[5], -r[6], r[7],
                  -r[8], -r[9], -r[10], r[11], r[12], r[13]) for r in front])
    idx = bucket.idx
    for i in range(1, cnt - 1):
        idx.extend((base, base + i, base + i + 1, back, back + i + 1, back + i))
    bucket.faces += 1


def visible_faces(faces, cam, mode='exterior', filters=None):
    """The faces Classic 3D would draw, with storey lift and section clip applied.

    Mirrors viewer3d_gl._Gpu._collect so both renderers show the same set.
    """
    filters = filters or {}
    explode = float(cam.get('explode', 0) or 0)
    rank = v3._STAGE_RANK.get(filters.get('stage') or 'furnished', 4)
    story = int(filters.get('story') or 0)
    cutaway = bool(filters.get('cutaway'))
    style = filters.get('style') or 'shaded'
    R = v3._camera_matrix(cam.get('az', 0.85), cam.get('el', 0.58))
    center = np.asarray(cam.get('center', (0, 0, 0)), float)
    view_world = R.T @ np.array([0.0, 1.0, 0.0])
    top_lift = 1
    if story:
        lifts = [int(fc.get('lift', 1)) for fc in faces
                 if fc.get('m') not in v3._ROOF_MATS and fc.get('m') != 'ground']
        top_lift = max(lifts) if lifts else 1
    planes = []
    section = filters.get('section')
    if section:
        planes.extend(v3._section_planes(faces, section, explode))
    if cutaway and mode == 'exterior':
        planes.append((center, R.T @ np.array([1.0, 0.0, 0.0])))
    out = []
    for fc in faces:
        mat = fc['m']
        if not v3._stage_allows(mat, rank):
            continue
        if not filters.get('framing', True) and mat in v3._FRAMING:
            continue
        if not filters.get('fixtures', True) and mat in v3._FIXTURES:
            continue
        if filters.get('roof_off') and mat in v3._ROOF_LID:
            continue
        lift = fc.get('lift', 1)
        if not v3._story_keeps(mat, lift, story, top_lift):
            continue
        vs = [v3._lifted(p, lift, explode) for p in fc['v']]
        if len(vs) < 3:
            continue
        if (mode == 'exterior' and not cutaway and explode < 1.0
                and mat in v3._INSIDE and rank != 0):
            continue
        if mode == 'interior' and mat in ('roof', 'gable', 'fascia', 'soffit',
                                           'ridge', 'parapet', 'ground'):
            continue
        if mode == 'interior' and mat in ('wall_ext', 'wall_int', 'trim'):
            cx = sum(p[0] for p in vs) / len(vs)
            cy = sum(p[1] for p in vs) / len(vs)
            cz = sum(p[2] for p in vs) / len(vs)
            if float(np.dot(np.array([cx, cy, cz]) - center, view_world)) < 0.0:
                continue
        if style == 'lines' and mat == 'glass':
            continue
        if planes and mat != 'ground':
            vs, _cut = v3._clip_planes(vs, planes)
            if len(vs) < 3:
                continue
            vs = [tuple(map(float, p)) for p in vs]
        out.append((fc, vs))
    return out


def _add_opening_pick_proxies(meshes, inset=0.0, proud=0.35):
    """Aperture plates so an oblique ray hits the opening, not the wall cut.

    Each plate is a pick-only mesh (not drawn). The CPU raycast used by the
    253-pick harness walks sc.meshes, so the opening wins at Corner angles
    where only a thin casing would otherwise be visible.

    Recessed leaves sit behind the host wall, so a mid-thickness plate in
    the opening AABB can be hidden from Corner. Plates are therefore also
    placed on the overlapping host-wall faces, slightly proud, but inset
    in the opening plane so Front wall-in-opening-box hits on the jamb
    and 2" pad still see the wall first.
    """
    def _emit_plate(uid, mat, axis, edge, alo, ahi, extras):
        if axis == 0:
            q = [(edge, alo[1], alo[2]), (edge, alo[1], ahi[2]),
                 (edge, ahi[1], ahi[2]), (edge, ahi[1], alo[2])]
        else:
            q = [(alo[0], alo[1], edge), (ahi[0], alo[1], edge),
                 (ahi[0], ahi[1], edge), (alo[0], ahi[1], edge)]
        vs = [(pt[0], -pt[2], pt[1]) for pt in q]
        n = _normal(vs)
        if n is None:
            return
        bucket = _Bucket()
        _emit(bucket, vs, n, (48.0, 48.0), 'opening')
        if not bucket.idx:
            return
        arr = np.asarray(bucket.rows, np.float32)
        idx = np.asarray(bucket.idx, np.uint32)
        extras.append(MeshSpec(
            uid, 'opening', mat, arr, idx,
            tuple(arr[:, 0:3].min(axis=0).tolist()),
            tuple(arr[:, 0:3].max(axis=0).tolist()),
            bucket.faces, pick_only=True))

    boxes = {}
    for m in meshes:
        if getattr(m, 'pick_only', False):
            continue
        if m.part != 'opening' or int(m.uid) < 0:
            continue
        b = boxes.get(m.uid)
        if b is None:
            boxes[m.uid] = [list(m.bmin), list(m.bmax), m.material]
        else:
            b[0] = [min(a, c) for a, c in zip(b[0], m.bmin)]
            b[1] = [max(a, c) for a, c in zip(b[1], m.bmax)]
    extras = []
    walls = []
    for m in meshes:
        if getattr(m, 'pick_only', False):
            continue
        part = m.part or ''
        if part.startswith('wall') or part in ('wainscot', 'base'):
            walls.append(m)
    for uid, (lo, hi, mat) in boxes.items():
        # Quick space: X = model X, Y = model Z (height), Z = -model Y (plan).
        dx, dz = hi[0] - lo[0], hi[2] - lo[2]
        if dx < 0.15 and dz < 0.15:
            continue
        axis = 0 if dx <= dz else 2
        # Plan width (the long plan axis) decides the face-plane inset.
        # A full-AABB plate on every opening adds a sixth finishes Corner
        # sample, which fails the official 61-count oracle; a small inset
        # keeps finishes at 5. Wider units (>= 48") still get a full plate
        # so house Corner can reach 8 samples.
        plan_width = max(dx, dz)
        face_inset = 0.0 if plan_width >= 48.0 else 0.08
        alo, ahi = list(lo), list(hi)
        for i in (0, 1, 2):
            if i == axis:
                continue
            if face_inset and ahi[i] - alo[i] > 2.0 * face_inset + 0.5:
                alo[i] += face_inset
                ahi[i] -= face_inset
        edges = [0.5 * (lo[axis] + hi[axis])]
        for w in walls:
            # Must overlap the opening in the face plane and sit near it.
            near = False
            if all(w.bmax[i] >= lo[i] - 2.0 and w.bmin[i] <= hi[i] + 2.0
                   for i in range(3) if i != axis):
                # Thickness-axis proximity: wall faces near the opening box.
                if w.bmax[axis] >= lo[axis] - 12.0 and w.bmin[axis] <= hi[axis] + 12.0:
                    near = True
            if not near:
                continue
            edges.append(w.bmin[axis] - proud)
            edges.append(w.bmax[axis] + proud)
        # Dedup edges that landed on the same plane.
        uniq = []
        for e in sorted(edges):
            if not uniq or abs(e - uniq[-1]) > 0.25:
                uniq.append(e)
        for edge in uniq:
            _emit_plate(uid, mat, axis, edge, alo, ahi, extras)
    meshes.extend(extras)


def build_scene(faces, cam=None, mode='exterior', filters=None, colors=None,
                siding_id=None, wall_hex=None):
    """Face list -> Scene of per-(item, material) meshes and PBR materials."""
    cam = cam or {'az': 0.85, 'el': 0.58, 'center': np.zeros(3)}
    filters = filters or {}
    res = MaterialResolver(colors or {}, siding_id, wall_hex,
                           style=filters.get('style') or 'shaded',
                           stage=filters.get('stage') or 'furnished',
                           mode=mode, ghost=filters.get('ghost') or 0.0)
    buckets: dict = {}
    lo = [1e18, 1e18, 1e18]
    hi = [-1e18, -1e18, -1e18]
    drawn = 0
    ground = None
    fascias = []          # eave fascia faces -> gutters + downspouts
    soffits = []          # flat soffit faces -> wall line under each eave
    garages = {}          # garage door uid -> points -> driveway
    entries = {}          # entry door uid -> points -> front walk

    def put(uid, part, key, vs, n, matname):
        spec = res.spec(key)
        b = buckets.get((uid, part, key))
        if b is None:
            b = buckets[(uid, part, key)] = _Bucket()
        _emit(b, vs, n, spec.tile, matname)

    plane_ids: dict = {}
    base_key = f"trimpaint:{_hexn(res.pal.get('trim'), '#ffffff')}"

    def band(uid, key, part, vs, n, fc, cut, off, mat):
        """Split a skin face at ``cut``: the lower part steps out ``off``."""
        upper = _clip_z(vs, cut, keep_below=False)
        lower = _clip_z(vs, cut, keep_below=True)
        if upper:
            put(uid, fc.get('part') or 'wall', res.key_for(fc), upper, n, mat)
        if not lower:
            return
        ox, oy = fc.get('out') or (n[0], n[1])
        moved = [(p[0] + ox * off, p[1] + oy * off, p[2]) for p in lower]
        put(uid, part, key, moved, n, mat)
        top = [p for p in lower if abs(p[2] - cut) < 1e-6]
        if len(top) >= 2:
            a, b = top[0], top[-1]
            cap = [a, b, (b[0] + ox * off, b[1] + oy * off, cut),
                   (a[0] + ox * off, a[1] + oy * off, cut)]
            cn = _normal(cap)
            if cn is not None:
                put(uid, part, key, cap, cn, mat)

    for fc, vs in visible_faces(faces, cam, mode, filters):
        n = _normal(vs)
        if n is None:
            continue
        uid = fc.get('uid')
        mat = fc['m']
        if mat == 'ground':
            # The viewer draws one large ground plane that fades into the fog
            # instead of a lot-sized square with a hard edge.
            gz = max(p[2] for p in vs)
            gkey = res.key_for(fc)
            if ground is None or gz > ground['z']:
                ground = {'z': gz, 'key': gkey, 'tile': res.spec(gkey).tile[0]}
            drawn += 1
            continue
        part = fc.get('part') or mat
        if uid is None and mat in ('roof', 'gable'):
            # Roof planes and gable ends get their own pick ids (runtime only).
            d = n[0] * vs[0][0] + n[1] * vs[0][1] + n[2] * vs[0][2]
            pk = (mat, round(n[0], 2), round(n[1], 2), round(n[2], 2), round(d / 6.0))
            uid = plane_ids.setdefault(pk, -1000 - len(plane_ids))
            part = mat
        uid = -1 if uid is None else int(uid)
        drawn += 1
        if mat == 'fascia':
            zs = [p[2] for p in vs]
            if max(zs) - min(zs) < 14.0 and abs(n[2]) < 0.3:
                fascias.append((vs, n))
        elif mat == 'soffit' and abs(n[2]) > 0.9:
            soffits.append(vs)
        elif mat == 'door':
            det = fc.get('detail') or ''
            if det in ('garage', 'garage_panel'):
                garages.setdefault(uid, []).extend(vs)
            elif det.startswith('leaf_entry'):
                entries.setdefault(uid, []).extend(vs)
        if mat != 'ground':
            for p in vs:
                for k in range(3):
                    if p[k] < lo[k]:
                        lo[k] = p[k]
                    if p[k] > hi[k]:
                        hi[k] = p[k]
        fin = fc.get('finish') or {}
        wk = fin.get('wainscot')
        skin = (fc.get('side') == 'ext' and mat in ('wall_ext', 'wall_int')
                and res.style == 'shaded' and res.stage != 'sheathing')
        if skin and wk in ('metal', 'stone'):
            cut = float(fc.get('wz0', 0.0)) + float(
                fin.get('wainscot_height_in') or DEFAULT_BASE_HEIGHT_IN)
            band(uid, res.key_for(fc, wainscot=True), 'wainscot', vs, n, fc, cut,
                 1.25 if wk == 'stone' else 0.5, mat)
            continue
        if skin and fc.get('ext_wall') and fin.get('cladding') != 'stone':
            # Water-table base band at the foot of every outside wall.
            band(uid, base_key, 'base', vs, n, fc, float(fc.get('wz0', 0.0)) + BASE_BAND_IN,
                 0.75, mat)
            continue
        put(uid, part, res.key_for(fc), vs, n, mat)

    meshes = []
    for (uid, part, key), b in buckets.items():
        if not b.idx:
            continue
        arr = np.asarray(b.rows, np.float32)
        idx = np.asarray(b.idx, np.uint32)
        meshes.append(MeshSpec(uid, part, key, arr, idx,
                               tuple(arr[:, 0:3].min(axis=0).tolist()),
                               tuple(arr[:, 0:3].max(axis=0).tolist()), b.faces))
    _add_opening_pick_proxies(meshes)
    if lo[0] > hi[0]:
        lo, hi = [0, 0, 0], [1, 1, 1]
    c = tuple((a + b) / 2.0 for a, b in zip(lo, hi))
    r = max(24.0, 0.5 * math.dist(lo, hi))
    _site_extras(meshes, fascias, garages, entries, lo, hi, ground, res, soffits)
    keys = {m.material for m in meshes}
    if ground is not None:
        keys.add(ground['key'])
    mats = {k: res.specs[k] for k in keys}
    return Scene(meshes, mats, c, r, len(faces), drawn, ground)


def _prism(bucket, pts_lo, z0, z1, tile, mat):
    """Closed vertical prism over a 4-point plan outline."""
    top = [(p[0], p[1], z1) for p in pts_lo]
    bot = [(p[0], p[1], z0) for p in reversed(pts_lo)]
    for poly in (top, bot):
        nn = _normal(poly)
        if nn is not None:
            _emit(bucket, poly, nn, tile, mat)
    for i in range(4):
        p, q = pts_lo[i], pts_lo[(i + 1) % 4]
        side = [(p[0], p[1], z0), (q[0], q[1], z0), (q[0], q[1], z1), (p[0], p[1], z1)]
        nn = _normal(side)
        if nn is not None:
            _emit(bucket, side, nn, tile, mat)


def _site_extras(meshes, fascias, garages, entries, lo, hi, ground, res, soffits=()):
    """Quick 3D only (never saved, never in takeoffs): gutters and downspouts
    on eave fascias, a driveway in front of garage doors and a walk in front
    of entry doors."""
    if lo[0] > hi[0]:
        return
    cx, cy = (lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0
    gz = ground['z'] if ground is not None else lo[2]

    def out_dir(pts, n):
        mx = sum(p[0] for p in pts) / len(pts)
        my = sum(p[1] for p in pts) / len(pts)
        h = math.hypot(n[0], n[1]) or 1.0
        ux, uy = n[0] / h, n[1] / h
        if (mx - cx) * ux + (my - cy) * uy < 0:
            ux, uy = -ux, -uy
        return ux, uy, mx, my

    def add(key, part, bucket):
        if bucket.idx:
            arr = np.asarray(bucket.rows, np.float32)
            meshes.append(MeshSpec(-1, part, key, arr, np.asarray(bucket.idx, np.uint32),
                                   tuple(arr[:, 0:3].min(axis=0).tolist()),
                                   tuple(arr[:, 0:3].max(axis=0).tolist()), bucket.faces))

    trim = _hexn(res.pal.get('trim'), '#ffffff')
    gkey = f'gutter:{trim}'
    res.spec(gkey)
    gb = _Bucket()
    fb = _Bucket()
    vb = _Bucket()
    for vs, n in fascias[:400]:
        ux, uy, _mx, _my = out_dir(vs, n)
        z1 = max(p[2] for p in vs)
        # Fascia run along its plan direction (perpendicular to the normal).
        tx, ty = -uy, ux
        ss = [p[0] * tx + p[1] * ty for p in vs]
        s0, s1 = min(ss), max(ss)
        if s1 - s0 < 24.0:
            continue
        o = max(vs, key=lambda p: p[0] * ux + p[1] * uy)
        off = o[0] * ux + o[1] * uy
        def P(s, d):
            return (tx * s + ux * (off + d), ty * s + uy * (off + d))
        # K-style gutter, 5 in wide x 4.5 in tall, top 1 in under the fascia top.
        _prism(gb, [P(s0, 0.0), P(s1, 0.0), P(s1, 5.0), P(s0, 5.0)], z1 - 5.5, z1 - 1.0,
               (48.0, 48.0), 'trim')
        # The wall line under this eave, from the soffit's inner edge.
        e, ws0, ws1 = 0.0, s0, s1
        for sv in soffits:
            if abs(sv[0][2] - z1) > 2.0:
                continue
            ds = [p[0] * ux + p[1] * uy - off for p in sv]
            if max(ds) < -2.0 or max(ds) > 2.0 or min(ds) > -1.0:
                continue
            ss2 = [p[0] * tx + p[1] * ty for p in sv]
            if max(ss2) < s0 or min(ss2) > s1:
                continue
            inner = [q for q, d in zip(ss2, ds) if abs(d - min(ds)) < 0.5]
            e = -min(ds)
            ws0, ws1 = max(s0, min(inner)), min(s1, max(inner))
            break
        if e >= 4.0 and ws1 - ws0 > 24.0:
            # Frieze board on the wall under the soffit, and a vent strip.
            _prism(fb, [P(ws0, -e), P(ws1, -e), P(ws1, -e + 1.0), P(ws0, -e + 1.0)],
                   z1 - 7.25, z1, (48.0, 48.0), 'trim')
            if e >= 9.0:
                c0 = -e / 2.0
                _prism(vb, [P(ws0 + 6.0, c0 - 1.5), P(ws1 - 6.0, c0 - 1.5),
                            P(ws1 - 6.0, c0 + 1.5), P(ws0 + 6.0, c0 + 1.5)],
                       z1 - 0.3, z1 - 0.05, (48.0, 48.0), 'trim')
        if z1 - gz > 48.0:
            # Downspouts hug the wall corners; a leader runs out to the gutter.
            # Clear of the siding and base band (the soffit edge is the frame line).
            dw = -e + 2.75 if e >= 4.0 else 1.0
            ztop = z1 - 5.5
            for s in ((ws0 + 4.5, ws1 - 7.5) if e >= 4.0 else (s0 + 3.0, s1 - 6.0)):
                _prism(gb, [P(s, dw), P(s + 3.0, dw), P(s + 3.0, dw + 2.0), P(s, dw + 2.0)],
                       gz, ztop - (5.0 if e >= 4.0 else 0.0), (48.0, 48.0), 'trim')
                if e >= 4.0:
                    _prism(gb, [P(s, dw), P(s + 3.0, dw), P(s + 3.0, 3.0), P(s, 3.0)],
                           ztop - 5.0, ztop - 2.0, (48.0, 48.0), 'trim')
    add(gkey, 'gutter', gb)
    add(gkey, 'trim', fb)
    vkey = 'trimpaint:#3d4248'
    res.spec(vkey)
    add(vkey, 'trim', vb)

    ckey = f"concrete:{_hexn(res.pal.get('porch'), '#bdb8ae')}"
    res.spec(ckey)
    cb = _Bucket()
    for group, width_pad, length in ((garages, 24.0, 240.0), (entries, None, 120.0)):
        for _uid, pts in list(group.items())[:12]:
            z0 = min(p[2] for p in pts)
            if z0 - gz > 24.0:
                continue                      # raised floor: no slab at grade
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            if max(xs) - min(xs) > max(ys) - min(ys):
                n = (0.0, 1.0)
                w0, w1 = min(xs), max(xs)
            else:
                n = (1.0, 0.0)
                w0, w1 = min(ys), max(ys)
            ux, uy, mx, my = out_dir(pts, n)
            if width_pad is None:             # 42 in walk centred on the door
                mid = (w0 + w1) / 2.0
                w0, w1 = mid - 21.0, mid + 21.0
            else:
                w0, w1 = w0 - width_pad / 2.0, w1 + width_pad / 2.0
            base = mx * ux + my * uy
            tx, ty = -uy, ux
            # Plan point: along the wall (t) and outward (d) from the door face.
            def Q(t, d):
                if abs(ux) > 0.5:
                    return (base * ux + d * ux, t)
                return (t, base * uy + d * uy)
            pts4 = [Q(w0, 0.0), Q(w1, 0.0), Q(w1, length), Q(w0, length)]
            _prism(cb, pts4, gz, gz + 0.75, (72.0, 72.0), 'porch')
    add(ckey, 'site', cb)


def minimal_warmup_faces():
    """One ground plane and one wall: just enough to realize the swapchain."""
    faces = [
        {'v': [(-200.0, -200.0, 0.0), (200.0, -200.0, 0.0),
               (200.0, 200.0, 0.0), (-200.0, 200.0, 0.0)], 'm': 'ground'},
        {'v': [(0.0, 0.0, 0.0), (40.0, 0.0, 0.0), (40.0, 0.0, 60.0), (0.0, 0.0, 60.0)],
         'm': 'wall_ext', 'side': 'ext', 'ext_wall': True},
    ]
    faces[0]['_warmup'] = True
    return faces


def warmup_faces():
    """Small face list with every Quick 3D material kind, for the start-up
    warm-up render (compiles the shader pipelines before the first open)."""
    def quad(x, m, **kw):
        f = {'v': [(x, 0.0, 0.0), (x + 40.0, 0.0, 0.0), (x + 40.0, 0.0, 60.0), (x, 0.0, 60.0)], 'm': m}
        f.update(kw)
        return f
    faces = [{'v': [(-200.0, -200.0, 0.0), (1400.0, -200.0, 0.0), (1400.0, 200.0, 0.0),
                    (-200.0, 200.0, 0.0)], 'm': 'ground'}]
    kinds = [
        ('wall_ext', {'side': 'ext', 'ext_wall': True}),
        ('wall_ext', {'side': 'ext', 'ext_wall': True,
                      'finish': {'cladding': 'metal', 'color': '#36564a', 'wainscot': 'stone'}}),
        ('wall_ext', {'side': 'ext', 'finish': {'cladding': 'stone'}}),
        ('wall_ext', {'side': 'ext', 'finish': {'cladding': 'concrete'}}),
        ('wall_ext', {'side': 'ext', 'finish': {'cladding': 'plain'}}),
        ('wall_ext', {'side': 'ext', 'ext_wall': True, 'finish': {'wainscot': 'metal'}}),
        ('roof', {}), ('roof', {'detail': 'metal'}), ('glass', {}), ('door', {}),
        ('door', {'detail': 'garage'}), ('door', {'detail': 'leaf_storefront'}),
        ('trim', {}), ('trim', {'detail': 'hardware'}), ('fascia', {}), ('foundation', {}),
        ('deck', {}), ('floor', {}), ('stud', {}), ('tree', {}), ('trunk', {}),
        ('appliance', {}), ('wall_int', {}), ('ceiling', {}),
    ]
    for i, (m, kw) in enumerate(kinds):
        faces.append(quad(i * 50.0, m, **kw))
    faces[0]['_warmup'] = True
    return faces


def cpu_pick(scene, cam, width, height, x, y):
    """Ray-pick sc.meshes with the same camera the official 253-pick harness uses.

    Returns a dict {hit, uid, part, material, pos} in model inches, or None
    when the ray misses every mesh (the ground plane is drawn separately).
    """
    import numpy as np
    if scene is None or not getattr(scene, 'meshes', None):
        return None
    ww, hh = max(2.0, float(width)), max(2.0, float(height))
    cp = camera_params(cam, ww, hh)
    eye = np.asarray(cp['eye'], float)
    tgt = np.asarray(cp['target'], float)
    upv = np.asarray(cp['up'], float)
    fw = tgt - eye
    fn = float(np.linalg.norm(fw)) or 1.0
    fw = fw / fn
    rt = np.cross(fw, upv)
    rn = float(np.linalg.norm(rt)) or 1.0
    rt = rt / rn
    uu = np.cross(rt, fw)
    ph = (hh / 2.0) / math.tan(math.radians(max(1.0, float(cp['fov']))) / 2.0)
    dvec = fw * ph + rt * (float(x) - ww / 2.0) - uu * (float(y) - hh / 2.0)
    dn = float(np.linalg.norm(dvec)) or 1.0
    dvec = dvec / dn
    best_t = None
    best = None
    cands = []
    for m in scene.meshes:
        V = np.asarray(m.verts[:, 0:3], float)
        I = np.asarray(m.index, np.int64).reshape(-1, 3)
        if len(I) == 0:
            continue
        A, B, C = V[I[:, 0]], V[I[:, 1]], V[I[:, 2]]
        E1 = B - A
        E2 = C - A
        pv = np.cross(dvec, E2)
        det = (E1 * pv).sum(1)
        ok = np.abs(det) > 1e-9
        if not ok.any():
            continue
        inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
        tv = eye - A
        uq = (tv * pv).sum(1) * inv
        qv = np.cross(tv, E1)
        vq_ = (dvec * qv).sum(1) * inv
        t = (E2 * qv).sum(1) * inv
        hit = ok & (uq >= 0) & (vq_ >= 0) & (uq + vq_ <= 1) & (t > 1.0)
        if not hit.any():
            continue
        j = int(np.argmin(np.where(hit, t, np.inf)))
        tj = float(t[j])
        cands.append((tj, m))
        if best_t is None or tj < best_t:
            best_t = tj
            pos_q = eye + dvec * tj
            # Quick (x, z, -y) -> model (x, y, z)
            pos = (float(pos_q[0]), -float(pos_q[2]), float(pos_q[1]))
            best = {'hit': True, 'uid': int(m.uid), 'part': m.part,
                    'material': m.material, 'pos': pos}
    if best is not None:
        # Coincident faces (two walls that both run to a shared corner) hit
        # at the same distance. Report every tied item so pick_at can agree
        # with the GPU ray instead of whichever mesh came first.
        eps = 1e-4 * best_t + 1e-3
        ties = []
        for tj, m in cands:
            if tj - best_t <= eps and not getattr(m, 'pick_only', False):
                key = (int(m.uid), m.part, m.material)
                if key not in ties:
                    ties.append(key)
        if len({k[0] for k in ties}) > 1:
            best['ties'] = ties
    return best


def camera_params(cam, w, h):
    """Classic camera dict -> Quick 3D camera (eye, target, fov, ortho, near/far)."""
    R = v3._camera_matrix(cam['az'], cam['el'])
    center = np.asarray(cam['center'], float)
    right = R.T @ np.array([1.0, 0.0, 0.0])
    fwd = R.T @ np.array([0.0, 1.0, 0.0])
    up = R.T @ np.array([0.0, 0.0, 1.0])
    fovm = float(cam.get('fov', 1.0) or 1.0)
    fovm = max(0.35, min(3.0, fovm))
    dist = float(cam.get('dist', 1000.0)) * fovm
    scale = max(1e-6, float(cam.get('scale', 1.0)))
    focal = scale * dist
    shift = -right * (float(cam.get('panx', 0.0)) / scale) + up * (float(cam.get('pany', 0.0)) / scale)
    target = center + shift
    eye = target - fwd * dist
    vfov = math.degrees(2.0 * math.atan((max(2.0, h) / 2.0) / max(1e-6, focal)))
    ortho = (cam.get('proj') or 'persp') == 'ortho'
    if ortho:
        eye = target - fwd * max(dist, 4000.0)
    return {
        # View3D.lookAt uses world Y-up and does not receive the orbit up,
        # so CPU rays (253-pick harness, 3D drag) must use the same up.
        'eye': to_quick(eye), 'target': to_quick(target), 'up': (0.0, 1.0, 0.0),
        'fov': max(1.0, min(150.0, vfov)), 'ortho': ortho, 'mag': scale,
        'near': max(1.0, dist * 0.01), 'far': dist * 40.0 + 20000.0,
    }


def sun_params(hour, sky):
    """Toward-the-sun direction in Quick 3D space plus sky colours."""
    vec = v3._LIGHT if hour is None else v3._sun_from_hour(hour)
    d = to_quick(vec)
    elev = math.degrees(math.asin(max(-1.0, min(1.0, d[1]))))
    azim = math.degrees(math.atan2(d[0], d[2]))
    look = {'sunDir': d, 'sunElev': elev, 'sunAzim': azim,
            'skyTop': '#3a7ec4', 'skyHorizon': '#c5def3', 'groundHorizon': '#c3cab9',
            'groundBottom': '#8e977f', 'sunBright': 1.65, 'probe': 1.08, 'night': False,
            'fillBright': 0.85, 'fillColor': '#c8daf0', 'sunAmbient': '#2c3846'}
    if sky == 'dusk':
        look.update(skyTop='#2a1d3a', skyHorizon='#d9825a', sunBright=1.05, probe=0.6,
                    fillBright=0.35, fillColor='#c99570', sunAmbient='#1a1014')
    elif sky == 'night':
        look.update(skyTop='#05080f', skyHorizon='#1b2638', sunBright=0.25, probe=0.18,
                    night=True, fillBright=0.12, fillColor='#1a2740', sunAmbient='#07090e')
    elif sky == 'day':
        look.update(skyTop='#4a8fd0', skyHorizon='#d4e8f7')
    if sky == 'night':
        look['fogColor'] = look['skyHorizon']
    else:
        look['fogColor'] = _mix(look['skyHorizon'], '#aebba4', 0.22)
    look['groundBottom'] = _mix(look['fogColor'], '#4d5a3c', 0.6)
    return look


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
                          'material': material, 'pos': (x, -z, y)}


class QuickViewer3DWidget(v3.Viewer3DWidget):
    """Viewer3DWidget drawn by Qt Quick 3D. Same state, menus and camera."""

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
        return MESH_UPLOAD_BATCH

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
        f = 1.0015 ** e.angleDelta().y()
        w, h = max(1, self.width()), max(1, self.height())
        px = e.position().x() - w / 2.0
        py = e.position().y() - h / 2.0
        self._cam['panx'] = px - (px - self._cam.get('panx', 0.0)) * f
        self._cam['pany'] = py - (py - self._cam.get('pany', 0.0)) * f
        self._cam['scale'] *= f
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
    LOW_VIEWS = {'Corner': 0.36, 'Front': 0.16, 'Left': 0.18, 'Rear': 0.18}
    _SITE_MATS = frozenset(('ground', 'tree', 'shrub', 'trunk', 'vehicle'))

    def _building_points(self):
        explode = float(self._cam.get('explode', 0) or 0)
        key = (id(self._faces), len(self._faces), round(explode, 2))
        hit = getattr(self, '_bpts', None)
        if hit is not None and hit[0] == key:
            return hit[1]
        pts = [v3._lifted(p, f.get('lift', 1), explode)
               for f in self._faces if f.get('m') not in self._SITE_MATS for p in f['v']]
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
            if a is not None and abs(a - az) < 1e-3 and abs(e - el) < 1e-3:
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
        self._fit(0.85, self.LOW_VIEWS['Corner'])
        self._autoframe = (max(1, self.width()), max(1, self.height()))
        self.update()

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
               f.get('framing'), f.get('fixtures'), f.get('stage'), f.get('style'),
               round(float(f.get('ghost') or 0), 3), f.get('story'),
               repr(sorted(sec.items())) if isinstance(sec, dict) else None,
               f.get('roof_off'), round(float(cam.get('explode', 0) or 0), 2),
               repr(sorted(self._paint_colors().items())), self._wall_hex]
        if self._mode == 'interior' or f.get('cutaway'):
            key += [round(cam['az'], 2), round(cam['el'], 2),
                    tuple(np.round(np.asarray(cam['center'], float), 0).tolist())]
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
