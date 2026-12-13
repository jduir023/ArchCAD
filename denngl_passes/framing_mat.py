"""Framing member materials for DennGL (CP r12; the hook for CQ's framing members).

CQ's framing generators tag each member with a framing tag (TAGS below: tji_flange, tji_web, osb_rim,
lvl, lumber / fir / spf, pt / pt_incised).  This module turns a tag into a material key and a
MaterialSpec, gives every member a deterministic per-piece seed, and writes member-axis UVs (no
stretching on long members, end grain on the cut faces).  The look is procedural (shaders/material.glsl
proc_framing, u_proc 3, u_frame): no texture files, no reference images, no logos or brand names.
Pure Python (scene3d is imported only by material_spec): no Qt at import, no GL, no network.

Vertex contract (scene3d STRIDE_F 14 rows, Quick frame x, z, -y):
  tangent  = the member axis (unit) on all six faces; on a cut end the normal runs along it, which
             the shader reads as end grain;
  binormal = across the face, length 1 + seed (seed = piece_seed(member_id), 0 .. 63/64); the per-piece
             colour / grain / knot offset rides on it (sample_surface only uses its sign);
  uv       = inches: side faces (along the member from origin, across from its centre line), cut ends
             (across the width b1, across the depth b2, from the centre line).
Member frame (same rule in the shader, fr_frame): a = axis, b2 = world up made square to a (world x for a
near-vertical member), b1 = b2 x a.
"""
from __future__ import annotations

import math
import zlib

KIND = 'framing'
TAGS = ('tji_flange', 'tji_web', 'osb_rim', 'lvl', 'lumber', 'fir', 'spf', 'pt', 'pt_incised')
ALIASES = {
    'flange': 'tji_flange', 'tji': 'tji_flange', 'i_joist_flange': 'tji_flange',
    'web': 'tji_web', 'osb_web': 'tji_web', 'i_joist_web': 'tji_web',
    'rim': 'osb_rim', 'osb': 'osb_rim', 'rim_board': 'osb_rim', 'osb_rim_board': 'osb_rim',
    'lvl_rim': 'lvl', 'lvl_header': 'lvl', 'lvl_beam': 'lvl',
    'df': 'fir', 'douglas_fir': 'fir', 'hem_fir': 'fir', 'dfl': 'fir',
    'spruce': 'spf', 'spruce_pine_fir': 'spf',
    'dimensional': 'lumber', 'sawn': 'lumber', 'stick': 'lumber',
    'treated': 'pt', 'pressure_treated': 'pt', 'pt_skirt': 'pt', 'skirt': 'pt',
    'pt_post': 'pt_incised', 'embed': 'pt_incised', 'pt_embed': 'pt_incised', 'incised': 'pt_incised',
}
# viewer3d framing material names ('m' on a face) -> tag.  'post' (porch / deck posts, also drawn finished), 'footing'
# (a concrete pad) and 'hurricane' (steel ties) are not sawn framing and are left to the old resolver.
V3_MAT_TAG = {'stud': 'lumber', 'plate': 'lumber', 'header': 'lumber', 'roof_frame': 'lumber', 'joist': 'lumber',
              'beam': 'lumber', 'girt': 'spf', 'pole': 'pt_incised',
              'tji_flange': 'tji_flange', 'tji_web': 'tji_web', 'osb_rim': 'osb_rim', 'lvl': 'lvl'}
# CQ frame3 'part' tags that override the material: the pole-barn truss carrier bands (m 'header') and the splash
# skirt board (m 'girt') are pressure treated; the TJI / rim parts repeat their material.
V3_PART_TAG = {'carrier': 'pt', 'skirt': 'pt', 'tji_flange': 'tji_flange', 'tji_web': 'tji_web',
               'osb_rim': 'osb_rim'}

