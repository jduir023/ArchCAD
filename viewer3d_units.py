"""Real window and door units for the Quick 3D view (viewer3d_quick.py).

build_model(rich=True) calls opening_unit_rich() in place of the flat
Classic 3D opening unit. Everything is made of closed boxes in wall-local
coordinates: s runs along the wall, y is the offset from the wall centre line
(the outside face is at ext * half), z is up. Sizes are inches.

Windows: recessed frame, sash (double hung when tall enough), glass, outside
casing with a drip cap, a projecting sill, and an inside stool, apron and
casing. Doors follow the port1 door style (door_styles.py): interior
(six-panel), entry (panels and a top lite, lever and deadbolt), glass
(full lite), storefront (two aluminium leaves), overhead (sectional garage
door), and open (cased passage, no leaf). Hinged leaves sit on the side they
swing to, hinges on the hinge jamb, the knob on the latch side.

Material names stay inside the Classic 3D set (frame, sill, glass, door,
trim), so a rich face list still draws in Classic 3D. The ``detail`` tag
tells Quick 3D which PBR material to use. Nothing here is saved.
"""
from __future__ import annotations

import math

# Part colours that do not follow the colour preset.
WHITE_TRIM = '#f4f2ec'
INTERIOR_LEAF = '#efece4'
GARAGE_WHITE = '#eeede8'
STOREFRONT_BRONZE = '#4a443d'
HARDWARE_DARK = '#2a2a2a'
HARDWARE_NICKEL = '#b9b9b3'
THRESHOLD_ALU = '#b8b9b6'

LEAF_T = {'interior': 1.375, 'entry': 1.75, 'glass': 1.75, 'storefront': 1.75}


def _adder():
    from viewer3d import _add
    return _add


def box(faces, P, sa, sb, ya, yb, za, zb, mat, lift, detail=None, rgb=None):
    """Closed box in wall-local coordinates, outward winding."""
    add = _adder()
    sa, sb = min(sa, sb), max(sa, sb)
    ya, yb = min(ya, yb), max(ya, yb)
    za, zb = min(za, zb), max(za, zb)
    if sb - sa < 0.05 or yb - ya < 0.05 or zb - za < 0.05:
        return
    q = [
        [P(sa, ya, zb), P(sb, ya, zb), P(sb, yb, zb), P(sa, yb, zb)],   # top
        [P(sa, yb, za), P(sb, yb, za), P(sb, ya, za), P(sa, ya, za)],   # bottom
        [P(sb, yb, za), P(sa, yb, za), P(sa, yb, zb), P(sb, yb, zb)],   # +y
        [P(sa, ya, za), P(sb, ya, za), P(sb, ya, zb), P(sa, ya, zb)],   # -y
        [P(sb, ya, za), P(sb, yb, za), P(sb, yb, zb), P(sb, ya, zb)],   # +s
        [P(sa, yb, za), P(sa, ya, za), P(sa, ya, zb), P(sa, yb, zb)],   # -s
    ]
    for quad in q:
        add(faces, quad, mat, lift, detail=detail, rgb=rgb)


def pane(faces, P, sa, sb, y, za, zb, lift, detail='glass'):
    """One glass sheet (both sides drawn by the renderer)."""
    add = _adder()
    if sb - sa < 0.5 or zb - za < 0.5:
        return
    add(faces, [P(sa, y, za), P(sb, y, za), P(sb, y, zb), P(sa, y, zb)],
        'glass', lift, detail=detail)


def _depth(ext, half):
    """y at a depth d measured in from the outside face (negative = proud)."""
    return lambda d: ext * (half - d)


# ── windows ──────────────────────────────────────────────────────────────────

