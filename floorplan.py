"""
floorplan.py — parametric residential floor-plan generator for DennCad.

Given a footprint (feet) and a room *program*, produce editable canvas items
(RoomItem / WallItem / DoorItem / WindowItem) that tile the footprint into a
simple, uncrowded layout.  Coordinates are scene inches.  Fixtures are omitted
by design — this lays out rooms, partitions, doors and windows only, all fully
editable on the canvas and taken off by the estimator (drawn rooms → sections,
drawn walls → framing, drawn doors/windows → headers + framing).

A program is a list of horizontal *bands* that stack up the footprint; each band
is split into side-by-side rooms.  This representation always tiles perfectly
(no gaps or overlaps), which keeps the estimator's area take-off correct.

    band = (height_fraction, [(room_label, width_fraction), ...])

width fractions within a band sum to 1.0; band height fractions sum to 1.0.
"""
from __future__ import annotations

from items import RoomItem, WallItem, DoorItem, WindowItem, TextItem

# program_key -> (label_suffix, [bands])
# A column is (label, width_fraction) or a stack (width_fraction, [(label, height_fraction)]).
# Stacks keep a bath from running the full depth of the bedroom beside it.
# Width is the front wall; bands step from the entry toward the back.
# Room mixes follow common narrow-front cottage and ranch plans: public rooms
# at the entry, bedrooms behind, a bath beside the kitchen or as an ensuite.
LAYOUTS: dict[str, tuple[str, list]] = {
    'studio': ('Studio', [
        (0.62, [('Living / Kitchen', 1.0)]),
        (0.38, [('Bath', 0.36), ('Bedroom', 0.64)]),
    ]),
    'h_1br1ba': ('1BR / 1BA', [
        (0.55, [('Living', 0.55), ('Kitchen', 0.45)]),
        (0.45, [('Bedroom', 0.62), ('Bath', 0.38)]),
    ]),
    'cabin_1br': ('1BR / 1BA', [
        (0.55, [('Living', 0.60), ('Kitchen', 0.40)]),
        (0.45, [('Bedroom', 0.65), ('Bath', 0.35)]),
    ]),
    # 24×40, 960 sf. Living and kitchen across the front. Each bedroom
    # opens to that front room; the bath and closet sit behind them.
    'ranch_24x40': ('2BR / 1BA', [
        (0.46, [
            ('Living', 0.56),
            ('Kitchen', 0.44),
        ]),
        (0.54, [
            (0.44, [('Bedroom 1', 0.64), ('W.I.C.', 0.36)]),
            (0.56, [('Bedroom 2', 0.62), ('Bath', 0.38)]),
        ]),
    ]),
    # 26×44. Two bedroom suites side by side behind a living/kitchen.
    'h_2br2ba': ('2BR / 2BA', [
        (0.46, [('Living', 0.55), ('Kitchen', 0.45)]),
        (0.54, [
            (0.50, [('Bedroom 1', 0.64), ('Bath 1', 0.36)]),
            (0.50, [('Bedroom 2', 0.64), ('Bath 2', 0.36)]),
        ]),
    ]),
    # 28×48, 1,344 sf. Living and kitchen, then two bedrooms and a bath,
    # a cross hall, and the owner's suite at the back.
    'ranch_28x48': ('3BR / 2BA', [
        (0.32, [
            ('Living', 0.56),
            ('Kitchen', 0.44),
        ]),
        (0.28, [
            ('Bedroom 2', 0.34),
            ('Bedroom 3', 0.34),
            ('Bath', 0.32),
        ]),
        (0.08, [('Hall', 1.0)]),
        (0.32, [
            ('Master Bedroom', 0.62),
            (0.38, [('W.I.C.', 0.40), ('Master Bath', 0.60)]),
        ]),
    ]),
    # 32×54, 1,728 sf. Bedrooms flank a hall bath. The hall lines up
    # with the master suite so that suite does not open through a bedroom.
    'ranch_32x54': ('3BR / 2BA', [
        (0.42, [
            ('Living', 0.52),
            (0.48, [('Kitchen', 0.68), ('Laundry', 0.32)]),
        ]),
        (0.26, [
            ('Bedroom 2', 0.34),
            (0.32, [('Bath', 0.55), ('Hall', 0.45)]),
            ('Bedroom 3', 0.34),
        ]),
        (0.32, [
            ('Master Bedroom', 0.64),
            (0.36, [('W.I.C.', 0.40), ('Master Bath', 0.60)]),
        ]),
    ]),
    # 36×60 one-story, 2,160 sf. Public rooms, a bedroom wing, a cross
    # hall, then the owner's suite.
    'ranch_36x60': ('4BR / 2BA', [
        (0.34, [
            (0.56, [('Living', 0.70), ('Utility', 0.30)]),
            ('Kitchen', 0.44),
        ]),
        (0.28, [
            ('Bedroom 2', 0.25),
            ('Bedroom 3', 0.25),
            ('Bath', 0.24),
            ('Bedroom 4', 0.26),
        ]),
        (0.08, [('Hall', 1.0)]),
        (0.30, [
            ('Master Bedroom', 0.62),
            (0.38, [('W.I.C.', 0.40), ('Master Bath', 0.60)]),
        ]),
    ]),
    # Single-room templates (one labelled room in the footprint).
    'room_master': ('Master Suite', [
        (0.68, [('Master Bedroom', 1.0)]),
        (0.32, [('W.I.C.', 0.45), ('Master Bath', 0.55)]),
    ]),
    'room_bath': ('Bathroom', [(1.0, [('Bathroom', 1.0)])]),
    'room_kitchen': ('Kitchen', [(1.0, [('Kitchen', 1.0)])]),
    'room_bedroom': ('Bedroom', [(1.0, [('Bedroom', 1.0)])]),
    'room_living': ('Living Room', [(1.0, [('Living Room', 1.0)])]),
    'room_office': ('Office', [(1.0, [('Office', 1.0)])]),
    'room_laundry': ('Laundry / Utility', [(1.0, [('Laundry', 1.0)])]),
    'room_dining': ('Dining Room', [(1.0, [('Dining', 1.0)])]),
    # Pole-barn interior: mostly open, with an enclosed shop/office corner.
    'pb_shop': ('Shop + Office', [
        (0.72, [('Open Bay', 1.0)]),
        (0.28, [('Shop', 0.62), ('Office', 0.24), ('Bath', 0.14)]),
    ]),
}