# u_frame type: 1 sawn lumber (rings, knots), 2 LVL (veneer layers), 3 OSB (strands + plain stencil), 4 PT lumber
SAWN, LVL, OSB, PT = 1, 2, 3, 4
# tag -> (base sRGB, roughness, type, species 0 SPF .. 1 fir (0.5 = per-piece mix), incised, veneer stack axis
#         (0 = b2 depth, 1 = b1 width), knots per 18 in cell)
LOOK = {
    'lumber': ('#d9bf93', 0.78, SAWN, 0.5, 0, 0, 0.40),
    'spf': ('#ddc79c', 0.78, SAWN, 0.0, 0, 0, 0.45),
    'fir': ('#d2aa7e', 0.76, SAWN, 1.0, 0, 0, 0.30),
    'tji_flange': ('#dbbd86', 0.72, LVL, 0.3, 0, 0, 0.0),
    'lvl': ('#d4b07a', 0.70, LVL, 0.6, 0, 1, 0.0),
    'tji_web': ('#d0ae78', 0.82, OSB, 0.0, 0, 1, 0.0),
    'osb_rim': ('#cca872', 0.82, OSB, 0.0, 0, 1, 0.0),
    'pt': ('#a4a77b', 0.80, PT, 0.6, 0, 0, 0.30),
    'pt_incised': ('#a4a77b', 0.80, PT, 0.6, 1, 0, 0.30),
}
SEED_STEPS = 64
TILE = (1.0, 1.0)          # uv arrive in inches (strip = tile -> u_uv_scale 1)


def canon_tag(tag):
    """Framing tag (any case, '-' or ' ' for '_', 'framing:' prefix, aliases) -> one of TAGS, or None."""
    if tag is None:
        return None
    s = str(tag).strip().lower().replace('-', '_').replace(' ', '_')
    if s.startswith(KIND + ':'):
        s = s.split(':', 2)[1]
    s = ALIASES.get(s, s)
    return s if s in LOOK else None


def is_framing_key(key):
    return str(key or '').startswith(KIND + ':') and canon_tag(str(key).split(':', 2)[1]) is not None


def _hex(c):
    s = str(c or '').strip()
    h = s.lstrip('#')
    if len(h) == 3:
        h = ''.join(ch * 2 for ch in h)
    if len(h) != 6:
        return None
    try:
        int(h, 16)
    except ValueError:
        return None
    return '#' + h.lower()


def material_key(tag, base=None):
    """'framing:<tag>' or 'framing:<tag>:#rrggbb' (a user colour over the tag's look); None for an unknown tag."""
    t = canon_tag(tag)
    if t is None:
        return None
    b = _hex(base)
    return f'{KIND}:{t}' + (f':{b}' if b else '')


def parse_key(key):
    """'framing:<tag>[:#hex]' -> (tag, base sRGB hex); (None, None) when it is not a framing key."""
    parts = str(key or '').split(':', 2)
    if len(parts) < 2 or parts[0] != KIND:
        return None, None
    t = canon_tag(parts[1])
    if t is None:
        return None, None
    return t, (_hex(parts[2]) if len(parts) > 2 else None) or LOOK[t][0]


def frame_uniform(key):
    """u_frame (type, species, incised, veneer stack axis) for a framing key; (0, 0, 0, 0) otherwise."""
    t, _ = parse_key(key)
    if t is None:
        return (0.0, 0.0, 0.0, 0.0)
    _, _, typ, sp, inc, stack, _ = LOOK[t]
    return (float(typ), float(sp), float(inc), float(stack))


def piece_seed(member_id):
    """Deterministic per-member seed in [0, 1) on a 1/64 grid (crc32 of repr(member_id): the same id gives the same
    colour every frame and every run; None -> 0)."""
    if member_id is None:
        return 0.0
    try:
        r = repr(member_id)
    except Exception:
        return 0.0
    h = zlib.crc32(r.encode('utf-8', 'replace')) & 0xffffffff
    h = (h ^ (h >> 16)) * 0x45d9f3b & 0xffffffff
    h ^= h >> 16
    return float(h % SEED_STEPS) / SEED_STEPS


def material_spec(key):
    """scene3d.MaterialSpec for a framing key (MaterialResolver._make hook); None when it is not a framing key."""
    t, base = parse_key(key)
    if t is None:
        return None
    from scene3d import MaterialSpec
    rough = LOOK[t][1]
    return MaterialSpec(key, base, roughness=rough, tile=TILE, specular=0.3)


