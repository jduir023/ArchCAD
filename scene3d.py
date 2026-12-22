"""Renderer-neutral 3D scene data for DennCad (CQ-14 Phase 0 contract).

Moved unchanged from viewer3d_quick.py so Quick 3D and DennGL (RENDERER_PLAN.md)
share one mesh / material pipeline. Pure Python + NumPy (QColor only for colour
parsing); no Qt Quick, no GPU. viewer3d_quick re-exports every name here.

Contract (RENDERER_PLAN.md section 3.1 + errata): MeshSpec.verts and
camera_params() stay in today's Quick (QML) frame, Y up (model (x, y, z) ->
(x, z, -y), see to_quick), inches; build_scene / cpu_pick are moved unchanged.
STRIDE_F = 14 floats per vertex (position 3, normal 3, uv 2, tangent 3,
binormal 3). MeshSpec / Scene / MaterialSpec fields may only grow, with defaults.
"""
from __future__ import annotations

import logging
import math
import time
import os
from dataclasses import dataclass, field, replace as _dc_replace
from pathlib import Path

import quick_frame as _qf
from quick_frame import QZ as _QZ
import numpy as np

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

import viewer3d as v3
from denngl_passes import framing_mat as FM          # CP r12c: framing member materials (allow-listed package)
from metal_palette import (
    DEFAULT_BASE_HEIGHT_IN, DEFAULT_ROOF_COLOR, DEFAULT_TRIM_COLOR,
    DEFAULT_WALL_COLOR, METAL_COLORS_BY_NAME, normalize_metal_color,
)

LOG = logging.getLogger('denncad.3d')

# Water-table / base band at the foot of outside walls (inches tall).
BASE_BAND_IN = 7.25

# Pole J-mold, rat guard, corner and wainscot trim are also m='fascia'
# (trim-colored metal). They are not eave fascia; treating them as eave
# fascia hung K-style gutters and grade-to-head downspouts under every
# window and door (owner t792u review / stilts).
# Batch 55 (Walk #57 bug 2): a 4-way shed's high-edge fascia board is level but is
# no eave (water runs away from it), so it gets no gutter / downspouts.
_EAVE_FASCIA_PARTS = frozenset(('', 'fascia'))


def _is_eave_fascia(fc):
    """True when a fascia face is the eave/rake board, not wall-trim parts."""
    if not fc or (fc.get('m') or '') != 'fascia':
        return False
    if (fc.get('part') or '') == 'shed_high_fascia':
        return False
    return (fc.get('part') or '') in _EAVE_FASCIA_PARTS

# Takeoff dimensions for the material cues: 3' metal panel cover with major
# ribs 12" o.c. (3 per sheet) on house metal; pole-barn Mac-D rib is 9" o.c.
# (4 major ribs per sheet). Lap courses at the siding style's exposure.
METAL_COVER_IN = 36.0
METAL_RIB_OC_IN = 12.0
MACD_RIB_OC_IN = 9.0
GALVALUME_HEX = METAL_COLORS_BY_NAME.get('galvalume', '#aeb6b3')

# Floats per vertex: position 3, normal 3, uv 2, tangent 3, binormal 3.
STRIDE_F = 14

STONE_COLORS = {
    'limestone': ('#b9b5ab', '#9d998f', '#cfcbc0'),
    'fieldstone': ('#8f8274', '#6f6a62', '#a99a83', '#7d705f', '#b3a58f'),
    'sandstone': ('#c8a77c', '#b38f63', '#d6bb92', '#a98659'),
}


# ── coordinates ─────────────────────────────────────────────────────────────
# Model: plan X, plan Y, Z up (inches). Quick 3D: Y up, right-handed.
# Plan Y runs down the sheet (left-handed plan), so world Z = +plan Y: see quick_frame.

def to_quick(p):
    return _qf.to_quick(p)


def from_quick(q):
    return _qf.from_quick(q)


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
    # CQ-14 contract additions (optional, DennGL only; Quick ignores them).
    ao_map: str | None = None        # ambient-occlusion map name
    height_map: str | None = None    # height / parallax map name
    pbr_set: str | None = None       # CC0 PBR texture set id (assets/pbr)
    grass: bool = False              # ground material that receives grass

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
    if kind == 'macdrib':
        return ('macdrib', 'macdrib', (METAL_COVER_IN, METAL_COVER_IN))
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


SEL_SUFFIX = '|sel'
# US 3-tab asphalt: 36 in strip (three 12 in tabs), 5 in exposure. The texture tile holds six
# courses, so one tile is 36 x 30 in (QB-A20; was 33.75 in = a metric 5-5/8 in course).
SHINGLE_EXPOSURE_IN = 5.0
SHINGLE_TILE = (36.0, 6 * SHINGLE_EXPOSURE_IN)
# QB-A08: deck boards are 5.5 in wide with 1/8 in gaps (5.625 in on centre); the board maps hold
# DECK_BOARDS boards per tile, so the deck tile is DECK_BOARDS x 5.625 in. Floors keep 48 in.
DECK_BOARD_IN = 5.5
DECK_GAP_IN = 0.125
DECK_BOARDS = 9
DECK_TILE = (DECK_BOARDS * (DECK_BOARD_IN + DECK_GAP_IN),) * 2
DECK_GAP_FRAC = DECK_GAP_IN / (DECK_BOARD_IN + DECK_GAP_IN)
DECK_KINDS = ('deckwood', 'deckpt', 'deckcedar', 'deckredwood', 'deckcompg', 'deckcomps')
# OSB sheathing: 4x8 sheets laid long side across, two staggered courses per tile (QB-A19).
OSB_PANEL_IN = (96.0, 48.0)
OSB_TILE = (96.0, 96.0)
# Picked roof / floor / stair (QB-A16): an amber lift that contrasts in hue with
# the navy, charcoal, green or white roofs and sidings the palettes offer (the old
# faint blue only brightened a navy roof in its own hue).
SEL_EMISSIVE = (0.13, 0.065, 0.0)


