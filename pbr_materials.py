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
from pathlib import Path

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
VINYL_WEATHER = 0.3        # r9: vinyl lap siding weathering (splash-back at the foot, faint fading)
SIDING_SET = {
    # r9: lap siding is vinyl: procedural flat colour (no wood grain, nails or panel seams), u_lap draws
    # the courses; light weathering only (vinyl does not streak like painted wood)
    'lap': ('proc:vinyl_lap', 'tint', 1.0, {'weather': VINYL_WEATHER}),
    'shake': ('WoodSiding008', 'tint', 0.6, {'weather': 1.0}),   # r8: 1.2 -> 0.6 (as lap)
    'brick': ('Bricks076C', 'texture', 1.0, {'pom': 0.04, 'weather': 0.6}),
    'stucco': ('WhiteStucco02', 'tint', 1.0, {'weather': 1.0}),
}
# r8: lap siding reads as horizontal laps.  The vertical dark streaks on vinyl walls (CQ v9 gen:twostory)
# came from (a) pbr.frag weathering run-off streaks - ~3 in wide, ~14 ft tall noise bands at -16 % over
# every wall, i.e. vertical stripes across the laps - and (b) stochastic tiling of the strongly
# directional WoodSiding008 set: its random per-cell offsets slide the laps up / down in blotches, so
# the lap lines break at irregular vertical seams.  The wall UVs themselves are right (scene3d._axes:
# u horizontal, v = world up on every wall and gable).  Fix: lap / shake siding keeps the laps aligned
# (no stochastic offsets), the set is scaled so its 24 laps per image match the plan's exposure, and
# pbr.frag draws a soft shadow line under each course's butt (u_lap) along world up; the run-off streaks
# are cut to LAP_STREAK on lap siding.
LAP_TEX_COURSES = 24        # WoodSiding008: 24 laps per image (2 in courses at its 48 in size)
LAP_SHADOW = 0.45           # u_lap.y: shadow-line strength under each butt (albedo x 0.5 of it, AO x it); r9: 0.28 -> 0.45 (crisp vinyl laps)
LAP_TILT = 0.10             # u_lap.z: each course leans out at its butt, so its face looks a little up
LAP_STREAK = 0.2            # weathering run-off streak share kept on lap siding (pbr.frag)
DIRECTIONAL_SIDING = ('lap', 'batten', 'shake')    # no stochastic tiling (it breaks the board lines)
LAP_SIDING = ('lap', 'shake')                      # horizontal courses: u_lap shadow lines


def lap_params(albedo, tile):
    """r8: (courses per uv v, shadow, tilt, on) for lap / shake siding from the procedural albedo name
    ('lap:<exposure in>:<joint>', 'shake:<exposure>') and the spec tile (v repeats every tile[1] inches);
    None for anything else or bad numbers."""
    import math
    kind, _, rest = str(albedo or '').partition(':')
    if kind not in LAP_SIDING:
        return None
    try:
        e = float(rest.split(':')[0])
        tv = float(tile[1])
    except (TypeError, ValueError, IndexError):
        return None
    if not (math.isfinite(e) and math.isfinite(tv)) or e <= 0.25 or tv <= 0.0:
        return None
    return (tv / e, LAP_SHADOW, LAP_TILT, 1.0)


# No CC0 set (stay on the procedural texture_maps fallback for now).
DECK_KINDS = ('deckwood', 'deckpt', 'deckcedar', 'deckredwood', 'deckcompg', 'deckcomps')
PROCEDURAL_ONLY = {'cutstone', 'stone', 'clay', 'lines', 'lines_ground', 'enamel', 'doorpaint', 'garage', 'foliage', 'macdroof'}