# Two-story programs: (label_suffix, main_floor_bands, upper_floor_bands).
# The main floor is taken off; the upper floor is drawn as an editable
# *reference* and the estimate applies the standard 2-story (×2) multiplier.
TWO_STORY: dict[str, tuple[str, list, list]] = {
    # 26×40, about 1,040 sf a floor. Foyer lines up with the upstairs stairs.
    # Stairs stay the same width and depth as the foyer below them.
    'ts_26x40': ('3BR / 2.5BA', [
        (0.46, [('Foyer / Stairs', 0.36), ('Living', 0.64)]),
        (0.54, [
            (0.62, [('Kitchen', 0.58), ('Dining', 0.42)]),
            (0.38, [('Pantry', 0.55), ('Half Bath', 0.45)]),
        ]),
    ], [
        (0.46, [
            ('Stairs', 0.36),
            (0.64, [('Master Bedroom', 0.60), ('Master Bath', 0.40)]),
        ]),
        (0.10, [('Hall', 1.0)]),
        (0.44, [
            (0.52, [('Bedroom 2', 0.58), ('Bath 2', 0.42)]),
            ('Bedroom 3', 0.48),
        ]),
    ]),
    # 28×44. Kitchen and dining share the left rear. Upstairs, a cross
    # hall sits under the stairs so every bedroom has its own door.
    'ts_28x44': ('3BR / 2.5BA', [
        (0.44, [('Foyer / Stairs', 0.32), ('Living', 0.68)]),
        (0.56, [
            (0.64, [('Kitchen', 0.56), ('Dining', 0.44)]),
            (0.36, [('Office', 0.64), ('Half Bath', 0.36)]),
        ]),
    ], [
        (0.44, [
            ('Stairs', 0.32),
            ('Master Bedroom', 0.42),
            (0.26, [('W.I.C.', 0.44), ('Master Bath', 0.56)]),
        ]),
        (0.10, [('Hall', 1.0)]),
        (0.46, [
            (0.52, [('Bedroom 2', 0.60), ('Bath 2', 0.40)]),
            (0.48, [('Bedroom 3', 0.60), ('Study', 0.40)]),
        ]),
    ]),
    # 32×44, four bedrooms up, office and half bath down.
    'ts_32x44': ('4BR / 2.5BA', [
        (0.42, [('Foyer / Stairs', 0.28), ('Living', 0.72)]),
        (0.58, [
            (0.68, [('Kitchen', 0.55), ('Dining', 0.45)]),
            (0.32, [('Office', 0.62), ('Half Bath', 0.38)]),
        ]),
    ], [
        (0.42, [
            ('Stairs', 0.28),
            ('Master Bedroom', 0.48),
            (0.24, [('W.I.C.', 0.42), ('Master Bath', 0.58)]),
        ]),
        (0.10, [('Hall', 1.0)]),
        (0.48, [
            (0.34, [('Bedroom 2', 0.52), ('Bedroom 4', 0.48)]),
            (0.32, [('Bath 2', 0.70), ('Closet', 0.30)]),
            (0.34, [('Bedroom 3', 0.64), ('Study', 0.36)]),
        ]),
    ]),
    # 36×48. Wider public rooms, laundry on the main floor, four bedrooms up.
    'ts_36x48': ('4BR / 2.5BA', [
        (0.40, [('Foyer / Stairs', 0.26), ('Living', 0.74)]),
        (0.60, [
            (0.64, [('Kitchen', 0.52), ('Dining', 0.48)]),
            (0.36, [('Laundry', 0.34), ('Office', 0.40), ('Half Bath', 0.26)]),
        ]),
    ], [
        (0.40, [
            ('Stairs', 0.26),
            ('Master Bedroom', 0.50),
            (0.24, [('W.I.C.', 0.44), ('Master Bath', 0.56)]),
        ]),
        (0.09, [('Hall', 1.0)]),
        (0.51, [
            (0.36, [('Bedroom 2', 0.50), ('Bedroom 4', 0.50)]),
            (0.28, [('Bath 2', 0.66), ('Closet', 0.34)]),
            (0.36, [('Bedroom 3', 0.62), ('Study', 0.38)]),
        ]),
    ]),
    # 36×60 two-story, 2,160 sf a floor. Guest room down, four bedrooms up.
    'ts_36x60': ('5BR / 2.5BA', [
        (0.36, [('Foyer / Stairs', 0.24), ('Living', 0.76)]),
        (0.34, [
            ('Kitchen', 0.46),
            ('Dining', 0.32),
            (0.22, [('Pantry', 0.55), ('Half Bath', 0.45)]),
        ]),
        (0.30, [
            ('Office', 0.34),
            ('Laundry', 0.28),
            ('Guest', 0.38),
        ]),
    ], [
        (0.36, [
            ('Stairs', 0.24),
            ('Master Bedroom', 0.50),
            (0.26, [('Master Bath', 0.56), ('W.I.C.', 0.44)]),
        ]),
        (0.08, [('Hall', 1.0)]),
        (0.56, [
            (0.34, [('Bedroom 2', 0.46), ('Bedroom 4', 0.54)]),
            (0.30, [('Bath 2', 0.58), ('Closet', 0.42)]),
            (0.36, [('Bedroom 3', 0.55), ('Playroom', 0.45)]),
        ]),
    ]),
}

