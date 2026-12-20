"""Lawn-edge dressing for DennGL (QB-15t, qb-rend-veg): concrete driveway + front walk,
yard ground variations and house-corner accent plants, derived at runtime from the plan
layout (veg_lib.yard.plan_layout) and the lawn polygon.  Nothing is saved; .acad files stay
byte-identical.

Both QB Sites read the same input (the scene Site and CP's lawn-spec Site carry the same
params['qb_yard'] layout and ground_poly), so the slabs the props pass draws and the bare
ground the grass breakup cuts under them always agree.  The seed comes from the footprint,
never from Site.seed (that differs between the two Sites).

Plan inches, Z up; every rect is axis-aligned (x0, y0, x1, y1).  plan() -> dict:
  front   (fx, fy) unit vector toward the street: the face with the widest garage door,
          else the biggest blocker touching the house that no door opens onto (a patio
          or deck outside a door is the back yard), else the face with an entry door
          (one not onto a patio / deck first), else (0, -1)
  street  plan coordinate along front where the slabs stop (setback, clipped to the lawn)
  drive   rect or None: the drawn drive/slab extended to the street, else one in front of
          the garage door, else 12 ft at one end of the front (skipped when nothing fits)
  drive_drawn  True when the drive comes from a drawn blocker (its z is the drawn slab's);
          drawn = that blocker's rect (the props pass only adds the part beyond it)
  walks   [rect]: 3.5 ft walk out from the front entry door (else the widest free front
          stretch), then over to the drive (L); skipped when it would cross a building
  sidewalk rect or absent: 4 ft public sidewalk along the street across the lawn
  accents [(x, y, kind)]: 2-3 house-corner accent plants ('sago', 'fountain')
  patches [(x, y, r, kind)]: ground variations ('sandy', 'lush', 'weedy')
"""
from __future__ import annotations

import math
import zlib

import numpy as np

FT = 12.0
DRIVE_W = 12 * FT              # synthesized drive (no drawn one)
DRIVE_SETBACK = 28 * FT        # front face -> street edge (typical FL front setback)
STREET_MARGIN = 1.5 * FT       # slabs stop this short of the lawn edge
MIN_RUN = 8 * FT               # shorter than this: no drive / walk extension
WALK_W = 3.5 * FT
WALK_OUT = 6 * FT              # straight run out from the door before the turn
WALK_GAP = 6.0                 # walk / drive clear of the house face
SIDEWALK_W = 4 * FT            # public sidewalk parallel to the street
SIDEWALK_STRIP = 3 * FT        # grass strip between the sidewalk and the street edge
SIDEWALK_SETBACK = 16 * FT     # the sidewalk only where the front yard is at least this deep
ACCENT_OUT = 5 * FT            # accent plant from the corner, both axes (outside the 42 in beds)
ACCENT_MAX = 3
TOUCH = 3 * FT                 # a blocker this close to the house is its drive / slab
PATCH_KINDS = ('sandy', 'lush', 'weedy')


def _union(rects):
    return (min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects))


def _span(r, ax):
    v = [r[0] * ax[0] + r[1] * ax[1], r[2] * ax[0] + r[1] * ax[1], r[0] * ax[0] + r[3] * ax[1], r[2] * ax[0] + r[3] * ax[1]]
    return min(v), max(v)


def _rect(f, s, fa, fb, sa, sb):
    """Axis-aligned rect for f-range [fa, fb] x s-range [sa, sb] (f, s axis-aligned units)."""
    pts = [np.asarray(f) * u + np.asarray(s) * v for u in (fa, fb) for v in (sa, sb)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return (float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys)))


def _gap(a, b):
    dx = max(a[0] - b[2], b[0] - a[2], 0.0)
    dy = max(a[1] - b[3], b[1] - a[3], 0.0)
    return math.hypot(dx, dy)


def _hit(r, rects, pad=0.0):
    return any(r[0] < o[2] + pad and o[0] - pad < r[2] and r[1] < o[3] + pad and o[1] - pad < r[3] for o in rects)


