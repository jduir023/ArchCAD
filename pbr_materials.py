"""Material key -> CC0 PBR set map for DennGL (CP owns; plan section 6).

Input is a `MaterialSpec` (viewer3d_quick today, scene3d after Phase 0) or its
`to_map()` dict.  Output is a plain dict the PBR/glass passes turn into
uniforms + textures.  Pure data + parsing: no Qt, no GL, no network.

scene3d.MaterialSpec (8d28faf) optional fields: `pbr_set` (CC0 set id) wins over the kind
table below; `grass=True` maps to the lawn set.  `ao_map` / `height_map` are procedural
map names and stay with the texture_maps fallback (the CC0 sets carry their own AO/height).
"""
from __future__ import annotations

import json
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
PBR_DIR = os.path.join(ROOT, 'assets', 'pbr')
HDRI_DIR = os.path.join(ROOT, 'assets', 'hdri')

# MaterialResolver kind (key prefix) -> (set id, tint mode, normal strength, extra)
# tint 'tint' keeps the user's finish colour and uses the texture only for detail;
# 'texture' uses the photo colour (multiplied by the spec base, normally white).
KIND_SET = {
    'grass': ('Grass004', 'texture', 1.0, {'rough_min': 0.75}),
    'soil': ('Ground037', 'texture', 1.0, {'rough_min': 0.7}),
    'dirt': ('Ground037', 'texture', 1.0, {'rough_min': 0.7}),
    'osb': ('Chipboard005', 'texture', 0.6, {}),
    'plywood': ('Wood089', 'texture', 0.6, {}),
    'lumber': ('Wood049', 'tint', 0.8, {}),
    'bark': ('Wood049', 'tint', 1.5, {}),
    'deckwood': ('Wood049', 'tint', 1.0, {}),
    'floorwood': ('Wood049', 'tint', 0.6, {}),
    'drywall': ('Plaster001', 'tint', 0.25, {}),
    'paint': ('Plaster001', 'tint', 0.12, {}),
    'trimpaint': ('Plaster001', 'tint', 0.08, {}),
    'stucco': ('WhiteStucco02', 'tint', 1.0, {'weather': 1.0}),
    'concrete': ('Concrete034', 'tint', 1.0, {'rough_min': 0.6}),
    # task 7.2: procedural asphalt 3-tab shingles in material.glsl (granules, offset tabs and
    # keyways, shadow line under each butt, per-tab colour / roughness); replaces the
    # RoofingTiles003 slate stand-in of task 6.4 (no CC0 asphalt set exists)
    'shingle': ('proc:asphalt3tab', 'tint', 1.0, {'weather': 0.5}),
    'metalroof': ('CorrugatedSteel007A', 'tint', 1.0, {'metal_map': False}),
    'metalwall': ('CorrugatedSteel007A', 'tint', 1.0, {'metal_map': False}),
    'alu': ('Metal032', 'tint', 0.5, {}),
    'hardware': ('Metal032', 'tint', 0.5, {}),
    'gutter': ('Metal032', 'tint', 0.3, {'metal_map': False}),
}
# Siding finishes are keyed by the procedural albedo name (siding_texture()).
# 'weather' (0..1): world-space weathering in pbr.frag (task 6.3) - splash-back grime at the wall
# foot, run-off streaks on vertical faces, broad fading; the set's own AO / normal maps carry
# the small-scale relief (WoodSiding008 AO, WhiteStucco02 AO + normal).
SIDING_SET = {
    'lap': ('WoodSiding008', 'tint', 1.0, {'weather': 1.0}),
    'batten': ('WoodSiding008', 'tint', 0.8, {'weather': 1.0}),
    'shake': ('WoodSiding008', 'tint', 1.2, {'weather': 1.0}),
    'brick': ('Bricks076C', 'texture', 1.0, {'pom': 0.04, 'weather': 0.6}),
    'stucco': ('WhiteStucco02', 'tint', 1.0, {'weather': 1.0}),
}
# No CC0 set (stay on the procedural texture_maps fallback for now).
PROCEDURAL_ONLY = {'cutstone', 'stone', 'clay', 'lines', 'lines_ground', 'enamel', 'doorpaint', 'garage', 'foliage'}

# Procedural sets (no texture files): set id -> (shader id for u_proc, strip size in inches).
# asphalt3tab: one 36 in strip of three 12 in tabs across, six 5-5/8 in courses up.
PROC_SETS = {'proc:asphalt3tab': (1, (36.0, 33.75))}