def window_unit(faces, P, s0, s1, oz0, oz1, ext, half, lift, wtype=None):
    Y = _depth(ext, half)
    thick = 2.0 * half
    w = s1 - s0
    h = oz1 - oz0
    cw = 3.5                                   # outside casing width
    fd0 = 0.75                                 # frame starts 3/4" in
    fd1 = max(fd0 + 1.0, min(4.5, thick - 0.25))
    fw = min(1.75, w / 6.0, h / 6.0)           # frame member width
    gd = (fd0 + fd1) / 2.0                     # glass plane depth
    # Outside casing, head trim with drip cap, projecting sill.
    # Pole metal walls skip this; J-mold is the exterior trim.
    slim = False
    try:
        from viewer3d import _POLE_SLIM_OPENINGS
        slim = bool(_POLE_SLIM_OPENINGS)
    except Exception:
        slim = False
    if not slim:
        box(faces, P, s0 - cw, s0, Y(-1.25), Y(0.0), oz0, oz1, 'trim', lift, 'casing')
        box(faces, P, s1, s1 + cw, Y(-1.25), Y(0.0), oz0, oz1, 'trim', lift, 'casing')
        box(faces, P, s0 - cw, s1 + cw, Y(-1.5), Y(0.0), oz1, oz1 + 4.5, 'trim', lift, 'casing')
        box(faces, P, s0 - cw - 0.5, s1 + cw + 0.5, Y(-2.25), Y(0.0),
            oz1 + 4.5, oz1 + 5.25, 'trim', lift, 'casing')
        box(faces, P, s0 - cw - 1.0, s1 + cw + 1.0, Y(-1.75), Y(min(fd1, thick)),
            oz0 - 1.25, oz0, 'sill', lift, 'win_sill')
    # Frame.
    for sa, sb in ((s0, s0 + fw), (s1 - fw, s1)):
        box(faces, P, sa, sb, Y(fd0), Y(fd1), oz0, oz1, 'frame', lift, 'win_frame')
    box(faces, P, s0, s1, Y(fd0), Y(fd1), oz1 - fw, oz1, 'frame', lift, 'win_frame')
    box(faces, P, s0, s1, Y(fd0), Y(fd1), oz0, oz0 + fw, 'frame', lift, 'win_frame')
    # Sash: double hung when the window is taller than it is wide-ish.
    a0, a1 = s0 + fw, s1 - fw
    b0, b1 = oz0 + fw, oz1 - fw
    sw = min(1.5, (a1 - a0) / 6.0)
    # Cape Cod walk bug 3: the window type (Style... / Properties) picks the sash:
    # double hung = a meeting rail across, slider / casement = a stile up the middle,
    # picture / awning = one light. Auto keeps the old rule (tall ones double hung).
    wt = str(wtype or 'auto')
    if wt == 'auto':
        double = h >= 30.0 and h >= 0.8 * w
    else:
        double = wt == 'double_hung'
    stile = wt in ('slider', 'casement') and (a1 - a0) > 8.0
    rails = [(b0, b0 + sw * 1.6), (b1 - sw, b1)]
    if double:
        mid = (b0 + b1) / 2.0
        rails.append((mid - sw, mid + sw))
    if wt == 'awning':
        rails.append((b1 - (b1 - b0) * 0.35 - sw, b1 - (b1 - b0) * 0.35 + sw))
    for za, zb in rails:
        box(faces, P, a0, a1, Y(gd - 0.7), Y(gd + 0.7), za, zb, 'frame', lift, 'win_sash')
    stiles = [(a0, a0 + sw), (a1 - sw, a1)]
    if stile:
        cm = (a0 + a1) / 2.0
        stiles.append((cm - sw, cm + sw))
    for sa, sb in stiles:
        box(faces, P, sa, sb, Y(gd - 0.7), Y(gd + 0.7), b0, b1, 'frame', lift, 'win_sash')
    pane(faces, P, a0 + sw * 0.5, a1 - sw * 0.5, Y(gd), b0 + sw * 0.5, b1 - sw * 0.5, lift)
    # Inside: stool, apron, casing (not on slim pole-metal openings).
    if not slim:
        box(faces, P, s0 - 3.0, s1 + 3.0, Y(thick - 1.0), Y(thick + 1.0),
            oz0 - 0.75, oz0, 'trim', lift, 'stool')
        box(faces, P, s0 - 2.5, s1 + 2.5, Y(thick), Y(thick + 0.5),
            oz0 - 3.75, oz0 - 0.75, 'trim', lift, 'casing')
        ci = 2.5
        box(faces, P, s0 - ci, s0, Y(thick), Y(thick + 0.5), oz0, oz1 + ci, 'trim', lift, 'casing')
        box(faces, P, s1, s1 + ci, Y(thick), Y(thick + 0.5), oz0, oz1 + ci, 'trim', lift, 'casing')
        box(faces, P, s0, s1, Y(thick), Y(thick + 0.5), oz1, oz1 + ci, 'trim', lift, 'casing')