def framing_material(tag, member_id=None, base=None):
    """Lookup for CQ's hook: tag (+ member id, optional user colour) -> {'tag', 'key', 'seed', 'frame', 'base',
    'roughness', 'tile'}; None for an unknown tag.  Use 'key' as the face's material key and member_id as the face's 'pid'."""
    k = material_key(tag, base)
    if k is None:
        return None
    t, b = parse_key(k)
    return {'tag': t, 'key': k, 'seed': piece_seed(member_id), 'frame': frame_uniform(k), 'base': b,
            'roughness': LOOK[t][1], 'tile': TILE}


lookup = framing_material


# ---- geometry helpers (model space, z up) -----------------------------------------------------------

def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a):
    try:
        l = math.sqrt(_dot(a, a))
    except (TypeError, ValueError):
        return None
    if not (l > 1e-9) or not math.isfinite(l):
        return None
    return (a[0] / l, a[1] / l, a[2] / l)


def member_frame(axis):
    """(a, b1, b2): a = axis, b2 = world up made square to a (world x when a is near vertical), b1 = b2 x a.
    The shader (fr_frame) uses the same rule, so the veneer stack axis matches.  None for a bad axis."""
    a = _unit(axis)
    if a is None:
        return None
    ref = (0.0, 0.0, 1.0) if abs(a[2]) < 0.9 else (1.0, 0.0, 0.0)
    d = _dot(ref, a)
    b2 = _unit((ref[0] - a[0] * d, ref[1] - a[1] * d, ref[2] - a[2] * d))
    b1 = _cross(b2, a)
    return a, b1, b2


def _longest_edge(vs):
    best, e = 0.0, None
    for i in range(len(vs)):
        d = _sub(vs[(i + 1) % len(vs)], vs[i])
        l2 = _dot(d, d)
        if l2 > best:
            best, e = l2, d
    return e


def _q(v):
    import quick_frame as _qf
    return _qf.to_quick(v)


def face_rows(vs, n, axis=None, member_id=None, origin=None):
    """STRIDE_F rows (front side) for one framing polygon; see the module doc for the contract.  axis None ->
    the polygon's longest edge (no end grain then); origin None -> world origin (uv stay continuous across
    the member's faces, end rings then sit far from the pith)."""
    n = _unit(n)
    if n is None or len(vs) < 3:
        return []
    ax = axis if axis is not None else _longest_edge(vs)
    fr = member_frame(ax) if ax is not None else None
    if fr is None:
        return []
    a, b1, b2 = fr
    o = tuple(float(x) for x in origin) if origin is not None else (0.0, 0.0, 0.0)
    seed = piece_seed(member_id)
    if abs(_dot(n, a)) > 0.7:                       # cut end: cross-section uv, end grain
        U, V, tan, bnr = b1, b2, a, b2
    else:
        d = _dot(a, n)
        ap = _unit((a[0] - n[0] * d, a[1] - n[1] * d, a[2] - n[2] * d)) or a
        w = _unit(_cross(n, ap)) or b1
        U, V, tan, bnr = ap, w, ap, w
    s = 1.0 + seed
    import quick_frame as _qf
    qn, qt, qb = _q(n), _q(tan), _q((bnr[0] * s, bnr[1] * s, bnr[2] * s))
    if _qf.FLIP_WINDING:                            # plan -> world is a reflection: keep b along +v
        qt = (-qt[0], -qt[1], -qt[2])               # (normal-map v axis) and flip the tangent, so
                                                    # b = n x t stays right-handed (as scene3d._emit)
    rows = []
    for p in vs:
        r = _sub(p, o)
        rows.append(_q(p) + qn + (_dot(r, U), _dot(r, V)) + qt + qb)
    return rows


