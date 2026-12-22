"""DennCad drawing library: generated, real drawings for every kind of building.

Owner t880u / t881u / t882u (2026-12-06): materials must be right for ANY drawing,
not one sample. This module builds ~200 brand-new drawings from plain rules
(no existing .acad is read). Each drawing is a preset in the normal preset
picker (grouped by kind) and a case in tests/test_all_drawings_accuracy.py.

A drawing is a preset dict in the same shape as the hand-written presets in
mainwindow.py (_type_label, _foundation_label, settings, includes) plus:
  '_draw': 'items'   draw the item dicts in '_items' (canvas item dicts, inches)
  '_deck_cover':     {'style': 'awning'|'pergola', 'roofing': ..., 'pitch': ...}
  '_case':           plain geometry the accuracy oracle reads (not used by the app)

No Qt import here: the app, the tests and the oracle all read it.
"""
from __future__ import annotations

import math
from pathlib import Path

FT = 12.0
FOUNDATIONS = {
    'A': ('Poured Concrete Wall', 'concrete_wall', 'poured wall'),
    'B': ('Footer & CMU Block', 'footer_block', 'crawl'),
    'C': ('Concrete Pad (Slab)', 'slab', 'slab'),
}
PITCHES = (3, 4, 5, 6, 8, 12)          # the app's Roof page choices (project_settings)
OVERHANGS_IN = (0, 12, 18, 24)


def _ftin(ft: float) -> str:
    whole = int(math.floor(ft + 1e-9))
    inch = int(round((ft - whole) * 12))
    if inch == 12:
        whole, inch = whole + 1, 0
    return f"{whole}'{inch}\"" if inch else f'{whole}'


def size_text(w_ft, l_ft) -> str:
    return f'{_ftin(w_ft)}x{_ftin(l_ft)}'


# ── item dicts (the canvas to_dict shapes) ───────────────────────────────────

def room(x, y, w, h, label, story=1, elev=None):
    d = {'type': 'room', 'x': float(x), 'y': float(y), 'w': float(w), 'h': float(h),
         'label': label}
    if story != 1:
        d['_story'] = story
    if elev is not None:
        d['elev_in'] = float(elev)
    return d


def wall(x1, y1, x2, y2, kind='exterior_6', story=1, elev=None):
    d = {'type': 'wall', 'x1': float(x1), 'y1': float(y1), 'x2': float(x2),
         'y2': float(y2), 'wall_type': kind}
    if story != 1:
        d['_story'] = story
    if elev is not None:
        d['elev_in'] = float(elev)
    return d


def door(x, y, w, h=80.0, rot=0.0, style='entry', story=1):
    d = {'type': 'door', 'x': float(x), 'y': float(y), 'width': float(w),
         'height': float(h), 'rotation': float(rot)}
    if style != 'interior':
        d['door_style'] = style
    if story != 1:
        d['_story'] = story
    return d


def window(x1, y1, x2, y2, h, story=1):
    d = {'type': 'window', 'x1': float(x1), 'y1': float(y1), 'x2': float(x2),
         'y2': float(y2), 'height': float(h)}
    if story != 1:
        d['_story'] = story
    return d


def roof(x, y, w, h, pitch, ridge, overhang_in, label='', plate=None, story=1):
    d = {'type': 'roof', 'x': float(x), 'y': float(y), 'w': float(w), 'h': float(h),
         'label': label, 'pitch': int(pitch), 'ridge': ridge,
         'overhang_in': float(overhang_in)}
    if plate:
        d['plate_in'] = float(plate)
    if story != 1:
        d['_story'] = story
    return d


def post(x, y, size=5.5):
    return {'type': 'post', 'x': float(x), 'y': float(y), 'size': float(size)}


def joist_fill(x, y, w, h, direction='h', spacing=16.0, label=''):
    return {'type': 'joist_fill', 'x': float(x), 'y': float(y), 'w': float(w),
            'h': float(h), 'spacing': float(spacing), 'direction': direction,
            'label': label, 'blocking_rows': 0, 'beam_size': ''}


def stair(x, y, w, h, kind='st_straight'):
    return {'type': 'fixture', 'fixture_type': kind, 'x': float(x), 'y': float(y),
            'w': float(w), 'h': float(h)}


# ── plan geometry (axis-aligned rectangles, inches) ──────────────────────────

def outline_edges(rects):
    """Boundary segments of the union of rects, merged: [(x1,y1,x2,y2)] running
    clockwise-ish. Pure geometry, shared by the generator and the oracle."""
    xs = sorted({r[0] for r in rects} | {r[0] + r[2] for r in rects})
    ys = sorted({r[1] for r in rects} | {r[1] + r[3] for r in rects})

    def inside(cx, cy):
        return any(r[0] < cx < r[0] + r[2] and r[1] < cy < r[1] + r[3] for r in rects)

    segs = []
    for i in range(len(xs) - 1):          # horizontal cell edges
        cx = (xs[i] + xs[i + 1]) / 2
        for j in range(len(ys)):
            below = inside(cx, ys[j] - 0.5) if j > 0 else False
            above = inside(cx, ys[j] + 0.5) if j < len(ys) - 1 else False
            if below != above:
                segs.append(('h', ys[j], xs[i], xs[i + 1]))
    for j in range(len(ys) - 1):          # vertical cell edges
        cy = (ys[j] + ys[j + 1]) / 2
        for i in range(len(xs)):
            left = inside(xs[i] - 0.5, cy) if i > 0 else False
            right = inside(xs[i] + 0.5, cy) if i < len(xs) - 1 else False
            if left != right:
                segs.append(('v', xs[i], ys[j], ys[j + 1]))
    merged = []
    for kind in ('h', 'v'):
        rows = sorted(s for s in segs if s[0] == kind)
        cur = None
        for s in rows:
            if cur and cur[1] == s[1] and abs(cur[3] - s[2]) < 1e-6:
                cur = (kind, cur[1], cur[2], s[3])
            else:
                if cur:
                    merged.append(cur)
                cur = s
        if cur:
            merged.append(cur)
    out = []
    for kind, c, a, b in merged:
        out.append((a, c, b, c) if kind == 'h' else (c, a, c, b))
    return out