# Procedural sets (no texture files): set id -> (shader id for u_proc, strip size in inches).
# asphalt3tab: uv unit 36 x 33.75 in; the shader works in inches (three 12 in tabs per 36 in strip,
# 5 in US exposure, QB-A20), so any spec tile (scene3d SHINGLE_TILE 36 x 30) lands at true size.
# r9 vinyl_lap: flat vinyl (uniform colour, satin), the lap profile and the shadow under each butt come
# from pbr.frag u_lap; one 48 in strip so the uv is the spec's own (scene3d tile).
# r12 framing: framing members by tag (framing_mat.py: sawn SPF / fir, LVL, OSB, pressure treated); uv in inches
PROC_SETS = {'proc:asphalt3tab': (1, (36.0, 33.75)), 'proc:vinyl_lap': (2, (48.0, 48.0)), 'proc:framing': (3, (1.0, 1.0))}
OSB_PANEL_IN = (96.0, 48.0)     # QB-A19: a 4x8 sheet laid long side across
VINYL_ROUGH = (0.45, 0.75)  # r9: vinyl satin roughness range (the spec's 0.62 sits inside)

# Task 9.4: how much each finish shows rain (look option 'wet' x this; pbr.frag u_wet_k).
# Roofs get a dark sheen, walls only damp (r5: roof / deck stronger).
WET_KIND = {
    'concrete': 1.0, 'stone': 0.9, 'cutstone': 0.9, 'lines_ground': 1.0, 'clay': 0.8,
    'shingle': 0.95, 'metalroof': 0.8, 'macdroof': 0.12, 'standingseam': 0.14, 'deckwood': 0.9, 'lumber': 0.5, 'gutter': 0.6,
    'grass': 0.5, 'soil': 0.85, 'dirt': 0.85,   # r6: lawn ground / soil read wet at eye level too (r5: 0.2 / 0.6)
    'mulch': 0.85, 'foliage': 0.5,              # r7 (QB ask 1): bark mulch / potting soil wets like soil, leaves like grass
}
WET_DEFAULT = 0.3
# r5: puddle amount on the flat (up-facing) parts of a finish (pbr.frag u_wet_pool): paving pools,
# a deck holds shallower films between boards; everything else none.
DECK_HUE_NEUTRAL = 0.85   # share of the sky ambient hue taken out on deck boards (t818u)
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



def _write_png_rgba(path, rgba_bytes, n, srgb=False):
    """Write a square RGBA8 PNG (row 0 = top) from texture_rgba bytes.

    Albedo is linear in texture_rgba; DennGL samples it as UNORM and runs
    srgb_to_linear in the shader. Encode albedo here so the paint colour
    is not double-gamma crushed (olive/khaki walls). Normal and roughness
    stay linear.
    """
    import struct, zlib
    if srgb:
        import numpy as np
        arr = np.frombuffer(rgba_bytes, dtype=np.uint8).reshape(n, n, 4)
        lin = arr.astype(np.float32) / 255.0
        rgb = lin[..., :3]
        enc = np.where(rgb <= 0.0031308, 12.92 * rgb,
                       1.055 * np.power(np.clip(rgb, 0.0, 1.0), 1.0 / 2.4) - 0.055)
        out = np.concatenate([enc, lin[..., 3:4]], -1)
        rgba_bytes = (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8).tobytes()
    raw = b''.join(b'\x00' + rgba_bytes[i * n * 4:(i + 1) * n * 4] for i in range(n))

    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)

    ihdr = struct.pack('>IIBBBBB', n, n, 8, 6, 0, 0, 0)
    Path(path).write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr)
                           + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))


PROC_TEX_VER = 'm8'      # fallback; the live value hashes scene3d.py (stale baked PNGs after a generator edit)
_PROC_VER_CACHE = []


def _proc_ver():
    if not _PROC_VER_CACHE:
        try:
            import hashlib, scene3d
            with open(scene3d.__file__, 'rb') as fh:
                _PROC_VER_CACHE.append('h' + hashlib.md5(fh.read()).hexdigest()[:8])
        except Exception:
            _PROC_VER_CACHE.append(PROC_TEX_VER)
    return _PROC_VER_CACHE[0]


_PROC_DIR_CACHE = {}


