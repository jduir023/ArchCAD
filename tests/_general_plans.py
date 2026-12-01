# -*- coding: utf-8 -*-
"""Generated plans for the DennGL generality sweep (CQ, owner t745u 8:04 PM CT).

Each plan is a list of serialised plan items (the same dicts ``canvas.save_project``
writes and ``canvas.paste_items`` reads), built here from code, never hand-edited
.acad files.  ``opts`` carries 3D view options (roof off) for the live sweep.
Units: plan inches, x right, y down the sheet (DennCad plan frame).
"""
from __future__ import annotations

import math
import uuid

FT = 12.0


def _ring(pts_ft, wall_type='exterior_6', story=None):
    out = []
    n = len(pts_ft)
    for i in range(n):
        (x1, y1), (x2, y2) = pts_ft[i], pts_ft[(i + 1) % n]
        d = {'type': 'wall', 'x1': x1 * FT, 'y1': y1 * FT, 'x2': x2 * FT, 'y2': y2 * FT,
             'wall_type': wall_type}
        if story is not None:
            d['_story'] = story
        out.append(d)
    return out


def _rect(x, y, w, l, **kw):
    return _ring([(x, y), (x + w, y), (x + w, y + l), (x, y + l)], **kw)


def _room(x, y, w, l, label='Room', story=None):
    d = {'type': 'room', 'x': x * FT, 'y': y * FT, 'w': w * FT, 'h': l * FT, 'label': label}
    if story is not None:
        d['_story'] = story
    return d


def _joist(x, y, w, l, spacing=16, direction='h'):
    return {'type': 'joist_fill', 'x': x * FT, 'y': y * FT, 'w': w * FT, 'h': l * FT,
            'spacing': spacing, 'direction': direction}


def _odd():
    # irregular pentagon with a 30 deg and a 60 deg wall (no two walls square)
    return [(0, 0), (36, 0), (36 + 20 * math.cos(math.radians(60)), 20 * math.sin(math.radians(60))),
            (18, 34), (-8, 22)]


PLANS = {
    'shed': (lambda: _rect(0, 0, 8, 10) + [_room(0, 0, 8, 10, 'Shed')], {}),
    'lshape': (lambda: _ring([(0, 0), (44, 0), (44, 20), (22, 20), (22, 38), (0, 38)])
               + [_room(0, 0, 44, 20, 'Living'), _room(0, 20, 22, 18, 'Bed')], {}),
    'ushape': (lambda: _ring([(0, 0), (16, 0), (16, 20), (34, 20), (34, 0), (50, 0), (50, 40), (0, 40)])
               + [_room(0, 20, 50, 20, 'Main'), _room(0, 0, 16, 20, 'West'), _room(34, 0, 16, 20, 'East')], {}),
    'twostory': (lambda: _rect(0, 0, 28, 36) + [_room(0, 0, 28, 36, 'Down')]
                 + _rect(0, 0, 28, 36, story=2) + [_room(0, 0, 28, 36, 'Up', story=2)], {}),
    'oddangle': (lambda: _ring(_odd()) + [_room(4, 4, 24, 16, 'Main')], {}),
    'slab': (lambda: [_room(0, 0, 24, 24, 'Slab')], {}),
    'deck': (lambda: [_joist(0, 0, 16, 12)], {}),
    'house_garage': (lambda: _rect(0, 0, 40, 28) + [_room(0, 0, 40, 28, 'House')]
                     + _rect(52, 4, 24, 24) + [_room(52, 4, 24, 24, 'Garage')], {}),
    'large': (lambda: _rect(0, 0, 80, 60) + [_room(0, 0, 80, 60, 'Hall')], {}),
    'huge': (lambda: _rect(0, 0, 160, 120) + [_room(0, 0, 160, 120, 'Warehouse')], {}),   # > 70 ft from centre
    'noroof': (lambda: _rect(0, 0, 30, 24) + [_room(0, 0, 30, 24, 'Room')], {'roof_off': True}),
    'empty': (lambda: [], {}),
}


def plan_items(name):
    out = []
    for d in PLANS[name][0]():
        d = dict(d)
        d.setdefault('id', str(uuid.uuid5(uuid.NAMESPACE_URL, 'denncad-general/%s/%d' % (name, len(out)))))
        out.append(d)
    return out


def plan_opts(name):
    return dict(PLANS[name][1])