# ── doors ────────────────────────────────────────────────────────────────────

def _local_axes(P):
    o = P(0.0, 0.0, 0.0)
    u = P(1.0, 0.0, 0.0)
    n = P(0.0, 1.0, 0.0)
    return o, (u[0] - o[0], u[1] - o[1]), (n[0] - o[0], n[1] - o[1])


def hinge_and_side(P, s0, s1, op):
    """(hinge s, swing side sign along +y) from the door item's plan data."""
    o, u, n = _local_axes(P)
    hx, hy = op.get('hinge_xy') or P(s0, 0.0, 0.0)[:2]
    s_h = (hx - o[0]) * u[0] + (hy - o[1]) * u[1]
    hinge = s0 if abs(s_h - s0) <= abs(s_h - s1) else s1
    vx, vy = op.get('swing_vec') or (n[0], n[1])
    side = 1.0 if (vx * n[0] + vy * n[1]) >= 0.0 else -1.0
    return hinge, side


def _casings(faces, P, s0, s1, oz0, oz1, ext, half, lift, style):
    Y = _depth(ext, half)
    thick = 2.0 * half
    cw = 4.5 if style == 'overhead' else 3.5
    slim = False
    try:
        from viewer3d import _POLE_SLIM_OPENINGS
        slim = bool(_POLE_SLIM_OPENINGS)
    except Exception:
        slim = False
    if slim:
        return
    box(faces, P, s0 - cw, s0, Y(-1.25), Y(0.0), oz0, oz1, 'trim', lift, 'casing')
    box(faces, P, s1, s1 + cw, Y(-1.25), Y(0.0), oz0, oz1, 'trim', lift, 'casing')
    box(faces, P, s0 - cw, s1 + cw, Y(-1.5), Y(0.0), oz1, oz1 + cw + 1.0, 'trim', lift, 'casing')
    ci = 2.5
    box(faces, P, s0 - ci, s0, Y(thick), Y(thick + 0.5), oz0, oz1 + ci, 'trim', lift, 'casing')
    box(faces, P, s1, s1 + ci, Y(thick), Y(thick + 0.5), oz0, oz1 + ci, 'trim', lift, 'casing')
    box(faces, P, s0, s1, Y(thick), Y(thick + 0.5), oz1, oz1 + ci, 'trim', lift, 'casing')


def _leaf(faces, P, a0, a1, za, zb, y0, y1, style, lift, color):
    """One hinged leaf between a0..a1 (along) and y0..y1 (thickness)."""
    w = a1 - a0
    stile = 3.5 if style == 'storefront' else min(4.5, w / 5.0)
    top = 3.5 if style == 'storefront' else 4.5
    bottom = 10.0 if style in ('storefront', 'glass') else 9.0
    det = f'leaf_{style}'
    # Stiles and rails, full thickness.
    box(faces, P, a0, a0 + stile, y0, y1, za, zb, 'door', lift, det, color)
    box(faces, P, a1 - stile, a1, y0, y1, za, zb, 'door', lift, det, color)
    box(faces, P, a0 + stile, a1 - stile, y0, y1, zb - top, zb, 'door', lift, det, color)
    box(faces, P, a0 + stile, a1 - stile, y0, y1, za, za + bottom, 'door', lift, det, color)
    i0, i1 = a0 + stile, a1 - stile
    j0, j1 = za + bottom, zb - top
    ym = (y0 + y1) / 2.0
    inset = 0.25
    if style in ('glass', 'storefront'):
        pane(faces, P, i0, i1, ym, j0, j1, lift, detail='door_glass')
        # Glazing stop, a thin bead on both faces.
        for ya, yb in ((y0 + inset, y0 + inset + 0.35), (y1 - inset - 0.35, y1 - inset)):
            for sa, sb, za2, zb2 in ((i0, i0 + 0.6, j0, j1), (i1 - 0.6, i1, j0, j1),
                                     (i0, i1, j0, j0 + 0.6), (i0, i1, j1 - 0.6, j1)):
                box(faces, P, sa, sb, ya, yb, za2, zb2, 'door', lift, det, color)
        return
    # Panelled leaf: lock rail and a centre mullion, then the panels.
    lock0 = za + 32.0
    lock1 = za + 40.0
    mull = min(4.0, (i1 - i0) / 6.0)
    mid = (i0 + i1) / 2.0
    box(faces, P, i0, i1, y0, y1, lock0, lock1, 'door', lift, det, color)
    upper_rail0 = j1 - 14.0 - 4.0
    box(faces, P, i0, i1, y0, y1, upper_rail0, upper_rail0 + 4.0, 'door', lift, det, color)
    box(faces, P, mid - mull / 2, mid + mull / 2, y0, y1, j0, j1, 'door', lift, det, color)
    rows = [(j0, lock0), (lock1, upper_rail0), (upper_rail0 + 4.0, j1)]
    for r, (za2, zb2) in enumerate(rows):
        if zb2 - za2 < 2.0:
            continue
        for sa, sb in ((i0, mid - mull / 2), (mid + mull / 2, i1)):
            if style == 'entry' and r == 2:
                pane(faces, P, sa, sb, ym, za2, zb2, lift, detail='door_glass')
                continue
            # Raised panel: recessed well, a bevel step, then the raised
            # field (deep enough to catch light at normal viewing distance).
            rec = min(0.7, (y1 - y0) * 0.38)
            box(faces, P, sa, sb, y0 + rec, y1 - rec, za2, zb2, 'door', lift,
                f'panel_{style}', color)
            box(faces, P, sa + 0.9, sb - 0.9, y0 + rec * 0.6, y1 - rec * 0.6,
                za2 + 0.9, zb2 - 0.9, 'door', lift, f'panel_{style}', color)
            box(faces, P, sa + 2.0, sb - 2.0, y0 + rec * 0.25, y1 - rec * 0.25,
                za2 + 2.0, zb2 - 2.0, 'door', lift, f'panel_{style}', color)