def _in_poly(x, y, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / ((y1 - y0) or 1e-12):
            inside = not inside
    return inside


def seed_of(hb):
    return zlib.crc32(('%.0f,%.0f,%.0f,%.0f' % tuple(hb)).encode()) & 0xFFFFFFFF


MIN_HOUSE_FT2 = 150.0          # footprints smaller than this get no drive / walk / sidewalk
DIRS = ((0.0, -1.0), (1.0, 0.0), (0.0, 1.0), (-1.0, 0.0))
DOOR_ON_FACE = 12.0            # a door leaf within this of the front-most face is on it
GARAGE_DOOR_W = 7 * FT         # a door at least this wide is a garage / overhead door


def _face(rects, f, sa, sb, default):
    """Front-most extent along f of the rects whose lateral span overlaps [sa, sb]."""
    s = (-f[1], f[0])
    best = None
    for r in rects:
        a, b = _span(r, s)
        if a < sb and sa < b:
            v = _span(r, f)[1]
            best = v if best is None else max(best, v)
    return default if best is None else best


def front_doors(rects, doors, f):
    """Door leaves on the street-facing faces for direction f: [(s0, s1, width)]."""
    s = (-f[1], f[0])
    out = []
    for d in doors:
        s0, s1 = _span(d, s)
        f0, f1 = _span(d, f)
        if s1 - s0 < 18.0 or s1 - s0 < (f1 - f0) * 2:      # a leaf seen edge-on: not on this face
            continue
        face = _face(rects, f, s0, s1, None)
        if face is not None and abs((f0 + f1) / 2 - face) <= DOOR_ON_FACE:
            out.append((s0, s1, s1 - s0))
    return sorted(out)


def side_entry(rects, doors, blockers, f):
    """A-frame walk bug 6 / carry-over B9: the entry door on a side face (perpendicular to
    the street direction f) when the front face has none: (sgn, door rect, n) with n the
    side's outward unit vector (sgn * s). The one nearest the street wins; garage-size
    doors and doors onto a patio / deck (blockers) are not entries. None when none."""
    s = (-f[1], f[0])
    best = None
    for sgn in (1.0, -1.0):
        n = (sgn * s[0], sgn * s[1])
        lat = (-n[1], n[0])
        for d in doors:
            s0, s1 = _span(d, lat)
            f0, f1 = _span(d, n)
            if s1 - s0 < 18.0 or s1 - s0 < (f1 - f0) * 2 or s1 - s0 >= GARAGE_DOOR_W:
                continue
            face = _face(rects, n, s0, s1, None)
            if face is None or abs((f0 + f1) / 2 - face) > DOOR_ON_FACE:
                continue
            if any(_gap(d, b) <= DOOR_ON_FACE for b in blockers):
                continue
            c = sum(_span(d, f)) / 2.0
            if best is None or c > best[0]:
                best = (c, sgn, d, n)
    return None if best is None else best[1:]


def _reach(rects, n, f, lo, hi):
    """How far the buildings reach along n over the f-range [lo, hi]."""
    best = None
    for r in rects:
        a, b = _span(r, f)
        if a < hi and lo < b:
            v = _span(r, n)[1]
            best = v if best is None else max(best, v)
    return best


def _side_walk(rects, f, s, sgn, d, n, drive, street):
    """Walk legs from a side entry door: out from the door, then along the side of the
    house toward the street, onto the drive (or over to it, or on to the street)."""
    c = sum(_span(d, f)) / 2.0
    lat = (-n[1], n[0])
    face = _face(rects, n, *_span(d, lat), None)
    hf1 = max(_span(r, f)[1] for r in rects)
    o = _reach(rects, n, f, c - WALK_W / 2, hf1 + 1.0)
    if face is None or o is None:
        return []
    lane0 = max(o, face) + WALK_GAP + 2 * FT
    lane1 = lane0 + WALK_W

    def leg(fa, fb, na, nb):
        a, b = sorted((sgn * na, sgn * nb))
        return _rect(f, s, fa, fb, a, b)

    w0, w1 = c - WALK_W / 2, c + WALK_W / 2
    legs = [leg(w0, w1, face + WALK_GAP, lane1)]              # out of the door
    if drive is not None:
        d0, d1 = _span(drive, s)
        df0, df1 = _span(drive, f)
        la, lb = sorted((sgn * lane0, sgn * lane1))
        if la < d1 and d0 < lb:                                # the lane runs onto the drive
            legs.append(leg(w0, df0 + 1 * FT, lane0, lane1))
        else:
            turn = min(max(hf1 + WALK_GAP + WALK_OUT, df0 + WALK_W), df1)
            if turn - w0 < 2 * FT:
                return []
            legs.append(leg(w0, turn, lane0, lane1))
            ta, tb = (lb, d0) if lb <= d0 else (d1, la)       # over to the drive
            if tb - ta > 0:
                legs.append(_rect(f, s, turn - WALK_W, turn, ta, tb))
    elif street - w0 >= MIN_RUN:
        legs.append(leg(w0, street, lane0, lane1))             # on to the street
    else:
        return []
    return legs


def _hint_dir(hint):
    """The plan's street-side hint snapped to one of DIRS (None when there is none)."""
    try:
        hx, hy = float(hint[0]), float(hint[1])
    except (TypeError, ValueError, IndexError):
        return None
    if abs(hx) + abs(hy) < 0.5:
        return None
    return max(DIRS, key=lambda f: f[0] * hx + f[1] * hy)


def _front(hb, blockers, rects=(), doors=(), paved=None, hint=None):
    """Toward the street (Colonial walk bug 9: the walk went to the rear patio): the face
    with the widest garage door; else the biggest blocker touching the house that no door
    opens onto (a drawn drive; a patio or deck outside a door is the back yard); else the
    plan's front entry side (hint, H-plan walk bug 1: a rear deck and a front porch both had
    doors onto them and the deck side won); else the face with an entry door, a door not
    onto a patio / deck first; else (0, -1)."""
    def onto(d, b):
        return _gap(d, b) <= DOOR_ON_FACE

    if doors:
        best = None
        for f in DIRS:
            ds = [d for d in front_doors(rects, doors, f) if d[2] >= GARAGE_DOOR_W]
            if ds and (best is None or max(d[2] for d in ds) > best[0]):
                best = (max(d[2] for d in ds), f)
        if best is not None:
            return best[1]
    near = [b for b in blockers if _gap(b, hb) <= TOUCH
            and not any(onto(d, b) for d in doors)]
    if paved is not None and doors:
        # Duplex walk bug 2: only a flat paved blocker can be a drawn drive. A raised rear
        # deck no door opens onto (a U-plan's deck off the back units) turned the street
        # side to the rear: the mailbox and sidewalk landed in the Rear elevation.
        flat = [tuple(map(float, p)) for p in paved]
        near = [b for b in near if any(max(abs(b[k] - p[k]) for k in range(4)) <= 3.0
                                       for p in flat)]
    if near:
        big = max(near, key=lambda r: ((r[2] - r[0]) * (r[3] - r[1]), r))
        cx, cy = (hb[0] + hb[2]) / 2, (hb[1] + hb[3]) / 2
        dx, dy = (big[0] + big[2]) / 2 - cx, (big[1] + big[3]) / 2 - cy
        if abs(dx) > abs(dy):
            return (1.0 if dx > 0 else -1.0, 0.0)
        return (0.0, 1.0 if dy > 0 else -1.0)
    hd = _hint_dir(hint) if hint is not None else None
    if hd is not None:
        return hd
    if doors:
        best = None
        for f in DIRS:
            fd = front_doors(rects, doors, f)
            if not fd:
                continue
            s = (-f[1], f[0])
            # front_doors gives lateral spans; a door onto a blocker is a patio / deck door
            on_face = [d for d in doors if any(abs(_span(d, s)[0] - e[0]) < 0.5 and abs(_span(d, s)[1] - e[1]) < 0.5 for e in fd)]
            free = [d for d in on_face if not any(onto(d, b) for b in blockers)]
            # Duplex walk bug 2: equal widths -> the face with more free entries (a duplex's
            # two front doors beat one side door)
            score = (1 if free else 0, max(e[2] for e in fd), len(free))
            if best is None or score > best[0]:
                best = (score, f)
        if best is not None:
            return best[1]
    return (0.0, -1.0)


def _clear(r, rects, blockers, allow=()):
    """r touches no building rect and no blocker (except the ones in `allow`)."""
    return not _hit(r, rects, -0.5) and not _hit(r, [b for b in blockers if b not in allow], -2.5)



def _connect_east_sidewalk_to_portal_landing(layout, out, f, drive, rects):
    """Pueblo Revival Adobe walk #40: the east sidewalk runs north from the
    driveway past the front portal stair landing and ends in grass.  Add a walk
    along the north edge of the driveway from that landing pad to the sidewalk.

    The landing pad's outer edge is the foundation grade rect that reaches east
    of the house.  Only that layout matches: front +x, a drive, a sidewalk, and
    a foundation that sticks out east of the east wall by the stair run plus the
    pad (60-90 in)."""
    if drive is None or not out.get('sidewalk') or f[0] < 0.5:
        return
    hb = _union(rects)
    house_east = hb[2]
    pads = []
    for g in layout.get('grade') or ():
        g = tuple(map(float, g))
        stick = g[2] - house_east
        if 60.0 <= stick <= 90.0 and g[0] < house_east - 12.0:
            pads.append(g)
    if len(pads) != 1:
        return
    pad_outer = pads[0][2]
    pad_west = pad_outer - 36.0
    sw = tuple(map(float, out['sidewalk']))
    d = tuple(map(float, drive))
    y_drive_n = d[3]
    y0 = y_drive_n - 2.0
    y1 = y_drive_n + WALK_W
    x0 = pad_west
    x1 = sw[0]
    if x1 - x0 < WALK_W:
        return
    conn = (x0, y0, x1, y1)
    if _hit(conn, rects, -0.5):
        return
    out['walks'] = list(out['walks']) + [conn]


def plan(layout, lawn):
    """Hardscape + lawn-edge dressing for a plan layout (see module doc); None without one.
    Works from the plan rects alone (any footprint made of wall / room rects, several
    buildings, tiny or huge); anything that does not fit is skipped, never forced."""
    if not layout:
        return None
    rects = [tuple(map(float, r)) for r in list(layout.get('walls') or []) + list(layout.get('rooms') or [])]
    rects = [r for r in rects if r[2] > r[0] and r[3] > r[1]]
    if not rects:
        return None
    blockers = [tuple(map(float, r)) for r in layout.get('blockers') or []]
    doors = [tuple(map(float, r)) for r in layout.get('doors') or []]
    hb = _union(rects)
    f = _front(hb, blockers, rects, doors,
               paved=layout.get('paved') if 'paved' in layout else None,
               hint=layout.get('front'))
    s = (-f[1], f[0])
    seed = seed_of(hb)
    rng = np.random.default_rng(seed)
    hs0, hs1 = _span(hb, s)
    hf0, hf1 = _span(hb, f)

    def face(sa, sb):
        return _face(rects, f, sa, sb, hf1)

    poly = [tuple(map(float, p)) for p in (lawn or [])]
    if len(poly) < 3:
        poly = []
    lf = max(p[0] * f[0] + p[1] * f[1] for p in poly) if poly else hf1 + DRIVE_SETBACK + STREET_MARGIN
    street = min(hf1 + DRIVE_SETBACK, lf - STREET_MARGIN)
    out = {'front': f, 'street': float(street), 'drive': None, 'drive_drawn': False,
           'walks': [], 'accents': [], 'patches': [], 'seed': int(seed)}
    if (hb[2] - hb[0]) * (hb[3] - hb[1]) < MIN_HOUSE_FT2 * FT * FT:
        out['skip'] = 'tiny'              # a shed / pump house: no drive, walk or sidewalk
    fd = front_doors(rects, doors, f)
    garage = max((d for d in fd if d[2] >= GARAGE_DOOR_W), key=lambda d: (d[2], d), default=None)

    # driveway: the drawn one (the biggest paved blocker touching the house) runs on to the
    # street; a raised porch / deck (not paved) never counts.  Else one in front of the
    # garage door, else 12 ft at one end of the front.
    paved = [tuple(map(float, r)) for r in layout.get('paved') or []]
    # Colonial walk bug 9: a patio a door opens onto, or a slab behind the house, is not
    # the drive (the walk and drive went to the rear patio).
    near = [b for b in paved if _gap(b, hb) <= TOUCH
            and not any(_gap(d, b) <= DOOR_ON_FACE for d in doors)
            and sum(_span(b, f)) > hf0 + hf1]
    big = max(near, key=lambda r: ((r[2] - r[0]) * (r[3] - r[1]), r)) if near else None
    drive = None
    if big is not None and not out.get('skip'):
        ds0, ds1 = _span(big, s)
        ds0, ds1 = ds0 + 2.0, ds1 - 2.0                   # plan_layout pads blockers 2 in
        df0, df1 = _span(big, f)
        if ds1 - ds0 >= 6 * FT:
            street = max(street, min(df1 - 2.0, lf - STREET_MARGIN))   # a long drawn drive sets it
            out['street'] = float(street)
            far = max(df1 - 2.0, street)
            cand = _rect(f, s, df0 + 2.0, far, ds0, ds1)
            if not _hit(cand, rects, -0.5):
                drive = cand
                out['drive_drawn'] = True
                out['drawn'] = (big[0] + 2.0, big[1] + 2.0, big[2] - 2.0, big[3] - 2.0)
    if drive is None and big is None and not out.get('skip'):
        tries = []
        if garage is not None:
            c, w = (garage[0] + garage[1]) / 2, max(garage[2] + 2 * FT, DRIVE_W)
            tries.append((c - w / 2, c + w / 2))
        sign = 1.0 if seed & 1 else -1.0
        for sg in (sign, -sign):
            tries.append((hs1 - 2 * FT - DRIVE_W, hs1 - 2 * FT) if sg > 0 else (hs0 + 2 * FT, hs0 + 2 * FT + DRIVE_W))
        # A-frame walk bug 6: a drive laid at one end of the front never covers the entry
        # door (the walk then had no door to start from and stubbed into a blank wall).
        ent = [e for e in fd if e[2] < GARAGE_DOOR_W]
        tries = tries[:1 if garage is not None else 0] + [
            (sa, sb) for sa, sb in tries[1 if garage is not None else 0:]
            if not any(e[0] < sb + 6.0 and sa - 6.0 < e[1] for e in ent)]
        for sa, sb in tries:
            fa = face(sa, sb) + WALK_GAP
            if street - fa < MIN_RUN:
                continue
            cand = _rect(f, s, fa, street, sa, sb)
            # Shouse walk #41 bug 1: the Quick 3D auto apron / walk (part 'site') is not a
            # drawn obstacle. On the Shouse it is the brown apron in front of the 16 ft
            # garage door, and counting it blocked the drive there, so the drive landed in
            # front of the east porch stairs. It stays a blocker for beds and walks.
            auto = {tuple(map(float, r)) for r in layout.get('auto_site') or []}
            if _clear(cand, rects, [b for b in blockers if b not in auto]):
                drive = cand
                break
    out['drive'] = drive
    allow = (big,) if big is not None else ()

    # front walk: from the front entry door (else the middle of the widest front stretch clear
    # of the drive) out, then over to the drive (L), or straight to the street without one
    d0 = d1 = None
    if drive is not None:
        d0, d1 = _span(drive, s)
    entries = [d for d in fd if d[2] < GARAGE_DOOR_W and (d0 is None or d[1] < d0 - 6.0 or d[0] > d1 + 6.0)]
    sws = []
    if entries:
        e = max(entries, key=lambda d: (d[2], -abs((d[0] + d[1]) / 2 - (hs0 + hs1) / 2)))
        sws.append((e[0] + e[1]) / 2)
    elif doors and not any(d[2] < GARAGE_DOOR_W for d in fd):
        # A-frame walk bug 6 / carry-over B9: no entry door on the front face. The walk
        # goes to the real entry door on a side (out of the door, along the side of the
        # house, onto or over to the drive) and never dead-ends at a blank front wall.
        se = side_entry(rects, doors, blockers, f)
        if se is not None and not out.get('skip'):
            legs = _side_walk(rects, f, s, se[0], se[1], se[2], drive, street)
            if legs and all(_clear(w, rects, blockers, allow) for w in legs):
                out['walks'] = legs
                out['walk_door'] = tuple(se[1])
        sws = None                                   # no stub walk into a blank wall
    elif any(d[2] < GARAGE_DOOR_W for d in fd):
        sws = None          # the front entry opens beside the drive: no stub to a blank wall
    free = [(hs0 + 1 * FT, hs1 - 1 * FT)]
    if drive is not None:
        free = [(a, min(b, d0 - 1 * FT)) for a, b in free] + [(max(a, d1 + 1 * FT), b) for a, b in free]
    free = [(a, b) for a, b in free if b - a >= WALK_W + 2 * FT]
    if free and sws is not None:
        a, b = max(free, key=lambda ab: (ab[1] - ab[0], ab))
        sws.append((a + b) / 2)
    for sw in sws or ():
        w0, w1 = sw - WALK_W / 2, sw + WALK_W / 2
        f0 = face(w0, w1) + WALK_GAP
        walks = []
        if drive is not None:
            ta, tb = (w1, d0) if sw < d0 else (d1, w0)          # lateral run to the drive
            turn = max(f0 + WALK_OUT, face(ta, tb) + WALK_GAP + WALK_W)
            df0, df1 = _span(drive, f)
            turn = min(max(turn, df0 + WALK_W), df1)
            if turn - f0 >= 2 * FT and tb - ta > 0:
                walks = [_rect(f, s, f0, turn, w0, w1), _rect(f, s, turn - WALK_W, turn, ta, tb)]
        elif street - f0 >= MIN_RUN and not out.get('skip'):
            walks = [_rect(f, s, f0, street, w0, w1)]           # no drive: straight to the street
        if walks and all(_clear(w, rects, blockers, allow) for w in walks):
            out['walks'] = walks
            break

    # public sidewalk along the street, across the lawn (the drive crosses it); only when the
    # front yard is deep enough and no building or blocker is in its way
    if poly and street - hf1 >= SIDEWALK_SETBACK and not out.get('skip'):
        ls0 = min(p[0] * s[0] + p[1] * s[1] for p in poly)
        ls1 = max(p[0] * s[0] + p[1] * s[1] for p in poly)
        f1 = street - SIDEWALK_STRIP
        cand = _rect(f, s, f1 - SIDEWALK_W, f1, ls0 + 1.0, ls1 - 1.0)
        if _clear(cand, rects, blockers, allow):
            out['sidewalk'] = cand
    # Pueblo walk #40: join the east sidewalk to the front portal stair landing.
    _connect_east_sidewalk_to_portal_landing(layout, out, f, drive, rects)
    slabs = ([drive] if drive is not None else []) + out['walks'] + ([out['sidewalk']] if out.get('sidewalk') else [])

    # accent plants: outer corners of the building rects (front corners first, then the back
    # corner away from the drive), each clear of every building, blocker, slab and bed depth
    dside = 0.0
    if drive is not None:
        dside = 1.0 if (d0 + d1) / 2 > (hs0 + hs1) / 2 else -1.0
    cands = []
    for sc, ss in ((hs0, -1.0), (hs1, 1.0)):
        lo, hi = (sc, sc + 2 * FT) if ss < 0 else (sc - 2 * FT, sc)
        cands.append((face(lo, hi) + ACCENT_OUT, sc + ss * ACCENT_OUT, 'sago'))
    back_s = hs0 if dside >= 0 else hs1
    cands.append((hf0 - ACCENT_OUT, back_s + (-1.0 if back_s == hs0 else 1.0) * ACCENT_OUT, 'fountain'))
    for fu, sv, kind in cands:
        p = np.asarray(f) * fu + np.asarray(s) * sv
        x, y = float(p[0]), float(p[1])
        box = (x - 24.0, y - 24.0, x + 24.0, y + 24.0)
        if _hit(box, slabs, 1 * FT) or _hit(box, blockers) or _hit(box, rects, 2 * FT):
            continue
        if poly and not _in_poly(x, y, poly):
            continue
        out['accents'].append((x, y, kind))
        if len(out['accents']) >= ACCENT_MAX:
            break

    # ground variations: one sandy thin patch, one lush patch, one weedy unmowed patch in the
    # open lawn (>= 14 ft from every building, off slabs / blockers), radii scale with the lawn
    if poly:
        P = np.asarray(poly, 'f8')
        bx0, by0 = P.min(0)
        bx1, by1 = P.max(0)
        span = min(bx1 - bx0, by1 - by0)
        if span >= 40 * FT:
            for kind in PATCH_KINDS:
                for _try in range(24):
                    x = float(rng.uniform(bx0 + 10 * FT, bx1 - 10 * FT))
                    y = float(rng.uniform(by0 + 10 * FT, by1 - 10 * FT))
                    r = float(rng.uniform(7, 13)) * FT * min(1.0, span / (100 * FT))
                    if min(_gap((x, y, x, y), q) for q in rects) < 14 * FT + r * 0.5:
                        continue
                    if _hit((x - r * 0.6, y - r * 0.6, x + r * 0.6, y + r * 0.6), slabs + blockers):
                        continue
                    if not _in_poly(x, y, poly):
                        continue
                    if any(math.hypot(x - px, y - py) < r + pr + 4 * FT for px, py, pr, _k in out['patches']):
                        continue
                    out['patches'].append((x, y, r, kind))
                    break
    return out

BED_SLAB_GAP = 6.0              # bed end clear of a drive / walk edge
BED_PIECE_MIN = 4 * FT


def slabs(hard):
    if not hard:
        return []
    return (([tuple(hard['drive'])] if hard.get('drive') else []) + [tuple(w) for w in hard.get('walks') or ()]
            + ([tuple(hard['sidewalk'])] if hard.get('sidewalk') else []))


def _split_oriented(bd, sl):
    """An oriented (angled-wall) bed cut where a drive / walk crosses it: the slab rect's extent
    along the bed's wall axis (plus BED_SLAB_GAP) is removed; pieces under BED_PIECE_MIN go."""
    from .yard import Bed, _sat_overlap, _rect_poly
    a, b, n = bd.a, bd.b, bd.n
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    if L < 1e-6:
        return []
    u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
    cuts = []
    for r in sl:
        R = _rect_poly(r)
        if not _sat_overlap(bd.poly, R):
            continue
        ss = [(x - a[0]) * u[0] + (y - a[1]) * u[1] for x, y in R]
        cuts.append((min(ss) - BED_SLAB_GAP, max(ss) + BED_SLAB_GAP))
    if not cuts:
        return [bd]
    pieces = [(0.0, L)]
    for c0, c1 in sorted(cuts):
        nxt = []
        for p0, p1 in pieces:
            if c1 <= p0 or c0 >= p1:
                nxt.append((p0, p1))
                continue
            if c0 > p0:
                nxt.append((p0, c0))
            if p1 > c1:
                nxt.append((c1, p1))
        pieces = nxt
    out = []
    D = max(abs((p[0] - a[0]) * n[0] + (p[1] - a[1]) * n[1]) for p in bd.poly)
    for p0, p1 in pieces:
        if p1 - p0 < BED_PIECE_MIN:
            continue
        pa = (a[0] + u[0] * p0, a[1] + u[1] * p0)
        pb = (a[0] + u[0] * p1, a[1] + u[1] * p1)
        q = (pa, pb, (pb[0] + n[0] * D, pb[1] + n[1] * D), (pa[0] + n[0] * D, pa[1] + n[1] * D))
        xs, ys = [x for x, _y in q], [y for _x, y in q]
        out.append(Bed((min(xs), min(ys), max(xs), max(ys)), pa, pb, n, q))
    return out


def split_beds(beds, hard):
    """Foundation beds cut around the drive / walk (they cross a bed where they meet the
    house); pieces shorter than 4 ft are dropped.  Same yard.Bed type, same order."""
    sl = slabs(hard)
    if not sl or not beds:
        return list(beds or ())
    from .yard import Bed
    out = []
    for bd in beds:
        if getattr(bd, 'poly', None):
            out.extend(_split_oriented(bd, sl))
            continue
        x0, y0, x1, y1 = bd.rect
        horiz = abs(bd.n[1]) > 0.5                     # wall runs along x
        lo, hi = (x0, x1) if horiz else (y0, y1)
        cuts = []
        for r in sl:
            if horiz and r[1] < y1 and y0 < r[3] and r[0] < x1 and x0 < r[2]:
                cuts.append((r[0] - BED_SLAB_GAP, r[2] + BED_SLAB_GAP))
            elif not horiz and r[0] < x1 and x0 < r[2] and r[1] < y1 and y0 < r[3]:
                cuts.append((r[1] - BED_SLAB_GAP, r[3] + BED_SLAB_GAP))
        if not cuts:
            out.append(bd)
            continue
        pieces = [(lo, hi)]
        for c0, c1 in sorted(cuts):
            nxt = []
            for a, b in pieces:
                if c1 <= a or c0 >= b:
                    nxt.append((a, b))
                    continue
                if c0 - a > 0:
                    nxt.append((a, c0))
                if b - c1 > 0:
                    nxt.append((c1, b))
            pieces = nxt
        for a, b in pieces:
            if b - a < BED_PIECE_MIN:
                continue
            if horiz:
                rect = (a, y0, b, y1)
                wy = bd.a[1]
                pa, pb = ((a, wy), (b, wy)) if bd.b[0] >= bd.a[0] else ((b, wy), (a, wy))
            else:
                rect = (x0, a, x1, b)
                wx = bd.a[0]
                pa, pb = ((wx, a), (wx, b)) if bd.b[1] >= bd.a[1] else ((wx, b), (wx, a))
            out.append(Bed(rect=tuple(float(v) for v in rect), a=pa, b=pb, n=bd.n))
    return out