# Task 9.4: how much each finish shows rain (look option 'wet' x this; pbr.frag u_wet_k).
# Roofs get a dark sheen, walls only damp (r5: roof / deck stronger).
WET_KIND = {
    'concrete': 1.0, 'stone': 0.9, 'cutstone': 0.9, 'lines_ground': 1.0, 'clay': 0.8,
    'shingle': 0.95, 'metalroof': 0.8, 'deckwood': 0.9, 'lumber': 0.5, 'gutter': 0.6,
    'grass': 0.5, 'soil': 0.85, 'dirt': 0.85,   # r6: lawn ground / soil read wet at eye level too (r5: 0.2 / 0.6)
    'mulch': 0.85, 'foliage': 0.5,              # r7 (QB ask 1): bark mulch / potting soil wets like soil, leaves like grass
}
WET_DEFAULT = 0.3
# r5: puddle amount on the flat (up-facing) parts of a finish (pbr.frag u_wet_pool): paving pools,
# a deck holds shallower films between boards; everything else none.
WET_POOL = {'concrete': 1.0, 'lines_ground': 1.0, 'stone': 0.8, 'cutstone': 0.8, 'deckwood': 0.7}
# r7 (QB PROPOSE_TO_CP QB-15x15 ask 1): roof-film sky sheen share and water-film gloss share per kind
# (wet.glsl cp_wet_pool_fg film_scale / gloss; default 1 = full wet.glsl).  Thin, near-flat leaves
# would turn into sky mirrors and very dark porous mulch would read brighter wet at full gloss.
WET_FILM = {'mulch': 0.0, 'foliage': 0.0}
WET_GLOSS = {'mulch': 0.0, 'foliage': 0.3}
POOL_LOW = 0.55       # r7 (QB ask 2): pool share at a slab's high (house) end; 1 at its street end


def wet_params(kind):
    """r7: (wet_k, pool, film, gloss) for a finish kind - the per-vertex / per-material wet inputs of
    wet.glsl cp_wet_pool_fg (k, pool, film_scale, gloss).  None / unknown -> (WET_DEFAULT, 0, 1, 1)."""
    k = str(kind) if kind is not None else None
    return (float(WET_KIND.get(k, WET_DEFAULT)), float(WET_POOL.get(k, 0.0)),
            float(WET_FILM.get(k, 1.0)), float(WET_GLOSS.get(k, 1.0)))


def pool_grade(rect, front, low=POOL_LOW):
    """r7: plan pool grade for a slab (QB ask 2): returns g(x, y) -> low .. 1, low at the slab's house
    end and 1 at its street end along `front` (drives drain to the street), from the plan rect only
    (x0, y0, x1, y1) so it holds on any structure.  Same maths as wet.glsl cp_pool_grade.  Bad rect /
    front / low -> g == 1 everywhere (no grading); bad points -> 1."""
    import math
    try:
        x0, y0, x1, y1 = (float(v) for v in rect)
        fx, fy = (float(v) for v in front)
        lw = float(low)
    except (TypeError, ValueError):
        return lambda x, y: 1.0
    if not all(math.isfinite(v) for v in (x0, y0, x1, y1, fx, fy, lw)):
        return lambda x, y: 1.0
    lw = min(max(lw, 0.0), 1.0)
    ds = [x * fx + y * fy for x in (x0, x1) for y in (y0, y1)]
    lo, hi = min(ds), max(ds)

    def g(x, y):
        try:
            d = float(x) * fx + float(y) * fy
        except (TypeError, ValueError):
            return 1.0
        if not math.isfinite(d):
            return 1.0
        t = (d - lo) / (hi - lo) if hi - lo > 1e-6 else 1.0
        return lw + (1.0 - lw) * min(max(t, 0.0), 1.0)
    return g

GLASS_DEFAULT = {'transmission': 0.9, 'ior': 1.52, 'thickness': 0.25, 'roughness': 0.03}

_MANIFEST = None


def manifest() -> dict:
    global _MANIFEST
    if _MANIFEST is None:
        with open(os.path.join(PBR_DIR, 'manifest.json'), encoding='utf-8') as fh:
            _MANIFEST = json.load(fh)['sets']
    return _MANIFEST