def _hardware(faces, P, latch_s, toward, za, y0, y1, lift, style):
    """Knob (or lever and deadbolt) on both faces at the latch edge."""
    hw = HARDWARE_DARK if style in ('entry', 'storefront') else HARDWARE_NICKEL
    s = latch_s + toward * 2.375
    z = za + 36.0
    for ya, yb in ((y1, y1 + 2.4), (y0 - 2.4, y0)):
        if style == 'storefront':
            box(faces, P, s - 0.5, s + 0.5, ya, yb, z - 12.0, z + 12.0, 'trim', lift, 'hardware', hw)
            continue
        box(faces, P, s - 1.1, s + 1.1, ya, yb, z - 1.1, z + 1.1, 'trim', lift, 'hardware', hw)
        if style == 'entry':
            box(faces, P, s - 0.8, s + 0.8, ya, yb, z + 4.7, z + 6.3, 'trim', lift, 'hardware', hw)


def _hinges(faces, P, hinge_s, toward, za, zb, y_face, side, lift, style):
    hw = HARDWARE_DARK if style in ('entry', 'storefront') else HARDWARE_NICKEL
    for z in (za + 11.0, (za + zb) / 2.0, zb - 7.0):
        box(faces, P, hinge_s + toward * 0.0, hinge_s + toward * 0.6,
            y_face, y_face + side * 0.6, z - 2.0, z + 2.0, 'trim', lift, 'hinge', hw)