# Rooms you walk through. Everything else gets a door of its own.
_CIRCULATION = (
    'Living', 'Kitchen', 'Dining', 'Great', 'Foyer', 'Hall', 'Open',
    'Porch', 'Entry', 'Nook', 'Stairs', 'Landing',
)

# Interior/exterior opening sizes (inches)
_ENTRY_DOOR = (36, 80)
_SERVICE_DOOR = (32, 80)
_INT_DOOR = (30, 80)
_WIN_BATH = (24, 36)
_WIN_STD = (36, 48)
_WIN_BIG = (48, 48)


def _is_circulation(label: str) -> bool:
    return any(label.startswith(p) for p in _CIRCULATION)


def _is_bath(label: str) -> bool:
    return 'Bath' in label or label.startswith(('W.C', 'WC'))


def _is_bed(label: str) -> bool:
    return label.startswith(('Bed', 'Master Bed', 'Guest'))


def _is_stack(col) -> bool:
    return isinstance(col[0], (int, float)) and not isinstance(col[0], bool)


def _cells(bands: list) -> list[dict]:
    """Expand bands into fractional room cells (fx, fy, fw, fh, label).

    The last column of a band ends on the footprint edge, and the last
    band ends at the back wall, so float error cannot open a gap.
    """
    cells = []
    y = 0.0
    for bi, (bh, cols) in enumerate(bands):
        y1 = 1.0 if bi == len(bands) - 1 else y + float(bh)
        parsed = []
        for col in cols:
            if _is_stack(col):
                parsed.append(('stack', float(col[0]), list(col[1])))
            else:
                parsed.append(('room', float(col[1]), col[0]))
        wsum = sum(p[1] for p in parsed) or 1.0
        x = 0.0
        for i, (kind, cw, payload) in enumerate(parsed):
            x1 = 1.0 if i == len(parsed) - 1 else x + cw / wsum
            if kind == 'room':
                cells.append({'label': payload, 'fx': x, 'fy': y,
                              'fw': x1 - x, 'fh': y1 - y, 'band': bi})
            else:
                hsum = sum(float(sh) for _lab, sh in payload) or 1.0
                sy = y
                for j, (label, sh) in enumerate(payload):
                    sy1 = y1 if j == len(payload) - 1 else sy + (y1 - y) * (float(sh) / hsum)
                    cells.append({'label': label, 'fx': x, 'fy': sy,
                                  'fw': x1 - x, 'fh': sy1 - sy, 'band': bi})
                    sy = sy1
            x = x1
        y = y1
    return cells