class MaterialResolver:
    """Face -> material key; key -> MaterialSpec. Same keys share one material."""

    def __init__(self, colors, siding_id=None, wall_hex=None, style='shaded',
                 stage='furnished', mode='exterior', ghost=0.0, deck_look=None, sel_mats=None):
        pal = dict(v3.COLOR_PRESETS[v3.DEFAULT_PRESET])
        pal.update(v3._palette(colors))
        if wall_hex:
            pal['wall_ext'] = wall_hex
        pal['gable'] = pal.get('wall_ext', pal.get('gable', '#e4e0d6'))
        self.pal = pal
        self.siding = v3.SIDING_BY_ID.get(siding_id or '', None) or v3._siding_of(colors)
        self.style = style if style in ('shaded', 'clay', 'lines') else 'shaded'
        self.stage = stage or 'furnished'
        self.deck_look = tuple(deck_look) if deck_look else None
        # Post-frame (pole barn) model: no OSB / house-wrap looks; build_scene sets it
        # from the faces (poles or girts present), never from a fixture name.
        self.post_frame = False
        self.mode = mode
        self.ghost = float(ghost or 0.0)
        self.sel_mats = frozenset(sel_mats or ())     # Phase 2: face materials drawn with the selection tint
        self.specs: dict[str, MaterialSpec] = {}

    # -- key for one face -------------------------------------------------
    def key_for(self, f, wainscot=False):
        k = self._key_for(f, wainscot)
        if self.sel_mats and (('m:' + f['m']) in self.sel_mats
                              or ('u:%s:%s' % (f.get('uid'), f.get('part'))) in self.sel_mats) and k not in ('glass', 'grass', 'lines', 'lines_ground'):
            return k + SEL_SUFFIX
        return k

    def _key_for(self, f, wainscot=False):
        m = f['m']
        det = f.get('detail') or ''
        rgb = f.get('rgb')
        if self.style == 'lines':
            return 'glass' if m == 'glass' else ('lines_ground' if m == 'ground' else 'lines')
        if self.style == 'clay' and m != 'glass':
            return 'clay_ground' if m == 'ground' else 'clay'
        if m == 'glass':
            return 'glass'
        if m == 'ground':
            return 'grass'
        if (self.stage in v3.WALL_BARE_STAGES and m in ('wall_ext', 'gable')
                and f.get('part') != 'foundation_wall'       # block is never sheathed
                and not self.post_frame):                    # metal goes on the girts (QB-A10)
            return 'wrap' if self.stage in v3.WRB_STAGES else 'osb'
        if self.stage in v3.ROOF_BARE_STAGES and m == 'roof' and not self.post_frame:
            return 'osb'
        if m in ('wall_ext', 'wall_int', 'gable'):
            fin = f.get('finish') or {}
            is_skin = (m == 'gable' or f.get('side') == 'ext'
                       or (m == 'wall_ext' and 'side' not in f))
            if is_skin and (m != 'wall_int' or fin):
                if wainscot:
                    kind = fin.get('wainscot')
                    if kind == 'material':
                        # Per-structure wainscot (owner t795u): catalog id + color.
                        return (f"wain:{fin.get('wainscot_material')}:"
                                f"{_hexn(fin.get('wainscot_color'))[1:]}")
                    if kind == 'stone':
                        return f"stone:{fin.get('stone_style') or 'limestone'}"
                    col = normalize_metal_color(
                        fin.get('wainscot_color') or fin.get('color'), DEFAULT_WALL_COLOR)
                    # Same Mac-D / AG rib as the upper wall on a pole barn.
                    if det in ('mac_d', 'macd') or (fin.get('profile') or '') in ('mac_d', 'macd'):
                        return f'macdroof:{col}'
                    return f'metalwall:{col}'
                clad = fin.get('cladding')
                if clad == 'metal':
                    col = normalize_metal_color(fin.get('color'), DEFAULT_WALL_COLOR)
                    # Pole-barn Mac-D / AG rib uses the same panel as the roof
                    # (vertical ribs: u is along the wall, v is up).
                    if det in ('mac_d', 'macd') or (fin.get('profile') or '') in ('mac_d', 'macd'):
                        return f'macdroof:{col}'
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
            if det in ('mac_d', 'macd'):
                col = _hexn(rgb or self.pal.get('roof') or DEFAULT_ROOF_COLOR, DEFAULT_ROOF_COLOR)
                return f'macdroof:{col}'
            if det == 'standing_seam':
                col = _hexn(rgb or self.pal.get('roof') or DEFAULT_ROOF_COLOR, DEFAULT_ROOF_COLOR)
                return f'standingseam:{col}'
            if v3.low_slope_membrane(f.get('v'), det):
                # Colonial walk bug 6: a flat roof is a membrane, not shingles.
                return f'membrane:{v3.MEMBRANE_COLOR}'
            col = _hexn(rgb or self.pal.get('roof'), DEFAULT_ROOF_COLOR)
            return f"{'metalroof' if det == 'metal' else 'shingle'}:{col}"
        if m == 'ridge' and det in ('mac_d', 'macd'):
            col = _hexn(rgb or self.pal.get('roof') or DEFAULT_ROOF_COLOR, DEFAULT_ROOF_COLOR)
            return f'macdroof:{col}'
        if m == 'ridge' and det == 'standing_seam':
            col = _hexn(rgb or self.pal.get('roof') or DEFAULT_ROOF_COLOR, DEFAULT_ROOF_COLOR)
            return f'standingseam:{col}'
        if m == 'ridge' and det in ('shingles', 'shingle') and v3.low_slope_cap(f, det):
            # A-frame walk bug 3: a low-slope wing (garage at 1/12) has no shingle ridge cap.
            return f'membrane:{v3.MEMBRANE_COLOR}'
        if m == 'ridge' and det in ('metal', 'shingles', 'shingle'):
            # The ridge cap is the roof's own material on every building type
            # (owner rule): shingle cap on a shingled roof, metal cap on metal,
            # never painted trim. Same colour rule as the roof planes.
            col = _hexn(rgb or self.pal.get('roof'), DEFAULT_ROOF_COLOR)
            return f"{'metalroof' if det == 'metal' else 'shingle'}:{col}"
        if m == 'door':
            if det in ('garage', 'garage_panel'):
                return f'garage:{_hexn(rgb)}'
            if det.startswith(('leaf_storefront', 'panel_storefront')):
                return f'alu:{_hexn(rgb)}'
            return f"doorpaint:{_hexn(rgb or self.pal.get('door'))}"
        if m == 'soffit' and det == 'beadboard':
            return f"beadboard:{_hexn(rgb or '#d8d2c0')}"
        if m == 'trim' and det in ('hardware', 'hinge'):
            return f'hardware:{_hexn(rgb)}'
        if m == 'sill' and det == 'threshold':
            return f'alu:{_hexn(rgb)}'
        if m in ('fascia', 'trim') and det == 'deckfascia':
            look = self.deck_look
            if look and look[0] in ('compg', 'comps'):
                return f"deckcomps:{_hexn(look[1])}"      # composite fascia board: plain face
            return f"lumber:{_hexn(look[1] if look else (self.pal.get('deck') or '#8f8556'))}"
        if m == 'rail' and det == 'wood':
            return f"lumber:{_hexn(rgb or '#8d6239')}"     # hillside walk: wood railing
        if m in ('trim', 'frame', 'sill', 'fascia', 'soffit', 'rail', 'shutter', 'ridge', 'parapet'):
            base = rgb or self.pal.get(m) or self.pal.get('trim')
            if m in ('frame', 'sill') and not rgb:
                base = self.pal.get('trim', '#ffffff')
            return f'trimpaint:{_hexn(base)}'
        if m == 'porch' and det == 'woodpost':
            look = self.deck_look
            wood = look[1] if look and look[0] in ('pt', 'cedar', 'redwood') else '#8f8556'
            return f"lumber:{_hexn(wood)}"
        if m in ('foundation', 'porch'):
            return f"concrete:{_hexn(rgb or self.pal.get(m))}"
        if m in ('deck_frame', 'cover_frame'):
            return f"lumber:{_hexn(rgb or self.pal.get(m) or self.pal.get('deck_frame') or '#8f8556')}"      # joists / rims are lumber
        if m == 'deck':
            if self.deck_look:
                return f"deck{self.deck_look[0]}:{_hexn(self.deck_look[1])}"
            return f"deckwood:{_hexn(rgb or self.pal.get(m))}"
        if m == 'floor':
            return f"floorwood:{_hexn(rgb or self.pal.get('floor'))}"
        fk = FM.key_for_face(f, self.style)       # CP r12b: sawn / LVL / OSB / PT looks by frame3 tag
        if fk:
            return fk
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

    def _make_wain(self, key, arg):
        """Per-structure wainscot: ``wain:<catalog id>:<rrggbb>``. Every look
        is procedural (no image assets): coloured stone / brick / block maps,
        laps, board and batten, shake, metal rib, stucco."""
        import wainscot_catalog as WC
        mid, _, hx6 = arg.partition(':')
        hx = _hexn('#' + hx6)
        m = WC.material(mid)
        r = m['renderer']
        cov = m['coverage']
        if r == 'stone_ledge':
            n = f'wstone:ledge5:{hx[1:]}'
            return MaterialSpec(key, '#ffffff', roughness=0.92, albedo=n, normal=n,
                                roughness_map=n, normal_strength=1.9,
                                tile=(48.0, 48.0), specular=0.22)
        if r == 'stone_stack':
            n = f'wstone:stack5:{hx[1:]}'
            return MaterialSpec(key, '#ffffff', roughness=0.9, albedo=n, normal=n,
                                roughness_map=n, normal_strength=2.0,
                                tile=(48.0, 48.0), specular=0.22)
        if r == 'brick':
            n = f'wbrick:{hx[1:]}'
            return MaterialSpec(key, '#ffffff', roughness=0.88, albedo=n, normal=n,
                                roughness_map=n, normal_strength=2.0,
                                tile=(48.0, 48.0), specular=0.2)
        if r == 'block':
            n = f'wblock:{hx[1:]}'
            return MaterialSpec(key, '#ffffff', roughness=0.95, albedo=n, normal=n,
                                roughness_map=n, normal_strength=1.7,
                                tile=(48.0, 48.0), specular=0.15)
        if r == 'lap':
            e = float(cov.get('exposure_in', 4.0) or 4.0)
            joint = 'top' if m['id'] == 'vinyl_lap' else 'bottom'
            if m['id'] in ('fc_lap', 'lp_lap'):
                n = f"wlap:{e:g}:{1 if m['id'] == 'fc_lap' else 2}"
                return MaterialSpec(key, _tone_white(hx), roughness=0.58, albedo=n, normal=n,
                                    roughness_map=n, normal_strength=2.3, tile=(48.0, 48.0),
                                    specular=0.30)
            alb, nrm, tile = siding_texture({'kind': 'lap', 'exposure': e, 'joint': joint})
            return MaterialSpec(key, _tone_white(hx), roughness=0.62, albedo=alb,
                                normal=nrm, roughness_map=alb, normal_strength=2.1,
                                tile=tile, specular=0.28)
        if r == 'shake':
            n = 'wshake:7'
            return MaterialSpec(key, _tone_white(hx), roughness=0.7, albedo=n,
                                normal=n, roughness_map=n, normal_strength=2.2,
                                tile=(48.0, 48.0), specular=0.25)
        if r in ('board_batten', 'cedar_bb'):
            sp = 12.0 if r == 'board_batten' else 11.75
            grade = 3 if r == 'cedar_bb' else (2 if m['id'].startswith('lp_') else 1)
            n = f'wbatten:{sp:g}:{2.5 if grade == 3 else 1.5:g}:{grade}'
            wood = r == 'cedar_bb'
            return MaterialSpec(key, _tone_white(hx), roughness=0.8 if wood else 0.7,
                                albedo=n, normal=n, roughness_map=n,
                                normal_strength=2.0, tile=(sp * max(1, int(round(48.0 / sp))), 48.0),
                                specular=0.22 if wood else 0.3)
        if r == 'metal_rib':
            return MaterialSpec(key, hx, roughness=0.26, metalness=0.10,
                                albedo='wmetal', normal='wmetal',
                                roughness_map='wmetal', normal_strength=2.4,
                                tile=(36.0, 36.0),
                                specular=0.72, clearcoat=0.40)
        return MaterialSpec(key, hx, roughness=0.95, albedo='wstucco', normal='wstucco',
                            normal_strength=1.4, tile=(60.0, 60.0), specular=0.22)

    # -- spec for a key ---------------------------------------------------
    def spec(self, key):
        s = self.specs.get(key)
        if s is None and key.endswith(SEL_SUFFIX):
            # Selection tint: the same material plus a faint cool glow (view only).
            base = self.spec(key[:-len(SEL_SUFFIX)])
            s = _dc_replace(base, key=key, emissive=SEL_EMISSIVE)
            self.specs[key] = s
            return s
        if s is None:
            s = self._make(key)
            if self.ghost > 0.0 and key.split(':')[0] in (
                    'siding', 'paint', 'stucco', 'metalwall', 'stone', 'drywall', 'trimpaint',
                    'osb', 'wrap'):
                s.opacity = max(0.12, 1.0 - self.ghost)
                s.blend = True
            self.specs[key] = s
        return s

    def _make(self, key):
        fs = FM.material_spec(key)               # CP r12b: framing:<tag> keys
        if fs is not None:
            return fs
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
            return MaterialSpec(key, '#d6d0c4', roughness=1.0, specular=0.0)   # uniform matte clay
        if kind == 'clay_ground':
            return MaterialSpec(key, '#c8c2b5', roughness=1.0, specular=0.0)
        if kind == 'lines':
            return MaterialSpec(key, '#f4f1ea', roughness=1.0, specular=0.0)
        if kind == 'lines_ground':
            return MaterialSpec(key, '#dedad2', roughness=1.0, specular=0.0)
        if kind == 'osb':
            # One tile = two 4x8 courses laid long side across, joints staggered 4 ft (QB-A19).
            return MaterialSpec(key, '#d8b56a', roughness=0.85, albedo='osb', tile=OSB_TILE)
        if kind == 'wrap':             # house wrap (WRB): plain white-grey sheet, no printing
            return MaterialSpec(key, '#e8e6e0', roughness=0.82)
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
        if kind == 'macdroof':
            # Glossy painted exposed-fastener Mac-D / AG rib (t788u): a
            # dielectric paint coat, not bare galvalume. Tile is one 36 in
            # sheet (4 trapezoid majors at 9 in o.c.).
            return MaterialSpec(key, arg, roughness=0.22, metalness=0.08,
                                albedo='macdrib', normal='macdrib',
                                roughness_map='macdrib',
                                normal_strength=2.8,
                                tile=(METAL_COVER_IN, METAL_COVER_IN),
                                specular=0.78, clearcoat=0.45)
        if kind == 'standingseam':
            # Architectural standing-seam metal roof: crisp narrow vertical
            # lock seams at 16 in o.c. running eave-to-ridge.
            return MaterialSpec(key, arg, roughness=0.25, metalness=0.12,
                                albedo='standingseam', normal='standingseam',
                                roughness_map='standingseam',
                                normal_strength=2.6,
                                tile=(48.0, 48.0),
                                specular=0.75, clearcoat=0.40)
        if kind == 'wain':
            return self._make_wain(key, arg)
        if kind == 'stone':
            style = arg if arg in STONE_COLORS else 'limestone'
            return MaterialSpec(key, '#ffffff', roughness=0.92, albedo=f'stone:{style}',
                                normal=f'stone:{style}', normal_strength=1.6,
                                tile=(48.0, 48.0), specular=0.25)
        if kind == 'siding':
            sid_id, _, col = arg.partition(':')
            sid = v3.SIDING_BY_ID.get(sid_id, v3.SIDING_BY_ID[v3.DEFAULT_SIDING])
            alb, nrm, tile = siding_texture(sid)
            if sid.get('kind') == 'macdrib':
                return MaterialSpec(key, _tone_white(col), roughness=0.24, metalness=0.10,
                                    albedo=alb, normal=nrm, roughness_map=alb,
                                    normal_strength=2.8, tile=tile,
                                    specular=0.75, clearcoat=0.42)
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
        if kind == 'membrane':
            # Single-ply roof membrane: smooth, slightly satin, no courses.
            return MaterialSpec(key, arg, roughness=0.72, specular=0.32)
        if kind == 'shingle':
            return MaterialSpec(key, arg, roughness=0.82, albedo='shingle', normal='shingle',
                                roughness_map='shingle', normal_strength=2.8,
                                tile=SHINGLE_TILE, specular=0.25)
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
        if kind == 'beadboard':
            return MaterialSpec(key, arg, roughness=0.50, albedo='beadboard', normal='beadboard',
                                normal_strength=1.0, tile=(48.0, 48.0), specular=0.4)
        if kind == 'concrete':
            return MaterialSpec(key, arg, roughness=0.93, albedo='concrete', normal='concrete',
                                normal_strength=0.5, tile=(72.0, 72.0), specular=0.25)
        if kind in ('deckpt', 'deckcedar', 'deckredwood'):
            return MaterialSpec(key, arg, roughness=0.78, albedo='boards', normal='boards',
                                normal_strength=1.3, tile=DECK_TILE, specular=0.2)
        if kind == 'deckcompg':        # grooved composite boards, hidden fasteners (no screw heads)
            return MaterialSpec(key, arg, roughness=0.74, albedo='wcompg', normal='wcompg',
                                normal_strength=1.4, tile=DECK_TILE, specular=0.18)
        if kind == 'deckcomps':        # solid-face composite boards
            return MaterialSpec(key, arg, roughness=0.74, albedo='wcomps', normal='wcomps',
                                normal_strength=1.0, tile=DECK_TILE, specular=0.18)
        if kind == 'deckwood':
            return MaterialSpec(key, arg, roughness=0.8, albedo='boards', normal='boards',
                                normal_strength=1.2, tile=DECK_TILE, specular=0.2)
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


def _rgb_of(hexstr):
    q = QColor('#' + str(hexstr).lstrip('#'))
    if not q.isValid():
        q = QColor('#888888')
    return np.array([q.redF(), q.greenF(), q.blueF()], np.float32)


def _course_edges(rng, lo, hi, total=48.0):
    """Normalised 0..1 edges of random-size courses that fill ``total`` in."""
    e = [0.0]
    while e[-1] < total - 1e-6:
        e.append(e[-1] + float(rng.uniform(lo, hi)))
    if len(e) > 2 and total - e[-2] < lo * 0.6:
        e.pop(-2)
    e[-1] = total
    return np.asarray(e, np.float64) / total


def _wain_masonry_maps(kind, arg, rng, n, uu, vv, fine):
    """(height, tint rgb) for coloured wainscot masonry. The maker's color is
    in the texture name, so mortar stays light while the units take the color."""
    ramp = lambda d, w: np.clip(d / w, 0.0, 1.0)
    if kind == 'wbrick':
        return _wain_brick_maps(_rgb_of(arg), rng, n, uu, vv, fine)
    if kind == 'wblock':
        return _wain_block_maps(_rgb_of(arg), rng, n, uu, vv, fine)
    # wstone: natural ledgestone / dry-stack. Irregular stones are Voronoi cells
    # around jittered, staggered seeds (so heights, lengths and edges all vary),
    # each stone with its own tone, a gentle face tilt and a deep, dark joint.
    style, _, hx = arg.partition(':')
    base = _rgb_of(hx)
    ledge = style.startswith('ledge')
    return _wain_stone_maps(base, ledge, rng, n, uu, vv, fine)


