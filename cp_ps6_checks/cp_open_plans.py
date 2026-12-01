# -*- coding: utf-8 -*-
"""CP r11: generated plans WITH openings for the renderer look shots and tests.

tests/_general_plans.py (CQ) has no windows or doors, so the window / door material checks use these.
Same serialised item dicts canvas.paste_items reads; built from code, no .acad files, nothing of the
owner's.  Units: plan inches, x right, y down the sheet."""
from __future__ import annotations

import uuid

FT = 12.0


def _wall(x1, y1, x2, y2, story=None):
    d = {'type': 'wall', 'x1': x1 * FT, 'y1': y1 * FT, 'x2': x2 * FT, 'y2': y2 * FT, 'wall_type': 'exterior_6'}
    if story is not None:
        d['_story'] = story
    return d


def _rect(w, l, story=None):
    return [_wall(0, 0, w, 0, story), _wall(w, 0, w, l, story), _wall(w, l, 0, l, story), _wall(0, l, 0, 0, story)]


def _room(w, l, label, story=None):
    d = {'type': 'room', 'x': 0.0, 'y': 0.0, 'w': w * FT, 'h': l * FT, 'label': label}
    if story is not None:
        d['_story'] = story
    return d


def _win(x1, y1, x2, y2, height=48, story=None):
    d = {'type': 'window', 'x1': x1 * FT, 'y1': y1 * FT, 'x2': x2 * FT, 'y2': y2 * FT, 'height': height}
    if story is not None:
        d['_story'] = story
    return d


def _door(x, y, width=36, height=80, rotation=0, style='entry', story=None):
    d = {'type': 'door', 'x': x * FT, 'y': y * FT, 'width': width, 'height': height, 'rotation': rotation,
         'door_style': style, 'direction': 'in'}
    if story is not None:
        d['_story'] = story
    return d


def _twostory_open():
    """gen:twostory's 28 x 36 ft box, both storeys, with first-floor windows on every wall, an entry
    door on the front gable wall and a glass slider on the long east wall.  Openings are first floor
    only: WindowItem / DoorItem.from_dict (items.py) do not read '_story', so a pasted upper-floor
    opening would land on the first floor on top of the one below."""
    W, L = 28, 36
    out = _rect(W, L) + [_room(W, L, 'Down')] + _rect(W, L, 2) + [_room(W, L, 'Up', 2)]
    out += [_win(3, 0, 6, 0), _win(22, 0, 25, 0)]                                  # front (y = 0)
    out += [_win(4, L, 7, L), _win(21, L, 24, L)]                                  # back
    out += [_win(0, 5, 0, 8), _win(0, 16, 0, 19), _win(0, 28, 0, 31)]              # west
    out += [_win(W, 5, W, 8), _win(W, 28, W, 31)]                                  # east
    out += [_door(12.5, 0, 36, 80, 0, 'entry'),                                    # front entry
            _door(W, 15, 72, 80, 90, 'glass')]                                     # east slider
    return out


PLANS = {'twostory_open': _twostory_open}


def plan_items(name):
    out = []
    for d in PLANS[name]():
        d = dict(d)
        d.setdefault('id', str(uuid.uuid5(uuid.NAMESPACE_URL, 'denncad-cp-open/%s/%d' % (name, len(out)))))
        out.append(d)
    return out