def _overlap(a0, a1, b0, b1, eps=1e-4):
    lo, hi = max(a0, b0), min(a1, b1)
    if hi - lo > eps:
        return lo, hi
    return None


def build_floorplan(w_ft: float, l_ft: float, bands: list,
                    origin: tuple[float, float] = (0.0, 0.0)) -> list:
    """Return canvas items laying out *bands* over a w×l footprint.

    Every room except the entry gets a door into a neighbor. Baths open
    into the bedroom they share a wall with. Windows sit on each exterior
    wall that has room beside a door.
    """
    W, L = w_ft * 12.0, l_ft * 12.0
    ox, oy = origin
    items: list = []

    def X(fx):
        return ox + fx * W

    def Y(fy):
        return oy + fy * L

    cells = _cells(bands)

    for c in cells:
        rm = RoomItem(c['fw'] * W, c['fh'] * L)
        rm.label = c['label']
        rm.setPos(X(c['fx']), Y(c['fy']))
        items.append(rm)

    items.append(WallItem(X(0), Y(0), X(1), Y(0), 'exterior_6'))
    items.append(WallItem(X(1), Y(0), X(1), Y(1), 'exterior_6'))
    items.append(WallItem(X(1), Y(1), X(0), Y(1), 'exterior_6'))
    items.append(WallItem(X(0), Y(1), X(0), Y(0), 'exterior_6'))

    # One interior wall per shared edge, including the walls inside a stack.
    edges = []
    for i, a in enumerate(cells):
        ax0, ay0 = a['fx'], a['fy']
        ax1, ay1 = ax0 + a['fw'], ay0 + a['fh']
        for b in cells[i + 1:]:
            bx0, by0 = b['fx'], b['fy']
            bx1, by1 = bx0 + b['fw'], by0 + b['fh']
            if abs(ay1 - by0) < 1e-4 or abs(by1 - ay0) < 1e-4:
                ov = _overlap(ax0, ax1, bx0, bx1)
                if ov:
                    y = ay1 if abs(ay1 - by0) < 1e-4 else ay0
                    edges.append(('h', ov[0], ov[1], y, a, b))
            if abs(ax1 - bx0) < 1e-4 or abs(bx1 - ax0) < 1e-4:
                ov = _overlap(ay0, ay1, by0, by1)
                if ov:
                    x = ax1 if abs(ax1 - bx0) < 1e-4 else ax0
                    edges.append(('v', x, ov[0], ov[1], a, b))
    for kind, a, b, c0, room_a, room_b in (
            (e[0], e[1], e[2], e[3], e[4], e[5]) for e in edges):
        if kind == 'h':
            items.append(WallItem(X(a), Y(c0), X(b), Y(c0), 'interior'))
        else:
            items.append(WallItem(X(a), Y(b), X(a), Y(c0), 'interior'))

    # ── Doors ────────────────────────────────────────────────────────────
    fronts = [c for c in cells if c['fy'] <= 1e-4]

    def _entry_rank(c):
        bonus = 0.0
        if c['label'].startswith(('Foyer', 'Stairs', 'Living')):
            bonus = 2.0
        return bonus + c['fw']

    entry = max(fronts, key=_entry_rank) if fronts else cells[0]
    occupied = {'front': [], 'back': [], 'left': [], 'right': []}

    def _mark(side, center, width):
        occupied[side].append((center - width / 2.0, center + width / 2.0))

    def _fit(lo, hi, width, prefer):
        if hi - lo < width + 4:
            return None
        half = width / 2.0
        center = lo + (hi - lo) * prefer
        return min(max(center, lo + half + 2), hi - half - 2)

    def _add_door(side, center, width, height, rot=0.0):
        door = DoorItem(width, height)
        if side in ('front', 'back'):
            y = Y(0.0 if side == 'front' else 1.0)
            door.setPos(center - width / 2.0, y)
        else:
            x = X(0.0 if side == 'left' else 1.0)
            door.setRotation(rot)
            door.setPos(x, center - width / 2.0)
        items.append(door)
        _mark(side, center, width)

    ew = _ENTRY_DOOR[0]
    front_lo, front_hi = X(entry['fx']), X(entry['fx'] + entry['fw'])
    if entry['label'].startswith('Open'):
        # Overhead door: jamb posts land the rough opening apart.
        span = front_hi - front_lo
        oh_w = 144.0 if span >= 220.0 else 96.0
        man_w = 36.0
        if span >= oh_w + man_w + 36.0:
            left = front_lo + 18.0
            _add_door('front', left + oh_w / 2.0, oh_w, 96)
            man_c = left + oh_w + 18.0 + man_w / 2.0
            if man_c + man_w / 2.0 <= front_hi - 8.0:
                _add_door('front', man_c, man_w, 80)
        else:
            entry_at = _fit(front_lo, front_hi, ew, 0.35)
            if entry_at is not None:
                _add_door('front', entry_at, ew, _ENTRY_DOOR[1])
    else:
        entry_at = _fit(front_lo, front_hi, ew, 0.35)
        if entry_at is not None:
            _add_door('front', entry_at, ew, _ENTRY_DOOR[1])

    # Side door out of the kitchen when that wall is exterior.
    for c in cells:
        if not c['label'].startswith('Kitchen'):
            continue
        sw = _SERVICE_DOOR[0]
        if c['fx'] <= 1e-4:
            at = _fit(Y(c['fy']), Y(c['fy'] + c['fh']), sw, 0.55)
            if at is not None:
                _add_door('left', at, sw, _SERVICE_DOOR[1], 90)
                break
        if c['fx'] + c['fw'] >= 1 - 1e-4:
            at = _fit(Y(c['fy']), Y(c['fy'] + c['fh']), sw, 0.55)
            if at is not None:
                _add_door('right', at, sw, _SERVICE_DOOR[1], 90)
                break

    def _edge_score(cell, other, length, toward_front):
        score = length
        label = cell['label']
        other_l = other['label']
        # Owner's bath opens into the owner's bedroom. A shared bath opens
        # to the hall when it has one. A bedroom does not cut through another.
        if _is_bath(label) and label.startswith('Master') and _is_bed(other_l):
            score += 1200
        elif _is_bath(label) and (_is_circulation(other_l) or other is entry):
            score += 1000
            if toward_front:
                score += 500
        elif _is_bath(label) and _is_bed(other_l):
            score += 700
        elif label.startswith(('W.I', 'Closet')) and other_l.startswith('Master Bed'):
            score += 1500
        elif label.startswith(('W.I', 'Closet')) and (_is_bed(other_l) or _is_bath(other_l)):
            score += 1000
        elif label.startswith(('Laundry', 'Pantry', 'Utility', 'Mud')) and other_l.startswith('Kitchen'):
            score += 1000
        elif label.startswith('Hall') and other_l.startswith(('Stairs', 'Foyer', 'Living', 'Kitchen')):
            score += 1600
        elif label.startswith('Hall') and (_is_bath(other_l) or _is_circulation(other_l) or other is entry):
            score += 1100
        elif label.startswith('Hall') and _is_bed(other_l):
            score -= 400
        elif _is_bed(label) and _is_bed(other_l):
            score -= 800
        elif _is_circulation(other_l) or other is entry:
            score += 400
            if toward_front:
                score += 400
        if toward_front:
            score += 20
        return score

    used = set()
    order = sorted(
        (c for c in cells if c is not entry),
        key=lambda c: (
            0 if _is_bath(c['label']) or c['label'].startswith(('W.I', 'Closet')) else 1,
            c['fy'], c['fx'],
        ),
    )
    for cell in order:
        choices = []
        for idx, edge in enumerate(edges):
            if idx in used:
                continue
            kind, a, b, c0, ra, rb = edge
            if cell is not ra and cell is not rb:
                continue
            other = rb if cell is ra else ra
            if kind == 'h':
                length = (b - a) * W
                toward_front = abs(c0 - cell['fy']) < 1e-4
            else:
                length = (c0 - b) * L
                toward_front = False
            if length < _INT_DOOR[0] + 4:
                continue
            choices.append((idx, _edge_score(cell, other, length, toward_front)))
        if not choices:
            continue
        idx = max(choices, key=lambda t: t[1])[0]
        used.add(idx)
        kind, a, b, c0, _ra, _rb = edges[idx]
        door = DoorItem(*_INT_DOOR)
        if kind == 'h':
            lo, hi = X(a), X(b)
            at = _fit(lo, hi, _INT_DOOR[0], 0.5)
            if at is None:
                continue
            door.setPos(at - _INT_DOOR[0] / 2.0, Y(c0))
        else:
            lo, hi = Y(b), Y(c0)
            at = _fit(lo, hi, _INT_DOOR[0], 0.5)
            if at is None:
                continue
            door.setRotation(90)
            door.setPos(X(a), at - _INT_DOOR[0] / 2.0)
        items.append(door)

    # ── Windows on every clear exterior stretch ──────────────────────────
    def _window_size(label, span):
        if _is_bath(label) or label.startswith(('W.I', 'Pantry', 'Utility', 'Laundry')):
            return _WIN_BATH
        if label.startswith(('Living', 'Kitchen', 'Dining', 'Great', 'Open')) and span >= 96:
            return _WIN_BIG
        return _WIN_STD

    def _gaps(lo, hi, blocks, margin):
        blocks = sorted(blocks)
        merged = []
        for a, b in blocks:
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        gaps = []
        cursor = lo
        for a, b in merged:
            if a - cursor > 1:
                gaps.append((cursor, a))
            cursor = max(cursor, b)
        if hi - cursor > 1:
            gaps.append((cursor, hi))
        out = []
        for g0, g1 in gaps:
            u0, u1 = g0 + margin, g1 - margin
            if u1 > u0:
                out.append((u0, u1))
        return out

    def _add_window(side, center, ww, wh):
        if side in ('front', 'back'):
            win = WindowItem(ww, 0, wh)
            win.setPos(center - ww / 2.0, Y(0.0 if side == 'front' else 1.0))
        else:
            win = WindowItem(0, ww, wh)
            win.setPos(X(0.0 if side == 'left' else 1.0), center - ww / 2.0)
        items.append(win)
        _mark(side, center, ww)

    for c in cells:
        spans = []
        if c['fy'] <= 1e-4:
            spans.append(('front', X(c['fx']), X(c['fx'] + c['fw'])))
        if c['fy'] + c['fh'] >= 1 - 1e-4:
            spans.append(('back', X(c['fx']), X(c['fx'] + c['fw'])))
        if c['fx'] <= 1e-4:
            spans.append(('left', Y(c['fy']), Y(c['fy'] + c['fh'])))
        if c['fx'] + c['fw'] >= 1 - 1e-4:
            spans.append(('right', Y(c['fy']), Y(c['fy'] + c['fh'])))
        for side, lo, hi in spans:
            ww, wh = _window_size(c['label'], hi - lo)
            for g0, g1 in _gaps(lo, hi, occupied[side], 8):
                if g1 - g0 < ww:
                    continue
                if g1 - g0 >= ww * 2 + 24 and not _is_bath(c['label']):
                    _add_window(side, g0 + (g1 - g0) * 0.32, ww, wh)
                    _add_window(side, g0 + (g1 - g0) * 0.72, ww, wh)
                else:
                    _add_window(side, (g0 + g1) / 2.0, ww, wh)
                break

    return items