def emit_face(bucket, vs, n, key=None, axis=None, member_id=None, origin=None, two_sided=True):
    """Drop-in for scene3d._emit on framing faces: same bucket rows / index layout (both sides by default, like
    _emit), member-axis uv in inches, end grain on cut ends, the piece seed on the binormal.  Returns the
    number of rows written (0 for a degenerate face)."""
    front = face_rows(vs, n, axis, member_id, origin)
    if not front:
        return 0
    rows = bucket.rows
    base = len(rows)
    rows.extend(front)
    cnt = len(front)
    idx = bucket.idx
    if two_sided:
        back = len(rows)
        rows.extend([(r[0], r[1], r[2], -r[3], -r[4], -r[5], -r[6], r[7], -r[8], -r[9], -r[10], r[11], r[12], r[13])
                     for r in front])
        import quick_frame as _qf
        for i in range(1, cnt - 1):
            if _qf.FLIP_WINDING:
                idx.extend((base, base + i + 1, base + i, back, back + i, back + i + 1))
            else:
                idx.extend((base, base + i, base + i + 1, back, back + i + 1, back + i))
    else:
        for i in range(1, cnt - 1):
            idx.extend((base, base + i, base + i + 1))
    bucket.faces += 1
    return cnt * (2 if two_sided else 1)


def member_box(p0, p1, width, depth):
    """Six outward quads (model space) of a member from p0 to p1 (centre line), width along b1, depth along b2:
    [(verts, normal, is_end)]; [] for a zero-length member."""
    fr = member_frame(_sub(p1, p0))
    if fr is None or not (width > 0 and depth > 0):
        return []
    a, b1, b2 = fr
    hw, hd = 0.5 * float(width), 0.5 * float(depth)

    def P(base, sw, sd):
        return tuple(base[i] + b1[i] * sw * hw + b2[i] * sd * hd for i in range(3))
    A = [P(p0, -1, -1), P(p0, 1, -1), P(p0, 1, 1), P(p0, -1, 1)]
    B = [P(p1, -1, -1), P(p1, 1, -1), P(p1, 1, 1), P(p1, -1, 1)]
    neg = lambda v: (-v[0], -v[1], -v[2])
    quads = [
        ([A[0], A[3], A[2], A[1]], neg(a), True),
        ([B[0], B[1], B[2], B[3]], a, True),
        ([A[0], A[1], B[1], B[0]], neg(b2), False),
        ([A[3], B[3], B[2], A[2]], b2, False),
        ([A[0], B[0], B[3], A[3]], neg(b1), False),
        ([A[1], A[2], B[2], B[1]], b1, False),
    ]
    return quads


def member_faces(p0, p1, width, depth, tag, member_id, m='joist', uid=None, lift=1, base=None):
    """viewer3d-style face dicts for one box member: {'m', 'v', 'detail': tag, 'frame_key', 'axis', 'origin', 'pid',
    'uid', 'lift'}; the hook reads frame_key / axis / origin / pid.  [] for an unknown tag or a zero-length member."""
    k = material_key(tag, base)
    if k is None:
        return []
    ax = _sub(p1, p0)
    out = []
    for vs, _n, _end in member_box(p0, p1, width, depth):
        f = {'m': m, 'v': vs, 'detail': canon_tag(tag), 'frame_key': k, 'axis': ax, 'origin': tuple(p0),
             'pid': member_id, 'lift': lift}
        if uid is not None:
            f['uid'] = uid
        out.append(f)
    return out


def emit_member(bucket, p0, p1, width, depth, member_id=None, two_sided=False):
    """Emit one box member (end grain on both cut ends) straight into a scene3d bucket; rows written."""
    total = 0
    for vs, n, _end in member_box(p0, p1, width, depth):
        total += emit_face(bucket, vs, n, axis=_sub(p1, p0), member_id=member_id, origin=p0, two_sided=two_sided)
    return total


# ---- CQ frame3 faces -> framing tag / key / member data -----------------------------------------------
# viewer3d (frame3) carries a framing member's tag only as the face dict's 'm' (material), 'part' and, for TJI / rim,
# 'kind'.  There is no member id, axis or origin on a face and no material key; this block derives them.

def face_tag(f):
    """Framing tag of one viewer3d face dict, or None (not sawn framing).  Order: an explicit 'frame_key' /
    'frame_tag' on the face, then its 'part' (V3_PART_TAG: carrier / skirt -> pt, TJI / rim parts), then its
    material 'm' (V3_MAT_TAG)."""
    try:
        k = f.get('frame_key')
        if k:
            t, _ = parse_key(k)
            if t is not None:
                return t
        t = canon_tag(f.get('frame_tag'))
        if t is not None:
            return t
        part = f.get('part')
        if part in V3_PART_TAG:
            return V3_PART_TAG[part]
        return V3_MAT_TAG.get(f.get('m'))
    except (AttributeError, TypeError):
        return None