def door_unit(faces, P, s0, s1, oz0, oz1, ext, half, op, lift):
    style = op.get('style') or 'interior'
    Y = _depth(ext, half)
    thick = 2.0 * half
    _casings(faces, P, s0, s1, oz0, oz1, ext, half, lift, style)
    if style in ('entry', 'glass', 'storefront', 'overhead'):
        box(faces, P, s0, s1, Y(-0.75), Y(thick), oz0, oz0 + 0.6, 'sill', lift,
            'threshold', THRESHOLD_ALU)
    if style == 'open':
        return
    if style == 'overhead':
        try:
            frac = min(max(float(op.get('open_frac') or 0.0), 0.0), 1.0)
        except (TypeError, ValueError):
            frac = 0.0
        _overhead(faces, P, s0, s1, oz0, oz1, ext, half, lift, open_frac=frac)
        return
    hinge, side = hinge_and_side(P, s0, s1, op)
    t = min(LEAF_T.get(style, 1.75), max(0.8, thick - 0.5))
    # Leaf flush with the jamb edge on the side it swings to.
    edge = side * (half - 0.25)
    y_face, y_back = edge, edge - side * t
    y0, y1 = min(y_face, y_back), max(y_face, y_back)
    za, zb = oz0 + 0.6, oz1 - 0.25
    if style == 'storefront':
        mid = (s0 + s1) / 2.0
        color = STOREFRONT_BRONZE
        _leaf(faces, P, s0 + 0.25, mid - 0.1, za, zb, y0, y1, style, lift, color)
        _leaf(faces, P, mid + 0.1, s1 - 0.25, za, zb, y0, y1, style, lift, color)
        _hardware(faces, P, mid - 0.1, -1.0, za, y0, y1, lift, style)
        _hardware(faces, P, mid + 0.1, 1.0, za, y0, y1, lift, style)
        _hinges(faces, P, s0 + 0.25, 1.0, za, zb, y_face, side, lift, style)
        _hinges(faces, P, s1 - 0.25, -1.0, za, zb, y_face, side, lift, style)
        return
    color = INTERIOR_LEAF if style == 'interior' else None
    dtype = op.get('dtype') or 'single'
    if dtype in ('double', 'slider', 'pocket', 'bifold'):
        _typed_leaves(faces, P, s0, s1, za, zb, y0, y1, y_face, side, half, t, style, lift,
                      color, dtype)
        return
    a0, a1 = s0 + 0.25, s1 - 0.25
    _leaf(faces, P, a0, a1, za, zb, y0, y1, style, lift, color)
    if hinge == s0:
        latch, toward_latch = a1, -1.0
        _hinges(faces, P, a0, 1.0, za, zb, y_face, side, lift, style)
    else:
        latch, toward_latch = a0, 1.0
        _hinges(faces, P, a1, -1.0, za, zb, y_face, side, lift, style)
    _hardware(faces, P, latch, toward_latch, za, y0, y1, lift, style)