def program_footprint(program_key: str) -> tuple[float, float]:
    """Suggested footprint (w_ft, l_ft) for a standalone room template."""
    return {
        'room_master': (16.0, 16.0),
        'room_bath':   (8.0, 10.0),
        'room_kitchen': (12.0, 14.0),
        'room_bedroom': (12.0, 12.0),
        'room_living': (16.0, 18.0),
        'room_office': (10.0, 12.0),
        'room_laundry': (8.0, 10.0),
        'room_dining': (12.0, 14.0),
    }.get(program_key, (24.0, 40.0))


def build_floorplan_2story(w_ft: float, l_ft: float,
                           main_bands: list, upper_bands: list,
                           gap_ft: float = 6.0) -> tuple[list, list]:
    """Return (main_items, upper_items) for a two-story plan.
    The upper floor is stacked below the main floor with a labelled gap; the
    caller marks upper_items as reference-only so the estimate uses the 2-story
    multiplier instead of double-counting foundation and roof."""
    L = l_ft * 12.0
    gap = gap_ft * 12.0
    main = build_floorplan(w_ft, l_ft, main_bands, origin=(0.0, 0.0))
    upper = build_floorplan(w_ft, l_ft, upper_bands, origin=(0.0, L + gap))
    t1 = TextItem('1ST FLOOR', 16); t1.setPos(0.0, -30.0)
    t2 = TextItem('2ND FLOOR  (reference)', 16); t2.setPos(0.0, L + gap - 30.0)
    main.append(t1)
    upper.append(t2)
    return main, upper
