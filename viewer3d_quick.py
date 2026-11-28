"""Quick 3D view for DennCad (Qt Quick 3D, already inside PyQt6 6.11).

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
import os
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from PyQt6.QtCore import (
    QByteArray, QObject, QSize, QTimer, QUrl, Qt, pyqtSignal, pyqtSlot,
)
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QVBoxLayout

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
        from PyQt6.QtGui import QGuiApplication
        app = QGuiApplication.instance()
        plat = app.platformName() if app is not None else ''
    except Exception:
        plat = ''
    if plat == 'offscreen' or os.environ.get('QT_QPA_PLATFORM', '').lower().startswith('offscreen'):
        return False, 'offscreen platform'
    try:
        from PyQt6 import QtQuick3D  # noqa: F401
        from PyQt6.QtQuickWidgets import QQuickWidget  # noqa: F401
    except Exception as exc:  # module missing from the package
        return False, f'Qt Quick 3D missing ({type(exc).__name__})'
    if not QML_PATH.exists():
        return False, 'viewer3d_quick.qml missing'
    return True, ''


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

    def to_map(self):
        return {
            'key': self.key, 'base': self.base, 'roughness': self.roughness,
            'metalness': self.metalness, 'opacity': self.opacity,
            'albedo': self.albedo or '', 'normal': self.normal or '',
            'normalStrength': self.normal_strength, 'blend': self.blend,
            'specular': self.specular, 'clearcoat': self.clearcoat,
        }


def _hexn(c, fallback='#888888'):
    q = QColor(str(c or ''))
    return q.name() if q.isValid() else fallback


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
            return MaterialSpec(key, '#a9c4d6', roughness=0.04, metalness=0.0, opacity=0.28,
                                blend=True, specular=1.0)
        if kind == 'grass':
            return MaterialSpec(key, _hexn(self.pal.get('ground'), '#5a6b44'), roughness=0.95,
                                albedo='grass', normal='grass', normal_strength=0.6,
                                tile=(120.0, 120.0), specular=0.2)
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
            return MaterialSpec(key, arg, roughness=0.38, metalness=0.55, normal='metalrib',
                                normal_strength=1.4, tile=(METAL_COVER_IN, METAL_COVER_IN), specular=0.6)
        if kind == 'metalroof':
            return MaterialSpec(key, arg, roughness=0.36, metalness=0.6, normal='metalrib',
                                normal_strength=1.4, tile=(METAL_COVER_IN, METAL_COVER_IN), specular=0.6)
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
            return MaterialSpec(key, '#ffffff' if masonry else col,
                                roughness=0.9 if masonry else 0.62, albedo=alb, normal=nrm,
                                normal_strength=1.5, tile=tile, specular=0.35)
        if kind == 'stucco':
            return MaterialSpec(key, arg, roughness=0.95, albedo='stucco', normal='stucco',
                                normal_strength=0.8, tile=(60.0, 60.0), specular=0.25)
        if kind == 'paint':
            return MaterialSpec(key, arg, roughness=0.7, specular=0.35)
        if kind == 'drywall':
            return MaterialSpec(key, arg, roughness=0.9, specular=0.25)
        if kind == 'shingle':
            return MaterialSpec(key, arg, roughness=0.95, albedo='shingle', normal='shingle',
                                normal_strength=1.6, tile=(36.0, 33.75), specular=0.25)
        if kind == 'doorpaint':
            return MaterialSpec(key, arg, roughness=0.42, specular=0.5, clearcoat=0.2)
        if kind == 'garage':
            return MaterialSpec(key, arg, roughness=0.45, metalness=0.2, specular=0.5)
        if kind == 'alu':
            return MaterialSpec(key, arg, roughness=0.32, metalness=0.85, specular=0.7)
        if kind == 'hardware':
            return MaterialSpec(key, arg, roughness=0.25, metalness=1.0, specular=0.8)
        if kind == 'trimpaint':
            return MaterialSpec(key, arg, roughness=0.5, specular=0.45)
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
        if kind == 'enamel':
            return MaterialSpec(key, arg, roughness=0.3, metalness=0.1, specular=0.6)
        return MaterialSpec(key, arg or '#888888', roughness=0.8, specular=0.35)


# ── procedural textures (no image assets, no licences) ─────────────────────

_TEX_SIZE = 512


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
        if joint == 'top':                            # dutch lap cove
            height = np.where(t > 0.55, 0.45 - (t - 0.55), 1.0 - t * 0.6)
        lum = 0.9 + 0.1 * t
        lum = np.where(t < 0.06, 0.62 + t * 3.0, lum)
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
        height = (1.0 - t) * 0.8 + 0.2 * grit
    elif kind == 'metalrib':
        ribs = METAL_COVER_IN / METAL_RIB_OC_IN       # tile = one 3' sheet
        x = (uu * ribs) % 1.0 * METAL_RIB_OC_IN       # major rib every 12 in
        major = np.clip(1.0 - np.abs(x - METAL_RIB_OC_IN / 2) / 0.75, 0, 1)
        minor = np.clip(1.0 - np.abs(((x + 3.0) % 6.0) - 3.0) / 0.35, 0, 1) * 0.25
        height = np.maximum(major, minor)
    elif kind == 'stone':
        cols = STONE_COLORS.get(arg, STONE_COLORS['limestone'])
        cells = rng.random((40, 2)) * [1.0, 1.0]
        pts = np.concatenate([cells + [dx, dy] for dx in (-1, 0, 1) for dy in (-1, 0, 1)])
        d = np.full((n, n), 9.0, np.float32)
        d2 = np.full((n, n), 9.0, np.float32)
        owner = np.zeros((n, n), int)
        for k, (px, py) in enumerate(pts):
            dist = ((uu - px) * 1.4) ** 2 + (vv - py) ** 2
            closer = dist < d
            d2 = np.where(closer, d, np.minimum(d2, dist))
            owner = np.where(closer, k % 40, owner)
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
        lum = 0.7 + 0.35 * fine + 0.15 * blades
        tint = np.stack([lum * 0.95, lum * 1.05, lum * 0.8], -1)
        height = blades * 0.7 + fine * 0.3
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
    elif kind == 'osb':
        flakes = _noise(rng, n, 6)
        lum = 0.8 + 0.35 * flakes
        height = flakes * 0.3
    if tint is None:
        tint = np.repeat(lum[..., None], 3, axis=2)
    return np.asarray(height, np.float32), np.clip(np.asarray(tint, np.float32), 0, 1)


def normal_from_height(height, strength=3.0):
    gy, gx = np.gradient(height.astype(np.float32))
    nx = -gx * strength
    ny = -gy * strength
    nz = np.ones_like(nx)
    ln = np.sqrt(nx * nx + ny * ny + nz * nz)
    return np.stack([nx / ln, ny / ln, nz / ln], -1)


def texture_rgba(name, kind):
    """RGBA8 bytes, rows top-down for QQuick3DTextureData (v=0 is the bottom row)."""
    height, tint = texture_maps(name)
    if kind == 'normal':
        arr = normal_from_height(height, 6.0) * 0.5 + 0.5
    else:
        arr = tint
    rgba = np.concatenate([arr, np.ones(arr.shape[:2] + (1,), np.float32)], -1)
    rgba = (np.clip(rgba, 0, 1) * 255 + 0.5).astype(np.uint8)
    return np.ascontiguousarray(rgba[::-1]).tobytes()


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
    base = len(bucket.rows)
    qn = to_quick(n)
    qt = to_quick(along)
    qb = to_quick(up)
    for p in vs:
        u = (p[0] * along[0] + p[1] * along[1] + p[2] * along[2]) / tu
        v = (p[0] * up[0] + p[1] * up[1] + p[2] * up[2]) / tv
        q = to_quick(p)
        bucket.rows.append((q[0], q[1], q[2], qn[0], qn[1], qn[2], u, v,
                            qt[0], qt[1], qt[2], qb[0], qb[1], qb[2]))
    cnt = len(vs)
    # Back side: same corners, flipped normal and tangent frame.
    back = len(bucket.rows)
    for k in range(cnt):
        r = bucket.rows[base + k]
        bucket.rows.append((r[0], r[1], r[2], -r[3], -r[4], -r[5], -r[6], r[7],
                            -r[8], -r[9], -r[10], r[11], r[12], r[13]))
    for i in range(1, cnt - 1):
        bucket.idx.extend((base, base + i, base + i + 1))
        bucket.idx.extend((back, back + i + 1, back + i))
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
        part = fc.get('part') or mat
        if uid is None and mat in ('roof', 'gable'):
            # Roof planes and gable ends get their own pick ids (runtime only).
            d = n[0] * vs[0][0] + n[1] * vs[0][1] + n[2] * vs[0][2]
            pk = (mat, round(n[0], 2), round(n[1], 2), round(n[2], 2), round(d / 6.0))
            uid = plane_ids.setdefault(pk, -1000 - len(plane_ids))
            part = mat
        uid = -1 if uid is None else int(uid)
        drawn += 1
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
    if lo[0] > hi[0]:
        lo, hi = [0, 0, 0], [1, 1, 1]
    c = tuple((a + b) / 2.0 for a, b in zip(lo, hi))
    r = max(24.0, 0.5 * math.dist(lo, hi))
    mats = {k: res.specs[k] for k in {m.material for m in meshes}}
    return Scene(meshes, mats, c, r, len(faces), drawn)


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
        'eye': to_quick(eye), 'target': to_quick(target), 'up': to_quick(up),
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
            'skyTop': '#4f7fae', 'skyHorizon': '#c9d9e6', 'groundHorizon': '#c3cab9',
            'groundBottom': '#8e977f', 'sunBright': 2.0, 'probe': 0.9, 'night': False}
    if sky == 'dusk':
        look.update(skyTop='#2a1d3a', skyHorizon='#d9825a', sunBright=1.1, probe=0.55)
    elif sky == 'night':
        look.update(skyTop='#05080f', skyHorizon='#1b2638', sunBright=0.25, probe=0.18,
                    night=True)
    elif sky == 'day':
        look.update(skyTop='#5d93c6', skyHorizon='#dce8f1')
    return look


# ── Qt Quick bridge and widget ──────────────────────────────────────────────

def _geometry_cls():
    from PyQt6.QtQuick3D import QQuick3DGeometry
    from PyQt6.QtGui import QVector3D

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
            self.setVertexData(QByteArray(mesh.verts.tobytes()))
            self.setIndexData(QByteArray(mesh.index.tobytes()))
            self.setBounds(QVector3D(*mesh.bmin), QVector3D(*mesh.bmax))
            self.update()

    return _MeshGeometry


def _cpp_owned(obj):
    from PyQt6.QtQml import QQmlEngine
    QQmlEngine.setObjectOwnership(obj, QQmlEngine.ObjectOwnership.CppOwnership)
    return obj


class SceneBridge(QObject):
    """Python side of viewer3d_quick.qml."""

    sceneReady = pyqtSignal()
    cameraChanged = pyqtSignal('QVariantMap')
    lookChanged = pyqtSignal('QVariantMap')
    pickRequested = pyqtSignal(float, float)
    selectionChanged = pyqtSignal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._meshes = []
        self._geoms = []
        self._retired = []
        self._materials = {}
        self._textures = {}
        self.last_pick = None

    def set_scene(self, scene: Scene):
        Geo = _geometry_cls()
        old = self._geoms
        self._meshes = scene.meshes
        # QQuick3DGeometry only takes a QQuick3DObject parent, so Python holds
        # the references and QML is told not to garbage-collect them.
        self._geoms = [_cpp_owned(Geo(m)) for m in scene.meshes]
        self._materials.update({k: s.to_map() for k, s in scene.materials.items()})
        self.sceneReady.emit()
        # QML destroys the old Models on a later turn of the event loop and the
        # render thread may still hold them for a frame, so old geometry is
        # kept for one more rebuild before it is deleted.
        self._retired.append(old)
        while len(self._retired) > 2:
            for g in self._retired.pop(0):
                g.deleteLater()

    @pyqtSlot(result=int)
    def meshCount(self):
        return len(self._meshes)

    @pyqtSlot(int, result=QObject)
    def meshGeometry(self, i):
        return self._geoms[i]

    @pyqtSlot(int, result='QVariantMap')
    def meshInfo(self, i):
        m = self._meshes[i]
        return {'uid': m.uid, 'part': m.part, 'material': m.material}

    @pyqtSlot(str, result='QVariantMap')
    def materialSpec(self, key):
        return self._materials.get(key, {'key': key, 'base': '#888888', 'roughness': 0.8,
                                         'metalness': 0.0, 'opacity': 1.0, 'albedo': '',
                                         'normal': '', 'normalStrength': 1.0,
                                         'blend': False, 'specular': 0.5, 'clearcoat': 0.0})

    @pyqtSlot(str, str, result=QObject)
    def texture(self, name, kind):
        key = (name, kind)
        td = self._textures.get(key)
        if td is None:
            from PyQt6.QtQuick3D import QQuick3DTextureData
            td = _cpp_owned(QQuick3DTextureData())
            td.setSize(QSize(_TEX_SIZE, _TEX_SIZE))
            td.setFormat(QQuick3DTextureData.Format.RGBA8)
            td.setHasTransparency(False)
            td.setTextureData(QByteArray(texture_rgba(name, kind)))
            self._textures[key] = td
        return td

    @pyqtSlot(int, str, str, float, float, float, bool)
    def reportPick(self, uid, part, material, x, y, z, hit):
        self.last_pick = {'hit': bool(hit), 'uid': int(uid), 'part': part,
                          'material': material, 'pos': (x, -z, y)}


class QuickViewer3DWidget(v3.Viewer3DWidget):
    """Viewer3DWidget drawn by Qt Quick 3D. Same state, menus and camera."""

    failed = pyqtSignal(str)
    picked = pyqtSignal('QVariantMap')

    def __init__(self, parent=None):
        super().__init__(parent)
        from PyQt6.QtQuickWidgets import QQuickWidget
        self._sync_pending = False
        self._geo_key = None
        self._scene = None
        self._frames = 0
        self._failed = False
        self.build_ms = 0.0
        self.selection = None
        self._bridge = SceneBridge(self)
        q = QQuickWidget(self)
        q.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        q.setClearColor(QColor('#9fb9cf'))
        q.setFocusPolicy(Qt.FocusPolicy.NoFocus)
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
        q.setSource(QUrl.fromLocalFile(str(QML_PATH)))
        try:
            q.quickWindow().afterRendering.connect(self._count_frame)
        except Exception:
            pass

    # -- failure -> Classic ------------------------------------------------
    def _on_status(self, status):
        from PyQt6.QtQuickWidgets import QQuickWidget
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
        from PyQt6.QtQuickWidgets import QQuickWidget
        return (not self._failed) and self._quick.status() == QQuickWidget.Status.Ready

    def _count_frame(self):
        self._frames += 1

    def frame_count(self):
        return self._frames

    # -- input: same handlers as Classic, plus pick and zoom-to-cursor -----
    def eventFilter(self, obj, e):
        if obj is self._quick:
            from PyQt6.QtCore import QEvent
            t = e.type()
            if t in (QEvent.Type.MouseButtonPress, QEvent.Type.Wheel, QEvent.Type.KeyPress):
                self._autoframe = None
            if t == QEvent.Type.MouseButtonPress:
                self.mousePressEvent(e)
                return True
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

    def mouseMoveEvent(self, e):
        # Orbit mode: a still click selects; a drag only orbits once it has
        # moved past 4 px. Orbiting never clears the selection.
        if (self._press is not None and not self._dragged
                and self._btn == Qt.MouseButton.LeftButton):
            moved = math.hypot(e.position().x() - self._press.x(),
                               e.position().y() - self._press.y())
            if moved < self.DEADZONE_PX:
                return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        click = (self._btn == Qt.MouseButton.LeftButton and not self._dragged
                 and not self._walk)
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
        self._bridge.selectionChanged.emit(int(sel.get('uid', -999999)) if sel else -999999,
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

    def pick_at(self, x, y):
        """Ray-pick the drawing item at a widget point. Logged; ids are runtime only."""
        self._bridge.last_pick = None
        self._bridge.pickRequested.emit(float(x), float(y))
        res = self._bridge.last_pick or {'hit': False, 'uid': -1, 'part': '', 'material': ''}
        if res.get('hit'):
            LOG.info('3D pick uid=%s part=%s material=%s', res['uid'], res['part'], res['material'])
        else:
            LOG.info('3D pick: miss')
        self.picked.emit(res)
        return res

    # -- drawing -------------------------------------------------------------
    def paintEvent(self, _e):
        pass

    def update(self, *args):
        if not getattr(self, '_sync_pending', True):
            self._sync_pending = True
            QTimer.singleShot(0, self._sync)

    def reset_view(self):
        super().reset_view()
        # Auto-frame (~60%) follows the first real size of the widget until
        # the user touches the camera.
        self._autoframe = (max(1, self.width()), max(1, self.height()))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        af = getattr(self, '_autoframe', None)
        if af:
            w, h = max(1, self.width()), max(1, self.height())
            self._cam['scale'] = float(self._cam.get('scale', 1.0)) * min(w, h) / min(af)
            self._autoframe = (w, h)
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
        if key != self._geo_key:
            import time
            t0 = time.perf_counter()
            try:
                self._scene = build_scene(
                    self._faces, self._cam, self._mode, self._filters(),
                    self._paint_colors(), self._siding_id, self._wall_hex)
                self._bridge.set_scene(self._scene)
            except Exception as exc:          # never crash: fall back to Classic
                LOG.exception('Quick 3D scene build failed')
                self._fail(f'scene build failed: {exc}')
                return
            self.build_ms = (time.perf_counter() - t0) * 1000.0
            self._geo_key = key
        self._push_camera()
        self._push_look()

    def _push_camera(self):
        p = camera_params(self._cam, self.width(), self.height())
        self._bridge.cameraChanged.emit({
            'ex': p['eye'][0], 'ey': p['eye'][1], 'ez': p['eye'][2],
            'tx': p['target'][0], 'ty': p['target'][1], 'tz': p['target'][2],
            'fov': p['fov'], 'ortho': p['ortho'], 'mag': p['mag'],
            'near': p['near'], 'far': p['far']})

    def _push_look(self):
        look = sun_params(self._hour, self._sky)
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
            'sunBright': look['sunBright'], 'probe': look['probe'],
            'cx': c[0], 'cy': c[1], 'cz': c[2], 'radius': r,
            'flat': style == 'lines', 'ao': style != 'lines', 'hud': hud})