def hex_to_linear(c, fallback=(0.5, 0.5, 0.5)):
    s = str(c or '').strip().lstrip('#')
    if len(s) == 3:
        s = ''.join(ch * 2 for ch in s)
    if len(s) != 6:
        return fallback
    try:
        rgb = [int(s[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    except ValueError:
        return fallback
    return tuple(round(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4, 6) for x in rgb)


def _get(spec, name, default=None):
    if isinstance(spec, dict):
        alias = {'normal_strength': 'normalStrength', 'roughness_map': 'roughnessMap'}
        return spec.get(name, spec.get(alias.get(name, name), default))
    return getattr(spec, name, default)


def set_for(spec):
    """(set id or None, tint mode, normal strength, extra) for a MaterialSpec."""
    key = str(_get(spec, 'key', '') or '')
    kind = key.partition(':')[0]
    pbr_set = _get(spec, 'pbr_set')            # scene3d.MaterialSpec optional field (8d28faf)
    if not pbr_set and _get(spec, 'grass'):
        return KIND_SET['grass']
    if pbr_set:
        return pbr_set, 'tint', float(_get(spec, 'normal_strength', 1.0) or 1.0), {}
    if kind in PROCEDURAL_ONLY or kind == 'glass':
        return None, None, 1.0, {}
    if kind == 'siding':
        alb = str(_get(spec, 'albedo', '') or '')
        return SIDING_SET.get(alb.partition(':')[0], (None, None, 1.0, {}))
    return KIND_SET.get(kind, (None, None, 1.0, {}))


def resolve(spec, tier_texture_res: int = 2048) -> dict:
    """MaterialSpec -> dict of pass inputs.  Map paths are absolute; the pass loads them."""
    key = str(_get(spec, 'key', '') or '')
    kind = key.partition(':')[0]
    base = hex_to_linear(_get(spec, 'base', '#888888'))
    out = {
        'key': key,
        'kind': 'glass' if kind == 'glass' else 'opaque',
        'base': base,
        'roughness': float(_get(spec, 'roughness', 0.8)),
        'metalness': float(_get(spec, 'metalness', 0.0)),
        'specular': float(_get(spec, 'specular', 0.5)),
        'opacity': float(_get(spec, 'opacity', 1.0)),
        'normal_strength': float(_get(spec, 'normal_strength', 1.0) or 1.0),
        'emissive': tuple(_get(spec, 'emissive', (0.0, 0.0, 0.0)) or (0.0, 0.0, 0.0)),
        'set': None, 'maps': {}, 'tint_mode': 0, 'tint_ref': 1.0, 'uv_scale': (1.0, 1.0),
        'pom_scale': 0.0, 'max_size': tier_texture_res,
        'weather': 0.0, 'var': (0.0, 0.0, 1.0, 1.0), 'stochastic': True, 'proc': 0,
        'wet': float(WET_KIND.get('grass' if _get(spec, 'grass') else kind, WET_DEFAULT)),
        'wet_pool': 0.0 if _get(spec, 'grass') else float(WET_POOL.get(kind, 0.0)),
    }
    if out['kind'] == 'glass':
        out.update({k: float(_get(spec, k, v) or v) for k, v in GLASS_DEFAULT.items()
                    if k != 'roughness'})
        out['roughness'] = min(out['roughness'], 0.1)
        out['transmission'] = float(_get(spec, 'transmission', 0.0) or GLASS_DEFAULT['transmission'])
        return out
    sid, tint, nstr, extra = set_for(spec)
    if not sid:
        return out
    if sid in PROC_SETS:
        pid, strip = PROC_SETS[sid]
        tile = _get(spec, 'tile', strip) or strip
        out.update({
            'set': sid, 'proc': pid, 'tint_mode': 1,
            'uv_scale': (float(tile[0]) / strip[0], float(tile[1]) / strip[1]),
            'normal_strength': float(nstr),      # the spec's 2.2 was for the classic height map
            'weather': float(extra.get('weather', 0.0)), 'stochastic': False,
        })
        return out
    entry = manifest().get(sid)
    if not entry:
        return out
    tile = _get(spec, 'tile', (48.0, 48.0)) or (48.0, 48.0)
    size = float(entry['size_in'])
    maps = {}
    for role, fn in entry['maps'].items():
        if role == 'metalness' and not extra.get('metal_map', True):
            continue
        maps[role] = os.path.join(PBR_DIR, sid, fn)
    out.update({
        'set': sid, 'maps': maps,
        'tint_mode': 1 if tint == 'tint' else 0,
        'tint_ref': float(entry['tint_ref']),
        'uv_scale': (float(tile[0]) / size, float(tile[1]) / size),
        'normal_strength': out['normal_strength'] * nstr,
        'pom_scale': float(extra.get('pom', 0.0)),
        'rough_min': float(extra.get('rough_min', 0.0)),
        'weather': float(extra.get('weather', 0.0)),
        'var': tuple(float(x) for x in extra.get('var', (0.0, 0.0, 1.0, 1.0))),
        'stochastic': bool(extra.get('stochastic', True)),
    })
    if tint == 'texture' and kind != 'siding':
        out['base'] = (1.0, 1.0, 1.0)      # photo colour as-is (grass, soil, OSB, plywood)
    if kind == 'siding' and tint == 'texture':
        out['base'] = (1.0, 1.0, 1.0)      # brick: photo colour; spec base is '#ffffff' already
    return out


def table() -> list[dict]:
    """Human-readable map for docs/reports."""
    rows = []
    for k, (sid, tint, n, ex) in sorted(KIND_SET.items()):
        rows.append({'kind': k, 'set': sid, 'tint': tint, 'normal': n, **ex})
    for k, (sid, tint, n, ex) in sorted(SIDING_SET.items()):
        rows.append({'kind': f'siding/{k}', 'set': sid, 'tint': tint, 'normal': n, **ex})
    for k in sorted(PROCEDURAL_ONLY):
        rows.append({'kind': k, 'set': None, 'tint': 'procedural'})
    rows.append({'kind': 'glass', 'set': None, 'tint': 'transmission+fresnel', **GLASS_DEFAULT})
    return rows