"""Starter-house wizard (owner walk Dec 16): beds, baths, stories and a garage
become ordinary editable Room items laid out as a simple plan.

All sizes are inches. The house is a rectangle: living rooms along the front
(top), bedrooms and baths behind, the garage attached on the right. On two
stories the bedrooms and the upstairs bath go on the 2nd floor, over the
1st-floor rooms; downstairs behind the living rooms is a Family room and a
bath."""

FT = 12.0
GARAGE_SIZES = {'none': None, '1': (12 * FT, 22 * FT), '2': (22 * FT, 22 * FT),
                '3': (32 * FT, 22 * FT)}
# One garage wall height for the starter wizard, its note, and the Room Properties /
# Room walls Garage preset (ranch walk: the wizard said 10 ft, the preset differed).
GARAGE_HEIGHTS_FT = (9, 10, 11, 12, 13, 14, 15)
GARAGE_DEFAULT_FT = 10
GARAGE_WALL_IN = GARAGE_DEFAULT_FT * FT


def garage_note(ft=GARAGE_DEFAULT_FT) -> str:
    """The wizard's garage line, from the same number the garage gets."""
    return f'The garage gets {int(ft)} ft walls (Room walls / Garage {int(ft)} ft).'
BED_W, BAND_D, FRONT_D, BATH_W = 12 * FT, 12 * FT, 16 * FT, 8 * FT