def _typed_leaves(faces, P, s0, s1, za, zb, y0, y1, y_face, side, half, t, style, lift, color, dtype):
    """Barndo walk bug 6: a pair of hinged leaves, a two-panel slider (panels on two tracks),
    a pocket door (one leaf, pull cups, no hinges) or a bifold (folding panels)."""
    hw = HARDWARE_DARK if style in ('entry', 'storefront') else HARDWARE_NICKEL
    a0, a1 = s0 + 0.25, s1 - 0.25
    mid = (a0 + a1) / 2.0
    if dtype == 'double':
        _leaf(faces, P, a0, mid - 0.1, za, zb, y0, y1, style, lift, color)
        _leaf(faces, P, mid + 0.1, a1, za, zb, y0, y1, style, lift, color)
        _hardware(faces, P, mid - 0.1, -1.0, za, y0, y1, lift, style)
        _hardware(faces, P, mid + 0.1, 1.0, za, y0, y1, lift, style)
        _hinges(faces, P, a0, 1.0, za, zb, y_face, side, lift, style)
        _hinges(faces, P, a1, -1.0, za, zb, y_face, side, lift, style)
        return
    if dtype == 'slider':
        tt = min(t, max(0.6, half - 0.2))
        ov = min(2.0, (a1 - a0) * 0.04)
        sty = style if style in ('glass', 'storefront') else ('glass' if style == 'entry' else style)
        _leaf(faces, P, a0, mid + ov, za, zb, -tt - 0.05, -0.05, sty, lift, color)
        _leaf(faces, P, mid - ov, a1, za, zb, 0.05, tt + 0.05, sty, lift, color)
        for s, ya, yb in ((a0 + 2.5, -tt - 1.2, -tt - 0.05), (a1 - 2.5, tt + 0.05, tt + 1.2)):
            box(faces, P, s - 0.5, s + 0.5, ya, yb, za + 30.0, za + 46.0, 'trim', lift, 'hardware', hw)
        return
    if dtype == 'pocket':
        ym = (y0 + y1) / 2.0
        tt = min(t, 1.375)
        _leaf(faces, P, a0, a1, za, zb, ym - tt / 2.0, ym + tt / 2.0, style, lift, color)
        s = a1 - 2.0
        for ya, yb in ((ym + tt / 2.0, ym + tt / 2.0 + 0.3), (ym - tt / 2.0 - 0.3, ym - tt / 2.0)):
            box(faces, P, s - 1.0, s + 1.0, ya, yb, za + 34.0, za + 38.0, 'trim', lift, 'hardware', hw)
        return
    # bifold: panels folding in pairs, every other one set back a little so the folds read
    n = 4 if (a1 - a0) >= 30.0 else 2
    pw = (a1 - a0) / n
    tt = min(t, 1.125)
    for i in range(n):
        p0 = a0 + i * pw + (0.1 if i else 0.0)
        p1 = a0 + (i + 1) * pw - (0.1 if i < n - 1 else 0.0)
        off = side * (0.4 if i % 2 else 0.0)
        yc = y_face - side * tt / 2.0 + off
        _leaf(faces, P, p0, p1, za, zb, yc - tt / 2.0, yc + tt / 2.0, style, lift, color)
    for i in (n // 2 - 1, n // 2):
        s = a0 + (i + (1 if i < n // 2 else 0)) * pw + (-1.5 if i < n // 2 else 1.5)
        box(faces, P, s - 0.6, s + 0.6, y_face, y_face + side * 1.6, za + 34.0, za + 37.0,
            'trim', lift, 'hardware', hw)


def _overhead(faces, P, s0, s1, oz0, oz1, ext, half, lift, open_frac=0.0):
    """Sectional garage door set behind the opening, raised panels outside.  No hinges, knob or
    lockset (UX1).  open_frac (0 closed .. 1 open) rolls the curtain up: the bottom edge rises
    and the rolled-up part is a coil / hood above the head, inside the wall."""
    Y = _depth(ext, half)
    thick = 2.0 * half
    d0 = max(0.75, thick - 1.75)
    d1 = d0 + 1.75
    h = oz1 - oz0
    n = max(4, int(round(h / 21.0)))
    sec_h = h / n
    w = s1 - s0
    cols = max(2, int(round(w / 21.0)))
    a0, a1 = s0 - 1.0, s1 + 1.0
    rise = h * open_frac
    if open_frac > 0.0:
        cz = oz1 + 1.0
        box(faces, P, a0, a1, Y(d1), Y(d1 + 6.0 + 4.0 * open_frac), cz, cz + 6.0 + 4.0 * open_frac,
            'door', lift, 'garage', GARAGE_WHITE)                     # rolled coil / hood
    for i in range(n):
        za = oz0 + i * sec_h + (0.2 if i else 0.0) + rise
        zb = oz0 + (i + 1) * sec_h - 0.2 + rise
        if za >= oz1 - 0.5:
            continue                                                   # rolled into the coil
        zb = min(zb, oz1 - 0.2)
        box(faces, P, a0, a1, Y(d0), Y(d1), za, zb, 'door', lift, 'garage', GARAGE_WHITE)
        if zb - za < 6.0:
            continue
        pw = (a1 - a0 - 4.0) / cols
        for c in range(cols):
            sa = a0 + 2.0 + c * pw + 1.0
            sb = sa + pw - 2.0
            box(faces, P, sa, sb, Y(d0 - 0.35), Y(d0), za + 2.5, zb - 2.5,
                'door', lift, 'garage_panel', GARAGE_WHITE)
    mid = (s0 + s1) / 2.0
    if rise + 5.0 < oz1 - oz0:
        box(faces, P, mid - 3.0, mid + 3.0, Y(d0 - 1.2), Y(d0), oz0 + 4.0 + rise, oz0 + 5.0 + rise,
            'trim', lift, 'hardware', HARDWARE_DARK)                   # lift bar, not a knob


def cased_unit(faces, P, s0, s1, oz0, oz1, ext, half, lift):
    """Cased opening: casing both sides, the reveal is the wall cut itself."""
    _casings(faces, P, s0, s1, oz0, oz1, ext, half, lift, 'open')


def opening_unit_rich(faces, P, s0, s1, oz0, oz1, ext, half, op, lift):
    kind = op.get('kind')
    if kind == 'window':
        window_unit(faces, P, s0, s1, oz0, oz1, ext, half, lift, op.get('wtype'))
    elif kind == 'cased_opening':
        cased_unit(faces, P, s0, s1, oz0, oz1, ext, half, lift)
    else:
        door_unit(faces, P, s0, s1, oz0, oz1, ext, half, op, lift)
