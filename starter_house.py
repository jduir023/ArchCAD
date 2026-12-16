"""Starter-house wizard (owner walk Dec 16): beds, baths, stories and a garage
become ordinary editable Room items laid out as a simple plan.

All sizes are inches. The house is a rectangle: living rooms along the front
(top), bedrooms and baths behind, the garage attached on the right. On two
stories the bedrooms and the upstairs bath go on the 2nd floor, over the
1st-floor rooms; downstairs behind the living rooms is a Family room and a
bath."""
from __future__ import annotations

FT = 12.0
GARAGE_SIZES = {'none': None, '1': (12 * FT, 22 * FT), '2': (22 * FT, 22 * FT),
                '3': (32 * FT, 22 * FT)}
GARAGE_WALL_IN = 10 * FT      # Garage preset default (9-15 ft)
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


def layout(beds=3, baths=2, stories=1, garage='2') -> list[dict]:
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
        out.append(_room('Garage', width, depth - gd, gw, gd, height_in=GARAGE_WALL_IN))
    return out