def _proc_tex_dir():
    """Folder for baked procedural textures (QB-A29).

    A source checkout keeps the worktree scratch (not TEMP: live_dgl isolate()
    redirects TEMP, and tempfile.gettempdir() may be cached from before the
    redirect). An installed build (frozen, Program Files, or MSIX WindowsApps)
    has a read-only program folder, so it uses the per-user cache under
    LOCALAPPDATA like the other caches. DENNCAD_PROC_TEX_DIR overrides both.
    """
    import os
    import sys
    override = os.environ.get('DENNCAD_PROC_TEX_DIR', '').strip()
    if override:
        return Path(override)
    key = os.environ.get('LOCALAPPDATA', '')
    hit = _PROC_DIR_CACHE.get(key)
    if hit is None:
        hit = _PROC_DIR_CACHE[key] = _proc_tex_dir_uncached()
    return hit


def _proc_tex_dir_uncached():
    import os
    import sys
    app_dir = Path(__file__).resolve().parent
    scratch = app_dir / '.cp_scratch' / 'proc_tex'
    if not getattr(sys, 'frozen', False):
        try:
            scratch.mkdir(parents=True, exist_ok=True)
            probe = scratch / '.write_probe'
            probe.write_bytes(b'')
            probe.unlink()
            return scratch
        except OSError:
            pass
    base = os.environ.get('LOCALAPPDATA') or str(Path.home() / 'AppData' / 'Local')
    return Path(base) / 'DennTech' / 'DennCad' / 'cache' / 'proc_tex'