def key_for_face(f, style='shaded'):
    """Material key ('framing:<tag>') for a framing face, or None for any other face / a non-shaded style."""
    if style != 'shaded':
        return None
    t = face_tag(f)
    if t is None:
        return None
    k = f.get('frame_key') if isinstance(f, dict) else None
    if k and is_framing_key(k):
        return k
    return material_key(t)


def _rnd(p, nd=3):
    return (round(float(p[0]), nd), round(float(p[1]), nd), round(float(p[2]), nd))


def _group_member(faces, i, tag_of):
    """Index list of the six faces (top, bottom, four sides: viewer3d _prism / _sloped_board) of the box member that
    starts at faces[i], or [i] when faces[i:i+6] is not one closed box of one tag."""
    n = len(faces)
    if i + 6 > n:
        return [i]
    t = tag_of(faces[i])
    verts = set()
    for j in range(i, i + 6):
        fj = faces[j]
        v = fj.get('v') or ()
        if len(v) != 4 or tag_of(fj) != t or fj.get('m') != faces[i].get('m') or fj.get('part') != faces[i].get('part'):
            return [i]
        verts.update(_rnd(p) for p in v)
    return list(range(i, i + 6)) if len(verts) == 8 else [i]


def _member_data(vs_all, tag):
    """(axis, origin, pid) of a member from all its vertices: axis = its longest edge, origin = the centre-line point at the
    low end, pid = a stable id from the tag, the centre and the length."""
    best, ax = 0.0, None
    for vs in vs_all:
        m = len(vs)
        for k in range(m):
            d = _sub(vs[(k + 1) % m], vs[k])
            l2 = _dot(d, d)
            if l2 > best:
                best, ax = l2, d
    a = _unit(ax) if ax is not None else None
    if a is None:
        return None, None, None
    pts = [p for vs in vs_all for p in vs]
    c = tuple(sum(p[i] for p in pts) / len(pts) for i in range(3))
    proj = [_dot(p, a) for p in pts]
    lo, hi = min(proj), max(proj)
    org = tuple(c[i] + a[i] * (lo - _dot(c, a)) for i in range(3))
    ctr = tuple(c[i] + a[i] * ((lo + hi) / 2.0 - _dot(c, a)) for i in range(3))
    pid = (tag,) + tuple(round(x, 1) for x in ctr) + (round(hi - lo, 1),)
    return a, org, pid


def annotate_faces(faces, style='shaded'):
    """Give every framing face of a viewer3d face list the data the material hook reads: 'frame_key', 'axis', 'origin',
    'pid' (set in place; faces that already have a 'frame_key' with an 'axis' are left alone).  Box members (six faces)
    share one axis / origin / pid, so the six faces agree on the piece colour and the end grain lands on the cut ends;
    a face that is not part of a closed box gets its own data (longest edge, no end grain).  Returns
    {'faces', 'members', 'loose', 'by_tag'}."""
    cnt = {'faces': 0, 'members': 0, 'loose': 0, 'by_tag': {}}
    if style != 'shaded' or not faces:
        return cnt
    n = len(faces)
    i = 0
    while i < n:
        f = faces[i]
        t = face_tag(f)
        if t is None or (f.get('frame_key') and f.get('axis') is not None):
            i += 1
            continue
        idx = _group_member(faces, i, face_tag)
        vs_all = [faces[j]['v'] for j in idx]
        a, org, pid = _member_data(vs_all, t)
        key = material_key(t)
        for j in idx:
            g = faces[j]
            g['frame_key'] = key
            if a is not None:
                g['axis'], g['origin'], g['pid'] = a, org, pid
        cnt['faces'] += len(idx)
        cnt['members' if len(idx) == 6 else 'loose'] += 1
        cnt['by_tag'][t] = cnt['by_tag'].get(t, 0) + len(idx)
        i += len(idx)
    return cnt