def union_area(rects):
    xs = sorted({r[0] for r in rects} | {r[0] + r[2] for r in rects})
    ys = sorted({r[1] for r in rects} | {r[1] + r[3] for r in rects})
    a = 0.0
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            cx, cy = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
            if any(r[0] < cx < r[0] + r[2] and r[1] < cy < r[1] + r[3] for r in rects):
                a += (xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j])
    return a


def corner_count(rects):
    """Outside + inside corners of the outline (every vertex of a rectilinear polygon)."""
    pts = {}
    for x1, y1, x2, y2 in outline_edges(rects):
        for p in ((x1, y1), (x2, y2)):
            k = (round(p[0], 3), round(p[1], 3))
            pts[k] = pts.get(k, 0) + 1
    return len(pts)


# ── house builder ────────────────────────────────────────────────────────────

BED_W_FT = 12.0
BED_D_FT = 11.0
HALL_FT = 3.5            # 42 in, over the 36 in R311.6 minimum
EGRESS_WIN = (36.0, 60.0)   # bedroom window: meets R310 even as a double-hung
LIVING_WIN = (48.0, 48.0)
ENTRY_DOOR = (36.0, 80.0)
BED_DOOR = (32.0, 80.0)


def _interior_layout(items, mx, my, W, D, story=1, elev=None, stair_at=None):
    """Bedrooms along the front (y=my edge), a hall behind them, living area
    behind the hall. Returns bedroom count. Windows on the front wall."""
    Wf, Df = W / FT, D / FT
    nb = 0
    if Wf >= 24 and Df >= 24:
        nb = int(min(4, max(1, Wf // BED_W_FT - (1 if Wf < 30 else 0))))
    elif Wf >= 12 and Df >= 20:
        nb = 1
    if nb == 0:
        items.append(room(mx, my, W, D, 'Living' if story == 1 else 'Loft', story, elev))
        x = mx + W / 2 - LIVING_WIN[0] / 2
        items.append(window(x, my, x + LIVING_WIN[0], my, LIVING_WIN[1], story))
        return 0
    bw, bd, hd = BED_W_FT * FT, BED_D_FT * FT, HALL_FT * FT
    run_w = nb * bw
    for i in range(nb):
        bx = mx + i * bw
        items.append(room(bx, my, bw, bd, f'Bedroom {i + 1}', story, elev))
        wx = bx + bw / 2 - EGRESS_WIN[0] / 2
        items.append(window(wx, my, wx + EGRESS_WIN[0], my, EGRESS_WIN[1], story))
        if i:
            items.append(wall(bx, my, bx, my + bd, 'interior', story, elev))
        items.append(door(bx + 24, my + bd, BED_DOOR[0], BED_DOOR[1], 0, 'interior', story))
    if nb > 1 or Df >= 24:
        items.append(room(mx, my + bd, run_w, hd, 'Hall', story, elev))
        items.append(wall(mx, my + bd, mx + run_w, my + bd, 'interior', story, elev))
        items.append(wall(mx, my + bd + hd, mx + run_w, my + bd + hd, 'interior', story, elev))
        items.append(door(mx + run_w / 2, my + bd + hd, BED_DOOR[0], BED_DOOR[1], 0,
                          'interior', story))
        top = my + bd + hd
    else:
        top = my + bd
        items.append(wall(mx, top, mx + run_w, top, 'interior', story, elev))
    if run_w < W:
        items.append(wall(mx + run_w, my, mx + run_w, top, 'interior', story, elev))
    items.append(room(mx, top, W, D - (top - my), 'Living' if story == 1 else 'Family',
                      story, elev))
    return nb


def house_items(rects, *, pitch, overhang_in, ridge_main='x', stories=1, plate_in=96.0,
                garage=None, porch=None, deck=None, roof_pieces=True):
    """Rooms, exterior walls, openings, interior bedrooms/hall and roof pieces.

    rects[0] is the main block at (0,0); wings attach on its right (x=W) or back
    (y=D) side, so the left (x=0) and front (y=0) walls of the main block are
    always exterior: the entry door is on the left wall, bedrooms on the front.
    """
    items = []
    mx, my, W, D = rects[0]
    house_rects = list(rects)
    labels = ['Main'] + [f'Wing {i}' for i in range(1, len(rects))]
    for r, lab in zip(rects, labels):
        items.append(room(r[0], r[1], r[2], r[3], lab))
    nb = _interior_layout(items, mx, my, W, D)
    # Entry door on the left wall, in the living zone (R311.2: 36x80 side-hinged).
    items.append(door(mx, my + D - 48 - ENTRY_DOOR[0], ENTRY_DOOR[0], ENTRY_DOOR[1], 90, 'entry'))
    # A window on each wing's far wall.
    for r in rects[1:]:
        cx = r[0] + r[2] / 2 - LIVING_WIN[0] / 2
        items.append(window(cx, r[1] + r[3], cx + LIVING_WIN[0], r[1] + r[3], LIVING_WIN[1]))
    if garage:
        gx, gy, gw, gd = garage
        items.append(room(gx, gy, gw, gd, 'Garage'))
        house_rects.append(garage)
        ow = 192.0 if gw >= 22 * FT else 108.0
        items.append(door(gx + (gw - ow) / 2, gy, ow, 84.0, 0, 'overhead'))
        # Garage-to-house door on the shared wall, plus a side man door.
        items.append(door(gx, gy + gd - 48 - 36, 36, 80, 90, 'entry'))
        items.append(door(gx + gw, gy + 36, 36, 80, 90, 'entry'))
    for kind, x1, y1, x2, y2 in [(k,) + e for k, e in
                                 (('exterior_6', e) for e in outline_edges(house_rects))]:
        items.append(wall(x1, y1, x2, y2, kind))
    if stories == 2:
        up = plate_in
        items.append(room(mx, my, W, D, 'Upper floor', 2, up))
        _interior_layout(items, mx, my, W, D, 2, up)
        for x1, y1, x2, y2 in outline_edges([rects[0]]):
            items.append(wall(x1, y1, x2, y2, 'exterior_6', 2, up))
        # Straight stair, 40 in wide x 13 ft run, in the living zone by the back wall.
        items.append(stair(mx + 24, my + D - 13 * FT - 12, 40, 13 * FT))
    if porch:
        px, py, pw, pd = porch
        items.append(room(px, py, pw, pd, 'Front Porch'))
        items.append(post(px, py))
        items.append(post(px + pw, py))
    if deck:
        dx, dy, dw, dd = deck['rect']
        items.append(room(dx, dy, dw, dd, 'Rear Deck'))
        items.append(joist_fill(dx, dy, dw, dd, 'h' if dw >= dd else 'v'))
        # Door from the house onto the deck.
        items.append(door(dx + 24, dy, 72, 80, 0, 'glass'))
    if roof_pieces:
        o = float(overhang_in)
        top_plate = plate_in * stories
        for i, r in enumerate(rects):
            ridge = ridge_main if i == 0 else ('y' if r[2] < r[3] else 'x')
            plate = top_plate if (i == 0 and stories == 2) else None
            items.append(roof(r[0] - o, r[1] - o, r[2] + 2 * o, r[3] + 2 * o, pitch,
                              ridge, o, 'Main roof' if i == 0 else f'Wing {i} roof',
                              plate))
        if garage:
            gx, gy, gw, gd = garage
            items.append(roof(gx - o, gy - o, gw + 2 * o, gd + 2 * o, pitch,
                              'y' if gw < gd else 'x', o, 'Garage roof'))
    return items, nb


# ── preset dict helpers (same keys the hand-written presets use) ─────────────

def _includes(**kw):
    base = dict(substructure=True, decking=True, walls=True, hardware=True,
                concrete=True, roof=True, roofing=True, drywall=True, insulation=True,
                flooring=True, doors_windows=True, siding=True, trim=True)
    base.update(kw)
    return base


def _house_preset(name, rects, *, fdn, pitch, overhang_in, framing, style, stories=1,
                  stud_sp=16, garage=None, porch=None, deck=None, crawl=30,
                  ridge_main='x', shape='rect'):
    fl, fkey, _ftxt = FOUNDATIONS[fdn]
    items, nb = house_items(rects, pitch=pitch, overhang_in=overhang_in,
                            ridge_main=ridge_main, stories=stories,
                            garage=garage, porch=porch, deck=deck)
    p = {
        '_type_label': 'House - Two Story' if stories == 2 else 'House - Single Story',
        '_desc': name,
        '_foundation_label': fl,
        '_draw': 'items',
        '_items': items,
        'crawl_space_ht_in': crawl, 'floor_system': '2x10', 'decking_type': 'plywood',
        'stud_size': '2x6' if stories == 2 else '2x4', 'stud_spacing': stud_sp,
        'ceiling_ht_ft': 8.0, 'plate_count': 2, 'surface_mode': 'walls',
        'roof_framing': framing, 'truss_type': 'hip' if style == 'hip' else 'fink',
        'stick_roof_style': style, 'truss_spacing_in': 24, 'rafter_spacing': 16,
        'roof_pitch': pitch, 'rafter_overhang_ft': overhang_in / FT,
        'flooring_type': 'lvp', 'siding_type': 'vinyl', 'roofing_type': 'shingles',
        'waste_pct': 10, 'includes': _includes(),
        '_case': {'kind': 'house', 'shape': shape, 'rects': rects, 'stories': stories,
                  'foundation': fkey, 'pitch': pitch, 'overhang_in': overhang_in,
                  'framing': framing, 'style': style, 'stud_spacing': stud_sp,
                  'garage': garage, 'porch': porch, 'deck': deck, 'crawl_in': crawl,
                  'bedrooms': nb},
    }
    if deck and deck.get('cover'):
        p['_deck_cover'] = {'style': deck['cover'], 'roofing': 'metal', 'pitch': 2.0}
    return p


def _roof_word(framing, style):
    return f"{'truss' if framing == 'truss' else 'stick'} {style}"


def build_library():
    """[(group label, [(preset name, preset dict), ...]), ...] — deterministic."""
    groups = []
    fdn_cycle = 'ABC'
    roof_cycle = [('stick', 'gable'), ('truss', 'gable'), ('stick', 'hip'), ('truss', 'hip')]

    # 1) Ranch houses, rectangles (odd sizes included).
    sizes = [(16, 24), (20, 30), (23 + 7 / 12, 37.25), (24, 40), (26, 44), (27.5, 41 + 5 / 12),
             (28, 52), (30, 50), (31 + 1 / 12, 47 + 9 / 12), (32, 60), (36, 72), (40, 80),
             (25, 35), (34, 66), (38, 96), (42, 120)]
    out = []
    k = 0
    for i, (w, l) in enumerate(sizes):
        for j in range(3):
            fr, st = roof_cycle[(i + j) % 4]
            pitch = PITCHES[(i * 3 + j) % len(PITCHES)]
            oh = OVERHANGS_IN[(i + 2 * j) % len(OVERHANGS_IN)]
            fdn = fdn_cycle[(i + j) % 3]
            sp = 24 if (i + j) % 5 == 4 else 16
            name = (f'Ranch {size_text(w, l)} {_roof_word(fr, st)} {pitch}/12, '
                    f'{oh:g} in eave, {FOUNDATIONS[fdn][2]}' + (', 24 in studs' if sp == 24 else ''))
            out.append((name, _house_preset(name, [(0.0, 0.0, l * FT, w * FT)], fdn=fdn, pitch=pitch,
                                            overhang_in=oh, framing=fr, style=st, stud_sp=sp)))
            k += 1
    groups.append(('📐  Library - Ranch houses (rectangle)', out))

    # 2) L, T, U and multi-wing plans.
    out = []
    shapes = []
    for i, (W, D, w2, d2) in enumerate([(40, 28, 20, 24), (48, 30, 24, 20), (36, 26, 16, 22),
                                        (56, 32, 22, 26), (44, 28, 20, 18), (60, 34, 26, 28),
                                        (52, 30, 18, 20), (46 + 3 / 12, 29 + 7 / 12, 21, 23)]):
        mW, mD = W * FT, D * FT
        shapes.append(('L', i, [(0.0, 0.0, mW, mD), (mW - w2 * FT, mD, w2 * FT, d2 * FT)], W, D))
        shapes.append(('T', i, [(0.0, 0.0, mW, mD), ((mW - w2 * FT) / 2, mD, w2 * FT, d2 * FT)], W, D))
        if W >= 44:
            ww = min(w2, W / 3) * FT
            shapes.append(('U', i, [(0.0, 0.0, mW, mD), (0.0, mD, ww, d2 * FT),
                                    (mW - ww, mD, ww, d2 * FT)], W, D))
        shapes.append(('Multi-wing', i, [(0.0, 0.0, mW, mD), (mW, 0.0, w2 * FT, (D - 4) * FT),
                                         (mW / 2 - 6 * FT, mD, 12 * FT, d2 * FT)], W, D))
    for n, (shape, i, rects, W, D) in enumerate(shapes):
        fr, st = roof_cycle[n % 4]
        pitch = PITCHES[n % len(PITCHES)]
        oh = OVERHANGS_IN[(n + 1) % 4]
        fdn = fdn_cycle[n % 3]
        name = (f'{shape} house {size_text(D, W)} main, {len(rects) - 1} wing'
                f'{"s" if len(rects) > 2 else ""}, {_roof_word(fr, st)} {pitch}/12, '
                f'{oh:g} in eave, {FOUNDATIONS[fdn][2]}')
        out.append((name, _house_preset(name, rects, fdn=fdn, pitch=pitch, overhang_in=oh,
                                        framing=fr, style=st, shape=shape)))
    groups.append(('📐  Library - L, T, U and multi-wing houses', out))

    # 3) Two-story houses (rectangle main block).
    out = []
    for i, (w, l) in enumerate([(24, 32), (26, 40), (28, 36), (28, 44), (30, 40), (32, 48),
                                (24 + 5 / 12, 38 + 7 / 12), (36, 50), (30, 60), (40, 56),
                                (26, 30), (34, 44)]):
        fr, st = roof_cycle[i % 4]
        pitch = (4, 6, 8, 12, 5, 6)[i % 6]
        oh = OVERHANGS_IN[i % 4]
        fdn = fdn_cycle[i % 3]
        name = (f'Two-story {size_text(w, l)} {_roof_word(fr, st)} {pitch}/12, {oh:g} in eave, '
                f'{FOUNDATIONS[fdn][2]}')
        out.append((name, _house_preset(name, [(0.0, 0.0, l * FT, w * FT)], fdn=fdn, pitch=pitch,
                                        overhang_in=oh, framing=fr, style=st, stories=2)))
    groups.append(('📐  Library - Two-story houses', out))

    # 4) Houses with attached garage, porch, attached deck (with/without awning).
    out = []
    for i, (w, l) in enumerate([(28, 44), (30, 50), (26, 40), (32, 56), (28, 48), (34, 60),
                                (24, 36), (30, 44), (36, 64), (27, 41), (32, 40), (28, 56)]):
        L, Wd = l * FT, w * FT
        fr, st = roof_cycle[i % 4]
        pitch = (4, 5, 6, 8)[i % 4]
        oh = (12, 18, 24)[i % 3]
        fdn = fdn_cycle[i % 3]
        garage = (L, 0.0, 24 * FT, 24 * FT) if i % 3 != 2 else None
        porch = (0.0, -8 * FT, 16 * FT, 8 * FT) if i % 2 == 0 else None
        deck = None
        if i % 3 != 1:
            deck = {'rect': (L / 2, Wd, 16 * FT, 12 * FT),
                    'cover': 'awning' if i % 4 in (0, 3) else None}
        parts = []
        if garage:
            parts.append('attached 2-car garage')
        if porch:
            parts.append('front porch')
        if deck:
            parts.append('rear deck' + (' with awning' if deck.get('cover') else ''))
        name = (f'House {size_text(w, l)} + ' + ', '.join(parts) +
                f', {_roof_word(fr, st)} {pitch}/12, {FOUNDATIONS[fdn][2]}')
        out.append((name, _house_preset(name, [(0.0, 0.0, L, Wd)], fdn=fdn, pitch=pitch,
                                        overhang_in=oh, framing=fr, style=st, garage=garage,
                                        porch=porch, deck=deck)))
    groups.append(('📐  Library - Houses with garage, porch or deck', out))

    # 5) Foundation variants: one house on each preset, crawl heights.
    out = []
    for i, (w, l) in enumerate([(24, 40), (28, 48), (31 + 7 / 12, 52 + 3 / 12), (36, 60)]):
        for fdn in 'ABC':
            crawl = (18, 30, 48)[i % 3] if fdn == 'B' else 30
            name = (f'Foundation check {size_text(w, l)} {FOUNDATIONS[fdn][2]}'
                    + (f' {crawl} in crawl' if fdn == 'B' else '') + ', truss gable 6/12')
            out.append((name, _house_preset(name, [(0.0, 0.0, l * FT, w * FT)], fdn=fdn,
                                            pitch=6, overhang_in=12, framing='truss',
                                            style='gable', crawl=crawl)))
    groups.append(('📐  Library - Foundation variants', out))

    # 6) Detached garages.
    out = []
    for i, (w, l) in enumerate([(12, 20), (14, 24), (20, 20), (22, 22), (24, 24), (24, 30),
                                (24, 36), (28, 28), (30, 40), (32, 36), (26 + 5 / 12, 31), (36, 48)]):
        pitch = (4, 5, 6, 8, 12, 3)[i % 6]
        fr = 'truss' if i % 3 else 'stick'
        fdn = 'C' if i % 4 else 'B'
        oh = (12, 18, 0)[i % 3]
        Wd, L = w * FT, l * FT
        ow = 192.0 if w >= 22 else 108.0
        items = [room(0, 0, Wd, L, 'Garage'),
                 door((Wd - ow) / 2, 0, ow, 84, 0, 'overhead'),
                 door(Wd, L - 72, 36, 80, 90, 'entry'),
                 window(Wd / 2 - 18, L, Wd / 2 + 18, L, 36)]
        for e in outline_edges([(0.0, 0.0, Wd, L)]):
            items.append(wall(*e))
        items.append(roof(-oh, -oh, Wd + 2 * oh, L + 2 * oh, pitch, 'y', oh, 'Garage roof'))
        name = f'Garage {size_text(w, l)} {fr} gable {pitch}/12, {FOUNDATIONS[fdn][2]}'
        p = {'_type_label': 'Garage - Detached', '_desc': name, '_draw': 'items', '_items': items,
             '_foundation_label': FOUNDATIONS[fdn][0], 'stud_size': '2x6' if w >= 30 else '2x4',
             'stud_spacing': 16, 'ceiling_ht_ft': 9.0, 'plate_count': 2, 'surface_mode': 'walls',
             'roof_framing': fr, 'truss_type': 'fink', 'stick_roof_style': 'gable',
             'truss_spacing_in': 24, 'rafter_spacing': 16, 'roof_pitch': pitch,
             'rafter_overhang_ft': oh / FT, 'siding_type': 'vinyl', 'roofing_type': 'shingles',
             'waste_pct': 10,
             'includes': _includes(substructure=False, decking=False, drywall=False,
                                   insulation=False, flooring=False, trim=False),
             '_case': {'kind': 'garage', 'rects': [(0.0, 0.0, Wd, L)], 'stories': 1,
                       'foundation': FOUNDATIONS[fdn][1], 'pitch': pitch, 'overhang_in': oh,
                       'framing': fr, 'style': 'gable', 'stud_spacing': 16, 'wall_ht_ft': 9.0,
                       'ridge': 'y'}}
        out.append((name, p))
    groups.append(('📐  Library - Detached garages', out))

    # 7) Sheds.
    out = []
    for i, (w, l) in enumerate([(8, 8), (8, 10), (8, 12), (10, 10), (10, 12), (10, 14),
                                (10, 16), (12, 12), (12, 16), (12, 20), (12, 24), (9 + 7 / 12, 13)]):
        Wd, L = w * FT, l * FT
        pitch = (4, 6, 8, 12, 5, 3)[i % 6]
        fdn_lbl = ('Posts (4x4)', 'Concrete Pad (Slab)', 'Footer & CMU Block')[i % 3]
        fkey = ('posts', 'slab', 'footer_block')[i % 3]
        oh = (12, 6, 0)[i % 3]
        dw = 72.0 if w >= 10 else 36.0
        items = [room(0, 0, Wd, L, 'Shed'), door((Wd - dw) / 2, 0, dw, 80, 0, 'entry'),
                 window(0, L / 2 - 12, 0, L / 2 + 12, 36)]
        for e in outline_edges([(0.0, 0.0, Wd, L)]):
            items.append(wall(*e))
        items.append(roof(-oh, -oh, Wd + 2 * oh, L + 2 * oh, pitch, 'y', oh, 'Shed roof'))
        name = f'Shed {size_text(w, l)} stick gable {pitch}/12, {fdn_lbl.lower()}'
        p = {'_type_label': 'Shed', '_desc': name, '_draw': 'items', '_items': items,
             '_foundation_label': fdn_lbl, 'joist_size': '2x6', 'post_spacing_x_ft': float(min(8, w)),
             'post_spacing_y_ft': 8.0, 'post_height_ft': 2.0, 'stud_size': '2x4', 'stud_spacing': 16,
             'ceiling_ht_ft': 8.0, 'plate_count': 2, 'surface_mode': 'walls', 'floor_system': '2x10',
             'decking_type': 'plywood', 'roof_framing': 'stick', 'stick_roof_style': 'gable',
             'roof_pitch': pitch, 'rafter_spacing': 16, 'rafter_overhang_ft': oh / FT,
             'siding_type': 'wood', 'roofing_type': 'shingles', 'waste_pct': 10,
             'includes': _includes(drywall=False, insulation=False, flooring=False, trim=False),
             '_case': {'kind': 'shed', 'rects': [(0.0, 0.0, Wd, L)], 'stories': 1,
                       'foundation': fkey, 'pitch': pitch, 'overhang_in': oh, 'framing': 'stick',
                       'style': 'gable', 'stud_spacing': 16, 'wall_ht_ft': 8.0, 'ridge': 'y'}}
        out.append((name, p))
    groups.append(('📐  Library - Sheds', out))

    # 8) Freestanding decks (Deck type), with and without awning / pergola.
    out = []
    for i, (w, l) in enumerate([(8, 10), (10, 12), (12, 12), (12, 16), (12, 20), (14, 20),
                                (14, 24), (16, 16), (16, 24), (10 + 7 / 12, 15), (20, 30),
                                (12, 32), (18, 24), (10, 40)]):
        Wd, L = l * FT, w * FT
        cover = (None, 'awning', None, 'pergola')[i % 4]
        items = [room(0, 0, Wd, L, 'Deck'), joist_fill(0, 0, Wd, L, 'h' if Wd >= L else 'v')]
        name = f'Deck {size_text(w, l)} freestanding' + (f' with {cover}' if cover else '')
        p = {'_type_label': 'Deck', '_desc': name, '_draw': 'items', '_items': items,
             '_foundation_label': 'Posts (6x6)', 'joist_size': '2x10', 'post_spacing_x_ft': 8.0,
             'post_spacing_y_ft': 8.0, 'post_height_ft': 3.0, 'decking_type': 'deck_board',
             'deck_board_width': 5.5, 'surface_mode': 'rails', 'footing_depth_in': 42,
             'waste_pct': 10,
             'includes': dict(substructure=True, decking=True, walls=True, hardware=True,
                              concrete=True),
             '_case': {'kind': 'deck', 'rects': [(0.0, 0.0, Wd, L)], 'attached': False,
                       'cover': cover}}
        if cover:
            p['_deck_cover'] = {'style': cover, 'roofing': 'metal', 'pitch': 2.0}
        out.append((name, p))
    groups.append(('📐  Library - Decks', out))

    # 9) Pole barns.
    out = []
    for i, (w, l, ht) in enumerate([(24, 24, 10), (24, 32, 10), (30, 40, 12), (30, 48, 12),
                                    (32, 40, 12), (36, 48, 14), (40, 60, 14), (40, 80, 16),
                                    (48, 72, 16), (50, 100, 16), (60, 120, 18), (36, 36, 12),
                                    (26 + 7 / 12, 41, 10), (30, 30, 10), (40, 40, 12),
                                    (24, 48, 10), (44, 64, 14), (30, 60, 12)]):
        Wd, L = w * FT, l * FT
        col_sp = (8.0, 10.0, 12.0)[i % 3]
        truss_sp = 4 if w <= 40 else 8
        oh = 12.0
        pitch = (4, 3, 4, 5, 6, 4)[i % 6]
        items = [room(0, 0, L, Wd, 'Barn'),
                 door(L / 2 - 72, 0, 144, 120, 0, 'overhead'),
                 door(24, 0, 36, 80, 0, 'entry')]
        items.append(roof(-oh, -oh, L + 2 * oh, Wd + 2 * oh, pitch, 'x', oh, 'Barn roof'))
        name = f'Pole barn {size_text(w, l)}x{ht:g} {pitch}/12, posts {col_sp:g} ft o.c.'
        p = {'_type_label': 'Barn (Pole Barn)', '_desc': name, '_draw': 'items', '_items': items,
             'pb_col_size': '6x6' if w <= 40 else '6x8', 'pb_col_spacing_ft': col_sp,
             'pb_col_embed_ft': 4.0, 'pb_col_height_ft': float(ht), 'pb_girt_spacing_in': 36,
             'pb_truss_spacing_ft': truss_sp, 'pb_purlin_spacing_in': 24,
             'pb_roof_cladding': 'metal', 'pb_wall_cladding': 'metal', 'pb_skirt_type': 'pt_skirt',
             'pb_floor_type': 'gravel', 'roof_pitch': pitch, 'rafter_overhang_ft': oh / FT,
             'waste_pct': 10,
             'includes': dict(walls=True, hardware=True, concrete=True, roof=True, roofing=True,
                              siding=True, doors_windows=True),
             '_case': {'kind': 'pole_barn', 'rects': [(0.0, 0.0, L, Wd)], 'width_ft': w,
                       'length_ft': l, 'height_ft': ht, 'col_sp_ft': col_sp,
                       'truss_sp_ft': truss_sp, 'pitch': pitch, 'overhang_in': oh}}
        out.append((name, p))
    groups.append(('📐  Library - Pole barns', out))

    # 10) Open structures: porch, carport, lean-to, pergola, gazebo.
    out = []
    for i, (kind, lbl, w, l) in enumerate([('porch', 'Covered Porch', 8, 16), ('porch', 'Covered Porch', 10, 24),
                                           ('carport', 'Carport', 20, 20), ('carport', 'Carport', 24, 24),
                                           ('lean_to', 'Lean-To', 10, 16), ('lean_to', 'Lean-To', 12, 24),
                                           ('pergola', 'Pergola', 12, 12), ('pergola', 'Pergola', 14, 20),
                                           ('gazebo', 'Gazebo', 12, 12), ('carport', 'Carport', 20, 30)]):
        Wd, L = l * FT, w * FT
        roof_t = {'pergola': 'open', 'carport': 'metal', 'porch': 'shingles', 'gazebo': 'shingles',
                  'lean_to': 'metal'}[kind]
        items = [room(0, 0, Wd, L, lbl)]
        name = f'{lbl} {size_text(w, l)}, {roof_t} top'
        p = {'_type_label': lbl, '_desc': name, '_draw': 'items', '_items': items,
             'os_post_size': '6x6', 'os_post_height_ft': 8.0, 'os_post_spacing_ft': 8.0,
             'os_beam_size': '2x10', 'os_rafter_size': '2x8', 'os_rafter_spacing_in': 16,
             'os_slat_spacing_in': 6.0, 'os_roof_type': roof_t, 'waste_pct': 10,
             'includes': dict(hardware=True, concrete=True, roof=True),
             '_case': {'kind': 'open', 'open_kind': kind, 'rects': [(0.0, 0.0, Wd, L)]}}
        out.append((name, p))
    groups.append(('📐  Library - Porches, carports and open structures', out))
    return groups


_CACHE = None


def library():
    global _CACHE
    if _CACHE is None:
        _CACHE = build_library()
    return _CACHE


def all_presets():
    return [(g, n, p) for g, items in library() for n, p in items]


def library_preset_groups():
    """The ~180 generated drawings as preset groups. Not registered since
    owner t886u: the four drawn owner test drawings replace the bulk library."""
    out = []
    for g, items in library():
        out.append((g, [(n, {k: v for k, v in p.items() if k != '_case'}) for n, p in items]))
    return out


# Owner test drawings (owner t886u, 2026-12-06): the four drawings drawn in the
# drawing board with the app's own tools and saved as .acad in
# owner-test-drawings/. Each becomes a preset in one picker group. The folder
# is read at start-up; when it is missing (a packaged build without it) the
# group is simply absent.
OWNER_DRAWINGS = (
    ('OWNER4-home.acad', 'Owner test - Home 48x32 + 20x16 ell, crawl, stick gable 6/12'),
    ('OWNER4-pole-barn.acad', 'Owner test - Pole barn 30x40, metal, 4/12'),
    ('OWNER4-shed.acad', 'Owner test - Shed 10x12 on slab, gable 6/12'),
    ('OWNER4-deck.acad', 'Owner test - Deck 12x16 on a ledger, stair, guard'),
)
_EST_KEYS = ('roof_framing', 'stick_roof_style', 'rafter_overhang_ft', 'roof_pitch',
             'ceiling_ht_ft', 'floor_system', 'crawl_space_ht_in', 'joist_size')


def owner_preset_groups(folder=None):
    import json
    import os
    folder = folder or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    'owner-test-drawings')
    out = []
    for fname, name in OWNER_DRAWINGS:
        path = os.path.join(folder, fname)
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        est = data.get('estimator') or {}
        p = {'_type_label': est.get('building_type_label') or 'House - Single Story',
             '_desc': name, '_draw': 'items', '_items': list(data.get('items') or [])}
        if est.get('foundation_label'):
            p['_foundation_label'] = est['foundation_label']
        for k in _EST_KEYS:
            if k in est:
                p[k] = est[k]
        if 'pole' in fname:
            p['includes'] = dict(walls=True, hardware=True, concrete=True, roof=True,
                                 roofing=True, siding=True, doors_windows=True)
        out.append((name, p))
    return [('\U0001F4D0  Owner test drawings', out)] if out else []


def preset_groups():
    """Groups for mainwindow._EST_PRESET_GROUPS (owner t886u: the four drawn
    owner test drawings only)."""
    return owner_preset_groups()


# ── Bundled house preset drawings (assets/presets/*.acad) ────────────────────
# assets/ is recursively packaged in both build_msi.ps1 and build_msix.ps1.
HOUSE_PRESETS: tuple[tuple[str, str], ...] = (
    ('4-Bed 2-Story', '4bed-2story.acad'),
    ('A-Frame', 'a-frame.acad'),
    ('Barndominium', 'barndominium.acad'),
    ('Brick Saltbox Colonial', 'brick-saltbox-colonial.acad'),
    ('Cape Cod', 'cape-cod.acad'),
    ('Carriage House ADU', 'carriage-house-adu.acad'),
    ('Colonial', 'colonial.acad'),
    ('Coastal Pier Cottage', 'coastal-pier-cottage.acad'),
    ('Craftsman Ranch', 'craftsman-ranch.acad'),
    ('Gambrel Barn Home', 'gambrel-barn-home.acad'),
    ('Dutch Colonial', 'dutch-colonial.acad'),
    ('Flat Modern Coastal', 'flat-modern-coastal.acad'),
    ('French Country', 'french-country.acad'),
    ('Hillside Split-Level', 'hillside-split-level.acad'),
    ('H-Plan Farmhouse', 'hplan-farmhouse.acad'),
    ('L-Shape Barndominium', 'barndominium-lshape.acad'),
    ('Lake House', 'lake-house.acad'),
    ('Mediterranean Courtyard', 'mediterranean-courtyard.acad'),
    ('Mid-Century Shed Courtyard', 'midcentury-shed-courtyard.acad'),
    ('Metal Wainscot Farmhouse', 'metal-wainscot-farmhouse.acad'),
    ('Pole Barn Shop', 'pole-barn-shop.acad'),
    ('Prairie Hip Ranch', 'prairie-hip-ranch.acad'),
    ('Modern Contemporary', 'modern-contemporary.acad'),
    ('Mountain Cabin Loft', 'mountain-cabin-loft.acad'),
    ('Southern Veranda Hip', 'southern-veranda-hip.acad'),
    ('Spanish Mission Stucco Villa', 'spanish-mission-villa.acad'),
    ('Split-Foyer Bi-Level', 'split-foyer-bilevel.acad'),
    ('Timber-Frame Mountain Lodge', 'timber-mountain-lodge.acad'),
    ('Tudor', 'tudor.acad'),
    ('Victorian', 'victorian.acad'),
    ('Walkout Ranch', 'walkout-ranch.acad'),
    ('Wrap-Around Porch Farmhouse', 'wrap-around-porch-farmhouse.acad'),
    ('Modern A-Frame Cabin', 'modern-aframe-cabin.acad'),
    ('Queen Anne Victorian', 'queen-anne-victorian.acad'),
    ('American Foursquare', 'american-foursquare.acad'),
    ('Charleston Single House', 'charleston-single-house.acad'),
    ('Monitor Barn Residence', 'monitor-barn-residence.acad'),
    ('Appalachian Dogtrot Cabin', 'appalachian-dogtrot-cabin.acad'),
    ('Pueblo Revival Adobe', 'pueblo-revival-adobe.acad'),
    ('Shouse Metal Barndominium', 'shouse-metal-barndo.acad'),
    ('New Orleans Shotgun', 'new-orleans-shotgun.acad'),
    ('English Cotswold Stone Cottage', 'english-cotswold-cottage.acad'),
    ('Greek Revival', 'greek-revival.acad'),
    ('Italianate Villa', 'italianate-villa.acad'),
    ('Acadian Creole Cottage', 'acadian-creole-cottage.acad'),
    ('Kentucky Metal-Roof Country Homestead', 'kentucky-metal-homestead.acad'),
    ('Pole Barn Horse Stable', 'pole-barn-horse-stable.acad'),
    ('Custom Multi-Roof Craftsman Bungalow', 'custom-roof-craftsman-bungalow.acad'),
    ('Gambrel Metal Barndominium', 'gambrel-metal-barndominium.acad'),
    ('Second Empire Mansard Manor', 'second-empire-mansard-manor.acad'),
    ('Saltbox Ribbed Metal Farmhouse', 'saltbox-ribbed-metal-farmhouse.acad'),
    ('Swiss Alpine Chalet', 'swiss-alpine-chalet.acad'),
    ('Pole Barn RV & Boat Storage', 'pole-barn-rv-boat-storage.acad'),
    ('Georgian Brick Manor', 'georgian-brick-manor.acad'),
    ('U-Shape Metal Barndominium', 'u-shape-metal-barndominium.acad'),
    ('Northwest Contemporary Clerestory', 'northwest-contemporary-clerestory.acad'),
    ('Pole Barn Double Lean-To', 'pole-barn-double-leanto.acad'),
)


def house_presets_dir(base_dir: Path | None = None) -> Path:
    """Folder holding the bundled house preset .acad files."""
    root = Path(base_dir) if base_dir is not None else Path(__file__).resolve().parent
    return root / 'assets' / 'presets'


def list_house_presets(base_dir: Path | None = None) -> list[tuple[str, Path]]:
    """Return (display_name, path) for every bundled house preset present on disk.

    Known styles keep their curated names in alphabetical order; any additional
    .acad files placed in assets/presets/ are included automatically.
    """
    pdir = house_presets_dir(base_dir)
    if not pdir.is_dir():
        return []
    known = {fn.lower(): label for label, fn in HOUSE_PRESETS}
    found: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for label, fn in HOUSE_PRESETS:
        p = pdir / fn
        if p.is_file():
            found.append((label, p))
            seen.add(fn.lower())
    for p in sorted(pdir.glob('*.acad'), key=lambda q: q.name.lower()):
        if p.name.lower() in seen:
            continue
        label = known.get(p.name.lower()) or p.stem.replace('-', ' ').replace('_', ' ').title()
        found.append((label, p))
    return found


def house_preset_path(filename: str, base_dir: Path | None = None) -> Path:
    """Resolve a preset filename inside assets/presets/."""
    return house_presets_dir(base_dir) / filename