def _procedural_map_paths(name, size=1024):
    """Cache albedo / normal / roughness PNGs for a procedural texture name."""
    from scene3d import texture_rgba
    cache = _proc_tex_dir()
    cache.mkdir(parents=True, exist_ok=True)
    maps = {}
    safe = ''.join(ch if ch.isalnum() or ch in '._-' else '_' for ch in str(name))
    for role in ('albedo', 'normal', 'roughness'):
        dest = cache / f'{safe}_{role}_{size}_{_proc_ver()}.png'
        if not dest.is_file() or dest.stat().st_size < 32:
            _write_png_rgba(dest, texture_rgba(name, role, size=size), size,
                            srgb=(role == 'albedo'))
        maps[role] = str(dest)
    return maps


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
    if kind == 'framing':                  # r12: framing members (framing_mat tags)
        return 'proc:framing', 'tint', 1.0, {}
    if kind == 'siding':
        alb = str(_get(spec, 'albedo', '') or '')
        return SIDING_SET.get(alb.partition(':')[0], (None, None, 1.0, {}))
    if kind == 'wain':                     # per-structure wainscot (owner t795u)
        pre = str(_get(spec, 'albedo', '') or '').partition(':')[0]
        if pre in ('lap', 'stucco'):
            return SIDING_SET[pre]
        return None, None, 1.0, {}         # stone / brick / block / batten / rib: baked maps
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
        'weather': 0.0, 'var': (0.0, 0.0, 1.0, 1.0), 'stochastic': True, 'proc': 0, 'lap': (0.0, 0.0, 0.0, 0.0),
        'wet': float(WET_KIND.get('grass' if _get(spec, 'grass') else kind, WET_DEFAULT)),
        'wet_pool': 0.0 if _get(spec, 'grass') else float(WET_POOL.get(kind, 0.0)),
        # t818u: decking in the house's shade took the blue sky dome's hue (grey composite read blue);
        # pbr.frag u_hue_neutral swaps the ambient's hue for the board's own, by this share.
        'hue_neutral': DECK_HUE_NEUTRAL if kind.startswith('deck') else 0.0,
    }
    if out['kind'] == 'glass':
        out.update({k: float(_get(spec, k, v) or v) for k, v in GLASS_DEFAULT.items()
                    if k != 'roughness'})
        out['roughness'] = min(out['roughness'], 0.1)
        out['transmission'] = float(_get(spec, 'transmission', 0.0) or GLASS_DEFAULT['transmission'])
        return out
    sid, tint, nstr, extra = set_for(spec)
    if not sid:
        # Bake the Mac-D / AG rib procedural maps so DennGL's file-backed
        # MaterialBinder can bind them (no CC0 set matches this profile).
        # QB-A08: decks had no CC0 set and no baked maps, so DennGL drew a flat tan slab;
        # they now bind the same procedural board maps Quick uses (5.5 in boards, 1/8 in gaps).
        # Hillside walk (Dec 16): stone cladding (lower-level / walkout stone, stone
        # walls) had no set and no baked maps either, so DennGL drew it flat white.
        if kind in ('macdroof', 'standingseam', 'wain', 'stone', 'siding') or kind in DECK_KINDS:
            alb = str(_get(spec, 'albedo', '') or ('macdrib' if kind == 'macdroof' else ''))
            if not alb:
                return out
            try:
                maps = _procedural_map_paths(alb, size=1024)
            except Exception as e:
                try:
                    (_proc_tex_dir() / 'proc_tex_error.txt').write_text(
                        repr(e), encoding='utf-8')
                except OSError:
                    pass
                raise
            # Stone / brick / block carry the maker's color in the baked
            # albedo (tint mode 0 keeps it); rib, batten and shake are
            # luminance maps the spec's base color tints.
            colored = alb.partition(':')[0] in ('wstone', 'wbrick', 'wblock', 'stone')
            out.update({
                'maps': maps,
                'tint_mode': 0 if colored else 1,
                'tint_ref': 1.0,
                'uv_scale': (1.0, 1.0),
                'stochastic': False,
                'weather': 0.5 if kind == 'siding' else out['weather'],
            })
            if colored:
                out['base'] = (1.0, 1.0, 1.0)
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
        if kind in ('siding', 'wain'):     # r9: vinyl laps (u_lap) on the procedural set
            lap = lap_params(_get(spec, 'albedo', ''), tile)
            if lap is not None:
                out['lap'] = lap
        if pid == 2:
            out['roughness'] = min(max(out['roughness'], VINYL_ROUGH[0]), VINYL_ROUGH[1])
        if pid == 3:                       # r12: u_frame (type, species, incised, veneer stack) from the tag
            from denngl_passes import framing_mat
            out['frame'] = framing_mat.frame_uniform(key)
            out['tint_mode'] = 0
            # UX1: sawn / PT lumber keeps the CC0 Wood049 grain it had before r12 (the procedural rings are
            # sub-pixel past ~3 ft and faded to a flat colour in the framing view).  Albedo only: proc_framing
            # reads it as a luminance grain along the member (u = inches along the piece).
            if int(out['frame'][0] + 0.5) in (1, 4):
                g = manifest().get('Wood049') or {}
                alb = (g.get('maps') or {}).get('albedo')
                if alb:
                    out['maps'] = {'albedo': os.path.join(PBR_DIR, 'Wood049', alb)}
                    out['tint_ref'] = float(g.get('tint_ref', 1.0) or 1.0)
            out['roughness'] = min(max(out['roughness'], 0.45), 0.97)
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
    if kind == 'osb':
        # QB-A19: 4x8 panel joints (pbr.frag u_panel): panel size in uv units (uv = repeats of the
        # spec tile), half-panel stagger per 48 in course, on.
        out['panel'] = (OSB_PANEL_IN[0] / float(tile[0]), OSB_PANEL_IN[1] / float(tile[1]), 0.5, 1.0)
    if kind == 'siding' and tint == 'texture':
        out['base'] = (1.0, 1.0, 1.0)      # brick: photo colour; spec base is '#ffffff' already
    if kind in ('siding', 'wain'):         # r8: board / lap lines stay aligned (no stochastic offsets)
        alb = str(_get(spec, 'albedo', '') or '').partition(':')[0]
        if alb in DIRECTIONAL_SIDING:
            out['stochastic'] = False
        lap = lap_params(_get(spec, 'albedo', ''), tile)
        if lap is not None and sid == 'WoodSiding008':
            e = float(tile[1]) / lap[0]        # exposure (in): the set's laps land on the plan's courses
            out['uv_scale'] = (float(tile[0]) / (LAP_TEX_COURSES * e), float(tile[1]) / (LAP_TEX_COURSES * e))
        if lap is not None:
            out['lap'] = lap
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
    rows.append({'kind': 'framing', 'set': 'proc:framing', 'tint': 'procedural'})
    rows.append({'kind': 'glass', 'set': None, 'tint': 'transmission+fresnel', **GLASS_DEFAULT})
    return rows