def _room(label, x, y, w, h, story=1, **kw):
    d = {'label': label, 'x': float(x), 'y': float(y), 'w': float(w), 'h': float(h),
         'story': int(story)}
    d.update(kw)
    return d


def _baths(out, n, first, x, y, w, story):
    """n baths stacked in one bay."""
    if n <= 0:
        return
    bh = BAND_D / n
    for i in range(n):
        label = 'Bath' if (n == 1 and first == 1) else f'Bath {first + i}'
        out.append(_room(label, x, y + i * bh, w, bh, story=story))


def layout(beds=3, baths=2, stories=1, garage='2', garage_wall_in=None) -> list[dict]:
    beds = max(1, min(6, int(beds)))
    baths = max(1, min(4, int(baths)))
    stories = 2 if int(stories) >= 2 else 1
    garage = str(garage or 'none')
    if garage not in GARAGE_SIZES:
        garage = 'none'
    out: list[dict] = []

    if stories == 1:
        nbay = beds + 1                       # bedrooms + one bath bay
        width = max(36 * FT, nbay * BED_W)
        bay = width / nbay
        for i, label in enumerate(('Living', 'Kitchen', 'Dining')):
            x1 = width if i == 2 else (i + 1) * width / 3.0
            out.append(_room(label, i * width / 3.0, 0, x1 - i * width / 3.0, FRONT_D))
        for i in range(beds):
            out.append(_room(f'Bedroom {i + 1}', i * bay, FRONT_D, bay, BAND_D))
        _baths(out, baths, 1, beds * bay, FRONT_D, width - beds * bay, 1)
    else:
        down_baths = 1 if baths >= 2 else baths
        up_baths = baths - down_baths
        up_bays = beds + (1 if up_baths else 0)
        width = max(36 * FT, up_bays * BED_W)
        for i, label in enumerate(('Living', 'Kitchen', 'Dining')):
            x1 = width if i == 2 else (i + 1) * width / 3.0
            out.append(_room(label, i * width / 3.0, 0, x1 - i * width / 3.0, FRONT_D))
        if down_baths:
            out.append(_room('Family', 0, FRONT_D, width - BATH_W * 1.5, BAND_D))
            _baths(out, down_baths, 1, width - BATH_W * 1.5, FRONT_D, BATH_W * 1.5, 1)
        else:
            out.append(_room('Family', 0, FRONT_D, width, BAND_D))
        # 2nd floor
        out.append(_room('Loft', 0, 0, width, FRONT_D, story=2))
        bay = width / up_bays
        for i in range(beds):
            out.append(_room(f'Bedroom {i + 1}', i * bay, FRONT_D, bay, BAND_D, story=2))
        if up_baths:
            _baths(out, up_baths, down_baths + 1, beds * bay, FRONT_D, width - beds * bay, 2)

    g = GARAGE_SIZES[garage]
    if g:
        gw, gd = g
        depth = FRONT_D + BAND_D
        gh = float(garage_wall_in) if garage_wall_in else GARAGE_WALL_IN
        out.append(_room('Garage', width, depth - gd, gw, gd, height_in=gh))
    return out