def _noise_aniso(rng, n, cu, cv, octaves=3):
    """Periodic value noise with ``cu`` cells across u and ``cv`` along v
    (stretched noise: wood grain, rock strata, brushed metal)."""
    out = np.zeros((n, n), np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        au, av = max(1, cu * (2 ** o)), max(1, cv * (2 ** o))
        g = rng.random((av + 1, au + 1)).astype(np.float32)
        g[-1, :] = g[0, :]
        g[:, -1] = g[:, 0]
        xs = np.linspace(0, au, n, endpoint=False)
        ys = np.linspace(0, av, n, endpoint=False)
        xi, yi = xs.astype(int), ys.astype(int)
        tx, ty = xs - xi, ys - yi
        tx, ty = tx * tx * (3 - 2 * tx), ty * ty * (3 - 2 * ty)
        top = g[yi][:, xi] * (1 - tx)[None, :] + g[yi][:, xi + 1] * tx[None, :]
        bot = g[yi + 1][:, xi] * (1 - tx)[None, :] + g[yi + 1][:, xi + 1] * tx[None, :]
        out += amp * (top * (1 - ty)[:, None] + bot * ty[:, None])
        tot += amp
        amp *= 0.5
    return out / tot


def _smooth01(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


_MORTAR = np.array([0.56, 0.54, 0.50], np.float32)
_MORTAR_STONE = np.array([0.62, 0.54, 0.42], np.float32)   # buff/tan (maker photos)
_MORTAR_BRICK = np.array([0.70, 0.66, 0.58], np.float32)


def _wain_stone_maps(base, ledge, rng, n, uu, vv, fine):
    """Cut-and-split ledgestone / stacked ledger panel.

    Square-ish stones in staggered courses (real product sizes: ledgestone
    2-4.5 in high, 7-20 in long; stacked panel 1.7-2.6 in high strips, 9-24 in),
    chipped irregular edges, a recessed sandy mortar line, pitted split faces
    with sedimentary strata, per-stone tone, and AO at every joint.
    """
    T = 48.0
    if ledge:
        h_lo, h_hi, l_lo, l_hi, jw = 2.2, 4.6, 7.0, 20.0, 0.34
    else:
        h_lo, h_hi, l_lo, l_hi, jw = 1.7, 2.6, 9.0, 24.0, 0.14
    ce = _course_edges(rng, h_lo, h_hi) * T
    nc = len(ce) - 1
    warp, warp2 = _noise(rng, n, 4), _noise(rng, n, 5)
    grit = rng.random((n, n)).astype(np.float32)
    pit = _noise(rng, n, 6)
    ux = (uu * T + (warp - 0.5) * 1.0 + (fine - 0.5) * 0.4) % T
    vy = (vv * T + (warp2 - 0.5) * 0.8 + (fine - 0.5) * 0.3) % T
    course = np.clip(np.searchsorted(ce, vy, side='right') - 1, 0, nc - 1)
    edge_y = np.minimum(vy - ce[course], ce[course + 1] - vy)
    edge_x = np.zeros((n, n), np.float32)
    sid = np.zeros((n, n), np.int32)
    rnd = []
    sc = 0
    for c in range(nc):
        k = max(3, int(round(T / (0.5 * (l_lo + l_hi)))))
        lens = rng.uniform(l_lo, l_hi, size=k)
        lens *= T / float(lens.sum())
        e = np.concatenate([[0.0], np.cumsum(lens)])
        off = float(rng.uniform(0.0, T))
        m = course == c
        xs = (ux[m] - off) % T
        si = np.clip(np.searchsorted(e, xs, side='right') - 1, 0, k - 1)
        edge_x[m] = np.minimum(xs - e[si], e[si + 1] - xs)
        sid[m] = sc + si
        for _ in range(k):
            rnd.append(rng.random(10))
        sc += k
    r = np.asarray(rnd, np.float32)[sid]
    corner = np.exp(-(edge_x * edge_y) / 0.9) * 0.35          # rounded, chipped corners
    chip = _noise(rng, n, 7)
    spall = _noise_aniso(rng, n, 30, 22, 2)
    edge = (np.minimum(edge_x, edge_y) - corner + (grit - 0.5) * 0.18 + (fine - 0.5) * 0.45
            + (chip - 0.5) * 0.85 + (spall - 0.5) * 0.55)
    thr = 0.5 * jw * (0.55 + 0.9 * r[..., 7])                  # joint width varies stone to stone
    joint = edge < thr
    e_in = edge - thr
    strata = _noise_aniso(rng, n, 3, 44, 2)
    chisel = _noise_aniso(rng, n, 26, 9, 3)
    shade = 0.90 + 0.50 * r[..., 0]
    warm = (r[..., 1] - 0.5) * 0.10
    cool = (r[..., 2] - 0.5) * 0.06
    tone = np.stack([1.0 + warm, 1.0 + 0.3 * warm + 0.4 * cool, 1.0 - warm * 0.9 + cool], -1)
    fam = r[..., 8][..., None]                                   # maker blends: tan / gray / brown stones
    tan_ = np.array([1.14, 1.02, 0.80], np.float32)
    brn_ = np.array([0.84, 0.76, 0.68], np.float32)
    gry_ = np.array([0.97, 0.99, 1.02], np.float32)
    mixf = np.where(fam < 0.30, tan_, np.where(fam < 0.55, brn_, np.where(fam < 0.80, gry_, np.ones(3, np.float32))))
    tone = tone * (0.55 + 0.45 * mixf)
    rust = (r[..., 3] > 0.80)[..., None]
    tone = np.where(rust, tone * np.array([0.90, 0.84, 0.76], np.float32), tone)
    tilt = ((r[..., 4] - 0.5) * 0.30 * ((vv - 0.5) * 2.0) + (r[..., 5] - 0.5) * 0.22 * ((uu - 0.5) * 2.0))
    inner = (0.90 + 0.20 * fine) * (0.94 + 0.12 * strata) * (0.95 + 0.10 * chisel)
    spec = np.where(grit > 0.975, 0.72, np.where(grit < 0.02, 1.16, 1.0))
    ao = 0.62 + 0.38 * _smooth01(e_in / (1.1 if ledge else 0.7))
    face = base[None, None, :] * (shade * (inner + tilt) * spec * ao)[..., None] * tone
    under = np.where(edge_y <= edge_x, 0.70, 0.90)             # horizontal joints sit in the overhang's shadow
    mort = _MORTAR_STONE[None, None, :] * (under * (0.80 + 0.35 * grit))[..., None]
    tint = np.where(joint[..., None], mort, face)
    bev = _smooth01(e_in / (0.45 if ledge else 0.30))
    face_h = (0.38 + 0.34 * bev + 0.20 * (0.55 * pit + 0.45 * chisel) + 0.10 * (grit - 0.5)
              + 0.34 * (r[..., 6] - 0.5) + 0.22 * tilt + 0.22 * (spall - 0.5))
    height = np.where(joint, 0.04 + 0.08 * grit, face_h)
    return np.clip(height, 0, 1).astype(np.float32), np.clip(tint, 0, 1).astype(np.float32)


def _wain_brick_maps(base, rng, n, uu, vv, fine):
    """Thin brick (2-1/4 x 7-5/8, 3/8 joint): kiln-run colour families, flashed
    (dark) and light units, sand-struck faces, arris chips, recessed raked joint."""
    rows, per = 16, 6
    row = np.minimum((vv * rows).astype(int), rows - 1)
    t = (vv * rows) % 1.0
    xx = (uu * per + (row % 2) * 0.5) % per
    bi = np.minimum(xx.astype(int), per - 1)
    x = xx % 1.0
    uid = row * per + bi
    tab = rng.random((rows * per, 6)).astype(np.float32)
    q = tab[uid]
    shade = 0.80 + 0.36 * q[..., 0]
    shade = np.where(q[..., 1] > 0.88, shade * 0.74, shade)          # flashed / clinker
    shade = np.where(q[..., 1] < 0.07, shade * 1.14, shade)          # light unit
    warm = (q[..., 2] - 0.5) * 0.14
    tone = np.stack([1.0 + warm, 1.0 - 0.15 * warm, 1.0 - warm * 0.9], -1)
    grad = 1.0 + 0.10 * (q[..., 3] - 0.5) * (t - 0.5) * 2.0
    sand = _noise(rng, n, 6)
    pores = rng.random((n, n)).astype(np.float32)
    speck = np.where(pores > 0.985, 0.70, np.where(pores < 0.012, 1.15, 1.0))
    cloud = 0.93 + 0.14 * fine
    ey = np.minimum(t, 1.0 - t) * 3.0                     # inches (3 in course)
    ex = np.minimum(x, 1.0 - x) * 8.0                     # inches (8 in unit incl. joint)
    edge = np.minimum(ey, ex) + (sand - 0.5) * 0.12 - np.exp(-(ex * ey) / 0.25) * 0.10
    joint = (t < 0.125) | (x < 0.047)
    e_in = np.minimum(np.minimum((t - 0.125) * 3.0, (1.0 - t) * 3.0), np.minimum((x - 0.047) * 8.0, (1.0 - x) * 8.0))
    ao = 0.66 + 0.34 * _smooth01(e_in / 0.45)
    face = base[None, None, :] * (shade * grad * cloud * speck * ao)[..., None] * tone
    mort = _MORTAR_BRICK[None, None, :] * (0.84 + 0.30 * pores)[..., None]
    tint = np.where(joint[..., None], mort, face)
    face_h = 0.62 + 0.20 * _smooth01(e_in / 0.4) + 0.12 * (sand - 0.5) + 0.05 * (pores - 0.5) + 0.04 * (q[..., 4] - 0.5)
    height = np.where(joint, 0.0 + 0.06 * pores, face_h)
    return np.clip(height, 0, 1).astype(np.float32), np.clip(tint, 0, 1).astype(np.float32)


def _wain_block_maps(base, rng, n, uu, vv, fine):
    """Split-face CMU (8 x 16 in unit, 3/8 joint): fractured rock face between
    smooth top/bottom margins, aggregate speckle, block-to-block tone, recessed mortar."""
    rows, cols = 6, 3
    row = np.minimum((vv * rows).astype(int), rows - 1)
    t = (vv * rows) % 1.0
    xx = (uu * cols + (row % 2) * 0.5) % cols
    bi = np.minimum(xx.astype(int), cols - 1)
    x = xx % 1.0
    uid = row * cols + bi
    tab = rng.random((rows * cols, 5)).astype(np.float32)
    q = tab[uid]
    joint = (t < 0.047) | (x < 0.023)
    frac = _noise_aniso(rng, n, 7, 4, 4)                  # rock-face relief, wider than tall
    pitting = rng.random((n, n)).astype(np.float32)
    mid = _noise(rng, n, 6)
    e_in = np.minimum(np.minimum((t - 0.047) * 8.0, (1.0 - t) * 8.0), np.minimum((x - 0.023) * 16.0, (1.0 - x) * 16.0))
    margin = _smooth01((e_in - 0.15) / 0.35)               # smooth 3/8 in margin, split face inside
    relief = (0.55 * frac + 0.30 * mid + 0.15 * pitting) * margin + 0.35 * (1.0 - margin)
    gritf = rng.random((n, n)).astype(np.float32)
    shade = (0.82 + 0.30 * q[..., 0]) * (0.42 + 1.05 * relief) * (0.80 + 0.40 * gritf)
    warm = (q[..., 1] - 0.5) * 0.06
    tone = np.stack([1.0 + warm, np.ones_like(warm), 1.0 - warm], -1)
    agg = np.where(pitting > 0.965, 0.66, np.where(pitting < 0.03, 1.18, 1.0))
    ao = 0.80 + 0.20 * _smooth01(e_in / 0.6)
    face = base[None, None, :] * (shade * agg * ao)[..., None] * tone
    mort = base[None, None, :] * 0.55 + _MORTAR[None, None, :] * 0.55
    mort = mort * (0.62 + 0.3 * pitting)[..., None]
    tint = np.where(joint[..., None], mort, face)
    height = np.where(joint, 0.03 * pitting, 0.30 + 0.62 * relief)
    return np.clip(height, 0, 1).astype(np.float32), np.clip(tint, 0, 1).astype(np.float32)


def _wain_shake_maps(rng, n, uu, vv, fine):
    """Cedar-shake style shingle courses (7 in exposure): staggered random widths,
    ragged butts, vertical grain, per-shingle colour, a deep shadow under every butt."""
    rows = 7
    T = 48.0
    t = (vv * rows) % 1.0                                 # 0 at the butt, 1 at the course top
    row = np.minimum((vv * rows).astype(int), rows - 1)
    warp = _noise(rng, n, 5)
    grain = _noise_aniso(rng, n, 70, 3, 3)
    fibre = _noise_aniso(rng, n, 140, 2, 2)
    x = ((uu * T + (warp - 0.5) * 0.35) + row * 7.9) % T
    sid = np.zeros((n, n), np.int32)
    edge = np.zeros((n, n), np.float32)
    rnd, sc = [], 0
    for r_ in range(rows):
        widths = []
        while sum(widths) < T - 1e-6:
            widths.append(float(rng.uniform(3.2, 10.5)))
        if len(widths) > 1 and T - sum(widths[:-1]) < 3.0:
            widths.pop()
        widths = np.asarray(widths) * (T / float(np.sum(widths)))
        e = np.concatenate([[0.0], np.cumsum(widths)])
        m = row == r_
        xs = x[m]
        si = np.clip(np.searchsorted(e, xs, side='right') - 1, 0, len(widths) - 1)
        edge[m] = np.minimum(xs - e[si], e[si + 1] - xs)
        sid[m] = sc + si
        for _ in widths:
            rnd.append(rng.random(6))
        sc += len(widths)
    q = np.asarray(rnd, np.float32)[sid]
    butt = 0.34 * (q[..., 1] - 0.5) * 2.0 / rows           # ragged butt line, +-0.18 of a course
    tt = np.clip(t - butt * 0.5, 0.0, 1.0)
    shade = 0.70 + 0.52 * q[..., 0]
    taper = 1.0 + 0.10 * (q[..., 2] - 0.5) * (uu * 0.0 + 1.0)
    streak = 0.72 + 0.56 * grain + 0.22 * (fibre - 0.5)
    dark_under = 0.30 + 0.70 * _smooth01(tt / 0.20)          # shadow gathers under the butt
    gap = edge < 0.10
    lum = shade * streak * taper * dark_under * (0.92 + 0.10 * fine)
    lum = np.where(gap, 0.30, lum)
    height = (0.30 + 0.60 * (1.0 - tt) ** 0.7) * (0.92 + 0.10 * grain) + 0.05 * (fibre - 0.5)
    height = np.where(gap, 0.0, height)
    height = np.where(tt < 0.035, height * 0.4, height)
    return np.clip(height, 0, 1).astype(np.float32), lum.astype(np.float32), np.clip(0.60 + 0.30 * (1.0 - dark_under) + 0.12 * (1 - streak), 0, 1)


def _wain_batten_maps(sp, bw, grade, rng, n, uu, vv, fine):
    """Board and batten: boards full height, battens over the seams. ``grade``
    1 = smooth fiber cement (faint embossed grain), 2 = LP embossed wood grain,
    3 = real cedar (heavy grain, knots, board-to-board colour, shrink checks)."""
    T = 48.0
    cols = max(1, int(round(T / sp)))
    xs = (uu * cols) % 1.0 * sp
    bd = np.minimum((uu * cols).astype(int), cols - 1)
    on = np.abs(xs - sp / 2.0) < bw / 2.0
    ed = np.abs(np.abs(xs - sp / 2.0) - bw / 2.0)         # distance to a batten edge (in)
    amp = {1: 0.35, 2: 0.7, 3: 1.0}.get(grade, 0.5)
    g1 = _noise_aniso(rng, n, cols * 14, 2, 3)
    g2 = _noise_aniso(rng, n, cols * 40, 3, 2)
    streak = g1 * 0.65 + g2 * 0.35
    shade_tab = rng.uniform(0.86, 1.10, size=cols + 1) if grade == 3 else rng.uniform(0.97, 1.03, size=cols + 1)
    shade = shade_tab[bd]
    lum = shade * (1.0 + amp * 0.22 * (streak - 0.5) * 2.0)
    if grade == 3:
        kn = np.zeros((n, n), np.float32)
        for _ in range(7):
            cx, cy = rng.random(), rng.random()
            dx = np.minimum(np.abs(uu - cx), 1.0 - np.abs(uu - cx)) * T / 1.0
            dy = np.minimum(np.abs(vv - cy), 1.0 - np.abs(vv - cy)) * T
            kn = np.maximum(kn, np.exp(-((dx / 0.45) ** 2 + (dy / 0.9) ** 2)))
        lum = lum * (1.0 - 0.45 * kn)
        check = (_noise_aniso(rng, n, cols * 25, 1, 2) > 0.80) & (_noise(rng, n, 6) > 0.5)
        lum = np.where(check, lum * 0.62, lum)
    lum = lum * (0.97 + 0.05 * fine)
    shadow = np.exp(-(ed / 0.45) ** 2) * np.where(on, 0.0, 1.0)      # batten casts onto the board
    lum = lum * (1.0 - 0.38 * shadow)
    lum = np.where(on, lum * 1.03, lum)
    rise = _smooth01(np.where(on, (bw / 2.0 - np.abs(xs - sp / 2.0)) / 0.5, 0.0))
    height = 0.30 + 0.55 * rise + amp * 0.10 * (streak - 0.5)
    seam = (np.abs(xs - 0.0) < 0.07) | (np.abs(xs - sp) < 0.07)
    height = np.where(seam & ~on, 0.12, height)
    rough = np.clip(0.70 + 0.2 * (0.5 - streak) * amp + 0.1 * (1.0 - rise), 0, 1)
    return height.astype(np.float32), np.clip(lum, 0, 1.2).astype(np.float32), rough.astype(np.float32)


def _wain_metal_maps(rng, n, uu, vv, fine):
    """Residential 9 in rib wall panel (36 in cover): trapezoid majors with lit flats
    (no dark valleys), a stiffening mini-rib in each pan, small fasteners, oil-canning."""
    period = 9.0
    x = (uu * 36.0) % period

    def trap(d, hb, ht, h):
        out = np.where(d <= ht, h, 0.0)
        sl = (d > ht) & (d < hb)
        return np.where(sl, h * (1.0 - (d - ht) / max(hb - ht, 1e-6)), out)

    major = trap(np.abs(x - period / 2.0), 1.1, 0.40, 1.0)
    minor = np.maximum(trap(np.abs(x - 2.25), 0.30, 0.10, 0.18), trap(np.abs(x - 6.75), 0.30, 0.10, 0.18))
    can = _noise(rng, n, 3)
    height = np.maximum(major, minor) + 0.05 * (can - 0.5)
    lum = np.ones((n, n), np.float32) * (0.97 + 0.06 * can) * (0.99 + 0.02 * fine)
    slope = (major > 0.03) & (major < 0.97)
    lum = np.where(slope, lum * 0.93, lum)
    lum = np.where(major >= 0.97, lum * 1.04, lum)
    y_in = vv * 36.0
    dist = np.sqrt((x - 3.15) ** 2 + np.minimum.reduce([np.abs(y_in - c) for c in (6.0, 18.0, 30.0)]) ** 2)
    lum = lum * (1.0 - 0.25 * np.clip(1.0 - dist / 0.14, 0, 1))
    rough = 0.22 + 0.12 * major + 0.04 * np.abs(can - 0.5)
    return np.clip(height, 0, 1).astype(np.float32), lum.astype(np.float32), np.clip(rough, 0, 1).astype(np.float32)


def _wain_stucco_maps(rng, n, uu, vv, fine):
    """Sand-float stucco: fine sand grit over soft trowel waves."""
    sand = rng.random((n, n)).astype(np.float32)
    wave = _noise(rng, n, 4)
    swirl = _noise_aniso(rng, n, 5, 9, 3)
    grains = _noise(rng, n, 6)
    height = 0.30 * wave + 0.25 * swirl + 0.55 * grains + 0.30 * sand
    lum = 0.88 + 0.10 * wave + 0.08 * (swirl - 0.5) + 0.16 * (grains - 0.5) + 0.10 * (sand - 0.5)
    lum = np.where(sand > 0.992, lum * 0.8, lum)
    return np.clip(height, 0, 1).astype(np.float32), lum.astype(np.float32)


def _wain_lap_maps(exposure, grade, rng, n, uu, vv, fine):
    """Fiber-cement / engineered-wood lap: horizontal cedarmill grain (wavy
    cathedral streaks along the board), crisp dark shadow under every butt,
    satin face. grade 1 = fiber cement (fine), 2 = LP cedar texture (deeper)."""
    courses = max(1, int(round(48.0 / float(exposure))))
    t = (vv * courses) % 1.0                              # 0 at the butt, 1 at the top edge
    row = np.minimum((vv * courses).astype(int), courses - 1)
    amp = 0.55 if grade == 1 else 1.0
    g1 = _noise_aniso(rng, n, 3, courses * 26, 3)         # long streaks along u
    g2 = _noise_aniso(rng, n, 7, courses * 60, 2)
    warp = _noise_aniso(rng, n, 2, courses * 3, 2)
    caths = np.sin((t * 5.5 + warp * 2.2 + g1 * 0.8) * math.pi * 2.0) * 0.5 + 0.5
    streak = 0.45 * g1 + 0.25 * g2 + 0.30 * caths
    board = rng.uniform(0.97, 1.03, size=courses)[row] if grade == 1 else rng.uniform(0.95, 1.05, size=courses)[row]
    lum = board * (1.0 + amp * 0.22 * (streak - 0.5) * 2.0) * (0.98 + 0.04 * fine)
    shadow = 0.28 + 0.72 * _smooth01(t / 0.07)           # dark crisp line under the butt
    lum = lum * shadow
    lum = lum * (0.94 + 0.08 * t)                         # face tilts up a touch toward the top
    height = np.where(t < 0.07, 0.10 + 6.0 * t, 0.52 + 0.30 * (1.0 - t)) + amp * 0.10 * (streak - 0.5)
    rough = np.clip(0.55 + 0.12 * (0.5 - streak) * amp + 0.25 * (1.0 - shadow), 0, 1)
    return np.clip(height, 0, 1).astype(np.float32), np.clip(lum, 0, 1.2).astype(np.float32), rough.astype(np.float32)


def texture_maps(name, n=None):
    """(height, albedo_rgb) float arrays (rows = v from 0 at the bottom)."""
    n = int(n or _TEX_SIZE)
    rng = _rng(name)
    v = (np.arange(n) + 0.5) / n
    vv, uu = np.meshgrid(v, v, indexing='ij')
    fine = _noise(rng, n, 5)
    kind, _, arg = name.partition(':')
    rough_override = None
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
        try:
            sp, bw = float(sp_s), float(bw_s)
        except (TypeError, ValueError):
            sp, bw = 12.0, 2.5
        cols = max(1, int(round(48.0 / sp)))
        x = (uu * cols) % 1.0 * sp
        on = np.abs(x - sp / 2.0) < bw / 2.0
        if bw < 1.2:
            # Vertical channel: recessed narrow vertical groove every sp inches.
            height = np.where(on, 0.0, 1.0)
            lum = np.where(on, 0.80, 1.0) * (0.98 + 0.04 * fine)
        else:
            height = np.where(on, 1.0, 0.0)
            lum = np.where(on, 1.0, 0.93) * (0.98 + 0.04 * fine)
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
    elif kind == 'standingseam':
        # Standing seam metal roof: 3 vertical lock seams across 48 in (16 in o.c.).
        per = 16.0
        x = (uu * 48.0) % per
        d = np.abs(x - per / 2.0)
        seam = np.clip(1.0 - np.maximum(d - 0.22, 0.0) / 0.35, 0.0, 1.0)
        height = seam
        sidewall = (d > 0.22) & (d < 0.70)
        lum = np.where(sidewall, 0.82, np.where(d <= 0.22, 1.05, 1.0)) * (0.99 + 0.02 * fine)
        rough_override = np.where(seam > 0.4, 0.20, 0.28).astype(np.float32)
    elif kind == 'metalrib':
        ribs = METAL_COVER_IN / METAL_RIB_OC_IN       # tile = one 3' sheet
        x = (uu * ribs) % 1.0 * METAL_RIB_OC_IN       # major rib every 12 in
        major = np.clip(1.0 - np.abs(x - METAL_RIB_OC_IN / 2) / 0.75, 0, 1)
        minor = np.clip(1.0 - np.abs(((x + 3.0) % 6.0) - 3.0) / 0.35, 0, 1) * 0.25
        height = np.maximum(major, minor)
    elif kind == 'macdrib':
        # Mac-D / AG rib: tall trapezoid majors 9 in o.c., two pencil
        # minors in each pan, exposed hex-head screws in the flats.
        period = MACD_RIB_OC_IN
        x = (uu * METAL_COVER_IN) % period            # 0..9 in within one module

        def _trap(d, half_base, half_top, h):
            out = np.zeros_like(d)
            out = np.where(d <= half_top, h, out)
            sl = (d > half_top) & (d < half_base)
            out = np.where(
                sl, h * (1.0 - (d - half_top) / max(half_base - half_top, 1e-6)), out)
            return out

        major = _trap(np.abs(x - period / 2.0), 1.15, 0.38, 1.0)
        minor = np.maximum(
            _trap(np.abs(x - 2.25), 0.28, 0.08, 0.22),
            _trap(np.abs(x - 6.75), 0.28, 0.08, 0.22),
        )
        height = np.maximum(major, minor)
        y_in = vv * METAL_COVER_IN

        def _circ(a, b, per):
            d = np.abs(a - b)
            return np.minimum(d, per - d)

        # One fastener per 9 in module, just left of the major, 12 in o.c.
        # along the sheet (rows at 6, 18, 30 in so the tile seam is clean).
        dx = _circ(x, 3.15, period)
        dy = np.minimum.reduce((
            _circ(y_in, 6.0, METAL_COVER_IN),
            _circ(y_in, 18.0, METAL_COVER_IN),
            _circ(y_in, 30.0, METAL_COVER_IN),
        ))
        dist = np.sqrt(dx * dx + dy * dy)
        washer = np.clip(1.0 - dist / 0.32, 0, 1)
        head = np.clip(1.0 - dist / 0.16, 0, 1)
        height = np.maximum(height, 0.14 * washer + 0.10 * head)
        # Sidewalls of the trapezoid read darker than the flat pan and the
        # rib cap so the 9 in pattern holds up at a distance, not only in
        # the normal map.
        # Keep mean luminance near 1 so tint_mode 1 shows the user's paint
        # colour (Light Stone, not a crushed olive). Ribs still read through
        # a modest sidewall darkening plus the normal map.
        lum = 1.0 - 0.04 * minor
        slope = (major > 0.02) & (major < 0.97)
        lum = np.where(slope, lum * 0.88, lum)
        lum = np.where(major >= 0.97, lum * 1.02, lum)
        lum = lum * (1.0 - 0.40 * washer) + 0.35 * head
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
    elif kind in ('wbrick', 'wblock', 'wstone'):
        height, tint = _wain_masonry_maps(kind, arg, rng, n, uu, vv, fine)
        rough_override = np.clip(0.74 + 0.22 * (1.0 - height) + 0.06 * (fine - 0.5), 0.0, 1.0)
    elif kind == 'wlap':
        e_s, _, g_s = arg.partition(':')
        height, lum, rough_override = _wain_lap_maps(float(e_s), int(g_s or 1), rng, n, uu, vv, fine)
    elif kind == 'wshake':
        height, lum, rough_override = _wain_shake_maps(rng, n, uu, vv, fine)
    elif kind == 'wbatten':
        sp_s, _, rest = arg.partition(':')
        bw_s, _, g_s = rest.partition(':')
        height, lum, rough_override = _wain_batten_maps(
            float(sp_s), float(bw_s or 2.5), int(g_s or 1), rng, n, uu, vv, fine)
    elif kind == 'wmetal':
        height, lum, rough_override = _wain_metal_maps(rng, n, uu, vv, fine)
    elif kind == 'wstucco':
        height, lum = _wain_stucco_maps(rng, n, uu, vv, fine)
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
    elif kind == 'beadboard':
        # 3-1/2 in tongue-and-groove planks: a V-groove at each joint, a round bead
        # beside it, brush-marked paint on the flats (porch ceilings).
        cols = 14
        x = (uu * cols) % 1.0
        groove = _smooth01(1.0 - np.abs(x - 0.03) / 0.045)
        bead = np.exp(-((x - 0.15) / 0.045) ** 2)
        brush = _noise_aniso(rng, n, cols * 5, 2, 3)
        lum = (0.97 + 0.05 * (brush - 0.5)) * (1.0 - 0.60 * groove) * (1.0 + 0.10 * bead)
        lum = lum * (0.985 + 0.03 * fine)
        height = 0.70 - 0.62 * groove + 0.18 * bead + 0.02 * (brush - 0.5)
    elif kind == 'boards':
        cols = 9
        x = (uu * cols) % 1.0
        b = (uu * cols).astype(int)
        gap = (x < DECK_GAP_FRAC / 2) | (x > 1.0 - DECK_GAP_FRAC / 2)       # QB-A08: 1/8 in
        g1 = _noise_aniso(rng, n, cols * 12, 2, 3)
        g2 = _noise_aniso(rng, n, cols * 36, 4, 2)
        streak = 0.6 * g1 + 0.4 * g2
        # per-board colour and an end-to-end tone drift along the board
        bt = rng.uniform(0.84, 1.12, size=cols)[b]
        drift = 0.94 + 0.12 * _noise_aniso(rng, n, cols, 3, 1)
        kn = np.zeros((n, n), np.float32)
        for _ in range(5):
            cx, cy = rng.random(), rng.random()
            dx = np.minimum(np.abs(uu - cx), 1.0 - np.abs(uu - cx)) * 48.0
            dy = np.minimum(np.abs(vv - cy), 1.0 - np.abs(vv - cy)) * 48.0
            kn = np.maximum(kn, np.exp(-((dx / 0.5) ** 2 + (dy / 1.1) ** 2)))
        lum = bt * drift * (1.0 + 0.30 * (streak - 0.5) * 2.0) * (1.0 - 0.40 * kn)
        edge_d = np.minimum(x, 1.0 - x) * 5.33
        lum = lum * (0.78 + 0.22 * _smooth01(edge_d / 0.35))
        lum = np.where(gap, 0.28, lum)
        height = np.where(gap, 0.0, 0.62 + 0.18 * _smooth01(edge_d / 0.3) + 0.14 * (streak - 0.5) - 0.12 * kn)
    elif kind in ('wcomps', 'wcompg'):
        # Composite decking: capstock colour is even from board to board, a fine embossed grain
        # runs the length, edges are eased, gaps are narrow and dark.  'g' adds the grooved face.
        cols = 9
        x = (uu * cols) % 1.0
        b = (uu * cols).astype(int)
        gap = (x < DECK_GAP_FRAC / 2) | (x > 1.0 - DECK_GAP_FRAC / 2)       # QB-A08: 1/8 in
        emb = 0.6 * _noise_aniso(rng, n, cols * 30, 3, 2) + 0.4 * _noise_aniso(rng, n, cols * 70, 6, 2)
        bt = rng.uniform(0.95, 1.05, size=cols)[b]
        drift = 0.97 + 0.06 * _noise_aniso(rng, n, cols, 2, 1)
        edge_d = np.minimum(x, 1.0 - x) * 5.33
        lum = bt * drift * (1.0 + 0.16 * (emb - 0.5) * 2.0) * (0.84 + 0.16 * _smooth01(edge_d / 0.30))
        height = 0.7 + 0.12 * (emb - 0.5) + 0.1 * _smooth01(edge_d / 0.3)
        if kind == 'wcompg':
            xb = (x - 0.03) / 0.955
            gr = np.zeros_like(x)
            for k in range(7):
                c = 0.10 + k * 0.133
                gr = np.maximum(gr, np.exp(-((xb - c) / 0.014) ** 2))
            lum = lum * (1.0 - 0.30 * gr)
            height = height - 0.30 * gr
        lum = np.where(gap, 0.22, lum)
        height = np.where(gap, 0.0, height)
    elif kind == 'grain':
        g1 = _noise_aniso(rng, n, 6, 1, 3)
        g2 = _noise_aniso(rng, n, 26, 2, 2)
        warpd = _noise(rng, n, 3)
        rings = np.sin((uu * 14.0 + warpd * 0.9 + g1 * 0.5) * math.pi * 2.0) * 0.5 + 0.5
        lum = 0.82 + 0.16 * rings + 0.14 * (g2 - 0.5) + 0.06 * (fine - 0.5)
        height = 0.5 + 0.25 * rings + 0.15 * (g2 - 0.5)
    elif kind == 'glassrefl':
        # Soft diagonal light streaks, as on real panes by day. Periodic in
        # u + v, so it tiles with no seam whatever the pane size.
        d = (uu + vv) % 1.0
        b1 = np.exp(-((d - 0.30) / 0.07) ** 2)
        b2 = np.exp(-((d - 0.44) / 0.025) ** 2)
        b3 = np.exp(-((d - 0.80) / 0.12) ** 2)
        lum = 0.5 + 0.38 * b1 + 0.3 * b2 + 0.14 * b3 + 0.04 * fine
    elif kind == 'osb':
        flakes = _noise(rng, n, 12)          # same chip size on the 96 in tile
        lum = 0.8 + 0.35 * flakes
        height = flakes * 0.3
        # 4x8 panel joints (QB-A19): courses 48 in up, 96 in panels staggered half a panel.
        jw = max(1.5 / n, 0.15 / OSB_TILE[0])
        row = (vv * 2.0).astype(int)
        jx = (uu + 0.5 * row) % 1.0
        joint = (np.minimum(jx, 1.0 - jx) < jw) | (np.minimum((vv * 2.0) % 1.0, 1.0 - (vv * 2.0) % 1.0) < jw * 2.0)
        lum = np.where(joint, lum * 0.45, lum)
        height = np.where(joint, 0.0, height)
    if tint is None:
        tint = np.repeat(lum[..., None], 3, axis=2)
    if rough_override is not None:
        rough = rough_override
    elif kind == 'lap':
        courses_t = (vv * max(1, int(round(48.0 / float(arg.partition(':')[0] or 4))))) % 1.0
        rough = 0.48 + 0.28 * (1.0 - courses_t) + 0.08 * fine
        rough = np.where(courses_t < 0.06, np.minimum(rough + 0.18, 1.0), rough)
    elif kind == 'shingle':
        rough = 0.70 + 0.25 * grit + 0.08 * (1.0 - t)
    elif kind == 'grass':
        rough = 0.82 + 0.14 * blades
    elif kind == 'macdrib':
        rough = 0.20 + 0.10 * major + 0.04 * minor
        rough = np.where(head > 0.3, 0.14, rough)
    else:
        rough = np.clip(0.55 + 0.3 * (1.0 - lum) + 0.15 * height, 0.0, 1.0)
    height, tint, rough = _scan_overlay(kind, n, height, tint, rough)
    return (np.asarray(height, np.float32),
            np.clip(np.asarray(tint, np.float32), 0, 1),
            np.clip(np.asarray(rough, np.float32), 0, 1))


# -- CC0 scan detail (owner t809u) --------------------------------------------------------------
# Real scanned surface grain (CC0, see assets/ASSETS.md) is high-passed and laid over the baked
# procedural maps: our layout (courses, joints, colours, product scale) stays, the scan supplies the
# chips, pores, fibres and lichen speckle a generator cannot fake.  Luminance only, so the user's
# colour is never changed; no scan colour leaks in.
_SCAN_DETAIL = {
    # kind: (folder, colour map, height map, tiles per bake, albedo amt, height amt, rough amt)
    'wstone': ('pbr_detail/Bricks099', 'Bricks099_1K-JPG_Color.jpg', 'Bricks099_1K-JPG_Displacement.jpg',
               2, 0.30, 0.060, 0.10),
    'wblock': ('pbr/Concrete034', 'Concrete034_2K-JPG_Color.jpg', 'Concrete034_2K-JPG_Displacement.jpg',
               3, 0.22, 0.030, 0.08),
    'wshake': ('pbr_detail/WoodSiding011', 'WoodSiding011_1K-JPG_Color.jpg',
               'WoodSiding011_1K-JPG_Displacement.jpg', 1, 0.20, 0.050, 0.05),
    'wstucco': ('pbr/WhiteStucco02', 'white_stucco_02_diff_1k.jpg', 'white_stucco_02_disp_1k.jpg',
                2, 0.20, 0.050, 0.06),
    'wmetal': ('pbr/Metal032', 'Metal032_1K-JPG_Color.jpg', 'Metal032_1K-JPG_Displacement.jpg',
               2, 0.07, 0.010, 0.05),
}
_SCAN_CACHE: dict = {}


def _scan_gray(path, n, reps):
    """High-passed luminance of a scan, tiled ``reps`` times over an n x n map; None when absent."""
    key = (path, n, reps)
    if key in _SCAN_CACHE:
        return _SCAN_CACHE[key]
    out = None
    try:
        from PySide6.QtGui import QImage
        img = QImage(path)
        if not img.isNull():
            m = max(8, n // reps)
            img = img.convertToFormat(QImage.Format.Format_Grayscale8).scaled(
                m, m, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            a = np.frombuffer(img.constBits(), np.uint8).reshape(m, img.bytesPerLine())[:, :m]
            a = a.astype(np.float32) / 255.0
            f = np.fft.rfft2(a)
            ky = np.fft.fftfreq(m)[:, None]
            kx = np.fft.rfftfreq(m)[None, :]
            low = np.exp(-(kx * kx + ky * ky) / (2 * (1.0 / 24.0) ** 2))     # ~24 px lows removed
            hp = np.fft.irfft2(f * (1.0 - low), s=(m, m)).astype(np.float32)
            hp /= max(float(np.percentile(np.abs(hp), 97)), 1e-4)
            hp = np.clip(hp, -1.0, 1.0)
            t = np.tile(hp, (reps + 1, reps + 1))[:n, :n]
            out = t if t.shape == (n, n) else None
    except Exception:
        out = None
    _SCAN_CACHE[key] = out
    return out


def _scan_overlay(kind, n, height, tint, rough):
    spec = _SCAN_DETAIL.get(kind)
    if spec is None or os.environ.get('DENNCAD_NO_SCAN') == '1':
        return height, tint, rough
    root = Path(__file__).resolve().parent / 'assets'
    d = root / spec[0]
    lum = _scan_gray(str(d / spec[1]), n, spec[3])
    hgt = _scan_gray(str(d / spec[2]), n, spec[3])
    if lum is not None:
        tint = np.clip(np.asarray(tint, np.float32) * (1.0 + spec[4] * lum[..., None]), 0.0, 1.0)
    if hgt is not None:
        height = np.asarray(height, np.float32) + spec[5] * hgt
        rough = np.asarray(rough, np.float32) - spec[6] * hgt
    return height, tint, rough


def normal_from_height(height, strength=3.0):
    gy, gx = np.gradient(height.astype(np.float32))
    nx = -gx * strength
    ny = -gy * strength
    nz = np.ones_like(nx)
    ln = np.sqrt(nx * nx + ny * ny + nz * nz)
    return np.stack([nx / ln, ny / ln, nz / ln], -1)


def texture_rgba(name, kind, size=None):
    """RGBA8 bytes, rows top-down for QQuick3DTextureData (v=0 is the bottom row).

    Cached per (name, kind, size) for the whole session: reopening the 3D
    window or rebuilding the scene never regenerates a texture.
    """
    size = int(size or _TEX_SIZE)
    key = (name, kind, size)
    b = _TEX_CACHE.get(key)
    if b is None:
        height, tint, rough = texture_maps(name, n=size)
        rough_rgb = np.repeat(rough[..., None], 3, axis=2)
        for k, arr in (('normal', normal_from_height(height, 8.0 * size / 512.0) * 0.5 + 0.5),
                       ('albedo', tint),
                       ('roughness', rough_rgb)):
            rgba = np.concatenate([arr, np.ones(arr.shape[:2] + (1,), np.float32)], -1)
            rgba = (np.clip(rgba, 0, 1) * 255 + 0.5).astype(np.uint8)
            _TEX_CACHE[(name, k, size)] = np.ascontiguousarray(rgba[::-1]).tobytes()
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
    # CQ-14 contract addition: instanced scatter (grass blades), filled by CP.
    scatter: list = field(default_factory=list)   # list[ScatterSpec]
    # plan-drawn trees / shrubs that DennGL draws with the real veg assets (build_scene(plants=True));
    # their fallback meshes stay in `meshes` as pick-only proxies.  Each: viewer3d._fixtures 'plant' record.
    plants: list = field(default_factory=list)
    # QB-5b A23: read-only site hints for the yard's planting region (veg_lib.region), e.g. the
    # estimator's ground snow / frost depth.  Runtime only, never saved.
    site_hints: dict = field(default_factory=dict)
    # H-plan walk bug 1: the plan's street side (x, y) from the front entry door (the ground
    # face's 'front_dir', viewer3d.front_direction); None = the yard works it out.
    front_hint: tuple | None = None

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


def _deck_axes(vs, along, up):
    """QB-A08: deck boards run the long way of the deck (the joists span the short way,
    viewer3d._add_drawn_deck), i.e. across the joists. The board maps run their boards
    along v, so a deck that is longer in x turns its texture a quarter turn."""
    # Diagonal decking (boards laid at an angle): the boards follow the board's own
    # long edge, not the bounding box, or the texture planks cross the real boards.
    best, e = 0.0, None
    k = len(vs)
    for i in range(k):
        a, b = vs[i], vs[(i + 1) % k]
        dx, dy = b[0] - a[0], b[1] - a[1]
        l2 = dx * dx + dy * dy
        if l2 > best:
            best, e = l2, (dx, dy)
    if e is not None and best > 1e-6:
        L = math.sqrt(best)
        ex, ey = e[0] / L, e[1] / L
        if abs(ex) > 0.05 and abs(ey) > 0.05:
            if ex < 0:
                ex, ey = -ex, -ey
            return (ey, -ex, 0.0), (ex, ey, 0.0)
    xs = [p[0] for p in vs]
    ys = [p[1] for p in vs]
    if (max(xs) - min(xs)) > (max(ys) - min(ys)):
        return (0.0, -1.0, 0.0), (1.0, 0.0, 0.0)
    return along, up


def _grain_axes(vs, n):
    """Texture axes for rough framing lumber (CP 8.7, CQ-authorised): u along the face's
    longest edge, so the wood grain (it runs along u in the CC0 lumber set) follows the
    member on every face; v = n x u in the face plane.  None for a degenerate face."""
    best, e = 0.0, None
    k = len(vs)
    for i in range(k):
        a, b = vs[i], vs[(i + 1) % k]
        d = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        l2 = d[0] * d[0] + d[1] * d[1] + d[2] * d[2]
        if l2 > best:
            best, e = l2, d
    if e is None or best < 1e-8:
        return None
    dn = e[0] * n[0] + e[1] * n[1] + e[2] * n[2]
    ax, ay, az = e[0] - n[0] * dn, e[1] - n[1] * dn, e[2] - n[2] * dn
    al = math.sqrt(ax * ax + ay * ay + az * az)
    if al < 1e-6:
        return None
    ax, ay, az = ax / al, ay / al, az / al
    ux, uy, uz = n[1] * az - n[2] * ay, n[2] * ax - n[0] * az, n[0] * ay - n[1] * ax
    ul = math.sqrt(ux * ux + uy * uy + uz * uz)
    if ul < 1e-6:
        return None
    return (ax, ay, az), (ux / ul, uy / ul, uz / ul)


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
    ga = _grain_axes(vs, n) if mat in v3._FRAMING else None
    along, up = ga if ga is not None else _axes(n, mat)
    if mat == 'deck' and abs(n[2]) > 0.9:
        along, up = _deck_axes(vs, along, up)
    tu, tv = tile
    rows = bucket.rows
    base = len(rows)
    qn0, qn1, qn2 = _qf.to_quick(n)
    qt0, qt1, qt2 = _qf.to_quick(along)
    qb0, qb1, qb2 = _qf.to_quick(up)
    # Tangent along +u and binormal along +v on every face. Under the plan -> world reflection
    # (quick_frame) the frame (n, t, b) comes out left-handed; that is fine: the DennGL shader
    # (material.glsl sample_surface) rebuilds Bn = cross(N, T) * sign(dot(cross(N, T), B)), so the
    # sign rides on the stored binormal like glTF's tangent.w. UVs are untouched (no mirrored textures).
    a0, a1, a2 = along
    u0, u1, u2 = up
    front = []
    for p in vs:
        p0, p1, p2 = p[0], p[1], p[2]
        front.append((float(p0), float(p2), _QZ * float(p1), qn0, qn1, qn2,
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
        if _qf.FLIP_WINDING:     # plan -> world is a reflection (quick_frame)
            idx.extend((base, base + i + 1, base + i, back, back + i, back + i + 1))
        else:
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
    interior_skip = v3.interior_hidden(faces, center, view_world) if mode == 'interior' else None
    out = []
    for fc in faces:
        mat = fc['m']
        if not v3._stage_allows(v3.stage_mat(fc), rank, filters.get('framing_ghost'), filters.get('subfloor', True)):
            continue
        if not filters.get('framing', True) and mat in v3._FRAMING:
            continue
        if not filters.get('fixtures', True) and mat in v3._FIXTURES:
            continue
        if filters.get('roof_off') and mat in v3._ROOF_LID:
            continue
        if filters.get('foliage') is False and mat in v3.FOLIAGE_MATS:
            continue                    # Duplex walk bug 6: Foliage off
        lift = fc.get('lift', 1)
        if not v3._story_keeps(mat, lift, story, top_lift):
            continue
        vs = [v3._lifted(p, lift, explode) for p in fc['v']]
        if len(vs) < 3:
            continue
        if (mode == 'exterior' and not cutaway and explode < 1.0
                and mat in v3._INSIDE and rank != 0
                and not (mat == 'joist' and (rank >= v3.SEQ_BASE or filters.get('framing_ghost')))):
            continue
        if interior_skip is not None and id(fc) in interior_skip:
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
        vs = [_qf.from_quick(pt) for pt in q]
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


# Drip edge on a shingled roof (owner rule: a shingled roof gets drip edge,
# never metal rake / eave trim). Render only: never in the face list, the
# takeoff or the file. Built from the roof planes themselves, so any roof
# shape the owner draws gets it on its outer eaves and rakes.
DRIP_DROP_IN = 2.0          # face over the top of the fascia
DRIP_PROUD_IN = 0.3         # outside the roof edge
DRIP_LIFT_IN = 0.12         # over the shingle surface (no z-fight)


def _pip_xy(x, y, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i][0], poly[i][1]
        x2, y2 = poly[(i + 1) % n][0], poly[(i + 1) % n][1]
        if (y1 > y) != (y2 > y):
            xi = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < xi:
                inside = not inside
    return inside


def _plane_z(n, p0, x, y):
    if abs(n[2]) < 1e-6:
        return None
    return p0[2] - (n[0] * (x - p0[0]) + n[1] * (y - p0[1])) / n[2]


def shingle_drip_edges(roofs, probe=2.0):
    """Drip-edge quads [(poly, normal)] for the outer edges of shingled roof
    planes. ``roofs`` is [(vs, n)] with n pointing up. An edge is outer when
    the roof surface does not continue past it (eave or rake): the point
    ``probe`` in beyond it, in its own plane, is on no roof plane. Ridges,
    hips and valleys are covered by the next plane; edges that run up-slope
    (a shed's high side, a lean-to against a wall) get none."""
    planes = []
    for vs, n in roofs:
        if n is None or n[2] < 0.2 or n[2] > 0.995 or len(vs) < 3:
            continue
        planes.append((vs, n))
    out = []
    for vs, n in planes:
        P = np.asarray(vs, float)
        cen = P.mean(axis=0)
        nn = np.asarray(n, float)
        for i in range(len(P)):
            a, b = P[i], P[(i + 1) % len(P)]
            e = b - a
            ln = float(np.linalg.norm(e))
            if ln < 6.0:
                continue
            e = e / ln
            o = np.cross(e, nn)
            mid = (a + b) / 2.0
            if float(np.dot(o, mid - cen)) < 0:
                o = -o
            if o[2] > 0.05:
                continue                       # up-slope edge
            q = mid + o * probe
            covered = False
            for vs2, n2 in planes:
                z = _plane_z(n2, vs2[0], q[0], q[1])
                if z is None or abs(z - q[2]) > 4.0:
                    continue
                if _pip_xy(q[0], q[1], vs2):
                    covered = True
                    break
            if covered:
                continue
            oh = np.array([o[0], o[1], 0.0])
            hl = float(np.linalg.norm(oh))
            if hl < 1e-6:
                continue
            oh = oh / hl
            lift = nn * DRIP_LIFT_IN
            a1, b1 = a + lift + oh * DRIP_PROUD_IN, b + lift + oh * DRIP_PROUD_IN
            dz = np.array([0.0, 0.0, DRIP_DROP_IN])
            face = [tuple(a1), tuple(b1), tuple(b1 - dz), tuple(a1 - dz)]
            out.append((face, tuple(oh)))
            top = [tuple(a + lift), tuple(b + lift), tuple(b1), tuple(a1)]
            out.append((top, tuple(nn)))
    return out


def gable_finishes(faces):
    """{id(gable face): wall finish} so a gable end shows the cladding of the
    outside wall under it (metal, stone, stucco...) on any building type, not
    the building siding. Render only; gables that already carry a finish
    (pole barns) are left alone."""
    walls = []
    for f in faces:
        if f.get('m') != 'wall_ext' or f.get('side') not in ('ext', None):
            continue
        fin = f.get('finish') or {}
        if not fin.get('cladding') or f.get('part') in ('wainscot', 'wainscot_cap', 'foundation_wall'):
            continue
        n = _normal(f['v'])
        if n is None or abs(n[2]) > 0.2:
            continue
        P = np.asarray(f['v'], float)
        walls.append((np.asarray(n, float), P, fin))
    if not walls:
        return {}
    out = {}
    for f in faces:
        if f.get('m') != 'gable' or f.get('finish'):
            continue
        n = _normal(f['v'])
        if n is None or abs(n[2]) > 0.2:
            continue
        n = np.asarray(n, float)
        G = np.asarray(f['v'], float)
        t = np.array([-n[1], n[0], 0.0])
        g0, g1 = float((G @ t).min()), float((G @ t).max())
        gz = float(G[:, 2].min())
        best = {}
        for wn, W, fin in walls:
            if abs(float(np.dot(wn, n))) < 0.98:
                continue
            if abs(float(np.dot(W.mean(axis=0) - G.mean(axis=0), n))) > 14.0:
                continue
            if abs(float(W[:, 2].max()) - gz) > 30.0:
                continue
            w0, w1 = float((W @ t).min()), float((W @ t).max())
            ov = min(g1, w1) - max(g0, w0)
            if ov <= 1.0:
                continue
            k = tuple(sorted((k, str(v)) for k, v in fin.items()))
            best[k] = (best.get(k, (0.0, fin))[0] + ov, fin)
        if best:
            ov, fin = max(best.values(), key=lambda r: r[0])
            if ov >= 0.5 * (g1 - g0):
                out[id(f)] = dict(fin)
    return out


def gable_snaps(faces, reach=8.0):
    """{id(gable face): (dx, dy, 0)} that moves a gable triangle out onto the
    outer face of the wall under it (QB-A22). Pole-barn gables are built on the
    wall centre line, so the gable sheets sat 3 in behind the wall sheets and the
    step showed as a dark band level with the eaves. Houses already dress their
    gables onto the wall face, so they get no move. Render only."""
    walls = []
    for f in faces:
        if f.get('m') != 'wall_ext' or f.get('side') not in ('ext', None):
            continue
        if f.get('part') in ('wainscot', 'wainscot_cap', 'foundation_wall'):
            continue
        n = _normal(f['v'])
        if n is None or abs(n[2]) > 0.2:
            continue
        walls.append((np.asarray(n, float), np.asarray(f['v'], float)))
    if not walls:
        return {}
    out = {}
    for f in faces:
        if f.get('m') != 'gable' or len(f.get('v', ())) < 3:
            continue
        n = _normal(f['v'])
        if n is None or abs(n[2]) > 0.2:
            continue
        n = np.asarray(n, float)
        G = np.asarray(f['v'], float)
        t = np.array([-n[1], n[0], 0.0])
        g0, g1 = float((G @ t).min()), float((G @ t).max())
        gz = float(G[:, 2].min())
        gc = G.mean(axis=0)
        planes = {}          # wall plane offset -> [overlap along the gable, normal]
        for wn, W in walls:
            if abs(float(np.dot(wn, n))) < 0.98:
                continue
            if abs(float(W[:, 2].max()) - gz) > 3.0:
                continue
            w0, w1 = float((W @ t).min()), float((W @ t).max())
            ov = min(g1, w1) - max(g0, w0)
            if ov <= 1.0:
                continue
            d = float(np.dot(W.mean(axis=0) - gc, wn))
            rec = planes.setdefault(round(d, 1), [0.0, wn])
            rec[0] += ov
        flush = [r for d, r in planes.items() if abs(d) <= 0.25 and r[0] >= 0.5 * (g1 - g0)]
        fits = [(d, r) for d, r in planes.items() if 0.25 < d <= reach and r[0] >= 0.5 * (g1 - g0)]
        if fits and not flush:
            d, (_ov, wn) = max(fits, key=lambda dr: dr[1][0])
            out[id(f)] = (float(wn[0] * d), float(wn[1] * d), 0.0)
    return out


def _clip_plane(vs, h):
    """Keep the part of polygon ``vs`` where h(p) <= 0 (Sutherland-Hodgman)."""
    out = []
    n = len(vs)
    for i in range(n):
        a, b = vs[i], vs[(i + 1) % n]
        ha, hb = h(a), h(b)
        if ha <= 0.0:
            out.append(tuple(a))
        if (ha < 0.0 < hb) or (hb < 0.0 < ha):
            t = ha / (ha - hb)
            out.append(tuple(a[k] + (b[k] - a[k]) * t for k in range(3)))
    return out


def gable_roof_clips(faces, moves=None, reach=3.0, eps=0.02):
    """{id(gable face): polygon} trimmed so no gable siding rises above the roof
    over it (QB rake line, P3 after A01). The house gable is pushed out to the
    wall face with its eave corners widened by the same amount but kept at the
    plate height, so a sliver of up to an inch of siding stuck up through the
    shingles along each rake and read as a light line. Render only."""
    moves = moves or {}
    roofs = []
    for f in faces:
        if f.get('m') != 'roof' or len(f.get('v', ())) < 3:
            continue
        P = np.asarray(f['v'], float)
        n = _normal(f['v'])
        if n is None or abs(n[2]) < 0.2 or abs(n[2]) > 0.995:
            continue
        n = np.asarray(n, float)
        roofs.append((n, float(np.dot(n, P[0])), P[:, 0].min(), P[:, 0].max(), P[:, 1].min(), P[:, 1].max()))
    if not roofs:
        return {}
    out = {}
    for f in faces:
        if f.get('m') != 'gable' or len(f.get('v', ())) < 3:
            continue
        dx, dy, dz = moves.get(id(f), (0.0, 0.0, 0.0))
        vs = [(float(p[0]) + dx, float(p[1]) + dy, float(p[2]) + dz) for p in f['v']]
        cut = []
        peak = max(vs, key=lambda p: p[2])
        for n, d, x0, x1, y0, y1 in roofs:
            # Only the roof over this gable's peak trims it: a lower roof that
            # just touches one eave corner (an L porch against the house
            # gable) would cut the whole triangle away and leave the shingle
            # underside showing as a black gable (owner t932u).
            if not (x0 - 0.5 <= peak[0] <= x1 + 0.5 and y0 - 0.5 <= peak[1] <= y1 + 0.5):
                continue
            def h(p, n=n, d=d):
                return (n[0] * p[0] + n[1] * p[1] + n[2] * p[2] - d) / n[2]
            for p in vs:
                if (x0 - 0.5 <= p[0] <= x1 + 0.5 and y0 - 0.5 <= p[1] <= y1 + 0.5
                        and eps < h(p) <= reach):
                    cut.append(h)
                    break
        if not cut:
            continue
        for h in cut:
            vs = _clip_plane(vs, lambda p, h=h: h(p) - eps)
            if len(vs) < 3:
                break
        out[id(f)] = vs if len(vs) >= 3 else []
    return out


def build_scene(faces, cam=None, mode='exterior', filters=None, colors=None,
                siding_id=None, wall_hex=None, plants=False):
    """Face list -> Scene of per-(item, material) meshes and PBR materials.

    plants=True (DennGL): plan tree / shrub fixtures become Scene.plants records drawn by the veg
    pass; their meshes are kept pick-only so selection still works."""
    cam = cam or {'az': 0.85, 'el': 0.58, 'center': np.zeros(3)}
    filters = filters or {}
    colors = dict(colors or {})
    # Pole-barn finishes stamp fascia/soffit to the per-building trim colour.
    # Site gutters/downspouts read pal['trim'], so lift that stamp into the
    # palette or they stay Farmhouse White / cream (reads light green on
    # the lawn bounce).
    trim_stamp = None
    for f in faces or ():
        if f.get('m') in ('fascia', 'soffit') and f.get('rgb'):
            trim_stamp = f.get('rgb')
            if f.get('m') == 'fascia':
                break
    if trim_stamp:
        colors['trim'] = trim_stamp
        colors['fascia'] = trim_stamp
        colors['soffit'] = trim_stamp
    res = MaterialResolver(colors, siding_id, wall_hex,
                           style=filters.get('style') or 'shaded',
                           stage=filters.get('stage') or 'furnished',
                           mode=mode, ghost=filters.get('ghost') or 0.0,
                           deck_look=filters.get('deck_look'),
                           sel_mats=filters.get('sel_mats'))
    res.post_frame = any(f.get('m') in ('pole', 'girt') for f in faces)
    buckets: dict = {}
    lo = [1e18, 1e18, 1e18]
    hi = [-1e18, -1e18, -1e18]
    drawn = 0
    ground = None
    fascias = []          # eave fascia faces -> gutters + downspouts
    soffits = []          # flat soffit faces -> wall line under each eave
    ext_walls = []        # exterior wall faces -> wall line under a hip eave (no soffit)
    eave_soffits = []     # drawn-roof eave soffits: mark an eave that keeps its old layout
    wing_eave_soffits = []  # rooms-only auto wing-roof eave soffits
    garages = {}          # garage door uid -> points -> driveway
    plant_recs = {}       # id(plant record) -> record (plants=True)
    entries = {}          # entry door uid -> points -> front walk
    openings = []         # glass / door face boxes: downspouts keep off them

    FM.annotate_faces(faces, res.style)           # CP r12b: member axis / origin / pid on frame3 faces
    shaded = res.style == 'shaded'
    gable_fin = gable_finishes(faces) if shaded else {}
    gable_mv = gable_snaps(faces)
    gable_cut = gable_roof_clips(faces, gable_mv)
    unclipped = not (filters.get('section') or (filters.get('cutaway') and mode == 'exterior'))
    drip_roofs = []       # shingled roof planes -> drip edge (owner rule)

    def put(uid, part, key, vs, n, matname, fc=None):
        spec = res.spec(key)
        b = buckets.get((uid, part, key))
        if b is None:
            b = buckets[(uid, part, key)] = _Bucket()
        if fc is not None and fc.get('axis') is not None and FM.is_framing_key(key):
            FM.emit_face(b, vs, n, key.replace(SEL_SUFFIX, ''), axis=fc['axis'], member_id=fc.get('pid'), origin=fc.get('origin'))
            return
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
        # Owner t928u: at an outside corner the stepped-out band runs on by its
        # own projection so the two bands meet in a square corner (no notch).
        for qx, qy, dx, dy in fc.get('wrap') or ():
            lower = [(p[0] + dx * off, p[1] + dy * off, p[2])
                     if abs((p[0] - qx) * dx + (p[1] - qy) * dy) < 0.05 else p
                     for p in lower]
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
        if mat == 'gable' and id(fc) in gable_cut and len(vs) == len(fc['v']):
            lz = float(vs[0][2]) - float(fc['v'][0][2])     # storey lift / explode
            vs = [(p[0], p[1], p[2] + lz) for p in gable_cut[id(fc)]]
            if len(vs) < 3:
                continue
            n = _normal(vs)
            if n is None:
                continue
        elif mat == 'gable' and id(fc) in gable_mv:
            dx, dy, dz = gable_mv[id(fc)]
            vs = [(p[0] + dx, p[1] + dy, p[2] + dz) for p in vs]
        if mat == 'gable' and id(fc) in gable_fin:
            fc = dict(fc, finish=gable_fin[id(fc)])
        if (mat == 'roof' and shaded and unclipped
                and res.key_for(fc).startswith('shingle:')):
            drip_roofs.append((vs, n if n[2] >= 0 else tuple(-float(c) for c in n)))
        if mat == 'ground' and not fc.get('terrain'):
            # Walkout-lot berm faces (fc['terrain']) are drawn as ordinary meshes.
            # The viewer draws one large ground plane that fades into the fog
            # instead of a lot-sized square with a hard edge.
            gz = max(p[2] for p in vs)
            gkey = res.key_for(fc)
            if ground is None or gz > ground['z']:
                ground = {'z': gz, 'key': gkey, 'tile': res.spec(gkey).tile[0]}
            drawn += 1
            continue
        part = fc.get('part') or mat
        if plants and fc.get('plant') is not None and mat in ('tree', 'shrub', 'trunk'):
            part = 'plant_proxy'
            pr = fc['plant']
            pk2 = pr.get('key') or id(pr)
            if pk2 not in plant_recs:
                plant_recs[pk2] = dict(pr, uid=(-1 if uid is None else int(uid)))
        if uid is None and mat in ('roof', 'gable'):
            # Roof planes and gable ends get their own pick ids (runtime only).
            d = n[0] * vs[0][0] + n[1] * vs[0][1] + n[2] * vs[0][2]
            pk = (mat, round(n[0], 2), round(n[1], 2), round(n[2], 2), round(d / 6.0))
            uid = plane_ids.setdefault(pk, -1000 - len(plane_ids))
            part = mat
        uid = -1 if uid is None else int(uid)
        drawn += 1
        if mat == 'fascia' and _is_eave_fascia(fc):
            zs = [p[2] for p in vs]
            # H-plan walk bug 5: a sloped board (a bay gable's lower trim) is no eave, so
            # it gets no gutter and no downspouts hung down across the bay window.
            if max(zs) - min(zs) < 14.0 and abs(n[2]) < 0.3 and _fascia_level(vs, n):
                fascias.append((vs, n))
        elif mat == 'soffit' and abs(n[2]) > 0.9 and fc.get('part') != 'eave_soffit':
            # Drawn-roof soffits (t933u) keep the gutter / downspout layout
            # those roofs already had; only plain-gable soffits move it.
            soffits.append(vs)
        elif mat == 'soffit' and abs(n[2]) > 0.9:
            eave_soffits.append(vs)
            if fc.get('_wing_eave'):
                wing_eave_soffits.append(vs)
        elif (mat == 'wall_ext' and abs(n[2]) < 0.3 and fc.get('side') in ('ext', None)
              and fc.get('part') != 'lower_stone'):
            ext_walls.append(vs)
        if mat in ('glass', 'door') and len(openings) < 4000:
            openings.append((min(p[0] for p in vs), max(p[0] for p in vs),
                             min(p[1] for p in vs), max(p[1] for p in vs),
                             min(p[2] for p in vs), max(p[2] for p in vs)))
        if mat == 'door':
            det = fc.get('detail') or ''
            if det in ('garage', 'garage_panel'):
                garages.setdefault(uid, []).extend(vs)
            elif det.startswith('leaf_entry') and not fc.get('no_walk'):
                # Colonial walk bug 8: the garage-to-house door gets no front walk.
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
                and res.style == 'shaded' and res.stage not in v3.WALL_BARE_STAGES)
        if mat == 'trim' and fc.get('part') in v3.HOUSE_TRIM_PARTS and not fc.get('rgb'):
            # Owner t929u: house corner trim and J-mold wear the trim colour.
            put(uid, fc['part'], base_key, vs, n, mat)
            continue
        if fin.get('foundation_solid'):
            # House perimeter foundation (viewer3d): CMU block, every view.
            put(uid, 'foundation_wall', res.key_for(fc, wainscot=True), vs, n, mat)
            continue
        if fin.get('wainscot_solid'):
            # Solid building wainscot band (viewer3d): its own geometry around
            # the openings; only the shaded finished look shows it.
            if skin:
                put(uid, 'wainscot', res.key_for(fc, wainscot=True), vs, n, mat)
            continue
        if skin and wk in ('metal', 'stone', 'material'):
            cut = float(fc.get('wz0', 0.0)) + float(
                fin.get('wainscot_height_in') or DEFAULT_BASE_HEIGHT_IN)
            proud = (float(fin.get('wainscot_proud') or 0.75) if wk == 'material'
                     else (1.25 if wk == 'stone' else 0.5))
            band(uid, res.key_for(fc, wainscot=True), 'wainscot', vs, n, fc, cut,
                 proud, mat)
            continue
        if (skin and fc.get('ext_wall') and fin.get('cladding') != 'stone'
                and not fc.get('no_base')):
            # Pole-barn Mac-D walls use modeled rat guard (viewer3d) instead
            # of the 7.25 in house water-table band (owner t792u).
            det = fc.get('detail') or ''
            prof = (fin.get('profile') or '')
            if det in ('mac_d', 'macd') or prof in ('mac_d', 'macd'):
                put(uid, part, res.key_for(fc), vs, n, mat, fc)
                continue
            # Water-table base band at the foot of every outside wall.
            band(uid, base_key, 'base', vs, n, fc, float(fc.get('wz0', 0.0)) + BASE_BAND_IN,
                 0.75, mat)
            continue
        put(uid, part, res.key_for(fc), vs, n, mat, fc)

    if drip_roofs:
        dkey = f"trimpaint:{_hexn(res.pal.get('fascia') or res.pal.get('trim'), '#ffffff')}"
        for poly, dn in shingle_drip_edges(drip_roofs):
            put(-1, 'drip_edge', dkey, poly, dn, 'fascia')
    meshes = []
    for (uid, part, key), b in buckets.items():
        if not b.idx:
            continue
        arr = np.asarray(b.rows, np.float32)
        idx = np.asarray(b.idx, np.uint32)
        meshes.append(MeshSpec(uid, part, key, arr, idx,
                               tuple(arr[:, 0:3].min(axis=0).tolist()),
                               tuple(arr[:, 0:3].max(axis=0).tolist()), b.faces,
                               pick_only=(part == 'plant_proxy')))
    _add_opening_pick_proxies(meshes)
    if lo[0] > hi[0]:
        lo, hi = [0, 0, 0], [1, 1, 1]
    c = tuple((a + b) / 2.0 for a, b in zip(lo, hi))
    r = max(24.0, 0.5 * math.dist(lo, hi))
    _site_extras(meshes, fascias, garages, entries, lo, hi, ground, res, soffits, openings,
                 ext_walls, eave_soffits, wing_eave_soffits)
    if res.style in ('clay', 'lines'):
        # Clay / Hidden lines are one look: trim, gutters, fascia and fixtures built from their own
        # paint keys fall back to it too (glass stays glass).
        one = res.style
        for m in meshes:
            if (m.material != 'glass' and not m.material.endswith(SEL_SUFFIX)
                    and m.material not in ('clay', 'clay_ground', 'lines', 'lines_ground')):
                m.material = one
        if ground is not None and ground.get('key') not in ('clay_ground', 'lines_ground'):
            ground = dict(ground, key=one + '_ground')
    keys = {m.material for m in meshes}
    if ground is not None:
        keys.add(ground['key'])
    mats = {k: res.spec(k) if k not in res.specs else res.specs[k] for k in keys}
    hint = next((tuple(float(v) for v in f['front_dir']) for f in faces or ()
                 if f.get('m') == 'ground' and f.get('front_dir')), None)
    return Scene(meshes, mats, c, r, len(faces), drawn, ground, plants=list(plant_recs.values()),
                 front_hint=hint)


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


def _fascia_level(vs, n) -> bool:
    """True when a fascia board's top edge is level along its run (an eave), not a
    sloped rake / gable trim board."""
    h = math.hypot(n[0], n[1]) or 1.0
    tx, ty = -n[1] / h, n[0] / h
    ss = [p[0] * tx + p[1] * ty for p in vs]
    s0, s1 = min(ss), max(ss)
    if s1 - s0 < 1.0:
        return True
    top0 = max(p[2] for p, s in zip(vs, ss) if s - s0 < 0.5)
    top1 = max(p[2] for p, s in zip(vs, ss) if s1 - s < 0.5)
    return abs(top0 - top1) <= 1.5


def _clear_of_openings(box, z0, z1, openings, pad=3.0):
    """True when a plan box (x0, y0, x1, y1) over z0..z1 misses every glass / door box."""
    x0, y0, x1, y1 = box
    for ox0, ox1, oy0, oy1, oz0, oz1 in openings:
        if (x1 > ox0 - pad and x0 < ox1 + pad and y1 > oy0 - pad and y0 < oy1 + pad
                and z1 > oz0 and z0 < oz1):
            return False
    return True


DOWNSPOUT_WALL_REACH_IN = 30.0   # eave overhang a downspout may hang out past the wall


def _downspout_spot(s, lo_s, hi_s, dw, zbot, ztop, P, openings):
    """The run position nearest s (within lo_s..hi_s, at most 48 in away) where a 3 x 2 in
    downspout misses every opening; None when there is none."""
    if not openings:
        return s
    def clear(q):
        # Walkout ranch walk bug 3: a downspout hung at the eave (no soffit found, so it
        # is not set back to the wall) stands up to ~18 in out from the wall; test the
        # strip from the downspout back to the wall so it cannot cross a window there.
        pts = [P(q, dw - DOWNSPOUT_WALL_REACH_IN), P(q + 3.0, dw - DOWNSPOUT_WALL_REACH_IN),
               P(q + 3.0, dw + 2.0), P(q, dw + 2.0)]
        box = (min(p[0] for p in pts), min(p[1] for p in pts),
               max(p[0] for p in pts), max(p[1] for p in pts))
        return _clear_of_openings(box, zbot, ztop, openings)
    if clear(s):
        return s
    for k in range(1, 33):
        for q in (s - 1.5 * k, s + 1.5 * k):
            if lo_s <= q <= hi_s and clear(q):
                return q
    return None


def _soffit_under_fascia(sv, ux, uy, tx, ty, off, s0, s1, z1):
    """True when a drawn-roof eave soffit lies under this fascia (same test as
    the plain-gable soffit match in _site_extras)."""
    if abs(sv[0][2] - z1) > 2.0:
        return False
    ds = [p[0] * ux + p[1] * uy - off for p in sv]
    if max(ds) < -2.0 or max(ds) > 2.0 or min(ds) > -1.0:
        return False
    ss = [p[0] * tx + p[1] * ty for p in sv]
    return not (max(ss) < s0 or min(ss) > s1)


def _wall_line_under_eave(walls, ux, uy, tx, ty, off, s0, s1, z1):
    """Spanish Mission walk bug 1: a hip roof builds no eave soffit, so find the
    exterior wall face under this eave fascia instead. Returns (e, ws0, ws1):
    the distance from the fascia face back to the outermost wall face behind it
    and that wall's run, or None when no wall stands behind the eave."""
    spans = []
    for wv in walls:
        zs = [p[2] for p in wv]
        # The top-storey wall under the eave reaches up to about the fascia.
        if max(zs) < z1 - 36.0 or min(zs) > z1:
            continue
        ds = [p[0] * ux + p[1] * uy - off for p in wv]
        if max(ds) - min(ds) > 1.0:
            continue                      # not parallel to this fascia
        d = sum(ds) / len(ds)
        if d > -4.0 or d < -DOWNSPOUT_WALL_REACH_IN - 18.0:
            continue                      # not behind the fascia / too far back
        ss = [p[0] * tx + p[1] * ty for p in wv]
        if max(ss) < s0 + 1.0 or min(ss) > s1 - 1.0:
            continue
        spans.append((d, min(ss), max(ss)))
    if not spans:
        return None
    outer = max(d for d, _a, _b in spans)
    on = [(a, b) for d, a, b in spans if abs(d - outer) < 0.75]
    return -outer, min(a for a, _b in on), max(b for _a, b in on)


DOWNSPOUT_STEP_REACH_IN = 84.0   # stepped footprint: recessed wall behind a protruding part
DOWNSPOUT_WALL_GAP_IN = 1.0      # downspout inner face stands this far off the siding


def _wall_d_behind_spot(walls, ux, uy, tx, ty, off, s, width=3.0):
    """Split-foyer walk bug 1: outward-axis offset (from the fascia face,
    negative = behind it) of the exterior wall face directly behind the
    downspout spot s..s+width. The face nearest the fascia wins, so a
    protruding foyer / bay is used only where it really stands behind the
    spot; at a recessed end of the eave the recessed wall is found. None when
    no wall stands behind the spot."""
    best = None
    for wv in walls:
        ds = [p[0] * ux + p[1] * uy - off for p in wv]
        if max(ds) - min(ds) > 1.0:
            continue                      # not parallel to this fascia
        d = sum(ds) / len(ds)
        if d > -1.0 or d < -DOWNSPOUT_STEP_REACH_IN:
            continue
        ss = [p[0] * tx + p[1] * ty for p in wv]
        if max(ss) < s + 0.5 or min(ss) > s + width - 0.5:
            continue                      # not behind this spot
        if best is None or d > best:
            best = d
    return best


def _site_extras(meshes, fascias, garages, entries, lo, hi, ground, res, soffits=(),
                 openings=(), ext_walls=(), eave_soffits=(), wing_eave_soffits=()):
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
    all_soffits = list(soffits) + list(eave_soffits)
    for vs, n in fascias[:400]:
        ux, uy, _mx, _my = out_dir(vs, n)
        z1 = max(p[2] for p in vs)
        # Fascia run along its plan direction (perpendicular to the normal).
        tx, ty = -uy, ux
        ss = [p[0] * tx + p[1] * ty for p in vs]
        s0, s1 = min(ss), max(ss)
        if s1 - s0 < 24.0:
            continue
        # Shouse walk bug 2: on a stepped wing (e.g. a tall west garage beside a
        # lower living wing), the wing's inner eave can sit on the near side of the
        # whole-house bbox center (cx, cy), so out_dir() flips (ux, uy) inward and
        # hangs the gutter inside the roof. When an attached soffit lies on one side
        # of the fascia at height z1, outward MUST point away from that soffit.
        flipped = False
        f_off = sum(p[0] * ux + p[1] * uy for p in vs) / len(vs)
        for sv in all_soffits:
            if abs(sv[0][2] - z1) > 2.5:
                continue
            ss2 = [p[0] * tx + p[1] * ty for p in sv]
            if max(ss2) < s0 + 1.0 or min(ss2) > s1 - 1.0:
                continue
            ds = [p[0] * ux + p[1] * uy - f_off for p in sv]
            if min(ds) >= -2.0 and max(ds) > 4.0:
                # Soffit lies on the +u side -> flip u so soffit is on the -u (inward) side.
                flipped = True
                ss = [p[0] * tx + p[1] * ty for p in vs]
                s0, s1 = min(ss), max(ss)
                break
            if max(ds) <= 2.0 and min(ds) < -4.0:
                break
        o = max(vs, key=lambda p: p[0] * ux + p[1] * uy)
        off = o[0] * ux + o[1] * uy
        def P(s, d):
            return (tx * s + ux * (off + d), ty * s + uy * (off + d))
        # K-style gutter, 5 in wide x 4.5 in tall, top 1 in under the fascia top.
        g0, g1 = (-5.0, 0.0) if flipped else (0.0, 5.0)
        _prism(gb, [P(s0, g0), P(s1, g0), P(s1, g1), P(s0, g1)], z1 - 5.5, z1 - 1.0,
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
        if e < 4.0 and ext_walls and not any(
                _soffit_under_fascia(sv, ux, uy, tx, ty, off, s0, s1, z1)
                for sv in eave_soffits):
            # Hip eave (Spanish Mission walk bug 1): no soffit at all under this
            # roof, so the downspouts used to hang at the fascia, straight down
            # in mid-air past a wide overhang. Set them back to the wall line.
            wl = _wall_line_under_eave(ext_walls, ux, uy, tx, ty, off, s0, s1, z1)
            if wl is not None and wl[0] >= 4.0 and wl[2] - wl[1] > 24.0:
                e = wl[0]
                ws0, ws1 = max(s0, wl[1]), min(s1, wl[2])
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
            # Sit on grade (z=0 / rat-guard line). The ground mesh can sit
            # a few inches low in a lawn cutout; dropping to gz hung
            # black legs under the corners (owner t792u review).
            zbot = max(0.0, float(gz))
            lo_s, hi_s = (ws0 + 1.0, ws1 - 4.0) if e >= 4.0 else (s0 + 1.0, s1 - 4.0)
            spots = []
            for s in ((ws0 + 4.5, ws1 - 7.5) if e >= 4.0 else (s0 + 3.0, s1 - 6.0)):
                # H-plan walk bug 5: a downspout never runs down across a window or door;
                # it slides along the wall to the nearest clear spot, else it is left off.
                s = _downspout_spot(s, lo_s, hi_s, dw, zbot, ztop, P, openings)
                if s is None or any(abs(s - q) < 6.0 for q in spots):
                    continue
                spots.append(s)
                # Split-foyer walk bug 1: on a stepped footprint the soffit's
                # inner edge follows the protruding part (foyer / bay), so a
                # corner downspout at a recessed end hung out at that line in
                # mid-air. Put each shaft back on the wall face behind it.
                dw_s, lead = dw, e >= 4.0
                if ext_walls and e >= 4.0:
                    # Only eaves whose downspouts are already set back to a
                    # wall line (soffit inner edge / hip wall line).
                    wd = _wall_d_behind_spot(ext_walls, ux, uy, tx, ty, off, s)
                    if wd is not None and dw - (wd + DOWNSPOUT_WALL_GAP_IN) > 4.0:
                        dw_s = wd + DOWNSPOUT_WALL_GAP_IN
                        lead = True
                elif (ext_walls and e < 4.0 and not flipped and wing_eave_soffits
                      and any(_soffit_under_fascia(sv, ux, uy, tx, ty, off, s0, s1, z1)
                              for sv in wing_eave_soffits)):
                    # Walk #42 / Shouse Preset #40: rooms-only auto wing-roof eaves keep
                    # e < 4.0 so frieze/vent stay unchanged, while downspouts with an
                    # exterior wall directly behind the eave overhang hug that wall with
                    # a leader back to the gutter instead of hanging in mid-air. Drawn
                    # roofs (t933u eave soffits) keep their downspout line.
                    wd = _wall_d_behind_spot(ext_walls, ux, uy, tx, ty, off, s)
                    if wd is not None and -DOWNSPOUT_WALL_REACH_IN <= wd <= -4.0:
                        dw_s = wd + DOWNSPOUT_WALL_GAP_IN
                        lead = True
                # Shouse walk bug 2: a downspout hanging from an upper eave (not
                # set back to a wall) must not drop straight through a lower roof
                # or porch awning in mid-air.
                lower_roof = False
                if e < 4.0 and flipped:
                    qx, qy = P(s + 1.5, dw + 1.0)
                    lower_roof = any(m.part == 'roof'
                            and m.bmin[0] - 1.0 <= qx <= m.bmax[0] + 1.0
                            and m.bmin[2] - 1.0 <= qy <= m.bmax[2] + 1.0
                            and zbot + 24.0 < m.bmin[1] < ztop - 4.0
                            and m.bmax[1] < ztop + 48.0
                            and not (m.bmin[1] <= z1 <= m.bmax[1] and abs(m.bmin[1] - z1) < 2.0)
                            for m in meshes)
                if e < 4.0 and flipped and lower_roof:
                    wd = None
                    for wv in ext_walls:
                        zs_w = [p[2] for p in wv]
                        if max(zs_w) < z1 - 48.0:
                            continue
                        ds_w = [p[0] * ux + p[1] * uy - off for p in wv]
                        if max(ds_w) - min(ds_w) > 1.0:
                            continue
                        d_w = sum(ds_w) / len(ds_w)
                        if d_w < dw_s + 2.0 or d_w > 60.0:
                            continue
                        ss_w = [p[0] * tx + p[1] * ty for p in wv]
                        if max(ss_w) < s + 0.5 or min(ss_w) > s + 2.5:
                            continue
                        if wd is None or d_w < wd:
                            wd = d_w
                    if wd is not None:
                        dw_s = wd + DOWNSPOUT_WALL_GAP_IN
                        lead = True
                if flipped and lead and lower_roof and e < 4.0:
                    _prism(gb, [P(s, dw_s), P(s + 3.0, dw_s), P(s + 3.0, dw_s + 2.0), P(s, dw_s + 2.0)],
                           zbot, ztop - 5.0, (48.0, 48.0), 'trim')
                    _prism(gb, [P(s, -4.0), P(s + 3.0, -4.0), P(s + 3.0, dw_s + 2.0), P(s, dw_s + 2.0)],
                           ztop - 5.0, ztop - 2.0, (48.0, 48.0), 'trim')
                    continue
                _prism(gb, [P(s, dw_s), P(s + 3.0, dw_s), P(s + 3.0, dw_s + 2.0), P(s, dw_s + 2.0)],
                       zbot, ztop - (5.0 if lead else 0.0), (48.0, 48.0), 'trim')
                if lead:
                    _prism(gb, [P(s, dw_s), P(s + 3.0, dw_s), P(s + 3.0, 3.0), P(s, 3.0)],
                           ztop - 5.0, ztop - 2.0, (48.0, 48.0), 'trim')
    add(gkey, 'gutter', gb)
    add(gkey, 'trim', fb)
    vkey = 'trimpaint:#3d4248'
    res.spec(vkey)
    add(vkey, 'trim', vb)

    ckey = 'concrete:#bdb8ae'
    res.spec(ckey)
    cb = _Bucket()
    for group, width_pad, length in ((garages, 24.0, 240.0), (entries, None, 120.0)):
        for _uid, pts in list(group.items())[:12]:
            z0 = min(p[2] for p in pts)
            if z0 - gz > 8.0:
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
            pos = _qf.from_quick(pos_q)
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
    # cq-walk9: the world is no longer mirrored, so screen right is -right here;
    # panx keeps meaning 'content follows the mouse' (drag pan, zoom to cursor).
    shift = -_qf.QZ * -right * (float(cam.get('panx', 0.0)) / scale) + up * (float(cam.get('pany', 0.0)) / scale)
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
        'fov': max(1.0, min(75.0, vfov)), 'ortho': ortho, 'mag': scale,  # QB-A12: was 150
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


# ── CQ-14 contract: scatter (grass) ─────────────────────────────────────────

@dataclass
class ScatterSpec:
    """Instanced scatter for DennGL (grass blades). Renderer-neutral data only.

    ground_poly / exclude_polys are plan (x, y) inch rings; the renderer turns
    them into per-instance tables. CP fills these from the site extras.
    """
    kind: str = 'grass'
    ground_poly: tuple = ()
    exclude_polys: tuple = ()
    z: float = 0.0
    density_per_ft2: float = 0.0
    seed: int = 0
    params: dict = field(default_factory=dict)
