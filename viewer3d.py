"""
viewer3d.py — shaded 3D viewer for DennCad.

Builds a solid model from the current drawing: thick walls with door and
window openings, slab / crawl / pier foundations, roofs with eaves, a
stacked second floor, porch posts, joists, and the fixture catalog as
simple masses (cabinets, furniture, stairs, trees). Orbit, cut away, explode
the storeys, or walk the plan.

The window draws that model with a depth buffer when the machine can open
an OpenGL context (viewer3d_gl.py): antialiasing, one sun shadow, and
lap, brick, shingle, and metal courses. The film plane stays vertical, so
a plumb edge stays plumb as the view tips. Profile edges draw only when
that display option is on. paint_faces remains the picture when that
context is missing, which is the offscreen test run. Save Image and
render_model_png stay on the painter.

The view also matches the tools a construction program keeps on its 3D
window: orthographic elevations and a plan, a section plane or a section
box, shaded / clay / hidden-line, profile edges, transparent walls, a sun
by time of day, a floor isolate, and saved camera scenes. The default
picture stays the shaded perspective with the fixed light.

Fixtures are closed multi-part solids (fixture3d.py), not one pale box.

Coordinates: scene inches. Plan X → world X, plan Y → world Y, Z up.
"""
from __future__ import annotations

import crash_log as _crash_log  # CQ-08: logged, not silent
import math
import sys
import os
import numpy as np

from PySide6.QtWidgets import (
    QWidget, QDialog, QVBoxLayout, QHBoxLayout, QComboBox, QPushButton,
    QLabel, QCheckBox, QSlider, QMenu, QColorDialog, QSpinBox,
)
from PySide6.QtGui import (
    QPainter, QColor, QBrush, QPen, QPolygonF, QImage,
    QLinearGradient, QRadialGradient, QFont,
    QShortcut, QKeySequence,
)
from PySide6.QtCore import Qt, QPointF, QPoint, Signal, QTimer

import viewer3d_roof_hw as _roof_hw


# ── Colour presets ────────────────────────────────────────────────────────────
# material keys: ground, floor, wall_ext, wall_int, roof, gable, door, glass, trim
COLOR_PRESETS: dict[str, dict] = {
    'Farmhouse White': {
        'ground': '#4b5744', 'floor': '#b9926a', 'wall_ext': '#ece8de',
        'wall_int': '#dcd6c8', 'roof': '#39414b', 'gable': '#e4e0d6',
        'door': '#5b3a29', 'glass': '#bfe0f2', 'trim': '#ffffff',
        'sky_top': '#1a2632', 'sky_bot': '#4a6780',
    },
    'Modern Gray': {
        'ground': '#5b6350', 'floor': '#c9b79c', 'wall_ext': '#8b9096',
        'wall_int': '#d5d7da', 'roof': '#24282c', 'gable': '#82878d',
        'door': '#20242a', 'glass': '#bfe0f2', 'trim': '#eaeaea',
        'sky_top': '#161b21', 'sky_bot': '#3d4e60',
    },
    'Red Brick': {
        'ground': '#4b5744', 'floor': '#caa46f', 'wall_ext': '#9c4a3a',
        'wall_int': '#e8e2d6', 'roof': '#3c3c3c', 'gable': '#8f4436',
        'door': '#3a2a1e', 'glass': '#bfe0f2', 'trim': '#efe7d8',
        'sky_top': '#1c1a22', 'sky_bot': '#4c4356',
    },
    'Cabin Cedar': {
        'ground': '#46592f', 'floor': '#b98a52', 'wall_ext': '#7a5230',
        'wall_int': '#cdbfa6', 'roof': '#33302a', 'gable': '#6d4a2b',
        'door': '#4a3117', 'glass': '#cfe8f5', 'trim': '#d8c39a',
        'sky_top': '#161f16', 'sky_bot': '#42583a',
    },
    'Coastal Blue': {
        'ground': '#566b4a', 'floor': '#cdb389', 'wall_ext': '#6f93ad',
        'wall_int': '#e6eef4', 'roof': '#2a353c', 'gable': '#5f83a0',
        'door': '#20384a', 'glass': '#d6f0ff', 'trim': '#ffffff',
        'sky_top': '#15222c', 'sky_bot': '#436678',
    },
    'Midnight Tech': {
        'ground': '#161d28', 'floor': '#26303f', 'wall_ext': '#28323f',
        'wall_int': '#33465a', 'roof': '#141b26', 'gable': '#1f2b39',
        'door': '#0d1420', 'glass': '#3fd6ff', 'trim': '#57e0ff',
        'sky_top': '#070b12', 'sky_bot': '#16283c',
    },
    'Warm Sunset': {
        'ground': '#584636', 'floor': '#caa46f', 'wall_ext': '#d98a5a',
        'wall_int': '#f0dcc4', 'roof': '#3a2a2f', 'gable': '#c47a4c',
        'door': '#3a241a', 'glass': '#ffd9a8', 'trim': '#ffe8cf',
        'sky_top': '#2a1526', 'sky_bot': '#c05a38',
    },
}
DEFAULT_PRESET = 'Farmhouse White'

# Filled in under every preset so new masses stay coloured.
MATERIAL_DEFAULTS = {
    'foundation': '#7a756e', 'joist': '#c4a574', 'post': '#8d6239',
    'beam': '#a67c52', 'porch': '#9a7048', 'fascia': '#f4f1ea',
    'soffit': '#e4ddd2', 'ridge': '#2c3238', 'frame': '#f7f4ee',
    'sill': '#efeae2', 'parapet': '#ded8cc', 'ceiling': '#f4f1ea',
    'cabinet': '#d9d0c2', 'appliance': '#c5ccd0', 'furniture': '#6e5344',
    'plumb': '#f2f4f5', 'stair': '#b08968', 'tree': '#2f6b3a',
    'trunk': '#6b4a2a', 'shrub': '#3e7a45', 'vehicle': '#3a4450',
    'shape': '#6a7c90', 'shutter': '#2a3138',
    'deck': '#c4a06a', 'deck_frame': '#8d6239', 'cover_frame': '#8d6239', 'rail': '#f4f1ea',
    'stud': '#e6d3a1', 'plate': '#d7c08a', 'header': '#c4a36a',
    'roof_frame': '#b9926a', 'pole': '#8d6239', 'girt': '#c9a36a',
    'hurricane': '#8a9096',
    'tji_flange': '#c4a06a', 'tji_web': '#d2b06a', 'osb_rim': '#d2b06a',
    'lvl': '#b8894c', 'footing': '#8a8580',
}

# Profiles follow installed vinyl: Royal / Westlake Royal lap, dutch lap,
# board-and-batten, and Portsmouth shake, plus CertainTeed MainStreet,
# Monogram, and Cedar Impressions. Names describe the profile. Colors are
# a factory-style deck, not a copied manufacturer chart.
SIDING_STYLES = (
    {'id': 'lap4', 'label': 'Clapboard 4"',
     'tip': 'MainStreet / Royal double-4 lap. 4 in exposure, light butt shadow.',
     'kind': 'lap', 'exposure': 4.0, 'hi': 1.06, 'lo': 0.74, 'joint': 'bottom'},
    {'id': 'mono4', 'label': 'Deep lap 4"',
     'tip': 'Monogram-style lap. Same 4 in exposure with a deeper shadow line.',
     'kind': 'lap', 'exposure': 4.0, 'hi': 1.08, 'lo': 0.58, 'joint': 'bottom'},
    {'id': 'lap5', 'label': 'Clapboard 5"',
     'tip': 'Double-5 lap. Wider 5 in exposure, light butt shadow.',
     'kind': 'lap', 'exposure': 5.0, 'hi': 1.06, 'lo': 0.74, 'joint': 'bottom'},
    {'id': 'dutch', 'label': 'Dutch lap 4½"',
     'tip': 'Royal / MainStreet dutch lap. Beveled top and a deep cove shadow.',
     'kind': 'lap', 'exposure': 4.5, 'hi': 0.52, 'lo': 1.06, 'joint': 'top'},
    {'id': 'triple3', 'label': 'Triple 3"',
     'tip': 'Triple-3 lap. Narrow 3 in exposure.',
     'kind': 'lap', 'exposure': 3.0, 'hi': 1.05, 'lo': 0.76, 'joint': 'bottom'},
    {'id': 'lap8', 'label': 'Single 8"',
     'tip': 'Single 8 in lap. Wide boards, soft shadow at the butt.',
     'kind': 'lap', 'exposure': 8.0, 'hi': 1.05, 'lo': 0.70, 'joint': 'bottom'},
    {'id': 'batten', 'label': 'Board and batten',
     'tip': 'Board and batten. Smooth boards with a raised strip about every 12 in.',
     'kind': 'batten', 'spacing': 12.0, 'batten': 2.5},
    {'id': 'channel', 'label': 'Vertical channel',
     'tip': 'Vertical groove siding, about a 7 in reveal.',
     'kind': 'batten', 'spacing': 7.0, 'batten': 0.7},
    {'id': 'shake', 'label': 'Cedar shake',
     'tip': 'Cedar Impressions / Portsmouth straight shake. Staggered joints, 7 in courses.',
     'kind': 'shake', 'exposure': 7.0},
    {'id': 'scallop', 'label': 'Scallop',
     'tip': 'Fish-scale scallop shingle. Round bottom edge, staggered courses.',
     'kind': 'scallop', 'exposure': 6.5, 'rise': 0.62, 'width': 8.0},
    {'id': 'halfround', 'label': 'Half-round',
     'tip': 'Half-round shingle. Deeper arch than scallop.',
     'kind': 'scallop', 'exposure': 6.25, 'rise': 0.72, 'width': 6.5},
    {'id': 'beaded', 'label': 'Beaded',
     'tip': 'Beaded seam lap. A small bead at the joint.',
     'kind': 'lap', 'exposure': 4.0, 'hi': 1.04, 'lo': 0.82, 'joint': 'bottom'},
    {'id': 'insulated', 'label': 'Insulated lap',
     'tip': 'Foam-backed lap. Same exposure, a deeper shadow.',
     'kind': 'lap', 'exposure': 4.5, 'hi': 1.10, 'lo': 0.55, 'joint': 'bottom'},
    {'id': 'brick', 'label': 'Brick',
     'tip': 'Running-bond brick with mortar joints.',
     'kind': 'masonry', 'exposure': 2.67, 'bond': 'half'},
    {'id': 'stone', 'label': 'Cut stone',
     'tip': 'Cut stone courses with staggered, varied lengths.',
     'kind': 'masonry', 'exposure': 6.0, 'bond': 'stone'},
    {'id': 'ribbed_metal', 'label': 'Ribbed metal (Mac-D)',
     'tip': 'Pole-barn / Mac-D exposed-fastener ribbed steel panels, 9 in o.c.',
     'kind': 'macdrib', 'spacing': 9.0, 'batten': 1.2},
    {'id': 'stucco', 'label': 'Smooth stucco',
     'tip': 'Smooth stucco field. No courses.',
     'kind': 'smooth'},
)
SIDING_BY_ID = {s['id']: s for s in SIDING_STYLES}
DEFAULT_SIDING = 'lap4'

ROOF_MATERIAL_CHOICES = (
    ('shingles', 'Architectural shingles'),
    ('ribbed_metal', 'Ribbed metal (Mac-D)'),
    ('standing_seam', 'Standing seam metal'),
)
ROOF_MATERIAL_IDS = tuple(k for k, _ in ROOF_MATERIAL_CHOICES)
DEFAULT_ROOF_MATERIAL = 'shingles'

# Approximate vinyl deck colors (colonial white through charcoal and barn tones).
WALL_COLORS = (
    ('Colonial White', '#f7f4ec'),
    ('Snow', '#ffffff'),
    ('Heritage Cream', '#f3e6c4'),
    ('Savannah Wicker', '#e4d3b0'),
    ('Desert Tan', '#d4c09a'),
    ('Sandstone', '#c4b296'),
    ('Natural Clay', '#c2a67e'),
    ('Cypress', '#b59a62'),
    ('Herringbone', '#c2b5a0'),
    ('Sage', '#8b9274'),
    ('Sterling Gray', '#b4b4ae'),
    ('Flagstone', '#8e8e86'),
    ('Granite Gray', '#6e7370'),
    ('Charcoal', '#3e4448'),
    ('Harbor Blue', '#4c6270'),
    ('Pacific Blue', '#6a8ea3'),
    ('Spruce', '#3d5a4c'),
    ('Autumn Red', '#7a3b32'),
    ('Redwood', '#6a4032'),
    ('Brownstone', '#6b5344'),
)

SHUTTER_STYLES = (
    ('No shutters', 'none'),
    ('Louvered', 'louver'),
    ('Raised panel', 'panel'),
    ('Board', 'board'),
)
SHUTTER_LABEL = {key: label for label, key in SHUTTER_STYLES if key != 'none'}
SHUTTER_COLORS = (
    ('Black', '#1b1e22'),
    ('White', '#f7f4ee'),
    ('Cream', '#f3ead7'),
    ('Navy', '#1c2c44'),
    ('Barn Red', '#7a302c'),
    ('Forest', '#24382c'),
    ('Brown', '#4a3426'),
)

CAMERA_VIEWS = {
    'Corner': (0.85, 0.58),
    'Front':  (0.0, 0.30),
    'Left':   (1.5708, 0.34),
    'Right':  (-1.5708, 0.34),     # Duplex walk bug 1: the View list had no Right
    'Rear':   (3.1416, 0.34),
    'Aerial': (0.85, 1.02),
    # Barndo walk bug 3: Top looks down with the plan's top edge at the top of the
    # screen and +x to the right, the way the 2D plan reads (az 0 showed it upside down).
    'Top':    (3.1416, 1.52),
}
# Barndo walk bug 3: the azimuths above are for a house whose front faces the top of the
# plan. camera_view() turns them so Front looks at the side the front entry is on (the
# door with the porch / stoop, or the entry door), Rear at the opposite side, and so on.
_FIXED_VIEWS = ('Top',)
# Orthographic sheets. Azimuth matches the perspective cameras above:
# 0 looks at the front (+Y), +pi/2 looks at the left side, pi looks at the rear.
ELEV_LIMIT = 1.55
ELEVATION_VIEWS = {
    'Front elevation': ('ortho', 0.0, 0.0),
    'Rear elevation': ('ortho', math.pi, 0.0),
    'Left elevation': ('ortho', math.pi / 2.0, 0.0),
    'Right elevation': ('ortho', -math.pi / 2.0, 0.0),
    'Plan': ('ortho', math.pi, ELEV_LIMIT),
}
# Duplex walk bug 1: the View list entry that matches each Elevation sheet
ELEVATION_TO_VIEW = {'Front elevation': 'Front', 'Rear elevation': 'Rear',
                     'Left elevation': 'Left', 'Right elevation': 'Right', 'Plan': 'Top'}
SKY_LOOKS = {
    'day': ('#8eb6d6', '#d7e4ee'),
    'dusk': ('#241628', '#c46a48'),
    'night': ('#070b12', '#182438'),
}
SUN_HOURS = (
    ('Default light', None),
    ('Morning', 8),
    ('Noon', 12),
    ('Afternoon', 16),
)
SECTION_PRESETS = (
    ('Off', None),
    ('Cut the width', {'axis': 'x', 'keep': 0.5}),
    ('Cut the depth', {'axis': 'y', 'keep': 0.5}),
    ('Cut the height', {'axis': 'z', 'keep': 0.62}),
    ('Section box', {
        'x0': 0.22, 'x1': 0.78, 'y0': 0.22, 'y1': 0.78, 'z0': 0.0, 'z1': 0.86,
    }),
)
PERSPECTIVE_STOPS = (
    ('Wide', 0.55),
    ('Natural', 1.0),
    ('Telephoto', 2.0),
)
FLOOR_VIEWS = (
    ('All floors', 0),
    ('Basement', -1),
    ('First floor', 1),
    ('Second floor', 2),
)

ROOF_STYLES = ('gable', 'hip', 'shed', 'flat', 'gambrel', 'mansard', 'aframe')
# Duplex walk bug 6: the 3D window's Foliage switch hides these plan-drawn site plants
# in every renderer (DennGL also drops its yard trees / shrubs through veg_lib.toggles).
FOLIAGE_MATS = frozenset(('tree', 'shrub', 'trunk'))


def foliage_on() -> bool:
    """The owner's Foliage switch (veg_lib.toggles); True when it cannot be read."""
    try:
        from denngl_passes.veg_lib import toggles as _veg_sw
        return bool(_veg_sw.foliage_enabled())
    except Exception:
        _crash_log.note_swallowed('viewer3d.foliage_on')
        return True

_ENTRY_ACCESS = ('porch', 'stoop', 'steps', 'landing')


def wheel_zoom_delta(e):
    """Tudor walk bug 7: the wheel turn to zoom by, in angleDelta units (120 a notch).
    A plain wheel gives angleDelta y; Qt hands a wheel turned with Alt held (and some
    mice / tilt wheels) the x delta instead, and a touchpad may give only pixelDelta.
    Reading y alone left those turns at 0, so the zoom did nothing."""
    try:
        ad = e.angleDelta()
        d = float(ad.y() or ad.x())
    except (AttributeError, TypeError, ValueError):
        d = 0.0
    if not d:
        try:
            pd = e.pixelDelta()
            d = float(pd.y() or pd.x()) * 4.0
        except (AttributeError, TypeError, ValueError):
            d = 0.0
    return d
_ENTRY_STYLES = ('entry', 'glass', 'front', 'craftsman', 'french')


def _mark_porch_side_doors(items):
    """Victorian walk bug 3: runtime flag _porch_side on a story-1 door that opens onto
    a drawn porch or deck. The 3D build splits porches into their own group, so the
    roof / glass step no longer sees them; the flag travels with the door."""
    rooms, porches = _front_room_rects(items)
    porch_only = _porch_only_rects(items)
    if not rooms or not porches:
        return
    for d in items or ():
        if not isinstance(d, dict) or d.get('type') != 'door' or _item_story(d) != 1:
            continue
        try:
            wdt = float(d.get('width_in', d.get('width', 36)) or 36)
            rot = math.radians(float(d.get('rotation', 0) or 0))
            mx = float(d.get('x', 0)) + wdt / 2.0 * math.cos(rot)
            my = float(d.get('y', 0)) + wdt / 2.0 * math.sin(rot)
        except (TypeError, ValueError):
            continue
        side = _door_wall_side(mx, my, rooms)
        if side is None:
            # fall back to the door's own facing: a point just off the door line
            nx, ny = -math.sin(rot), math.cos(rot)
            pts = [(mx + nx * 12.0, my + ny * 12.0), (mx - nx * 12.0, my - ny * 12.0)]
        else:
            pts = [side[2]]
        if any(_in_rects(px, py, porches, pad=12.0) for px, py in pts):
            d['_porch_side'] = True
        if porch_only and any(_in_rects(px, py, porch_only, pad=12.0) for px, py in pts):
            d['_front_porch_side'] = True


def _front_room_rects(items):
    """Story-1 enclosed rooms (no deck / porch / patio) and the porch / deck rects."""
    rooms, porches = [], []
    for d in items or ():
        if not isinstance(d, dict) or d.get('type') != 'room' or _item_story(d) != 1:
            continue
        kind = str(d.get('kind') or '').lower()
        lab = str(d.get('label') or '').lower()
        r = _rect_of(d)
        if not r:
            continue
        if kind in ('deck', 'porch', 'patio') or any(k in lab for k in ('deck', 'porch', 'patio')):
            if kind in ('deck', 'porch') or 'porch' in lab or 'deck' in lab:
                porches.append(r)
            continue
        rooms.append(r)
    return rooms, porches


def _in_rects(x, y, rects, pad=1.0):
    return any(r[0] - pad <= x <= r[2] + pad and r[1] - pad <= y <= r[3] + pad for r in rects)


def _door_wall_side(mx, my, rooms):
    """Victorian walk bug 3: (distance, azimuth, outside point) of the room edge a door
    sits on, when that edge is an outside wall (rooms on one side only). The plan box
    misses a door on a wall that a projecting bay or wing pushes in from the box edge."""
    best = None
    for x0, y0, x1, y1 in rooms:
        # (distance, along-coordinate, edge span, outward normal, azimuth)
        for dist, along, lo, hi, n, az in (
                (abs(my - y0), mx, x0, x1, (0.0, -1.0), 0.0),
                (abs(my - y1), mx, x0, x1, (0.0, 1.0), math.pi),
                (abs(mx - x0), my, y0, y1, (-1.0, 0.0), math.pi / 2.0),
                (abs(mx - x1), my, y0, y1, (1.0, 0.0), -math.pi / 2.0)):
            if dist > 12.0 or along < lo - 6.0 or along > hi + 6.0:
                continue
            if n[0] == 0.0:
                edge = y0 if n[1] < 0 else y1
                out_pt = (mx, edge + n[1] * 8.0)
                in_pt = (mx, edge - n[1] * 8.0)
            else:
                edge = x0 if n[0] < 0 else x1
                out_pt = (edge + n[0] * 8.0, my)
                in_pt = (edge - n[0] * 8.0, my)
            if _in_rects(out_pt[0], out_pt[1], rooms) or not _in_rects(in_pt[0], in_pt[1], rooms):
                continue                    # a shared (inside) wall, or not this room
            if best is None or dist < best[0]:
                best = (dist, az, out_pt)
    return best


_FRONT_ENTRY_STYLES = ('entry', 'front', 'craftsman')


def _patio_rects(items):
    out = []
    for d in items or ():
        if not isinstance(d, dict) or d.get('type') != 'room' or _item_story(d) != 1:
            continue
        kind = str(d.get('kind') or '').lower()
        lab = str(d.get('label') or '').lower()
        if (kind == 'patio' or 'patio' in lab) and not (kind in ('deck', 'porch')
                                                        or 'porch' in lab or 'deck' in lab):
            r = _rect_of(d)
            if r:
                out.append(r)
    return out


def _opens_onto_courtyard(pt, rooms, patios):
    """Mediterranean walk bug 1: the outside point of a door lies in a patio that is
    hemmed in by rooms on three or more sides (a courtyard), not an open rear patio."""
    px, py = pt
    court = None
    for r in patios:
        if r[0] - 12.0 <= px <= r[2] + 12.0 and r[1] - 12.0 <= py <= r[3] + 12.0:
            court = r
            break
    if court is None:
        return False
    x0, y0, x1, y1 = court
    mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    sides = 0
    for qx, qy in ((x0 - 6.0, my), (x1 + 6.0, my), (mx, y0 - 6.0), (mx, y1 + 6.0)):
        if _in_rects(qx, qy, rooms, pad=0.0) or _in_rects(qx, qy, [
                q for q in patios if q is not court], pad=0.0):
            sides += 1
    # a porch / loggia closing the fourth side also counts
    return sides >= 3


def front_entry_azimuth(items):
    """Barndo walk bug 3: how far to turn the camera presets so Front shows the front of
    the house: the outside wall with the front entry (a door with a porch / stoop / steps,
    else an entry-style door). 0 when that is the plan's top edge (None: no entry found),
    pi for the bottom edge, +pi/2 for the left (-x) edge and -pi/2 for the right edge.

    Victorian walk bug 3: the door's side comes from the room edge it sits on, so an
    entry on a wall set back by a projecting bay is not taken for an inside door (that
    left the rear patio door as the only "front" door). When two entry doors tie, the
    one opening onto a porch or deck is the front."""
    rooms, porches = _front_room_rects(items)
    patios = _patio_rects(items)
    porch_only = _porch_only_rects(items)
    if not rooms:
        return None
    bx0, by0 = min(r[0] for r in rooms), min(r[1] for r in rooms)
    bx1, by1 = max(r[2] for r in rooms), max(r[3] for r in rooms)
    best = None
    for d in items or ():
        if not isinstance(d, dict) or d.get('type') != 'door' or _item_story(d) != 1:
            continue
        style = str(d.get('door_style') or '').lower()
        dtype = str(d.get('door_type') or '').lower()
        if style == 'overhead' or dtype == 'overhead':
            continue
        acc = str(d.get('access') or '').lower()
        # Modern Contemporary walk bug 2: a default swing entry door placed by the Door
        # tool omits door_style when saved (style == ''). Treat an exterior default swing
        # door as an entry candidate (and do not treat a sliding patio door as a front
        # entry over a swing/porch entry door).
        if acc in _ENTRY_ACCESS:
            score = 2
        elif style in _ENTRY_STYLES:
            score = 1
        elif not style and dtype not in ('pocket', 'bifold'):
            score = 1
        else:
            score = 0
        if score == 0:
            continue
        try:
            wdt = float(d.get('width_in', d.get('width', 36)) or 36)
            rot = math.radians(float(d.get('rotation', 0) or 0))
            mx = float(d.get('x', 0)) + wdt / 2.0 * math.cos(rot)
            my = float(d.get('y', 0)) + wdt / 2.0 * math.sin(rot)
        except (TypeError, ValueError):
            continue
        side = _door_wall_side(mx, my, rooms)
        if side is not None:
            dist, az, out_pt = side
            # H-plan walk bug 1: a door onto a covered front Porch beats a patio door onto a
            # rear Deck (both were "porch side" and the tie fell to scene order, so Front
            # showed the deck side with the mailbox).
            if d.get('_front_porch_side') or _in_rects(out_pt[0], out_pt[1], porch_only, pad=12.0):
                porch = 2
            elif d.get('_porch_side') or _in_rects(out_pt[0], out_pt[1], porches, pad=12.0):
                porch = 1
            else:
                porch = 0
        else:
            edges = ((abs(my - by0), 0.0), (abs(my - by1), math.pi),
                     (abs(mx - bx0), math.pi / 2.0), (abs(mx - bx1), -math.pi / 2.0))
            dist, az = min(edges, key=lambda e: e[0])
            if dist > 24.0:
                continue                    # an inside door
            porch = 0
        # Mediterranean walk bug 1: doors that tie (a patio glass door in the courtyard
        # and the entry door) were split by scene order, so Front could land on the
        # courtyard door's side. A tie goes to the door with an entry style, then to a
        # door that opens to the outside, not into a courtyard patio between wings.
        entry = 1 if (style in _FRONT_ENTRY_STYLES or not style) and dtype != 'slider' else 0
        out_pt2 = side[2] if side is not None else (mx, my)
        court = 1 if _opens_onto_courtyard(out_pt2, rooms, patios) else 0
        key = (score, porch, entry, -court, -dist)
        if best is None or key > best[0]:
            best = (key, az)
    if best is None and (porch_only or any(isinstance(d, dict) and d.get('_front_porch_side') for d in items or ())):
        # French Country walk bug 1: a plan with a door opening onto a covered Porch
        # (even if door_style was saved as 'overhead' or blank) still faces the porch side.
        for d in items or ():
            if not isinstance(d, dict) or d.get('type') != 'door' or _item_story(d) != 1:
                continue
            try:
                wdt = float(d.get('width_in', d.get('width', 36)) or 36)
                rot = math.radians(float(d.get('rotation', 0) or 0))
                mx = float(d.get('x', 0)) + wdt / 2.0 * math.cos(rot)
                my = float(d.get('y', 0)) + wdt / 2.0 * math.sin(rot)
            except (TypeError, ValueError):
                continue
            side = _door_wall_side(mx, my, rooms)
            if side is None:
                continue
            dist, az, out_pt = side
            if not (d.get('_front_porch_side') or _in_rects(out_pt[0], out_pt[1], porch_only, pad=12.0)):
                continue
            court = 1 if _opens_onto_courtyard(out_pt, rooms, patios) else 0
            key = (1 if wdt <= 48.0 else 0, -court, -dist)
            if best is None or key > best[0]:
                best = (key, az)
    return best[1] if best else None


def front_azimuth(items) -> float:
    """Barndo walk bug 3: how far to turn the camera presets so Front shows the front of
    the house (see front_entry_azimuth). 0 when no entry door is found."""
    az = front_entry_azimuth(items)
    return 0.0 if az is None else az


def front_direction(items):
    """H-plan walk bug 1: the plan's street-side unit vector (x, y) from the front entry
    (the same side View > Front looks at), or None when the plan has no entry door. The
    yard dressing (mailbox, sidewalk, front walk) follows it."""
    az = front_entry_azimuth(items)
    if az is None:
        return None
    return (round(-math.sin(az), 6) + 0.0, round(-math.cos(az), 6) + 0.0)


def _porch_only_rects(items):
    """Story-1 rooms with Kind Porch (or a porch name): the covered front porch."""
    out = []
    for d in items or ():
        if not isinstance(d, dict) or d.get('type') != 'room' or _item_story(d) != 1:
            continue
        kind = str(d.get('kind') or '').lower()
        lab = str(d.get('label') or '').lower()
        if kind == 'porch' or (not kind and 'porch' in lab):
            r = _rect_of(d)
            if r:
                out.append(r)
    return out


def camera_view(name, front_az=0.0):
    """(azimuth, elevation) of a camera preset turned to the house's front (see
    front_azimuth). Top stays oriented like the 2D plan."""
    az, el = CAMERA_VIEWS.get(name, CAMERA_VIEWS['Corner'])
    if name in _FIXED_VIEWS:
        return az, el
    return az + float(front_az or 0.0), el


FOUNDATIONS = (
    ('Slab', 'slab'),
    ('Block (CMU) crawlspace', 'crawl'),    # cq-walk9: Footer & CMU Block on the Materials page
    ('Poured wall', 'poured'),
    ('Piers', 'piers'),
    ('On grade', 'grade'),
    ('Basement', 'basement'),
)
def _qt_amp(text) -> str:
    """Escape '&' so QAction / QAbstractButton show a literal ampersand."""
    return str(text).replace('&', '&&')


DECK_SIDES = (
    ('None', 'none'),
    ('Front', 'front'),
    ('Rear', 'rear'),
    ('Left', 'left'),
    ('Right', 'right'),
)
DECK_DEPTHS_FT = (8, 10, 12, 14, 16)
DEFAULT_DECK_DEPTH_IN = 144

_LIGHT = np.array([-0.5, -0.6, 0.85], float)
_LIGHT = _LIGHT / np.linalg.norm(_LIGHT)
_FILL = np.array([0.45, 0.35, 0.55], float)
_FILL = _FILL / np.linalg.norm(_FILL)

_WALL_T = {
    'interior': 4.0, 'exterior_6': 6.0, 'exterior_8': 8.0, 'structural': 12.0,
}
_FRAMING = {'joist', 'post', 'beam', 'stud', 'plate', 'header', 'roof_frame',
            'pole', 'girt', 'hurricane',
            'tji_flange', 'tji_web', 'osb_rim', 'lvl', 'footing'}
_FIXTURES = {
    'cabinet', 'appliance', 'furniture', 'plumb', 'stair',
    'tree', 'trunk', 'shrub', 'vehicle', 'shape',
}
_SHELL = {
    'wall_ext', 'wall_int', 'roof', 'gable', 'fascia', 'soffit',
    'ridge', 'parapet', 'trim', 'ceiling',
}
# Faces removed with the cut half, so a window doesn't float after its wall goes.
_CUT = _SHELL | {
    'glass', 'frame', 'sill', 'door', 'shutter',
    'joist', 'post', 'beam', 'floor',
    'deck', 'deck_frame', 'rail', 'porch', 'cover_frame',
    'stud', 'plate', 'header', 'roof_frame', 'pole', 'girt', 'hurricane',
    'tji_flange', 'tji_web', 'osb_rim', 'lvl', 'footing',
}
# Inclusive ranks: 0 framing, 1 sheathing, 2 exterior, 3 drywall, 4 furnished.
_STAGE_RANK = {
    'framing': 0, 'sheathing': 1, 'exterior': 2, 'drywall': 3, 'furnished': 4,
}
_STAGE_SPAN = {
    'stud': (0, 0), 'plate': (0, 0), 'header': (0, 0),
    'roof_frame': (0, 0), 'joist': (0, 0), 'pole': (0, 0), 'girt': (0, 0),
    'hurricane': (0, 0),
    'tji_flange': (0, 0), 'tji_web': (0, 0), 'osb_rim': (0, 0),
    'lvl': (0, 0), 'footing': (0, 0),
    'beam': (0, 4),                       # a beam stays with the posts it spans (QB-A17)
    'post': (0, 4), 'foundation': (0, 4), 'ground': (0, 4),
    'porch': (0, 4), 'deck_frame': (0, 4), 'cover_frame': (0, 4),
    # The subfloor is decked before the walls go up (platform framing), so it
    # shows from Framing on; a picked floor is visible there (QB-A16/A17).
    'floor': (0, 4),
    'wall_ext': (1, 4), 'roof': (1, 4), 'gable': (1, 4),
    'fascia': (2, 4), 'soffit': (2, 4), 'ridge': (2, 4), 'parapet': (2, 4),
    'trim': (2, 4), 'glass': (2, 4), 'frame': (2, 4), 'sill': (2, 4),
    'door': (2, 4), 'shutter': (2, 4), 'deck': (2, 4), 'rail': (2, 4),
    'wall_int': (3, 4), 'ceiling': (3, 4),
}
BUILD_STAGES = (
    ('Framing', 'framing'),
    ('Sheathing', 'sheathing'),
    ('Exterior', 'exterior'),
    ('Drywall', 'drywall'),
    ('Furnished', 'furnished'),
)

_FLOOR_SYSTEM = ''
# The estimator's settings (EstimatorSettings) for this build: the 3D framing
# reads its counts, sizes and heights through framing_layout (CQ-21 Batch 4).
# None reads the estimator defaults. build_model sets and restores it.
_EST_SETTINGS = None
# Walls drawn taller under a raised short-side eave (the takeoff's raised-wall
# data, MaterialEstimator.raised_wall_rises): one dict per wall, x1 y1 x2 y2 rise.
_RAISED_EAVE_WALLS: list = []
# Ceiling ledgers already drawn under a raised wall (one per wall run).
_CEILING_LEDGERS: set = set()
# Members drawn by the last build, by kind (framing_layout counts); tests and
# the member-count gate compare it with the takeoff.
_FRAMING_TALLY: dict = {}
_PIECE_FRAMING_TALLY: list = []
_CRAWL_CANT_COUNTS: dict = {}


def _tally(kind, n=1):
    _FRAMING_TALLY[kind] = _FRAMING_TALLY.get(kind, 0) + int(n)


def last_framing_counts() -> dict:
    """Members the last build_model drew, by kind (floor_joist, girder, ...)."""
    return dict(_FRAMING_TALLY)


def last_crawl_cantilever_counts() -> dict:
    """Whole-house crawl Cantilever lines and posts the last build_model drew
    (the same counts the list uses; empty when that path was not used)."""
    return dict(_CRAWL_CANT_COUNTS)


def last_piece_framing_counts() -> list:
    """Per drawn roof piece: label, kind, takeoff counts, 3D drawn counts."""
    return [dict(p) for p in _PIECE_FRAMING_TALLY]


_PLATE_COUNT = 2           # top plates per wall (estimator plate_count: 1 or 2); 3D follows it


def _top_plates_in():
    return 1.5 * (1 if _PLATE_COUNT == 1 else 2)



# Floor framing of an upper storey is built on the walls below it, so in the build
# sequence it arrives with the wall framing, not with the ground-floor deck (QB-A09).
_UPPER_FLOOR_FRAMING = ('joist', 'tji_flange', 'tji_web', 'osb_rim', 'lvl')


def stage_mat(fc):
    """The material a face is STAGED as.  The shaded house foundation wall is
    drawn with the wall-skin pipeline (m 'wall_ext', block wainscot finish) but
    it is poured / laid before the framing, so it shows from the foundation step
    on like any foundation (QB-A05: the house floated at the framing stage).
    Floor framing on storey 2 and up stages as '<mat>_up' (QB-A09)."""
    if fc.get('part') == 'foundation_wall':
        return 'foundation'
    m = fc.get('m')
    if m in _UPPER_FLOOR_FRAMING:
        try:
            if int(fc.get('lift') or 0) >= 2:
                return m + '_up'
        except (TypeError, ValueError):
            pass
    return m


def _stage_allows(mat, rank, ghost=False, subfloor=True):
    """Does a face of material ``mat`` show at stage rank ``rank``?  ``ghost`` (framing ghost)
    keeps every framing member visible at every stage."""
    if not subfloor and mat == 'floor':
        return False                      # session view option: sub-floor not installed
    if ghost and (mat in _FRAMING or (mat.endswith('_up') and mat[:-3] in _FRAMING)):
        return True
    if rank >= SEQ_BASE:
        i = rank - SEQ_BASE
        if mat in _FIXTURES:
            return False                  # fixtures arrive with the finished building
        lo, hi = _SEQ_SPAN.get(mat, (0, 10))
        return lo <= i <= hi
    if mat in _FIXTURES:
        lo, hi = 4, 4
    else:
        lo, hi = _STAGE_SPAN.get(mat, (0, 4))
    return lo <= rank <= hi

# -- Build sequence (owner t813u, Phase 1): finer, ordered construction stages -----------------
# The classic five stages above stay exactly as they were.  The sequence is an extra, ordered set
# of keys 'seq_*' (the last position is the classic 'furnished' = everything built).  Ranks are
# 100 + index so one _stage_allows() serves both.  Spans are (first, last) sequence index.
BUILD_SEQUENCE = (
    ('Site / footings', 'seq_site'),
    ('Foundation', 'seq_foundation'),
    ('Floor framing', 'seq_floor'),
    ('Wall framing', 'seq_walls'),
    ('Roof framing', 'seq_roofframe'),
    ('Sheathing', 'seq_sheath'),
    ('Wrap, windows, doors', 'seq_openings'),
    ('Roofing', 'seq_roofing'),
    ('Siding, decking, exterior', 'seq_exterior'),
    ('Drywall', 'seq_drywall'),
    ('Finished', 'furnished'),
)
SEQ_BASE = 100
_SEQ_LAST = len(BUILD_SEQUENCE) - 1
for _i, (_lab, _key) in enumerate(BUILD_SEQUENCE[:-1]):
    _STAGE_RANK[_key] = SEQ_BASE + _i
_SEQ_SPAN = {
    'ground': (0, 10), 'footing': (0, 2), 'foundation': (1, 10), 'post': (1, 10), 'porch': (1, 10),
    # QB-A17: a real build. The beam stays with its posts; floor joists stay through wall and
    # roof framing (until the deck and sheathing close them in); fascia, soffit and the drip
    # edge go on with the roofing, before the shingles are finished.
    'beam': (1, 10),
    'joist': (2, 4), 'tji_flange': (2, 4), 'tji_web': (2, 4), 'osb_rim': (2, 4), 'lvl': (2, 4),
    'deck_frame': (2, 10), 'floor': (3, 10), 'cover_frame': (4, 10),
    'stud': (3, 4), 'plate': (3, 4), 'header': (3, 4), 'pole': (3, 4), 'girt': (3, 4),
    'roof_frame': (4, 4), 'hurricane': (4, 4),
    'wall_ext': (5, 10), 'gable': (5, 10), 'roof': (5, 10),
    'frame': (6, 10), 'glass': (6, 10), 'sill': (6, 10), 'door': (6, 10),
    'ridge': (7, 10), 'parapet': (7, 10),
    'fascia': (7, 10), 'soffit': (7, 10), 'trim': (8, 10), 'shutter': (8, 10),
    'deck': (8, 10), 'rail': (8, 10),
    'wall_int': (9, 10), 'ceiling': (9, 10),
}
for _m in _UPPER_FLOOR_FRAMING:
    _STAGE_SPAN[_m + '_up'] = _STAGE_SPAN[_m]
    _SEQ_SPAN[_m + '_up'] = (3, 4)          # with the wall framing it stands on
# Materials that make a stage worth showing on the scrubber (a stage that would show nothing
# new for this model is skipped; no stage is invented for work the viewer cannot draw).
_SEQ_APPEARS = (
    {'ground', 'footing'}, {'foundation', 'post', 'porch', 'beam'},
    {'joist', 'tji_flange', 'tji_web', 'osb_rim', 'lvl', 'deck_frame'},
    {'stud', 'plate', 'header', 'pole', 'girt', 'floor', 'joist_up', 'tji_flange_up', 'tji_web_up',
     'osb_rim_up', 'lvl_up'}, {'roof_frame', 'hurricane'},
    {'wall_ext', 'gable'}, {'frame', 'glass', 'sill', 'door'}, {'roof', 'fascia', 'soffit'},
    {'fascia', 'soffit', 'trim', 'shutter', 'deck', 'rail', 'ridge', 'parapet'},
    {'wall_int', 'ceiling'}, None,
)
# Looks: bare sheathing until siding goes on; house wrap from the openings stage; bare roof deck
# until the roofing stage.
WALL_BARE_STAGES = ('sheathing', 'seq_sheath', 'seq_openings', 'seq_roofing')
WRB_STAGES = ('seq_openings', 'seq_roofing')
ROOF_BARE_STAGES = ('sheathing', 'seq_sheath', 'seq_openings')


def available_sequence(mats):
    """Indexes into BUILD_SEQUENCE worth showing for a model with these face materials."""
    mats = set(mats or ())
    out = []
    for i, need in enumerate(_SEQ_APPEARS):
        if need is None or i == 0 or (mats & need):
            out.append(i)
    return out
# Interior mode (QB-A03): the lid comes off (roof, rakes, soffits, ridge, parapet and the
# ceilings, so the rooms read from above) and the walls nearer the camera than the model's
# centre go. An opening (glass, frame, sill, shutter, door, trim with one item uid) goes or
# stays as one piece, judged by the centre of all its faces, so it never floats without its
# wall. The ground stays: yard, beds and props keep standing on it.
INTERIOR_LID = frozenset({'roof', 'gable', 'fascia', 'soffit', 'ridge', 'parapet', 'ceiling'})
INTERIOR_NEAR = frozenset({'wall_ext', 'wall_int', 'trim'})
INTERIOR_OPENING = frozenset({'glass', 'frame', 'sill', 'shutter', 'door', 'trim'})


def interior_hidden(faces, center, view_world):
    """ids of the faces Interior mode leaves out, for a camera looking along view_world
    at center.  Shared by Classic (painter and GL), Quick and DennGL."""
    center = np.asarray(center, float)
    vw = np.asarray(view_world, float)
    hidden = set()
    groups = {}
    for f in faces:
        m = f.get('m')
        if m in INTERIOR_LID:
            hidden.add(id(f))
            continue
        uid = f.get('uid')
        if m in INTERIOR_OPENING and uid is not None and not f.get('ext_wall'):
            groups.setdefault(uid, []).append(f)
            continue
        if m in INTERIOR_NEAR and f.get('v'):
            c = np.mean(np.asarray(f['v'], float), axis=0)
            if float(np.dot(c - center, vw)) < 0.0:
                hidden.add(id(f))
    for fs in groups.values():
        pts = np.asarray([p for f in fs for p in f['v']], float)
        if len(pts) and float(np.dot(pts.mean(axis=0) - center, vw)) < 0.0:
            hidden.update(id(f) for f in fs)
    return hidden


# Interior-only masses. Drawn in a solid exterior view they sort over the roof.
_INSIDE = {'ceiling', 'joist', 'post'}
# One pen on every tile of these turns a hip into a spiderweb.
_TILED_MATS = {'roof', 'gable', 'soffit', 'fascia', 'ridge', 'parapet',
               'floor', 'ceiling'}
_ROOF_MATS = {'roof', 'gable', 'fascia', 'soffit', 'ridge', 'parapet'}
# Roof off lifts the lid: the slopes, the gable, the sticks, and the ceiling.
_ROOF_LID = _ROOF_MATS | {'roof_frame', 'ceiling'}

_SPEC_CACHE = None

# Quick 3D (viewer3d_quick.py) asks build_model(rich=True) for a richer model:
# runtime item ids for picking, per-wall finishes, door styles, and real
# window / door units. Off by default, so the Classic 3D face list is exactly
# what it was. Nothing here is saved to the .acad file.
_RICH = False
_STAMP = None
# Pole-barn metal walls: window/door units keep the frame and leaf, but
# drop house-style exterior casing, drip cap, and chunky sills. J-mold
# (1 in reveal) is the exterior trim (owner t792u review).
_POLE_SLIM_OPENINGS = False
# Estimator roof framing for the Framing view gable ends (build_model sets it).
_ROOF_FRAMING = 'stick'


def _specs():
    global _SPEC_CACHE
    if _SPEC_CACHE is None:
        try:
            from fixtures import FIXTURE_SPECS
            _SPEC_CACHE = FIXTURE_SPECS
        except Exception:
            _crash_log.note_swallowed('viewer3d._specs')
            _SPEC_CACHE = {}
    return _SPEC_CACHE


def _palette(colors):
    out = dict(MATERIAL_DEFAULTS)
    if colors:
        out.update(colors)
    return out


def _auto_shutter_hex(wall_hex):
    """Dark shutters on a light wall, cream shutters on a dark wall."""
    c = QColor(wall_hex or '#ece8de')
    lum = 0.30 * c.red() + 0.59 * c.green() + 0.11 * c.blue()
    return '#f4f1ea' if lum < 150 else '#2a3138'


def _siding_of(colors):
    sid = (colors or {}).get('_siding', DEFAULT_SIDING)
    if isinstance(sid, dict):
        return sid
    return SIDING_BY_ID.get(sid, SIDING_BY_ID[DEFAULT_SIDING])


# ── mesh helpers ──────────────────────────────────────────────────────────────


# CP r12 framing_mat hook: tags the shader expects (see hook_for_CQ.md).
# `m` stays the viewer3d material so Classic/tests are unchanged.
_FRAME_TAG = {
    'stud': 'lumber', 'plate': 'lumber', 'header': 'lumber', 'roof_frame': 'lumber',
    'joist': 'lumber', 'beam': 'lumber', 'girt': 'spf',
    'post': 'pt_incised', 'pole': 'pt_incised',
    'tji_flange': 'tji_flange', 'tji_web': 'tji_web', 'osb_rim': 'osb_rim', 'lvl': 'lvl',
}


def _frame_pid(tag, origin, axis):
    return (tag,
            round(float(origin[0]), 2), round(float(origin[1]), 2),
            round(float(origin[2]), 2),
            round(float(axis[0]), 2), round(float(axis[1]), 2),
            round(float(axis[2]), 2))


def _stamp_frame(faces, start, material, axis=None, origin=None, frame_tag=None):
    """Attach frame_tag / frame_key / axis / origin / pid for CP r12 proc_framing."""
    tag = frame_tag or _FRAME_TAG.get(material)
    if not tag or start >= len(faces):
        return
    if axis is None or origin is None:
        xs, ys, zs = [], [], []
        for f in faces[start:]:
            for v in f.get('v') or ():
                xs.append(float(v[0])); ys.append(float(v[1])); zs.append(float(v[2]))
        if not xs:
            return
        lo = (min(xs), min(ys), min(zs))
        hi = (max(xs), max(ys), max(zs))
        if origin is None:
            origin = lo
        if axis is None:
            dx, dy, dz = hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]
            if dz >= dx and dz >= dy:
                axis = (0.0, 0.0, 1.0)
            elif dx >= dy:
                axis = (1.0, 0.0, 0.0)
            else:
                axis = (0.0, 1.0, 0.0)
    ax = math.sqrt(axis[0] ** 2 + axis[1] ** 2 + axis[2] ** 2) or 1.0
    axis = (axis[0] / ax, axis[1] / ax, axis[2] / ax)
    origin = (float(origin[0]), float(origin[1]), float(origin[2]))
    pid = _frame_pid(tag, origin, axis)
    key = 'framing:' + tag
    for f in faces[start:]:
        f['frame_tag'] = tag
        f['frame_key'] = key
        f['axis'] = axis
        f['origin'] = origin
        f['pid'] = pid


def _add(faces, verts, material, lift=1, detail=None, rgb=None):
    if verts is None or len(verts) < 3:
        return
    # The first three corners of a hip can sit on one eave. Any real corner counts.
    n = len(verts)
    span = 0.0
    for i in range(n):
        # Plain floats: same test as norm(cross(b - a, c - a)), ~10x faster.
        a = verts[i]
        b = verts[(i + 1) % n]
        c = verts[(i + 2) % n]
        a0, a1, a2 = float(a[0]), float(a[1]), float(a[2])
        ux, uy, uz = float(b[0]) - a0, float(b[1]) - a1, float(b[2]) - a2
        vx, vy, vz = float(c[0]) - a0, float(c[1]) - a1, float(c[2]) - a2
        cx = uy * vz - uz * vy
        cy = uz * vx - ux * vz
        cz = ux * vy - uy * vx
        span = max(span, math.sqrt(cx * cx + cy * cy + cz * cz))
        if span >= 0.2:
            break
    if span < 0.2:
        return
    f = {
        'v': [tuple(map(float, p)) for p in verts],
        'm': material,
        'lift': int(lift),
    }
    if detail:
        f['detail'] = detail
    if rgb:
        f['rgb'] = rgb
    if _STAMP:
        f.update(_STAMP)
    faces.append(f)


def _prism(faces, pts2d, z0, z1, material, lift, detail=None, rgb=None):
    if z1 - z0 < 0.2 or len(pts2d) < 3:
        return
    start = len(faces)
    bot = [(p[0], p[1], z0) for p in pts2d]
    top = [(p[0], p[1], z1) for p in pts2d]
    _add(faces, top, material, lift, detail, rgb)
    _add(faces, list(reversed(bot)), material, lift, detail, rgb)
    n = len(pts2d)
    for i in range(n):
        j = (i + 1) % n
        _add(faces, [bot[i], bot[j], top[j], top[i]], material, lift, detail, rgb)
    _stamp_frame(faces, start, material)


def _axis_box(faces, cx, cy, sx, sy, z0, z1, material, lift):
    x0, x1 = cx - sx / 2, cx + sx / 2
    y0, y1 = cy - sy / 2, cy + sy / 2
    _prism(faces, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, z1, material, lift)


def _ring(cx, cy, r, z, sides):
    out = []
    for i in range(sides):
        a = 2 * math.pi * i / sides
        out.append((cx + r * math.cos(a), cy + r * math.sin(a), z))
    return out


def _cone(faces, cx, cy, r, z0, z1, material, lift, sides=7):
    base = _ring(cx, cy, r, z0, sides)
    apex = (cx, cy, z1)
    _add(faces, base, material, lift)
    for i in range(sides):
        j = (i + 1) % sides
        _add(faces, [base[i], base[j], apex], material, lift)


# ── plan queries ──────────────────────────────────────────────────────────────

def _bbox_of(items):
    xs, ys = [], []
    for d in items:
        t = d.get('type')
        if t in ('room', 'roof'):
            xs += [d['x'], d['x'] + d['w']]
            ys += [d['y'], d['y'] + d['h']]
        elif t in ('wall', 'window'):
            xs += [d.get('x1', 0), d.get('x2', 0)]
            ys += [d.get('y1', 0), d.get('y2', 0)]
        elif t in ('door', 'cased_opening', 'post', 'fixture', 'shape', 'joist_fill'):
            xs.append(d.get('x', 0))
            ys.append(d.get('y', 0))
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


# Below-grade basement: walls run from -DEFAULT_BASEMENT_H up to the
# first-floor deck (z = 0). An item height_in, if present, wins.
DEFAULT_BASEMENT_H = 96.0  # 8 ft


def _item_story(d, default=1) -> int:
    """0 is basement. Missing or invalid values use default (1st floor)."""
    raw = d.get('_story', default) if isinstance(d, dict) else default
    if raw in (None, ''):
        return int(default)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return int(default)


def _has_basement(items) -> bool:
    return any(_item_story(d) == 0 for d in (items or ()))


def _basement_height(d=None, default=DEFAULT_BASEMENT_H) -> float:
    if d:
        n = _num_or_none(d.get('height_in'))
        if n is not None and n > 1.0:
            return float(n)
    return float(default)


def _story_z0(story, wall_h, basement_h=DEFAULT_BASEMENT_H) -> float:
    """Default floor/base elevation for a storey number."""
    try:
        story = int(story)
    except (TypeError, ValueError):
        story = 1
    if story == 0:
        return -float(basement_h)
    return (max(1, story) - 1) * float(wall_h)


def _shift(d, dx, dy, story):
    e = dict(d)
    if 'x' in e:
        e['x'] = float(e['x']) + dx
    if 'y' in e:
        e['y'] = float(e['y']) + dy
    if 'x1' in e:
        e['x1'] = float(e['x1']) + dx
        e['y1'] = float(e['y1']) + dy
    if 'x2' in e:
        e['x2'] = float(e['x2']) + dx
        e['y2'] = float(e['y2']) + dy
    e['_story'] = story
    e.pop('_upper_ref', None)
    return e


def _prepare(item_dicts, stories):
    """Return geometry split into storeys, stacking a drawn 2nd floor."""
    geom_types = {
        'room', 'wall', 'door', 'cased_opening', 'window', 'post', 'joist_fill', 'fixture', 'shape',
        'roof',
    }
    raw = [d for d in item_dicts if d.get('type') in geom_types]
    upper = [d for d in raw if d.get('_upper_ref')]
    main = [d for d in raw if not d.get('_upper_ref')]
    # A drawn second floor already carries _story. Do not copy the first
    # floor on top of it, and do not slide it onto the corner.
    explicit = False
    for d in main:
        raw_story = d.get('_story', None)
        if raw_story in (None, ''):
            d['_story'] = 1
            if d.get('type') == 'roof':
                d['_story_unset'] = True     # BL-3: roof gave no storey of its own
        else:
            try:
                d['_story'] = int(raw_story)
            except (TypeError, ValueError):
                d['_story'] = 1
            # Keep basement as 0. Do not coerce it to the first floor.
            if d['_story'] < 0:
                d['_story'] = 1
            if d['_story'] > 1:
                explicit = True
    if stories >= 2 and upper:
        mb = _bbox_of([d for d in main if d['type'] in ('room', 'wall')]) or _bbox_of(main)
        ub = _bbox_of([d for d in upper if d['type'] in ('room', 'wall')]) or _bbox_of(upper)
        dx = dy = 0.0
        if mb and ub:
            dx, dy = mb[0] - ub[0], mb[1] - ub[1]
        main.extend(_shift(d, dx, dy, 2) for d in upper)
        return main, 2
    if (stories >= 2 and not explicit
            and any(d['type'] in ('room', 'wall') for d in main)):
        for d in list(main):
            if d['type'] in ('wall', 'room', 'window') and _item_story(d) == 1:
                c = dict(d)
                c['_story'] = 2
                main.append(c)
        return main, 2
    return main, 1


def _in_rooms(x, y, rooms, pad=10.0):
    for r in rooms:
        if (r['x'] - pad <= x <= r['x'] + r['w'] + pad
                and r['y'] - pad <= y <= r['y'] + r['h'] + pad):
            return True
    return False


def _xform(lx, ly, w, h, rot_deg, px, py):
    """Fixture local point → plan inches. Qt rotation is clockwise, Y down."""
    ox, oy = w / 2.0, h / 2.0
    x, y = lx - ox, ly - oy
    rad = math.radians(float(rot_deg))
    c, s = math.cos(rad), math.sin(rad)
    return px + ox + c * x - s * y, py + oy + s * x + c * y


# ── walls and openings ────────────────────────────────────────────────────────

def _seg(x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length < 2.0:
        return None
    ux, uy = dx / length, dy / length
    return length, ux, uy, -uy, ux


def _along(x, y, x1, y1, ux, uy):
    return (x - x1) * ux + (y - y1) * uy


def _off(x, y, x1, y1, nx, ny):
    return (x - x1) * nx + (y - y1) * ny


def _opening_on_wall(p0, p1, wall):
    length, ux, uy, nx, ny = wall['seg']
    ax, ay = p1[0] - p0[0], p1[1] - p0[1]
    al = math.hypot(ax, ay)
    if al < 2:
        return None
    ax, ay = ax / al, ay / al
    if abs(ax * ux + ay * uy) < 0.8:
        return None
    d0 = abs(_off(p0[0], p0[1], wall['x1'], wall['y1'], nx, ny))
    d1 = abs(_off(p1[0], p1[1], wall['x1'], wall['y1'], nx, ny))
    if max(d0, d1) > wall['t'] / 2 + 14:
        return None
    s0 = _along(p0[0], p0[1], wall['x1'], wall['y1'], ux, uy)
    s1 = _along(p1[0], p1[1], wall['x1'], wall['y1'], ux, uy)
    if s0 > s1:
        s0, s1 = s1, s0
    if s1 < 2 or s0 > length - 2:
        return None
    return max(0.0, s0), min(length, s1)


def _outside_corner_ends(walls, cx, cy, tol=6.0):
    """Outside (convex) corners between exterior walls: {(id(wall), end_s): other}.

    Owner t928u: outside corners must read as a crisp 90 deg. An end is an
    outside corner when the meeting wall's outside face looks the way this
    wall runs past that end."""
    ext_walls = [w for w in walls if w.get('ext')]
    out = {}
    for wa, sa, wb, sb in _corner_meets(ext_walls, tol):
        for w, s, o in ((wa, sa, wb), (wb, sb, wa)):
            length, ux, uy, _nx, _ny = w['seg']
            d = 1.0 if s > length / 2.0 else -1.0
            _l2, _ux2, _uy2, onx, ony = o['seg']
            e = _wall_ext_sign(o, cx, cy)
            if (d * ux) * (e * onx) + (d * uy) * (e * ony) > 0.5:
                out[(id(w), float(s))] = o
    return out


def _corner_end_flags(wall):
    """(start_is_outside_corner, end_is_outside_corner) set by _build_walls (rich)."""
    oc = wall.get('_oc') or ()
    return (0 in oc), (1 in oc)


def _cut_wall(faces, wall, openings, z0, z1, cx, cy, lift, shutters='none'):
    x1, y1 = wall['x1'], wall['y1']
    length, ux, uy, nx, ny = wall['seg']
    half = wall['t'] / 2.0
    ext = _wall_ext_sign(wall, cx, cy)
    exterior = wall['ext']

    def P(s, off, z):
        return (x1 + ux * s + nx * off, y1 + uy * s + ny * off, z)

    cuts = []
    for op in openings:
        s0 = max(0.0, min(length, op['s0']))
        s1 = max(0.0, min(length, op['s1']))
        if s1 - s0 < 2:
            continue
        oz0 = max(z0, min(z1, op['z0']))
        oz1 = max(z0, min(z1, op['z1']))
        if oz1 - oz0 < 2:
            continue
        cuts.append((s0, s1, oz0, oz1, op))
    cuts.sort(key=lambda c: c[0])

    def hits_opening(sa, sb, za, zb):
        for c0, c1, oz0, oz1, _op in cuts:
            if (sb > c0 + 0.4 and sa < c1 - 0.4
                    and zb > oz0 + 0.4 and za < oz1 - 0.4):
                return True
        return False

    def skin(s0, s1, a, b):
        if s1 - s0 < 0.8 or b - a < 0.8:
            return
        # Short stretches sort and cut away cleanly; one long quad does not.
        # Neighbors overlap a couple of inches so the slice edge does not
        # read as a vertical joint in the siding.
        overlap = 2.0
        left, right = s0, s1
        if not hits_opening(s0 - overlap, s0, a, b):
            left = max(-half, s0 - overlap)
        if not hits_opening(s1, s1 + overlap, a, b):
            right = min(length + half, s1 + overlap)
        spans = []
        s = left
        while s < right - 0.4:
            spans.append([s, min(right, s + 48.0)])
            s = spans[-1][1]
        for i, span in enumerate(spans):
            if i > 0:
                span[0] = max(left, span[0] - overlap)
            if i < len(spans) - 1:
                span[1] = min(right, span[1] + overlap)
        for a0, a1 in spans:
            _add(faces, [P(a0, ext * half, a), P(a1, ext * half, a),
                         P(a1, ext * half, b), P(a0, ext * half, b)],
                 'wall_ext' if exterior else 'wall_int', lift)
            _add(faces, [P(a1, -ext * half, a), P(a0, -ext * half, a),
                         P(a0, -ext * half, b), P(a1, -ext * half, b)],
                 'wall_int', lift)
            if abs(b - z1) < 0.3:
                _add(faces, [P(a0, -half, b), P(a1, -half, b),
                             P(a1, half, b), P(a0, half, b)], 'trim', lift)

    cursor = -half
    end = length + half
    for s0, s1, oz0, oz1, op in cuts:
        if s0 > cursor + 0.5:
            skin(cursor, s0, z0, z1)
        if oz0 - z0 > 1:
            skin(s0, s1, z0, oz0)
        if z1 - oz1 > 1:
            skin(s0, s1, oz1, z1)
        for s in (s0, s1):
            _add(faces, [P(s, -half, oz0), P(s, half, oz0),
                         P(s, half, oz1), P(s, -half, oz1)], 'frame', lift)
        if oz0 - z0 > 1:
            _add(faces, [P(s0, -half, oz0), P(s1, -half, oz0),
                         P(s1, half, oz0), P(s0, half, oz0)], 'sill', lift)
        _add(faces, [P(s0, -half, oz1), P(s0, half, oz1),
                     P(s1, half, oz1), P(s1, -half, oz1)], 'frame', lift)
        _opening_unit(faces, P, s0, s1, oz0, oz1, ext, half, op, lift)
        if exterior and op.get('kind') == 'window':
            _add_shutters(faces, P, s0, s1, oz0, oz1, ext, half, lift,
                          shutters, cuts, length)
        cursor = max(cursor, s1)
    if end - cursor > 0.8:
        skin(cursor, end, z0, z1)
    # End caps so a free end isn't hollow. At an outside corner the cap would
    # lie in the meeting wall's outside skin plane and z-fight into a soft
    # vertical strip (owner t928u "rounded corner"), so it is left off there.
    oc0, oc1 = _corner_end_flags(wall)
    for s, flip in ((-half, False), (length + half, True)):
        if (oc1 if flip else oc0):
            continue
        if flip:
            _add(faces, [P(s, half, z0), P(s, -half, z0),
                         P(s, -half, z1), P(s, half, z1)],
                 'wall_ext' if exterior else 'wall_int', lift)
        else:
            _add(faces, [P(s, -half, z0), P(s, half, z0),
                         P(s, half, z1), P(s, -half, z1)],
                 'wall_ext' if exterior else 'wall_int', lift)


def _opening_unit(faces, P, s0, s1, oz0, oz1, ext, half, op, lift):
    """Door leaf or window unit sitting in a cut opening."""
    if _RICH:
        from viewer3d_units import opening_unit_rich
        global _STAMP
        prev = _STAMP
        _STAMP = {'uid': op.get('uid'), 'part': 'opening'}
        if op.get('no_walk'):
            _STAMP['no_walk'] = True
        try:
            opening_unit_rich(faces, P, s0, s1, oz0, oz1, ext, half, op, lift)
        finally:
            _STAMP = prev
        return
    kind = op['kind']
    inset = 1.2
    if kind == 'cased_opening':
        # Empty opening: a header beam at the head, no door slab.
        hd = _header_depth(s1 - s0)
        hz0 = max(oz0 + 1.0, oz1 - hd)
        _add(faces, [P(s0, -half, hz0), P(s1, -half, hz0),
                     P(s1, half, hz0), P(s0, half, hz0)], 'frame', lift)
        _add(faces, [P(s0, ext * half, hz0), P(s1, ext * half, hz0),
                     P(s1, ext * half, oz1), P(s0, ext * half, oz1)],
             'frame', lift)
        _add(faces, [P(s1, -ext * half, hz0), P(s0, -ext * half, hz0),
                     P(s0, -ext * half, oz1), P(s1, -ext * half, oz1)],
             'frame', lift)
        return
    if kind == 'door':
        t = 1.75
        _add(faces, [P(s0 + inset, ext * t, oz0 + 0.4),
                     P(s1 - inset, ext * t, oz0 + 0.4),
                     P(s1 - inset, ext * t, oz1 - 0.4),
                     P(s0 + inset, ext * t, oz1 - 0.4)],
             'door', lift, detail='panel')
        _add(faces, [P(s1 - inset, -ext * 0.2, oz0 + 0.4),
                     P(s0 + inset, -ext * 0.2, oz0 + 0.4),
                     P(s0 + inset, -ext * 0.2, oz1 - 0.4),
                     P(s1 - inset, -ext * 0.2, oz1 - 0.4)],
             'door', lift)
        return
    # Window: glass pane; house-style casing/sill only when not slim
    # (pole metal walls use J-mold instead).
    face = ext * (half + 0.6)
    back = ext * half
    if not _POLE_SLIM_OPENINGS:
        casing = 2.4
        _add(faces, [P(s0 - casing, face, oz1), P(s1 + casing, face, oz1),
                     P(s1 + casing, face, oz1 + casing),
                     P(s0 - casing, face, oz1 + casing)], 'frame', lift)
        _add(faces, [P(s0 - casing, face, oz0 - casing),
                     P(s1 + casing, face, oz0 - casing),
                     P(s1 + casing, face, oz0), P(s0 - casing, face, oz0)],
             'sill', lift)
        for s_a, s_b, z_a, z_b in (
                (s0 - casing, s0, oz0, oz1),
                (s1, s1 + casing, oz0, oz1)):
            _add(faces, [P(s_a, face, z_a), P(s_b, face, z_a),
                         P(s_b, face, z_b), P(s_a, face, z_b)], 'frame', lift)
    _add(faces, [P(s0 + 1.2, back, oz0 + 1.2), P(s1 - 1.2, back, oz0 + 1.2),
                 P(s1 - 1.2, back, oz1 - 1.2), P(s0 + 1.2, back, oz1 - 1.2)],
         'glass', lift)


def _shutter_leaf(faces, P, s0, s1, z0, z1, ext, half, lift, detail):
    """One shutter leaf, proud of the siding and beside the casing."""
    if s1 - s0 < 6 or z1 - z0 < 8:
        return
    y0 = ext * (half + 0.2)
    y1 = ext * (half + 1.5)
    if ext >= 0:
        front = [P(s0, y1, z0), P(s1, y1, z0), P(s1, y1, z1), P(s0, y1, z1)]
    else:
        front = [P(s1, y1, z0), P(s0, y1, z0), P(s0, y1, z1), P(s1, y1, z1)]
    _add(faces, front, 'shutter', lift, detail=detail)
    _add(faces, [P(s0, y0, z0), P(s0, y1, z0), P(s0, y1, z1), P(s0, y0, z1)],
         'shutter', lift)
    _add(faces, [P(s1, y1, z0), P(s1, y0, z0), P(s1, y0, z1), P(s1, y1, z1)],
         'shutter', lift)
    _add(faces, [P(s0, y0, z1), P(s1, y0, z1), P(s1, y1, z1), P(s0, y1, z1)],
         'shutter', lift)
    _add(faces, [P(s0, y1, z0), P(s1, y1, z0), P(s1, y0, z0), P(s0, y0, z0)],
         'shutter', lift)


def _add_shutters(faces, P, s0, s1, z0, z1, ext, half, lift, style, cuts, length):
    """Pair of shutters beside a window.

    Each leaf sits outside the casing. Between two openings the gap is split,
    and a side is skipped when what remains is narrower than a real shutter.
    """
    if style in (None, '', 'none'):
        return
    span = s1 - s0
    if span < 18:
        return
    casing = 2.4
    gap = 1.2
    want = min(15.0, max(10.5, span * 0.36))
    prev_end, next_start = 0.0, float(length)
    prev_open = next_open = False
    for c0, c1, *_rest in cuts:
        if c1 <= s0 + 0.4 and c1 >= prev_end and c1 < s1:
            prev_end, prev_open = c1, True
        if c0 >= s1 - 0.4 and c0 <= next_start and c0 > s0:
            next_start, next_open = c0, True
    if prev_end <= 0.4:
        prev_open = False
    if next_start >= length - 0.4:
        next_open = False

    # French Country walk minor note (B5): stop shutters clear of the 4 in outside
    # corner trim board so a shutter near a bay corner never tucks behind corner trim.
    corner_clear = HOUSE_CORNER_REVEAL_IN + 0.6
    our_left = s0 - casing
    if prev_open:
        outer_min = max((prev_end + casing + our_left) / 2.0, prev_end + casing + gap)
    else:
        outer_min = corner_clear
    left_w = min(want, (our_left - gap) - outer_min)

    our_right = s1 + casing
    if next_open:
        outer_max = min((our_right + next_start - casing) / 2.0, next_start - casing - gap)
    else:
        outer_max = length - corner_clear
    right_w = min(want, outer_max - (our_right + gap))

    if left_w >= 9.0:
        _shutter_leaf(faces, P, our_left - gap - left_w, our_left - gap,
                      z0, z1, ext, half, lift, style)
    if right_w >= 9.0:
        _shutter_leaf(faces, P, our_right + gap, our_right + gap + right_w,
                      z0, z1, ext, half, lift, style)



def _edge_covered_by_wall(x1, y1, x2, y2, walls, tol=8.0, min_frac=0.5) -> bool:
    """True when drawn walls already cover most of this room edge."""
    edge_len = math.hypot(x2 - x1, y2 - y1)
    if edge_len < 1.0:
        return True
    ux, uy = (x2 - x1) / edge_len, (y2 - y1) / edge_len
    nx, ny = -uy, ux
    covered = 0.0
    for w in walls:
        wx1, wy1 = float(w['x1']), float(w['y1'])
        wx2, wy2 = float(w['x2']), float(w['y2'])
        if (abs((wx1 - x1) * nx + (wy1 - y1) * ny) > tol
                or abs((wx2 - x1) * nx + (wy2 - y1) * ny) > tol):
            continue
        t1 = (wx1 - x1) * ux + (wy1 - y1) * uy
        t2 = (wx2 - x1) * ux + (wy2 - y1) * uy
        a, b = (t1, t2) if t1 <= t2 else (t2, t1)
        overlap = min(edge_len, b) - max(0.0, a)
        if overlap > 0:
            covered += overlap
    return covered >= min_frac * edge_len


def _implied_basement_walls(items):
    """Perimeter walls for basement rooms that have no drawn wall on an edge."""
    walls = [d for d in items
             if d.get('type') == 'wall' and _item_story(d) == 0]
    extra = []
    for d in items:
        if d.get('type') != 'room' or _item_story(d) != 0:
            continue
        x, y = float(d['x']), float(d['y'])
        w, h = float(d['w']), float(d['h'])
        if w < 2 or h < 2:
            continue
        edges = (
            (x, y, x + w, y),
            (x + w, y, x + w, y + h),
            (x + w, y + h, x, y + h),
            (x, y + h, x, y),
        )
        for x1, y1, x2, y2 in edges:
            if _edge_covered_by_wall(x1, y1, x2, y2, walls):
                continue
            syn = {
                'type': 'wall',
                'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2,
                'wall_type': 'exterior',
                '_story': 0,
            }
            if _num_or_none(d.get('height_in')) is not None:
                syn['height_in'] = d['height_in']
            extra.append(syn)
            walls.append(syn)
    return extra


def _raised_wall_rises(items):
    """{id(wall item): inches} from the takeoff's raised-wall data, so 3D
    draws the wall as tall as the list frames it (studs cut to the full wall)."""
    try:
        return framing_layout._est().raised_wall_rises(items, _fl_settings())
    except Exception:
        _crash_log.note_swallowed('viewer3d._raised_wall_rises')
        return {}


# Library window / door symbols (w_sh_30, d_single_32, ...) that sit on a wall
# are real openings in 3D: the same cut, casing, glass, shutters and door leaf
# the Window and Door tool items get. Anything else stays a fixture.
_SYM_SKIP = ('round', 'octagon', 'garden', 'corner', 'skylight', 'bay', 'bow',
             'pet', 'access', 'revolv', 'gate', 'garage', 'overhead', 'rollup',
             'roll up', 'coiling', 'gar ')
_SYM_WIN_H = 36.0      # Window tool default rough-opening height (in)


def _swing_symbol_wall_edge(src, d, walls, story):
    """(p0, p1) on the edge of a swing door symbol nearest a parallel wall of
    its story, or None.  Checks the symbol's top edge, bottom edge and centre
    line; the nearest one within the opening-on-wall tolerance wins."""
    try:
        from fixture3d import _meta, _xform
        ft = str(src.get('fixture_type', ''))
        spec = _specs().get(ft)
        draw = spec[4] if spec and len(spec) > 4 else None
        if _meta(draw)[0] != '_r_door':
            return None
        w, h = float(src.get('w', 0)), float(src.get('h', 0))
        rot = float(src.get('rotation', 0))
        px, py = float(src.get('x', 0)), float(src.get('y', 0))
    except Exception:
        _crash_log.note_swallowed('viewer3d._swing_symbol_wall_edge')
        return None
    best = None
    for ly in (0.0, h / 2.0, h):
        a = _xform(0.0, ly, w, h, rot, px, py)
        b = _xform(w, ly, w, h, rot, px, py)
        for wall in walls:
            if wall.get('story') != story:
                continue
            if not _opening_on_wall(a, b, wall):
                continue
            _l, _ux, _uy, nx, ny = wall['seg']
            dist = abs(_off((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, wall['x1'], wall['y1'], nx, ny))
            if best is None or dist < best[0] - 1e-6:
                best = (dist, (tuple(a), tuple(b)))
    return best[1] if best is not None else None


def _symbol_openings(items):

    """[(fixture dict, tool-style window/door dict)] for wall-capable symbols.

    Windows: the symbol's centre line is the wall line, width = symbol width.
    Swing doors (drawn with the door-swing symbol) have the wall line on the
    symbol's bottom edge and swing toward its top; other door symbols use the
    centre line. The caller decides which ones actually lie on a wall."""
    out = []
    try:
        from fixture3d import classify_fixture, _meta, _xform
    except Exception:
        _crash_log.note_swallowed('viewer3d._symbol_openings')
        return out
    specs = _specs()
    for d in items:
        if d.get('type') != 'fixture':
            continue
        ft = str(d.get('fixture_type', ''))
        if not (ft.startswith('w_') or ft.startswith('d_') or ft.startswith('o_')):
            continue
        spec = specs.get(ft)
        label = spec[0] if spec else ft
        cat = spec[1] if spec else ''
        draw = spec[4] if spec and len(spec) > 4 else None
        blob = ('%s %s' % (ft, label)).lower()
        if any(k in blob for k in _SYM_SKIP) or ft.startswith('o_'):
            continue
        try:
            fam = classify_fixture(ft, label, cat, draw)
            w, h = float(d.get('w', 0)), float(d.get('h', 0))
            rot = float(d.get('rotation', 0))
            px, py = float(d.get('x', 0)), float(d.get('y', 0))
        except (TypeError, ValueError):
            continue
        if fam not in ('window', 'door') or w < 6 or h < 1:
            continue
        keep = {k: v for k, v in d.items() if k.startswith('_')}
        keep['id'] = d.get('id')
        if fam == 'window':
            a = _xform(0.0, h / 2.0, w, h, rot, px, py)
            b = _xform(w, h / 2.0, w, h, rot, px, py)
            wh = 18.0 if any(k in blob for k in ('transom', 'clerestory')) else _SYM_WIN_H
            keep.update({'type': 'window', 'x1': a[0], 'y1': a[1], 'x2': b[0], 'y2': b[1],
                         'height': wh})
        else:
            name = _meta(draw)[0]
            ly = h if name == '_r_door' else h / 2.0     # swing symbols: wall line at the bottom edge
            a = _xform(0.0, ly, w, h, rot, px, py)
            keep.update({'type': 'door', 'x': a[0], 'y': a[1], 'width': w, 'height': 80.0,
                         'rotation': rot, 'swing': 'left', 'direction': 'in'})
            if any(k in blob for k in ('patio', 'french')):
                keep['door_style'] = 'glass'
        out.append((d, keep))
    return out


def _vface_normal(vs):
    """Unit horizontal normal of a vertical face, or None."""
    nx = ny = 0.0
    for i in range(len(vs)):
        a, b = vs[i], vs[(i + 1) % len(vs)]
        nx += (a[1] - b[1]) * (a[2] + b[2])
        ny += (b[0] - a[0]) * (a[2] + b[2])
    L = math.hypot(nx, ny)
    if L < 1e-6:
        return None
    return nx / L, ny / L


def _clad_partition_ends_on_outside(faces):
    """Interior partition ends that reach an exterior wall's outside face.

    Room-tool partitions stop at the room edge line, so their end caps sit in
    the outside skin plane between the two exterior segments. Drawn as
    wall_int they read as a pale vertical stripe mid-wall. Give those caps the
    exterior cladding; partition faces inside the building are untouched.
    Works on Classic and Quick faces (Quick also tags the outside skin).
    """
    planes = []          # vertical exterior-material faces, grouped by plane later
    for f in faces:
        if f.get('m') != 'wall_ext' or len(f['v']) < 3:
            continue
        if f.get('part') not in (None, 'wall'):
            continue
        if 'side' in f and f.get('side') != 'ext':
            continue
        n = _vface_normal(f['v'])
        if n is None:
            continue
        tx, ty = -n[1], n[0]
        ts = [tx * q[0] + ty * q[1] for q in f['v']]
        if 'side' not in f and max(ts) - min(ts) <= 8.0:
            continue        # Classic: a wall end cap, not an outside skin
        planes.append((n, f))
    for f in faces:
        if (f.get('m') != 'wall_int' or f.get('side')
                or f.get('part') not in (None, 'wall') or f.get('finish')
                or len(f['v']) < 3):
            continue
        vs = f['v']
        n = _vface_normal(vs)
        if n is None:
            continue
        nx, ny = n
        tx, ty = -ny, nx
        b0 = min(tx * p[0] + ty * p[1] for p in vs)
        b1 = max(tx * p[0] + ty * p[1] for p in vs)
        if b1 - b0 > 8.0:
            continue        # a partition side, not its end cap
        z0, z1 = min(p[2] for p in vs), max(p[2] for p in vs)
        for (snx, sny), sf in planes:
            if sf.get('lift') != f.get('lift'):
                continue
            if abs(snx * nx + sny * ny) < 0.999:
                continue
            sv = sf['v']
            if abs(snx * (vs[0][0] - sv[0][0]) + sny * (vs[0][1] - sv[0][1])) > 0.15:
                continue
            if min(z1, max(p[2] for p in sv)) - max(z0, min(p[2] for p in sv)) < 0.5:
                continue
            # Must overlap the cap along the wall (a partition side is coplanar
            # with the exterior end cap beside it but lies further in).
            if (min(b1, max(tx * p[0] + ty * p[1] for p in sv))
                    - max(b0, min(tx * p[0] + ty * p[1] for p in sv))) < 0.5:
                continue
            # The outside skin runs on past the cap along the wall; a bare
            # wall end cap is only as wide as the wall is thick.
            run0, run1 = b0, b1
            for (rnx, rny), rf in planes:
                if rf.get('lift') != f.get('lift'):
                    continue
                if abs(rnx * snx + rny * sny) < 0.999:
                    continue
                rv = rf['v']
                if abs(snx * (rv[0][0] - sv[0][0]) + sny * (rv[0][1] - sv[0][1])) > 0.15:
                    continue
                if min(z1, max(p[2] for p in rv)) - max(z0, min(p[2] for p in rv)) < 0.5:
                    continue
                run0 = min(run0, min(tx * p[0] + ty * p[1] for p in rv))
                run1 = max(run1, max(tx * p[0] + ty * p[1] for p in rv))
            if run1 - run0 < (b1 - b0) + 8.0:
                continue
            f['m'] = 'wall_ext'
            if 'side' in sf:
                f['side'] = 'ext'
                f['out'] = sf.get('out', (snx, sny))
                f['wz0'] = sf.get('wz0', z0)
                f['ext_wall'] = True
                if sf.get('finish'):
                    f['finish'] = sf['finish']
            break



def _orient_reentrant_open_air_walls(walls, items, cx, cy):
    """Walk #47 (Kentucky Metal-Roof Country Homestead): face a re-entrant wall's
    outside toward the porch / deck it looks onto.

    The wing / re-entrant wall whose outside faces a porch or deck lies on the
    centre side of the house, so _wall_ext_sign (which points away from the
    bounding-box centre) put the siding skin, the base trim and the building
    wainscot on the room-side skin. _swap_reversed_wall_skins later trades the
    skin materials back for porch-facing walls only, but it cannot move the
    wainscot, and it left deck-facing walls alone (the KY homestead rear wing's
    deck-facing west wall: drywall outside, siding and the 3 ft charcoal metal
    wainscot inside). Setting ext_dir toward the porch / deck before the wall is
    cut puts the siding, trim and wainscot on the outside skin together.
    Patio / courtyard-facing walls are left alone, as before."""
    import takeoff_rules as _tr
    rooms = []
    for d in items or ():
        if d.get('type') != 'room' or _tr.effective_kind(d) != 'Room':
            continue
        try:
            x, y = float(d.get('x', 0)), float(d.get('y', 0))
            w_, h_ = float(d.get('w', 0)), float(d.get('h', 0))
        except (TypeError, ValueError):
            continue
        rooms.append((min(x, x + w_), min(y, y + h_), max(x, x + w_), max(y, y + h_),
                      _item_story(d)))
    if not rooms:
        return
    opens = []
    for rd, rx, ry, rw, rh in list(_OPEN_AIR_RECTS):
        if str((rd or {}).get('kind') or '') not in ('Porch', 'Deck'):
            continue
        opens.append((min(rx, rx + rw), min(ry, ry + rh), max(rx, rx + rw), max(ry, ry + rh)))
    if not opens:
        return
    for wall in walls:
        if not wall.get('ext') or wall.get('ext_dir') is not None:
            continue
        _len, _ux, _uy, nx, ny = wall['seg']
        st = wall.get('story', 1)
        mx = (wall['x1'] + wall['x2']) / 2.0
        my = (wall['y1'] + wall['y2']) / 2.0
        e = _wall_ext_sign(wall, cx, cy)

        def _in_room(px, py, st=st):
            return any(a < px < c and b < py < d2 and s == st for a, b, c, d2, s in rooms)

        qx, qy = mx - nx * e * 6.0, my - ny * e * 6.0
        if not _in_room(mx + nx * e * 6.0, my + ny * e * 6.0) or _in_room(qx, qy):
            continue
        if any(a - 1.0 <= qx <= c + 1.0 and b - 1.0 <= qy <= d2 + 1.0 for a, b, c, d2 in opens):
            wall['ext_dir'] = (-e * nx, -e * ny)


def _swap_reversed_wall_skins(faces, items, wall_h):
    """Walk #45 (Italianate Villa) bug 2: put the siding on the outer skin of a
    re-entrant wall.

    The SE wing's west wall faces the front porch. On Story 1 it was implied as an
    interior wall (the porch counted as a room on its west side) and
    _clad_exposed_interior_faces then clad the wing-side skin, whose stored normal
    points west through the wall; on Story 2 the wall is exterior but
    _wall_ext_sign turns the siding toward the bounding-box centre, which lies on
    the porch side of this wall. Either way the siding sat on the wing's inside
    skin (x 49.8) and the porch-side skin (x 46.2) stayed drywall: a pale strip
    beside the wing's corner board.

    For each pair of opposite skins of one straight wall, the outer skin is the
    one whose outside is not in an enclosed room while the other skin's outside
    is. When the outer skin is interior finish and the inner skin is siding, the
    two skins trade materials only (side / out tags stay, so gutters and
    downspouts keep their placement). Only re-entrant walls count: the outer skin
    must look back toward the centre of the enclosed rooms' bounding box, and it
    must face a Porch (walls facing decks, patios or courtyards are left alone).
    The same porch-facing reversal exists on Mediterranean Courtyard and Shouse
    Metal Barndominium, which get the same correction."""
    import takeoff_rules as _tr
    rooms = {}
    for d in items or ():
        if d.get('type') != 'room' or _tr.effective_kind(d) != 'Room':
            continue
        try:
            x, y = float(d.get('x', 0)), float(d.get('y', 0))
            w, h = float(d.get('w', 0)), float(d.get('h', 0))
        except (TypeError, ValueError):
            continue
        rooms.setdefault(_item_story(d), []).append(
            (min(x, x + w), min(y, y + h), max(x, x + w), max(y, y + h)))
    if not rooms:
        return
    # The outer skin must face a porch / deck (open air), as the wing wall does.
    # The 3D build splits porch / deck rooms out of items, so read the
    # open-air rects the build recorded.
    porches = []
    for rd, rx, ry, rw, rh in list(_OPEN_AIR_RECTS):
        if str((rd or {}).get('kind') or '') != 'Porch':
            continue
        porches.append((min(rx, rx + rw), min(ry, ry + rh), max(rx, rx + rw), max(ry, ry + rh)))
    if not porches:
        return
    _all = [r for lst in rooms.values() for r in lst]
    ccx = (min(r[0] for r in _all) + max(r[2] for r in _all)) / 2.0
    ccy = (min(r[1] for r in _all) + max(r[3] for r in _all)) / 2.0

    skins = []
    for f in faces:
        if (f.get('part') not in (None, 'wall') or f.get('m') not in ('wall_ext', 'wall_int')
                or len(f.get('v') or ()) < 3):
            continue
        vs = f['v']
        xs = [p[0] for p in vs]; ys = [p[1] for p in vs]; zs = [p[2] for p in vs]
        if max(zs) - min(zs) < 1.0:
            continue
        if max(xs) - min(xs) < 0.05 and max(ys) - min(ys) > 8.0:
            skins.append((0, xs[0], min(ys), max(ys), min(zs), max(zs), f))
        elif max(ys) - min(ys) < 0.05 and max(xs) - min(xs) > 8.0:
            skins.append((1, ys[0], min(xs), max(xs), min(zs), max(zs), f))

    def in_room(story, px, py):
        return any(a < px < c and b < py < e for a, b, c, e in rooms.get(story, ()))

    def story_of(z0, z1):
        zm = (z0 + z1) / 2.0
        best, bd = None, None
        for st in rooms:
            zz = _story_z0(st, wall_h)
            if zz - 0.5 <= zm <= zz + wall_h + 0.5:
                dd = abs(zm - (zz + wall_h / 2.0))
                if bd is None or dd < bd:
                    best, bd = st, dd
        return best

    keys = ('m', 'finish')   # keep side / out tags: gutters and downspouts follow them
    done = set()
    for i, a in enumerate(skins):
        for b in skins[i + 1:]:
            if a[0] != b[0] or a[6].get('lift') != b[6].get('lift'):
                continue
            gap = abs(a[1] - b[1])
            if not (2.0 <= gap <= 8.0):
                continue
            if min(a[3], b[3]) - max(a[2], b[2]) < 8.0:
                continue
            if min(a[5], b[5]) - max(a[4], b[4]) < 1.0:
                continue
            fa, fb = a[6], b[6]
            if id(fa) in done or id(fb) in done:
                continue
            if {fa.get('m'), fb.get('m')} != {'wall_ext', 'wall_int'}:
                continue
            st = story_of(max(a[4], b[4]), min(a[5], b[5]))
            if st is None:
                continue
            mid = (max(a[2], b[2]) + min(a[3], b[3])) / 2.0

            def outside(s_, o_):
                d = 6.0 if s_[1] > o_[1] else -6.0
                c = s_[1] + d
                return (c, mid) if s_[0] == 0 else (mid, c)

            a_in = in_room(st, *outside(a, b))
            b_in = in_room(st, *outside(b, a))
            if a_in == b_in:
                continue
            outer, inner = (fb, fa) if a_in else (fa, fb)
            oc, ic = (b, a) if a_in else (a, b)
            od = 1.0 if oc[1] > ic[1] else -1.0
            centre = ccx if oc[0] == 0 else ccy
            if od * (centre - oc[1]) <= 0.0:
                continue
            if outer.get('m') != 'wall_int' or inner.get('m') != 'wall_ext':
                continue
            oq = outside(oc, ic)
            if not any(pa - 1.0 <= oq[0] <= pc + 1.0 and pb - 1.0 <= oq[1] <= pe + 1.0
                       for pa, pb, pc, pe in porches):
                continue
            saved_o = {k: outer[k] for k in keys if k in outer}
            saved_i = {k: inner[k] for k in keys if k in inner}
            for f_, src in ((outer, saved_i), (inner, saved_o)):
                for k in keys:
                    f_.pop(k, None)
                f_.update(src)
            done.add(id(fa)); done.add(id(fb))

def _clad_exposed_interior_faces(faces, items, wall_h):
    """Siding on every wall face that looks out of the house.

    A drawn wall is interior or exterior as a whole, so a wall that is only
    partly bordered by another room (a room that stops short, a porch room in
    front of part of the wall) came out with interior paint on the stretch
    that faces the yard: siding on only part of the wall. A face whose
    outside is not over any room of its storey now wears the cladding of the
    house's outside skin. Faces inside rooms are untouched.
    """
    import takeoff_rules as _tr
    rooms = {}
    for d in items:
        if d.get('type') != 'room' or _tr.effective_kind(d) != 'Room':
            continue
        try:
            x, y = float(d.get('x', 0)), float(d.get('y', 0))
            w, h = float(d.get('w', 0)), float(d.get('h', 0))
        except (TypeError, ValueError):
            continue
        rooms.setdefault(_item_story(d), []).append(
            (min(x, x + w) - 6.0, min(y, y + h) - 6.0, max(x, x + w) + 6.0, max(y, y + h) + 6.0))
    if not rooms:
        return
    skins = [f for f in faces if f.get('m') == 'wall_ext' and f.get('side') == 'ext'
             and f.get('part') in (None, 'wall')]
    if not skins:
        return

    def story_of(zm):
        best, bd = None, None
        for s in rooms:
            z0 = _story_z0(s, wall_h)
            if z0 - 0.5 <= zm <= z0 + wall_h + 0.5:
                d = abs(zm - (z0 + wall_h / 2.0))
                if bd is None or d < bd:
                    best, bd = s, d
        return best

    for f in faces:
        if (f.get('m') != 'wall_int' or f.get('part') not in (None, 'wall')
                or len(f.get('v') or ()) < 3 or f.get('finish_int')):
            continue
        vs = f['v']
        n = _vface_normal(vs)
        if n is None:
            continue
        nx, ny = n
        tx, ty = -ny, nx
        ts = [tx * p[0] + ty * p[1] for p in vs]
        if max(ts) - min(ts) <= 8.0 and f.get('side') != 'ext':
            continue                      # an end cap, not a wall face
        z0, z1 = min(p[2] for p in vs), max(p[2] for p in vs)
        s = story_of((z0 + z1) / 2.0)
        if s is None:
            continue
        cx = sum(p[0] for p in vs) / len(vs)
        cy = sum(p[1] for p in vs) / len(vs)
        qx, qy = cx + nx * 12.0, cy + ny * 12.0
        bx, by = cx - nx * 12.0, cy - ny * 12.0
        rs = rooms.get(s, ())
        # Rooms of the storeys below count too: an upper wall over the house
        # below looks into the house (an attic or open-to-below), not the yard.
        below = [r for k, lst in rooms.items() if 1 <= k < s for r in lst]
        if any(a <= qx <= c and b <= qy <= e for a, b, c, e in list(rs) + below):
            continue                      # looks into a room: stays interior
        if not any(a <= bx <= c and b <= by <= e for a, b, c, e in rs):
            continue                      # not a wall of this house's rooms
        ref, rd = None, None              # the nearest outside skin at this height
        for sf in skins:
            if sf.get('lift') != f.get('lift'):
                continue
            sz = [p[2] for p in sf['v']]
            if min(z1, max(sz)) - max(z0, min(sz)) <= 0.5:
                continue
            sx = sum(p[0] for p in sf['v']) / len(sf['v'])
            sy = sum(p[1] for p in sf['v']) / len(sf['v'])
            dd = (sx - cx) ** 2 + (sy - cy) ** 2
            if rd is None or dd < rd:
                ref, rd = sf, dd
        if ref is None:
            continue
        f['m'] = 'wall_ext'
        f['side'] = 'ext'
        f['out'] = (nx, ny)
        f['ext_wall'] = True
        f['wz0'] = f.get('wz0', ref.get('wz0', z0))
        if ref.get('finish'):
            f['finish'] = ref['finish']


def _build_walls(faces, items, wall_h, cx, cy, shutters='none'):
    items = list(items) + _implied_basement_walls(items)
    rises = _raised_wall_rises(items)
    _RAISED_EAVE_WALLS.clear()
    _CEILING_LEDGERS.clear()
    walls = []
    for d in items:
        if d.get('type') != 'wall':
            continue
        seg = _seg(d['x1'], d['y1'], d['x2'], d['y2'])
        if not seg:
            continue
        wt = d.get('wall_type', 'interior')
        story = _item_story(d)
        rise = float(rises.get(id(d), 0.0))
        walls.append({
            'x1': d['x1'], 'y1': d['y1'], 'x2': d['x2'], 'y2': d['y2'],
            'seg': seg, 't': _WALL_T.get(wt, 4.0),
            'ext': wt.startswith('exterior') or wt == 'structural',
            'story': story,
            'z0': _item_z0(d, wall_h),
            'height': _item_height(d, wall_h) + rise,
            'ops': [],
        })
        if rise > 0.5:
            walls[-1]['raise_in'] = rise
            _RAISED_EAVE_WALLS.append({'x1': d['x1'], 'y1': d['y1'],
                                       'x2': d['x2'], 'y2': d['y2'], 'rise': rise,
                                       'z0': walls[-1]['z0'],
                                       'top': walls[-1]['z0'] + walls[-1]['height'],
                                       'story': story, 't': walls[-1]['t']})
        if _RICH:
            _rich_wall(walls[-1], d, wt)
    # cq-walk8 (owner pt942u): room-tool rooms keep their walls when a
    # wall-tool wall is added; only edges no drawn wall covers are implied,
    # and edges two rooms share are one wall (no double wall).
    walls.extend(_implied_walls_from_rooms(items, wall_h, walls))
    items = list(items) + _auto_garage_doors(items)      # ranch walk: a garage gets its door
    claimed = set()
    sym = _symbol_openings(items)
    sym_of = {id(v): f for f, v in sym}
    for d in list(items) + [v for _f, v in sym]:
        story = _item_story(d)
        if d.get('type') in ('door', 'cased_opening'):
            if d.get('type') == 'cased_opening':
                wdt = float(d.get('width_in', d.get('width', 36)))
                dh = float(d.get('height_in', d.get('height', 80)))
                kind = 'cased_opening'
            else:
                wdt = float(d.get('width', 36))
                dh = float(d.get('height', 80))
                kind = 'door'
            rot = math.radians(float(d.get('rotation', 0)))
            p0 = (float(d['x']), float(d['y']))
            p1 = (p0[0] + wdt * math.cos(rot), p0[1] + wdt * math.sin(rot))
            z_lo, z_hi = 0.0, dh
        elif d.get('type') == 'window':
            p0 = (float(d['x1']), float(d['y1']))
            p1 = (float(d['x2']), float(d['y2']))
            z_lo, z_hi = window_z_range(d, wall_h)    # Lake house walk N4: sill height
            kind = 'window'
        else:
            continue
        best_i, best_d = None, 1e9
        for i, wall in enumerate(walls):
            if wall['story'] != story:
                continue
            hit = _opening_on_wall(p0, p1, wall)
            if not hit:
                continue
            length, ux, uy, nx, ny = wall['seg']
            dist = abs(_off((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2,
                            wall['x1'], wall['y1'], nx, ny))
            if dist < best_d:
                best_i, best_d = i, dist
                best_hit = hit
        if best_i is None and id(d) in sym_of and kind == 'door':
            # American Foursquare walk (#36): a swing door symbol whose wall line
            # (its bottom edge) sits a swing-depth off the wall -- the symbol was
            # placed with its top edge on the wall -- binds by the symbol edge
            # nearest a parallel wall instead, so it cuts the wall like the others.
            alt = _swing_symbol_wall_edge(sym_of[id(d)], d, walls, story)
            if alt is not None:
                p0, p1 = alt
                for i, wall in enumerate(walls):
                    if wall['story'] != story:
                        continue
                    hit = _opening_on_wall(p0, p1, wall)
                    if not hit:
                        continue
                    length, ux, uy, nx, ny = wall['seg']
                    dist = abs(_off((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2,
                                    wall['x1'], wall['y1'], nx, ny))
                    if dist < best_d:
                        best_i, best_d = i, dist
                        best_hit = hit
        if best_i is None:
            continue
        claimed.add(id(d))
        if id(d) in sym_of:
            sym_of[id(d)]['_hosted_sym'] = True     # drawn as the opening, not as a fixture
        host = walls[best_i]
        zbase = host.get('z0', _story_z0(story, wall_h))
        wh = host.get('height', wall_h)
        walls[best_i]['ops'].append({
            's0': best_hit[0], 's1': best_hit[1],
            'z0': zbase + z_lo, 'z1': zbase + min(z_hi, wh - 2),
            'kind': kind,
        })
        if _RICH:
            _rich_opening(walls[best_i]['ops'][-1], d, p0, p1,
                          _door_room_out_sign(d, items) if kind == 'door' else None)
    if _RICH:
        for (wid, s_end), _o in _outside_corner_ends(walls, cx, cy).items():
            for wall in walls:
                if id(wall) == wid:
                    wall.setdefault('_oc', set()).add(0 if s_end < 1e-6 else 1)
    _orient_reentrant_open_air_walls(walls, items, cx, cy)   # Walk #47 (KY homestead)
    for wall in walls:
        story = wall['story']
        z0 = wall.get('z0', _story_z0(story, wall_h))
        z1 = z0 + wall.get('height', wall_h)
        wall['_trim_z'] = (float(z0), float(z1))
        start = len(faces)
        _cut_wall(faces, wall, wall['ops'], z0, z1, cx, cy, story,
                  shutters)
        if _RICH:
            _rich_tag_wall(faces, start, wall, z0, cx, cy)
    # Openings that didn't land on a wall still get a freestanding leaf / pane.
    for d in items:
        if id(d) in claimed:
            continue
        mark = len(faces)
        story = _item_story(d)
        zbase = _item_z0(d, wall_h)
        if d.get('type') == 'door':
            wdt = float(d.get('width', 36))
            rot = math.radians(float(d.get('rotation', 0)))
            x, y = float(d['x']), float(d['y'])
            dx, dy = wdt * math.cos(rot), wdt * math.sin(rot)
            dh = min(float(d.get('height', 80)), wall_h - 2)
            _add(faces, [(x, y, zbase), (x + dx, y + dy, zbase),
                         (x + dx, y + dy, zbase + dh), (x, y, zbase + dh)],
                 'door', story, detail='panel')
        elif d.get('type') == 'window':
            sill, head = window_z_range(d, wall_h)
            _add(faces, [(d['x1'], d['y1'], zbase + sill),
                         (d['x2'], d['y2'], zbase + sill),
                         (d['x2'], d['y2'], zbase + head),
                         (d['x1'], d['y1'], zbase + head)],
                 'glass', story)
        if _RICH:
            _rich_tag_run(faces, mark, d.get('_uid3d'), 'opening')
    return walls


def _rich_wall(wall, d, wt):
    """Quick 3D only: item id, per-wall finish, and the per-wall thickness."""
    from wall_finish import finish_from_wall_dict
    try:
        fin = finish_from_wall_dict(d, float(wall.get('height') or 96.0))
    except Exception:
        _crash_log.note_swallowed('viewer3d._rich_wall')
        fin = None
    wall['uid'] = d.get('_uid3d')
    wall['finish'] = fin.to_dict() if fin is not None else {}
    if d.get('wainscot_off') is True:
        wall['wain_off'] = True              # per-wall wainscot choice (default: every outside wall)
    if fin is not None and fin.thickness_in:
        wall['t'] = max(2.0, float(fin.thickness_in))


def _door_room_out_sign(d, items):
    """door_styles.door_outside_sign from the plan's room dicts on the door's floor."""
    from door_styles import door_outside_sign, room_is_enclosed
    st = _item_story(d)
    rooms = []
    for r in items or ():
        if r.get('type') != 'room' or _item_story(r) != st or not room_is_enclosed(r):
            continue
        try:
            x, y, w, h = (float(r.get(k, 0)) for k in ('x', 'y', 'w', 'h'))
        except (TypeError, ValueError):
            continue
        rooms.append((x, y, x + w, y + h))
    try:
        return door_outside_sign(d.get('x', 0), d.get('y', 0), d.get('rotation', 0),
                                 d.get('width', 36), rooms)
    except (TypeError, ValueError):
        return None


def _rich_opening(op, d, p0, p1, out_sign=None):
    """Quick 3D only: id, door style, hinge end, and the side the leaf swings to."""
    op['uid'] = d.get('_uid3d')
    if d.get('_garage_house'):
        op['no_walk'] = True                  # Colonial walk bug 8: opens into the garage
    if op['kind'] == 'window':
        if d.get('win_type'):
            op['wtype'] = str(d.get('win_type'))     # Cape Cod walk bug 3: window type
        return
    if op['kind'] != 'door':
        return
    import door_access3d as _da
    acc = {k: d[k] for k in _da.DOOR_KEYS if k in d}
    if acc:
        op['acc'] = acc
    from door_styles import validate_door_style
    ds = validate_door_style(d)
    op['style'] = ds.style
    if ds.style == 'overhead' and d.get('open_frac') is not None:
        op['open_frac'] = d.get('open_frac')      # UX1: overhead doors roll up (0 closed .. 1 open)
    op['swing'] = ds.swing
    op['direction'] = ds.direction
    from door_styles import door_type_of
    op['dtype'] = door_type_of(d)                 # Barndo walk bug 6: double / slider / pocket / bifold
    rot = math.radians(float(d.get('rotation', 0)))
    side = 1.0 if ds.direction == 'out' else -1.0
    if out_sign is not None:
        side *= float(out_sign)          # Cape Cod walk bug 4: in / out follow the room
    # Plan swing side: local (0, side) turned by the item rotation (items.py).
    op['swing_vec'] = (-side * math.sin(rot), side * math.cos(rot))
    op['hinge_xy'] = p1 if ds.swing == 'right' else p0


def _rich_tag_wall(faces, start, wall, z0, cx, cy):
    """Tag a wall's new faces with its id; mark the outside skin with its finish."""
    length, ux, uy, nx, ny = wall['seg']
    x1, y1 = wall['x1'], wall['y1']
    mx, my = (x1 + wall['x2']) / 2.0, (y1 + wall['y2']) / 2.0
    ext = -1.0 if (nx * (cx - mx) + ny * (cy - my)) > 0 else 1.0
    half = wall['t'] / 2.0
    uid = wall.get('uid')
    fin = wall.get('finish') or {}
    for f in faces[start:]:
        if 'uid' not in f:
            f['uid'] = uid
            f['part'] = 'wall'
        if f.get('part') != 'wall' or f['m'] not in ('wall_ext', 'wall_int'):
            continue
        vs = f['v']
        px = sum(v[0] for v in vs) / len(vs)
        py = sum(v[1] for v in vs) / len(vs)
        off = _off(px, py, x1, y1, nx, ny)
        if fin and f['m'] == 'wall_ext':
            f['finish'] = fin          # end caps follow the cladding too
        if abs(off - ext * half) < 0.35:
            f['side'] = 'ext'
            f['wid'] = id(wall)
            f['out'] = (ext * nx, ext * ny)
            oc0, oc1 = _corner_end_flags(wall)
            wraps = []
            for flag, s_c, d in ((oc0, -half, -1.0), (oc1, length + half, 1.0)):
                if not flag:
                    continue
                qx = x1 + ux * s_c + nx * ext * half
                qy = y1 + uy * s_c + ny * ext * half
                if any(abs((v[0] - qx) * ux + (v[1] - qy) * uy) < 0.05 for v in vs):
                    wraps.append((qx, qy, d * ux, d * uy))
            if wraps:
                f['wrap'] = wraps
            f['wz0'] = float(z0)
            f['ext_wall'] = bool(wall.get('ext'))
            if fin:
                f['finish'] = fin


def _rich_tag_run(faces, start, uid, part):
    for f in faces[start:]:
        if 'uid' not in f:
            f['uid'] = uid
            f['part'] = part


def _stick(faces, x, y, ux, uy, nx, ny, z0, z1, mat, story, along=1.5, thick=3.5):
    if z1 - z0 < 0.4:
        return
    start = len(faces)
    ax, ay = ux * (along / 2.0), uy * (along / 2.0)
    bx, by = nx * (thick / 2.0), ny * (thick / 2.0)
    _prism(faces, [
        (x - ax - bx, y - ay - by),
        (x + ax - bx, y + ay - by),
        (x + ax + bx, y + ay + by),
        (x - ax + bx, y - ay + by),
    ], z0, z1, mat, story)
    # Posts run in Z; girts / carriers / plates run in plan along ux,uy.
    if abs(z1 - z0) >= float(along):
        axis = (0.0, 0.0, 1.0)
    else:
        axis = (float(ux), float(uy), 0.0)
    _stamp_frame(faces, start, mat, axis=axis, origin=(float(x), float(y), float(min(z0, z1))))


def _header_depth(width_in):
    """Actual height of the built-up header for this rough-opening width.

    Doubled 2x6 to 4 ft, 2x8 to 6 ft, 2x10 to 8 ft, then an LVL. Same
    steps as the takeoff. No shim is added.
    """
    ft = float(width_in) / 12.0
    if ft <= 4.0:
        return 5.5
    if ft <= 6.0:
        return 7.25
    if ft <= 8.0:
        return 9.25
    if ft <= 10.0:
        return 9.25
    if ft <= 12.0:
        return 11.875
    if ft <= 16.0:
        return 14.0
    return 16.0


def _opening_ends(width_in):
    """King and jack counts on one side of the opening.

    Both sides together match the takeoff: one jack and one king each side
    up to 3 ft 6 in, an extra king to 5 ft, two jacks to 8 ft, and another
    jack past that.
    """
    ft = float(width_in) / 12.0
    if ft <= 3.5:
        return 1, 1
    if ft <= 5.0:
        return 2, 1
    if ft <= 8.0:
        return 2, 2
    if ft <= 12.0:
        return 2, 3
    return 3, 3



def _normalize_floor_system(raw):
    """Aliases shared with the estimator: tji / floor_truss / 2x10 / 2x12 / empty."""
    if isinstance(raw, dict):
        est = raw.get('estimator') if isinstance(raw.get('estimator'), dict) else raw
        raw = (est or {}).get('floor_system', '')
    text = str(raw or '').strip().lower().replace('-', '').replace(' ', '_')
    if text in ('2x10', '2x10_rim', '2x10_12', '2x10_12oc'):
        return '2x10'
    if text in ('2x12', '2x12_rim', '2x12_12', '2x12_12oc'):
        return '2x12'
    if text in ('tji', 'tgi', 'ijoist', 'i_joist', 'i-joist'):
        return 'tji'
    if text in ('floor_truss', 'engineered_truss', 'floortruss'):
        return 'floor_truss'
    return ''


def _floor_depth_in(system, fallback=9.25):
    return {
        'tji': 9.5,
        'floor_truss': 16.0,
        '2x12': 11.25,
        '2x10': 9.25,
    }.get(system or '', fallback)


def _tag_kind(faces, start, part=None, kind=None):
    for f in faces[start:]:
        if part:
            f['part'] = part
        if kind:
            f['kind'] = kind


def _plate_run(faces, wall, z0, z1, mat, s0, s1, part=None):
    """A plate segment along a wall from station s0 to s1."""
    length, ux, uy, nx, ny = wall['seg']
    a = max(0.0, min(length, float(s0)))
    b = max(0.0, min(length, float(s1)))
    # Corner laps may extend a few inches past the wall end.
    a = min(a, b)
    if b - a < 2.0 and not (s1 > length or s0 < 0):
        if b - a < 0.8:
            return
    a = float(s0)
    b = float(s1)
    if b - a < 0.8:
        return
    x1, y1 = wall['x1'] + ux * a, wall['y1'] + uy * a
    x2, y2 = wall['x1'] + ux * b, wall['y1'] + uy * b
    bx, by = nx * 1.75, ny * 1.75
    start = len(faces)
    _prism(faces, [
        (x1 - bx, y1 - by), (x2 - bx, y2 - by),
        (x2 + bx, y2 + by), (x1 + bx, y1 + by),
    ], z0, z1, mat, wall['story'])
    if part:
        _mark_part(faces, start, part)


def _wall_xy(wall, s):
    length, ux, uy, nx, ny = wall['seg']
    return wall['x1'] + ux * s, wall['y1'] + uy * s


def _corner_meets(walls, tol=6.0):
    """Pairs of wall ends that share a corner: (wall, end_s, other, other_s)."""
    ends = []
    for w in walls:
        length = w['seg'][0]
        ends.append((w, 0.0, w['x1'], w['y1']))
        ends.append((w, length, w['x1'] + w['seg'][1] * length, w['y1'] + w['seg'][2] * length))
    out = []
    for i, (wa, sa, xa, ya) in enumerate(ends):
        for wb, sb, xb, yb in ends[i + 1:]:
            if wa is wb or wa['story'] != wb['story']:
                continue
            if math.hypot(xa - xb, ya - yb) > tol:
                continue
            out.append((wa, sa, wb, sb))
    return out


def _add_three_stud_corner(faces, wall, end_s, wall_h, extra=True):
    """Two (or three) studs in from a wall end: 3-stud / California packing."""
    length, ux, uy, nx, ny = wall['seg']
    zbase = wall.get('z0', _story_z0(wall['story'], wall_h))
    stud_z0 = zbase + 1.5
    stud_z1 = zbase + wall.get('height', wall_h) - _top_plates_in()
    inward = 1.0 if end_s < length * 0.5 else -1.0
    stations = [end_s + inward * 0.75, end_s + inward * 2.25]
    if extra or wall.get('raise_in'):     # a raised wall: always the list's 3
        stations.append(end_s + inward * 3.75)
    for s in stations:
        if s < 0.3 or s > length - 0.3:
            continue
        _stick(faces, wall['x1'] + ux * s, wall['y1'] + uy * s,
               ux, uy, nx, ny, stud_z0, stud_z1, 'stud', wall['story'])


def _add_cap_laps(faces, walls, wall_h):
    """Double top plate with offset joints and laps at corners / T's (R602.3.2)."""
    lap = 24.0
    for wall in walls:
        length = wall['seg'][0]
        zbase = wall.get('z0', _story_z0(wall['story'], wall_h))
        plate_top = zbase + wall.get('height', wall_h)
        plate_bot = plate_top - _top_plates_in()
        # Lower top plate: joint near mid-span on long walls.
        if length > 192.0:
            mid = length * 0.5
            _plate_run(faces, wall, plate_bot, plate_bot + 1.5, 'plate', 0.0, mid, 'top_plate_lo')
            _plate_run(faces, wall, plate_bot, plate_bot + 1.5, 'plate', mid + 0.125, length, 'top_plate_lo')
            # Upper plate joints offset at least 24 in (IRC).
            if _PLATE_COUNT != 1:
                _plate_run(faces, wall, plate_bot + 1.5, plate_top, 'plate', 0.0, mid + lap, 'top_plate_hi')
                _plate_run(faces, wall, plate_bot + 1.5, plate_top, 'plate', mid + lap + 0.125, length, 'top_plate_hi')
        else:
            _plate_run(faces, wall, plate_bot, plate_bot + 1.5, 'plate', 0.0, length, 'top_plate_lo')
            if _PLATE_COUNT != 1:
                _plate_run(faces, wall, plate_bot + 1.5, plate_top, 'plate', 0.0, length, 'top_plate_hi')
    # Lap the cap plate of one wall onto the adjoining wall at each corner.
    if _PLATE_COUNT == 1:
        return
    seen = set()
    for wa, sa, wb, sb in _corner_meets(walls):
        key = (id(wa), id(wb), round(sa, 1), round(sb, 1))
        if key in seen:
            continue
        seen.add(key)
        length_b = wb['seg'][0]
        zbase = wb.get('z0', _story_z0(wb['story'], wall_h))
        plate_top = zbase + wb.get('height', wall_h)
        plate_bot = plate_top - _top_plates_in()
        if sb <= 1.0:
            s0, s1 = 0.0, min(length_b, lap)
        else:
            s0, s1 = max(0.0, length_b - lap), length_b
        _plate_run(faces, wb, plate_bot + 1.5, plate_top, 'plate', s0, s1, 'top_plate_lap')


_OPEN_AIR_RECTS: list = []


def _implied_walls_from_rooms(items, wall_h, drawn=None):
    """Room edges as walls, so room-tool plans stand up and openings bind.

    With no drawn walls every room edge is used (the old room-only path).
    With drawn walls (a wall-tool wall added to a room-tool plan, owner
    pt942u) only rooms the drawn walls mostly miss are used, and only the
    parts of their edges no parallel drawn wall covers. Open-air rooms
    (porch, deck, patio, ...) get no implied walls once walls are drawn.
    Collinear edges of neighbouring rooms are merged into one wall; an edge
    with room on both sides is an interior wall.
    """
    drawn = [w for w in (drawn or ()) if w.get('seg')]
    rooms = []
    for d in (items or []):
        if d.get('type') != 'room':
            continue
        try:
            x, y, w, h = float(d['x']), float(d['y']), float(d['w']), float(d['h'])
        except (KeyError, TypeError, ValueError):
            continue
        if w < 1.0 or h < 1.0:
            continue
        rooms.append((d, x, y, w, h))
    tol = 9.0

    def _cover(axis, c, lo, hi, story):
        """Intervals of [lo, hi] on line axis=c covered by drawn walls."""
        out = []
        for wl in drawn:
            if wl.get('story', 1) != story:
                continue
            x1, y1, x2, y2 = float(wl['x1']), float(wl['y1']), float(wl['x2']), float(wl['y2'])
            if axis == 'h':
                if abs(y1 - y2) > 1.0 or abs((y1 + y2) / 2 - c) > tol:
                    continue
                a, b = sorted((x1, x2))
            else:
                if abs(x1 - x2) > 1.0 or abs((x1 + x2) / 2 - c) > tol:
                    continue
                a, b = sorted((y1, y2))
            a, b = max(a - tol, lo), min(b + tol, hi)
            if b > a:
                out.append((a, b))
        return out

    def _subtract(lo, hi, cov):
        pieces, cur = [], lo
        for a, b in sorted(cov):
            if a > cur:
                pieces.append((cur, min(a, hi)))
            cur = max(cur, b)
            if cur >= hi:
                break
        if cur < hi:
            pieces.append((cur, hi))
        return [(a, b) for a, b in pieces if b - a > 6.0]

    open_air = ('porch', 'deck', 'patio', 'balcony', 'carport', 'pergola')
    rooms_used = []
    for d, x, y, w, h in rooms:
        story = _item_story(d)
        key0 = (story, round(_item_z0(d, wall_h), 2), round(_item_height(d, wall_h), 2))
        edges = (('h', y, x, x + w), ('v', x + w, y, y + h),
                 ('h', y + h, x, x + w), ('v', x, y, y + h))
        if drawn:
            if any(k in str(d.get('label', '')).lower() for k in open_air):
                continue
            per = 2.0 * (w + h)
            got = 0.0
            for axis, c, lo, hi in edges:
                cov = _cover(axis, c, lo, hi, story)
                got += (hi - lo) - sum(b - a for a, b in _subtract(lo, hi, cov))
            if got > 0.5 * per:
                continue        # a room inside drawn walls: the walls are the walls
        rooms_used.append((d, story, key0, edges))
    walls = []
    claimed = {}

    def _inside(px, py, story):
        return any(rx < px < rx + rw and ry < py < ry + rh
                   and _item_story(rd) == story
                   for rd, rx, ry, rw, rh in rooms)

    def _in_porch(px, py, story):
        return any(rx < px < rx + rw and ry < py < ry + rh
                   and _item_story(rd) == story
                   and (str(rd.get('kind', '')).lower() == 'porch'
                        or 'porch' in str(rd.get('label', '')).lower())
                   for rd, rx, ry, rw, rh in rooms)

    # Room order and edge direction as before (old files keep their faces);
    # an edge part another room already gave, or a drawn wall covers, is skipped.
    for d, story, key0, edges in rooms_used:
        x, y = float(d['x']), float(d['y'])
        w, h = float(d['w']), float(d['h'])
        rect = ((x, y, x + w, y), (x + w, y, x + w, y + h),
                (x + w, y + h, x, y + h), (x, y + h, x, y))
        for (axis, c, lo, hi), (x1, y1, x2, y2) in zip(edges, rect):
            key = key0 + (axis,)
            # A room set just inside another (a bedroom 12 in in from the
            # main box) shares that wall: a parallel edge within 12.5 in counts.
            cov = [(a_, b_) for c_, a_, b_ in claimed.get(key, ()) if abs(c_ - c) <= 12.5]
            if drawn:
                cov += _cover(axis, c, lo, hi, story)
            pieces = _subtract(lo, hi, cov) if cov else [(lo, hi)]
            # Shouse walk bug 2/3: a tall room's edge (e.g. 12 ft garage) is not
            # claimed by an adjacent shorter room (8 ft great room) because key0
            # includes height. Split any remaining piece at other rooms' parallel
            # boundaries bordering c so the shared interior segment stays interior
            # while the open-porch / exterior segment becomes ext=True (getting
            # exterior siding, wainscot, and proper eave trim).
            cuts = set()
            for rd, rx, ry, rw, rh in list(rooms) + list(_OPEN_AIR_RECTS):
                if not _is_open_air_room(rd):
                    continue
                if _item_story(rd) != story:
                    continue
                # Only a neighbour whose walls have a different height (the 12 ft
                # garage beside the 8 ft great room) leaves an unclaimed stretch;
                # same-height neighbours already claim their shared edge.
                rkey = (story, round(_item_z0(rd, wall_h), 2), round(_item_height(rd, wall_h), 2))
                if rkey == key0:
                    continue
                if axis == 'h':
                    if abs(ry - c) <= 12.5 or abs((ry + rh) - c) <= 12.5:
                        cuts.add(rx)
                        cuts.add(rx + rw)
                else:
                    if abs(rx - c) <= 12.5 or abs((rx + rw) - c) <= 12.5:
                        cuts.add(ry)
                        cuts.add(ry + rh)
            split_at = set()
            if cuts:
                split_pieces = []
                for pa, pb in pieces:
                    pts = sorted(pt for pt in cuts if pa + 1.0 < pt < pb - 1.0)
                    cur = pa
                    split_at.update(pts)
                    for pt in pts:
                        split_pieces.append((cur, pt))
                        cur = pt
                    split_pieces.append((cur, pb))
                pieces = split_pieces
            claimed.setdefault(key, []).append((c, lo, hi))
            fwd = (x2 - x1) + (y2 - y1) > 0
            if not fwd:
                pieces = [(b_, a_) for a_, b_ in reversed(pieces)]
            for a_, b_ in pieces:
                if axis == 'h':
                    px1, py1, px2, py2 = a_, c, b_, c
                    mx, my, nx, ny = (a_ + b_) / 2, c, 0.0, 6.0
                else:
                    px1, py1, px2, py2 = c, a_, c, b_
                    mx, my, nx, ny = c, (a_ + b_) / 2, 6.0, 0.0
                seg = _seg(px1, py1, px2, py2)
                if not seg:
                    continue
                in_pos = _inside(mx + nx, my + ny, story)
                in_neg = _inside(mx - nx, my - ny, story)
                interior = in_pos and in_neg
                ext_dir = None
                from_split = any(abs(a_ - q) < 0.01 or abs(b_ - q) < 0.01 for q in split_at)
                out_porch = (_in_porch(mx - nx, my - ny, story) if in_pos
                             else _in_porch(mx + nx, my + ny, story))
                if from_split and not interior and (in_pos != in_neg):
                    s_out = -1.0 if in_pos else 1.0
                    ext_dir = (s_out * (nx / 6.0), s_out * (ny / 6.0))
                wz0, wh = key0[1], key0[2]
                if not interior and d.get('_garage_slab_z') is not None:
                    _slab_z = float(d['_garage_slab_z'])
                    wh = (wz0 + wh) - _slab_z
                    wz0 = _slab_z
                wdict = {
                    'x1': px1, 'y1': py1, 'x2': px2, 'y2': py2,
                    'seg': seg, 't': 3.5, 'ext': not interior, 'story': story,
                    'z0': wz0, 'height': wh, 'ops': [],
                }
                if ext_dir is not None:
                    wdict['ext_dir'] = ext_dir
                walls.append(wdict)
    return walls


def _tji_joist(faces, x0, y0, x1, y1, z0, z1, story):
    """I-section: 1.5 x 2.3 in flanges and a 7/16 in OSB web, depth z1-z0."""
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 4.0 or z1 - z0 < 3.0:
        return
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    fw, ft, ww = 2.3, 1.5, 0.4375  # flange width, flange thickness, web thickness
    def strip(half_w, za, zb, mat, part):
        bx, by = nx * half_w, ny * half_w
        start = len(faces)
        _prism(faces, [
            (x0 - bx, y0 - by), (x1 - bx, y1 - by),
            (x1 + bx, y1 + by), (x0 + bx, y0 + by),
        ], za, zb, mat, story)
        _tag_kind(faces, start, part, part)
    strip(fw / 2.0, z0, z0 + ft, 'tji_flange', 'tji_flange')
    strip(fw / 2.0, z1 - ft, z1, 'tji_flange', 'tji_flange')
    strip(ww / 2.0, z0 + ft, z1 - ft, 'tji_web', 'tji_web')


def _floor_truss_joist(faces, x0, y0, x1, y1, z0, z1, story):
    """Open-web floor truss: 2x4 chords (LVL tag) and diagonal webs."""
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 4.0 or z1 - z0 < 6.0:
        return
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    half = 0.75
    bx, by = nx * half, ny * half
    start = len(faces)
    _prism(faces, [
        (x0 - bx, y0 - by), (x1 - bx, y1 - by),
        (x1 + bx, y1 + by), (x0 + bx, y0 + by),
    ], z0, z0 + 3.5, 'lvl', story)
    _prism(faces, [
        (x0 - bx, y0 - by), (x1 - bx, y1 - by),
        (x1 + bx, y1 + by), (x0 + bx, y0 + by),
    ], z1 - 3.5, z1, 'lvl', story)
    # Diagonals every 24 in.
    s = 0.0
    guard = 0
    while s < length - 8.0 and guard < 40:
        p0x, p0y = x0 + ux * s, y0 + uy * s
        p1x, p1y = x0 + ux * min(length, s + 24.0), y0 + uy * min(length, s + 24.0)
        za, zb = (z0 + 3.5, z1 - 3.5) if (guard % 2 == 0) else (z1 - 3.5, z0 + 3.5)
        _sloped_board(faces, (p0x, p0y, za), (p1x, p1y, zb), 1.5, 1.5,
                      min(za, zb) - 2.0, 'lvl')
        s += 24.0
        guard += 1
    _tag_kind(faces, start, 'floor_truss', 'floor_truss')



# Fascia board depth on eaves and rakes; the boxed soffit closes at its bottom edge.
FASCIA_H = 8.0


def _rake_overhang(eave):
    """Gable/rake overhang past the end wall, same edge the roof uses.

    One formula so purlin end trim cannot drift from the finished roof rake
    (owner t787u: cut flush with the roof/rake edge).
    """
    return max(0.0, float(eave or 0.0)) * 0.45


def _rake_kit(faces, minx, miny, maxx, maxy, e, ze, rz, lift, along_y, rake=None):
    """Fascia and soffit on the gable rakes (fly rafter), wrapping the overhang."""
    if e < 1:
        return
    r = _rake_overhang(e) if rake is None else float(rake)
    if r < 1:
        return
    fascia_h = FASCIA_H

    def close_corner(P, s_e, s_w, d_in, d_out, z_w):
        """At an eave end the flat eave soffit stays at the fascia top (ze) while the
        rake soffit now starts at the fascia bottom: close the step with a fascia
        return across the rake overhang and a cheek on the wall line, so no slot opens
        into the box.  z_w: rake soffit height over the wall line."""
        lo = ze - fascia_h
        _add(faces, [P(s_e, d_in, lo), P(s_e, d_out, lo), P(s_e, d_out, ze), P(s_e, d_in, ze)],
             'fascia', lift)
        if z_w <= ze:
            cheek = [P(s_e, d_in, lo), P(s_w, d_in, z_w), P(s_w, d_in, ze), P(s_e, d_in, ze)]
        else:
            sc = s_e + (s_w - s_e) * fascia_h / max(z_w - lo, 1e-6)
            cheek = [P(s_e, d_in, lo), P(sc, d_in, ze), P(s_e, d_in, ze)]
        _add(faces, cheek, 'fascia', lift)
    if along_y:
        midx = (minx + maxx) / 2.0
        for y, y_in in ((miny - r, miny), (maxy + r, maxy)):
            for x0, x1 in ((minx - e, midx), (midx, maxx + e)):
                z0 = ze if x0 in (minx - e, maxx + e) or x1 in (minx - e, maxx + e) else rz
                # z at each x from similar triangles
                def z_at(x):
                    # ze at the eave x, rz at midx
                    if abs(maxx + e - (minx - e)) < 1e-6:
                        return ze
                    # left eave x = minx-e, right eave = maxx+e
                    if x <= midx:
                        t = 0.0 if midx == (minx - e) else (x - (minx - e)) / (midx - (minx - e))
                    else:
                        t = 0.0 if (maxx + e) == midx else ((maxx + e) - x) / ((maxx + e) - midx)
                    return ze + (rz - ze) * (t if x <= midx else t)
                za, zb = z_at(x0), z_at(x1)
                _add(faces, [(x0, y, za - fascia_h), (x1, y, zb - fascia_h),
                             (x1, y, zb), (x0, y, za)], 'fascia', lift)
                # Soffit under the rake, wall line to fly, at the fascia bottom: parallel
                # to the roof but never in its plane (QB-A01: it z-fought the shingles).
                _add(faces, [(x0, y_in, za - fascia_h), (x1, y_in, zb - fascia_h),
                             (x1, y, zb - fascia_h), (x0, y, za - fascia_h)], 'soffit', lift)
                for s_e, s_w in ((minx - e, minx), (maxx + e, maxx)):
                    if s_e in (x0, x1):
                        close_corner(lambda s_, d_, z_: (s_, d_, z_), s_e, s_w, y_in, y,
                                     z_at(s_w) - fascia_h)
    else:
        midy = (miny + maxy) / 2.0
        for x, x_in in ((minx - r, minx), (maxx + r, maxx)):
            def z_at(y):
                if y <= midy:
                    den = midy - (miny - e)
                    t = 0.0 if abs(den) < 1e-9 else (y - (miny - e)) / den
                else:
                    den = (maxy + e) - midy
                    t = 0.0 if abs(den) < 1e-9 else ((maxy + e) - y) / den
                return ze + (rz - ze) * t
            for y0, y1 in ((miny - e, midy), (midy, maxy + e)):
                za, zb = z_at(y0), z_at(y1)
                _add(faces, [(x, y0, za - fascia_h), (x, y1, zb - fascia_h),
                             (x, y1, zb), (x, y0, za)], 'fascia', lift)
                _add(faces, [(x_in, y0, za - fascia_h), (x_in, y1, zb - fascia_h),
                             (x, y1, zb - fascia_h), (x, y0, za - fascia_h)], 'soffit', lift)
                for s_e, s_w in ((miny - e, miny), (maxy + e, maxy)):
                    if s_e in (y0, y1):
                        close_corner(lambda s_, d_, z_: (d_, s_, z_), s_e, s_w, x_in, x,
                                     z_at(s_w) - fascia_h)


def _add_ridge_and_collars(faces, bb, plate_z, pitch, stations, along_y, roof_framing):
    """2x8 ridge board and 2x4 collar ties in the upper third (R802.4.6). Stick only."""
    if _roof_hw.normalize_roof_framing(roof_framing) != 'stick':
        return
    minx, miny, maxx, maxy = bb
    z_heel = plate_z + 3.5
    if along_y:
        run = maxx - minx
        midx = (minx + maxx) / 2.0
        rise = (run / 2.0) * (pitch / 12.0)
        peak = z_heel + rise
        start = len(faces)
        _sloped_board(faces, (midx, miny, peak), (midx, maxy, peak),
                      1.5, 7.25, peak - 8.0, 'roof_frame')
        _mark_part(faces, start, 'ridge_board')
        # Collar ties at 2/3 the rise; they span the remaining third of the half-span.
        half = (maxx - minx) / 2.0
        zc = z_heel + rise * (2.0 / 3.0)
        span = half / 3.0
        # 48 in. o.c. max, a multiple of the rafter spacing, skip gable ends.
        step_in = stations[1] - stations[0] if len(stations) > 1 else 24.0
        k = max(1, int(48.0 // max(step_in, 1.0)))
        for i, y in enumerate(stations):
            if i == 0 or i == len(stations) - 1:
                continue
            if i % k:
                continue
            start = len(faces)
            _prism(faces, [
                (midx - span, y - 0.75), (midx + span, y - 0.75),
                (midx + span, y + 0.75), (midx - span, y + 0.75),
            ], zc - 3.5, zc, 'roof_frame', 1)
            _mark_part(faces, start, 'collar')
            _tally('collar')
    else:
        run = maxy - miny
        midy = (miny + maxy) / 2.0
        rise = (run / 2.0) * (pitch / 12.0)
        peak = z_heel + rise
        start = len(faces)
        _sloped_board(faces, (minx, midy, peak), (maxx, midy, peak),
                      1.5, 7.25, peak - 8.0, 'roof_frame')
        _mark_part(faces, start, 'ridge_board')
        half = (maxy - miny) / 2.0
        zc = z_heel + rise * (2.0 / 3.0)
        span = half / 3.0
        step_in = stations[1] - stations[0] if len(stations) > 1 else 24.0
        k = max(1, int(48.0 // max(step_in, 1.0)))
        for i, x in enumerate(stations):
            if i == 0 or i == len(stations) - 1 or i % k:
                continue
            start = len(faces)
            _prism(faces, [
                (x - 0.75, midy - span), (x + 0.75, midy - span),
                (x + 0.75, midy + span), (x - 0.75, midy + span),
            ], zc - 3.5, zc, 'roof_frame', 1)
            _mark_part(faces, start, 'collar')
            _tally('collar')


def _flat_purlin(faces, x0, z0, y0, y1, sx, sz, nx, nz,
                 width=3.5, thick=1.5, mat='roof_frame'):
    """2x4 laid flat on a roof plane, running along Y.

    ``(x0, z0)`` is the bottom-face centre in the roof plane. ``(sx, sz)`` is
    unit upslope in XZ; ``(nx, nz)`` is the unit normal (outward-up). The
    board is ``width`` along the slope and ``thick`` along the normal, so a
    2x4 sits 1-1/2 in above the top-chord plane and 3-1/2 in wide in-plane.
    """
    hw = width / 2.0
    start = len(faces)

    def pt(ss, y, tt):
        return (x0 + ss * hw * sx + tt * nx,
                y,
                z0 + ss * hw * sz + tt * nz)

    bot = [pt(-1, y0, 0.0), pt(1, y0, 0.0), pt(1, y1, 0.0), pt(-1, y1, 0.0)]
    top = [pt(-1, y0, thick), pt(1, y0, thick),
           pt(1, y1, thick), pt(-1, y1, thick)]
    _add(faces, top, mat, 1)
    _add(faces, list(reversed(bot)), mat, 1)
    for i in range(4):
        j = (i + 1) % 4
        _add(faces, [bot[i], bot[j], top[j], top[i]], mat, 1)
    _stamp_frame(faces, start, mat, axis=(0.0, 1.0, 0.0),
                 origin=(float(x0), float(y0), float(z0)))


def _add_pole_purlins(faces, bb, plate_z, pitch, eave_in, spacing_in):
    """2x4 purlins laid flat on the top-chord plane, spacing_in o.c. up each slope.

    Owner t785u/t786u: they sit on top of the trusses (1.5 in thick normal to
    the roof, 3.5 in wide in-plane), start at the gutter board, and run every
    24 in along the slope to the peak. The eave-line board is trimmed to the
    tail row so it does not stub past the 2x6 gutter (t784u). Every board ends
    flush with the outside face of the end truss at the gable (t787u): no
    cantilever past the barn roof framing. The metal roof plane may still
    rake past that face.
    """
    minx, miny, maxx, maxy = bb
    spacing_in = max(12.0, float(spacing_in or 24.0))
    pitch = max(1.0, float(pitch or 4))
    eave_in = max(0.0, float(eave_in or 0.0))
    z_heel = plate_z + 3.5
    drop = eave_in * (pitch / 12.0)
    z_tail = z_heel - drop
    midx = (minx + maxx) / 2.0
    rise = ((maxx - minx) / 2.0) * (pitch / 12.0)
    peak = z_heel + rise
    # End trusses are 1.5 in chords centred on the gable wall line, so the
    # outside face is miny-0.75 / maxy+0.75. All purlins, including upslope
    # rows, stop there (t787u). The eave-line board already used this trim
    # so it would not stub past the gutter (t784u).
    y0, y1 = miny - 0.75, maxy + 0.75
    y0_eave, y1_eave = y0, y1
    hyp = math.hypot(12.0, pitch)
    cos_t, sin_t = 12.0 / hyp, pitch / hyp
    width, thick = 3.5, 1.5
    start = len(faces)
    for x_eave, sx, nx in (
            (minx - eave_in,  cos_t, -sin_t),
            (maxx + eave_in, -cos_t,  sin_t)):
        sz, nz = sin_t, cos_t
        run = abs(midx - x_eave)
        slen = math.hypot(run, peak - z_tail)
        if slen < 12:
            continue
        # First board starts at the gutter: downslope bottom edge at the
        # tail-end plane, inset along the slope just enough that the 1.5 in
        # thickness does not poke through the plumb 2x6 (top outer corner
        # flush with the gutter inner face). Later boards are 24 in o.c.
        # from that first centre, last one only if it stays short of the peak.
        s_inset = thick * (sin_t / cos_t) if cos_t else 0.0
        s_first = s_inset + width / 2.0
        s_max = slen - width / 2.0 - 0.5   # do not hang over the ridge
        stations = []
        s = s_first
        while s <= s_max + 1e-9:
            stations.append(s)
            s += spacing_in
        for k, s in enumerate(stations):
            x = x_eave + sx * s
            z = z_tail + sz * s
            yy0, yy1 = (y0_eave, y1_eave) if k == 0 else (y0, y1)
            _flat_purlin(faces, x, z, yy0, yy1, sx, sz, nx, nz, width, thick)
    _mark_part(faces, start, 'purlin')


def _band_depth_in(size):
    """Nominal 2xN band -> actual depth. Unset / supplier size is a 2x12."""
    text = str(size or '').lower().replace(' ', '')
    for nom, depth in ((12, 11.25), (10, 9.25), (8, 7.25), (6, 5.5), (4, 3.5)):
        if f'x{nom}' in text or text.endswith(str(nom)):
            return depth
    return 11.25


def _is_eave_wall(wall, along_y=True):
    """Eave walls run along the ridge (Y when trusses span X)."""
    _length, ux, uy, _nx, _ny = wall['seg']
    if along_y:
        return abs(uy) >= abs(ux)
    return abs(ux) >= abs(uy)


def _add_truss_carriers(faces, shell, wall_h, face, band_size='', along_y=True):
    """One band on the OUTSIDE face and one on the INSIDE face of the eave
    posts, flush with the post tops. The truss heel bears on both, sandwiching
    the posts. Size follows the takeoff's carrier lumber (default 2x12)."""
    depth = _band_depth_in(band_size)
    for wall in shell:
        if not _is_eave_wall(wall, along_y):
            continue
        length, ux, uy, nx, ny = wall['seg']
        if length < 12:
            continue
        mid = length / 2.0
        top = wall_h
        bot = top - depth
        start = len(faces)
        for sign in (1.0, -1.0):
            off = sign * (face / 2.0 + 0.75)
            _stick(faces,
                   wall['x1'] + ux * mid + nx * off,
                   wall['y1'] + uy * mid + ny * off,
                   ux, uy, nx, ny, bot, top, 'header', 1, length, 1.5)
        _mark_part(faces, start, 'carrier')


def _add_knee_braces(faces, shell, wall_h, face, col_in, bb=None, along_y=True):
    """Knee braces from eave posts to the truss bottom chord (walls over 10 ft).

    Only eave walls: the brace runs inward, in the truss plane, and must
    stay inside the shell. `_seg` normals are inward on a CCW walk, but
    drawn walls may go either way, so the direction is the one toward the
    building centroid.
    """
    if wall_h <= 120.0:
        return
    cx = cy = None
    if bb:
        cx = 0.5 * (float(bb[0]) + float(bb[2]))
        cy = 0.5 * (float(bb[1]) + float(bb[3]))
    for wall in shell:
        if not _is_eave_wall(wall, along_y):
            continue
        length, ux, uy, nx, ny = wall['seg']
        if length < 12:
            continue
        inx, iny = nx, ny
        if cx is not None:
            mx = wall['x1'] + ux * (length / 2.0)
            my = wall['y1'] + uy * (length / 2.0)
            if inx * (cx - mx) + iny * (cy - my) < 0:
                inx, iny = -inx, -iny
        spacing = max(48.0, float(col_in or 96.0))
        stations = [0.0]
        s = spacing
        while s < length - spacing * 0.45:
            stations.append(s)
            s += spacing
        if length - stations[-1] > 1.0:
            stations.append(length)
        start = len(faces)
        for s_pos in stations:
            px, py = wall['x1'] + ux * s_pos, wall['y1'] + uy * s_pos
            # From 4 ft down the post, 4 ft inward along the bottom chord.
            z0 = wall_h - 48.0
            inward = 48.0
            qx = px + inx * (face / 2.0 + inward)
            qy = py + iny * (face / 2.0 + inward)
            _sloped_board(faces, (px, py, z0), (qx, qy, wall_h),
                          1.5, 3.5, z0 - 2.0, 'girt')
        _mark_part(faces, start, 'knee')


def _plate(faces, wall, z0, z1, mat):
    length, ux, uy, nx, ny = wall['seg']
    x1, y1 = wall['x1'], wall['y1']
    x2 = x1 + ux * length
    y2 = y1 + uy * length
    bx, by = nx * 1.75, ny * 1.75
    _prism(faces, [
        (x1 - bx, y1 - by), (x2 - bx, y2 - by),
        (x2 + bx, y2 + by), (x1 + bx, y1 + by),
    ], z0, z1, mat, wall['story'])


def _build_studs(faces, walls, wall_h, bb, n_stories):
    """Bare stud frame: plates, studs, kings, jacks, headers, sills, cripples."""
    walls = list(walls or [])
    if not walls and bb:
        minx, miny, maxx, maxy = bb
        rect = (
            (minx, miny, maxx, miny),
            (maxx, miny, maxx, maxy),
            (maxx, maxy, minx, maxy),
            (minx, maxy, minx, miny),
        )
        for story in range(1, max(1, n_stories) + 1):
            for x1, y1, x2, y2 in rect:
                seg = _seg(x1, y1, x2, y2)
                if not seg:
                    continue
                walls.append({
                    'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2,
                    'seg': seg, 't': 3.5, 'ext': True, 'story': story, 'ops': [],
                })
    raised_corner_ends = set()
    for _wa, _sa, _wb, _sb in _corner_meets(walls):
        for _w, _s in ((_wa, _sa), (_wb, _sb)):
            if _w.get('raise_in'):
                raised_corner_ends.add((id(_w), _s))
    for wall in walls:
        length, ux, uy, nx, ny = wall['seg']
        story = wall['story']
        zbase = wall.get('z0', _story_z0(story, wall_h))
        plate_top = zbase + wall.get('height', wall_h)
        plate_bot = plate_top - _top_plates_in()
        stud_z0 = zbase + 1.5
        stud_z1 = plate_bot
        _plate_run(faces, wall, zbase, zbase + 1.5, 'plate', 0.0, length, 'sill_plate')
        ops = wall.get('ops') or []
        made = 0

        def at(s, z0, z1, mat, wa=1.5):
            nonlocal made
            if made >= 160 or z1 - z0 < 0.4:
                return
            if s < 0.4 or s > length - 0.4:
                return
            made += 1
            _stick(faces, wall['x1'] + ux * s, wall['y1'] + uy * s,
                   ux, uy, nx, ny, z0, z1, mat, story, wa, 3.5)

        def blocked(s):
            for op in ops:
                n_king, n_jack = _opening_ends(op['s1'] - op['s0'])
                pad = 1.5 * (n_king + n_jack) + 0.4
                if op['s0'] - pad <= s <= op['s1'] + pad:
                    return True
            return False

        _fl = framing_layout
        spacing = _fl.stud_spacing_in(_EST_SETTINGS)
        s = spacing
        while s < length - 0.75:
            if not blocked(s):
                at(s, stud_z0, stud_z1, 'stud')
            s += spacing
        for end in (3.5, length - 3.5):
            # A raised wall's corner is the list's 3-stud corner (below), so
            # the loose end stud is not drawn on top of it.
            if wall.get('raise_in') and (id(wall), 0.0 if end < length / 2.0 else length) in raised_corner_ends:
                continue
            if not blocked(end):
                at(end, stud_z0, stud_z1, 'stud')
        for op in ops:
            s0, s1 = op['s0'], op['s1']
            width = s1 - s0
            if width < 2.0:
                continue
            n_king, n_jack = _opening_ends(width)
            depth = _header_depth(width)
            # Underside of the header is the rough head. When the board
            # fits under the top plate, it sits on that head. A taller
            # opening pulls the header up tight under the plate.
            if stud_z1 - op['z1'] >= depth - 0.1:
                header_bot = op['z1']
                header_top = header_bot + depth
            else:
                header_top = stud_z1
                header_bot = header_top - depth
            if header_bot - stud_z0 < 2.0:
                continue
            for i in range(n_jack):
                at(s0 - 0.75 - 1.5 * i, stud_z0, header_bot, 'stud')
                at(s1 + 0.75 + 1.5 * i, stud_z0, header_bot, 'stud')
            for i in range(n_king):
                out = 1.5 * n_jack + 1.5 * i
                at(s0 - 0.75 - out, stud_z0, stud_z1, 'stud')
                at(s1 + 0.75 + out, stud_z0, stud_z1, 'stud')
            left = s0 - 1.5 * n_jack
            right = s1 + 1.5 * n_jack
            x0 = wall['x1'] + ux * left
            y0 = wall['y1'] + uy * left
            x1 = wall['x1'] + ux * right
            y1 = wall['y1'] + uy * right
            bx, by = nx * 1.5, ny * 1.5
            _prism(faces, [
                (x0 - bx, y0 - by), (x1 - bx, y1 - by),
                (x1 + bx, y1 + by), (x0 + bx, y0 + by),
            ], header_bot, header_top, 'header', story)
            if op['kind'] == 'window' and op['z0'] - 1.5 > stud_z0 + 0.4:
                sill_z = op['z0']
                x0 = wall['x1'] + ux * s0
                y0 = wall['y1'] + uy * s0
                x1 = wall['x1'] + ux * s1
                y1 = wall['y1'] + uy * s1
                _prism(faces, [
                    (x0 - bx, y0 - by), (x1 - bx, y1 - by),
                    (x1 + bx, y1 + by), (x0 + bx, y0 + by),
                ], sill_z - 1.5, sill_z, 'plate', story)
                cs = s0 + spacing
                while cs < s1 - 1.6:
                    at(cs, stud_z0, sill_z - 1.5, 'stud', 1.5)
                    cs += spacing
            if header_top < stud_z1 - 1.5:
                cs = s0 + spacing
                while cs < s1 - 1.6:
                    at(cs, header_top, stud_z1, 'stud', 1.5)
                    cs += spacing
    # 3-stud (or California) packing at corners where two walls meet at their ends.
    seen_corners = set()
    for wa, sa, wb, sb in _corner_meets(walls):
        key = tuple(sorted((id(wa), id(wb))))
        if key in seen_corners:
            continue
        seen_corners.add(key)
        _add_three_stud_corner(faces, wa, sa, wall_h, extra=True)
        _add_three_stud_corner(faces, wb, sb, wall_h, extra=False)
    _add_cap_laps(faces, walls, wall_h)
    # Wall-T: three studs on the host where another wall lands mid-span.
    for wall in walls:
        length, ux, uy, _nx, _ny = wall['seg']
        for end_s in (0.0, length):
            px = wall['x1'] + ux * end_s
            py = wall['y1'] + uy * end_s
            for host in walls:
                if host is wall or host['story'] != wall['story']:
                    continue
                hlen, hux, huy, hnx, hny = host['seg']
                s = _along(px, py, host['x1'], host['y1'], hux, huy)
                off = abs(_off(px, py, host['x1'], host['y1'], hnx, hny))
                if off > 6 or s < 4 or s > hlen - 4:
                    continue
                hz0 = host.get('z0', (host['story'] - 1) * wall_h) + 1.5
                hz1 = host.get('z0', (host['story'] - 1) * wall_h) + host.get('height', wall_h) - _top_plates_in()
                for ds in (-1.75, 0.0, 1.75):
                    _stick(faces, host['x1'] + hux * (s + ds),
                           host['y1'] + huy * (s + ds),
                           hux, huy, hnx, hny, hz0, hz1, 'stud', host['story'])
                # End stud of the intersecting wall, close to the host.
                end_s = 0.75 if end_s < 1.0 else wall['seg'][0] - 0.75
                _stick(faces, wall['x1'] + ux * end_s,
                       wall['y1'] + uy * end_s,
                       ux, uy, _nx, _ny, hz0, hz1, 'stud', wall['story'])


# ── roofs ─────────────────────────────────────────────────────────────────────

def _split_span(p, q, target=64.0):
    return max(1, int(math.ceil(math.dist(p, q) / target)))


def _grid_quad(face, target=64.0):
    """Break a quad into smaller quads so the cutaway can slice it."""
    v = face['v']
    if len(v) != 4:
        return [face]
    nu = _split_span(v[0], v[1], target)
    nv = _split_span(v[0], v[3], target)
    if nu == 1 and nv == 1:
        return [face]

    def mix(a, b, t):
        return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))

    def pt(u, t):
        return mix(mix(v[0], v[1], u), mix(v[3], v[2], u), t)

    out = []
    for i in range(nu):
        for j in range(nv):
            u0, u1 = i / nu, (i + 1) / nu
            t0, t1 = j / nv, (j + 1) / nv
            g = dict(face)
            g['v'] = [pt(u0, t0), pt(u1, t0), pt(u1, t1), pt(u0, t1)]
            out.append(g)
    return out


def _house_gable_dress(raw, bb, ht, frieze_h=3.5, proud=0.3):
    """House gable ends: siding to the peak in the wall plane, plus a frieze.

    The gable triangle used to sit on the wall centerline, which left the
    wall top as a bare ledge under it and read as pole-barn trim. Move it out
    to the wall face and run a frieze board under the rake. Render only; the
    takeoff never reads these faces. Pole barns do not call this.
    """
    if ht <= 0:
        return raw
    minx, miny, maxx, maxy = bb
    cx, cy = (minx + maxx) / 2.0, (miny + maxy) / 2.0
    # A boxed rake (sloped soffit faces present) closes FASCIA_H under the roof plane;
    # the frieze hangs under that soffit, not hidden inside the box (QB-A01).
    rake_box = any(f.get('m') == 'soffit' and len(f.get('v', ())) >= 3
                   and max(v[2] for v in f['v']) - min(v[2] for v in f['v']) > 0.5 for f in raw)
    drop = FASCIA_H if rake_box else 0.0
    extra = []
    for f in raw:
        if f.get('m') != 'gable' or len(f.get('v', ())) != 3:
            continue
        vs = [tuple(v) for v in f['v']]
        base = min(v[2] for v in vs)
        hit = None
        for axis, lo, hi in ((1, miny, maxy), (0, minx, maxx)):
            c = vs[0][axis]
            if all(abs(v[axis] - c) < 1e-6 for v in vs):
                if abs(c - lo) < 1e-6:
                    hit = (axis, -1.0)
                elif abs(c - hi) < 1e-6:
                    hit = (axis, 1.0)
        if hit is None:
            continue
        axis, sg = hit
        other = 1 - axis
        mid = cx if other == 0 else cy
        nv = []
        for v in vs:
            v = list(v)
            v[axis] += sg * ht
            if abs(v[2] - base) < 1e-6:
                v[other] += ht if v[other] > mid else -ht
            nv.append(tuple(v))
        f['v'] = nv
        for i in range(3):
            u, w = nv[i], nv[(i + 1) % 3]
            if abs(u[2] - base) < 1e-6 and abs(w[2] - base) < 1e-6:
                continue
            a = list(u); a[axis] += sg * proud
            b = list(w); b[axis] += sg * proud
            g = dict(f)
            g['m'] = 'fascia'
            g['v'] = [(a[0], a[1], a[2] - drop), (b[0], b[1], b[2] - drop),
                      (b[0], b[1], b[2] - drop - frieze_h), (a[0], a[1], a[2] - drop - frieze_h)]
            extra.append(g)
    return raw + extra


def _roof_faces(bb, h, pitch, style, eave, lift, ridge=None, rakes=(True, True)):
    minx, miny, maxx, maxy = bb
    W, D = max(maxx - minx, 1.0), max(maxy - miny, 1.0)
    e = max(0.0, float(eave))
    pitch = max(0.0, float(pitch))
    style = style if style in ROOF_STYLES else 'gable'
    if style == 'flat':
        raw = _roof_flat(minx, miny, maxx, maxy, h, lift)
    elif style == 'shed':
        raw = _roof_shed(minx, miny, maxx, maxy, W, D, h, pitch, e, lift)
    elif style == 'hip':
        raw = _roof_hip(minx, miny, maxx, maxy, W, D, h, pitch, e, lift)
    elif style == 'gambrel':
        raw = _roof_gambrel(minx, miny, maxx, maxy, W, D, h, pitch, e, lift,
                            along_y=(ridge != 'x'), rakes=rakes)
    elif style == 'mansard':
        raw = _roof_mansard(minx, miny, maxx, maxy, W, D, h, pitch, e, lift)
    elif style == 'aframe':
        raw = _roof_aframe(minx, miny, maxx, maxy, W, D, h, pitch, e, lift, ridge=ridge)
    else:
        raw = _roof_gable(minx, miny, maxx, maxy, W, D, h, pitch, e, lift)
    return raw


AFRAME_MIN_PITCH = 12.0      # in 12: an A-frame is at least 45 degrees
AFRAME_EAVE_Z = 6.0          # its eaves come down to 6 in over the floor
LOFT_MIN_PITCH = 8.0         # a loft tucks inside a gable at least this steep
LOFT_RAIL_H = 36.0           # guard on the open side of a loft (IRC R312.1.2)


def _roof_aframe(minx, miny, maxx, maxy, W, D, h, pitch, e, lift, ridge=None):
    """A-frame walk bug 5: a true A-frame. Two steep slopes (12 in 12 or steeper) run from
    the ridge down past the walls to 6 in over the floor; each end is one triangle (the
    gable over the plate plus a wing each side, down to the floor) and the long sides are
    closed under the eaves. The walls stand inside it; a loft tucks under the slopes."""
    faces = []
    p = max(float(pitch or 0.0), AFRAME_MIN_PITCH)
    r = _rake_overhang(e)
    ze = min(AFRAME_EAVE_Z, h)
    eo = max((h - ze) * 12.0 / p, 0.0)
    along_y = (ridge == 'y') if ridge in ('x', 'y') else framing_layout.ridge_along_y(W, D)

    def P(a, b, z):
        # (across, along, z) -> plan; across runs over the span, along the ridge
        return (a, b, z) if along_y else (b, a, z)
    if along_y:
        a0, a1, b0, b1 = minx, maxx, miny, maxy
    else:
        a0, a1, b0, b1 = miny, maxy, minx, maxx
    mid = (a0 + a1) / 2.0
    rz = h + (a1 - a0) / 2.0 * p / 12.0
    slope_l = [P(a0 - eo, b0 - r, ze), P(a0 - eo, b1 + r, ze), P(mid, b1 + r, rz), P(mid, b0 - r, rz)]
    slope_r = [P(a1 + eo, b0 - r, ze), P(mid, b0 - r, rz), P(mid, b1 + r, rz), P(a1 + eo, b1 + r, ze)]
    _add(faces, slope_l, 'roof', lift)
    _add(faces, slope_r, 'roof', lift)
    for b, flip in ((b0, False), (b1, True)):
        parts = ([P(a0, b, h), P(mid, b, rz), P(a1, b, h)],
                 [P(a0 - eo, b, 0.0), P(a0 - eo, b, ze), P(a0, b, h), P(a0, b, 0.0)],
                 [P(a1, b, 0.0), P(a1, b, h), P(a1 + eo, b, ze), P(a1 + eo, b, 0.0)])
        for i, vs in enumerate(parts):
            if flip:
                vs = vs[::-1]
            _add(faces, vs, 'gable', lift)
            if i:
                faces[-1]['aframe_wing'] = True
    for a, sg in ((a0 - eo, -1.0), (a1 + eo, 1.0)):
        # the low side under each eave, floor to eave, and the soffit back to the wall
        vs = [P(a, b0, 0.0), P(a, b1, 0.0), P(a, b1, ze), P(a, b0, ze)]
        _add(faces, vs if (sg < 0) == along_y else vs[::-1], 'gable', lift)
        faces[-1]['aframe_wing'] = True
        _add(faces, [P(a, b0 - r, ze - 5.5), P(a, b1 + r, ze - 5.5), P(a, b1 + r, ze),
                     P(a, b0 - r, ze)], 'fascia', lift)
    _ridge_cap(faces, 'y' if along_y else 'x', b0 - r, b1 + r, mid, rz, p, p, lift)
    for f in faces:
        if f.get('m') == 'roof':
            f['pitch'] = p
    return faces


GLASS_GABLE_CHOICES = (('none', 'None'), ('front', 'Front gable'), ('both', 'Both gables'))
GLASS_GABLE_MIN_RISE = 24.0      # a gable triangle at least 2 ft tall can be a window wall


def _entry_door_points(items):
    """Plan points (door middles) of the outside entry doors: a door with a porch / stoop /
    steps or an entry-style door (not an overhead door), on story 1."""
    out = []
    for d in items or ():
        if not isinstance(d, dict) or d.get('type') != 'door' or _item_story(d) != 1:
            continue
        style = str(d.get('door_style') or '').lower()
        if style == 'overhead':
            continue
        acc = str(d.get('access') or '').lower()
        if acc not in _ENTRY_ACCESS and style not in _ENTRY_STYLES:
            continue
        try:
            wdt = float(d.get('width_in', d.get('width', 36)) or 36)
            rot = math.radians(float(d.get('rotation', 0) or 0))
            out.append((float(d.get('x', 0)) + wdt / 2.0 * math.cos(rot),
                        float(d.get('y', 0)) + wdt / 2.0 * math.sin(rot)))
        except (TypeError, ValueError):
            continue
    return out


_BURIED_ROOF_MATS = ('roof', 'ridge', 'gable', 'glass', 'fascia', 'soffit')


def _roof_axis_of(f):
    """0 when a roof slope's ridge runs along x (its top edge is a line of constant y),
    1 when it runs along y, None when it is not a plain slope."""
    vs = f.get('v') or ()
    if len(vs) < 3:
        return None
    top = max(float(v[2]) for v in vs)
    hi = [v for v in vs if float(v[2]) >= top - 0.5]
    if len(hi) < 2:
        return None
    dx = max(float(v[0]) for v in hi) - min(float(v[0]) for v in hi)
    dy = max(float(v[1]) for v in hi) - min(float(v[1]) for v in hi)
    if dx > 12.0 and dy < 1.0:
        return 0
    if dy > 12.0 and dx < 1.0:
        return 1
    return None



_STEPPED_ROOF_MATS = ('roof', 'fascia', 'soffit', 'gable', 'ridge')


def _stepped_lower_roof_clips(items, wall_h, roof_pitch, eave_in):
    """Brick Saltbox walk (#27) bug 2: clip lines for a lower-story gable roof that
    runs under the story above and out past a flush shared exterior wall.

    A rooms-only stepped plan (Floor 2 over the front part of Floor 1, both sharing
    the front wall) got its lower roof over the whole Floor 1 footprint: its far
    eave, fascia and soffit poked out of the flush 2-story wall and its rafters ran
    through the upper story. When the upper-story wing sits inside a lower wing,
    spans it fully across one axis and is flush with it on exactly one side of the
    other axis, the lower roof only belongs on the uncovered projection: clip it at
    the upper wing's wall facing that projection. Returns
    [(lower_rect, axis, limit, keep_ge, lower_plate, upper_plate), ...]."""
    if any(d.get('type') == 'roof' for d in items or ()):
        return []
    pieces = _wing_roof_pieces(items, wall_h, roof_pitch, eave_in) or []
    def _rect(q):
        x, y = float(q.get('x', 0)), float(q.get('y', 0))
        return (x, y, x + float(q.get('w', 0)), y + float(q.get('h', 0)))
    lows = [q for q in pieces if int(q.get('_story', 1) or 1) == 1 and not q.get('_cross')]
    ups = [q for q in pieces if int(q.get('_story', 1) or 1) >= 2 and not q.get('_cross')]
    out = []
    tol = 2.0
    for lq in lows:
        L = _rect(lq)
        for uq in ups:
            U = _rect(uq)
            if float(uq.get('plate_in', 0)) <= float(lq.get('plate_in', 0)) + 12.0:
                continue
            if _rect_overlap_area(L, U) < 0.98 * max(1.0, (U[2] - U[0]) * (U[3] - U[1])):
                continue
            found = []
            for ax in (0, 1):
                pc = 1 - ax
                # upper wing spans the lower wing across the ridge-side axis
                if U[pc] > L[pc] + tol or U[pc + 2] < L[pc + 2] - tol:
                    continue
                lo_flush = abs(U[ax] - L[ax]) <= tol
                hi_flush = abs(U[ax + 2] - L[ax + 2]) <= tol
                if lo_flush and U[ax + 2] < L[ax + 2] - 24.0:
                    found.append((ax, U[ax + 2], True))
                elif hi_flush and U[ax] > L[ax] + 24.0:
                    found.append((ax, U[ax], False))
            # Only a lower roof whose slopes face the flush wall and the projection
            # (ridge parallel to the flush wall) becomes a clean lean-to; a lower
            # ridge running into the upper wall (Metal Wainscot Farmhouse) keeps
            # its roof.
            if len(found) == 1 and (('x' if found[0][0] == 0 else 'y')
                                    != str(lq.get('ridge') or 'x')):
                ax, limit, keep_ge = found[0]
                out.append((L, ax, float(limit), keep_ge, float(lq.get('plate_in', 0)),
                            float(uq.get('plate_in', 0))))
                break
    return out


def _clip_stepped_lower_roof(faces, items, wall_h, roof_pitch, eave_in, roof_style):
    """Apply _stepped_lower_roof_clips to the lower roof shell and its framing."""
    if str(roof_style or 'gable') != 'gable':
        return faces
    clips = _stepped_lower_roof_clips(items, wall_h, roof_pitch, eave_in)
    if not clips:
        return faces
    for L, ax, limit, keep_ge, lo_plate, up_plate in clips:
        z_lo = lo_plate - 16.0
        z_hi = up_plate - 6.0
        kept = []
        for f in faces:
            vs = f.get('v') if isinstance(f, dict) else None
            m = f.get('m') if vs else None
            if not vs or len(vs) < 3 or not (
                    (m in _STEPPED_ROOF_MATS and int(f.get('lift') or 0) == 2)
                    or m in ('roof_frame', 'hurricane')):
                kept.append(f)
                continue
            zs = [float(v[2]) for v in vs]
            if min(zs) < z_lo or max(zs) > z_hi:
                kept.append(f)
                continue
            pc = 1 - ax
            cs = [float(v[pc]) for v in vs]
            if min(cs) < L[pc] - 40.0 or max(cs) > L[pc + 2] + 40.0:
                kept.append(f)
                continue
            a_s = [float(v[ax]) for v in vs]
            # only this lower roof: stay within its own footprint + overhangs
            if min(a_s) < L[ax] - 40.0 or max(a_s) > L[ax + 2] + 40.0:
                kept.append(f)
                continue
            nv = _clip_poly_half([tuple(float(c) for c in v) for v in vs], ax, limit, keep_ge)
            if len(nv) < 3:
                continue
            if len(nv) != len(vs) or any(tuple(float(c) for c in a) != b for a, b in zip(vs, nv)):
                f = dict(f)
                f['v'] = nv
            kept.append(f)
        faces[:] = kept
    return faces


def _drop_buried_lower_roof(faces):
    """Victorian walk bug 2: a 2-story whose Story-2 bonus room over a front bay is an
    attic room keeps the 1st-floor roof piece (main roof over the bay, plus the cross
    gable). That lower main roof continues the upper roof's front slope down over the
    bay. Drop the
    ridge cap of a lower main roof when the roof of the floor above covers it in plan,
    has a parallel ridge and stands at or above it everywhere. The cross gable (ridge
    the other way) and a lower wing roof beside the upper floor stay."""
    roofs = [f for f in faces if isinstance(f, dict) and f.get('m') == 'roof' and f.get('v')]
    if len(roofs) < 2:
        return faces
    boxes = []
    eaves = []
    for lo in roofs:
        ax = _roof_axis_of(lo)
        if ax is None:
            continue
        ll = int(lo.get('lift') or 0)
        lx = [float(v[0]) for v in lo['v']]
        ly = [float(v[1]) for v in lo['v']]
        l_along = (max(lx) - min(lx)) if ax == 0 else (max(ly) - min(ly))
        l_top = max(float(v[2]) for v in lo['v'])
        lb = (min(lx), min(ly), max(lx), max(ly))
        for up in roofs:
            if up is lo or int(up.get('lift') or 0) <= ll or _roof_axis_of(up) != ax:
                continue
            ux = [float(v[0]) for v in up['v']]
            uy = [float(v[1]) for v in up['v']]
            u_along = (max(ux) - min(ux)) if ax == 0 else (max(uy) - min(uy))
            if l_along < 0.8 * u_along:
                continue
            if max(float(v[2]) for v in up['v']) <= l_top + 1.0:
                continue
            ub = (min(ux), min(uy), max(ux), max(uy))
            if _rect_overlap_area(ub, lb) < 0.6 * max(1.0, (lb[2] - lb[0]) * (lb[3] - lb[1])):
                continue
            up_pl = _attic_planes([up], ub, -1e9)
            lo_pl = _attic_planes([lo], lb, -1e9)
            if not up_pl or not lo_pl:
                continue
            ok = True
            for i in range(5):
                for j in range(5):
                    px = max(lb[0], ub[0]) + (min(lb[2], ub[2]) - max(lb[0], ub[0])) * i / 4.0
                    py = max(lb[1], ub[1]) + (min(lb[3], ub[3]) - max(lb[1], ub[1])) * j / 4.0
                    zu = _plane_z_at(up_pl, px, py)
                    zl = _plane_z_at(lo_pl, px, py)
                    if zu is not None and zl is not None and zu < zl - 1.0:
                        ok = False
            if ok:
                boxes.append((lb, ax, ll, l_top))
                # the upper slope's eave on the side where the lower slope runs on
                # past it: its fascia board lies on the lower slope (white stripe)
                pc = 1 - ax
                up_lo = min(float(v[pc]) for v in up['v'])
                up_hi = max(float(v[pc]) for v in up['v'])
                lo_lo = min(float(v[pc]) for v in lo['v'])
                lo_hi = max(float(v[pc]) for v in lo['v'])
                top_c = [float(v[pc]) for v in up['v']
                         if float(v[2]) >= max(float(q[2]) for q in up['v']) - 0.5]
                ridge_c = sum(top_c) / len(top_c)
                ub_al = (min(ux), max(ux)) if ax == 0 else (min(uy), max(uy))
                if ridge_c - up_lo > 1.0 and up_lo - lo_lo > 6.0:
                    eaves.append((ax, up_lo, int(up.get('lift') or 0), ub_al))
                if up_hi - ridge_c > 1.0 and lo_hi - up_hi > 6.0:
                    eaves.append((ax, up_hi, int(up.get('lift') or 0), ub_al))
                break
    if not boxes:
        return faces
    keep = []
    for f in faces:
        vs = f.get('v') if isinstance(f, dict) else None
        gone = False
        if vs and f.get('m') == 'ridge':
            fl = int(f.get('lift') or 0)
            for (bx0, by0, bx1, by1), ax, bl, l_top in boxes:
                if fl != bl:
                    continue
                if not all(bx0 - 2.0 <= float(p[0]) <= bx1 + 2.0
                           and by0 - 2.0 <= float(p[1]) <= by1 + 2.0 for p in vs):
                    continue
                if min(float(p[2]) for p in vs) < l_top - 12.0:
                    continue                    # not this roof's ridge cap
                along = [float(p[ax]) for p in vs]
                full = (bx1 - bx0) if ax == 0 else (by1 - by0)
                if max(along) - min(along) < 0.8 * full:
                    continue                    # a cross gable ridge runs the other way
                gone = True
                break
        if not gone and vs and f.get('m') == 'fascia' and eaves:
            fl = int(f.get('lift') or 0)
            for ax, ec, ul, (a0, a1) in eaves:
                if fl != ul:
                    continue
                pc = 1 - ax
                if not all(abs(float(p[pc]) - ec) <= 2.5 for p in vs):
                    continue                    # not on that eave line
                along = [float(p[ax]) for p in vs]
                if min(along) < a0 - 2.0 or max(along) > a1 + 2.0:
                    continue
                gone = True
                break
        if not gone:
            keep.append(f)
    faces[:] = keep
    return faces


def _plane_z_at(planes, x, y):
    """Roof surface height at (x, y) from _attic_planes planes (lowest plane covering
    the point), or None."""
    best = None
    for pl in planes:
        try:
            ox, oy, oz, nx, ny, nz = pl[:6]
            if abs(nz) < 1e-9:
                continue
            z = oz - (nx * (x - ox) + ny * (y - oy)) / nz
        except (TypeError, ValueError, IndexError):
            continue
        best = z if best is None else min(best, z)
    return best


def _hip_with_ridged_bays(raw, items, rects, wall_h, roof_pitch, eave_in, plate_z,
                         n_stories):
    """Mediterranean walk bug 2: on a Hip roof a small room with its own Ridge that sticks
    out past the end of its wing got a small hip. Build the hip without that bay and give
    the bay its own gable (ridge as set on the room), the way Gable does."""
    try:
        wp = _wing_roof_pieces(items, wall_h, roof_pitch, eave_in) or []
    except Exception:
        _crash_log.note_swallowed('viewer3d._hip_with_ridged_bays')
        return raw
    bays = [q for q in wp if q.get('_bay')]
    if not bays:
        return raw
    wings = [q for q in wp if not q.get('_bay') and int(q.get('_story', 1) or 1) == 1]
    keep = []
    for r in rects:
        rr = (r[0], r[1], r[2], r[3])
        area = max(1.0, (r[2] - r[0]) * (r[3] - r[1]))
        if any(_rect_overlap_area(rr, (b['x'], b['y'], b['x'] + b['w'], b['y'] + b['h']))
               >= 0.9 * area for b in bays):
            continue
        keep.append(r)
    if not keep or not wings:
        return raw
    wrects = [(float(q['x']), float(q['y']), float(q['x']) + float(q['w']),
               float(q['y']) + float(q['h']), float(q.get('pitch') or roof_pitch or 4))
              for q in wings]
    hip = _hip_roof_faces(wrects, plate_z, eave_in, n_stories + 1)
    if not any(f.get('m') == 'roof' for f in hip):
        return raw
    gb = _elev_roof_faces(bays, wall_h, roof_pitch, eave_in, n_stories)
    return list(hip) + list(gb)


def _bay_outer_gables(items):
    """Outer gable-end lines (axis, coordinate, span) of ridged projecting bays."""
    out = []
    try:
        rooms = _roofed_rooms(items)
        wings = _wing_rects([r for _d, r in rooms]) or []
        proj = _ridged_projections(wings, rooms)
    except Exception:
        _crash_log.note_swallowed('viewer3d._bay_outer_gables')
        return out
    for lst in proj.values():
        for bay, rd, _p, side, _base in lst:
            if rd == 'y' and side[0] == 'y':
                out.append((1, bay[3] if side == 'y1' else bay[1], bay[0], bay[2]))
            elif rd == 'x' and side[0] == 'x':
                out.append((0, bay[2] if side == 'x1' else bay[0], bay[1], bay[3]))
    # Also check separate ridged bays kept by _wing_rects
    for wi, r in enumerate(wings):
        ov = _wing_ridge_override(r, rooms)
        if not ov:
            continue
        x0, y0, x1, y1 = r
        for er in wings[:wi]:
            ea = _wing_ridge_override(er, rooms) or _wing_axis(er, [])
            if ov != ea:
                continue
            ex0, ey0, ex1, ey1 = er
            if ov == 'y' and x0 >= ex0 - 1.5 and x1 <= ex1 + 1.5 and (x1 - x0) <= (ex1 - ex0) - 12.0:
                if abs(y0 - ey1) <= 1.5:
                    out.append((1, y1, x0, x1))
                    break
                if abs(y1 - ey0) <= 1.5:
                    out.append((1, y0, x0, x1))
                    break
            elif ov == 'x' and y0 >= ey0 - 1.5 and y1 <= ey1 + 1.5 and (y1 - y0) <= (ey1 - ey0) - 12.0:
                if abs(x0 - ex1) <= 1.5:
                    out.append((0, x1, y0, y1))
                    break
                if abs(x1 - ex0) <= 1.5:
                    out.append((0, x0, y0, y1))
                    break
    return out


def _glass_gable_ends(raw, items, which, bb=None):
    """A-frame walk bug 8: a window wall (glass gable end). The gable triangles over the
    plate on the front end (the end nearest the front entry), or on both ends, become
    glass with mullions and a transom bar on the plate line. Siding wings stay siding."""
    if which not in ('front', 'both'):
        return raw
    tris = []
    for f in raw:
        vs = f.get('v') or ()
        if f.get('m') != 'gable' or len(vs) != 3 or f.get('aframe_wing'):
            continue
        xs = [float(v[0]) for v in vs]
        ys = [float(v[1]) for v in vs]
        if max(xs) - min(xs) < 0.5:
            axis, at = 0, xs[0]
        elif max(ys) - min(ys) < 0.5:
            axis, at = 1, ys[0]
        else:
            continue
        tris.append((f, axis, at))
    # Tudor walk bug 3: a low-slope wing's few-inch gable (the garage at 1/12) is no
    # window wall; it was picked as the front gable and the glass showed nowhere.
    # Mediterranean walk bug 2: a small 6 ft front bay's own gable rises only ~1 ft at
    # 6/12; its outer gable end may still be the front window wall (rise >= 9 in).
    bay_lines = _bay_outer_gables(items or ())

    def _is_bay_end(t):
        _f, axis, at = t
        vs = _f['v']
        oi = 1 - axis
        lo = min(float(v[oi]) for v in vs)
        hi = max(float(v[oi]) for v in vs)
        return any(a == axis and abs(c - at) <= 8.0 and lo >= b0 - 8.0 and hi <= b1 + 8.0
                   for a, c, b0, b1 in bay_lines)

    def _rise(t):
        return max(float(v[2]) for v in t[0]['v']) - min(float(v[2]) for v in t[0]['v'])
    tris = [t for t in tris if _rise(t) >= GLASS_GABLE_MIN_RISE
            or (_rise(t) >= 9.0 and _is_bay_end(t))]
    if not tris:
        return raw
    if bb is None:
        pts = [v for f in raw for v in f.get('v', ())]
        bb = (min(p[0] for p in pts), min(p[1] for p in pts),
              max(p[0] for p in pts), max(p[1] for p in pts))
    cx, cy = (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0
    pick = tris
    if which == 'front':
        az = front_azimuth(items or ())
        fv = (-math.sin(az), -math.cos(az))          # 0: top edge (-y), pi/2: left (-x)
        def score(t):
            _f, axis, at = t
            out = (1.0 if at > (cx if axis == 0 else cy) else -1.0)
            n = (out, 0.0) if axis == 0 else (0.0, out)
            return n[0] * fv[0] + n[1] * fv[1]
        best = max(score(t) for t in tris)
        if best < 0.5:
            # Tudor walk bug 3: the front is a long eave wall: the gable end nearest the
            # front entry door (a side entry), else the end with the lower plan coordinate.
            ent = _entry_door_points(items or ())
            if ent:
                best_t = min(tris, key=lambda t: (
                    min(abs(t[2] - (e[0] if t[1] == 0 else e[1])) for e in ent), t[1], t[2]))
            else:
                best_t = min(tris, key=lambda t: (t[1], t[2]))
            pick = [t for t in tris if t[1] == best_t[1] and abs(t[2] - best_t[2]) < 1.0]
        else:
            pick = [t for t in tris if score(t) > best - 1e-6]
            if len(pick) > 1 and any(_is_bay_end(t) for t in pick):
                # Mediterranean walk bug 2: several gables face the front; the front
                # bay's own gable (the one toward the street) is the front gable.
                pick = [t for t in pick if _is_bay_end(t)]
    else:
        # Tudor walk: Both gables are the ends of the main roof, not a smaller cross gable.
        rise = lambda t: (max(float(v[2]) for v in t[0]['v'])
                          - min(float(v[2]) for v in t[0]['v']))
        top = max(rise(t) for t in tris)
        pick = [t for t in tris if rise(t) >= 0.75 * top]
    extra = []
    for f, axis, at in pick:
        f['m'] = 'glass'
        f['glass_gable'] = True
        vs = [tuple(map(float, v)) for v in f['v']]
        base = min(v[2] for v in vs)
        top = max(vs, key=lambda v: v[2])
        lo = [v for v in vs if v[2] < base + 0.5]
        if len(lo) != 2:
            continue
        other = 1 - axis
        c = cx if axis == 0 else cy
        out = 1.0 if at > c else -1.0
        u0, u1 = sorted((lo[0][other], lo[1][other]))
        um, zt = top[other], top[2]

        def roof_z(u):
            if u <= um:
                return base + (zt - base) * (u - u0) / max(um - u0, 1e-6)
            return base + (zt - base) * (u1 - u) / max(u1 - um, 1e-6)

        def bar(ua, ub, za, zb):
            o0, o1 = at, at + out * 1.5
            q = []
            for (uu, zz) in ((ua, za), (ub, za), (ub, zb), (ua, zb)):
                q.append((o1, uu, zz) if axis == 0 else (uu, o1, zz))
            _add(extra, q if out > 0 else q[::-1], 'trim', f.get('lift', 1))
        bar(u0, u1, base - 1.5, base + 2.0)                     # transom on the plate line
        span = u1 - u0
        n = max(1, int(span // 36.0))
        for i in range(1, n):
            u = u0 + span * i / n
            zt_u = roof_z(u)
            if zt_u - base > 6.0:
                bar(u - 1.0, u + 1.0, base, zt_u - 1.0)           # mullions every ~3 ft
    return raw + extra


def _is_loft_room(d):
    """An upper-story room named or kinded Loft (a sleeping / bonus loft)."""
    if not isinstance(d, dict) or d.get('type') != 'room' or _item_story(d) < 2:
        return False
    kind = str(d.get('kind') or '').strip().lower()
    return kind == 'loft' or 'loft' in str(d.get('label') or '').lower()


def _mark_lofts(items, roof_style, roof_pitch):
    """A-frame walk bug 5: a loft under an A-frame, or under a gable 8 in 12 or steeper,
    is a floor tucked inside the roof (its deck, an edge band and a guard rail on the open
    side), not a box with walls and a roof of its own. A loft under a low roof keeps its
    walls as before. Returns the loft dicts."""
    style = str(roof_style or 'gable')
    try:
        p = float(roof_pitch or 0.0)
    except (TypeError, ValueError):
        p = 0.0
    if not (style == 'aframe' or (style in ('gable', 'gambrel') and p >= LOFT_MIN_PITCH)):
        return []
    out = []
    for d in items or ():
        if _is_loft_room(d) and not any(o.get('type') == 'roof' for o in items):
            d['_loft'] = True
            out.append(d)
    return out


def _loft_edges(faces, lofts, items, wall_h):
    """Edge band and guard rail along every side of a tucked loft that is open to the
    floor below (not on an outside wall of the floor below)."""
    below = [r for d, r in _roofed_rooms(items) if _item_story(d) == 1]
    if not below:
        return
    bx0, by0 = min(r[0] for r in below), min(r[1] for r in below)
    bx1, by1 = max(r[2] for r in below), max(r[3] for r in below)
    for d in lofts:
        try:
            x, y, w, l = float(d['x']), float(d['y']), float(d['w']), float(d['h'])
        except (KeyError, TypeError, ValueError):
            continue
        z = _item_z0(d, wall_h)
        st = max(2, _item_story(d))
        x1, y1 = x + w, y + l
        edges = ((x, y, x1, y, (0.0, -1.0), abs(y - by0) < 8.0),
                 (x1, y, x1, y1, (1.0, 0.0), abs(x1 - bx1) < 8.0),
                 (x1, y1, x, y1, (0.0, 1.0), abs(y1 - by1) < 8.0),
                 (x, y1, x, y, (-1.0, 0.0), abs(x - bx0) < 8.0))
        for ax, ay, bx, by, (nx, ny), on_wall in edges:
            if on_wall:
                continue
            _add(faces, [(ax, ay, z - 11.25), (bx, by, z - 11.25), (bx, by, z), (ax, ay, z)],
                 'trim', st)
            n0 = len(faces)
            ln = math.hypot(bx - ax, by - ay)
            if ln < 6.0:
                continue
            ux, uy = (bx - ax) / ln, (by - ay) / ln
            ix, iy = -nx * 2.0, -ny * 2.0                       # 2 in in from the edge
            for z0, z1 in ((z + LOFT_RAIL_H - 3.5, z + LOFT_RAIL_H), (z + 3.0, z + 4.5)):
                p0 = (ax + ix, ay + iy)
                p1 = (bx + ix, by + iy)
                q = [(p0[0] - nx * 0.75, p0[1] - ny * 0.75), (p1[0] - nx * 0.75, p1[1] - ny * 0.75),
                     (p1[0] + nx * 0.75, p1[1] + ny * 0.75), (p0[0] + nx * 0.75, p0[1] + ny * 0.75)]
                _prism(faces, q, z0, z1, 'rail', st)
            k = max(2, int(ln // 4.0))
            for i in range(k + 1):
                t = ln * i / k
                px, py = ax + ux * t + ix, ay + uy * t + iy
                big = i in (0, k)
                hw = 1.75 if big else 0.75
                _prism(faces, [(px - hw, py - hw), (px + hw, py - hw), (px + hw, py + hw),
                               (px - hw, py + hw)], z, z + LOFT_RAIL_H - (0 if big else 3.5),
                       'rail', st)
            _mark_part(faces, n0, 'loft_rail')


ATTIC_ROOF_DEPTH = 8.0       # rafter + sheathing under the shingles, square to the slope
_ATTIC_NOCLIP = ('roof', 'ridge', 'gable', 'fascia', 'soffit', 'roof_frame', 'hurricane')


def _inside_rect(r, b, tol=6.0):
    return (r[0] >= b[0] - tol and r[1] >= b[1] - tol
            and r[2] <= b[2] + tol and r[3] <= b[3] + tol)


def _mark_attic_rooms(items, roof_style, roof_pitch, wall_h):
    """Tudor walk bug 1 (A-frame B5 carry-over): a room whose floor sits on the 1st-floor
    plate inside a gable 8 in 12 or steeper (an A-frame, or a house wing whose own Roof
    pitch is 12/12) is a room in the attic whatever its name (Bedroom, Bonus, blank): no
    roof of its own and its walls / ceiling stop under the slopes (_clip_attic_rooms),
    not a box through the roof with a low lid. A Loft keeps its open deck and rail
    (_mark_lofts). A true 2nd floor (one that covers the floor below, the Colonial) and
    an upper room with its own Roof pitch keep their walls and their own roof.
    Returns the attic room dicts."""
    style = str(roof_style or 'gable')
    if style not in ('gable', 'aframe') or any(d.get('type') == 'roof' for d in items or ()):
        return []
    roofed = _roofed_rooms(items)
    base = [(d, r) for d, r in roofed
            if _item_story(d) == 1 and not _room_is_garage(d) and _item_z0(d, wall_h) < 1.0]
    if not base:
        return []
    plate = _weighted_height(base, wall_h)
    wings = _wing_rects([r for _d, r in base]) or [r for _d, r in base]
    base_area = sum((r[2] - r[0]) * (r[3] - r[1]) for r in wings)
    cands = []
    for d, r in roofed:
        if _room_is_garage(d) or d.get('_loft') or _num_or_none(d.get('roof_pitch')):
            continue
        z0 = _item_z0(d, wall_h)
        if z0 < plate - 6.0 or not any(_inside_rect(r, b) for b in wings):
            continue
        cands.append((d, r))
    if not cands:
        return []
    over = sum(_rect_overlap_area(r, b) for _d, r in cands for b in wings)
    if over >= 0.9 * base_area:
        return []                      # a 2nd floor over the whole house: roof on top of it
    # Monitor Barn walk (#38): upper rooms that carry Story-2 windows on their walls
    # (e.g. clerestory windows on a center monitor loft) are a true 2nd story, not attic
    # rooms tucked beneath a Story-1 roof slope.
    for _wd in items or ():
        if _wd.get('type') != 'window':
            continue
        if _item_story(_wd) < 2 and _item_z0(_wd, wall_h) < plate - 6.0:
            continue
        try:
            _mx = (float(_wd.get('x1', 0)) + float(_wd.get('x2', 0))) / 2.0
            _my = (float(_wd.get('y1', 0)) + float(_wd.get('y2', 0))) / 2.0
        except (TypeError, ValueError):
            continue
        for _cd, _cr in cands:
            if (((abs(_mx - _cr[0]) <= 6.0 or abs(_mx - _cr[2]) <= 6.0)
                 and _cr[1] - 6.0 <= _my <= _cr[3] + 6.0)
                or ((abs(_my - _cr[1]) <= 6.0 or abs(_my - _cr[3]) <= 6.0)
                    and _cr[0] - 6.0 <= _mx <= _cr[2] + 6.0)):
                return []
    for d, _r in cands:
        d['_attic'] = True
    pieces = _wing_roof_pieces(items, wall_h, roof_pitch, 0.0)
    out = []
    for d, r in cands:
        p = None
        if pieces:
            for q in pieces:
                if int(q.get('_story', 1) or 1) != 1:
                    continue
                qr = (float(q['x']), float(q['y']), float(q['x']) + float(q['w']),
                      float(q['y']) + float(q['h']))
                if _inside_rect(r, qr):
                    p = float(q.get('pitch') or 0.0)
                    break
        else:
            p = _num_or_none(roof_pitch) or 0.0   # one gable over the plan on the 1st floor
        if p is not None and style == 'aframe':
            p = max(p, AFRAME_MIN_PITCH)
        if p is None or p < LOFT_MIN_PITCH:
            d.pop('_attic', None)
            continue
        if _is_loft_room(d):
            d.pop('_attic', None)      # a Loft under a steep room pitch: open deck and rail
            d['_loft'] = True
            continue
        out.append(d)
    return out


def _attic_planes(faces, rect, z0):
    """Roof planes (origin, unit normal up) over a plan rectangle, above a floor."""
    out = []
    seen = set()
    for f in faces:
        if f.get('m') != 'roof':
            continue
        vs = f.get('v') or ()
        if len(vs) < 3:
            continue
        xs = [float(p[0]) for p in vs]
        ys = [float(p[1]) for p in vs]
        if max(float(p[2]) for p in vs) < z0:
            continue
        if _rect_overlap_area(rect, (min(xs), min(ys), max(xs), max(ys))) < 1.0:
            continue
        o = [float(c) for c in vs[0]]
        nrm = None
        for i in range(1, len(vs) - 1):
            b = [float(vs[i][k]) - o[k] for k in range(3)]
            c = [float(vs[i + 1][k]) - o[k] for k in range(3)]
            cr = (b[1] * c[2] - b[2] * c[1], b[2] * c[0] - b[0] * c[2], b[0] * c[1] - b[1] * c[0])
            ln = math.sqrt(cr[0] ** 2 + cr[1] ** 2 + cr[2] ** 2)
            if ln > 1e-4:
                nrm = [cr[0] / ln, cr[1] / ln, cr[2] / ln]
                break
        if nrm is None:
            continue
        if nrm[2] < 0.0:
            nrm = [-nrm[0], -nrm[1], -nrm[2]]
        if nrm[2] < 0.15 or nrm[2] > 0.995:
            continue                   # a wall-like edge, or a flat piece
        key = (round(nrm[0], 2), round(nrm[1], 2),
               round(nrm[0] * o[0] + nrm[1] * o[1] + nrm[2] * o[2], 0))
        if key in seen:
            continue
        seen.add(key)
        out.append((o[0], o[1], o[2], nrm[0], nrm[1], nrm[2]))
    return out


def _clip_under_planes(vs, planes, depth=ATTIC_ROOF_DEPTH):
    """Sutherland-Hodgman: the part of a polygon under every roof plane (less the roof's
    own depth). A gable's two slopes bound a convex space, so the cut is exact."""
    poly = [tuple(map(float, p)) for p in vs]
    for ox, oy, oz, nx, ny, nz in planes:
        drop = depth / nz

        def g(p):
            return oz - (nx * (p[0] - ox) + ny * (p[1] - oy)) / nz - drop - p[2]
        new = []
        n = len(poly)
        for i in range(n):
            a, b = poly[i], poly[(i + 1) % n]
            ga, gb = g(a), g(b)
            if ga >= 0.0:
                new.append(a)
            if (ga >= 0.0) != (gb >= 0.0):
                t = ga / (ga - gb)
                new.append(tuple(a[k] + (b[k] - a[k]) * t for k in range(3)))
        poly = new
        if len(poly) < 3:
            return []
    return poly


def _clip_attic_rooms(faces, items, pad=8.0):
    """Tudor walk bug 1: walls, trim and ceiling of a room in the attic stop under the
    roof slopes (knee walls and a flat ceiling where there is headroom). Nothing of it
    stands through the roof. Returns the number of faces cut or dropped."""
    attics = [d for d in items or () if d.get('_attic')]
    if not attics:
        return 0
    n_cut = 0
    for d in attics:
        try:
            x, y, w, l = float(d['x']), float(d['y']), float(d['w']), float(d['h'])
        except (KeyError, TypeError, ValueError):
            continue
        z0 = float(d.get('_attic_z0') or 0.0)
        rect = (x, y, x + w, y + l)
        planes = _attic_planes(faces, rect, z0)
        if not planes:
            continue
        x0, y0, x1, y1 = x - pad, y - pad, x + w + pad, y + l + pad
        keep = []
        for f in faces:
            vs = f.get('v') if isinstance(f, dict) else None
            if (not vs or len(vs) < 3 or f.get('m') in _ATTIC_NOCLIP
                    or f.get('glass_gable')          # Victorian walk bug 1: a glass gable end is roof shell
                    or max(float(p[2]) for p in vs) <= z0 + 0.5
                    or not all(x0 <= float(p[0]) <= x1 and y0 <= float(p[1]) <= y1 for p in vs)):
                keep.append(f)
                continue
            cut = _clip_under_planes(vs, planes)
            if len(cut) == len(vs) and all(abs(float(a[k]) - b[k]) < 1e-6
                                           for a, b in zip(vs, cut) for k in range(3)):
                keep.append(f)
                continue
            n_cut += 1
            if len(cut) < 3:
                continue
            probe = []
            _add(probe, cut, 'x')
            if not probe:
                continue
            f['v'] = probe[0]['v']
            f['attic_cut'] = True
            keep.append(f)
        faces[:] = keep
    return n_cut


def _eave_kit(faces, minx, miny, maxx, maxy, e, ze, h, lift, along_y):
    """Fascia and a flat soffit on the two eaves."""
    if e < 1:
        return
    if along_y:
        for x, sign in ((minx - e, 1), (maxx + e, -1)):
            _add(faces, [(x, miny, ze - 8), (x, maxy, ze - 8),
                         (x, maxy, ze), (x, miny, ze)], 'fascia', lift)
        _add(faces, [(minx, miny, ze), (minx - e, miny, ze),
                     (minx - e, maxy, ze), (minx, maxy, ze)], 'soffit', lift)
        _add(faces, [(maxx + e, miny, ze), (maxx, miny, ze),
                     (maxx, maxy, ze), (maxx + e, maxy, ze)], 'soffit', lift)
    else:
        for y in (miny - e, maxy + e):
            _add(faces, [(minx, y, ze - 8), (maxx, y, ze - 8),
                         (maxx, y, ze), (minx, y, ze)], 'fascia', lift)
        _add(faces, [(minx, miny, ze), (maxx, miny, ze),
                     (maxx, miny - e, ze), (minx, miny - e, ze)], 'soffit', lift)
        _add(faces, [(minx, maxy + e, ze), (maxx, maxy + e, ze),
                     (maxx, maxy, ze), (minx, maxy, ze)], 'soffit', lift)




def _clamp_wainscot_height_in(height_in, wall_h=None):
    """Wainscot height is 3-6 ft (owner t792u)."""
    try:
        h = float(height_in)
    except (TypeError, ValueError):
        h = 36.0
    h = max(36.0, min(72.0, h))
    if wall_h:
        h = min(h, max(36.0, float(wall_h) - 6.0))
    return h


def _wall_ext_sign(wall, cx, cy):
    _length, ux, uy, nx, ny = wall['seg']
    ed = wall.get('ext_dir')
    if ed is not None:
        return 1.0 if (nx * ed[0] + ny * ed[1]) >= 0 else -1.0
    mx = (wall['x1'] + wall['x2']) / 2.0
    my = (wall['y1'] + wall['y2']) / 2.0
    return -1.0 if (nx * (cx - mx) + ny * (cy - my)) > 0 else 1.0


def _wall_xy(wall, s, n_off):
    _length, ux, uy, nx, ny = wall['seg']
    return (wall['x1'] + ux * s + nx * n_off, wall['y1'] + uy * s + ny * n_off)


def _wall_strip(faces, wall, s0, s1, n0, n1, z0, z1, material='fascia'):
    """A rectangular metal-trim prism along a wall in s / n / z."""
    if s1 - s0 < 0.3 or abs(z1 - z0) < 0.12:
        return
    a = _wall_xy(wall, s0, n0)
    b = _wall_xy(wall, s1, n0)
    c = _wall_xy(wall, s1, n1)
    d = _wall_xy(wall, s0, n1)
    _prism(faces, [a, b, c, d], min(z0, z1), max(z0, z1), material, 1)


def _grade_door_gaps(wall):
    gaps = []
    for op in wall.get('ops') or []:
        if op.get('kind') in ('door', 'cased_opening') and float(op.get('z0', 0)) < 6.0:
            gaps.append((float(op['s0']), float(op['s1'])))
    gaps.sort()
    return gaps


def _z_cross_gaps(wall, z):
    gaps = []
    for op in wall.get('ops') or []:
        if float(op['z0']) < z + 0.4 and float(op['z1']) > z - 0.4:
            gaps.append((float(op['s0']), float(op['s1'])))
    gaps.sort()
    return gaps


def _segments_minus(length, gaps, pad=0.0):
    cuts = []
    for a, b in gaps:
        a, b = max(0.0, a - pad), min(length, b + pad)
        if b > a + 0.3:
            cuts.append((a, b))
    segs, cursor = [], 0.0
    for a, b in cuts:
        if a > cursor + 0.4:
            segs.append((cursor, a))
        cursor = max(cursor, b)
    if length - cursor > 0.4:
        segs.append((cursor, length))
    return segs


def _add_pole_j_mold(faces, walls, bb, color=None):
    """1 in reveal J-channel around every door and window on metal walls.

    The visible face is 1 in wide (owner t792u). Windows get all four sides;
    doors get the two jambs and the head (no threshold, so the door can swing
    and rat guard can stop cleanly at the jamb).
    """
    cx, cy = (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0
    start = len(faces)
    face, proud = 1.0, 0.28
    for wall in walls:
        if not wall.get('ext'):
            continue
        ext = _wall_ext_sign(wall, cx, cy)
        half = float(wall.get('t') or 4.0) / 2.0
        out = ext * half
        n_face = out + ext * proud
        n_back = out - ext * 0.08
        for op in wall.get('ops') or []:
            s0, s1 = float(op['s0']), float(op['s1'])
            oz0, oz1 = float(op['z0']), float(op['z1'])
            if s1 - s0 < 2.0 or oz1 - oz0 < 2.0:
                continue
            for s_edge, sign in ((s0, -1.0), (s1, 1.0)):
                sa, sb = sorted((s_edge, s_edge + sign * face))
                _wall_strip(faces, wall, sa, sb, n_back, n_face, oz0, oz1)
            _wall_strip(faces, wall, s0, s1, n_back, n_face, oz1, oz1 + face)
            if op.get('kind') == 'window':
                _wall_strip(faces, wall, s0, s1, n_back, n_face, oz0 - face, oz0)
    _mark_part(faces, start, 'j_mold')
    if color:
        for f in faces[start:]:
            f['rgb'] = color


def _add_pole_rat_guard(faces, walls, bb, color=None):
    """Metal rat guard / base angle at the bottom of every wall sheet.

    1.5 in vertical leg, 1 in outward flat, 0.5 in drip kick (typical
    post-frame base trim). Trim color. Stops at grade-level door openings.
    """
    cx, cy = (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0
    start = len(faces)
    vert, flat, drip = 1.5, 1.0, 0.5
    for wall in walls:
        if not wall.get('ext'):
            continue
        ext = _wall_ext_sign(wall, cx, cy)
        half = float(wall.get('t') or 4.0) / 2.0
        out = ext * half
        n0 = out + ext * 0.06
        n1 = out + ext * (0.06 + flat)
        length = float(wall['seg'][0])
        for sa, sb in _segments_minus(length, _grade_door_gaps(wall)):
            _wall_strip(faces, wall, sa, sb, n0, n0 + ext * 0.14, 0.0, vert)
            _wall_strip(faces, wall, sa, sb, n0, n1, 0.0, 0.18)
            _wall_strip(faces, wall, sa, sb, n1 - ext * 0.14, n1, -drip, 0.18)
    _mark_part(faces, start, 'rat_guard')
    if color:
        for f in faces[start:]:
            f['rgb'] = color


def _add_pole_wainscot_trim(faces, walls, bb, height_in, color=None):
    """Z / transition trim at the top of the wainscot color break."""
    cx, cy = (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0
    start = len(faces)
    h = float(height_in)
    lower, upper, face = 1.25, 1.0, 0.85
    for wall in walls:
        if not wall.get('ext'):
            continue
        ext = _wall_ext_sign(wall, cx, cy)
        half = float(wall.get('t') or 4.0) / 2.0
        out = ext * half
        n_up = out + ext * 0.08
        n_face = out + ext * face
        length = float(wall['seg'][0])
        # Hold back a bit so the continuous corner trim covers the ends.
        for sa, sb in _segments_minus(length, _z_cross_gaps(wall, h), pad=0.0):
            sa, sb = sa + 0.5, sb - 0.5
            if sb - sa < 1.0:
                continue
            # Ledge / vertical face at the break, lower flange over the
            # wainscot, upper flange tucked under the upper panels.
            _wall_strip(faces, wall, sa, sb, n_up, n_face, h - 0.12, h + 0.18)
            _wall_strip(faces, wall, sa, sb, n_face - ext * 0.14, n_face,
                        h - lower, h + 0.12)
            _wall_strip(faces, wall, sa, sb, n_up, n_up + ext * 0.14, h, h + upper)
    _mark_part(faces, start, 'wainscot_trim')
    if color:
        for f in faces[start:]:
            f['rgb'] = color


def _add_metal_ridge_cap(faces, bb, plate_z, pitch, eave_in, color=None):
    """Bent metal ridge cap for a pole-barn Mac-D roof (owner t791u).

    A ribbed-trim piece straddles the ridge, ~11 in down each slope, sits
    proud of the panels with a visible edge (shadow line), and is closed
    at both gable ends. Colour matches the roof by default.
    """
    minx, miny, maxx, maxy = bb
    e = max(0.0, float(eave_in or 0.0))
    rake = _rake_overhang(e)
    pitch = max(1.0, float(pitch or 4))
    midx = (minx + maxx) / 2.0
    rise = ((maxx - minx) / 2.0) * (pitch / 12.0)
    peak = float(plate_z) + rise
    hyp = math.hypot(12.0, pitch)
    cos_t, sin_t = 12.0 / hyp, pitch / hyp
    cover, proud, thick = 11.0, 1.35, 0.55
    y0, y1 = miny - rake, maxy + rake
    start = len(faces)

    def pt(side, s, n, y):
        # side -1 west / +1 east; s along the slope from the ridge; n along the outward normal
        sx, sz = side * cos_t, -sin_t
        nx, nz = side * sin_t, cos_t
        return (midx + sx * s + nx * n, y, peak + sz * s + nz * n)

    for side in (-1.0, 1.0):
        _add(faces, [pt(side, 0.0, proud + thick, y0),
                     pt(side, cover, proud + thick, y0),
                     pt(side, cover, proud + thick, y1),
                     pt(side, 0.0, proud + thick, y1)], 'ridge', 1)
        # Drop face at the downslope edge: casts the shadow line along the cap.
        _add(faces, [pt(side, cover, proud + thick, y0),
                     pt(side, cover, 0.12, y0),
                     pt(side, cover, 0.12, y1),
                     pt(side, cover, proud + thick, y1)], 'ridge', 1)
    for y, flip in ((y0, True), (y1, False)):
        poly = [pt(-1.0, cover, 0.12, y),
                pt(-1.0, cover, proud + thick, y),
                pt(-1.0, 0.0, proud + thick, y),
                pt(1.0, 0.0, proud + thick, y),
                pt(1.0, cover, proud + thick, y),
                pt(1.0, cover, 0.12, y)]
        _add(faces, list(reversed(poly)) if flip else poly, 'ridge', 1)
    _mark_part(faces, start, 'ridge_cap')
    if color:
        for f in faces[start:]:
            f['rgb'] = color
            f['detail'] = 'mac_d'


POLE_CORNER_REVEAL_IN = 6.0     # owner t929u: pole-barn corners up to 6 in
HOUSE_CORNER_REVEAL_IN = 4.0    # owner t929u: house / shed corners 4 in
J_MOLD_REVEAL_IN = 1.0          # owner t929u: J-mold 1 in reveal
HOUSE_TRIM_PARTS = frozenset(('house_corner_trim', 'house_j_mold'))


_SIDING_BASE_BAND_IN = 7.25     # = scene3d.BASE_BAND_IN (water-table band)
_NO_SIDING_TRIM = frozenset(('stone', 'brick', 'stucco', 'concrete', 'metal', 'plain'))


def _house_trim_wall(wall):
    """Exterior wall that wears lap / vinyl siding (gets corner trim and J-mold)."""
    if not wall.get('ext'):
        return False
    fin = wall.get('finish') or {}
    clad = str(fin.get('cladding') or '').lower()
    prof = str(fin.get('profile') or '').lower()
    return clad not in _NO_SIDING_TRIM and prof not in ('mac_d', 'macd')


def _snap_soffits_to_walls(faces, shift):
    """Drawn-roof soffits are built from the plate (box) line; move their
    inner edge (and the rake cheeks) out to the outside wall face so the
    soffit, frieze and downspouts start at the siding, as on the plain gable
    whose box is already the outside of the walls."""
    if shift <= 0.01:
        for f in faces:
            f.pop('_snap', None)
        return
    for f in faces:
        snap = f.pop('_snap', None)
        if not snap:
            continue
        k, val, sgn = snap
        vs = []
        for p in f['v']:
            p = list(p)
            if abs(p[k] - val) < 0.01:
                p[k] += sgn * shift
            vs.append(tuple(p))
        f['v'] = vs


def _flat_soffits(faces):
    """(z, minx, miny, maxx, maxy) of every flat eave soffit already built."""
    out = []
    for f in faces:
        if f.get('m') != 'soffit' or len(f.get('v', ())) < 3:
            continue
        zs = [float(p[2]) for p in f['v']]
        if max(zs) - min(zs) > 0.05:
            continue
        xs = [float(p[0]) for p in f['v']]
        ys = [float(p[1]) for p in f['v']]
        out.append((zs[0], min(xs), min(ys), max(xs), max(ys)))
    return out


def _soffit_z_over(soffits, xy, z_top):
    """Lowest flat soffit over plan point xy below z_top (else z_top)."""
    x, y = xy[0], xy[1]
    best = z_top
    for z, x0, y0, x1, y1 in soffits:
        if x0 - 0.5 <= x <= x1 + 0.5 and y0 - 0.5 <= y <= y1 + 0.5 and z < best:
            best = z
    return best


def _add_house_siding_trim(faces, walls, bb, reveal=HOUSE_CORNER_REVEAL_IN):
    """Owner t929u: siding trim in the trim colour (3D only; takeoff untouched).

    * Outside corner posts: 4 in reveal on each face, 1 in proud, crisp 90 deg.
    * 1 in J-mold around every window (outside the casing / sill horns),
      under the soffit (top of the top-storey siding) and at the bottom of
      the siding (top of the water-table band on ground-floor walls).
    Faces are m 'trim' with part house_corner_trim / house_j_mold and no
    rgb stamp, so scene3d paints them with the trim colour (pal['trim']).
    """
    cx, cy = (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0
    sided = [w for w in walls if _house_trim_wall(w)]
    if not sided:
        return
    top_story = max(int(w.get('story') or 1) for w in sided)
    T = 1.0                      # corner board thickness (proud of the siding)
    jt = 0.5                     # J-mold projection
    jr = J_MOLD_REVEAL_IN
    rv = max(1.0, float(reveal or HOUSE_CORNER_REVEAL_IN))

    def zrange(w):
        z0 = float(w.get('z0', 0.0) or 0.0)
        return z0, z0 + float(w.get('height') or w.get('_h') or 0.0)

    soffits = _flat_soffits(faces)
    start = len(faces)
    for (wid, s_end), other in _outside_corner_ends(sided, cx, cy).items():
        w = next(x for x in sided if id(x) == wid)
        if not _house_trim_wall(other):
            continue
        length = float(w['seg'][0])
        half = float(w.get('t') or 4.0) / 2.0
        ext = _wall_ext_sign(w, cx, cy)
        d = 1.0 if s_end > length / 2.0 else -1.0
        s_c = s_end + d * half
        z0, z1 = w['_trim_z']
        # Each board shows exactly rv on its own face: it starts rv back from
        # the corner and runs on over the meeting board's thickness.
        sa, sb = sorted((s_c - d * (rv - T), s_c + d * T))
        _wall_strip(faces, w, sa, sb,
                    ext * half, ext * (half + T), z0, z1, material='trim')
    for f in faces[start:]:
        f['part'] = 'house_corner_trim'
    start = len(faces)
    for w in sided:
        length = float(w['seg'][0])
        half = float(w.get('t') or 4.0) / 2.0
        ext = _wall_ext_sign(w, cx, cy)
        nb, nf = ext * (half - 0.05), ext * (half + jt)
        z0, z1 = w['_trim_z']
        for op in w.get('ops') or []:
            if op.get('kind') != 'window':
                continue
            s0, s1 = float(op['s0']), float(op['s1'])
            oz0, oz1 = float(op['z0']), float(op['z1'])
            if s1 - s0 < 2.0 or oz1 - oz0 < 2.0:
                continue
            cw, horn = 3.5, 4.5             # rich casing width / sill horns
            zb, zt = oz0 - 1.25, oz1 + 5.25  # sill bottom, head-cap top
            _wall_strip(faces, w, s0 - horn - jr, s1 + horn + jr, nb, nf, zt, zt + jr, 'trim')
            _wall_strip(faces, w, s0 - horn - jr, s1 + horn + jr, nb, nf, zb - jr, zb, 'trim')
            _wall_strip(faces, w, s0 - cw - jr, s0 - cw, nb, nf, zb, zt, 'trim')
            _wall_strip(faces, w, s1 + cw, s1 + cw + jr, nb, nf, zb, zt, 'trim')
        # Owner t930u: 1 in J-mold around exterior doors (both jambs and the
        # head, no threshold strip) just outside the casing.
        door_gaps = []
        for op in w.get('ops') or []:
            if op.get('kind') != 'door':
                continue
            s0, s1 = float(op['s0']), float(op['s1'])
            oz0, oz1 = float(op['z0']), float(op['z1'])
            if s1 - s0 < 2.0 or oz1 - oz0 < 2.0:
                continue
            cw = 4.5 if op.get('style') == 'overhead' else 3.5   # = viewer3d_units._casings
            zt = oz1 + cw + 1.0                                  # top of the head casing
            _wall_strip(faces, w, s0 - cw - jr, s0 - cw, nb, nf, oz0, zt, 'trim')
            _wall_strip(faces, w, s1 + cw, s1 + cw + jr, nb, nf, oz0, zt, 'trim')
            _wall_strip(faces, w, s0 - cw - jr, s1 + cw + jr, nb, nf, zt, zt + jr, 'trim')
            door_gaps.append((s0 - cw - jr, s1 + cw + jr))
        # Under the soffit: dropped 1 in under the top plate so it never
        # pokes above the roof / porch shingles at the eave (owner t930u).
        if int(w.get('story') or 1) == top_story:
            z_sof = _soffit_z_over(soffits, _wall_xy(w, length / 2.0, ext * (half + 1.0)), z1)
            # A gable-end wall (soffits elsewhere, none over it) has its siding
            # run on up into the gable: no J-mold line across it.
            if not soffits or z_sof < z1:
                zt = min(z1 - 1.0, z_sof)
                _wall_strip(faces, w, -half, length + half, nb, nf, zt - jr, zt, 'trim')
        # Bottom of the siding: the siding runs down to a true 1 in J-mold at
        # the foundation (no 7.25 in water-table band above it), broken at doors.
        if z0 <= 6.0:
            for a, b in _segments_minus(length + 2 * half, [(g0 + half, g1 + half) for g0, g1 in door_gaps]):
                _wall_strip(faces, w, a - half, b - half, nb, nf, z0, z0 + jr, 'trim')
    for f in faces[start:]:
        f['part'] = 'house_j_mold'
    # The siding now ends in the J-mold: no stepped water-table band on these walls.
    wids = {id(w) for w in sided}
    for f in faces:
        if f.get('wid') in wids and f.get('side') == 'ext' and f.get('m') == 'wall_ext':
            f['no_base'] = True


def _add_pole_corner_trim(faces, bb, wall_h, face=5.5, color=None,
                          reveal=POLE_CORNER_REVEAL_IN):
    """L-shaped metal corner trim at all four exterior corners (owner t791u).

    ~4 in legs, full height from grade to the plate, same material/colour
    as the gable rake (fascia / pb_trim_color). Placed on the outer post
    face so the post is not visible beside the siding.
    """
    minx, miny, maxx, maxy = bb
    wall_h = float(wall_h)
    out = max(2.0, float(face or 5.5) / 2.0)   # cover the post (face/2)
    thick = 0.6
    reveal = max(1.0, min(POLE_CORNER_REVEAL_IN, float(reveal or POLE_CORNER_REVEAL_IN)))
    leg = reveal - thick          # visible face = leg + the other leg's thickness
    z0, z1 = 0.0, wall_h
    start = len(faces)
    # (corner x, corner y, +x dir along first wall, +y dir along second wall)
    corners = (
        (minx, miny,  1.0,  1.0),
        (maxx, miny, -1.0,  1.0),
        (minx, maxy,  1.0, -1.0),
        (maxx, maxy, -1.0, -1.0),
    )
    for cx, cy, sx, sy in corners:
        ox, oy = cx - sx * out, cy - sy * out
        # Leg along the wall that runs in X (constant y = oy, just outside).
        _prism(faces, [
            (ox, oy - sy * thick), (ox + sx * leg, oy - sy * thick),
            (ox + sx * leg, oy), (ox, oy),
        ], z0, z1, 'fascia', 1)
        # Leg along the wall that runs in Y (constant x = ox, just outside).
        _prism(faces, [
            (ox - sx * thick, oy), (ox, oy),
            (ox, oy + sy * leg), (ox - sx * thick, oy + sy * leg),
        ], z0, z1, 'fascia', 1)
    _mark_part(faces, start, 'corner_trim')
    if color:
        for f in faces[start:]:
            f['rgb'] = color


def _ridge_cap(faces, axis, a0, a1, ridge, peak_z, p_lo, p_hi, lift, c=5.0):
    """Ridge cap that lies on the roof: one strip down each slope, from the ridge line (+1 in) to c in
    out on that slope (+0.15 in), from a0 to a1 along the ridge.  axis 'x': the ridge runs along x at
    y = ridge; 'y': along y at x = ridge.  p_lo / p_hi: pitch (in 12) of the slope below / above ridge.
    (The old single tilted 6 in plank floated 1.5 in over one slope and stood 4 in over the other, a
    dark wedge with sky under it past the gable peak at eye level, CQ v12-twostory-dusk-eye.)"""
    zr = peak_z + 1.0
    for sg, p_ in ((-1.0, p_lo), (1.0, p_hi)):
        se, ze = ridge + sg * c, peak_z - c * max(p_, 0.0) / 12.0 + 0.15
        if axis == 'x':
            q = [(a0, se, ze), (a1, se, ze), (a1, ridge, zr), (a0, ridge, zr)]
        else:
            q = [(se, a0, ze), (se, a1, ze), (ridge, a1, zr), (ridge, a0, zr)]
        n0 = len(faces)
        _add(faces, q, 'ridge', lift)
        if len(faces) > n0 and float(p_) < MEMBRANE_MAX_PITCH:
            faces[-1]['pitch'] = float(p_)     # A-frame walk bug 3: low-slope cap = membrane


def _roof_gable(minx, miny, maxx, maxy, W, D, h, pitch, e, lift):
    faces = []
    r = _rake_overhang(e)
    # Ridge on the long side, the takeoff's rule (estimator.ridge_along_y, B4-9).
    along_y = framing_layout.ridge_along_y(W, D)
    if along_y:
        midx = (minx + maxx) / 2
        rise = (W / 2) * (pitch / 12.0)
        drop = e * (pitch / 12.0)
        rz, ze = h + rise, h - drop
        _add(faces, [(minx - e, miny - r, ze), (minx - e, maxy + r, ze),
                     (midx, maxy + r, rz), (midx, miny - r, rz)], 'roof', lift)
        _add(faces, [(maxx + e, miny - r, ze), (midx, miny - r, rz),
                     (midx, maxy + r, rz), (maxx + e, maxy + r, ze)], 'roof', lift)
        _add(faces, [(minx, miny, h), (midx, miny, rz), (maxx, miny, h)], 'gable', lift)
        _add(faces, [(minx, maxy, h), (maxx, maxy, h), (midx, maxy, rz)], 'gable', lift)
        _ridge_cap(faces, 'y', miny - r, maxy + r, midx, rz, pitch, pitch, lift)
        _eave_kit(faces, minx, miny, maxx, maxy, e, ze, h, lift, True)
        _rake_kit(faces, minx, miny, maxx, maxy, e, ze, rz, lift, True, r)
    else:
        midy = (miny + maxy) / 2
        rise = (D / 2) * (pitch / 12.0)
        drop = e * (pitch / 12.0)
        rz, ze = h + rise, h - drop
        _add(faces, [(minx - r, miny - e, ze), (maxx + r, miny - e, ze),
                     (maxx + r, midy, rz), (minx - r, midy, rz)], 'roof', lift)
        _add(faces, [(minx - r, maxy + e, ze), (minx - r, midy, rz),
                     (maxx + r, midy, rz), (maxx + r, maxy + e, ze)], 'roof', lift)
        _add(faces, [(minx, miny, h), (minx, midy, rz), (minx, maxy, h)], 'gable', lift)
        _add(faces, [(maxx, miny, h), (maxx, maxy, h), (maxx, midy, rz)], 'gable', lift)
        _ridge_cap(faces, 'x', minx - r, maxx + r, midy, rz, pitch, pitch, lift)
        _eave_kit(faces, minx, miny, maxx, maxy, e, ze, h, lift, False)
        _rake_kit(faces, minx, miny, maxx, maxy, e, ze, rz, lift, False, r)
    return faces


def _num_or_none(raw):
    if raw in (None, ''):
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _item_z0(d, wall_h, basement_h=DEFAULT_BASEMENT_H):
    """Floor or wall base. An explicit elevation wins over the story stack.

    Basement (story 0) sits below grade: the base is -basement height, and
    the top meets the first-floor deck at z = 0 unless elev_in is set.
    """
    story = _item_story(d)
    n = _num_or_none(d.get('elev_in'))
    # Ignore a stored 0 on a basement item; that is the default, not grade.
    if n is not None and (story != 0 or abs(n) >= 0.5):
        return n
    if story == 0:
        return -_basement_height(d, basement_h)
    return _story_z0(story, wall_h, basement_h)


def _item_height(d, wall_h, basement_h=DEFAULT_BASEMENT_H):
    n = _num_or_none(d.get('height_in'))
    if n is not None and n > 1.0:
        return n
    if _item_story(d) == 0:
        return float(basement_h)
    return wall_h


def _group_wall_h(items, wall_h):
    """A building whose 1st-floor rooms all carry the same wall height (a detached
    garage set to 10 ft on Room Properties) stands its walls and roof at that height.
    Mixed or unset heights keep the building wall height."""
    hs = set()
    n = 0
    for d in items or ():
        if d.get('type') != 'room' or _item_story(d) != 1:
            continue
        n += 1
        h = _num_or_none(d.get('height_in'))
        hs.add(round(float(h), 2) if h is not None and h > 1.0 else None)
    if n and len(hs) == 1 and None not in hs:
        return float(next(iter(hs)))
    return wall_h


def _roof_is_explicit(d):
    """A roof with its own plate, peak, or ridge direction."""
    if d.get('type') != 'roof':
        return False
    if str(d.get('ridge', '')) in ('x', 'y'):    # OWNER5: a saved 'y' counts
        return True
    if _num_or_none(d.get('plate_in')) is not None:
        return True
    if _num_or_none(d.get('peak_in')) is not None:
        return True
    if _num_or_none(d.get('ridge_at')) is not None:
        return True
    return False


def _ridge_fraction(ridge_at):
    """0.5 is the center. A fraction past 1 puts the ridge beyond the piece."""
    if ridge_at is None:
        return 0.5
    try:
        t = float(ridge_at)
    except (TypeError, ValueError):
        return 0.5
    if t > 1.0:
        return t
    return min(0.92, max(0.08, t))


def _wall_carries_eave(axis, s_edge, a0, a1):
    """A drawn wall taller by its raised-eave band runs along this edge."""
    span = max(float(a1) - float(a0), 1.0)
    for w in _RAISED_EAVE_WALLS:
        if axis == 'x':
            pos, lo, hi = (w['y1'] + w['y2']) / 2.0, w['x1'], w['x2']
            if abs(w['y2'] - w['y1']) > abs(w['x2'] - w['x1']):
                continue
        else:
            pos, lo, hi = (w['x1'] + w['x2']) / 2.0, w['y1'], w['y2']
            if abs(w['x2'] - w['x1']) > abs(w['y2'] - w['y1']):
                continue
        lo, hi = min(lo, hi), max(lo, hi)
        if abs(pos - float(s_edge)) <= 6.0 and \
                min(hi, a1) - max(lo, a0) >= 0.9 * span:
            return True
    return False


def _raised_wall_at(x, y, z):
    """The raised wall (takeoff's raised_wall_rises) whose line holds (x, y)
    and whose un-raised plate is z: roof bearing there is its taller top
    plate. None when no raised wall carries that point."""
    for w in _RAISED_EAVE_WALLS:
        lo_x, hi_x = sorted((w['x1'], w['x2']))
        lo_y, hi_y = sorted((w['y1'], w['y2']))
        if not (lo_x - 6.0 <= x <= hi_x + 6.0 and lo_y - 6.0 <= y <= hi_y + 6.0):
            continue
        horiz = abs(w['y2'] - w['y1']) <= abs(w['x2'] - w['x1'])
        pos = (w['y1'] + w['y2']) / 2.0 if horiz else (w['x1'] + w['x2']) / 2.0
        if abs((y if horiz else x) - pos) > 6.0:
            continue
        if w['top'] - w['rise'] - 1.0 <= z <= w['top'] - 0.5:
            return w
    return None


def _span_gable(x0, y0, x1, y1, plate, pitch, eave, lift, axis, ridge_at, peak_z,
                cap0=True, cap1=True, rake0=True, rake1=True, kit0=True, kit1=True,
                rec=None):
    """One gable. axis 'y' spans the width. axis 'x' spans the depth.

    ridge_at is the ridge as a fraction of this piece, from the low edge.
    Past 1, the ridge is beyond the piece and only the near slope is drawn,
    stopping on the far edge so it can die into a taller wall.
    Both slopes use the drawn pitch; with the ridge off-center the peak sits
    the longest run x pitch above the plate and the short side's eave is
    raised by the difference (owner Dec 6 2026, 9:17 PM CT; gable_roof_geometry).
    A locked peak (peak_in) sets both slopes from that peak instead.
    cap0 and cap1 close the gable ends. A shared end leaves
    both the cap and the rake off so the next piece can meet flush.
    """
    faces = []
    e = max(0.0, float(eave))
    pitch = max(0.0, float(pitch))
    rake = _rake_overhang(e)
    rk0 = rake if rake0 else 0.0
    rk1 = rake if rake1 else 0.0
    if axis == 'x':
        s0, s1, a0, a1 = y0, y1, x0, x1
    else:
        s0, s1, a0, a1 = x0, x1, y0, y1
    span = max(s1 - s0, 1.0)
    t = _ridge_fraction(ridge_at)
    ridge = s0 + span * t
    run_lo = max(ridge - s0, 1.0)
    run_hi = max(s1 - ridge, 1.0)
    heel_lo = heel_hi = plate
    if peak_z is None:
        s_ft = pitch / 12.0
        if ridge >= s1 - 0.5:
            peak_z = plate + run_lo * s_ft
        else:
            peak_z = plate + max(run_lo, run_hi) * s_ft
            heel_lo = peak_z - run_lo * s_ft
            heel_hi = peak_z - run_hi * s_ft
    else:
        peak_z = float(peak_z)
    rise = peak_z - plate
    pitch_lo = max(0.0, (peak_z - heel_lo) / run_lo * 12.0)
    ze_lo = heel_lo - e * (pitch_lo / 12.0)

    def slope(s_eave, ze, s_high, z_high, toward_hi):
        if axis == 'x':
            if toward_hi:
                return [(a0 - rk0, s_eave, ze), (a0 - rk0, s_high, z_high),
                        (a1 + rk1, s_high, z_high), (a1 + rk1, s_eave, ze)]
            return [(a0 - rk0, s_eave, ze), (a1 + rk1, s_eave, ze),
                    (a1 + rk1, s_high, z_high), (a0 - rk0, s_high, z_high)]
        if toward_hi:
            return [(s_eave, a0 - rk0, ze), (s_high, a0 - rk0, z_high),
                    (s_high, a1 + rk1, z_high), (s_eave, a1 + rk1, ze)]
        return [(s_eave, a0 - rk0, ze), (s_eave, a1 + rk1, ze),
                (s_high, a1 + rk1, z_high), (s_high, a0 - rk0, z_high)]

    def P(a, s, z):
        return (a, s, z) if axis == 'x' else (s, a, z)

    # Plan coordinate index of a (along the ridge) and s (across it).
    ia, is_ = (0, 1) if axis == 'x' else (1, 0)

    def fascia_at(s_edge, ze, s_wall=None):
        # Eave fascia runs on across the rake overhang so it meets the rake
        # fascia square at the corner; a flat soffit closes the eave back to
        # the wall line at the fascia top (as _eave_kit).
        if e < 1:
            return
        _add(faces, [P(a0, s_edge, ze - FASCIA_H), P(a1, s_edge, ze - FASCIA_H),
                     P(a1, s_edge, ze), P(a0, s_edge, ze)], 'fascia', lift)
        # Corner returns across the rake overhang (not gutter fascia, so the
        # gutter and downspouts keep their runs).
        for on, b0, b1 in ((cap0 and kit0 and rk0 >= 0.5, a0 - rk0, a0),
                           (cap1 and kit1 and rk1 >= 0.5, a1, a1 + rk1)):
            if on:
                _add(faces, [P(b0, s_edge, ze - FASCIA_H), P(b1, s_edge, ze - FASCIA_H),
                             P(b1, s_edge, ze), P(b0, s_edge, ze)], 'fascia', lift)
                faces[-1]['part'] = 'rake_fascia'
        if s_wall is not None:
            _add(faces, [P(a0, s_wall, ze), P(a1, s_wall, ze),
                         P(a1, s_edge, ze), P(a0, s_edge, ze)], 'soffit', lift)
            faces[-1]['part'] = 'eave_soffit'
            # Inner edge sits on the plate line; build_model moves it out to
            # the siding face (_snap_soffits_to_walls).
            faces[-1]['_snap'] = (is_, s_wall, 1.0 if s_edge > s_wall else -1.0)

    def rake_at(a_wall, a_out, segs):
        # Gable rake (owner t932u): fly-rafter fascia on the rake line in the
        # trim colour, its top on the shingle plane so nothing pokes through,
        # and a sloped soffit back to the gable wall under it. segs are
        # (s_eave, z_eave, s_top, z_top, s_wall, heel) per slope.
        if e < 1 or abs(a_out - a_wall) < 0.5:
            return
        for sa, za, sb, zb, sw, heel in segs:
            if abs(sb - sa) < 0.5:
                continue
            _add(faces, [P(a_out, sa, za - FASCIA_H), P(a_out, sb, zb - FASCIA_H),
                         P(a_out, sb, zb), P(a_out, sa, za)], 'fascia', lift)
            faces[-1]['part'] = 'rake_fascia'
            _add(faces, [P(a_wall, sa, za - FASCIA_H), P(a_out, sa, za - FASCIA_H),
                         P(a_out, sb, zb - FASCIA_H), P(a_wall, sb, zb - FASCIA_H)],
                 'soffit', lift)
            faces[-1]['part'] = 'rake_soffit'
            faces[-1]['_snap'] = (ia, a_wall, 1.0 if a_out > a_wall else -1.0)
            # Cheek on the wall line between the sloped rake soffit and the
            # flat eave soffit, so the corner box is closed.
            run = abs(sw - sa)
            if run < 0.5:
                continue
            k = (zb - za) / max(abs(sb - sa), 1e-6)
            z_w = za + k * run - FASCIA_H
            if z_w <= za:
                cheek = [P(a_wall, sa, za - FASCIA_H), P(a_wall, sw, z_w),
                         P(a_wall, sw, za), P(a_wall, sa, za)]
            else:
                sc = sa + (sw - sa) * (FASCIA_H / max(k * run, 1e-6))
                cheek = [P(a_wall, sa, za - FASCIA_H), P(a_wall, sc, za),
                         P(a_wall, sa, za)]
            _add(faces, cheek, 'fascia', lift)
            faces[-1]['part'] = 'rake_fascia'
            faces[-1]['_snap'] = (ia, a_wall, 1.0 if a_out > a_wall else -1.0)

    def rakes(segs):
        # kit0 / kit1 off: that end butts another drawn piece (takeoff rake
        # flag false), so no fly-rafter fascia runs up into the other roof.
        if cap0 and kit0 and rk0 >= 0.5:
            rake_at(a0, a0 - rk0, segs)
        if cap1 and kit1 and rk1 >= 0.5:
            rake_at(a1, a1 + rk1, segs)

    def cap_end(a, s_peak, z_peak, at_start, h0=None, h1=None):
        # h0 / h1: the raised eave heel on each side (plate when not raised).
        h0 = plate if h0 is None else h0
        h1 = plate if h1 is None else h1
        prof = [(s0, plate)]
        if h0 > plate + 0.5:
            prof.append((s0, h0))
        prof.append((s_peak, z_peak))
        if h1 > plate + 0.5:
            prof.append((s1, h1))
        prof.append((s1, plate))
        if not at_start:
            prof = prof[::-1]
        if axis == 'x':
            verts = [(a, s, z) for s, z in prof]
        else:
            verts = [(s, a, z) for s, z in prof]
        _add(faces, verts, 'gable', lift)

    def eave_wall(s_edge, z_top):
        # Wall under a raised eave, plate up to the heel. A drawn wall that
        # carries the raised eave is already that tall (framed and skinned).
        if z_top <= plate + 0.5 or _wall_carries_eave(axis, s_edge, a0, a1):
            return
        if axis == 'x':
            vs = [(a0, s_edge, plate), (a1, s_edge, plate),
                  (a1, s_edge, z_top), (a0, s_edge, z_top)]
        else:
            vs = [(s_edge, a0, plate), (s_edge, a1, plate),
                  (s_edge, a1, z_top), (s_edge, a0, z_top)]
        _add(faces, vs, 'gable', lift)

    # The ridge is past this piece: one slope, cut off on the far edge.
    if ridge >= s1 - 0.5:
        z_high = plate + (s1 - s0) * (pitch_lo / 12.0)
        _add(faces, slope(s0 - e, ze_lo, s1, z_high, False), 'roof', lift)
        if faces:
            faces[-1]['pitch'] = pitch_lo
        fascia_at(s0 - e, ze_lo, s0)
        rakes([(s0 - e, ze_lo, s1, z_high, s0, heel_lo)])
        if cap0:
            cap_end(a0, s1, z_high, True)
        if cap1:
            cap_end(a1, s1, z_high, False)
        return faces

    pitch_hi = max(0.0, (peak_z - heel_hi) / run_hi * 12.0)
    ze_hi = heel_hi - e * (pitch_hi / 12.0)
    if rec is not None:
        rec.append({'axis': axis, 'a0': a0, 'a1': a1, 's0': s0, 's1': s1,
                    'ridge': ridge, 'peak': peak_z, 'plate': plate,
                    'k_lo': (peak_z - heel_lo) / run_lo,
                    'k_hi': (peak_z - heel_hi) / run_hi,
                    'open0': bool(cap0 and kit0), 'open1': bool(cap1 and kit1)})
    _add(faces, slope(s0 - e, ze_lo, ridge, peak_z, False), 'roof', lift)
    if faces:
        faces[-1]['pitch'] = pitch_lo
    _add(faces, slope(s1 + e, ze_hi, ridge, peak_z, True), 'roof', lift)
    if faces:
        faces[-1]['pitch'] = pitch_hi
    if cap0:
        cap_end(a0, ridge, peak_z, True, heel_lo, heel_hi)
    if cap1:
        cap_end(a1, ridge, peak_z, False, heel_lo, heel_hi)
    eave_wall(s0, heel_lo)
    eave_wall(s1, heel_hi)
    _ridge_cap(faces, axis, a0 - rk0, a1 + rk1, ridge, peak_z, pitch_lo, pitch_hi, lift)
    fascia_at(s0 - e, ze_lo, s0)
    fascia_at(s1 + e, ze_hi, s1)
    rakes([(s0 - e, ze_lo, ridge, peak_z, s0, heel_lo),
           (s1 + e, ze_hi, ridge, peak_z, s1, heel_hi)])
    return faces


def _story_missing(d):
    if not isinstance(d, dict):
        return False
    if d.get('_story_unset'):
        return True
    return d.get('_story', None) in (None, '')


def _roof_rect(d):
    try:
        x = float(d.get('x', 0)); y = float(d.get('y', 0))
        return x, y, x + float(d.get('w', 0)), y + float(d.get('h', 0))
    except (TypeError, ValueError):
        return None


_OLD_ROOF_EAVE_IN = 24.0   # an old roof's rect includes its eaves; shrink it before the overlap test


def _rect_overlap_area(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _story_footprint_rects(items, story):
    """Rects of a storey's rooms; with no rooms, the bounding box of its walls."""
    rooms, xs, ys = [], [], []
    for o in items or []:
        if not isinstance(o, dict) or _item_story(o) != story:
            continue
        if o.get('type') == 'room':
            q = _roof_rect(o)
            if q is not None and q[2] > q[0] and q[3] > q[1]:
                rooms.append(q)
        elif o.get('type') == 'wall':
            try:
                xs += [float(o.get('x1', 0)), float(o.get('x2', 0))]
                ys += [float(o.get('y1', 0)), float(o.get('y2', 0))]
            except (TypeError, ValueError):
                pass
    if rooms:
        return rooms
    if xs and max(xs) > min(xs) and max(ys) > min(ys):
        return [(min(xs), min(ys), max(xs), max(ys))]
    return []


def old_roof_storey(d, items, wall_h, n_stories):
    """(story, warn) for an old-format roof (no plate_in, no _story) by footprint overlap
    (UX1-fix, owner 2026-12-13): over upper-storey walls only -> that storey's plate; over
    1st-storey walls only -> the 1st-storey plate; over both -> the highest storey it
    covers, with a WARN. No upper-storey walls or rooms drawn: the top storey (BL-3)."""
    n = int(n_stories or 1)
    if n <= 1 or not items:
        return 1, None
    r = _roof_rect(d)
    if r is None or r[2] <= r[0] or r[3] <= r[1]:
        return n, None
    e = _OLD_ROOF_EAVE_IN
    if r[2] - r[0] > 2 * e and r[3] - r[1] > 2 * e:
        r = (r[0] + e, r[1] + e, r[2] - e, r[3] - e)
    area = (r[2] - r[0]) * (r[3] - r[1])
    fracs = {}
    for st in range(2, n + 1):
        rects = _story_footprint_rects(items, st)
        if rects:
            fracs[st] = min(1.0, sum(_rect_overlap_area(r, q) for q in rects) / area)
    if not fracs:
        return n, None
    within = [st for st, f in fracs.items() if f >= 0.9]
    if within:
        return max(within), None
    partial = [st for st, f in fracs.items() if f > 0.1]
    if partial:
        st = max(partial)
        return st, (f"Roof {d.get('id', '')}: spans storey {st} and lower-storey walls; set on the "
                    f"storey {st} plate. Redraw it as one roof per storey (old-format roof, no plate saved).")
    return 1, None


def _upper_storey_default(d, items, wall_h, n_stories):
    """Story for a roof that gives no height of its own (no plate_in, no _story);
    old_roof_storey() decides by footprint overlap and logs its WARN."""
    st, warn = old_roof_storey(d, items, wall_h, n_stories)
    if warn:
        import logging
        logging.getLogger(__name__).warning('%s', warn)
    return st


def _elev_roof_faces(items, wall_h, roof_pitch, eave_default, n_stories=1, rec=None):
    """Each explicit roof piece at its own plate and ridge.

    Two pieces that share a gable end on the same slope lose that cap and
    that rake, so the shingles meet instead of stopping on a wall.
    """
    specs = []
    for d in items:
        if not _roof_is_explicit(d):
            continue
        try:
            x = float(d.get('x', 0))
            y = float(d.get('y', 0))
            w = float(d.get('w', 0))
            h = float(d.get('h', 0))
        except (TypeError, ValueError):
            continue
        if w < 1.0 or h < 1.0:
            continue
        story = _item_story(d)
        plate = _num_or_none(d.get('plate_in'))
        if plate is None:
            # Basement plate is the first-floor deck at z = 0.
            if story == 1 and _story_missing(d):
                story = _upper_storey_default(d, items, wall_h, n_stories)
            plate = 0.0 if story == 0 else max(1, story) * float(wall_h)
        pitch = _num_or_none(d.get('pitch', d.get('roof_pitch')))
        if pitch is None or pitch < 0.01:
            pitch = float(roof_pitch or 4)
        eave = _num_or_none(d.get('overhang_in'))
        if eave is None:
            eave = eave_default
        axis = 'x' if str(d.get('ridge', 'y')) == 'x' else 'y'
        if axis == 'x':
            s0, s1, a0, a1 = y, y + h, x, x + w
        else:
            s0, s1, a0, a1 = x, x + w, y, y + h
        span = max(s1 - s0, 1.0)
        t = _ridge_fraction(_num_or_none(d.get('ridge_at')))
        ridge_s = s0 + span * t
        run_lo = max(ridge_s - s0, 1.0)
        peak = _num_or_none(d.get('peak_in'))
        if peak is None:
            slope = float(pitch)
        else:
            slope = max(0.0, (peak - plate) / run_lo * 12.0)
        specs.append({
            'x0': x, 'y0': y, 'x1': x + w, 'y1': y + h,
            'plate': plate, 'pitch': float(pitch), 'eave': eave,
            'lift': story + 1, 'axis': axis,
            'ridge_at': _num_or_none(d.get('ridge_at')),
            'peak': peak, 's0': s0, 's1': s1, 'a0': a0, 'a1': a1,
            'ridge_s': ridge_s, 'slope': slope,
            'kit0': d.get('_rake1', True) is not False,
            'kit1': d.get('_rake2', True) is not False,
        })

    def _shares(spec, end_at):
        """Another piece of the same slope butts this gable end."""
        if abs(end_at - spec['a0']) <= 0.1:
            want = 'a1'
        else:
            want = 'a0'
        for other in specs:
            if other is spec or other['axis'] != spec['axis']:
                continue
            if abs(other['plate'] - spec['plate']) > 1.5:
                continue
            if abs(other['ridge_s'] - spec['ridge_s']) > 2.0:
                continue
            if abs(other['slope'] - spec['slope']) > 0.25:
                continue
            if abs(other[want] - end_at) > 1.5:
                continue
            overlap = (min(spec['s1'], other['s1'])
                       - max(spec['s0'], other['s0']))
            if overlap >= 6.0:
                return True
        return False

    # Batch 47: when a perpendicular cross-gable wing has a higher ridge peak
    # than the host gable whose eave it butts (e.g. an 8/12 L-wing meeting a
    # 6.5/12 main wing), extend the taller wing across the host and split the
    # lower host around the wing's span so the lower host ties into the taller
    # wing with true 3D valleys and zero butt-cut or protruding host eave.
    _changed = True
    while _changed:
        _changed = False
        for _ia, _sa in enumerate(specs):
            _pa = _gable_profile(_sa)[0]
            for _ib, _sb in enumerate(specs):
                if _ib == _ia or _sb['axis'] == _sa['axis']:
                    continue
                if abs(_sb['plate'] - _sa['plate']) > 1.5:
                    continue
                if _sa['s0'] < _sb['a0'] - 1.5 or _sa['s1'] > _sb['a1'] + 1.5:
                    continue
                if abs(_sa['a0'] - _sb['s1']) <= 1.5:
                    _butt = 'a0'
                elif abs(_sa['a1'] - _sb['s0']) <= 1.5:
                    _butt = 'a1'
                else:
                    continue
                _pb = _gable_profile(_sb)[0]
                if _pa <= _pb + 0.5:
                    continue
                if rec is not None:
                    for _orig in (_sa, _sb):
                        if not _orig.get('_no_rec'):
                            _span_gable(_orig['x0'], _orig['y0'], _orig['x1'], _orig['y1'],
                                        _orig['plate'], _orig['pitch'], _orig['eave'], _orig['lift'],
                                        _orig['axis'], _orig['ridge_at'], _orig['peak'],
                                        True, True, True, True, _orig['kit0'], _orig['kit1'], rec)
                _ea = dict(_sa, _no_rec=True)
                if _ea['axis'] == 'y':
                    if _butt == 'a0':
                        _ea['y0'] = _sb['s0']; _ea['a0'] = _sb['s0']
                    else:
                        _ea['y1'] = _sb['s1']; _ea['a1'] = _sb['s1']
                else:
                    if _butt == 'a0':
                        _ea['x0'] = _sb['s0']; _ea['a0'] = _sb['s0']
                    else:
                        _ea['x1'] = _sb['s1']; _ea['a1'] = _sb['s1']
                _segs = []
                if _sa['s0'] - _sb['a0'] >= 6.0:
                    _s_lo = dict(_sb, _no_rec=True)
                    if _s_lo['axis'] == 'x':
                        _s_lo['x1'] = _sa['s0']; _s_lo['a1'] = _sa['s0']
                    else:
                        _s_lo['y1'] = _sa['s0']; _s_lo['a1'] = _sa['s0']
                    _segs.append(_s_lo)
                if _sb['a1'] - _sa['s1'] >= 6.0:
                    _s_hi = dict(_sb, _no_rec=True)
                    if _s_hi['axis'] == 'x':
                        _s_hi['x0'] = _sa['s1']; _s_hi['a0'] = _sa['s1']
                    else:
                        _s_hi['y0'] = _sa['s1']; _s_hi['a0'] = _sa['s1']
                    _segs.append(_s_hi)
                specs[_ia] = _ea
                specs.pop(_ib)
                specs.extend(_segs)
                _changed = True
                break
            if _changed:
                break

    faces = []
    for spec in specs:
        _srec = None if spec.get('_no_rec') else rec
        cap0 = not _shares(spec, spec['a0'])
        cap1 = not _shares(spec, spec['a1'])
        ties = _cross_gable_ties(spec, specs)
        if ties:
            # Cross gable: the ridge runs on up the other roof's slope until it meets
            # it, and the two slopes meet in valleys that run down to the eaves.
            # The takeoff still sees the piece as drawn (rec); it models the valleys.
            # H-plan walk: every tied end (both wings of an H) gets its valleys.
            _span_gable(spec['x0'], spec['y0'], spec['x1'], spec['y1'],
                        spec['plate'], spec['pitch'], spec['eave'], spec['lift'],
                        spec['axis'], spec['ridge_at'], spec['peak'],
                        cap0, cap1, cap0, cap1, spec['kit0'], spec['kit1'], _srec)
            ex = (spec['x0'], spec['y0'], spec['x1'], spec['y1'])
            for tie in ties:
                ex = _tied_rect(dict(spec, x0=ex[0], y0=ex[1], x1=ex[2], y1=ex[3]), tie)
            ends = {t['end'] for t in ties}
            c0, c1 = cap0 and 'a0' not in ends, cap1 and 'a1' not in ends
            fs = _span_gable(
                ex[0], ex[1], ex[2], ex[3],
                spec['plate'], spec['pitch'], spec['eave'], spec['lift'],
                spec['axis'], spec['ridge_at'], spec['peak'],
                c0, c1, c0, c1, spec['kit0'], spec['kit1'], None)
            for tie in ties:
                fs = _clip_faces_above_plane(fs, tie['plane'])
            faces.extend(fs)
            continue
        faces.extend(_span_gable(
            spec['x0'], spec['y0'], spec['x1'], spec['y1'],
            spec['plate'], spec['pitch'], spec['eave'], spec['lift'],
            spec['axis'], spec['ridge_at'], spec['peak'],
            cap0, cap1, cap0, cap1, spec['kit0'], spec['kit1'], _srec))
    return faces


_SHAPE_ROOF_STYLES = ('shed', 'flat', 'gambrel', 'mansard', 'aframe')


_EXTRA_PIECE_STYLES = ('valley_triangle', 'dutch_gable')
_ALL_PIECE_STYLES = ROOF_STYLES + _EXTRA_PIECE_STYLES


def _roof_piece_style(d, building_style='gable'):
    """Cape Cod walk bug 10: a drawn roof piece's own style (Roof properties / Roof
    style menu), else the building's roof style, else gable."""
    s = str((d or {}).get('roof_style') or '').strip().lower()
    if s in _ALL_PIECE_STYLES:
        return s
    b = str(building_style or '').strip().lower()
    return b if b in ROOF_STYLES else 'gable'


def _rect_of(d):
    try:
        x, y = float(d.get('x', 0)), float(d.get('y', 0))
        w, h = float(d.get('w', 0)), float(d.get('h', 0))
    except (TypeError, ValueError):
        return None
    if w < 1.0 or h < 1.0:
        return None
    return (x, y, x + w, y + h)


DORMER_AREA_MAX = 0.35      # a piece inside a bigger one, under 35% of its area


def _dormer_pieces(items):
    """Cape Cod walk bug 11: the roof pieces that are dormers. A piece marked dormer
    (Dormer tool / Roof properties), or a small piece drawn inside a bigger roof piece
    on the same floor (Wren drew an 84 x 72 dormer inside the 32 x 30 main roof)."""
    roofs = [(d, _rect_of(d)) for d in (items or ()) if d.get('type') == 'roof']
    roofs = [(d, r) for d, r in roofs if r]
    out = []
    for d, r in roofs:
        flag = d.get('dormer')
        if flag is False:
            continue
        if flag:
            out.append(d)
            continue
        a = (r[2] - r[0]) * (r[3] - r[1])
        for h, hr in roofs:
            if h is d or _item_story(h) != _item_story(d) or h.get('dormer'):
                continue
            ha = (hr[2] - hr[0]) * (hr[3] - hr[1])
            if (hr[0] - 1 <= r[0] and hr[1] - 1 <= r[1] and r[2] <= hr[2] + 1
                    and r[3] <= hr[3] + 1 and a < DORMER_AREA_MAX * ha):
                out.append(d)
                break
    return out


def _mixed_style_roof_faces(items, wall_h, roof_pitch, eave_default, building_style,
                            n_stories=1):
    """Cape Cod walk bug 10: every drawn roof piece in its own style (or the building's):
    gable pieces keep the drawn ridge / ridge position / peak (_elev_roof_faces); hip,
    shed, flat, gambrel and mansard pieces are built at the piece's own plate, pitch and
    overhang, upper-floor pieces included."""
    gables, out = [], []
    for d in items or ():
        if d.get('type') != 'roof':
            continue
        st = _roof_piece_style(d, building_style)
        if st == 'gable':
            gd = dict(d, ridge=d.get('ridge') or 'y')
            # Batch 51: _elev_roof_faces only sees the gable pieces, so a story-1
            # gable section with no saved _story (Preset #51 garage wing) found no
            # rooms there and fell back to the top storey. Decide its storey here
            # from the full item list (footprint overlap) and pin it.
            if (_num_or_none(gd.get('plate_in')) is None and _item_story(gd) == 1
                    and _story_missing(gd) and int(n_stories or 1) > 1):
                gd['_story'] = _upper_storey_default(gd, items, wall_h, n_stories)
                gd.pop('_story_unset', None)
            gables.append(gd)
        else:
            out.extend(_drawn_shape_roof_faces(items, wall_h, roof_pitch, eave_default, st,
                                               n_stories, pieces=[d]) or [])
    if gables:
        _gfaces = _elev_roof_faces(gables, wall_h, roof_pitch, eave_default, n_stories) or []
        # Batch 47: trim host gable eave overhang where a shed's high edge butts it.
        _shed_cuts = []
        for _d in (items or ()):
            if _d.get('type') == 'roof' and _roof_piece_style(_d, building_style) == 'shed' and 'slope_dir' in _d:
                try:
                    _sx0, _sy0 = float(_d.get('x', 0)), float(_d.get('y', 0))
                    _sx1, _sy1 = _sx0 + float(_d.get('w', 0)), _sy0 + float(_d.get('h', 0))
                    _ssd = int(_d.get('slope_dir', 0) or 0) % 4
                    _shed_cuts.append((_ssd, _sx0, _sy0, _sx1, _sy1, _item_story(_d)))
                except (TypeError, ValueError):
                    pass
        if _shed_cuts:
            def _clip_halfspace(face_list, ci, bound, keep_ge, span_ci, sp0, sp1):
                res = []
                for _f in face_list:
                    if _f.get('m') not in ('roof', 'fascia', 'soffit'):
                        res.append(_f)
                        continue
                    _vs = _f.get('v') or ()
                    if len(_vs) < 3:
                        res.append(_f)
                        continue
                    _sps = [p[span_ci] for p in _vs]
                    if max(_sps) <= sp0 + 0.5 or min(_sps) >= sp1 - 0.5:
                        res.append(_f)
                        continue
                    # Only clip faces whose vertices are within the shed's span (or eave faces protruding into shed)
                    if not (min(_sps) >= sp0 - 10.0 and max(_sps) <= sp1 + 10.0):
                        res.append(_f)
                        continue
                    _hs = [(p[ci] - bound) if keep_ge else (bound - p[ci]) for p in _vs]
                    if min(_hs) >= -1e-6:
                        res.append(_f)
                        continue
                    if max(_hs) <= 1e-6:
                        continue
                    _nv = []
                    for _k in range(len(_vs)):
                        _p, _q = _vs[_k], _vs[(_k + 1) % len(_vs)]
                        _hp, _hq = _hs[_k], _hs[(_k + 1) % len(_vs)]
                        if _hp >= 0:
                            _nv.append(_p)
                        if (_hp >= 0) != (_hq >= 0):
                            _t = _hp / (_hp - _hq)
                            _nv.append(tuple(_p[_m] + (_q[_m] - _p[_m]) * _t for _m in range(3)))
                    if len(_nv) >= 3:
                        _nf = dict(_f)
                        _nf['v'] = _nv
                        res.append(_nf)
                return res
            for _ssd, _sx0, _sy0, _sx1, _sy1, _sst in _shed_cuts:
                if _ssd == 2:
                    _gfaces = _clip_halfspace(_gfaces, 1, _sy1, True, 0, _sx0, _sx1)
                elif _ssd == 0:
                    _gfaces = _clip_halfspace(_gfaces, 1, _sy0, False, 0, _sx0, _sx1)
                elif _ssd == 1:
                    _gfaces = _clip_halfspace(_gfaces, 0, _sx1, True, 1, _sy0, _sy1)
                elif _ssd == 3:
                    _gfaces = _clip_halfspace(_gfaces, 0, _sx0, False, 1, _sy0, _sy1)
        out.extend(_gfaces)
    roof_pcs = [d for d in (items or ()) if d.get('type') == 'roof']
    if len(roof_pcs) >= 2 and out:
        from roof_sections import close_roof_section_joints
        out = close_roof_section_joints(out, roof_pcs, wall_h, roof_pitch, eave_default)
    return out


class _RoofSurface:
    """Height of the top roof surface over a plan point (the host roof a dormer sits on)."""

    def __init__(self, faces):
        self.planes = []
        for f in faces or ():
            if f.get('m') != 'roof':
                continue
            v = f.get('v') or ()
            if len(v) < 3:
                continue
            p0 = v[0]
            n = None
            for i in range(1, len(v) - 1):
                ax, ay, az = (v[i][0] - p0[0], v[i][1] - p0[1], v[i][2] - p0[2])
                bx, by, bz = (v[i + 1][0] - p0[0], v[i + 1][1] - p0[1], v[i + 1][2] - p0[2])
                nx, ny, nz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
                if abs(nz) > 1e-6 and math.sqrt(nx * nx + ny * ny + nz * nz) > 1e-4:
                    n = (nx, ny, nz)
                    break
            if n is None:
                continue
            poly = [(float(p[0]), float(p[1])) for p in v]
            xs, ys = [p[0] for p in poly], [p[1] for p in poly]
            self.planes.append((poly, (min(xs), min(ys), max(xs), max(ys)), n,
                                tuple(map(float, p0))))
        self.top = max((max(float(p[2]) for p in f['v']) for f in faces or ()
                        if f.get('m') == 'roof' and f.get('v')), default=None)

    @staticmethod
    def _inside(poly, x, y):
        c = False
        j = len(poly) - 1
        for i in range(len(poly)):
            xi, yi = poly[i]
            xj, yj = poly[j]
            if (yi > y) != (yj > y):
                xc = (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi
                if x < xc:
                    c = not c
            j = i
        return c

    def z(self, x, y):
        best = None
        for poly, (x0, y0, x1, y1), (nx, ny, nz), p0 in self.planes:
            if x < x0 - 1e-6 or x > x1 + 1e-6 or y < y0 - 1e-6 or y > y1 + 1e-6:
                continue
            if not self._inside(poly, x, y):
                continue
            z = p0[2] - (nx * (x - p0[0]) + ny * (y - p0[1])) / nz
            if best is None or z > best:
                best = z
        return best


DORMER_WALL_IN = 48.0       # front wall: window height above the host roof


def _dormer_faces(d, host, wall_h, roof_pitch, items, n_stories=1):
    """Cape Cod walk bug 11: a gable dormer seated on the host roof under it, whatever
    the host style: a front wall with a window at the low (eave) side of the drawn
    piece, two cheek walls down to the roof, and two roof planes that run back until
    they meet the host roof (valleys on the host plane). The front wall stands on the
    host roof and its gable rises to the dormer ridge, kept under the host ridge."""
    r = _rect_of(d)
    if not r:
        return []
    x0, y0, x1, y1 = r
    story = _item_story(d)
    lift = story + 1
    pitch = _num_or_none(d.get('pitch', d.get('roof_pitch')))
    if pitch is None or pitch < 0.01:
        pitch = float(roof_pitch or 8)
    plate = _num_or_none(d.get('plate_in'))
    if plate is None:
        plate = 0.0 if story == 0 else max(1, story) * float(wall_h)
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    # front = the drawn edge where the host roof is lowest; the dormer runs up-slope
    edges = []
    for name, (fx, fy), (ux, uy), (dx, dy), width, depth in (
            ('y0', (x0, y0), (1, 0), (0, 1), x1 - x0, y1 - y0),
            ('y1', (x1, y1), (-1, 0), (0, -1), x1 - x0, y1 - y0),
            ('x0', (x0, y1), (0, -1), (1, 0), y1 - y0, x1 - x0),
            ('x1', (x1, y0), (0, 1), (-1, 0), y1 - y0, x1 - x0)):
        mx, my = fx + ux * width / 2.0 + dx * 2.0, fy + uy * width / 2.0 + dy * 2.0
        z = host.z(mx, my)
        edges.append((z if z is not None else float('inf'), name, (fx, fy), (ux, uy),
                      (dx, dy), width, depth))
    edges.sort(key=lambda e: e[0])
    _zf, _n, (fx, fy), (ux, uy), (dx, dy), W, D = edges[0]

    def at(s, t):            # s along the front (0..W), t into the roof (0..)
        return fx + ux * s + dx * t, fy + uy * s + dy * t

    def hz(s, t):
        z = host.z(*at(s, t))
        return plate if z is None else z

    z_b = hz(W / 2.0, 1.0)
    if str(d.get('roof_style') or '').lower() == 'shed':
        # Barndo walk bug 2: Roof = Shed on a dormer piece builds a shed dormer: a front
        # wall with a window, one roof plane rising back at a lower pitch than the host
        # until it dies into the host roof, and cheeks down to the host.
        return _shed_dormer(d, host, at, hz, W, D, z_b, pitch, lift)
    z_dp = z_b + DORMER_WALL_IN
    rise = (W / 2.0) * float(pitch) / 12.0
    top = host.top if host.top is not None else z_dp + rise + 24.0
    if z_dp + rise > top - 4.0:
        z_dp = max(z_b + 30.0, top - 4.0 - rise)
    z_dr = z_dp + rise
    t_max = max(D, 1.0) * 6.0

    def reach(s, z):         # how far back the host roof climbs to z along line s
        t = 0.0
        while t < t_max:
            if hz(s, t) >= z - 1e-6:
                return max(t, 1.0)
            t += 1.0
        return None

    t_l, t_rr, t_r = reach(0.0, z_dp), reach(W, z_dp), reach(W / 2.0, z_dr)
    back = None
    if t_l is None or t_rr is None or t_r is None:
        back = max(D, 12.0)              # host never climbs that high: close the back
        t_l = t_rr = t_r = back
    out = []

    def P(s, t, z):
        x, y = at(s, t)
        return (x, y, z)

    # front wall and its gable (the window is cut as glass set just proud of it)
    gw = min(W - 16.0, 36.0)
    gh = min(DORMER_WALL_IN - 14.0, z_dp - z_b - 14.0)
    s_g0, s_g1 = (W - gw) / 2.0, (W + gw) / 2.0
    z_g0 = z_b + 8.0
    z_g1 = z_g0 + gh
    if gw > 6 and gh > 6:
        _add(out, [P(0, 0, z_b), P(s_g0, 0, z_b), P(s_g0, 0, z_dp), P(0, 0, z_dp)], 'wall_ext', lift)
        _add(out, [P(s_g1, 0, z_b), P(W, 0, z_b), P(W, 0, z_dp), P(s_g1, 0, z_dp)], 'wall_ext', lift)
        _add(out, [P(s_g0, 0, z_b), P(s_g1, 0, z_b), P(s_g1, 0, z_g0), P(s_g0, 0, z_g0)], 'wall_ext', lift)
        _add(out, [P(s_g0, 0, z_g1), P(s_g1, 0, z_g1), P(s_g1, 0, z_dp), P(s_g0, 0, z_dp)], 'wall_ext', lift)
        _add(out, [P(s_g0, 1.0, z_g0), P(s_g1, 1.0, z_g0), P(s_g1, 1.0, z_g1), P(s_g0, 1.0, z_g1)],
             'glass', lift)
        trim = 3.0
        for a, b, c_, e in ((s_g0 - trim, s_g0, z_g0 - trim, z_g1 + trim),
                            (s_g1, s_g1 + trim, z_g0 - trim, z_g1 + trim),
                            (s_g0, s_g1, z_g1, z_g1 + trim),
                            (s_g0, s_g1, z_g0 - trim, z_g0)):
            _add(out, [P(a, -0.75, c_), P(b, -0.75, c_), P(b, -0.75, e), P(a, -0.75, e)], 'trim', lift)
        # meeting rail of a double-hung sash
        zm = (z_g0 + z_g1) / 2.0
        _add(out, [P(s_g0, -0.5, zm - 1), P(s_g1, -0.5, zm - 1), P(s_g1, -0.5, zm + 1),
                   P(s_g0, -0.5, zm + 1)], 'trim', lift)
    else:
        _add(out, [P(0, 0, z_b), P(W, 0, z_b), P(W, 0, z_dp), P(0, 0, z_dp)], 'wall_ext', lift)
    _add(out, [P(0, 0, z_dp), P(W, 0, z_dp), P(W / 2.0, 0, z_dr)], 'gable', lift)
    # cheeks: down to the host roof
    if back is None:
        _add(out, [P(0, 0, z_b), P(0, t_l, z_dp), P(0, 0, z_dp)], 'wall_ext', lift)
        _add(out, [P(W, 0, z_b), P(W, 0, z_dp), P(W, t_rr, z_dp)], 'wall_ext', lift)
    else:
        _add(out, [P(0, 0, z_b), P(0, back, hz(0, back)), P(0, back, z_dp), P(0, 0, z_dp)],
             'wall_ext', lift)
        _add(out, [P(W, 0, z_b), P(W, 0, z_dp), P(W, back, z_dp), P(W, back, hz(W, back))],
             'wall_ext', lift)
    if back is not None:
        _add(out, [P(0, back, hz(0, back)), P(W, back, hz(W, back)), P(W, back, z_dp),
                   P(0, back, z_dp)], 'wall_ext', lift)
        _add(out, [P(0, back, z_dp), P(W, back, z_dp), P(W / 2.0, back, z_dr)], 'gable', lift)
    # roof planes, 6 in past the front wall and 3 in past the cheeks
    ov, so = 6.0, 3.0
    drop = so * float(pitch) / 12.0
    _add(out, [P(-so, -ov, z_dp - drop), P(-so, t_l, z_dp - drop), P(W / 2.0, t_r, z_dr),
               P(W / 2.0, -ov, z_dr)], 'roof', lift)
    _add(out, [P(W / 2.0, -ov, z_dr), P(W / 2.0, t_r, z_dr), P(W + so, t_rr, z_dp - drop),
               P(W + so, -ov, z_dp - drop)], 'roof', lift)
    _add(out, [P(-so, -ov, z_dp - drop - 6), P(W / 2.0, -ov, z_dr - 6), P(W / 2.0, -ov, z_dr),
               P(-so, -ov, z_dp - drop)], 'fascia', lift)
    _add(out, [P(W / 2.0, -ov, z_dr - 6), P(W + so, -ov, z_dp - drop - 6),
               P(W + so, -ov, z_dp - drop), P(W / 2.0, -ov, z_dr)], 'fascia', lift)
    for f in out:
        f['part'] = 'dormer'
    return out


def _shed_dormer(d, host, at, hz, W, D, z_b, pitch, lift):
    """Barndo walk bug 2: a shed dormer seated on the host roof (see _dormer_faces)."""
    z_f = z_b + DORMER_WALL_IN
    top = host.top
    if top is not None and z_f > top - 6.0:
        z_f = max(z_b + 30.0, top - 6.0)
    # Barndo walk bug 7: the shed roof is built at the dormer's own pitch (the pitch the
    # plan tag and Properties show); one that is not lower than the host roof cannot
    # die into it and gets a closed back wall at the drawn depth.
    k = max(0.0, float(pitch)) / 12.0
    t_max = max(D, 1.0) * 6.0

    def zr(t):
        return z_f + t * k

    def meet(s):
        t = 0.0
        while t < t_max:
            if hz(s, t) >= zr(t) - 1e-6:
                return max(t, 1.0)
            t += 1.0
        return None

    t0, t1 = meet(0.0), meet(W)
    closed = t0 is None or t1 is None
    if closed:
        t0 = t1 = max(D, 12.0)
    out = []

    def P(s, t, z):
        x, y = at(s, t)
        return (x, y, z)

    gw = min(W - 16.0, 48.0)
    gh = min(DORMER_WALL_IN - 14.0, z_f - z_b - 14.0)
    s_g0, s_g1 = (W - gw) / 2.0, (W + gw) / 2.0
    z_g0 = z_b + 8.0
    z_g1 = z_g0 + gh
    if gw > 6 and gh > 6:
        _add(out, [P(0, 0, z_b), P(s_g0, 0, z_b), P(s_g0, 0, z_f), P(0, 0, z_f)], 'wall_ext', lift)
        _add(out, [P(s_g1, 0, z_b), P(W, 0, z_b), P(W, 0, z_f), P(s_g1, 0, z_f)], 'wall_ext', lift)
        _add(out, [P(s_g0, 0, z_b), P(s_g1, 0, z_b), P(s_g1, 0, z_g0), P(s_g0, 0, z_g0)], 'wall_ext', lift)
        _add(out, [P(s_g0, 0, z_g1), P(s_g1, 0, z_g1), P(s_g1, 0, z_f), P(s_g0, 0, z_f)], 'wall_ext', lift)
        _add(out, [P(s_g0, 1.0, z_g0), P(s_g1, 1.0, z_g0), P(s_g1, 1.0, z_g1), P(s_g0, 1.0, z_g1)],
             'glass', lift)
        trim = 3.0
        for a, b, c_, e in ((s_g0 - trim, s_g0, z_g0 - trim, z_g1 + trim),
                            (s_g1, s_g1 + trim, z_g0 - trim, z_g1 + trim),
                            (s_g0, s_g1, z_g1, z_g1 + trim),
                            (s_g0, s_g1, z_g0 - trim, z_g0)):
            _add(out, [P(a, -0.75, c_), P(b, -0.75, c_), P(b, -0.75, e), P(a, -0.75, e)], 'trim', lift)
        sm = (s_g0 + s_g1) / 2.0     # two sashes side by side
        _add(out, [P(sm - 1, -0.5, z_g0), P(sm + 1, -0.5, z_g0), P(sm + 1, -0.5, z_g1),
                   P(sm - 1, -0.5, z_g1)], 'trim', lift)
    else:
        _add(out, [P(0, 0, z_b), P(W, 0, z_b), P(W, 0, z_f), P(0, 0, z_f)], 'wall_ext', lift)
    if closed:
        _add(out, [P(0, 0, z_b), P(0, t0, hz(0, t0)), P(0, t0, zr(t0)), P(0, 0, z_f)],
             'wall_ext', lift)
        _add(out, [P(W, 0, z_b), P(W, 0, z_f), P(W, t1, zr(t1)), P(W, t1, hz(W, t1))],
             'wall_ext', lift)
        _add(out, [P(0, t0, hz(0, t0)), P(W, t1, hz(W, t1)), P(W, t1, zr(t1)), P(0, t0, zr(t0))],
             'wall_ext', lift)
    else:
        _add(out, [P(0, 0, z_b), P(0, t0, zr(t0)), P(0, 0, z_f)], 'wall_ext', lift)
        _add(out, [P(W, 0, z_b), P(W, 0, z_f), P(W, t1, zr(t1))], 'wall_ext', lift)
    ov, so = 6.0, 3.0
    _add(out, [P(-so, -ov, zr(-ov)), P(-so, t0, zr(t0)), P(W + so, t1, zr(t1)),
               P(W + so, -ov, zr(-ov))], 'roof', lift)
    _add(out, [P(-so, -ov, zr(-ov) - 6), P(W + so, -ov, zr(-ov) - 6), P(W + so, -ov, zr(-ov)),
               P(-so, -ov, zr(-ov))], 'fascia', lift)
    for f in out:
        f['part'] = 'dormer'
    return out


def _drawn_shape_roof_faces(items, wall_h, roof_pitch, eave_default, style, n_stories=1,
                            pieces=None):
    """Each drawn roof piece built as a shed, flat, gambrel or mansard roof at its own
    plate, pitch and overhang. [] / None when the drawing has no drawn roof pieces."""
    out = []
    for d in (pieces if pieces is not None else (items or ())):
        if d.get('type') != 'roof':
            continue
        st = _roof_piece_style(d, style) if d.get('roof_style') else style
        try:
            x, y = float(d.get('x', 0)), float(d.get('y', 0))
            w, h = float(d.get('w', 0)), float(d.get('h', 0))
        except (TypeError, ValueError):
            continue
        if w < 1.0 or h < 1.0:
            continue
        story = _item_story(d)
        plate = _num_or_none(d.get('plate_in'))
        if plate is None:
            if story == 1 and _story_missing(d):
                story = _upper_storey_default(d, items, wall_h, n_stories)
            plate = 0.0 if story == 0 else max(1, story) * float(wall_h)
        pitch = _num_or_none(d.get('pitch', d.get('roof_pitch')))
        if pitch is None or pitch < 0.01:
            pitch = float(roof_pitch or 4)
        eave = _num_or_none(d.get('overhang_in'))
        if eave is None:
            eave = eave_default
        # H-plan walk: a wing piece's gambrel runs its ridge the way the wing's does (the
        # duplex's rear unit was a gambrel across its 12 ft depth with its end wall
        # standing in the courtyard), so the wings can tie into it in valleys.
        if st == 'valley_triangle':
            from roof_sections import build_valley_triangle_faces
            out.extend(build_valley_triangle_faces(
                x, y, x + w, y + h, plate, pitch, eave, story + 1,
                slope_dir=int(d.get('slope_dir', 0) or 0)))
            continue
        if st == 'dutch_gable':
            from roof_sections import build_dutch_gable_faces
            out.extend(build_dutch_gable_faces(
                x, y, x + w, y + h, plate, pitch, eave, story + 1,
                ridge=('x' if d.get('ridge') == 'x' else 'y')))
            continue
        if st == 'shed' and 'slope_dir' in d:
            from roof_sections import build_shed_4way_faces
            _sd = int(d.get('slope_dir', 0) or 0) % 4
            _ehi, _eslo, _eshi = None, None, None
            _x0, _y0, _x1, _y1 = x, y, x + w, y + h
            for _o in (items or ()):
                if _o is d or _o.get('type') != 'roof':
                    continue
                if _item_story(_o) != story:
                    continue
                try:
                    _ox0, _oy0 = float(_o.get('x', 0)), float(_o.get('y', 0))
                    _ox1, _oy1 = _ox0 + float(_o.get('w', 0)), _oy0 + float(_o.get('h', 0))
                except (TypeError, ValueError):
                    continue
                if _sd == 2 and abs(_y1 - _oy0) <= 2.5 and min(_x1, _ox1) - max(_x0, _ox0) >= 6.0:
                    _ehi = 0.0
                    if abs(_x0 - _ox0) <= 2.5:
                        _eslo = min(float(eave), 7.2)
                    if abs(_x1 - _ox1) <= 2.5:
                        _eshi = min(float(eave), 7.2)
                elif _sd == 0 and abs(_y0 - _oy1) <= 2.5 and min(_x1, _ox1) - max(_x0, _ox0) >= 6.0:
                    _ehi = 0.0
                    if abs(_x0 - _ox0) <= 2.5:
                        _eslo = min(float(eave), 7.2)
                    if abs(_x1 - _ox1) <= 2.5:
                        _eshi = min(float(eave), 7.2)
                elif _sd == 1 and abs(_x1 - _ox0) <= 2.5 and min(_y1, _oy1) - max(_y0, _oy0) >= 6.0:
                    _ehi = 0.0
                    if abs(_y0 - _oy0) <= 2.5:
                        _eslo = min(float(eave), 7.2)
                    if abs(_y1 - _oy1) <= 2.5:
                        _eshi = min(float(eave), 7.2)
                elif _sd == 3 and abs(_x0 - _ox1) <= 2.5 and min(_y1, _oy1) - max(_y0, _oy0) >= 6.0:
                    _ehi = 0.0
                    if abs(_y0 - _oy0) <= 2.5:
                        _eslo = min(float(eave), 7.2)
                    if abs(_y1 - _oy1) <= 2.5:
                        _eshi = min(float(eave), 7.2)
            out.extend(build_shed_4way_faces(
                _x0, _y0, _x1, _y1, plate, pitch, eave, story + 1,
                slope_dir=_sd, eave_hi=_ehi, eave_side_lo=_eslo, eave_side_hi=_eshi))
            continue
        ridge = (d.get('ridge')
                 if (d.get('_wing') or st == 'gambrel') and d.get('ridge') in ('x', 'y')
                 else None)
        # Dutch Colonial owner catch: a gambrel wing end tied into another roof gets no
        # rake overhang / fly rafter (it would poke past the partner ridge).
        rakes = tuple(d.get('_gambrel_rakes', (True, True)))
        out.extend(_roof_faces((x, y, x + w, y + h), plate, pitch, st, eave, story + 1,
                               ridge=ridge, rakes=rakes))
    return out


def _gable_spec(rect, plate, pitch, eave, axis, lift=1):
    """A drawn-gable spec (as _elev_roof_faces builds them) for one rectangle."""
    x0, y0, x1, y1 = rect
    if axis == 'x':
        s0, s1, a0, a1 = y0, y1, x0, x1
    else:
        s0, s1, a0, a1 = x0, x1, y0, y1
    return {'x0': x0, 'y0': y0, 'x1': x1, 'y1': y1, 'plate': float(plate),
            'pitch': float(pitch), 'eave': float(eave), 'lift': lift, 'axis': axis,
            'ridge_at': None, 'peak': None, 's0': s0, 's1': s1, 'a0': a0, 'a1': a1,
            'ridge_s': (s0 + s1) / 2.0, 'slope': float(pitch), 'kit0': True, 'kit1': True}


def _porch_roof_faces(rb, rz, pitch, style, eave, house_bb, house_plate, house_gable):
    """A gable porch roof. Its ridge runs out from the house (perpendicular to the wall it
    attaches to), gable end facing out; against the eave side of a gable house it
    ties into the house roof with valleys down to the eaves (the cross gable of
    _elev_roof_faces). Other styles, or a porch off any house, stay as _roof_faces."""
    side = None
    if style == 'gable' and house_bb:
        side, _d = _side_and_depth(house_bb, rb)
    if not side:
        return _roof_faces(rb, rz, pitch, style, eave, 1)
    axis = 'y' if side in ('front', 'rear') else 'x'
    rect = tuple(float(v) for v in rb)
    plate = float(rz)
    a = _gable_spec(rect, plate, pitch, eave, axis)
    if house_gable:
        hx0, hy0, hx1, hy1 = [float(v) for v in house_bb]
        h_axis = 'y' if framing_layout.ridge_along_y(max(hx1 - hx0, 1.0), max(hy1 - hy0, 1.0)) else 'x'
        b = _gable_spec((hx0, hy0, hx1, hy1), house_plate, pitch, eave, h_axis)
        plate = min(plate, float(house_plate))       # the porch eave is never above the house's
        a = _gable_spec(rect, plate, pitch, eave, axis)
        tie = _cross_gable_tie(a, [a, b], tol=14.0, same_plate=False)
        if tie is not None:
            # meet the house wall line exactly, whatever gap the drawn roof leaves
            snapped = list(rect)
            edge = b['s1'] if tie['end'] == 'a0' else b['s0']
            idx = (1 if axis == 'y' else 0) + (0 if tie['end'] == 'a0' else 2)
            snapped[idx] = edge
            a = _gable_spec(tuple(snapped), plate, pitch, eave, axis)
            tie = _cross_gable_tie(a, [a, b], tol=1.5, same_plate=False)
            if tie is not None:
                ex = _tied_rect(a, tie)
                fs = _span_gable(
                    ex[0], ex[1], ex[2], ex[3], plate, pitch, eave, 1, axis, None, None,
                    tie['end'] != 'a0', tie['end'] != 'a1',
                    tie['end'] != 'a0', tie['end'] != 'a1', True, True, None)
                return _clip_faces_above_plane(fs, tie['plane'])
    return _span_gable(a['x0'], a['y0'], a['x1'], a['y1'], plate, pitch, eave, 1, axis,
                       None, None, True, True, True, True, True, True, None)


def _gable_profile(spec):
    """(peak_z, heel_lo, heel_hi, run_lo, run_hi) of a drawn gable piece, as _span_gable
    builds it."""
    s0, s1, plate = spec['s0'], spec['s1'], spec['plate']
    ridge = spec['ridge_s']
    run_lo = max(ridge - s0, 1.0)
    run_hi = max(s1 - ridge, 1.0)
    heel_lo = heel_hi = plate
    peak = spec['peak']
    if peak is None:
        s_ft = max(0.0, spec['pitch']) / 12.0
        if ridge >= s1 - 0.5:
            peak = plate + run_lo * s_ft
        else:
            peak = plate + max(run_lo, run_hi) * s_ft
            heel_lo = peak - run_lo * s_ft
            heel_hi = peak - run_hi * s_ft
    return float(peak), heel_lo, heel_hi, run_lo, run_hi


def _cross_gable_tie(a, specs, tol=1.5, same_plate=True):
    """The first tie of gable piece a (see _cross_gable_ties), or None."""
    ties = _cross_gable_ties(a, specs, tol=tol, same_plate=same_plate, strict=True)
    return ties[0] if ties else None


def _cross_gable_ties(a, specs, tol=1.5, same_plate=True, strict=False):
    """Every tie of gable piece a into a roof whose eave side one of its ridge ends butts
    (at most one per end), as dicts like _cross_gable_tie's.

    H-plan walk / owner roof tie-in standard: a center block between two wings ties into
    BOTH wings (only the first tie was used, so the other end stopped in a butt joint with
    its gable end wall poking up through the wing's slope), and a wing whose ridge is as
    high as the roof it meets (a U-plan's front wings and rear units) runs its ridge back
    to that roof's ridge with valleys (strict=True keeps the old rule: a lower ridge only)."""
    out = []
    for t in _cross_gable_tie_iter(a, specs, tol, same_plate, strict):
        if all(o['end'] != t['end'] for o in out):
            out.append(t)
    return out


def _cross_gable_tie_iter(a, specs, tol=1.5, same_plate=True, strict=True):
    """How gable piece a ties into a taller roof whose eave side it butts.

    a's ridge end sits on the other piece b's eave edge (b's ridge runs across a's), a's
    span is inside b's length, both stand on the same plate, and a's ridge peak is lower
    than b's. Returns {'end': 'a0'|'a1', 'reach': plan distance to carry the ridge in,
    'plane': b's slope plane for _clip_faces_above_plane}."""
    pa = _gable_profile(a)[0]
    for b in specs:
        if b is a or b['axis'] == a['axis']:
            continue
        if same_plate and abs(b['plate'] - a['plate']) > 1.5:
            continue
        if abs(a['a0'] - b['s1']) <= tol:
            end, side = 'a0', 'hi'
        elif abs(a['a1'] - b['s0']) <= tol:
            end, side = 'a1', 'lo'
        else:
            continue
        if a['s0'] < b['a0'] - 1.5 or a['s1'] > b['a1'] + 1.5:
            continue
        if not (b['s0'] + 0.5 < b['ridge_s'] < b['s1'] - 0.5):
            continue
        pb, hlo, hhi, rlo, rhi = _gable_profile(b)
        if side == 'hi':
            k, heel, edge = (pb - hhi) / rhi, hhi, b['s1']
        else:
            k, heel, edge = (pb - hlo) / rlo, hlo, b['s0']
        if k <= 1e-6 or (pa >= pb - 2.0 if strict else pa > pb + 0.5):
            continue
        reach = (pa - heel) / k + 6.0      # plan distance from b's eave edge to a's ridge peak
        plane = (1 if a['axis'] == 'y' else 0, edge, heel, k, 1.0 if side == 'hi' else -1.0)
        yield {'end': end, 'reach': reach, 'plane': plane}


def _tied_rect(spec, tie):
    x0, y0, x1, y1 = spec['x0'], spec['y0'], spec['x1'], spec['y1']
    r = float(tie['reach'])
    if spec['axis'] == 'y':          # ridge runs along y: the tied end is a y edge
        return (x0, y0 - r, x1, y1) if tie['end'] == 'a0' else (x0, y0, x1, y1 + r)
    return (x0 - r, y0, x1, y1) if tie['end'] == 'a0' else (x0, y0, x1 + r, y1)


def _clip_faces_above_plane(faces, plane):
    """Keep the part of each face on or above b's slope plane. The cut edge is the valley.
    plane = (coord index, eave edge, eave z, rise per inch, +1 when b lies on the low side)."""
    ci, edge, heel, k, sg = plane

    def height(p):
        return p[2] - (heel + k * sg * (edge - p[ci]))

    out = []
    for f in faces:
        vs = f.get('v') or ()
        if len(vs) < 3:
            out.append(f)
            continue
        h = [height(p) for p in vs]
        if min(h) >= -1e-6:
            out.append(f)
            continue
        if max(h) <= 1e-6:
            continue
        new = []
        for i in range(len(vs)):
            p, q = vs[i], vs[(i + 1) % len(vs)]
            hp, hq = h[i], h[(i + 1) % len(vs)]
            if hp >= 0:
                new.append(p)
            if (hp >= 0) != (hq >= 0):
                t = hp / (hp - hq)
                new.append(tuple(p[n] + (q[n] - p[n]) * t for n in range(3)))
        if len(new) >= 3:
            g = dict(f)
            g['v'] = new
            out.append(g)
    return out


# -- hip roofs: one plane per eave, valleys where the plan turns in --

class _P:
    __slots__ = ('wx', 'wy', 'inx', 'iny', 'ex', 'ey', 'slope', 'pitch', 'ze')

    def __init__(self, wx, wy, inx, iny, ex, ey, slope, pitch, ze):
        self.wx, self.wy = wx, wy
        self.inx, self.iny = inx, iny
        self.ex, self.ey = ex, ey
        self.slope, self.pitch, self.ze = slope, pitch, ze


def _shoelace(poly):
    a = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        a += x1 * y2 - x2 * y1
    return a * 0.5


def _drop_col(poly, tol=0.8):
    if len(poly) < 3:
        return list(poly)
    out = []
    n = len(poly)
    for i in range(n):
        ax, ay = poly[(i - 1) % n]
        bx, by = poly[i]
        cx, cy = poly[(i + 1) % n]
        cross = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        if abs(cross) > tol:
            out.append((bx, by))
    return out if len(out) >= 3 else list(poly)


def _cluster_map(vals, tol=0.75):
    vals = sorted(set(float(v) for v in vals))
    if not vals:
        return {}
    groups = [[vals[0]]]
    for v in vals[1:]:
        if v - groups[-1][-1] <= tol:
            groups[-1].append(v)
        else:
            groups.append([v])
    mapping = {}
    for g in groups:
        m = sum(g) / len(g)
        for v in g:
            mapping[v] = m
    return mapping


def _norm_rects(rects):
    xs, ys = [], []
    raw = []
    for r in rects:
        x0, y0, x1, y1, pitch = r
        x0, x1 = (x0, x1) if x0 <= x1 else (x1, x0)
        y0, y1 = (y0, y1) if y0 <= y1 else (y1, y0)
        if x1 - x0 < 1 or y1 - y0 < 1:
            continue
        try:
            pitch = float(pitch)
        except (TypeError, ValueError):
            pitch = 4.0
        if pitch < 0.01:
            pitch = 0.01
        raw.append((x0, y0, x1, y1, pitch))
        xs += [x0, x1]
        ys += [y0, y1]
    if not raw:
        return []
    mx, my = _cluster_map(xs), _cluster_map(ys)
    out = []
    for x0, y0, x1, y1, pitch in raw:
        a, b = mx[x0], mx[x1]
        c, d = my[y0], my[y1]
        if abs(b - a) < 1 or abs(d - c) < 1:
            continue
        if a > b:
            a, b = b, a
        if c > d:
            c, d = d, c
        out.append((a, c, b, d, pitch))
    return out


def _covered(rects):
    xs = sorted(set([r[0] for r in rects] + [r[2] for r in rects]))
    ys = sorted(set([r[1] for r in rects] + [r[3] for r in rects]))
    nx, ny = len(xs) - 1, len(ys) - 1
    pitch = [[None] * ny for _ in range(nx)]
    for i in range(nx):
        if xs[i + 1] - xs[i] < 0.5:
            continue
        for j in range(ny):
            if ys[j + 1] - ys[j] < 0.5:
                continue
            cx = (xs[i] + xs[i + 1]) * 0.5
            cy = (ys[j] + ys[j + 1]) * 0.5
            best, area = None, 1e18
            for x0, y0, x1, y1, p in rects:
                if x0 - 1e-6 <= cx <= x1 + 1e-6 and y0 - 1e-6 <= cy <= y1 + 1e-6:
                    a = (x1 - x0) * (y1 - y0)
                    if a < area:
                        best, area = p, a
            pitch[i][j] = best
    edges = []
    for i in range(nx):
        for j in range(ny):
            p = pitch[i][j]
            if p is None:
                continue
            x0, x1 = xs[i], xs[i + 1]
            y0, y1 = ys[j], ys[j + 1]
            if j == 0 or pitch[i][j - 1] is None:
                edges.append((x0, y0, x1, y0, 0.0, 1.0, p))
            if j == ny - 1 or pitch[i][j + 1] is None:
                edges.append((x1, y1, x0, y1, 0.0, -1.0, p))
            if i == 0 or pitch[i - 1][j] is None:
                edges.append((x0, y1, x0, y0, 1.0, 0.0, p))
            if i == nx - 1 or pitch[i + 1][j] is None:
                edges.append((x1, y0, x1, y1, -1.0, 0.0, p))
    return edges


def _trace(edges):
    nxt = {}
    for e in edges:
        k0 = (round(e[0], 2), round(e[1], 2))
        k1 = (round(e[2], 2), round(e[3], 2))
        if k0 == k1:
            continue
        if k0 in nxt and nxt[k0][0] != k1:
            return []
        nxt[k0] = (k1, e)
    loops = []
    seen = set()
    for start in list(nxt):
        if start in seen:
            continue
        loop, cur, guard = [], start, 0
        ok = True
        while cur not in seen and guard < 10000:
            if cur not in nxt:
                ok = False
                break
            seen.add(cur)
            k1, e = nxt[cur]
            loop.append(e)
            cur = k1
            guard += 1
            if cur == start:
                break
        if ok and loop and cur == start:
            loops.append(loop)
    return loops


def _loop_pts(loop):
    return _drop_col([(e[0], e[1]) for e in loop])


def _outward(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1.0
    # Interior is on the left of a CCW walk. Outward is to the right.
    return (dy / L, -dx / L)


def _offset_poly(pts, eave):
    if eave < 0.05 or len(pts) < 3:
        return list(pts)
    n = len(pts)
    out = []
    for i in range(n):
        n1 = _outward(pts[(i - 1) % n], pts[i])
        n2 = _outward(pts[i], pts[(i + 1) % n])
        out.append((pts[i][0] + (n1[0] + n2[0]) * eave,
                    pts[i][1] + (n1[1] + n2[1]) * eave))
    return out


def _offset_ok(src, dst):
    if len(src) != len(dst) or len(src) < 3:
        return False
    if _shoelace(dst) <= 1.0:
        return False
    n = len(src)
    for i in range(n):
        ax = src[(i + 1) % n][0] - src[i][0]
        ay = src[(i + 1) % n][1] - src[i][1]
        bx = dst[(i + 1) % n][0] - dst[i][0]
        by = dst[(i + 1) % n][1] - dst[i][1]
        if ax * bx + ay * by <= 1.0:
            return False
    return True


def _safe_offset(pts, eave):
    if eave < 0.05:
        return list(pts)
    trial = _offset_poly(pts, eave)
    if _offset_ok(pts, trial):
        return trial
    lo, hi, best = 0.0, eave, list(pts)
    for _ in range(12):
        mid = (lo + hi) * 0.5
        trial = _offset_poly(pts, mid)
        if _offset_ok(pts, trial):
            best, lo = trial, mid
        else:
            hi = mid
    return best


def _planes(loop, plate, eave):
    groups = {}
    for x0, y0, x1, y1, inx, iny, pitch in loop:
        if abs(inx) > 0.5:
            key = ('v', 1.0 if inx > 0 else -1.0, round(x0, 2), round(float(pitch), 3))
            a, b = y0, y1
        else:
            key = ('h', 1.0 if iny > 0 else -1.0, round(y0, 2), round(float(pitch), 3))
            a, b = x0, x1
        groups.setdefault(key, []).append((min(a, b), max(a, b)))
    planes = []
    for key, spans in groups.items():
        spans.sort()
        merged = []
        for a, b in spans:
            if b - a < 0.5:
                continue
            if merged and a <= merged[-1][1] + 0.8:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        kind, sign, coord, pitch = key
        slope = float(pitch) / 12.0
        for a, b in merged:
            if b - a < 1.0:
                continue
            if kind == 'v':
                wx, wy, inx, iny = coord, a, sign, 0.0
            else:
                wx, wy, inx, iny = a, coord, 0.0, sign
            ex, ey = wx - inx * eave, wy - iny * eave
            planes.append(_P(wx, wy, inx, iny, ex, ey, slope, float(pitch),
                              plate - slope * eave))
    return planes


def _pz(p, x, y):
    return p.ze + p.slope * ((x - p.ex) * p.inx + (y - p.ey) * p.iny)


def _de(p, x, y):
    return (x - p.ex) * p.inx + (y - p.ey) * p.iny


def _active(p, x, y):
    return _de(p, x, y) >= -0.4


def _wins(planes, i, x, y):
    if not _active(planes[i], x, y):
        return False
    zi = _pz(planes[i], x, y)
    for j, p in enumerate(planes):
        if j == i or not _active(p, x, y):
            continue
        if _pz(p, x, y) < zi - 0.3:
            return False
    return True


def _in_poly(x, y, poly, tol=0.5):
    n = len(poly)
    if n < 3:
        return False
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy
        if L2 < 1e-9:
            if math.hypot(x - x1, y - y1) <= tol:
                return True
            continue
        t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / L2))
        if math.hypot(x - (x1 + t * dx), y - (y1 + t * dy)) <= tol:
            return True
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y):
            den = (yj - yi) or 1e-12
            if x < (xj - xi) * (y - yi) / den + xi:
                inside = not inside
        j = i
    return inside


def _eq_line(a, b):
    A = a.slope * a.inx - b.slope * b.inx
    B = a.slope * a.iny - b.slope * b.iny
    C = (a.slope * (a.inx * a.wx + a.iny * a.wy)
         - b.slope * (b.inx * b.wx + b.iny * b.wy))
    if math.hypot(A, B) < 1e-9:
        return None
    return A, B, C


def _eave_line(p):
    return p.inx, p.iny, p.inx * p.ex + p.iny * p.ey


def _line_hit_seg(A, B, C, p0, p1):
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    den = A * dx + B * dy
    if abs(den) < 1e-8:
        return None
    t = (C - A * p0[0] - B * p0[1]) / den
    if t < -1e-5 or t > 1.0 + 1e-5:
        return None
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    return t, (p0[0] + t * dx, p0[1] + t * dy)


def _line_origin_dir(A, B, C):
    if abs(A) >= abs(B):
        origin = (C / A, 0.0)
    else:
        origin = (0.0, C / B)
    n = math.hypot(A, B) or 1.0
    return origin, (-B / n, A / n)


def _cross_lines(l1, l2):
    A1, B1, C1 = l1
    A2, B2, C2 = l2
    det = A1 * B2 - A2 * B1
    if abs(det) < 1e-9:
        return None
    return ((C1 * B2 - C2 * B1) / det, (A1 * C2 - A2 * C1) / det)


def _face_poly(planes, i, clip):
    lines = []
    for j in range(len(planes)):
        if j == i:
            lines.append(_eave_line(planes[i]))
            continue
        eq = _eq_line(planes[i], planes[j])
        if eq:
            lines.append(eq)
        lines.append(_eave_line(planes[j]))
    segs = []
    n = len(clip)
    for e in range(n):
        p0, p1 = clip[e], clip[(e + 1) % n]
        ts = [0.0, 1.0]
        for A, B, C in lines:
            hit = _line_hit_seg(A, B, C, p0, p1)
            if hit:
                ts.append(hit[0])
        ts = sorted(ts)
        uniq = []
        for t in ts:
            if not uniq or t - uniq[-1] > 1e-4:
                uniq.append(t)
        for a, b in zip(uniq, uniq[1:]):
            if b - a < 1e-4:
                continue
            tmid = (a + b) * 0.5
            mx = p0[0] + (p1[0] - p0[0]) * tmid
            my = p0[1] + (p1[1] - p0[1]) * tmid
            if _wins(planes, i, mx, my):
                segs.append((
                    (p0[0] + (p1[0] - p0[0]) * a, p0[1] + (p1[1] - p0[1]) * a),
                    (p0[0] + (p1[0] - p0[0]) * b, p0[1] + (p1[1] - p0[1]) * b),
                ))
    for j in range(len(planes)):
        if j == i:
            continue
        eq = _eq_line(planes[i], planes[j])
        if not eq:
            continue
        A, B, C = eq
        origin, direc = _line_origin_dir(A, B, C)
        hits = []
        for e in range(n):
            hit = _line_hit_seg(A, B, C, clip[e], clip[(e + 1) % n])
            if not hit:
                continue
            pt = hit[1]
            s = (pt[0] - origin[0]) * direc[0] + (pt[1] - origin[1]) * direc[1]
            hits.append((s, pt))
        hits.sort(key=lambda h: h[0])
        uniq = []
        for s, pt in hits:
            if not uniq or abs(s - uniq[-1][0]) > 0.15:
                uniq.append((s, pt))
        for (s0, a), (s1, b) in zip(uniq, uniq[1:]):
            if s1 - s0 < 0.4:
                continue
            cuts = [s0, s1]
            extra_lines = []
            for k in range(len(planes)):
                if k == i or k == j:
                    extra_lines.append(_eave_line(planes[k]))
                    continue
                other = _eq_line(planes[i], planes[k])
                if other:
                    extra_lines.append(other)
                extra_lines.append(_eave_line(planes[k]))
            for ln in extra_lines:
                pt = _cross_lines(eq, ln)
                if pt is None:
                    continue
                s = (pt[0] - origin[0]) * direc[0] + (pt[1] - origin[1]) * direc[1]
                if s0 + 0.05 < s < s1 - 0.05:
                    cuts.append(s)
            cuts = sorted(cuts)
            cu = []
            for s in cuts:
                if not cu or s - cu[-1] > 0.05:
                    cu.append(s)
            for c0, c1 in zip(cu, cu[1:]):
                if c1 - c0 < 0.4:
                    continue
                sm = (c0 + c1) * 0.5
                mx = origin[0] + direc[0] * sm
                my = origin[1] + direc[1] * sm
                if not _in_poly(mx, my, clip, 0.4):
                    continue
                if _wins(planes, i, mx, my) and _active(planes[j], mx, my):
                    segs.append((
                        (origin[0] + direc[0] * c0, origin[1] + direc[1] * c0),
                        (origin[0] + direc[0] * c1, origin[1] + direc[1] * c1),
                    ))
    if not segs:
        return []
    reps = []

    def rep(p):
        for r in reps:
            if math.hypot(p[0] - r[0], p[1] - r[1]) <= 0.45:
                return r
        reps.append((p[0], p[1]))
        return reps[-1]

    graph = {}
    used_undirected = set()
    for a, b in segs:
        ia, ib = rep(a), rep(b)
        if math.hypot(ia[0] - ib[0], ia[1] - ib[1]) < 0.3:
            continue
        key = (ia, ib) if ia <= ib else (ib, ia)
        if key in used_undirected:
            continue
        used_undirected.add(key)
        graph.setdefault(ia, []).append(ib)
        graph.setdefault(ib, []).append(ia)

    def ccw(d, e):
        ang = math.atan2(d[0] * e[1] - d[1] * e[0], d[0] * e[0] + d[1] * e[1])
        if ang < 0.0:
            ang += math.tau
        if ang < 1e-8:
            ang = 1e-8
        return ang

    unused = set()
    for a, nbs in graph.items():
        for b in nbs:
            unused.add((a, b))
    loops = []
    guard_all = 0
    while unused and guard_all < 10000:
        guard_all += 1
        a0, b0 = next(iter(unused))
        poly = [a0]
        prev, cur = a0, b0
        unused.discard((prev, cur))
        closed = False
        for _ in range(10000):
            poly.append(cur)
            if cur == a0:
                closed = True
                break
            nbs = [p for p in graph.get(cur, []) if (cur, p) in unused or p == a0]
            if not nbs:
                nbs = list(graph.get(cur, []))
            dx, dy = cur[0] - prev[0], cur[1] - prev[1]
            best, best_ang = None, 1e9
            for nb in nbs:
                if nb == prev and len(nbs) > 1:
                    continue
                ex, ey = nb[0] - cur[0], nb[1] - cur[1]
                ang = ccw((dx, dy), (ex, ey))
                if ang < best_ang:
                    best, best_ang = nb, ang
            if best is None:
                break
            unused.discard((cur, best))
            prev, cur = cur, best
        if closed and len(poly) >= 4:
            ring = _drop_col(poly[:-1])
            if len(ring) >= 3 and _shoelace(ring) > 2.0:
                loops.append(ring)
    good = []
    for ring in loops:
        c = _centroid(ring)
        if _in_poly(c[0], c[1], clip, 0.8) and _wins(planes, i, c[0], c[1]):
            good.append(ring)
    if not good:
        return []
    good.sort(key=lambda r: abs(_shoelace(r)), reverse=True)
    return good[0]


def _centroid(poly):
    a = cx = cy = 0.0
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        c = x1 * y2 - x2 * y1
        a += c
        cx += (x1 + x2) * c
        cy += (y1 + y2) * c
    if abs(a) < 1e-4:
        return (sum(p[0] for p in poly) / n, sum(p[1] for p in poly) / n)
    return (cx / (3.0 * a), cy / (3.0 * a))


def _left(dx, dy):
    L = math.hypot(dx, dy) or 1.0
    return (-dy / L, dx / L)


def _ring_from_loop(loop):
    ring = [(float(e[0]), float(e[1]), float(e[6])) for e in loop]
    return _merge_same(ring)


def _merge_same(ring):
    changed = True
    while changed and len(ring) >= 4:
        changed = False
        n = len(ring)
        keep = []
        for i in range(n):
            ax, ay, ap = ring[(i - 1) % n]
            bx, by, bp = ring[i]
            cx, cy, _cp = ring[(i + 1) % n]
            cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
            same = (ap is not None and bp is not None
                    and abs(float(ap) - float(bp)) < 0.01)
            if abs(cross) <= 1.0 and same:
                changed = True
                continue
            keep.append((bx, by, bp))
        ring = keep
    return ring


def _has_reflex(ring):
    n = len(ring)
    if n < 4:
        return False
    for i in range(n):
        ax, ay = ring[(i - 1) % n][0], ring[(i - 1) % n][1]
        bx, by = ring[i][0], ring[i][1]
        cx, cy = ring[(i + 1) % n][0], ring[(i + 1) % n][1]
        cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
        if cross < -1.0:
            return True
    return False


def _reverse_ring(ring):
    n = len(ring)
    order = [0] + list(range(n - 1, 0, -1))
    out = []
    nxt = order[1:] + [order[0]]
    for a, b in zip(order, nxt):
        out.append((ring[a][0], ring[a][1], ring[b][2]))
    return out


def _clean_ring(ring):
    if len(ring) < 3:
        return ring
    out = []
    n = len(ring)
    for i in range(n):
        x, y, pitch = ring[i]
        nx, ny, _np = ring[(i + 1) % n]
        if math.hypot(nx - x, ny - y) < 0.25:
            continue
        if out and math.hypot(x - out[-1][0], y - out[-1][1]) < 0.25:
            continue
        out.append((x, y, pitch))
    if len(out) >= 2 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) < 0.25:
        out.pop()
    return out if len(out) >= 3 else ring


def _finish_ring(ring):
    ring = _clean_ring(ring)
    if len(ring) < 3:
        return None
    if _shoelace([(p[0], p[1]) for p in ring]) < 0:
        ring = _reverse_ring(ring)
    if _shoelace([(p[0], p[1]) for p in ring]) <= 1.0:
        return None
    return _merge_same(ring)


def _ray_seg(ox, oy, dx, dy, x0, y0, x1, y1):
    sx, sy = x1 - x0, y1 - y0
    det = dx * sy - dy * sx
    if abs(det) < 1e-8:
        return None
    t = ((x0 - ox) * sy - (y0 - oy) * sx) / det
    s = ((x0 - ox) * dy - (y0 - oy) * dx) / det
    if t <= 1e-4:
        return None
    if s < -1e-4 or s > 1.0 + 1e-4:
        return None
    return t, max(0.0, min(1.0, s))


def _motorcycle(ring, i):
    n = len(ring)
    ip, inn = (i - 1) % n, (i + 1) % n
    p_prev = ring[ip][2]
    p_next = ring[i][2]
    if p_prev is None or p_next is None:
        return None
    ax, ay = ring[ip][0], ring[ip][1]
    bx, by = ring[i][0], ring[i][1]
    cx, cy = ring[inn][0], ring[inn][1]
    n1 = _left(bx - ax, by - ay)
    n2 = _left(cx - bx, cy - by)
    vx = n1[0] * (12.0 / float(p_prev)) + n2[0] * (12.0 / float(p_next))
    vy = n1[1] * (12.0 / float(p_prev)) + n2[1] * (12.0 / float(p_next))
    if math.hypot(vx, vy) < 1e-9:
        return None
    best = None
    for k in range(n):
        if k == i or k == ip:
            continue
        x0, y0 = ring[k][0], ring[k][1]
        x1, y1 = ring[(k + 1) % n][0], ring[(k + 1) % n][1]
        hit = _ray_seg(bx, by, vx, vy, x0, y0, x1, y1)
        if not hit:
            continue
        t, s = hit
        if best is None or t < best[0] - 1e-6:
            best = (t, k, s)
    if best is None:
        return None
    _t, k, s = best
    if s <= 0.002:
        h = k
    elif s >= 0.998:
        h = (k + 1) % n
    else:
        h = None
    if h is not None and (h == i or h == ip or h == inn):
        return None
    return best


def _split_ring(ring, i, hit):
    _t, k, s = hit
    n = len(ring)
    if s <= 0.002:
        h = k
        hx = hy = None
    elif s >= 0.998:
        h = (k + 1) % n
        hx = hy = None
    else:
        h = None
        x0, y0 = ring[k][0], ring[k][1]
        x1, y1 = ring[(k + 1) % n][0], ring[(k + 1) % n][1]
        hx = x0 + s * (x1 - x0)
        hy = y0 + s * (y1 - y0)

    if h is not None:
        chain_a = []
        j = i
        guard = 0
        while guard < n + 2:
            guard += 1
            if j == h:
                chain_a.append((ring[j][0], ring[j][1], None))
                break
            chain_a.append((ring[j][0], ring[j][1], ring[j][2]))
            j = (j + 1) % n
            if j == i:
                return None, None
        chain_b = []
        j = h
        guard = 0
        while guard < n + 2:
            guard += 1
            if j == i:
                chain_b.append((ring[j][0], ring[j][1], None))
                break
            chain_b.append((ring[j][0], ring[j][1], ring[j][2]))
            j = (j + 1) % n
    else:
        chain_a = []
        j = i
        guard = 0
        while guard < n + 2:
            guard += 1
            chain_a.append((ring[j][0], ring[j][1], ring[j][2]))
            if j == k:
                chain_a.append((hx, hy, None))
                break
            j = (j + 1) % n
            if j == i:
                return None, None
        chain_b = [(hx, hy, ring[k][2])]
        j = (k + 1) % n
        guard = 0
        while j != i and guard < n + 2:
            chain_b.append((ring[j][0], ring[j][1], ring[j][2]))
            j = (j + 1) % n
            guard += 1
        if j != i:
            return None, None
        chain_b.append((ring[i][0], ring[i][1], None))
    return _finish_ring(chain_a), _finish_ring(chain_b)


def _convex_cells(ring, depth=0):
    ring = _finish_ring(ring)
    if ring is None:
        return []
    if depth > 16 or not _has_reflex(ring):
        return [ring]
    n = len(ring)
    for i in range(n):
        ax, ay = ring[(i - 1) % n][0], ring[(i - 1) % n][1]
        bx, by = ring[i][0], ring[i][1]
        cx, cy = ring[(i + 1) % n][0], ring[(i + 1) % n][1]
        cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
        if cross >= -1.0:
            continue
        hit = _motorcycle(ring, i)
        if not hit:
            continue
        a, b = _split_ring(ring, i, hit)
        if a is None or b is None:
            continue
        if _has_reflex(a) + _has_reflex(b) >= _has_reflex(ring) and depth > 8:
            continue
        return _convex_cells(a, depth + 1) + _convex_cells(b, depth + 1)
    return [ring]


def _intersect_dir(p1, d1, p2, d2):
    det = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(det) < 1e-8:
        return None
    t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / det
    return (p1[0] + t * d1[0], p1[1] + t * d1[1])


def _offset_ring(ring, eave):
    n = len(ring)
    if n < 3 or eave < 0.05:
        return None
    lines = []
    for i in range(n):
        x0, y0, pitch = ring[i]
        x1, y1, _p = ring[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        L = math.hypot(dx, dy) or 1.0
        ox, oy = dy / L, -dx / L
        lines.append((x0 + ox * eave, y0 + oy * eave, dx, dy, pitch, ox, oy))
    new = []
    for i in range(n):
        prev = lines[(i - 1) % n]
        cur = lines[i]
        pt = _intersect_dir((prev[0], prev[1]), (prev[2], prev[3]),
                            (cur[0], cur[1]), (cur[2], cur[3]))
        if pt is None:
            pt = (ring[i][0] + cur[5] * eave, ring[i][1] + cur[6] * eave)
        new.append((pt[0], pt[1], cur[4]))
    for i in range(n):
        odx = ring[(i + 1) % n][0] - ring[i][0]
        ody = ring[(i + 1) % n][1] - ring[i][1]
        ndx = new[(i + 1) % n][0] - new[i][0]
        ndy = new[(i + 1) % n][1] - new[i][1]
        if odx * ndx + ody * ndy <= 1.0:
            return None
    if _shoelace([(p[0], p[1]) for p in new]) <= 1.0:
        return None
    return new


def _safe_offset_ring(ring, eave):
    if eave < 0.05:
        return ring, 0.0
    trial = _offset_ring(ring, eave)
    if trial is not None:
        return trial, float(eave)
    lo, hi = 0.0, float(eave)
    best, best_e = ring, 0.0
    for _ in range(14):
        mid = (lo + hi) * 0.5
        trial = _offset_ring(ring, mid)
        if trial is not None:
            best, best_e, lo = trial, mid, mid
        else:
            hi = mid
    return best, best_e


def _planes_from_ring(ring, plate, eave_drop):
    raw = []
    n = len(ring)
    for i in range(n):
        pitch = ring[i][2]
        if pitch is None:
            continue
        x0, y0 = ring[i][0], ring[i][1]
        x1, y1 = ring[(i + 1) % n][0], ring[(i + 1) % n][1]
        dx, dy = x1 - x0, y1 - y0
        if math.hypot(dx, dy) < 1.0:
            continue
        inx, iny = _left(dx, dy)
        raw.append((x0, y0, x1, y1, inx, iny, float(pitch)))
    planes = _planes(raw, plate, 0.0)
    drop = float(eave_drop or 0.0)
    if drop:
        for p in planes:
            p.ze = plate - p.slope * drop
    return planes


def _same_wall(a, b):
    if abs(a.inx - b.inx) > 0.1 or abs(a.iny - b.iny) > 0.1:
        return False
    return abs((a.inx * a.wx + a.iny * a.wy) - (b.inx * b.wx + b.iny * b.wy)) < 0.6


def _drop_steep(planes):
    """A steeper plane on the same eave line sits above the shallower one."""
    keep = []
    for p in planes:
        if any(_same_wall(p, q) and q.slope < p.slope - 1e-6 for q in planes):
            continue
        keep.append(p)
    return keep


def _roofs_of(planes, clip):
    roofs = []
    planes = _drop_steep(planes)
    if len(clip) < 3 or not planes:
        return roofs
    for i, pl in enumerate(planes):
        poly = _face_poly(planes, i, clip)
        if poly and abs(_shoelace(poly)) > 2.0:
            roofs.append((pl, poly))
    return roofs



def _straight_skeleton_roofs(ring, plate, drop):
    """Exact weighted wavefront straight skeleton for a simple CCW offset ring
    [(x, y, pitch), ...]. Emits convex swept quads/triangles per eave edge so
    multi-wing Hip roofs form crisp diagonal valleys with no stray slabs or gaps."""
    n0 = len(ring)
    if n0 < 3:
        return None
    planes = []
    edges_spec = []
    for k in range(n0):
        x0, y0, pitch = ring[k]
        x1, y1, _ = ring[(k + 1) % n0]
        dx, dy = x1 - x0, y1 - y0
        L = math.hypot(dx, dy)
        if L < 1e-6 or pitch is None:
            return None
        inx, iny = -dy / L, dx / L
        slope = float(pitch) / 12.0
        if slope < 1e-6:
            return None
        ze = plate - slope * float(drop or 0.0)
        pl = _P(x0, y0, inx, iny, x0, y0, slope, float(pitch), ze)
        planes.append(pl)
        c0 = inx * x0 + iny * y0
        inv_s = 1.0 / slope
        edges_spec.append((inx, iny, c0 - inv_s * ze, inv_s, pl))

    def _xline(k1, k2, z):
        nx1, ny1, a1, b1, _ = edges_spec[k1]
        nx2, ny2, a2, b2, _ = edges_spec[k2]
        det = nx1 * ny2 - ny1 * nx2
        if abs(det) < 1e-9:
            return None
        r1, r2 = a1 + b1 * z, a2 + b2 * z
        return ((r1 * ny2 - r2 * ny1) / det, (nx1 * r2 - nx2 * r1) / det)

    def _vel(k1, k2):
        nx1, ny1, _a1, b1, _ = edges_spec[k1]
        nx2, ny2, _a2, b2, _ = edges_spec[k2]
        det = nx1 * ny2 - ny1 * nx2
        if abs(det) < 1e-9:
            return None
        return ((b1 * ny2 - b2 * ny1) / det, (nx1 * b2 - nx2 * b1) / det)

    def _lverts(lp, z):
        m = len(lp)
        vs = []
        for i in range(m):
            pt = _xline(lp[(i - 1) % m], lp[i], z)
            if pt is None:
                return None
            vs.append(pt)
        return vs

    z_cur = min(pl.ze for pl in planes)
    loops = [list(range(n0))]
    quads = {k: [] for k in range(n0)}
    EPS = 1e-5

    for _step in range(4 * n0 + 24):
        loops = [lp for lp in loops if len(lp) >= 3]
        if not loops:
            break
        cur_vs = []
        cur_vels = []
        for lp in loops:
            vs = _lverts(lp, z_cur)
            if vs is None:
                return None
            m = len(lp)
            vels = []
            for i in range(m):
                vl = _vel(lp[(i - 1) % m], lp[i])
                if vl is None:
                    return None
                vels.append(vl)
            cur_vs.append(vs)
            cur_vels.append(vels)

        best_dz = None
        best_ev = None
        for li, lp in enumerate(loops):
            m = len(lp)
            vs, vels = cur_vs[li], cur_vels[li]
            for i in range(m):
                nx, ny, *_ = edges_spec[lp[i]]
                tx, ty = ny, -nx
                p0, p1 = vs[i], vs[(i + 1) % m]
                v0, v1 = vels[i], vels[(i + 1) % m]
                L0 = (p1[0] - p0[0]) * tx + (p1[1] - p0[1]) * ty
                dL = (v1[0] - v0[0]) * tx + (v1[1] - v0[1]) * ty
                if L0 <= EPS:
                    dz = 0.0
                elif dL < -1e-9:
                    dz = -L0 / dL
                else:
                    continue
                if dz >= -EPS and (best_dz is None or dz < best_dz - 1e-7):
                    best_dz = max(0.0, dz)
                    best_ev = ('edge', li, i)

            for vi in range(m):
                p_prev, p_cur, p_next = vs[(vi - 1) % m], vs[vi], vs[(vi + 1) % m]
                cross = ((p_cur[0] - p_prev[0]) * (p_next[1] - p_cur[1])
                         - (p_cur[1] - p_prev[1]) * (p_next[0] - p_cur[0]))
                if cross >= -1e-5:
                    continue
                vvx, vvy = vels[vi]
                kp, kn = lp[(vi - 1) % m], lp[vi]
                for tj, tlp in enumerate(loops):
                    tm = len(tlp)
                    tvs, tvels = cur_vs[tj], cur_vels[tj]
                    for ej in range(tm):
                        if tj == li and (ej == vi or ej == (vi - 1) % m):
                            continue
                        ke = tlp[ej]
                        if ke == kp or ke == kn:
                            continue
                        nx, ny, a, b, _ = edges_spec[ke]
                        f0 = (nx * p_cur[0] + ny * p_cur[1]) - (a + b * z_cur)
                        df = (nx * vvx + ny * vvy) - b
                        if f0 <= -EPS or df >= -1e-9:
                            continue
                        dz = -f0 / df
                        if dz < -EPS or (best_dz is not None and dz > best_dz + 1e-7):
                            continue
                        dz_c = max(0.0, dz)
                        hx = p_cur[0] + vvx * dz_c
                        hy = p_cur[1] + vvy * dz_c
                        e0 = (tvs[ej][0] + tvels[ej][0] * dz_c,
                              tvs[ej][1] + tvels[ej][1] * dz_c)
                        e1 = (tvs[(ej + 1) % tm][0] + tvels[(ej + 1) % tm][0] * dz_c,
                              tvs[(ej + 1) % tm][1] + tvels[(ej + 1) % tm][1] * dz_c)
                        tx, ty = ny, -nx
                        seg_len = (e1[0] - e0[0]) * tx + (e1[1] - e0[1]) * ty
                        if seg_len < -1e-4:
                            continue
                        proj = (hx - e0[0]) * tx + (hy - e0[1]) * ty
                        if -1e-3 <= proj <= seg_len + 1e-3:
                            if best_dz is None or dz_c < best_dz - 1e-7:
                                best_dz = dz_c
                                best_ev = ('split', li, vi, tj, ej)

        if best_ev is None:
            break
        z_next = z_cur + best_dz
        if best_dz > 1e-6:
            for li, lp in enumerate(loops):
                m = len(lp)
                v0s = cur_vs[li]
                v1s = _lverts(lp, z_next)
                if v1s is None:
                    return None
                for i in range(m):
                    a0, b0 = v0s[i], v0s[(i + 1) % m]
                    a1, b1 = v1s[i], v1s[(i + 1) % m]
                    poly = [a0, b0]
                    if math.hypot(b1[0] - b0[0], b1[1] - b0[1]) > 1e-4:
                        poly.append(b1)
                    if (math.hypot(a1[0] - poly[-1][0], a1[1] - poly[-1][1]) > 1e-4
                            and math.hypot(a1[0] - a0[0], a1[1] - a0[1]) > 1e-4):
                        poly.append(a1)
                    if len(poly) >= 3 and _shoelace(poly) > 1e-2:
                        quads[lp[i]].append(poly)
        z_cur = z_next

        if best_ev[0] == 'split':
            _, li, vi, tj, ej = best_ev
            if li == tj:
                lp = loops[li]
                m = len(lp)
                s1, s2 = [], []
                idx = vi
                while True:
                    s1.append(lp[idx])
                    if idx == ej:
                        break
                    idx = (idx + 1) % m
                idx = ej
                while True:
                    s2.append(lp[idx])
                    if idx == (vi - 1) % m:
                        break
                    idx = (idx + 1) % m
                loops.pop(li)
                if len(s1) >= 3:
                    loops.append(s1)
                if len(s2) >= 3:
                    loops.append(s2)
            else:
                lp1, lp2 = loops[li], loops[tj]
                m1, m2 = len(lp1), len(lp2)
                merged = ([lp1[(vi + d) % m1] for d in range(m1)]
                          + [lp2[(ej + d) % m2] for d in range(m2)] + [lp2[ej]])
                for rem in sorted((li, tj), reverse=True):
                    loops.pop(rem)
                loops.append(merged)

        new_loops = []
        for lp in loops:
            changed = True
            while changed and len(lp) >= 3:
                changed = False
                m = len(lp)
                merged_pair = False
                for i in range(m):
                    ip = (i - 1) % m
                    nx1, ny1, *_ = edges_spec[lp[ip]]
                    nx2, ny2, *_ = edges_spec[lp[i]]
                    if abs(nx1 * ny2 - ny1 * nx2) < 1e-7:
                        if nx1 * nx2 + ny1 * ny2 < 0:
                            for rem in sorted((ip, i), reverse=True):
                                lp.pop(rem)
                        else:
                            lp.pop(i)
                        merged_pair = True
                        changed = True
                        break
                if merged_pair:
                    continue
                vs = _lverts(lp, z_cur)
                if vs is None:
                    lp = []
                    break
                keep = []
                for i in range(m):
                    nx, ny, *_ = edges_spec[lp[i]]
                    tx, ty = ny, -nx
                    p0, p1 = vs[i], vs[(i + 1) % m]
                    if (p1[0] - p0[0]) * tx + (p1[1] - p0[1]) * ty > 1e-3:
                        keep.append(lp[i])
                if len(keep) < len(lp):
                    lp = keep
                    changed = True
            if len(lp) >= 3:
                dedup = []
                for k in lp:
                    if not dedup or dedup[-1] != k:
                        dedup.append(k)
                if len(dedup) >= 2 and dedup[0] == dedup[-1]:
                    dedup.pop()
                if len(dedup) >= 3:
                    new_loops.append(dedup)
        loops = new_loops

    roofs = []
    tot_area = 0.0
    for k in range(n0):
        pl = planes[k]
        for poly in quads[k]:
            a = abs(_shoelace(poly))
            if a > 2.0:
                tot_area += a
                roofs.append((pl, poly))
    ring_area = abs(_shoelace([(p[0], p[1]) for p in ring]))
    if not roofs or ring_area < 1.0 or abs(tot_area - ring_area) > 0.02 * ring_area:
        return None
    return roofs


def _solve_loop(loop, plate, eave):
    ring = _ring_from_loop(loop)
    roofs, pieces = [], []
    if not ring or len(ring) < 3:
        return roofs, pieces
    if not _has_reflex(ring):
        pts = _loop_pts(loop)
        clip = _safe_offset(pts, eave)
        planes = _planes(loop, plate, eave)
        if len(planes) >= 1 and len(clip) >= 3:
            pieces.append((planes, clip))
            roofs.extend(_roofs_of(planes, clip))
        return roofs, pieces
    ring, drop = _safe_offset_ring(ring, eave)
    skel = _straight_skeleton_roofs(ring, plate, drop)
    if skel:
        return skel, pieces
    for cell in _convex_cells(ring):
        planes = _planes_from_ring(cell, plate, drop)
        clip = [(v[0], v[1]) for v in cell]
        if len(planes) < 1 or len(clip) < 3:
            continue
        pieces.append((planes, clip))
        roofs.extend(_roofs_of(planes, clip))
    return roofs, pieces


def _hip_solve(rects, plate, eave):
    rects = _norm_rects(rects)
    loops = _trace(_covered(rects))
    roofs, pieces = [], []
    for loop in loops:
        if _shoelace([(e[0], e[1]) for e in loop]) <= 1:
            continue
        r, p = _solve_loop(loop, plate, eave)
        roofs.extend(r)
        pieces.extend(p)
    return roofs, pieces


def _hip_emit(faces, roofs, lift):
    """Planar roof polygons, plus a fascia board on each eave edge."""
    seen = set()
    for pl, poly in roofs:
        if len(poly) < 3 or abs(_shoelace(poly)) < 2.0:
            continue
        verts = [(x, y, _pz(pl, x, y)) for x, y in poly]
        before = len(faces)
        _add(faces, verts, 'roof', lift)
        if len(faces) == before + 1:
            faces[-1]['pitch'] = float(pl.pitch)
        n = len(poly)
        for i in range(n):
            x0, y0 = poly[i]
            x1, y1 = poly[(i + 1) % n]
            z0 = _pz(pl, x0, y0)
            z1 = _pz(pl, x1, y1)
            if abs(z0 - pl.ze) > 0.8 or abs(z1 - pl.ze) > 0.8:
                continue
            if math.hypot(x1 - x0, y1 - y0) < 2.0:
                continue
            a = (round(x0, 1), round(y0, 1))
            b = (round(x1, 1), round(y1, 1))
            key = (a, b) if a <= b else (b, a)
            if key in seen:
                continue
            seen.add(key)
            _add(faces, [(x0, y0, pl.ze - 8.0), (x1, y1, pl.ze - 8.0),
                         (x1, y1, pl.ze), (x0, y0, pl.ze)], 'fascia', lift)


def _hip_drawn_rects(items, pitch):
    """Roof rectangles the user dragged. Empty when the plan has none."""
    try:
        base = float(pitch)
    except (TypeError, ValueError):
        base = 4.0
    if base < 0.01:
        base = 4.0
    rects = []
    for d in items or []:
        if d.get('type') != 'roof' or _item_story(d) != 1:
            continue
        try:
            x = float(d.get('x', 0))
            y = float(d.get('y', 0))
            w = float(d.get('w', 0))
            h = float(d.get('h', 0))
        except (TypeError, ValueError):
            continue
        if w < 1.0 or h < 1.0:
            continue
        p = base
        raw = d.get('pitch', d.get('roof_pitch'))
        if raw not in (None, '', 0, 0.0):
            try:
                p = float(raw)
            except (TypeError, ValueError):
                p = base
        if p < 0.01:
            p = base
        rects.append((x, y, x + w, y + h, p))
    return rects


def _qa_story_rects(items, story, pitch):
    try:
        base = float(pitch)
    except (TypeError, ValueError):
        base = 4.0
    if base < 0.01:
        base = 4.0
    out = []
    for d, r in _roofed_rooms(items):
        if _item_story(d) != story:
            continue
        p = base
        rp = d.get('roof_pitch')
        if rp not in (None, '', 0, 0.0):
            try:
                p = float(rp)
            except (TypeError, ValueError):
                p = base
        out.append((r[0], r[1], r[2], r[3], p if p >= 0.01 else base))
    return out


def _qa_uncovered_rects(low, up):
    """Rectangles of the union of low outside the union of up (grid merge)."""
    xs = sorted({v for r in low + up for v in (r[0], r[2])})
    ys = sorted({v for r in low + up for v in (r[1], r[3])})
    cells = {}
    for i in range(len(xs) - 1):
        cx = (xs[i] + xs[i + 1]) / 2.0
        for j in range(len(ys) - 1):
            cy = (ys[j] + ys[j + 1]) / 2.0
            inl = any(r[0] <= cx <= r[2] and r[1] <= cy <= r[3] for r in low)
            inu = any(r[0] <= cx <= r[2] and r[1] <= cy <= r[3] for r in up)
            if inl and not inu:
                cells[(i, j)] = [xs[i], ys[j], xs[i + 1], ys[j + 1]]
    cols = {}
    for (i, j), c in sorted(cells.items()):
        cols.setdefault(i, []).append((j, c))
    strips = []
    for i, lst in cols.items():
        lst.sort()
        cur = None
        prev = None
        for j, c in lst:
            if cur is not None and prev == j - 1:
                cur[3] = c[3]
            else:
                if cur is not None:
                    strips.append(cur)
                cur = list(c)
            prev = j
        if cur is not None:
            strips.append(cur)
    strips.sort(key=lambda s: (s[1], s[3], s[0]))
    out = []
    for s in strips:
        for o in out:
            if abs(o[1] - s[1]) < 1e-6 and abs(o[3] - s[3]) < 1e-6 and abs(o[2] - s[0]) < 1e-6:
                o[2] = s[2]
                break
        else:
            out.append(list(s))
    return [tuple(o) for o in out]


def _stepped_hip_split(items, roof_pitch, eave_in):
    """Queen Anne Victorian walk (#35): rooms-only two-story Hip whose Story 1 has a
    1-story projection past the top-story footprint (the east sun bay).

    The Hip was solved from the Story-1 rooms, so the bay was roofed at the upper
    plate (open bay top below, the upper roof cantilevered over it), and the bay
    bent the straight skeleton of the L-shaped upper footprint so roof planes met
    in plan at different heights: a vertical slot in the front hip slope.

    Returns (upper_rects, [(lower_rect, [(axis, limit, keep_ge), ...]), ...]) or None.
    Only with no drawn roof pieces, a top story >= 2, and a Story-1 projection
    outside the top story that is a real room (>= 4 ft each way, >= 40 sq ft)."""
    if any(d.get('type') == 'roof' for d in items or ()):
        return None
    rooms = _roofed_rooms(items)
    if not rooms:
        return None
    top = max(_item_story(d) for d, _r in rooms)
    if top < 2:
        return None
    low = _qa_story_rects(items, 1, roof_pitch)
    up = _qa_story_rects(items, top, roof_pitch)
    if not low or not up:
        return None
    keep = []
    for r in _qa_uncovered_rects(low, up):
        w, h = r[2] - r[0], r[3] - r[1]
        if w < 48.0 or h < 48.0 or w * h < 40.0 * 144.0:
            continue
        clips = []
        for u in up:
            if min(r[3], u[3]) - max(r[1], u[1]) > 12.0:
                if abs(r[0] - u[2]) <= 1.5:
                    clips.append((0, r[0], True))
                if abs(r[2] - u[0]) <= 1.5:
                    clips.append((0, r[2], False))
            if min(r[2], u[2]) - max(r[0], u[0]) > 12.0:
                if abs(r[1] - u[3]) <= 1.5:
                    clips.append((1, r[1], True))
                if abs(r[3] - u[1]) <= 1.5:
                    clips.append((1, r[3], False))
        if clips:
            keep.append((r, clips))
    if not keep:
        return None
    return up, keep


def _stepped_lower_hip_faces(split, wall_h, roof_pitch, eave_in):
    """Lower Hip roof(s) on the Story-1 projection(s) at the Story-1 plate, cut at the
    upper-story wall they meet so the slope runs up into that wall (no overhang,
    fascia or soffit inside the upper story)."""
    out = []
    for r, clips in split[1]:
        fs = _hip_roof_faces([(r[0], r[1], r[2], r[3], float(roof_pitch or 6))],
                             float(wall_h), eave_in, 2)
        for f in fs:
            vs = [tuple(float(c) for c in v) for v in f.get('v') or ()]
            for ax, limit, keep_ge in clips:
                vs = _clip_poly_half(vs, ax, limit, keep_ge)
                if not vs:
                    break
            if len(vs) >= 3:
                g = dict(f)
                g['v'] = list(vs)
                g['_qa_lower'] = True
                out.append(g)
    return out


def _stepped_gable_split(items, wall_h, roof_pitch, eave_in):
    """Monitor Barn Residence walk (#38): rooms-only two-story Gable whose Story 2
    sits as a rectangular monitor core flanked on opposite sides by 1-story side wings.

    Returns (upper_bbox, [(wing_rect, side), ...]) where side is one of
    'west', 'east', 'north', 'south', or None when not a stepped monitor gable."""
    if any(d.get('type') == 'roof' for d in items or ()):
        return None
    rooms = _roofed_rooms(items)
    if not rooms:
        return None
    if any((d or {}).get('ridge_dir') in ('x', 'y') for d, _r in rooms):
        return None
    top = max(_item_story(d) for d, _r in rooms)
    if top < 2:
        return None
    s1_rooms = [(d, r) for d, r in rooms if _item_story(d) == 1]
    if not s1_rooms:
        return None
    if any(abs(_item_height(d, wall_h) - float(wall_h)) > 1.5 for d, _r in s1_rooms):
        return None
    low = _qa_story_rects(items, 1, roof_pitch)
    up = _qa_story_rects(items, top, roof_pitch)
    if not low or not up:
        return None
    ux0 = min(r[0] for r in up)
    uy0 = min(r[1] for r in up)
    ux1 = max(r[2] for r in up)
    uy1 = max(r[3] for r in up)
    ub = (ux0, uy0, ux1, uy1)
    ub_area = (ux1 - ux0) * (uy1 - uy0)
    if ub_area < 40.0 * 144.0:
        return None
    if _qa_uncovered_rects([ub], up):
        return None
    wings = []
    sides = set()
    for r in _qa_uncovered_rects(low, up):
        w, h = r[2] - r[0], r[3] - r[1]
        if w < 48.0 or h < 48.0 or w * h < 40.0 * 144.0:
            continue
        ov_y = min(r[3], uy1) - max(r[1], uy0)
        ov_x = min(r[2], ux1) - max(r[0], ux0)
        side = None
        if abs(r[2] - ux0) <= 1.5 and ov_y >= 0.8 * h:
            side = 'west'
        elif abs(r[0] - ux1) <= 1.5 and ov_y >= 0.8 * h:
            side = 'east'
        elif abs(r[3] - uy0) <= 1.5 and ov_x >= 0.8 * w:
            side = 'north'
        elif abs(r[1] - uy1) <= 1.5 and ov_x >= 0.8 * w:
            side = 'south'
        if side:
            wings.append((r, side))
            sides.add(side)
    if {'west', 'east'} <= sides or {'north', 'south'} <= sides:
        return ub, wings
    # English Cotswold Cottage walk (#43): a stepped 2-story gable with one or
    # more partial-width 1-story projecting bays (e.g. an L-plan 1st floor under
    # a rectangular 2nd floor) gets the main gable on the 2nd-floor box and a
    # lower shed roof on each projecting bay, instead of a full Story-1 gable
    # slicing through the 2nd floor. Full-width extensions (Saltbox, Mountain
    # Cabin Loft) keep their existing wing-roof layout.
    if wings:
        low_area = sum((r[2] - r[0]) * (r[3] - r[1]) for r in low)
        ub_w, ub_h = ux1 - ux0, uy1 - uy0
        partial = all(
            ((r[2] - r[0]) < 0.9 * ub_w if s in ('north', 'south') else (r[3] - r[1]) < 0.9 * ub_h)
            for r, s in wings
        )
        if partial and low_area > 0 and ub_area >= 0.75 * low_area:
            return ub, wings
    return None


def _stepped_lower_shed_faces(wings, items, wall_h, upper_plate_z, roof_pitch,
                              eave_in, ext_half_t, lift=2, ub=None):
    """Lower shed/lean-to roofs for 1-story side wings flanking a 2-story monitor core.

    Each wing slopes up from its outer Story-1 eave wall into the Story-2 monitor wall,
    staying below any Story-2 clerestory windows on that shared wall, with closed
    triangular end walls, fascia, and soffits."""
    out = []
    h = float(wall_h)
    e = max(0.0, float(eave_in))
    rk = _rake_overhang(e)
    fh = FASCIA_H
    ht = max(0.0, float(ext_half_t))
    base_sp = max(1.5, min(float(roof_pitch or 6.0), 3.0))

    for r, side in wings:
        x0, y0, x1, y1 = r
        run = (x1 - x0) if side in ('west', 'east') else (y1 - y0)
        if run < 12.0:
            continue
        max_z = float(upper_plate_z) - 12.0
        for wd in items or ():
            if wd.get('type') != 'window':
                continue
            if _item_story(wd) < 2 and _item_z0(wd, h) < h - 6.0:
                continue
            try:
                mx = (float(wd.get('x1', 0)) + float(wd.get('x2', 0))) / 2.0
                my = (float(wd.get('y1', 0)) + float(wd.get('y2', 0))) / 2.0
                wh = float(wd.get('height', 36.0) or 36.0)
            except (TypeError, ValueError):
                continue
            on_wall = (
                (side == 'west' and abs(mx - x1) <= 6.0 and y0 - 6.0 <= my <= y1 + 6.0)
                or (side == 'east' and abs(mx - x0) <= 6.0 and y0 - 6.0 <= my <= y1 + 6.0)
                or (side == 'north' and abs(my - y1) <= 6.0 and x0 - 6.0 <= mx <= x1 + 6.0)
                or (side == 'south' and abs(my - y0) <= 6.0 and x0 - 6.0 <= mx <= x1 + 6.0)
            )
            if on_wall:
                z0 = _item_z0(wd, h)
                sill_z = z0 + 80.0 - wh
                max_z = min(max_z, sill_z - 6.0)
        sp = base_sp
        if max_z > h + 6.0:
            sp = min(sp, max(1.0, (max_z - h) / run * 12.0))
        s = sp / 12.0
        z_hi = h + run * s
        z_eave = h - e * s

        wfaces = []
        if side == 'west':
            xe = x0 - e
            _add(wfaces, [(xe, y0 - rk, z_eave), (x1, y0 - rk, z_hi),
                          (x1, y1 + rk, z_hi), (xe, y1 + rk, z_eave)], 'roof', lift)
            _add(wfaces, [(xe, y0 - rk, z_eave - fh), (xe, y1 + rk, z_eave - fh),
                          (xe, y1 + rk, z_eave), (xe, y0 - rk, z_eave)], 'fascia', lift)
            _add(wfaces, [(xe, y0 - rk, z_eave), (x0, y0 - rk, z_eave),
                          (x0, y1 + rk, z_eave), (xe, y1 + rk, z_eave)], 'soffit', lift)
            _add(wfaces, [(xe, y0 - rk, z_eave - fh), (x1, y0 - rk, z_hi - fh),
                          (x1, y0 - rk, z_hi), (xe, y0 - rk, z_eave)], 'fascia', lift)
            _add(wfaces, [(xe, y1 + rk, z_eave), (x1, y1 + rk, z_hi),
                          (x1, y1 + rk, z_hi - fh), (xe, y1 + rk, z_eave - fh)], 'fascia', lift)
            _add(wfaces, [(xe, y0 - rk, z_eave - fh), (xe, y0, z_eave - fh),
                          (x1, y0, z_hi - fh), (x1, y0 - rk, z_hi - fh)], 'soffit', lift)
            _add(wfaces, [(xe, y1, z_eave - fh), (xe, y1 + rk, z_eave - fh),
                          (x1, y1 + rk, z_hi - fh), (x1, y1, z_hi - fh)], 'soffit', lift)
            _add(wfaces, [(x0 - ht, y0 - ht, h), (x1, y0 - ht, z_hi),
                          (x1, y0 - ht, h)], 'gable', lift)
            _add(wfaces, [(x0 - ht, y1 + ht, h), (x1, y1 + ht, h),
                          (x1, y1 + ht, z_hi)], 'gable', lift)
        elif side == 'east':
            xe = x1 + e
            _add(wfaces, [(x0, y0 - rk, z_hi), (xe, y0 - rk, z_eave),
                          (xe, y1 + rk, z_eave), (x0, y1 + rk, z_hi)], 'roof', lift)
            _add(wfaces, [(xe, y1 + rk, z_eave - fh), (xe, y0 - rk, z_eave - fh),
                          (xe, y0 - rk, z_eave), (xe, y1 + rk, z_eave)], 'fascia', lift)
            _add(wfaces, [(x1, y0 - rk, z_eave), (xe, y0 - rk, z_eave),
                          (xe, y1 + rk, z_eave), (x1, y1 + rk, z_eave)], 'soffit', lift)
            _add(wfaces, [(x0, y0 - rk, z_hi - fh), (xe, y0 - rk, z_eave - fh),
                          (xe, y0 - rk, z_eave), (x0, y0 - rk, z_hi)], 'fascia', lift)
            _add(wfaces, [(x0, y1 + rk, z_hi), (xe, y1 + rk, z_eave),
                          (xe, y1 + rk, z_eave - fh), (x0, y1 + rk, z_hi - fh)], 'fascia', lift)
            _add(wfaces, [(x0, y0 - rk, z_hi - fh), (x0, y0, z_hi - fh),
                          (xe, y0, z_eave - fh), (xe, y0 - rk, z_eave - fh)], 'soffit', lift)
            _add(wfaces, [(x0, y1, z_hi - fh), (x0, y1 + rk, z_hi - fh),
                          (xe, y1 + rk, z_eave - fh), (xe, y1, z_eave - fh)], 'soffit', lift)
            _add(wfaces, [(x0, y0 - ht, h), (x0, y0 - ht, z_hi),
                          (x1 + ht, y0 - ht, h)], 'gable', lift)
            _add(wfaces, [(x0, y1 + ht, h), (x1 + ht, y1 + ht, h),
                          (x0, y1 + ht, z_hi)], 'gable', lift)
        elif side == 'north':
            ye = y0 - e
            _add(wfaces, [(x0 - rk, ye, z_eave), (x1 + rk, ye, z_eave),
                          (x1 + rk, y1, z_hi), (x0 - rk, y1, z_hi)], 'roof', lift)
            _add(wfaces, [(x0 - rk, ye, z_eave - fh), (x1 + rk, ye, z_eave - fh),
                          (x1 + rk, ye, z_eave), (x0 - rk, ye, z_eave)], 'fascia', lift)
            _add(wfaces, [(x0 - rk, ye, z_eave), (x1 + rk, ye, z_eave),
                          (x1 + rk, y0, z_eave), (x0 - rk, y0, z_eave)], 'soffit', lift)
            _add(wfaces, [(x0 - rk, ye, z_eave - fh), (x0 - rk, y1, z_hi - fh),
                          (x0 - rk, y1, z_hi), (x0 - rk, ye, z_eave)], 'fascia', lift)
            _add(wfaces, [(x1 + rk, ye, z_eave), (x1 + rk, y1, z_hi),
                          (x1 + rk, y1, z_hi - fh), (x1 + rk, ye, z_eave - fh)], 'fascia', lift)
            _add(wfaces, [(x0 - ht, y0 - ht, h), (x0 - ht, y1, h),
                          (x0 - ht, y1, z_hi)], 'gable', lift)
            _add(wfaces, [(x1 + ht, y0 - ht, h), (x1 + ht, y1, z_hi),
                          (x1 + ht, y1, h)], 'gable', lift)
        elif side == 'south':
            rk_w = 0.0 if (ub is not None and x0 > ub[0] + 12.0) else rk
            rk_e = 0.0 if (ub is not None and x1 < ub[2] - 12.0) else rk
            ye = y1 + e
            _add(wfaces, [(x0 - rk_w, y0, z_hi), (x1 + rk_e, y0, z_hi),
                          (x1 + rk_e, ye, z_eave), (x0 - rk_w, ye, z_eave)], 'roof', lift)
            _add(wfaces, [(x1 + rk_e, ye, z_eave - fh), (x0 - rk_w, ye, z_eave - fh),
                          (x0 - rk_w, ye, z_eave), (x1 + rk_e, ye, z_eave)], 'fascia', lift)
            _add(wfaces, [(x0 - rk_w, y1, z_eave), (x1 + rk_e, y1, z_eave),
                          (x1 + rk_e, ye, z_eave), (x0 - rk_w, ye, z_eave)], 'soffit', lift)
            _add(wfaces, [(x0 - rk_w, y0, z_hi - fh), (x0 - rk_w, ye, z_eave - fh),
                          (x0 - rk_w, ye, z_eave), (x0 - rk_w, y0, z_hi)], 'fascia', lift)
            _add(wfaces, [(x1 + rk_e, y0, z_hi), (x1 + rk_e, ye, z_eave),
                          (x1 + rk_e, ye, z_eave - fh), (x1 + rk_e, y0, z_hi - fh)], 'fascia', lift)
            _add(wfaces, [(x0 - ht, y0, h), (x0 - ht, y1 + ht, h),
                          (x0 - ht, y0, z_hi)], 'gable', lift)
            _add(wfaces, [(x1 + ht, y0, h), (x1 + ht, y0, z_hi),
                          (x1 + ht, y1 + ht, h)], 'gable', lift)
        for f in wfaces:
            if f.get('m') == 'roof':
                f['pitch'] = sp
            f['_mon_lower'] = True
        out.extend(wfaces)
    return out




def _hip_room_rects(items, pitch):
    """Story-1 rooms as (x0, y0, x1, y1, pitch). A deck is not a roof."""
    try:
        base = float(pitch)
    except (TypeError, ValueError):
        base = 4.0
    if base < 0.01:
        base = 4.0
    rects = []
    for d in items or []:
        if d.get('type') != 'room' or _item_story(d) != 1:
            continue
        if __import__("takeoff_rules").label_is_deck(d.get('label', '')):
            continue
        if __import__("takeoff_rules").stored_kind(d) in ('Deck', 'Porch', 'Patio'):
            continue
        try:
            x = float(d.get('x', 0))
            y = float(d.get('y', 0))
            w = float(d.get('w', 0))
            h = float(d.get('h', 0))
        except (TypeError, ValueError):
            continue
        if w < 1.0 or h < 1.0:
            continue
        p = base
        rp = d.get('roof_pitch')
        if rp not in (None, '', 0, 0.0):
            try:
                p = float(rp)
            except (TypeError, ValueError):
                p = base
        if p < 0.01:
            p = base
        rects.append((x, y, x + w, y + h, p))
    return rects


def _hip_roof_faces(rects, plate, eave, lift):
    """Hip sheathing from room rectangles. Empty when the outline will not trace."""
    roofs, _pieces = _hip_solve(rects, plate, eave)
    faces = []
    _hip_emit(faces, roofs, lift)
    return faces


def _roof_hip_box(minx, miny, maxx, maxy, W, D, h, pitch, e, lift):
    """Last resort when the room outline will not trace. Ridge runs the depth."""
    faces = []
    drop = e * (pitch / 12.0)
    ze = h - drop
    midx, midy = (minx + maxx) / 2, (miny + maxy) / 2
    inset = min(W / 2, D / 2)
    rz = h + (W / 2) * (pitch / 12.0)
    r0 = (midx, miny + inset, rz)
    r1 = (midx, maxy - inset, rz)
    _add(faces, [(minx - e, miny - e, ze), (minx - e, maxy + e, ze), r1, r0], 'roof', lift)
    _add(faces, [(maxx + e, miny - e, ze), r0, r1, (maxx + e, maxy + e, ze)], 'roof', lift)
    _add(faces, [(minx - e, miny - e, ze), r0, (maxx + e, miny - e, ze)], 'roof', lift)
    _add(faces, [(minx - e, maxy + e, ze), (maxx + e, maxy + e, ze), r1], 'roof', lift)
    for x in (minx - e, maxx + e):
        _add(faces, [(x, miny - e, ze - 8), (x, maxy + e, ze - 8),
                     (x, maxy + e, ze), (x, miny - e, ze)], 'fascia', lift)
    for y in (miny - e, maxy + e):
        _add(faces, [(minx - e, y, ze - 8), (maxx + e, y, ze - 8),
                     (maxx + e, y, ze), (minx - e, y, ze)], 'fascia', lift)
    for f in faces:
        if f.get('m') == 'roof':
            f['pitch'] = float(pitch)
    return faces


def _roof_hip(minx, miny, maxx, maxy, W, D, h, pitch, e, lift):
    faces = _hip_roof_faces([(minx, miny, maxx, maxy, pitch)], h, e, lift)
    if any(f.get('m') == 'roof' for f in faces):
        return faces
    return _roof_hip_box(minx, miny, maxx, maxy, W, D, h, pitch, e, lift)


def _roof_shed(minx, miny, maxx, maxy, W, D, h, pitch, e, lift):
    """One plane rising across the short side of the rectangle, low eave at the front
    (min x or min y). Hillside walk (Dec 16): it used to rise along x on any rectangle
    (a long wing went up the long way) and left the high wall and the two side
    triangles open, so the roof floated over open rooms; those are now closed in."""
    faces = []
    along_y = (maxx - minx) <= (maxy - miny)  # the slope runs across the short side
    s = pitch / 12.0
    if along_y:
        rise = (maxx - minx) * s
        ze, zh = h - e * s, h + rise
        zt = zh + e * s
        _add(faces, [(minx - e, miny - e, ze), (maxx + e, miny - e, zt),
                     (maxx + e, maxy + e, zt), (minx - e, maxy + e, ze)],
             'roof', lift)
        _add(faces, [(minx - e, miny - e, ze - 8), (minx - e, maxy + e, ze - 8),
                     (minx - e, maxy + e, ze), (minx - e, miny - e, ze)], 'fascia', lift)
        _add(faces, [(maxx, miny, h), (maxx, maxy, h), (maxx, maxy, zh), (maxx, miny, zh)],
             'gable', lift)
        _add(faces, [(minx, miny, h), (maxx, miny, h), (maxx, miny, zh)], 'gable', lift)
        _add(faces, [(minx, maxy, h), (maxx, maxy, zh), (maxx, maxy, h)], 'gable', lift)
    else:
        rise = (maxy - miny) * s
        ze, zh = h - e * s, h + rise
        zt = zh + e * s
        _add(faces, [(minx - e, miny - e, ze), (maxx + e, miny - e, ze),
                     (maxx + e, maxy + e, zt), (minx - e, maxy + e, zt)],
             'roof', lift)
        _add(faces, [(minx - e, miny - e, ze - 8), (maxx + e, miny - e, ze - 8),
                     (maxx + e, miny - e, ze), (minx - e, miny - e, ze)], 'fascia', lift)
        _add(faces, [(minx, maxy, h), (minx, maxy, zh), (maxx, maxy, zh), (maxx, maxy, h)],
             'gable', lift)
        _add(faces, [(minx, miny, h), (minx, maxy, zh), (minx, maxy, h)], 'gable', lift)
        _add(faces, [(maxx, miny, h), (maxx, maxy, h), (maxx, maxy, zh)], 'gable', lift)
    return faces


def _gambrel_rake_kit(faces, ends, prof, eave_edges, e, ze, lift, along_y, plate_z=None):
    """Dutch Colonial owner catch (Dec 17, 2026) + Batch 48 flared-eave update:
    gambrel gable ends get the gable rake kit -- the roof runs past the end wall by
    the rake overhang, with 4 fly-rafter rake boards (steep lower + shallow upper,
    both sides) from the wall plate to the ridge, sloped rake soffits under them,
    and flared eave fascia / soffit returns across the eave overhang."""
    fascia_h = FASCIA_H
    h_plate = float(plate_z) if plate_z is not None else float(prof[0][1])

    def P(sv, a, z):
        return (sv, a, z) if along_y else (a, sv, z)

    for a_wall, a_out in ends:
        if abs(a_out - a_wall) < 0.5:
            continue
        for (sa, za), (sb, zb) in zip(prof, prof[1:]):
            if abs(sb - sa) < 0.5:
                continue
            _add(faces, [P(sa, a_out, za - fascia_h), P(sb, a_out, zb - fascia_h),
                         P(sb, a_out, zb), P(sa, a_out, za)], 'fascia', lift)
            faces[-1]['part'] = 'rake_fascia'
            faces[-1]['fly_rafter'] = True
            _add(faces, [P(sa, a_wall, za - fascia_h), P(sb, a_wall, zb - fascia_h),
                         P(sb, a_out, zb - fascia_h), P(sa, a_out, za - fascia_h)],
                 'soffit', lift)
            faces[-1]['part'] = 'rake_soffit'
        # Flared eave overhang rake return + eave fascia return + wall-line cheek
        for s_e, s_w in eave_edges:
            lo_a, hi_a = min(a_wall, a_out), max(a_wall, a_out)
            _add(faces, [P(s_e, lo_a, ze - fascia_h), P(s_e, hi_a, ze - fascia_h),
                         P(s_e, hi_a, ze), P(s_e, lo_a, ze)], 'fascia', lift)
            faces[-1]['part'] = 'rake_fascia'
            if abs(s_e - s_w) >= 0.5:
                _add(faces, [P(s_e, a_out, ze - fascia_h), P(s_w, a_out, h_plate - fascia_h),
                             P(s_w, a_out, h_plate), P(s_e, a_out, ze)], 'fascia', lift)
                faces[-1]['part'] = 'rake_fascia'
                _add(faces, [P(s_e, a_wall, ze - fascia_h), P(s_w, a_wall, h_plate - fascia_h),
                             P(s_w, a_out, h_plate - fascia_h), P(s_e, a_out, ze - fascia_h)],
                     'soffit', lift)
                faces[-1]['part'] = 'eave_soffit'
            z_w = h_plate - fascia_h
            if z_w <= ze:
                cheek = [P(s_e, a_wall, ze - fascia_h), P(s_w, a_wall, z_w),
                         P(s_w, a_wall, ze), P(s_e, a_wall, ze)]
            else:
                sc = s_e + (s_w - s_e) * fascia_h / max(z_w - (ze - fascia_h), 1e-6)
                cheek = [P(s_e, a_wall, ze - fascia_h), P(sc, a_wall, ze),
                         P(s_e, a_wall, ze)]
            _add(faces, cheek, 'fascia', lift)
            faces[-1]['part'] = 'rake_fascia'


def _roof_gambrel(minx, miny, maxx, maxy, W, D, h, pitch, e, lift, along_y=True,
                  rakes=(True, True)):
    """Steep lower slope, shallow upper slope, with a flared/kicked eave overhang
    (Batch 48: steep lower slope terminates at the wall plate h and flares out at
    <= 3.5/12 across the eave overhang so eaves/fascia stay cleanly above wall
    windows and framing rafters seat on the wall plate instead of plunging past it)."""
    faces = []
    steep = min(16.0, pitch + 6.0) / 12.0
    shallow = max(3.0, pitch * 0.55) / 12.0
    eave_slope = min(shallow, 3.5 / 12.0)
    along_y = bool(along_y)
    r = _rake_overhang(e) if e >= 1 else 0.0
    rk0 = r if (rakes is None or rakes[0]) else 0.0
    rk1 = r if (rakes is None or rakes[1]) else 0.0
    if along_y:
        run = W / 2
        b = run * 0.42
        z_b = h + b * steep
        rz = z_b + (run - b) * shallow
        midx = (minx + maxx) / 2
        xl, xr = minx + b, maxx - b
        ze = h - e * eave_slope
        y0, y1 = miny - rk0, maxy + rk1
        if e > 0.5:
            _add(faces, [(minx - e, y0, ze), (minx - e, y1, ze),
                         (minx, y1, h), (minx, y0, h)], 'roof', lift)
            faces[-1]['part'] = 'eave_skirt'
        _add(faces, [(minx, y0, h), (minx, y1, h),
                     (xl, y1, z_b), (xl, y0, z_b)], 'roof', lift)
        _add(faces, [(xl, y0, z_b), (xl, y1, z_b),
                     (midx, y1, rz), (midx, y0, rz)], 'roof', lift)
        if e > 0.5:
            _add(faces, [(maxx + e, y0, ze), (maxx + e, y1, ze),
                         (maxx, y1, h), (maxx, y0, h)], 'roof', lift)
            faces[-1]['part'] = 'eave_skirt'
        _add(faces, [(maxx, y0, h), (maxx, y1, h),
                     (xr, y1, z_b), (xr, y0, z_b)], 'roof', lift)
        _add(faces, [(xr, y0, z_b), (xr, y1, z_b),
                     (midx, y1, rz), (midx, y0, rz)], 'roof', lift)
        _add(faces, [(minx, miny, h), (xl, miny, z_b), (midx, miny, rz),
                     (xr, miny, z_b), (maxx, miny, h)], 'gable', lift)
        _add(faces, [(minx, maxy, h), (maxx, maxy, h), (xr, maxy, z_b),
                     (midx, maxy, rz), (xl, maxy, z_b)], 'gable', lift)
        _eave_kit(faces, minx, miny, maxx, maxy, e, ze, h, lift, True)
        ends = ([(miny, y0)] if rk0 >= 0.5 else []) + ([(maxy, y1)] if rk1 >= 0.5 else [])
        _gambrel_rake_kit(faces, ends,
                          [(minx, h), (xl, z_b), (midx, rz), (xr, z_b), (maxx, h)],
                          [(minx - e, minx), (maxx + e, maxx)], e, ze, lift, True, plate_z=h)
    else:
        run = D / 2
        b = run * 0.42
        z_b = h + b * steep
        rz = z_b + (run - b) * shallow
        midy = (miny + maxy) / 2
        yb, yt = miny + b, maxy - b
        ze = h - e * eave_slope
        x0, x1 = minx - rk0, maxx + rk1
        if e > 0.5:
            _add(faces, [(x0, miny - e, ze), (x1, miny - e, ze),
                         (x1, miny, h), (x0, miny, h)], 'roof', lift)
            faces[-1]['part'] = 'eave_skirt'
        _add(faces, [(x0, miny, h), (x1, miny, h),
                     (x1, yb, z_b), (x0, yb, z_b)], 'roof', lift)
        _add(faces, [(x0, yb, z_b), (x1, yb, z_b),
                     (x1, midy, rz), (x0, midy, rz)], 'roof', lift)
        if e > 0.5:
            _add(faces, [(x0, maxy + e, ze), (x1, maxy + e, ze),
                         (x1, maxy, h), (x0, maxy, h)], 'roof', lift)
            faces[-1]['part'] = 'eave_skirt'
        _add(faces, [(x0, maxy, h), (x1, maxy, h),
                     (x1, yt, z_b), (x0, yt, z_b)], 'roof', lift)
        _add(faces, [(x0, yt, z_b), (x0, midy, rz),
                     (x1, midy, rz), (x1, yt, z_b)], 'roof', lift)
        _add(faces, [(minx, miny, h), (minx, yb, z_b), (minx, midy, rz),
                     (minx, yt, z_b), (minx, maxy, h)], 'gable', lift)
        _add(faces, [(maxx, miny, h), (maxx, maxy, h), (maxx, yt, z_b),
                     (maxx, midy, rz), (maxx, yb, z_b)], 'gable', lift)
        _eave_kit(faces, minx, miny, maxx, maxy, e, ze, h, lift, False)
        ends = ([(minx, x0)] if rk0 >= 0.5 else []) + ([(maxx, x1)] if rk1 >= 0.5 else [])
        _gambrel_rake_kit(faces, ends,
                          [(miny, h), (yb, z_b), (midy, rz), (yt, z_b), (maxy, h)],
                          [(miny - e, miny), (maxy + e, maxy)], e, ze, lift, False, plate_z=h)
    return faces


def _roof_mansard(minx, miny, maxx, maxy, W, D, h, pitch, e, lift):
    """Steep skirt around a flat deck.

    The skirt is at least 18/12 so it reads as a mansard. On a wide plan
    the horizontal run shrinks and the skirt stays about one story tall.
    """
    faces = []
    skirt = max(float(pitch), 18.0) / 12.0
    max_rise = max(float(h) * 0.90, 36.0)
    inset = min(min(W, D) * 0.20, max_rise / skirt)
    inset = max(inset, 8.0)
    rise = inset * skirt
    z1 = h + rise
    ix0, ix1 = minx + inset, maxx - inset
    iy0, iy1 = miny + inset, maxy - inset
    ox0, ox1 = minx - e * 0.35, maxx + e * 0.35
    oy0, oy1 = miny - e * 0.35, maxy + e * 0.35
    _add(faces, [(ox0, oy0, h), (ox1, oy0, h), (ix1, iy0, z1), (ix0, iy0, z1)], 'roof', lift)
    _add(faces, [(ox0, oy1, h), (ix0, iy1, z1), (ix1, iy1, z1), (ox1, oy1, h)], 'roof', lift)
    _add(faces, [(ox0, oy0, h), (ix0, iy0, z1), (ix0, iy1, z1), (ox0, oy1, h)], 'roof', lift)
    _add(faces, [(ox1, oy0, h), (ox1, oy1, h), (ix1, iy1, z1), (ix1, iy0, z1)], 'roof', lift)
    _add(faces, [(ix0, iy0, z1), (ix1, iy0, z1), (ix1, iy1, z1), (ix0, iy1, z1)], 'roof', lift)
    return faces


def _roof_flat(minx, miny, maxx, maxy, h, lift):
    faces = []
    z = h + 6
    _add(faces, [(minx, miny, z), (maxx, miny, z), (maxx, maxy, z), (minx, maxy, z)],
         'roof', lift)
    t, ph = 5.0, 16.0
    # Parapet on the four edges.
    bands = (
        [(minx - t, miny - t), (maxx + t, miny - t), (maxx + t, miny), (minx - t, miny)],
        [(minx - t, maxy), (maxx + t, maxy), (maxx + t, maxy + t), (minx - t, maxy + t)],
        [(minx - t, miny), (minx, miny), (minx, maxy), (minx - t, maxy)],
        [(maxx, miny), (maxx + t, miny), (maxx + t, maxy), (maxx, maxy)],
    )
    for pts in bands:
        _prism(faces, pts, h, h + ph, 'parapet', lift)
    return faces


# ── foundation, floors, framing, fixtures ─────────────────────────────────────


# ── Takeoff framing layout (CQ-21 Batch 4: 3D matches the takeoff) ────────────
class framing_layout:  # noqa: N801  (a namespace, used as a module)
    """One source per framing quantity. The 3D framing asks these for its members.

    Every count, size and spacing comes from the estimator's own named rule
    functions (MaterialEstimator._joist_span_bay, _floor_beam_lines,
    _add_cantilever, _grid_post_points, _deck_beam_from_table,
    _deck_posts_per_beam, code_tables.min_deck_joist / blocking_rows_required,
    roof_hardware_data.truss_stations_in, ...). Nothing here sets a rule of its
    own, so a rule change in the estimator (Batch 3, IRC 2024 tables) moves the
    3D model with it; only the short glue that turns counts into plan
    positions lives here. Lives in viewer3d (not a new module) so packaging
    allow-lists need no change. The settings object is the estimator's
    EstimatorSettings; None reads the estimator defaults.
    """

    # 3D foundation key for each Materials-page foundation (CQ-06: the takeoff's
    # choice is the one source). basement and grade stay 3D-only overrides.
    FOUNDATION_3D = {
        'posts': 'piers',
        'footer_block': 'crawl',
        'slab': 'slab',
        'concrete_wall': 'poured',
    }
    FOUNDATION_FROM_3D = {'piers': 'posts', 'crawl': 'footer_block', 'slab': 'slab',
                          'poured': 'concrete_wall'}
    OVERRIDE_3D_ONLY = ('basement', 'grade')

    _EST = None


    @staticmethod
    def _est():
        if framing_layout._EST is None:
            from estimator import MaterialEstimator
            framing_layout._EST = MaterialEstimator()
        return framing_layout._EST


    @staticmethod
    def settings_or_default(s=None):
        if s is not None:
            return s
        from estimator import EstimatorSettings
        return EstimatorSettings()


    @staticmethod
    def _f(v, default=0.0):
        try:
            return float(v)
        except (TypeError, ValueError):
            return float(default)


    # ── Foundation and grade (CQ-03, CQ-05, CQ-06) ────────────────────────────

    @staticmethod
    def foundation_kind(s=None) -> str:
        """3D foundation key from the estimator's foundation_type."""
        s = framing_layout.settings_or_default(s)
        return framing_layout.FOUNDATION_3D.get(str(getattr(s, 'foundation_type', '') or ''), 'slab')


    @staticmethod
    def resolve_foundation(s=None, saved=None, has_basement=False) -> str:
        """The foundation the 3D model draws. The Materials page wins (CQ-06);
        a saved 3D key only counts when it is a 3D-only kind (basement, grade)."""
        if saved in framing_layout.OVERRIDE_3D_ONLY:
            return saved
        if has_basement and saved is None:
            return 'basement'
        return framing_layout.foundation_kind(s)


    @staticmethod
    def crawl_height_in(s=None) -> float:
        s = framing_layout.settings_or_default(s)
        return max(0.0, framing_layout._f(getattr(s, 'crawl_space_ht_in', 30.0), 30.0))


    @staticmethod
    def post_height_in(s=None) -> float:
        """Posts above grade (EstimatorSettings.post_height_ft, the takeoff's)."""
        s = framing_layout.settings_or_default(s)
        return max(0.0, framing_layout._f(getattr(s, 'post_height_ft', 3.0), 3.0) * 12.0)


    @staticmethod
    def deck_height_in(s=None) -> float:
        """Deck surface above grade as the takeoff sizes deck and cover posts
        (_calc_house_deck: height_ft = post_height_ft; cover deck_h = height*12)."""
        return framing_layout.post_height_in(s)


    _GRADE_FIXED = {'poured': -32.0, 'grade': -0.6}


    @staticmethod
    def ridge_along_y(w, h) -> bool:
        from estimator import MaterialEstimator
        return MaterialEstimator.ridge_along_y(w, h)

    @staticmethod
    def grade_z(kind, s=None) -> float:
        """Ground level under the first floor (z = 0 is the finished floor).
        Crawl: the crawl height is finish grade to the BOTTOM of the joists
        (IRC 2024 R304.1 clearance; GC-check-B4 B4-3), so grade sits the floor
        depth lower, from B3's code_checks_irc.first_floor_above_grade_in.
        Piers read the post height. Defaults: crawl -(30 + floor), piers -36."""
        if kind == 'crawl':
            from dataclasses import replace as _rep
            from code_checks_irc import first_floor_above_grade_in
            s = framing_layout.settings_or_default(s)
            try:
                s2 = _rep(s, foundation_type='footer_block')
            except TypeError:
                s2 = s
            return -float(first_floor_above_grade_in(s2))
        if kind == 'piers':
            return -framing_layout.post_height_in(s)
        return framing_layout._GRADE_FIXED.get(kind, -6.15)


    # ── Floor framing (CQ-09, GC-A10, GC-A11, CQ-14) ──────────────────────────

    @staticmethod
    def floor_system(s=None) -> str:
        """'2x10' | '2x12' | 'tji' | 'floor_truss' | '' (estimator key)."""
        from estimator import MaterialEstimator
        return MaterialEstimator._floor_system_key(framing_layout.settings_or_default(s))


    @staticmethod
    def joist_depth_in(size, default=9.25) -> float:
        from estimator import MaterialEstimator
        return float(MaterialEstimator._JOIST_DEPTH_IN.get(str(size or '').lower(), default))


    @staticmethod
    def floor_depth_in(system, s=None) -> float:
        """Depth of the floor members the takeoff lists. TJI stays 9.5 in and a
        floor truss 16 in: the takeoff says 'size by manufacturer' (GC-A48)."""
        if system == 'tji':
            return 9.5
        if system == 'floor_truss':
            return 16.0
        if system in ('2x10', '2x12'):
            return framing_layout.joist_depth_in(system)
        s = framing_layout.settings_or_default(s)
        return framing_layout.joist_depth_in(getattr(s, 'joist_size', '2x10'))


    @staticmethod
    def house_floor_regions(items, s=None):
        """First-floor joist regions exactly as the takeoff picks them:
        drawn joist fills under the house, plus one region for conditioned
        rooms with none (estimator.calculate, 'Floor framing' block)."""
        s = framing_layout.settings_or_default(s)
        est = framing_layout._est()
        rooms = [d for d in items if d.get('type') == 'room']
        walls = [d for d in items if d.get('type') == 'wall']
        fills = [d for d in items if d.get('type') == 'joist_fill']
        classify = str(getattr(s, 'building_type', 'building')) == 'building'
        if not classify:
            return list(fills), []
        model = est._building_model(rooms, walls, classify, est._stories_count(s))
        open_rooms = model['open_rooms']
        deck_jf = [jf for jf in fills if est._center_inside(jf, open_rooms)]
        deck_ids = {id(jf) for jf in deck_jf}
        house_jf = [jf for jf in fills if id(jf) not in deck_ids]
        bare = [r for r in model['ground_cond']
                if not any(est._rects_overlap(r, jf) for jf in house_jf)]
        for reg in est._regions_for_rooms(bare):
            house_jf.append(dict(reg, type='joist_fill', direction='h', _auto=True))
        return house_jf, deck_jf


    @staticmethod
    def roof_groups(items, s=None):
        """Roof framing boxes as the takeoff frames them (estimator.calculate,
        'want_roof' + _calc_roof): one per roof mass (house, garage) when
        _roof_masses finds them, else one over the footprint rooms. A stick hip
        uses the drawn roof piece over that group (_drawn_roof_item) as its box.
        Each: {'box': (x0, y0, x1, y1) in, 'run_ft', 'hip'}. Empty when the plan
        has no drawn rooms (the takeoff then frames the size rows; GC-A17/A19)."""
        s = framing_layout.settings_or_default(s)
        est = framing_layout._est()
        rooms = [d for d in items if d.get('type') == 'room']
        if not rooms:
            return []
        walls = [d for d in items if d.get('type') == 'wall']
        classify = str(getattr(s, 'building_type', 'building')) == 'building'
        model = est._building_model(rooms, walls, classify, est._stories_count(s))
        foot = model['foot_rooms']
        if not foot:
            return []
        masses = est._roof_masses(foot, classify)
        groups = [foot] if len(masses) <= 1 else [[m] for m in masses]
        roofs = [d for d in items if d.get('type') == 'roof']
        hip = bool(est._stick_roof_is_hip(s, roofs))
        out = []
        for g in groups:
            span_ft, _eave_ft = est._plan_span(g)
            bxs = [est._box(r) for r in g]
            box = (min(b[0] for b in bxs), min(b[1] for b in bxs),
                   max(b[2] for b in bxs), max(b[3] for b in bxs))
            run_ft = span_ft / 2.0
            drawn = est._drawn_roof_run(g, roofs)
            if drawn:
                run_ft = float(drawn[0])
            if hip:
                rf = est._drawn_roof_item(g, roofs)
                if rf is not None:
                    b = est._box(rf)
                    if b[2] - b[0] > 12 and b[3] - b[1] > 12:
                        box = tuple(float(v) for v in b)
            out.append({'box': box, 'run_ft': run_ft, 'hip': hip})
        return out

    @staticmethod
    def roof_room_groups(items, s=None):
        """The room groups the takeoff frames one roof over (_calc_roof per
        mass, or one over the footprint rooms)."""
        s = framing_layout.settings_or_default(s)
        est = framing_layout._est()
        rooms = [d for d in items if d.get('type') == 'room']
        if not rooms:
            return []
        walls = [d for d in items if d.get('type') == 'wall']
        classify = str(getattr(s, 'building_type', 'building')) == 'building'
        model = est._building_model(rooms, walls, classify, est._stories_count(s))
        foot = model['foot_rooms']
        if not foot:
            return []
        masses = est._roof_masses(foot, classify)
        return [foot] if len(masses) <= 1 else [[m] for m in masses]

    @staticmethod
    def ceiling_joist_lines(items, s=None):
        """Stick ceiling joists as the takeoff lists them
        (_add_stick_ceiling_and_ties via _ceiling_joist_jobs): per job a box,
        the axis (along_y: joists span X at stations along Y), the station
        offsets and the half-span lap. Each line is two lapped boards.
        Empty for trusses or a global cathedral ceiling."""
        s = framing_layout.settings_or_default(s)
        if _roof_hw.normalize_roof_framing(getattr(s, 'roof_framing', None)) != 'stick':
            return []
        if bool(getattr(s, 'cathedral_ceiling', False)):
            return []
        from roof_hardware_data import truss_stations_in
        from estimator import (CEILING_JOIST_LAP_PAST_CENTER_FT,
                               ceiling_joist_single_stock_ft)
        est = framing_layout._est()
        r_sp = float(getattr(s, 'rafter_spacing', 16) or 16)
        out = []
        for g in framing_layout.roof_room_groups(items, s):
            span_ft, eave_ft = est._plan_span(g)
            bxs = [est._box(r) for r in g]
            gbox = (min(b[0] for b in bxs), min(b[1] for b in bxs),
                    max(b[2] for b in bxs), max(b[3] for b in bxs))
            for j_span, j_eave, r in est._ceiling_joist_jobs(g, span_ft, eave_ft):
                box = tuple(float(v) for v in (est._box(r) if r is not None else gbox))
                bw, bh = box[2] - box[0], box[3] - box[1]
                along_y = abs(bw - j_span * 12.0) <= abs(bh - j_span * 12.0)
                out.append({'box': box, 'along_y': along_y,
                            'offsets': truss_stations_in(j_eave * 12.0, r_sp),
                            'lap': float(CEILING_JOIST_LAP_PAST_CENTER_FT) * 12.0,
                            'single': ceiling_joist_single_stock_ft(j_span) is not None})
        return out

    @staticmethod
    def pier_points(items, s=None):
        """The takeoff's post grid under the house floor (the floor regions of
        house_floor_regions, _grid_post_points each; a shared edge point is one
        post). Plan inches."""
        s = framing_layout.settings_or_default(s)
        est = framing_layout._est()
        house_jf, _deck = framing_layout.house_floor_regions(items, s)
        pts = set()
        for jf in house_jf:
            pts |= est._grid_post_points(jf, s)
        return sorted(pts)

    @staticmethod
    def hip_layout(box, run_ft, s=None):
        """Stick hip members over one box exactly as _calc_hip_rafters counts
        them. Offsets in inches: 'commons' along the ridge from its start (both
        sides), 'kings' (2, or 4 on a square), 'jacks' distances from each
        corner (8 members per distance), W/L the short/long sides, ridge L - W."""
        s = framing_layout.settings_or_default(s)
        r_sp = float(getattr(s, 'rafter_spacing', 16) or 16)
        x0, y0, x1, y1 = box
        W_ft = min(x1 - x0, y1 - y0) / 12.0
        L_ft = max(x1 - x0, y1 - y0) / 12.0
        run = float(run_ft) if run_ft else W_ft / 2.0
        ridge_ft = max(0.0, L_ft - W_ft)
        from takeoff_rules import station_count as _sc
        per_side = _sc(ridge_ft * 12, r_sp) if ridge_ft > 0 else 0   # ceil(L/s)+1 (B4-7), as the takeoff
        jacks = []
        i = 1
        while i * r_sp / 12.0 < run - 1e-6:
            jacks.append(i * r_sp)
            i += 1
        return {'W': W_ft * 12.0, 'L': L_ft * 12.0, 'ridge': ridge_ft * 12.0,
                'commons': [j * r_sp for j in range(per_side)],
                'kings': 2 if ridge_ft > 0 else 4, 'hips': 4, 'jacks': jacks,
                'spacing': r_sp}

    @staticmethod
    def upper_floor_regions(items, s=None, story=2):
        """Upper-floor joist regions as the takeoff picks them."""
        s = framing_layout.settings_or_default(s)
        est = framing_layout._est()
        rooms = [d for d in items if d.get('type') == 'room']
        walls = [d for d in items if d.get('type') == 'wall']
        classify = str(getattr(s, 'building_type', 'building')) == 'building'
        model = est._building_model(rooms, walls, classify, est._stories_count(s))
        src = model['upper_rooms'].get(story) or model['ground_cond']
        return est._regions_for_rooms(src)


    @staticmethod
    def floor_layout(jf, s=None, *, upper=False):
        """Member layout of one joist region.

        Returns a dict, plan offsets in inches from the region's corner:
          span_axis 'x' | 'y' (the axis the joists run along),
          span_in, bay_in, spacing, system, depth, rim_t,
          joists  : offsets along the bay of the interior joists,
          girders : offsets along the span of the girder lines,
          girder_spec, girder_posts : offsets along the bay of the posts under
                    each girder (first floor on a crawl foundation),
          grid_posts : plan points (absolute) of the post grid (post foundation),
          blocks  : offsets along the span of the solid-blocking rows.
        """
        from estimator import MaterialEstimator, MaterialReport, LumberSchedule
        from code_tables import blocking_rows_required
        s = framing_layout.settings_or_default(s)
        est = framing_layout._est()
        system = framing_layout.floor_system(s)
        enclosed = str(getattr(s, 'building_type', 'building')) in ('building', 'garage', 'shed')
        if upper:
            system = system or '2x10'
        package = bool(system) and (enclosed or upper)
        w, h = framing_layout._f(jf.get('w')), framing_layout._f(jf.get('h'))
        span_in, bay_in, spacing = MaterialEstimator._joist_span_bay(jf)
        span_axis = 'x' if w <= h else 'y'
        lumber = system in ('2x10', '2x12')
        if package:
            joist = '2x12' if system == '2x12' else '2x10'
            if system == 'floor_truss':
                spacing = 24.0
            elif lumber and MaterialEstimator._floor_joist_oc(s):
                spacing = MaterialEstimator._floor_joist_oc(s)
        else:
            joist = str(getattr(s, 'joist_size', '2x10') or '2x10')
        num_interior = max(0, math.ceil(bay_in / spacing) - 1)
        joists = [spacing * k for k in range(1, num_interior + 1)]
        n_beams = est._floor_beam_lines(span_in, joist, spacing, s, bool(upper))
        # A joist longer than stock is lapped pieces over the girder(s)
        # (_emit_floor_package: pieces = max(girders + 1, ceil(span / (stock - 0.5)))).
        sched0 = LumberSchedule(getattr(s, 'stock_lengths_ft', None))
        max_stock = max(sched0._stock) if getattr(sched0, '_stock', None) else 16
        pieces = 1
        if package and lumber and span_in / 12.0 > max_stock:
            pieces = max(n_beams + 1, math.ceil((span_in / 12.0) / max(1.0, max_stock - 0.5)))
        girders = [span_in * i / (n_beams + 1) for i in range(1, n_beams + 1)]
        crawl = str(getattr(s, 'foundation_type', '')) in ('footer_block', 'concrete_wall')
        # Posts under the girders: the takeoff's own _add_cantilever count.
        girder_posts: list[float] = []
        girder_spec = ''
        if n_beams and not upper:
            along_ft = (s.post_spacing_y_ft if w <= h else s.post_spacing_x_ft)
            rep = MaterialReport()
            sched = LumberSchedule(getattr(s, 'stock_lengths_ft', None))
            total = est._add_cantilever(
                rep, sched, span_in, bay_in, spacing, joist, s,
                force=False, post_sp_ft=along_ft,
                joist_check=lumber, sawn_blocking=lumber) or 0
            if crawl and total:
                per = max(1, int(round(total / max(1, n_beams))))
                girder_posts = ([bay_in * i / (per - 1) for i in range(per)]
                                if per > 1 else [bay_in / 2.0])
            try:
                design = round(max(1.0, (span_in / 12.0) / (n_beams + 1)), 1)
                girder_spec = est._house_girder(
                    design, float(along_ft or 8.0),
                    bool(getattr(s, 'prefer_2ply_beams', False)))[0]
            except Exception:
                _crash_log.note_swallowed('viewer3d.framing_layout.floor_layout')
                girder_spec = ''
        elif n_beams and upper:
            try:
                design = round(max(1.0, (span_in / 12.0) / (n_beams + 1)), 1)
                girder_spec = est._house_girder(
                    design, float(s.post_spacing_x_ft or 8.0),
                    bool(getattr(s, 'prefer_2ply_beams', False)))[0]
            except Exception:
                _crash_log.note_swallowed('viewer3d.framing_layout.floor_layout')
                girder_spec = ''
        grid_posts = []
        if not upper and not crawl and str(getattr(s, 'foundation_type', '')) == 'posts':
            grid_posts = sorted(est._grid_post_points(jf, s))
        blocks: list[float] = []
        if package and lumber:
            bays = n_beams + 1
            rows = blocking_rows_required(span_in / bays)
            bay_len = span_in / bays
            for b in range(bays):
                for r in range(1, rows + 1):
                    blocks.append(bay_len * b + bay_len * r / (rows + 1))
        elif not package:
            rows = blocking_rows_required(span_in)
            blocks = [span_in * r / (rows + 1) for r in range(1, rows + 1)]
        # Solid blocking over each girder line (_add_cantilever, sawn_blocking:
        # sawn-lumber floors and the deck-style band floor; not TJI / floor truss).
        girder_blocks = list(girders) if (lumber or not package) else []
        return {
            'span_axis': span_axis, 'span_in': span_in, 'bay_in': bay_in,
            'spacing': spacing, 'system': system if package else '',
            'joist_size': joist,
            'depth': framing_layout.floor_depth_in(system if package else '', s),
            'rim_t': 1.75 if system in ('tji', 'floor_truss') and package else 1.5,
            'joists': joists, 'pieces': pieces,
            'girders': girders, 'girder_spec': girder_spec,
            'girder_posts': girder_posts, 'grid_posts': grid_posts,
            'blocks': blocks, 'girder_blocks': girder_blocks,
            'blocks_per_row': num_interior + 1,
        }


    @staticmethod
    def whole_house_crawl_layout(items, s=None):
        """The takeoff's whole-house crawl Cantilever lines and interior
        posts (pads stay takeoff-only). None when the list uses the
        room-by-room path."""
        s = framing_layout.settings_or_default(s)
        return framing_layout._est().whole_house_crawl_members(items, s)


    # ── Drawn deck (CQ-09 group: GC-A10/A11 deck half, CQ-05) ─────────────────

    @staticmethod
    def _box(d):
        x, y = framing_layout._f(d.get('x')), framing_layout._f(d.get('y'))
        return x, y, x + framing_layout._f(d.get('w')), y + framing_layout._f(d.get('h'))


    @staticmethod
    def deck_ledger(bb, house_rooms, tol=24.0):
        """Which deck edge is the ledger, as _calc_house_deck finds it:
        'y0' | 'y1' | 'x0' | 'x1' | None (freestanding)."""
        rx0, ry0, rx1, ry1 = bb
        for hr in house_rooms or []:
            hx0, hy0, hx1, hy1 = framing_layout._box(hr)
            ox = min(rx1, hx1) - max(rx0, hx0)
            oy = min(ry1, hy1) - max(ry0, hy0)
            if ox > 12 and (abs(ry0 - hy1) <= tol or abs(ry1 - hy0) <= tol):
                return 'y0' if abs(ry0 - hy1) <= tol else 'y1'
            if oy > 12 and (abs(rx0 - hx1) <= tol or abs(rx1 - hx0) <= tol):
                return 'x0' if abs(rx0 - hx1) <= tol else 'x1'
        return None


    @staticmethod
    def deck_layout(bb, house_rooms, s=None, spacing=None):
        """A drawn deck's framing, with the takeoff's counts and sizes."""
        from code_tables import min_deck_joist
        s = framing_layout.settings_or_default(s)
        est = framing_layout._est()
        x0, y0, x1, y1 = [float(v) for v in bb]
        W, H = x1 - x0, y1 - y0
        edge = framing_layout.deck_ledger((x0, y0, x1, y1), house_rooms)
        if edge in ('y0', 'y1'):
            ledger_in, span_in, ledger_axis = W, H, 'x'
        elif edge in ('x0', 'x1'):
            ledger_in, span_in, ledger_axis = H, W, 'y'
        else:
            ledger_in, span_in = max(W, H), min(W, H)
            ledger_axis = 'x' if W >= H else 'y'
        sp = float(spacing or 16) or 16.0
        L_ft, span_ft = ledger_in / 12.0, span_in / 12.0
        joist = min_deck_joist(span_ft, sp).rstrip('+') or '2x12'
        n_joists = math.ceil(ledger_in / sp) + 1
        beams = 1 if edge else 2
        height_ft = framing_layout._f(getattr(s, 'post_height_ft', 3.0), 3.0)
        post = s.post_size if height_ft <= 6.75 else '6x6'
        species = est._lumber_species(s)
        snow = framing_layout._f(getattr(s, 'ground_snow_psf', 0), 0)
        prefer_2ply = bool(getattr(s, 'prefer_2ply_beams', False))
        spec, post_sp, _col, _note, is_pe = est._deck_beam_from_table(
            span_ft, L_ft, species, snow, prefer_2ply=prefer_2ply)
        plies, member = 2, '2x10'
        if is_pe:
            per_beam = est._deck_posts_per_beam(L_ft, None)
        else:
            plies, member = est._split_beam(spec)
            per_beam = est._deck_posts_per_beam(L_ft, post_sp)
            if plies >= 3:
                post = '6x6'
        joists = [min(ledger_in, sp * k) for k in range(n_joists - 1)] + [ledger_in]
        posts = ([ledger_in * i / (per_beam - 1) for i in range(per_beam)]
                 if per_beam > 1 else [ledger_in / 2.0])
        return {
            'edge': edge, 'ledger_axis': ledger_axis, 'ledger_in': ledger_in,
            'span_in': span_in, 'spacing': sp, 'joist_size': joist,
            'depth': framing_layout.joist_depth_in(joist), 'n_joists': n_joists, 'joists': joists,
            'beams': beams, 'beam_plies': plies, 'beam_member': member,
            'beam_depth': framing_layout.joist_depth_in(member, 9.25),
            'posts_per_beam': per_beam, 'posts': posts,
            'post_size': post, 'post_in': 5.5 if post == '6x6' else 3.5,
            'height_in': height_ft * 12.0,
        }


    # ── Roof and wall spacing (GC-A06, GC-A24, GC-A45) ────────────────────────

    @staticmethod
    def roof_stations(length_in, s=None, framing='stick'):
        """Rafter-pair (stick) or truss stations along the eave: the takeoff's
        count, floor(L / spacing) + 1, end walls included."""
        from roof_hardware_data import truss_stations_in
        s = framing_layout.settings_or_default(s)
        if str(framing) == 'truss':
            sp = framing_layout._f(getattr(s, 'truss_spacing_in', 24.0), 24.0) or 24.0
        else:
            sp = framing_layout._f(getattr(s, 'rafter_spacing', 16), 16) or 16.0
        return truss_stations_in(float(length_in), sp)


    @staticmethod
    def truss_chord_depth_in(span_in, s=None) -> float:
        """Top / bottom chord depth: the takeoff's chord (2x4 to 32 ft, else 2x6)."""
        s = framing_layout.settings_or_default(s)
        span_ft = float(span_in) / 12.0
        chord = getattr(s, 'truss_chord', '') or ('2x6' if span_ft > 32 else '2x4')
        return 5.5 if '2x6' in str(chord) else 3.5


    @staticmethod
    def stud_spacing_in(s=None) -> float:
        s = framing_layout.settings_or_default(s)
        return framing_layout._f(getattr(s, 'stud_spacing', 16), 16) or 16.0


def _fl_settings(kind=None):
    """The takeoff settings for this build (build_model's est_settings). With none (older
    callers) the build's floor system and foundation feed the estimator defaults, so the
    layout matches what that caller asked for."""
    if _EST_SETTINGS is not None:
        return _EST_SETTINGS
    from estimator import EstimatorSettings
    kw = {}
    if _FLOOR_SYSTEM:
        kw['floor_system'] = _FLOOR_SYSTEM
    ft = framing_layout.FOUNDATION_FROM_3D.get(kind)
    if ft:
        kw['foundation_type'] = ft
    return EstimatorSettings(**kw)


def _foundation(faces, bb, kind, perimeter=False, points=None, inset=False):
    if not bb:
        return
    minx, miny, maxx, maxy = bb
    pad = 8.0
    if kind == 'grade':
        return
    if kind == 'piers' and perimeter:
        # Houses: a continuous perimeter wall (_add_house_foundation) plus the
        # takeoff's post grid under the floor (sub_post = takeoff), no beams.
        # Part 'pier' (not 'foundation'): the yard reads ground-reaching
        # 'foundation' parts as wall stems, and these sit under the floor.
        gz = _grade_z('piers')
        start = len(faces)
        if points is None:
            # No house floor regions (no rooms, e.g. kyles): the takeoff's
            # plan-box grid (_grid_positions), as the open-pier branch below.
            from estimator import MaterialEstimator as _ME
            s = _fl_settings('piers')
            points = [(minx + x, miny + y)
                      for x in _ME._grid_positions(maxx - minx, float(s.post_spacing_x_ft) * 12.0)
                      for y in _ME._grid_positions(maxy - miny, float(s.post_spacing_y_ft) * 12.0)]
        for (x, y) in points:
            _axis_box(faces, float(x), float(y), 8, 8, gz, 0, 'foundation', 0)
            _tally('sub_post')
        _mark_part(faces, start, 'pier')
        return
    if kind == 'piers':
        # The takeoff's post grid (post_spacing_x/y_ft, _grid_positions) to grade.
        _fl = framing_layout
        from estimator import MaterialEstimator as _ME
        s = _fl_settings('piers')
        gz = _grade_z('piers')
        if points:
            # The takeoff's own post points (framing_layout.pier_points).
            for (x, y) in points:
                _axis_box(faces, float(x), float(y), 8, 8, gz, 0, 'foundation', 0)
                _tally('sub_post')
        else:
            for x in _ME._grid_positions(maxx - minx, float(s.post_spacing_x_ft) * 12.0):
                for y in _ME._grid_positions(maxy - miny, float(s.post_spacing_y_ft) * 12.0):
                    _axis_box(faces, minx + x, miny + y, 8, 8, gz, 0, 'foundation', 0)
                    _tally('sub_post')
        _prism(faces, [(minx, miny), (maxx, miny), (maxx, miny + 6), (minx, miny + 6)],
               -12, -1.5, 'beam', 1)
        _prism(faces, [(minx, maxy - 6), (maxx, maxy - 6), (maxx, maxy), (minx, maxy)],
               -12, -1.5, 'beam', 1)
        return
    if kind == 'crawl' and perimeter:
        return          # houses: the CMU crawl wall follows the walls (_add_house_foundation)
    if kind == 'crawl' and inset:
        # A house with rooms but no drawn walls (a bare room): the CMU crawl
        # wall sits under the floor edge, inside the plan box, not proud of it.
        t = 8.0
        gz = _grade_z('crawl')
        for pts in ([(minx, miny), (maxx, miny), (maxx, miny + t), (minx, miny + t)],
                    [(minx, maxy - t), (maxx, maxy - t), (maxx, maxy), (minx, maxy)],
                    [(minx, miny + t), (minx + t, miny + t), (minx + t, maxy - t), (minx, maxy - t)],
                    [(maxx - t, miny + t), (maxx, miny + t), (maxx, maxy - t), (maxx - t, maxy - t)]):
            _prism(faces, pts, gz, 0, 'foundation', 0)
        return
    if kind == 'crawl':
        # Owner 4:06 PM CT (pt874u): the 24 in footer is in the ground and
        # is not drawn. Stem height still uses crawl_stem_wall_in /
        # footing_bottom_in so the above-grade exposed block is right
        # (grade to the sill). Floor is at z=0; grade is crawl height below.
        import takeoff_rules as _tr
        crawl_in = 30.0   # EstimatorSettings.crawl_space_ht_in default
        frost_in = float(_tr.footing_bottom_in(None))
        stem_in = float(_tr.crawl_stem_wall_in(crawl_in, frost_in))
        thick = float(_tr.STEM_FOOTING_THICK_IN)
        grade = -crawl_in
        wall_bot = grade - (frost_in - thick)   # footing top (below grade)
        wall_top = wall_bot + stem_in           # sill, just under the joists
        t = 8.0
        bands = (
            [(minx - t, miny - t), (maxx + t, miny - t), (maxx + t, miny), (minx - t, miny)],
            [(minx - t, maxy), (maxx + t, maxy), (maxx + t, maxy + t), (minx - t, maxy + t)],
            [(minx - t, miny), (minx, miny), (minx, maxy), (minx - t, maxy)],
            [(maxx, miny), (maxx + t, miny), (maxx + t, maxy), (maxx, maxy)],
        )
        gz = _grade_z('crawl')
        for pts in bands:
            _prism(faces, pts, gz, wall_top, 'foundation', 0)
        # A pair of crawl vents on the long sides, 14 in over grade.
        vz0, vz1 = gz + 14.0, min(gz + 22.0, -2.0)
        if (maxx - minx) > 80 and vz1 - vz0 > 2.0:
            for x in (minx + (maxx - minx) * 0.3, minx + (maxx - minx) * 0.7):
                _add(faces, [(x - 8, miny - t - 0.2, vz0), (x + 8, miny - t - 0.2, vz0),
                             (x + 8, miny - t - 0.2, vz1), (x - 8, miny - t - 0.2, vz1)],
                     'glass', 0)
        return
    if kind == 'poured':
        # Poured concrete wall without a basement: a spread footing below
        # frost and a full-height frost / crawl wall up to the sill.
        # B3 GC 14:53: same 24 in floor as the takeoff (DEFAULT_FROST_DEPTH_IN).
        import takeoff_rules as _tr
        frost_in = float(_tr.footing_bottom_in(None))
        footing_h = 10.0
        footing_depth = 42.0          # typical estimator footing_depth_in
        wall_t = 8.0
        foot_t = 16.0
        sill = 8.0                    # wall cap / sill above grade
        foot_top = -(footing_depth - footing_h)   # -32
        foot_bot = -footing_depth                 # -42
        # Keep the wall at least to frost, sitting on the footing.
        wall_bot = min(foot_top, -frost_in)
        def _bands(t):
            return (
                [(minx - t, miny - t), (maxx + t, miny - t), (maxx + t, miny), (minx - t, miny)],
                [(minx - t, maxy), (maxx + t, maxy), (maxx + t, maxy + t), (minx - t, maxy + t)],
                [(minx - t, miny), (minx, miny), (minx, maxy), (minx - t, maxy)],
                [(maxx, miny), (maxx + t, miny), (maxx + t, maxy), (maxx, maxy)],
            )
        # Owner 4:06 PM CT: do not draw the spread footing below grade.
        # The wall is clipped at finished grade (foot_top / _grade_z).
        grade = float(foot_top)
        for pts in _bands(wall_t):
            _prism(faces, pts, max(wall_bot, grade), sill, 'foundation', 0)
        return
    if kind == 'basement':
        h = float(DEFAULT_BASEMENT_H)
        t = 8.0
        x0, y0, x1, y1 = minx - pad, miny - pad, maxx + pad, maxy + pad
        _add(faces, [(x0, y0, -h), (x1, y0, -h), (x1, y1, -h), (x0, y1, -h)],
             'foundation', 0)
        bands = (
            [(x0, y0), (x1, y0), (x1, y0 + t), (x0, y0 + t)],
            [(x0, y1 - t), (x1, y1 - t), (x1, y1), (x0, y1)],
            [(x0, y0 + t), (x0 + t, y0 + t), (x0 + t, y1 - t), (x0, y1 - t)],
            [(x1 - t, y0 + t), (x1, y0 + t), (x1, y1 - t), (x1 - t, y1 - t)],
        )
        for pts in bands:
            _prism(faces, pts, -h, 0.0, 'wall', 0)
        return
    # Slab-on-grade: the 4 in pad at grade. Owner 4:06 PM CT: the
    # turned-down edge / perimeter footing is in the ground and is not
    # drawn (the takeoff still lists full frost depth).
    import takeoff_rules as _tr
    slab_t = float(_tr.SLAB_THICK_IN)
    x0, y0, x1, y1 = minx - pad, miny - pad, maxx + pad, maxy + pad
    z0, z1 = -slab_t, 0.0
    _add(faces, [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)], 'foundation', 0)
    for quad in (
            [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)],
            [(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)],
            [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)],
            [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)]):
        _add(faces, quad, 'foundation', 0)


SUBFLOOR_IN = 0.75        # sub-floor sheathing thickness: sits on the joists, top face stays at floor level


def _floors(faces, rooms, wall_h, framed=()):
    """Room floors.  A story listed in ``framed`` has floor joists under it, so its sub-floor is a
    real 3/4 in slab (top face exactly where the flat floor was, joists lowered to carry it).
    Slab-on-grade or unframed rooms keep the single flat quad."""
    if not rooms:
        return
    for d in rooms:
        story = _item_story(d)
        z = _item_z0(d, wall_h)
        ht = _item_height(d, wall_h)
        x, y, w, l = d['x'], d['y'], d['w'], d['h']
        if w < 2 or l < 2:
            continue
        if d.get('_garage_slab_z') is not None:
            _sz = float(d['_garage_slab_z'])
            _gz = float(d.get('_garage_grade_z', _sz - 4.0))
            _st = len(faces)
            _prism(faces, [(x, y), (x + w, y), (x + w, y + l), (x, y + l)],
                   _gz, _sz, 'foundation', 0)
            _mark_part(faces, _st, 'garage_slab')
            if not d.get('_loft'):
                inset = 4.0
                _add(faces, [(x + inset, y + inset, z + ht - 0.6),
                             (x + w - inset, y + inset, z + ht - 0.6),
                             (x + w - inset, y + l - inset, z + ht - 0.6),
                             (x + inset, y + l - inset, z + ht - 0.6)],
                     'ceiling', story)
            continue
        # Floor tiles let a cutaway open half a room. The ceiling stays one
        # quad so it doesn't turn into a grid of seams.
        chunk = []
        _add(chunk, [(x, y, z), (x + w, y, z), (x + w, y + l, z), (x, y + l, z)],
             'floor', story)
        for tile in chunk:
            faces.extend(_grid_quad(tile, 48.0))
        if story in framed or d.get('_loft'):
            zb = z - SUBFLOOR_IN
            for quad in ([(x, y, zb), (x, y + l, zb), (x + w, y + l, zb), (x + w, y, zb)],
                         [(x, y, zb), (x + w, y, zb), (x + w, y, z), (x, y, z)],
                         [(x + w, y, zb), (x + w, y + l, zb), (x + w, y + l, z), (x + w, y, z)],
                         [(x + w, y + l, zb), (x, y + l, zb), (x, y + l, z), (x + w, y + l, z)],
                         [(x, y + l, zb), (x, y, zb), (x, y, z), (x, y + l, z)]):
                _add(faces, quad, 'floor', story)
        if d.get('_loft'):
            continue                     # A-frame walk bug 5: open to the roof above
        inset = 4.0
        _add(faces, [(x + inset, y + inset, z + ht - 0.6),
                     (x + w - inset, y + inset, z + ht - 0.6),
                     (x + w - inset, y + l - inset, z + ht - 0.6),
                     (x + inset, y + l - inset, z + ht - 0.6)],
             'ceiling', story)


def _posts_and_joists(faces, items, rooms, wall_h, bb):
    porch = []
    for d in items:
        if d.get('type') != 'post':
            continue
        story = _item_story(d)
        x, y = float(d['x']), float(d['y'])
        s = max(3.5, float(d.get('size', 5.5)))
        if story == 0:
            z0 = _item_z0(d, wall_h)
            z1 = z0 + _item_height(d, wall_h)
            _axis_box(faces, x, y, s, s, z0, z1, 'post', 0)
            continue
        if story != 1:
            continue
        inside = _in_rooms(x, y, rooms) if rooms else True
        if inside:
            _axis_box(faces, x, y, s, s, 0, wall_h, 'post', 1)
        else:
            _axis_box(faces, x, y, s, s, 0, min(wall_h, 108), 'porch', 1)
            porch.append((x, y, s))
    # Beam across porch posts that share an axis.
    porch.sort()
    used = set()
    for i, (x, y, s) in enumerate(porch):
        for j in range(i + 1, len(porch)):
            x2, y2, s2 = porch[j]
            dx, dy = abs(x2 - x), abs(y2 - y)
            span = math.hypot(x2 - x, y2 - y)
            if span < 24 or span > 16 * 12:
                continue
            if dx < 8 or dy < 8:
                key = (round(min(x, x2), 0), round(min(y, y2), 0),
                       round(max(x, x2), 0), round(max(y, y2), 0))
                if key in used:
                    continue
                used.add(key)
                thick = max(s, s2)
                z0, z1 = min(wall_h, 108) - 10, min(wall_h, 108)
                if dx < 8:
                    _prism(faces, [(x - thick / 2, min(y, y2)),
                                   (x + thick / 2, min(y, y2)),
                                   (x + thick / 2, max(y, y2)),
                                   (x - thick / 2, max(y, y2))],
                           z0, z1, 'porch', 1)
                else:
                    _prism(faces, [(min(x, x2), y - thick / 2),
                                   (max(x, x2), y - thick / 2),
                                   (max(x, x2), y + thick / 2),
                                   (min(x, x2), y + thick / 2)],
                           z0, z1, 'porch', 1)
    # Joist fills are drawn by _build_one through _draw_floor_region (the takeoff's
    # layout, CQ-21 Batch 4), not here.
    return


def _fixture_kind(ftype, label, cat):
    b = f'{ftype} {label} {cat}'.lower()
    if 'tree' in b and 'stump' not in b:
        return 'tree'
    if any(k in b for k in ('shrub', 'hedge', 'bush')):
        return 'shrub'
    if 'stair' in b:
        return 'stair'
    if any(k in b for k in ('vehicle', 'car ', 'truck', 'suv', 'parking')):
        return 'vehicle'
    if 'wall cab' in b or 'wall cabinet' in b or 'upper cab' in b:
        return 'wallcab'
    if 'cabinet' in b or 'vanity' in b or b.startswith('k_base') or 'k_base' in b:
        return 'basecab'
    if any(k in b for k in ('refrigerat', 'fridge', 'range', 'oven', 'dishwasher',
                            'washer', 'dryer', 'microwave')):
        return 'appliance'
    if any(k in b for k in ('toilet', 'bidet', 'water closet')):
        return 'toilet'
    if 'shower' in b:
        return 'shower'
    if 'tub' in b or 'bathtub' in b:
        return 'tub'
    if 'sink' in b or 'lavatory' in b:
        return 'sink'
    if any(k in b for k in ('sofa', 'couch', 'loveseat', 'sectional', 'chair',
                            'bed', 'dresser', 'nightstand', 'desk', 'table',
                            'island', 'seat')):
        return 'furniture'
    return 'box'


# Plan items that build something in 3D on their own (the 3D view opens for
# any of them): rooms (incl. porches, slabs), walls, posts, roofs, drawn deck
# joists, shapes, and stair fixtures. Doors, windows, furniture, text and
# dimensions alone do not.
BUILDABLE_3D_TYPES = ('room', 'wall', 'post', 'roof', 'joist_fill', 'shape')


def has_buildable_3d(item_dicts):
    """True when the plan has at least one item that builds 3D geometry."""
    specs = None
    for d in item_dicts or ():
        t = d.get('type')
        if t in BUILDABLE_3D_TYPES:
            return True
        if t == 'fixture':
            if specs is None:
                try:
                    specs = _specs()
                except Exception:
                    _crash_log.note_swallowed('viewer3d.has_buildable_3d')
                    specs = {}
            ftype = d.get('fixture_type', '')
            spec = specs.get(ftype)
            if _fixture_kind(ftype, spec[0] if spec else ftype, spec[1] if spec else '') == 'stair':
                return True
    return False


def _site_on_grade(d, cat, kind, blob, story, rooms, decks):
    """A yard fixture (site / vehicle catalog) standing outside the building sits on the ground,
    not at floor level (a crawl-space or poured foundation puts grade 6-36 in below the floor,
    which left sheds, cars, tanks and plants hovering).  Decks, steps and anything on a deck or
    porch keep the floor-level base."""
    c = (cat or '').lower()
    if not (c.startswith('site') or c.startswith('vehicle')):
        return False
    if story != 1 or d.get('elev_in') not in (None, '', 0, 0.0) or kind in ('stair', 'stair_l', 'stair_spiral'):
        return False
    if 'deck' in blob or 'step' in blob or 'porch' in blob:
        return False
    cx = float(d.get('x', 0)) + float(d.get('w', 24)) / 2.0
    cy = float(d.get('y', 0)) + float(d.get('h', 24)) / 2.0
    if _in_rooms(cx, cy, rooms, pad=10.0):
        return False
    return not any(r[0] <= cx <= r[2] and r[1] <= cy <= r[3] for r in decks)


def _fixtures(faces, items, wall_h, grade=None):
    from fixture3d import build_placed
    specs = _specs()
    marks = []
    rooms = [r for r in items if r.get('type') == 'room'] if grade is not None else []
    decks = []
    if grade is not None:
        for r in items:
            if r.get('type') == 'fixture' and any(k in (str(r.get('fixture_type', '')).lower()) for k in ('deck', 'porch')):
                decks.append((float(r.get('x', 0)), float(r.get('y', 0)),
                              float(r.get('x', 0)) + float(r.get('w', 24)), float(r.get('y', 0)) + float(r.get('h', 24))))
    for d in items:
        if d.get('type') != 'fixture' or d.get('_hosted_sym'):
            continue
        if _RICH:
            marks.append((len(faces), d.get('_uid3d')))
        ftype = d.get('fixture_type', '')
        spec = specs.get(ftype)
        label = spec[0] if spec else ftype
        cat = spec[1] if spec else ''
        kind = _fixture_kind(ftype, label, cat)
        w = float(d.get('w', 24))
        h = float(d.get('h', 24))
        story = _item_story(d)
        zbase = _item_z0(d, wall_h)
        rot = float(d.get('rotation', 0))
        px, py = float(d.get('x', 0)), float(d.get('y', 0))

        def corner(lx, ly):
            return _xform(lx, ly, w, h, rot, px, py)

        pts = [corner(0, 0), corner(w, 0), corner(w, h), corner(0, h)]
        blob = f'{ftype} {label}'.lower()
        gz_fix = None
        if grade is not None and _site_on_grade(d, cat, kind, blob, story, rooms, decks):
            gz_fix = min(float(grade), zbase)
            zbase = gz_fix
            d['_gz_fix'] = gz_fix
        # Plant fixtures: the face list carries a rounded fallback mesh (Classic / Quick 3D) and a
        # 'plant' record; DennGL swaps the mesh for the real veg assets (scene3d.build_scene).
        rec = None
        if kind in ('tree', 'shrub'):
            rec = {'kind': 'tree' if kind == 'tree' else 'shrub', 'pts': pts, 'w': w, 'h': h,
                   'z': zbase, 'story': story, 'blob': blob, 'uid': d.get('_uid3d')}
            rec['kind'] = ('palm' if 'palm' in blob else 'tree') if kind == 'tree' else 'shrub'
            rec['key'] = (rec['kind'], round(sum(p[0] for p in pts) / 4, 1), round(sum(p[1] for p in pts) / 4, 1))
        start = len(faces)
        if kind == 'tree':
            cx = sum(p[0] for p in pts) / 4
            cy = sum(p[1] for p in pts) / 4
            reach = max(w, h)
            trunk_h = reach * (1.15 if 'palm' in blob else 0.85)
            _cone(faces, cx, cy, max(3.0, reach * 0.045), zbase, zbase + trunk_h,
                  'trunk', story, sides=6)
            if 'palm' in blob:
                _cone(faces, cx, cy, reach * 0.28, zbase + trunk_h * 0.72,
                      zbase + trunk_h + reach * 0.15, 'tree', story)
            elif 'ev' in ftype or 'evergreen' in blob:
                _cone(faces, cx, cy, reach * 0.42, zbase + trunk_h * 0.25,
                      zbase + trunk_h + reach * 0.35, 'tree', story)
            for f in faces[start:]:
                f['plant'] = rec
            continue
        draw = spec[4] if spec and len(spec) > 4 else None
        build_placed(faces, ftype, label, cat, w, h, rot, px, py, story,
                     _item_height(d, wall_h), draw, z0=gz_fix)
        if rec is not None:
            for f in faces[start:]:
                f['plant'] = rec
    for k, (start, uid) in enumerate(marks):
        end = marks[k + 1][0] if k + 1 < len(marks) else len(faces)
        for f in faces[start:end]:
            if 'uid' not in f:
                f['uid'] = uid
                f['part'] = 'fixture'


def _shapes(faces, items, wall_h):
    for d in items:
        if d.get('type') != 'shape':
            continue
        w, h = float(d.get('w', 0)), float(d.get('h', 0))
        if w < 2 or h < 2:
            continue
        story = _item_story(d)
        z = _item_z0(d, wall_h)
        x, y = float(d['x']), float(d['y'])
        rgb = d.get('fill')
        if d.get('shape_type') == 'ellipse':
            cx, cy = x + w / 2, y + h / 2
            rx, ry = w / 2, h / 2
            pts = []
            for i in range(10):
                a = 2 * math.pi * i / 10
                pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        else:
            pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        _prism(faces, pts, z, z + 12, 'shape', story, rgb=rgb)


def _grade_z(kind):
    """Ground under the first floor. Crawl follows the crawl-space height and piers the
    post height (the takeoff's settings, CQ-03); defaults stay -30 / -36."""
    _fl = framing_layout
    return _fl.grade_z(kind, _EST_SETTINGS)


# Deck surface looks (visual only; the takeoff has its own decking choice).  (kind, label, hex)
DECK_LOOKS = (
    ('pt', 'Pressure-treated pine', '#8f8556'),
    ('cedar', 'Cedar', '#b27a4c'),
    ('redwood', 'Redwood', '#99492f'),
)
DECK_COMPOSITE_COLORS = (
    ('Coastal gray', '#8e8a84'), ('Walnut', '#6b5141'), ('Sandy tan', '#a68f70'),
    ('Charcoal', '#4b4b4d'), ('Redwood tone', '#8a4a35'), ('Driftwood', '#9a8e82'),
)


def _tag_faces(faces, start, detail=None, rgb=None):
    for f in faces[start:]:
        if detail:
            f['detail'] = detail
        if rgb:
            f['rgb'] = rgb


def _deck_gap(kind):
    """Inches past the plan line. Slab and crawl already project about 8 in."""
    if kind in ('slab', 'crawl', 'poured'):
        return 9.0
    if kind == 'piers':
        return 6.0
    return 4.0


def _deck_plan(bb, side, depth_in, foundation):
    side = str(side or 'none').lower()
    if side not in ('front', 'rear', 'left', 'right') or not bb:
        return None
    depth = max(72.0, min(240.0, float(depth_in or DEFAULT_DECK_DEPTH_IN)))
    minx, miny, maxx, maxy = bb
    gap = _deck_gap(foundation)
    if side == 'front':
        x0, x1 = minx, maxx
        y1 = miny - gap
        y0 = y1 - depth
    elif side == 'rear':
        x0, x1 = minx, maxx
        y0 = maxy + gap
        y1 = y0 + depth
    elif side == 'left':
        y0, y1 = miny, maxy
        x1 = minx - gap
        x0 = x1 - depth
    else:
        y0, y1 = miny, maxy
        x0 = maxx + gap
        x1 = x0 + depth
    side_x = side in ('left', 'right')
    if side_x:
        along0, along1 = y0, y1
        house = x1 if side == 'left' else x0
        outer = x0 if side == 'left' else x1
    else:
        along0, along1 = x0, x1
        house = y1 if side == 'front' else y0
        outer = y0 if side == 'front' else y1
    outward = -1.0 if side in ('front', 'left') else 1.0
    grade = _grade_z(foundation)
    rise = 0.0 - grade
    along = along1 - along0
    stairs = rise >= 7.5 and along >= 84.0
    # GC-A50 / CQ-13: one riser rule with the takeoff (2024 IRC R318.7.5.1,
    # <= 7-3/4"), no 8-step cap (takeoff_rules.deck_stair_risers).
    from takeoff_rules import deck_stair_risers
    n_steps = deck_stair_risers(rise) if stairs else 0
    gap0 = gap1 = None
    if stairs:
        opening = min(46.0, along - 36.0)
        if opening < 30.0:
            stairs = False
            n_steps = 0
        else:
            mid = (along0 + along1) / 2.0
            gap0 = mid - opening / 2.0
            gap1 = mid + opening / 2.0
    return {
        'side': side, 'side_x': side_x,
        'x0': x0, 'y0': y0, 'x1': x1, 'y1': y1,
        'along0': along0, 'along1': along1,
        'house': house, 'outer': outer, 'outward': outward,
        'grade': grade, 'rise': rise, 'stairs': stairs,
        'n_steps': n_steps, 'tread': 10.5, 'gap0': gap0, 'gap1': gap1,
    }


def _deck_bounds(bb, side, depth_in, foundation):
    plan = _deck_plan(bb, side, depth_in, foundation)
    if not plan:
        return None
    x0, y0, x1, y1 = plan['x0'], plan['y0'], plan['x1'], plan['y1']
    run = plan['n_steps'] * plan['tread'] + 18.0 if plan['stairs'] else 8.0
    if plan['side'] == 'front':
        y0 -= run
    elif plan['side'] == 'rear':
        y1 += run
    elif plan['side'] == 'left':
        x0 -= run
    else:
        x1 += run
    return (x0 - 6.0, y0 - 6.0, x1 + 6.0, y1 + 6.0)


def _deck_point(side_x, span, along, z):
    if side_x:
        return (span, along, z)
    return (along, span, z)


def _sloped_board(faces, p0, p1, width, depth, z_floor, mat, lift=1):
    x0, y0, z0 = p0
    x1, y1, z1 = p1
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy) or 1.0
    start = len(faces)
    px = -dy / length * (width / 2.0)
    py = dx / length * (width / 2.0)
    top = [
        (x0 + px, y0 + py, z0), (x0 - px, y0 - py, z0),
        (x1 - px, y1 - py, z1), (x1 + px, y1 + py, z1),
    ]
    bot = [(p[0], p[1], max(z_floor, p[2] - depth)) for p in top]
    _add(faces, top, mat, lift)
    _add(faces, list(reversed(bot)), mat, lift)
    for i in range(4):
        j = (i + 1) % 4
        _add(faces, [bot[i], bot[j], top[j], top[i]], mat, lift)
    dz = float(z1) - float(z0)
    _stamp_frame(faces, start, mat,
                 axis=(float(dx), float(dy), dz),
                 origin=(float(x0), float(y0), float(z0)))


def _add_deck_stairs(faces, plan, board_top, board_bot, frame_bot):
    n = plan['n_steps']
    if n < 1:
        return
    grade = plan['grade']
    outward = plan['outward']
    outer = plan['outer']
    tread = plan['tread']
    side_x = plan['side_x']
    a, b = plan['gap0'] + 2.0, plan['gap1'] - 2.0
    if b - a < 18.0:
        return
    last_top = grade + 1.0
    drop = board_top - last_top
    if drop < 1.0:
        return
    riser = drop / n
    for i in range(n):
        z1 = board_top - (i + 1) * riser
        z0 = grade if i == n - 1 else board_top - (i + 2) * riser
        near = outer + outward * (i * tread)
        far = outer + outward * ((i + 1) * tread)
        if side_x:
            pts = [(near, a), (far, a), (far, b), (near, b)]
        else:
            pts = [(a, near), (b, near), (b, far), (a, far)]
        _prism(faces, pts, min(z0, z1), max(z0, z1), 'deck', 1)
    run = n * tread
    z_hi = min(board_top - 2.0, (frame_bot if frame_bot is not None else board_bot) + 7.0)
    z_hi = max(z_hi, grade + 4.0)
    for along in (a, b):
        p0 = _deck_point(side_x, outer, along, z_hi)
        p1 = _deck_point(side_x, outer + outward * run, along, grade + 6.0)
        _sloped_board(faces, p0, p1, 1.5, 8.0, grade + 0.15, 'deck_frame')
    # Rails leave the opening newels and land on a post at the bottom.
    rail_line = outer - outward * 1.75
    end_span = outer + outward * (run - 1.0)
    for along in (plan['gap0'], plan['gap1']):
        h0 = _deck_point(side_x, rail_line, along, 36.2)
        h1 = _deck_point(side_x, end_span, along, grade + 34.0)
        _sloped_board(faces, h0, h1, 2.2, 2.8, grade + 1.0, 'rail')
        foot = _deck_point(side_x, end_span, along, 0.0)
        _axis_box(faces, foot[0], foot[1], 8.0, 8.0, grade, grade + 3.0, 'foundation', 1)
        _axis_box(faces, foot[0], foot[1], 3.5, 3.5, grade + 2.6, grade + 38.0, 'rail', 1)


def _add_deck(faces, bb, side, depth_in, foundation):
    """Wood deck on one side of the house: boards, frame, posts, rail, stairs."""
    plan = _deck_plan(bb, side, depth_in, foundation)
    if not plan:
        return
    side_x = plan['side_x']
    along0, along1 = plan['along0'], plan['along1']
    house, outer = plan['house'], plan['outer']
    outward = plan['outward']
    grade = plan['grade']
    board_top = 0.0
    board_bot = max(grade + 0.35, board_top - 1.0)
    if board_top - board_bot < 0.25:
        return

    def box(span0, span1, a, b, z0, z1, mat):
        if z1 - z0 < 0.2 or abs(span1 - span0) < 0.2 or abs(b - a) < 0.2:
            return
        if side_x:
            pts = [(span0, a), (span1, a), (span1, b), (span0, b)]
        else:
            pts = [(a, span0), (b, span0), (b, span1), (a, span1)]
        _prism(faces, pts, z0, z1, mat, 1)

    def post_at(span, along, size, z0, z1, mat):
        if z1 - z0 < 0.2:
            return
        if side_x:
            _axis_box(faces, span, along, size, size, z0, z1, mat, 1)
        else:
            _axis_box(faces, along, span, size, size, z0, z1, mat, 1)

    span_len = abs(outer - house)
    board_w, pitch = 5.5, 5.85
    n_boards = max(1, int(span_len / pitch))
    gap_each = 0.0
    if n_boards > 1:
        gap_each = (span_len - n_boards * board_w) / (n_boards - 1)
        if gap_each < 0.12:
            n_boards -= 1
            gap_each = (span_len - n_boards * board_w) / max(1, n_boards - 1)
    for i in range(n_boards):
        near = 0.0 if n_boards == 1 else i * (board_w + gap_each)
        far = span_len if n_boards == 1 else near + board_w
        c0 = house + outward * near
        c1 = house + outward * far
        box(c0, c1, along0, along1, board_bot, board_top, 'deck')

    frame_top = board_bot - 0.05
    frame_bot = frame_top - 9.25
    if frame_bot < grade + 0.35:
        frame_bot = grade + 0.35
    has_frame = frame_top - frame_bot >= 1.6
    if has_frame:
        box(house, house + outward * 1.5, along0, along1,
            frame_bot, frame_top, 'deck_frame')
        box(outer - outward * 1.5, outer, along0, along1,
            frame_bot, frame_top, 'deck_frame')
        inner_h = house + outward * 1.5
        inner_o = outer - outward * 1.5
        box(inner_h, inner_o, along0, along0 + 1.5, frame_bot, frame_top, 'deck_frame')
        box(inner_h, inner_o, along1 - 1.5, along1, frame_bot, frame_top, 'deck_frame')
        inner0, inner1 = along0 + 1.5, along1 - 1.5
        span = inner1 - inner0
        n_j = max(1, int(span / 16.0 + 0.5))
        if n_j > 1:
            for i in range(1, n_j):
                pos = inner0 + span * i / n_j
                box(inner_h, inner_o, pos - 0.75, pos + 0.75,
                    frame_bot, frame_top, 'deck_frame')
        # Ledger: Z-flashing up the wall and over the ledger (takeoff: 'Ledger Z-flashing'),
        # and a joist hanger on each side of every joist at the ledger (takeoff: hangers).
        s0 = len(faces)
        box(house, house + outward * 0.25, along0, along1, frame_top, frame_top + 6.0, 'sill')
        _tag_faces(faces, s0, 'threshold', '#b9bec2')
        if n_j > 1:
            for i in range(1, n_j):
                pos = inner0 + span * i / n_j
                for sgn in (-1.0, 1.0):
                    a0 = pos + sgn * 0.75
                    s0 = len(faces)
                    box(inner_h, inner_h + outward * 3.0, min(a0, a0 + sgn * 0.25),
                        max(a0, a0 + sgn * 0.25), frame_top - 7.0, frame_top - 0.4, 'trim')
                    _tag_faces(faces, s0, 'hardware', '#8e9499')
        # Fascia boards on the three outside faces of the rim (not across the stair opening).
        fz0 = frame_bot
        fth = 0.75

        def fascia_run(span0, span1, a, b):
            s1 = len(faces)
            box(span0, span1, a, b, fz0, board_top, 'trim')
            _tag_faces(faces, s1, 'deckfascia')

        if plan['stairs']:
            fascia_run(outer, outer + outward * fth, along0 - fth, plan['gap0'])
            fascia_run(outer, outer + outward * fth, plan['gap1'], along1 + fth)
        else:
            fascia_run(outer, outer + outward * fth, along0 - fth, along1 + fth)
        fascia_run(house, outer, along0 - fth, along0)
        fascia_run(house, outer, along1, along1 + fth)
        post_top = frame_bot - 0.02
        if post_top - grade >= 12.0:
            pier_top = grade + 6.0
            size = 5.5

            def struct_post(span, along):
                post_at(span, along, 10.0, grade, pier_top, 'foundation')
                s0 = len(faces)
                post_at(span, along, size, pier_top - 0.2, post_top, 'porch')
                _tag_faces(faces, s0, 'woodpost')      # a wood post, not poured concrete

            def bays(a, b, step=96.0):
                dist = abs(b - a)
                if dist < 4.0:
                    return [a]
                n = max(1, int(dist / step + 0.5))
                return [a + (b - a) * i / n for i in range(n + 1)]

            outer_span = outer - outward * (size / 2.0)
            g0, g1 = plan['gap0'], plan['gap1']

            def blocked(along):
                return bool(plan['stairs'] and g0 - 4.0 <= along <= g1 + 4.0)

            for along in bays(along0 + size / 2.0, along1 - size / 2.0):
                if not blocked(along):
                    struct_post(outer_span, along)
            if abs(outer - house) > 96.0:
                mid = (house + outer) / 2.0
                struct_post(mid, along0 + size / 2.0)
                struct_post(mid, along1 - size / 2.0)

    rail_w = 3.5
    outer_line = outer - outward * (rail_w / 2.0)
    side0 = along0 + rail_w / 2.0
    side1 = along1 - rail_w / 2.0
    span_house = house + outward * (rail_w / 2.0)
    newels = [
        (span_house, side0), (span_house, side1),
        (outer_line, side0), (outer_line, side1),
    ]
    if plan['stairs']:
        newels.append((outer_line, plan['gap0']))
        newels.append((outer_line, plan['gap1']))
    for span, along in newels:
        post_at(span, along, 3.5, board_top, 40.0, 'rail')

    def trim(a, b, pad=1.7):
        if abs(b - a) < pad * 2 + 6:
            return None
        sign = 1.0 if b > a else -1.0
        return a + sign * pad, b - sign * pad

    def pickets(place, a, b):
        length = abs(b - a)
        step = 5.0
        if length > step * 140:
            step = length / 140.0
        n = max(1, int(length / step + 0.5))
        if n < 2:
            return
        for i in range(1, n):
            place(a + (b - a) * i / n)

    def rail_run(kind, fixed, a, b):
        ends = trim(a, b)
        if not ends:
            return
        a, b = ends
        if kind == 'along':
            box(fixed - rail_w / 2.0, fixed + rail_w / 2.0, a, b, 34.0, 36.2, 'rail')
            box(fixed - 1.25, fixed + 1.25, a, b, 4.0, 5.5, 'rail')
            pickets(lambda t: post_at(fixed, t, 1.5, 6.0, 34.0, 'rail'), a, b)
        else:
            box(a, b, fixed - rail_w / 2.0, fixed + rail_w / 2.0, 34.0, 36.2, 'rail')
            box(a, b, fixed - 1.25, fixed + 1.25, 4.0, 5.5, 'rail')
            pickets(lambda t: post_at(t, fixed, 1.5, 6.0, 34.0, 'rail'), a, b)

    rail_run('span', side0, span_house, outer_line)
    rail_run('span', side1, span_house, outer_line)
    if plan['stairs']:
        rail_run('along', outer_line, side0, plan['gap0'])
        rail_run('along', outer_line, plan['gap1'], side1)
        _add_deck_stairs(
            faces, plan, board_top, board_bot,
            frame_bot if has_frame else None)
    else:
        rail_run('along', outer_line, side0, side1)


def _drawn_deck_frame(house_bb, bb, tol=30.0):
    """Ledger frame of a drawn deck that meets the house (same rule as the take-off:
    the deck edge within about 2 ft of the house), else None (freestanding)."""
    if not house_bb or not bb:
        return None
    side, _d = _side_and_depth(house_bb, bb)
    if not side:
        return None
    hx0, hy0, hx1, hy1 = [float(v) for v in house_bb]
    x0, y0, x1, y1 = [float(v) for v in bb]
    if side == 'rear':
        fr = dict(side_x=False, house=y0, outer=y1, outward=1.0, along0=x0, along1=x1); g = y0 - hy1
    elif side == 'front':
        fr = dict(side_x=False, house=y1, outer=y0, outward=-1.0, along0=x0, along1=x1); g = hy0 - y1
    elif side == 'left':
        fr = dict(side_x=True, house=x1, outer=x0, outward=-1.0, along0=y0, along1=y1); g = hx0 - x1
    else:
        fr = dict(side_x=True, house=x0, outer=x1, outward=1.0, along0=y0, along1=y1); g = x0 - hx1
    if g > tol:
        return None
    fr['side'] = side
    return fr


def _deck_outer_enclosed(fr, house_items, tol=6.0):
    """Walk #39 (Appalachian Dogtrot Cabin): True when a deck/porch's outer edge
    butts against another 1st-story house room (a breezeway sandwiched between
    two pens), so its cover spans wall-to-wall on two ledgers instead of placing
    posts, beam, and overhang inside the opposite room."""
    if not fr or not house_items:
        return False
    sx = bool(fr['side_x'])
    outer = float(fr['outer'])
    a0, a1 = sorted((float(fr['along0']), float(fr['along1'])))
    L = a1 - a0
    if L < 12.0:
        return False
    import takeoff_rules as _dd
    covered = 0.0
    for d in house_items:
        if not isinstance(d, dict) or d.get('type') != 'room':
            continue
        if _dd.stored_kind(d) in ('Deck', 'Porch', 'Patio'):
            continue
        if _item_story(d) != 1:
            continue
        rx0, ry0 = float(d.get('x', 0.0)), float(d.get('y', 0.0))
        rx1, ry1 = rx0 + float(d.get('w', 0.0)), ry0 + float(d.get('h', 0.0))
        if sx:
            edge = rx1 if fr['outward'] < 0 else rx0
            if abs(edge - outer) <= tol:
                ov = min(a1, ry1) - max(a0, ry0)
                if ov > 0:
                    covered += ov
        else:
            edge = ry1 if fr['outward'] < 0 else ry0
            if abs(edge - outer) <= tol:
                ov = min(a1, rx1) - max(a0, rx0)
                if ov > 0:
                    covered += ov
    return covered >= 0.5 * L


def _room_cover(room, plan_cover):
    """H-plan walk bug 4: a deck / porch room's own cover (its 'deck_cover'), else the
    plan-wide Deck cover."""
    own = room.get('deck_cover') if isinstance(room, dict) else None
    if isinstance(own, dict) and own.get('style'):
        return own
    return plan_cover


# -- Wrap-Around Porch Farmhouse walk (#33) bug 2 -----------------------------
_WRAP_TOL = 4.0          # edges within 4 in count as touching


def _wrap_deck_level(deck, lay, foundation):
    """Walking-surface height of a Kind deck as drawn (story-aware)."""
    try:
        return round(float(lay.get('height_in') or 0.0), 1)
    except (TypeError, ValueError):
        return 0.0


def _wrap_shared_seams(decks, tol=_WRAP_TOL):
    """Shared interior seams between Kind decks / porches at the same story and
    the same surface height that touch edge to edge (an L-shaped wrap-around
    porch built from two Deck-tool decks).

    decks: [(room dict, design dict)]. Returns {id(room): {edge: [(lo, hi)]}}
    with the shared stretch of each deck edge in inches along that edge from
    its low end (x0 for y edges, y0 for x edges), plus the seam list.
    """
    out = {}
    seams = []
    info = []
    for room, lay in decks:
        if not lay or lay.get('patio'):
            continue
        bb = lay.get('bb')
        if not bb:
            continue
        info.append((room, lay, tuple(float(v) for v in bb),
                     _item_story(room), _wrap_deck_level(room, lay, None)))
    for i in range(len(info)):
        for j in range(i + 1, len(info)):
            ra, la, a, sa, ha = info[i]
            rb, lb, b, sb, hb = info[j]
            if sa != sb or abs(ha - hb) > 1.0:
                continue
            ax0, ay0, ax1, ay1 = a
            bx0, by0, bx1, by1 = b
            # vertical seam (constant x): A's right edge against B's left edge or vice versa
            for ea, eb, xa, xb in (('x1', 'x0', ax1, bx0), ('x0', 'x1', ax0, bx1)):
                if abs(xa - xb) <= tol:
                    lo, hi = max(ay0, by0), min(ay1, by1)
                    if hi - lo > 6.0:
                        out.setdefault(id(ra), {}).setdefault(ea, []).append((lo, hi))
                        out.setdefault(id(rb), {}).setdefault(eb, []).append((lo, hi))
                        seams.append({'axis': 'x', 'at': (xa + xb) / 2.0, 'lo': lo, 'hi': hi,
                                      'a': ra, 'b': rb, 'ea': ea, 'eb': eb,
                                      'abb': a, 'bbb': b, 'la': la, 'lb': lb})
            # horizontal seam (constant y)
            for ea, eb, ya, yb in (('y1', 'y0', ay1, by0), ('y0', 'y1', ay0, by1)):
                if abs(ya - yb) <= tol:
                    lo, hi = max(ax0, bx0), min(ax1, bx1)
                    if hi - lo > 6.0:
                        out.setdefault(id(ra), {}).setdefault(ea, []).append((lo, hi))
                        out.setdefault(id(rb), {}).setdefault(eb, []).append((lo, hi))
                        seams.append({'axis': 'y', 'at': (ya + yb) / 2.0, 'lo': lo, 'hi': hi,
                                      'a': ra, 'b': rb, 'ea': ea, 'eb': eb,
                                      'abb': a, 'bbb': b, 'la': la, 'lb': lb})
    return out, seams


def _wrap_edge_gaps(shared, room, bb):
    """{edge: [(p0, p1)]} shared stretches as offsets along each edge."""
    got = shared.get(id(room)) or {}
    x0, y0, x1, y1 = [float(v) for v in bb]
    res = {}
    for e, spans in got.items():
        base = x0 if e in ('y0', 'y1') else y0
        res[e] = [(max(0.0, lo - base), hi - base) for lo, hi in spans]
    return res


def _clip_poly_halfplane(pts, fn):
    """Sutherland-Hodgman clip of a 3D polygon to fn(p) >= 0 (z follows the edge)."""
    out = []
    n = len(pts)
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        fa, fb = fn(a), fn(b)
        if fa >= -1e-9:
            out.append(a)
        if (fa >= -1e-9) != (fb >= -1e-9):
            t = fa / (fa - fb)
            out.append(tuple(a[k] + (b[k] - a[k]) * t for k in range(3)))
    return out if len(out) >= 3 else []


def _wrap_cover_slot(covers, room, faces_len):
    covers[id(room)] = [faces_len, None, None, None]


def _wrap_cover_done(covers, room, faces, fr, cv):
    c = covers.get(id(room))
    if c is None:
        return
    c[1] = len(faces)
    c[2] = dict(fr)
    c[3] = str((cv or {}).get('style') or '')


def _poly_area_xy(pts):
    a = 0.0
    for i in range(len(pts)):
        x0, y0 = pts[i][0], pts[i][1]
        x1, y1 = pts[(i + 1) % len(pts)][0], pts[(i + 1) % len(pts)][1]
        a += x0 * y1 - x1 * y0
    return abs(a) / 2.0


def _wrap_split(vs, tests):
    """(inside, [outside pieces]) for the convex region where every test(p) >= 0."""
    inside = list(vs)
    outside = []
    for t in tests:
        if not inside:
            break
        o = _clip_poly_halfplane(inside, lambda p, t=t: -t(p))
        if o and _poly_area_xy(o) > 0.01:
            outside.append(o)
        inside = _clip_poly_halfplane(inside, t)
        if inside and _poly_area_xy(inside) <= 0.01:
            inside = []
    return inside, outside


def _wrap_miter_covers(faces, seams, covers):
    """Wrap-Around Porch Farmhouse walk (#33) bug 2b.

    Two covered decks meeting at an L corner each carry a shed roof falling away
    from its own house wall. In the corner square (past the shared seam, on the
    deck that runs along the seam) one roof is at its wall height while the other
    has risen toward its eave, so they meet with a vertical step. Each awning is
    mitred on the 45-degree line from the inside corner: the roof of the deck
    beside the corner square is extended into it (its plane is constant along its
    wall) and each roof keeps only the part on its own side of the mitre, so the
    roofs meet on one line at the same height.
    covers: {id(room): [start, end, frame, style]}
    """
    owner = {}
    for key, c in covers.items():
        if c[1] is None:
            continue
        for i in range(c[0], c[1]):
            if isinstance(faces[i], dict):
                owner[id(faces[i])] = key
    # cuts[key] = list of (corner-region tests, keep test)
    cuts = {}
    extras = {}
    for sm in seams:
        for room, other, e_self in ((sm['a'], sm['b'], sm['ea']), (sm['b'], sm['a'], sm['eb'])):
            cov = covers.get(id(room))
            ocov = covers.get(id(other))
            if not cov or not ocov or cov[1] is None or ocov[1] is None:
                continue
            if cov[3] != 'awning' or ocov[3] != 'awning':
                continue
            fr, ofr = cov[2], ocov[2]
            if bool(fr['side_x']) == bool(ofr['side_x']):
                continue
            k = 0 if fr['side_x'] else 1        # across this deck (house -> outer)
            m = 1 - k                          # along this deck
            seam_along_deck = (sm['axis'] == 'x') == bool(fr['side_x'])
            if not seam_along_deck:
                continue                       # the corner square is on the other deck
            seam_at = float(sm['at'])
            hs, ow = float(fr['house']), float(fr['outward'])
            ohs, oow = float(ofr['house']), float(ofr['outward'])
            # Walk #39 (Appalachian Dogtrot Cabin): a T-junction (where this deck
            # continues past both ends of the seam, or the other deck is a breezeway
            # enclosed between two house rooms) is not an L-corner; keep this porch
            # unbroken and trim only the other cover's overhang back to the seam.
            ra0, ra1 = sorted((float(fr['along0']), float(fr['along1'])))
            if ((ra0 < float(sm['lo']) - 12.0 and ra1 > float(sm['hi']) + 12.0)
                    or ofr.get('enclosed_outer')):
                side_other = -1.0 if e_self in ('x1', 'y1') else 1.0
                cuts.setdefault(id(other), []).append((
                    [lambda p, k=k, seam_at=seam_at, side_other=side_other: (p[k] - seam_at) * side_other,
                     lambda p, m=m, lo=sm['lo']: p[m] - lo,
                     lambda p, m=m, hi=sm['hi']: hi - p[m]],
                    lambda p: -1.0))
                # Also clamp/drop vertical edge faces of 'other' that poke past seam_at
                # (their XY area is 0 so _wrap_split skips them).
                for ii in range(ocov[0], ocov[1]):
                    ff = faces[ii]
                    if not isinstance(ff, dict) or 'v' not in ff:
                        continue
                    fvs = [tuple(float(q) for q in v[:3]) for v in ff['v']]
                    if _poly_area_xy(fvs) > 0.01:
                        continue
                    if not any(sm['lo'] - 1.0 <= v[m] <= sm['hi'] + 1.0 for v in fvs):
                        continue
                    if all((v[k] - seam_at) * side_other > 0.05 for v in fvs):
                        ff['_drop_t_seam'] = True
                    elif any((v[k] - seam_at) * side_other > 0.05 for v in fvs):
                        ff['v'] = [tuple(seam_at if kk == k and (v[k] - seam_at) * side_other > 0.05
                                         else v[kk] for kk in range(3)) for v in fvs]
                continue
            # this deck (runs along the seam): mitre inside the seam stretch
            region = [lambda p, m=m, lo=sm['lo']: p[m] - lo,
                      lambda p, m=m, hi=sm['hi']: hi - p[m]]
            cuts.setdefault(id(room), []).append((
                region, lambda p, k=k, m=m, hs=hs, ow=ow, ohs=ohs, oow=oow:
                (p[k] - hs) * ow - (p[m] - ohs) * oow))
            # the other deck: its roof (+ framing) extends past the seam into the
            # corner square and keeps its side of the mitre
            ok = 0 if ofr['side_x'] else 1
            side_other = -1.0 if e_self in ('x1', 'y1') else 1.0   # this deck's side of the seam
            o_lo = o_hi = None
            for i in range(cov[0], cov[1]):
                f = faces[i]
                if not isinstance(f, dict) or 'v' not in f:
                    continue
                vals = [v[k] for v in f['v']]
                o_lo = min(vals) if o_lo is None else min(o_lo, min(vals))
                o_hi = max(vals) if o_hi is None else max(o_hi, max(vals))
            far = o_lo if side_other < 0 else o_hi
            new_faces = []
            for i in range(ocov[0], ocov[1]):
                f = faces[i]
                if not isinstance(f, dict) or 'v' not in f:
                    continue
                if f.get('detail') in ('coverrafter', 'coverpost') or f.get('m') == 'foundation':
                    continue
                vs = [tuple(float(q) for q in v[:3]) for v in f['v']]
                k_vals = [v[k] for v in vs]
                if max(k_vals) - min(k_vals) < 6.0:
                    continue
                if not any((v[k] - seam_at) * side_other < -0.5 for v in vs):
                    continue
                nv = []
                for v in vs:
                    if (v[k] - seam_at) * side_other < -0.5:
                        v = tuple(far if kk == k else v[kk] for kk in range(3))
                    nv.append(v)
                nv = _clip_poly_halfplane(nv, lambda p, k=k, seam_at=seam_at, side_other=side_other:
                                          (p[k] - seam_at) * side_other)
                if nv:
                    nv = _clip_poly_halfplane(nv, lambda p, m=m, lo=sm['lo']: p[m] - lo)
                if nv:
                    nv = _clip_poly_halfplane(nv, lambda p, m=m, hi=sm['hi']: hi - p[m])
                if nv:
                    # keep the other roof's side of the mitre: dist_other >= dist_self
                    nv = _clip_poly_halfplane(nv, lambda p, k=k, m=m, hs=hs, ow=ow, ohs=ohs, oow=oow:
                                              (p[m] - ohs) * oow - (p[k] - hs) * ow)
                if nv and _poly_area_xy(nv) > 0.05:
                    g = dict(f)
                    g['v'] = [tuple(q) for q in nv]
                    new_faces.append(g)
            extras.setdefault(id(other), []).extend(new_faces)
            # the other deck's own overhang crossing the seam inside the corner
            # stretch is trimmed back to the seam so it does not poke past the mitre
            cuts.setdefault(id(other), []).append((
                [lambda p, k=k, seam_at=seam_at, side_other=side_other: (p[k] - seam_at) * side_other,
                 lambda p, m=m, lo=sm['lo']: p[m] - lo,
                 lambda p, m=m, hi=sm['hi']: hi - p[m]],
                lambda p: 1.0))
    if not cuts and not extras:
        return
    out = []
    n = len(faces)
    i = 0
    while i < n:
        f = faces[i]
        key = owner.get(id(f)) if isinstance(f, dict) else None
        if key is None:
            out.append(f)
            i += 1
            continue
        block = []
        while i < n and isinstance(faces[i], dict) and owner.get(id(faces[i])) == key:
            block.append(faces[i])
            i += 1
        for f in block:
            if f.pop('_drop_t_seam', False):
                continue
            pieces = [[tuple(float(q) for q in v[:3]) for v in f['v']]]
            changed = False
            for region, keep in cuts.get(key, []):
                nxt = []
                for piece in pieces:
                    inside, outside = _wrap_split(piece, region)
                    nxt.extend(outside)
                    if inside:
                        kept = _clip_poly_halfplane(inside, keep)
                        if kept and _poly_area_xy(kept) > 0.01:
                            nxt.append(kept)
                        if len(kept or []) != len(inside) or kept != inside:
                            changed = True
                    if outside and inside:
                        changed = True
                pieces = nxt
            if not changed:
                out.append(f)
                continue
            for piece in pieces:
                g = dict(f)
                g['v'] = [tuple(q) for q in piece]
                out.append(g)
        out.extend(extras.get(key, []))
    faces[:] = out


def _add_deck_cover(faces, fr, cfg, wall_h, grade, deck_h_in=None, stair_gap=None):
    """Attached awning / pergola over a drawn deck (owner t815u). The counts come from
    deck_cover.plan, the same plan the take-off lists. A deck with its own Kind and
    height (deck_h_in) stands its cover posts on the real grade."""
    import deck_cover as dc
    a0 = min(fr['along0'], fr['along1'])
    L = abs(fr['along1'] - fr['along0'])
    D = abs(fr['outer'] - fr['house'])
    # CQ-05: the takeoff plans the cover on the deck height it lists for the deck posts
    # (post_height_ft); the 3D cover uses the same number, so post lengths match.
    _fl = framing_layout
    deck_h = _fl.deck_height_in(_EST_SETTINGS) if deck_h_in is None else float(deck_h_in)
    cp = dc.plan(L, D, cfg, wall_h, deck_h, stair_gap=stair_gap)
    if not cp:
        return None
    if deck_h_in is None:
        grade = -deck_h
    sx, h, o = fr['side_x'], fr['house'], fr['outward']

    def P(s, a, z):
        return _deck_point(sx, h + o * s, a0 + a, z)

    def box(s0, s1, a_0, a_1, z0, z1, mat, det=None, rgb=None):
        S0, S1 = sorted((h + o * s0, h + o * s1))
        A0, A1 = sorted((a0 + a_0, a0 + a_1))
        if S1 - S0 < 0.1 or A1 - A0 < 0.1 or z1 - z0 < 0.1:
            return
        pts = ([(S0, A0), (S1, A0), (S1, A1), (S0, A1)] if sx
               else [(A0, S0), (A1, S0), (A1, S1), (A0, S1)])
        st = len(faces)
        _prism(faces, pts, z0, z1, mat, 1)
        if det or rgb:
            _tag_faces(faces, st, det, rgb)

    zb, zl, bd, ps = cp['z_beam'], cp['z_ledger'], dc.BEAM_DEPTH_IN, dc.POST_IN
    enclosed = bool(fr.get('enclosed_outer'))
    beam_s = D + ps / 2.0 + 1.0               # post / beam line just outside the rim
    end_s = D if enclosed else beam_s + dc.OVERHANG_IN
    if not enclosed:
        for a in cp['posts']:
            box(beam_s - 6.0, beam_s + 6.0, a - 6.0, a + 6.0, grade - 1.0, grade + 2.0, 'foundation')
            box(beam_s - ps / 2, beam_s + ps / 2, a - ps / 2, a + ps / 2, grade + 2.0, zb - bd,
                'cover_frame', 'coverpost')
            _tally('cover_post')
        _b_lo = 0.0 if fr.get('no_overhang_lo') else -6.0
        _b_hi = L if fr.get('no_overhang_hi') else L + 6.0
        box(beam_s - 1.5, beam_s + 1.5, _b_lo, _b_hi, zb - bd, zb, 'cover_frame')
    if cp['style'] == 'awning':
        rd = cp['rdepth']
        box(0.0, 1.5, 0.0, L, zl - 7.25, zl, 'cover_frame')                    # ledger
        box(0.0, 0.3, 0.0, L, zl, zl + 4.0, 'sill', 'threshold', '#b9bec2')     # flashing
        if enclosed:
            box(D - 1.5, D, 0.0, L, zl - 7.25, zl, 'cover_frame')               # opposite-wall ledger
            box(D - 0.3, D, 0.0, L, zl, zl + 4.0, 'sill', 'threshold', '#b9bec2')
        ztb = zb + rd

        def ztop(s):
            return zl if enclosed else zl + (ztb - zl) * (s / beam_s)
        r_end = D - 1.5 if enclosed else end_s
        for a in cp['rafters']:
            st = len(faces)
            _sloped_board(faces, P(1.5, a, ztop(1.5)), P(r_end, a, ztop(r_end)), 1.5, rd,
                          -1e4, 'cover_frame')
            _tag_faces(faces, st, 'coverrafter')
        lift = 0.0
        for s in cp['purlins']:
            if enclosed and s > D - 3.0:
                continue
            s_ = min(max(s, 3.0), (D - 3.0) if enclosed else (end_s - 2.0))
            z = ztop(s_)
            box(s_ - 1.75, s_ + 1.75, 0.0, L, z, z + 1.5, 'cover_frame')
            lift = 1.5
        mat, det = {'metal': ('roof', 'metal'), 'shingles': ('roof', None),
                    'polycarbonate': ('glass', None)}[cp['roofing']]
        st = len(faces)
        roof_end = D if enclosed else end_s + 1.0
        _rt_lo = float(fr.get('roof_trim_lo') or 0.0)
        _rt_hi = float(fr.get('roof_trim_hi') or 0.0)
        _r_lo = _rt_lo if (_rt_lo > 0 or fr.get('no_overhang_lo')) else -1.0
        _r_hi = (L - _rt_hi) if (_rt_hi > 0 or fr.get('no_overhang_hi')) else L + 1.0
        _r_mid = (_r_lo + _r_hi) * 0.5
        _sloped_board(faces, P(0.0, _r_mid, ztop(0.0) + lift + 0.5),
                      P(roof_end, _r_mid, ztop(roof_end) + lift + 0.5), max(1.0, _r_hi - _r_lo), 0.5,
                      -1e4, mat)
        if det:
            _tag_faces(faces, st, det)
    else:
        box(0.0, 1.5, 0.0, L, zb, zb + 7.25, 'cover_frame')                     # ledger
        if enclosed:
            box(D - 1.5, D, 0.0, L, zb, zb + 7.25, 'cover_frame')
        r_end = D - 1.5 if enclosed else end_s
        for a in cp['rafters']:
            box(1.5, r_end, a - 0.75, a + 0.75, zb, zb + 7.25, 'cover_frame', 'coverrafter')
        for s in cp['slats']:
            if enclosed and s > D - 1.5:
                continue
            box(s - 0.75, s + 0.75, -12.0, L + 12.0, zb + 7.25, zb + 8.75, 'cover_frame', 'coverslat')
    return cp


def _add_drawn_deck(faces, bb, foundation, surface=None, frame=None,
                    house_rooms=None, spacing=None, drawn_posts=None):
    """A deck that is already on the plan, sitting on its own footprint. Its framing is
    the takeoff's (framing_layout.deck_layout: _calc_house_deck's ledger rule, joist size
    and count, beam table and posts per beam)."""
    if not bb:
        return
    x0, y0, x1, y1 = [float(v) for v in bb]
    if x1 - x0 < 36.0 or y1 - y0 < 36.0:
        return
    _fl = framing_layout
    grade = _grade_z(foundation)
    top = 0.0
    if _EST_SETTINGS is not None:
        # The deck stands as high above grade as the deck settings say (the
        # takeoff's post height), not at the house floor level.
        top = grade + float(_fl.deck_height_in(_EST_SETTINGS))
    bot = max(grade + 0.35, top - 1.0)
    _prism(faces, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], bot, top, 'deck', 1)
    lay = _fl.deck_layout((x0, y0, x1, y1), house_rooms, _fl_settings(foundation), spacing)
    frame_top = bot - 0.05
    frame_bot = frame_top - lay['depth']
    if frame_bot < grade + 0.35:
        frame_bot = grade + 0.35
    t = 1.5
    if frame_top - frame_bot >= 1.6:
        lx = lay['ledger_axis'] == 'x'      # ledger and rim run along x; joists along y
        edge = lay['edge']
        # Ledger on the house side; outer rim(s) on the other side(s).
        if lx:
            sides = {'y0': [(x0, y0), (x1, y0), (x1, y0 + t), (x0, y0 + t)],
                     'y1': [(x0, y1 - t), (x1, y1 - t), (x1, y1), (x0, y1)]}
        else:
            sides = {'x0': [(x0, y0), (x0 + t, y0), (x0 + t, y1), (x0, y1)],
                     'x1': [(x1 - t, y0), (x1, y0), (x1, y1), (x1 - t, y1)]}
        for k, pts in sides.items():
            _prism(faces, pts, frame_bot, frame_top, 'deck_frame', 1)
            _tally('deck_ledger' if k == edge else 'deck_rim')
        if (surface or {}).get('material') == 'composite':
            # Composite fascia on the open sides (take-off: composite fascia board).
            th = 0.75
            skip = {'rear': 'y0', 'front': 'y1', 'left': 'x1', 'right': 'x0'}.get(
                (frame or {}).get('side'))
            edges = {'y0': [(x0 - th, y0 - th), (x1 + th, y0 - th), (x1 + th, y0), (x0 - th, y0)],
                     'y1': [(x0 - th, y1), (x1 + th, y1), (x1 + th, y1 + th), (x0 - th, y1 + th)],
                     'x0': [(x0 - th, y0), (x0, y0), (x0, y1), (x0 - th, y1)],
                     'x1': [(x1, y0), (x1 + th, y0), (x1 + th, y1), (x1, y1)]}
            for k, pts in edges.items():
                if k == skip:
                    continue
                st = len(faces)
                _prism(faces, pts, frame_bot, top, 'trim', 1)
                _tag_faces(faces, st, 'deckfascia')
        # Joists: the takeoff count, ceil(ledger / spacing) + 1, end joists included.
        for off in lay['joists']:
            off = min(max(off, 0.75), lay['ledger_in'] - 0.75)
            if lx:
                pts = [(x0 + off - 0.75, y0 + t), (x0 + off + 0.75, y0 + t),
                       (x0 + off + 0.75, y1 - t), (x0 + off - 0.75, y1 - t)]
            else:
                pts = [(x0 + t, y0 + off - 0.75), (x1 - t, y0 + off - 0.75),
                       (x1 - t, y0 + off + 0.75), (x0 + t, y0 + off + 0.75)]
            _prism(faces, pts, frame_bot, frame_top, 'deck_frame', 1)
            _tally('deck_joist')
        # Beam line(s) under the joists near the open end(s); posts per beam to grade.
        span = lay['span_in']
        back = min(24.0, span / 4.0)
        if edge in ('y0', 'x0'):
            beam_s = [span - back]
        elif edge in ('y1', 'x1'):
            beam_s = [back]
        else:
            beam_s = [back, span - back]
        bw = 1.5 * max(1, lay['beam_plies']) / 2.0
        bz0 = frame_bot - lay['beam_depth']
        ps = lay['post_in']
        if bz0 - grade >= 2.0:
            for s_ in beam_s:
                if lx:
                    pts = [(x0, y0 + s_ - bw), (x1, y0 + s_ - bw),
                           (x1, y0 + s_ + bw), (x0, y0 + s_ + bw)]
                else:
                    pts = [(x0 + s_ - bw, y0), (x0 + s_ + bw, y0),
                           (x0 + s_ + bw, y1), (x0 + s_ - bw, y1)]
                _prism(faces, pts, bz0, frame_bot, 'deck_frame', 1)
                _tally('deck_beam')
                if drawn_posts:
                    continue
                for a in lay['posts']:
                    a = min(max(a, ps / 2.0), lay['ledger_in'] - ps / 2.0)
                    px, py = (x0 + a, y0 + s_) if lx else (x0 + s_, y0 + a)
                    _axis_box(faces, px, py, 10.0, 10.0, grade, grade + 6.0, 'foundation', 1)
                    if bz0 - (grade + 5.8) > 0.5:
                        s0 = len(faces)
                        _axis_box(faces, px, py, ps, ps, grade + 5.8, bz0, 'porch', 1)
                        _tag_faces(faces, s0, 'woodpost')
                        _tally('deck_post')
            for d in drawn_posts or ():
                px, py = float(d.get('x', 0)), float(d.get('y', 0))
                pz = max(3.5, float(d.get('size', ps) or ps))
                _axis_box(faces, px, py, 10.0, 10.0, grade, grade + 6.0, 'foundation', 1)
                if bz0 - (grade + 5.8) > 0.5:
                    s0 = len(faces)
                    _axis_box(faces, px, py, pz, pz, grade + 5.8, bz0, 'porch', 1)
                    _tag_faces(faces, s0, 'woodpost')
                    _tally('deck_post')
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        _axis_box(faces, x, y, 3.5, 3.5, top, top + 40.0, 'rail', 1)
    rail_z0, rail_z1 = top + 34.0, top + 36.2
    _prism(faces, [(x0, y0), (x1, y0), (x1, y0 + t), (x0, y0 + t)],
           rail_z0, rail_z1, 'rail', 1)
    _prism(faces, [(x0, y1 - t), (x1, y1 - t), (x1, y1), (x0, y1)],
           rail_z0, rail_z1, 'rail', 1)
    _prism(faces, [(x0, y0), (x0 + t, y0), (x0 + t, y1), (x0, y1)],
           rail_z0, rail_z1, 'rail', 1)
    _prism(faces, [(x1 - t, y0), (x1, y0), (x1, y1), (x1 - t, y1)],
           rail_z0, rail_z1, 'rail', 1)



def _clip_halfplane(poly, nx, ny, c, keep_above):
    """Polygon cut to n.p >= c (keep_above) or n.p <= c (Sutherland-Hodgman)."""
    out = []
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        da = nx * a[0] + ny * a[1] - c
        db = nx * b[0] + ny * b[1] - c
        if not keep_above:
            da, db = -da, -db
        if da >= 0:
            out.append(a)
        if (da >= 0) != (db >= 0):
            t = da / (da - db)
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def _diagonal_boards(faces, bb, bw, gap, z0, z1):
    """Deck boards at 45 deg across the deck rectangle, each clipped to the edge."""
    x0, y0, x1, y1 = bb
    ux = uy = math.sqrt(0.5)                 # board run
    nx, ny = -uy, ux                         # across the boards
    rect = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    cs = [nx * p[0] + ny * p[1] for p in rect]
    p, hi = min(cs), max(cs)
    while p < hi - 0.01:
        q = min(p + bw, hi)
        poly = _clip_halfplane(_clip_halfplane(rect, nx, ny, p, True), nx, ny, q, False)
        if len(poly) >= 3:
            s0 = len(faces)
            _prism(faces, poly, z0, z1, 'deck', 1)
            _stamp_frame(faces, s0, 'deck', axis=(ux, uy, 0.0))
        p = q + gap


# Hillside walk want 1: railing looks per material (rail faces of a Kind deck).
DECK_RAIL_LOOKS = {'vinyl': (None, None), 'wood': ('wood', '#8d6239'),
                   # Cape Cod walk bug 7: composite rail is a crisp light grey, not a
                   # brown that read as stained wood next to a wood deck.
                   'composite': (None, '#a7a49d'), 'aluminum': (None, '#2b2b2b'),
                   'cable': (None, '#3a3a3a')}


def _tr_default():
    import takeoff_rules as _tr
    return float(_tr.DECK_DEFAULT_HEIGHT_IN)


def _slab_threshold_deck(lay, deck, foundation, house_items=None):
    """Flat-coastal walk bug 1: a 1st-floor Deck / Porch attached to a house on a
    Concrete Pad (Slab) meets the slab floor (door sill at z = 0), not the saved
    crawl-height default (Deck height 3' above grade), which put the deck ~29 in
    above the floor and across the lower part of the 1st-floor exterior doors.
    Only 3D is adjusted, so saved plans render cleanly without being rewritten and
    the takeoff / Code Check keep reading the entered height."""
    # Brick Saltbox walk (#27) bug 1: a basement foundation (first floor at z = 0,
    # grade -6.15) gets the same threshold treatment as a slab.
    if foundation not in ('slab', 'basement') or not lay or lay.get('patio'):
        return lay
    # A slab house never takes a ledger (takeoff_rules.ledger_allowed), so an
    # attached-looking slab deck is designed 'freestanding'; go by the deck
    # actually touching a 1st-floor house room / wall edge instead.
    if not isinstance(deck, dict):
        return lay
    import takeoff_rules as _tr0
    if lay.get('attachment') != 'attached' and not _tr0.touching_edges(
            lay['bb'], [h for h in (house_items or []) if _item_story(h) == 1]):
        return lay
    if _item_story(deck) != 1:
        return lay
    try:
        if float(deck.get('elev_in') or 0.0) > 1.0:
            return lay
    except (TypeError, ValueError):
        pass
    # Only the untouched default (Deck height 3', or blank) drops to the slab;
    # a height the user typed (e.g. a raised 5' deck) is kept as entered.
    raw = deck.get('deck_height_in')
    if raw not in (None, ''):
        try:
            if abs(float(raw) - _tr_default()) > 0.01:
                return lay
        except (TypeError, ValueError):
            return lay
    grade = _grade_z(foundation)
    h = float(lay.get('height_in') or 0.0)
    if grade + h <= 0.5:          # already at (or below) the slab threshold
        return lay
    import takeoff_rules as _tr
    new_h = max(0.0, -float(grade))   # deck surface at the finished floor, z = 0
    out = dict(lay)
    out['height_in'] = new_h
    out['slab_threshold'] = True
    if foundation == 'basement':
        out['basement_threshold'] = True
    if str(deck.get('stairs_to_grade') or 'auto') == 'none':
        out['stairs'] = _tr.stair_design(0)
    else:
        out['stairs'] = _tr.stair_design(new_h)
    # A railing the user picked stays, sitting on the lowered deck surface;
    # otherwise IRC R312.1.1 (guard only when the drop is over 30 in).
    if deck.get('rail_material'):
        out['guard'] = True
    else:
        out['guard'] = _tr.guard_required(new_h)
    return out


def _upper_story_deck(lay, deck, foundation, wall_h):
    """Timber-Frame Mountain Lodge walk (#29) bug 1: a Deck / Porch drawn on an
    upper story (_story >= 2, e.g. a 2nd-story balcony with elev_in 96) sat at the
    saved ground-deck height (Deck height 3' above grade) with a short ground stair
    flight, across the 1st-floor windows below and under a floating upper door.
    Its surface now sits at its story floor level: elev_in when set, else the story
    stack. Support posts run from the raised framing down to grade. No ground stair
    flight is drawn from an upper balcony (Stairs only offers auto / none).
    Decks on story 1 keep their height even when they carry an elev_in (the
    Hillside rear deck and Modern Contemporary south porch store elev_in 96)."""
    if not lay or lay.get('patio') or not isinstance(deck, dict):
        return lay
    story = _item_story(deck)
    if story < 2:
        return lay
    elev = _num_or_none(deck.get('elev_in'))
    if elev is None or elev <= 1.0:
        elev = _story_z0(story, wall_h)
    grade = _grade_z(foundation)
    new_h = float(elev) - float(grade)
    if new_h <= float(lay.get('height_in') or 0.0) + 0.5:
        return lay
    import takeoff_rules as _tr
    out = dict(lay)
    out['height_in'] = new_h
    out['upper_story_deck'] = True
    out['guard'] = True
    if str(deck.get('stairs_to_grade') or 'auto') != 'yes':
        out['stairs'] = _tr.stair_design(0)
        out['stairs_off'] = True
    return out



def _wrap_post_inside_seam(shared, bb, x, y, end_tol=3.0):
    """True when a corner post at (x, y) stands strictly inside a shared seam."""
    if not shared:
        return False
    x0, y0, x1, y1 = bb
    for e, spans in shared.items():
        if e == 'x0' and abs(x - x0) < 0.5 or e == 'x1' and abs(x - x1) < 0.5:
            p, base = y, y0
        elif e == 'y0' and abs(y - y0) < 0.5 or e == 'y1' and abs(y - y1) < 0.5:
            p, base = x, x0
        else:
            continue
        for lo, hi in spans:
            if lo + end_tol < p - base < hi - end_tol:
                return True
    return False


def _add_kind_deck(faces, g, foundation, house_items, design=None, terrain_z=None,
                   shared_edges=None):
    start = len(faces)
    _add_kind_deck_body(faces, g, foundation, house_items, design, terrain_z=terrain_z,
                        shared_edges=shared_edges)
    det, rgb = DECK_RAIL_LOOKS.get(str((design or {}).get('rail_material') or 'vinyl'),
                                   (None, None))
    if rgb:
        for f in faces[start:]:
            if f.get('m') == 'rail':
                if 'rgb' not in f:
                    f['rgb'] = rgb
                if det and not f.get('cable'):
                    f['detail'] = det


def _add_kind_deck_body(faces, g, foundation, house_items, design=None, terrain_z=None,
                        shared_edges=None):
    """Deck feature: a Deck / Porch room with a saved Kind. Framing comes from
    takeoff_rules.design_deck (the same design the estimator and Code Check read)."""
    import takeoff_rules as dd
    lay = design
    if lay is None:
        return
    x0, y0, x1, y1 = lay['bb']
    grade = _grade_z(foundation)
    top = grade + float(lay['height_in'])
    if lay.get('patio'):
        _prism(faces, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], grade, grade + 4.0, 'foundation', 1)
        return
    t = 1.5
    board = 1.0 if lay['decking'] == '5/4 wood' else 1.5
    # decking boards, perpendicular to the joists, or at 45 deg when laid diagonal
    bw, gap = 5.5, lay['decking_gap_in']
    along_x = lay['joist_axis'] == 'y'      # joists run along y -> boards run along x
    if lay.get('decking_diagonal'):
        _diagonal_boards(faces, (x0, y0, x1, y1), bw, gap, top - board, top)
    else:
        lo, hi = (y0, y1) if along_x else (x0, x1)
        p = lo
        while p < hi - 0.01:
            q = min(p + bw, hi)
            pts = ([(x0, p), (x1, p), (x1, q), (x0, q)] if along_x
                   else [(p, y0), (q, y0), (q, y1), (p, y1)])
            _prism(faces, pts, top - board, top, 'deck', 1)
            p = q + gap
    frame_top = top - board - 0.05
    depth = framing_layout.joist_depth_in(lay['joist_size'], 7.25)
    frame_bot = max(grade + 0.35, frame_top - depth)
    lx = along_x                           # ledger / beams run along x
    # rim / ledger on the two edges across the joists
    if lx:
        sides = {'y0': [(x0, y0), (x1, y0), (x1, y0 + t), (x0, y0 + t)],
                 'y1': [(x0, y1 - t), (x1, y1 - t), (x1, y1), (x0, y1)]}
        ends = {'x0': [(x0, y0 + t), (x0 + t, y0 + t), (x0 + t, y1 - t), (x0, y1 - t)],
                'x1': [(x1 - t, y0 + t), (x1, y0 + t), (x1, y1 - t), (x1 - t, y1 - t)]}
    else:
        sides = {'x0': [(x0, y0), (x0 + t, y0), (x0 + t, y1), (x0, y1)],
                 'x1': [(x1 - t, y0), (x1, y0), (x1, y1), (x1 - t, y1)]}
        ends = {'y0': [(x0 + t, y0), (x1 - t, y0), (x1 - t, y0 + t), (x0 + t, y0 + t)],
                'y1': [(x0 + t, y1 - t), (x1 - t, y1 - t), (x1 - t, y1), (x0 + t, y1)]}
    led = (lay.get('ledger') or {}).get('edge')
    for k, pts in sides.items():
        _prism(faces, pts, frame_bot, frame_top, 'deck_frame', 1)
        _tally('deck_ledger' if k == led else 'deck_rim')
    for pts in ends.values():
        _prism(faces, pts, frame_bot, frame_top, 'deck_frame', 1)
        _tally('deck_rim')
    n = lay['n_joists']
    for i in range(n):
        off = min(max(lay['ledger_in'] * i / max(1, n - 1), 0.75), lay['ledger_in'] - 0.75)
        if lx:
            pts = [(x0 + off - 0.75, y0 + t), (x0 + off + 0.75, y0 + t),
                   (x0 + off + 0.75, y1 - t), (x0 + off - 0.75, y1 - t)]
        else:
            pts = [(x0 + t, y0 + off - 0.75), (x1 - t, y0 + off - 0.75),
                   (x1 - t, y0 + off + 0.75), (x0 + t, y0 + off + 0.75)]
        _prism(faces, pts, frame_bot, frame_top, 'deck_frame', 1)
        _tally('deck_joist')
    bw2 = 1.5 * max(1, lay['beam_plies'])
    bd = framing_layout.joist_depth_in(lay['beam_member'], 9.25)
    bz0 = frame_bot - bd
    ps = 5.5 if lay['post_size'] == '6x6' else 3.5
    for s_ in lay['beams']:
        if lx:
            pts = [(x0, y0 + s_ - bw2 / 2), (x1, y0 + s_ - bw2 / 2),
                   (x1, y0 + s_ + bw2 / 2), (x0, y0 + s_ + bw2 / 2)]
        else:
            pts = [(x0 + s_ - bw2 / 2, y0), (x0 + s_ + bw2 / 2, y0),
                   (x0 + s_ + bw2 / 2, y1), (x0 + s_ - bw2 / 2, y1)]
        _prism(faces, pts, bz0, frame_bot, 'deck_frame', 1)
        _tally('deck_beam')
        for a in lay['posts']:
            a = min(max(a, ps / 2.0), lay['ledger_in'] - ps / 2.0)
            px, py = (x0 + a, y0 + s_) if lx else (x0 + s_, y0 + a)
            fd = float(lay.get('footing_dia_in') or 12)
            pg = float(terrain_z(px, py)) if terrain_z is not None else grade
            fbot = (pg - 4.0) if pg < grade - 0.5 else pg
            _axis_box(faces, px, py, fd, fd, fbot, pg + 2.0, 'foundation', 1)
            if bz0 - (pg + 2.0) > 0.5:
                s0 = len(faces)
                _axis_box(faces, px, py, ps, ps, pg + 2.0, bz0, 'porch', 1)
                _tag_faces(faces, s0, 'woodpost')
                _tally('deck_post')
    # Brick Saltbox walk (#27) bug 1: a basement deck lowered to the 1st-floor
    # threshold is only ~6 in over the high grade, but on the walkout side the
    # ground falls to the basement grade. Size its auto stairs and guard from the
    # drop to the ground actually under the deck's outer edge (Batch 16 walkout
    # deck posts / stairs), so the stair opening is cut in the railing and the
    # guard stays where the drop is over 30 in.
    if lay.get('basement_threshold') and terrain_z is not None:
        import takeoff_rules as _ddw
        _cx, _cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        _side_w = _deck_stair_side(lay, house_items)
        _ex, _ey = {'y0': (_cx, y0), 'y1': (_cx, y1),
                    'x0': (x0, _cy), 'x1': (x1, _cy)}.get(_side_w, (_cx, _cy))
        _gz_w = min(float(terrain_z(_ex, _ey)), float(terrain_z(_cx, _cy)))
        if _gz_w < grade - 1.0 and str(lay.get('stairs_to_grade') or 'auto') != 'none':
            _drop_w = top - _gz_w
            _stw = dict(lay.get('stairs') or {})
            _n_r = _ddw.deck_stair_risers(_drop_w)
            _stw['risers'] = _n_r
            _stw['treads'] = max(1, _n_r - 1)
            _stw['riser_in'] = _drop_w / max(1, _n_r)
            _stw['run_in'] = _stw['treads'] * float(_stw.get('tread_in') or 10.0)
            lay = dict(lay)
            lay['stairs'] = _stw
            if _drop_w > 30.0:
                lay['guard'] = True
    # guards on the open sides when the surface is more than 30 in above grade
    if lay['guard']:
        gh = lay['guard_height_in']
        is_cable = str(lay.get('rail_material') or '').lower() == 'cable'
        door_gaps = _deck_door_gaps(lay['bb'], house_items)
        _shared = shared_edges or {}
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            if _in_door_gap(door_gaps, x, y):
                continue
            # Walk #33 bug 2: no railing post strictly inside a shared seam with
            # the neighbouring deck (the seam ends keep their corner posts).
            if _wrap_post_inside_seam(_shared, (x0, y0, x1, y1), x, y):
                continue
            _axis_box(faces, x, y, 3.5, 3.5, top, top + gh, 'rail', 1)
        edges = [(x0, y0, x1, y0), (x0, y1, x1, y1), (x0, y0, x0, y1), (x1, y0, x1, y1)]
        names = ['y0', 'y1', 'x0', 'x1']
        stair = lay['stairs']
        stair_side = _deck_stair_side(lay, house_items)
        has_stairs = int(stair.get('risers', 0) or 0) >= 1 and int(stair.get('treads', 0) or 0) >= 1
        for (a0, b0, a1, b1), nm in zip(edges, names):
            if nm == led:
                continue
            horiz = b0 == b1
            L = (a1 - a0) if horiz else (b1 - b0)
            door_edge_gaps = []
            for (gx0, gy0, gx1, gy1) in door_gaps:
                if horiz and gy0 - 0.1 <= b0 <= gy1 + 0.1:
                    lo_, hi_ = max(0.0, gx0 - a0), min(L, gx1 - a0)
                elif not horiz and gx0 - 0.1 <= a0 <= gx1 + 0.1:
                    lo_, hi_ = max(0.0, gy0 - b0), min(L, gy1 - b0)
                else:
                    continue
                if hi_ - lo_ > 0.5:
                    door_edge_gaps.append((lo_, hi_))
            # Modern Contemporary walk bug 3 (owner check): cut top rail, bottom rail, and
            # infill cleanly across the deck stair opening between the two stair-head posts.
            all_gaps = list(door_edge_gaps)
            # Walk #33 bug 2: the stretch shared with an adjoining deck at the
            # same level is open (wrap-around porch corner), no railing.
            all_gaps.extend(_shared.get(nm) or ())
            if has_stairs and nm == stair_side:
                gap_c = float(stair['width_in'])
                s_lo, s_hi = max(0.0, L / 2.0 - gap_c / 2.0), min(L, L / 2.0 + gap_c / 2.0)
                if s_hi - s_lo > 0.5:
                    all_gaps.append((s_lo, s_hi))
            runs = _rail_runs(L, all_gaps) if all_gaps else [(0.0, L)]
            for p_, q_ in runs:
                if q_ - p_ < 0.5:
                    continue
                if horiz:
                    rp = [(a0 + p_, b0 - 0.75), (a0 + q_, b0 - 0.75), (a0 + q_, b0 + 0.75), (a0 + p_, b0 + 0.75)]
                else:
                    rp = [(a0 - 0.75, b0 + p_), (a0 + 0.75, b0 + p_), (a0 + 0.75, b0 + q_), (a0 - 0.75, b0 + q_)]
                _prism(faces, rp, top + gh - 2.0, top + gh, 'rail', 1)
                _prism(faces, rp, top + 2.0, top + 3.5, 'rail', 1)
            # Walkout ranch walk bug 2: a post stands at each door jamb (stair-head newel
            # posts are placed by _add_kind_deck_stair_rails).
            for lo_, hi_ in door_edge_gaps:
                for jp in (lo_ - 1.75, hi_ + 1.75):
                    if 1.75 <= jp <= L - 1.75 and not any(g0 < jp < g1 for g0, g1 in all_gaps):
                        jx, jy = (a0 + jp, b0) if horiz else (a0, b0 + jp)
                        if min(abs(jp), abs(jp - L)) > 2.0:
                            _axis_box(faces, jx, jy, 3.5, 3.5, top, top + gh, 'rail', 1)
            if is_cable:
                # Modern Contemporary walk bug 4: horizontal stainless-steel cable runs
                # (spaced < 4 in per IRC R312.1.3) instead of vertical balusters.
                z_bot = top + 4.0
                z_top = top + gh - 3.0
                span_z = max(1.0, z_top - z_bot)
                n_cables = max(2, int(math.ceil(span_z / 3.25)) + 1)
                half_c = 0.2
                for p_, q_ in runs:
                    run_len = q_ - p_
                    if run_len < 0.5:
                        continue
                    if run_len > 60.0:
                        n_seg = int(math.ceil(run_len / 60.0))
                        for si in range(1, n_seg):
                            ip = p_ + run_len * si / n_seg
                            ix, iy = (a0 + ip, b0) if horiz else (a0, b0 + ip)
                            _axis_box(faces, ix, iy, 3.5, 3.5, top, top + gh, 'rail', 1)
                    if horiz:
                        cp = [(a0 + p_, b0 - half_c), (a0 + q_, b0 - half_c),
                              (a0 + q_, b0 + half_c), (a0 + p_, b0 + half_c)]
                    else:
                        cp = [(a0 - half_c, b0 + p_), (a0 + half_c, b0 + p_),
                              (a0 + half_c, b0 + q_), (a0 - half_c, b0 + q_)]
                    for ci in range(n_cables):
                        zc = z_bot + span_z * ci / (n_cables - 1)
                        c_start = len(faces)
                        _prism(faces, cp, zc - half_c, zc + half_c, 'rail', 1)
                        for _cf in faces[c_start:]:
                            _cf['rgb'] = '#b8c0c8'
                            _cf['cable'] = True
            else:
                k = 4.0
                while k < L - 2.0:
                    if any(g0 - 0.75 < k < g1 + 0.75 for g0, g1 in all_gaps):
                        k += lay['baluster_gap_in'] + 1.5
                        continue
                    cx, cy = (a0 + k, b0) if horiz else (a0, b0 + k)
                    _axis_box(faces, cx, cy, 1.5, 1.5, top + 3.5, top + gh - 2.0, 'rail', 1)
                    k += lay['baluster_gap_in'] + 1.5
    # stairs on the open side opposite the ledger (or the far side)
    st = dict(lay['stairs'])
    if st['risers'] >= 1:
        side = _deck_stair_side(lay, house_items)
        # Walk #33 bug 2: stairs that would land on the adjoining deck of a
        # wrap-around porch (shared seam) are left off so the corner is walkable.
        if side in (shared_edges or {}):
            st['risers'] = 0
            st['treads'] = 0
        rise = float(st['riser_in'])
        tr = float(st['tread_in'])
        w = float(st['width_in'])
        ld = float(st['landing_in'])
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        pw = w + 12.0                   # the takeoff's pad: (width + 12 in) x 36 in x 4 in

        def _pad_pts(run_v):
            if side == 'y1':
                return [(cx - pw / 2, y1 + run_v), (cx + pw / 2, y1 + run_v), (cx + pw / 2, y1 + run_v + ld), (cx - pw / 2, y1 + run_v + ld)]
            if side == 'y0':
                return [(cx - pw / 2, y0 - run_v - ld), (cx + pw / 2, y0 - run_v - ld), (cx + pw / 2, y0 - run_v), (cx - pw / 2, y0 - run_v)]
            if side == 'x1':
                return [(x1 + run_v, cy - pw / 2), (x1 + run_v + ld, cy - pw / 2), (x1 + run_v + ld, cy + pw / 2), (x1 + run_v, cy + pw / 2)]
            return [(x0 - run_v - ld, cy - pw / 2), (x0 - run_v, cy - pw / 2), (x0 - run_v, cy + pw / 2), (x0 - run_v - ld, cy + pw / 2)]

        # Metal-wainscot walk bug 1: on a walkout basement grade, extend the stair flight
        # and concrete landing pad down to the actual terrain elevation at the stair foot.
        stair_grade = grade
        pad_bot = grade
        pad_top = grade + 4.0
        if terrain_z is not None:
            run_est = float(st['run_in'])
            lz = grade
            pad_lo = grade
            for _it in range(4):
                cpts = _pad_pts(run_est)
                lcx = sum(p[0] for p in cpts) / 4.0
                lcy = sum(p[1] for p in cpts) / 4.0
                lz = float(terrain_z(lcx, lcy))
                pad_lo = min(float(terrain_z(p[0], p[1])) for p in cpts)
                drop = top - lz
                if lz < grade - 1.0 and drop > 1.0:
                    n_risers = dd.deck_stair_risers(drop)
                    n_treads = max(1, n_risers - 1)
                    rise = drop / n_risers
                    run_est = n_treads * tr
                else:
                    break
            if lz < grade - 1.0 and (top - lz) > 1.0:
                n_risers = dd.deck_stair_risers(top - lz)
                n_treads = max(1, n_risers - 1)
                rise = (top - lz) / n_risers
                st['risers'] = n_risers
                st['treads'] = n_treads
                st['riser_in'] = rise
                st['run_in'] = n_treads * tr
                st['handrail'] = (n_risers >= 4)
                stair_grade = lz
                pad_bot = min(pad_lo, lz) - 4.0
                pad_top = lz + 4.0
        for i in range(int(st['treads'])):
            z1 = top - rise * (i + 1)
            d0 = tr * i
            if side == 'y1':
                pts = [(cx - w / 2, y1 + d0), (cx + w / 2, y1 + d0),
                       (cx + w / 2, y1 + d0 + tr), (cx - w / 2, y1 + d0 + tr)]
            elif side == 'y0':
                pts = [(cx - w / 2, y0 - d0 - tr), (cx + w / 2, y0 - d0 - tr),
                       (cx + w / 2, y0 - d0), (cx - w / 2, y0 - d0)]
            elif side == 'x1':
                pts = [(x1 + d0, cy - w / 2), (x1 + d0 + tr, cy - w / 2),
                       (x1 + d0 + tr, cy + w / 2), (x1 + d0, cy + w / 2)]
            else:
                pts = [(x0 - d0 - tr, cy - w / 2), (x0 - d0, cy - w / 2),
                       (x0 - d0, cy + w / 2), (x0 - d0 - tr, cy + w / 2)]
            _prism(faces, pts, max(stair_grade, z1 - board), z1, 'deck', 1)
        # bottom landing, 36 in
        run = float(st['run_in'])
        if stair_grade < grade - 1.0 and run > 1.0:
            # Sloped stair stringers under tall walkout stair flights
            if side == 'y1':
                s_org, s_o, s_a = (cx, y1), (0.0, 1.0), (1.0, 0.0)
            elif side == 'y0':
                s_org, s_o, s_a = (cx, y0), (0.0, -1.0), (1.0, 0.0)
            elif side == 'x1':
                s_org, s_o, s_a = (x1, cy), (1.0, 0.0), (0.0, 1.0)
            else:
                s_org, s_o, s_a = (x0, cy), (-1.0, 0.0), (0.0, 1.0)
            for sgn in (-1.0, 1.0):
                off = sgn * (w / 2.0 - 1.5)
                sp0 = (s_org[0] + s_a[0] * off, s_org[1] + s_a[1] * off, top - board - 4.5)
                sp1 = (s_org[0] + s_o[0] * run + s_a[0] * off, s_org[1] + s_o[1] * run + s_a[1] * off, stair_grade + 3.0)
                _sloped_board(faces, sp0, sp1, 1.75, 9.25, stair_grade, 'deck_frame')
        pts = _pad_pts(run)
        _prism(faces, pts, pad_bot, pad_top, 'foundation', 1)
        lay_st = dict(lay, stairs=st, guard=bool(lay.get('guard') or (top - stair_grade > 30.0)))
        _add_kind_deck_stair_rails(faces, lay_st, side, top, stair_grade,
                                   top_post_bot=(frame_bot if stair_grade < grade - 1.0 else stair_grade))


def _add_kind_deck_stair_rails(faces, lay, side, top, grade, top_post_bot=None):
    """Handrails (4+ risers, R311.7.8) and guards (surface over 30 in, R312) on
    both sides of a Kind deck's stair flight, plus the posts, so 3D shows what
    the takeoff lists (handrail, stair guard posts and balusters)."""
    st = lay['stairs']
    treads = int(st['treads'])
    if st['risers'] < 1 or treads < 1:
        return
    x0, y0, x1, y1 = lay['bb']
    w, tr, rise = float(st['width_in']), float(st['tread_in']), float(st['riser_in'])
    run = tr * treads
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    # origin on the deck edge, unit outward (o) and across (a) vectors
    if side == 'y1':
        org, o, a = (cx, y1), (0.0, 1.0), (1.0, 0.0)
    elif side == 'y0':
        org, o, a = (cx, y0), (0.0, -1.0), (1.0, 0.0)
    elif side == 'x1':
        org, o, a = (x1, cy), (1.0, 0.0), (0.0, 1.0)
    else:
        org, o, a = (x0, cy), (-1.0, 0.0), (0.0, 1.0)

    def pt(d, off):
        return (org[0] + o[0] * d + a[0] * off, org[1] + o[1] * d + a[1] * off)

    def line_z(d):                     # the nosing line of the flight
        return top - rise * d / tr

    hold = 36.0                         # R311.7.8.1: 34-38 in above the nosings
    for sgn in (-1.0, 1.0):
        off = sgn * (w / 2.0 + 1.25)
        p0, p1 = pt(0.0, off), pt(run, off)
        if st.get('handrail', st['risers'] >= 4):
            _sloped_board(faces, (p0[0], p0[1], line_z(0.0) + hold),
                          (p1[0], p1[1], line_z(run) + hold), 2.0, 2.0, grade, 'rail')
        if lay.get('guard'):
            _sloped_board(faces, (p0[0], p0[1], line_z(0.0) + 4.0),
                          (p1[0], p1[1], line_z(run) + 4.0), 1.5, 3.5, grade, 'rail')
            if str(lay.get('rail_material') or '').lower() == 'cable':
                h_bot, h_top = 6.5, hold - 3.0
                span_h = max(1.0, h_top - h_bot)
                n_cables = max(2, int(math.ceil(span_h / 3.25)) + 1)
                for ci in range(n_cables):
                    hc = h_bot + span_h * ci / (n_cables - 1)
                    c_start = len(faces)
                    _sloped_board(faces, (p0[0], p0[1], line_z(0.0) + hc),
                                  (p1[0], p1[1], line_z(run) + hc), 0.4, 0.4, grade, 'rail')
                    for _cf in faces[c_start:]:
                        _cf['rgb'] = '#b8c0c8'
                        _cf['cable'] = True
            else:
                gap = float(lay['baluster_gap_in']) + 1.5
                d = gap
                while d < run - 2.0:
                    bx, by = pt(d, off)
                    tread_top = top - rise * (int(d // tr) + 1)
                    _axis_box(faces, bx, by, 1.5, 1.5, max(grade, tread_top),
                              line_z(d) + hold - 2.0, 'rail', 1)
                    d += gap
        # newel posts at the deck edge and at the bottom of the flight
        if not (st.get('handrail', st['risers'] >= 4) or lay.get('guard')):
            continue
        p0_bot = grade if top_post_bot is None else float(top_post_bot)
        for d, z_lo, z_hi in ((0.0, p0_bot, top + hold + 2.0), (run, grade, line_z(run) + hold + 2.0)):
            px, py = pt(d, off)
            _axis_box(faces, px, py, 3.5, 3.5, z_lo, z_hi, 'rail', 1)


_STAIR_HOUSE_TOL_IN = 12.5      # an edge this close to the house is not a free side


def _house_rects(house_items):
    out = []
    for d in house_items or ():
        try:
            if d.get('type') == 'room':
                x, y = float(d.get('x', 0)), float(d.get('y', 0))
                w, h = float(d.get('w', 0)), float(d.get('h', 0))
                out.append((min(x, x + w), min(y, y + h), max(x, x + w), max(y, y + h)))
            elif d.get('type') == 'wall':
                xa, ya = float(d.get('x1', 0)), float(d.get('y1', 0))
                xb, yb = float(d.get('x2', 0)), float(d.get('y2', 0))
                out.append((min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb)))
        except (TypeError, ValueError):
            continue
    return out



def _deck_door_gaps(bb, house_items, tol=14.0):
    """Walkout ranch walk bug 2: plan boxes (x0, y0, x1, y1) of door openings that open
    onto a deck / porch edge (a patio / sliding / French / entry door in a house wall
    along a deck edge, or a door set on the deck edge). Each box spans the door width
    along the edge and reaches tol across it."""
    x0, y0, x1, y1 = bb
    edges = [('h', y0, x0, x1), ('h', y1, x0, x1), ('v', x0, y0, y1), ('v', x1, y0, y1)]
    out = []
    for d in house_items or ():
        if not isinstance(d, dict) or d.get('type') != 'door':
            continue
        if _item_story(d) not in (1, None):
            continue
        try:
            wdt = float(d.get('width_in', d.get('width', 36)) or 36)
            rot = math.radians(float(d.get('rotation', 0) or 0))
            dx0, dy0 = float(d.get('x', 0)), float(d.get('y', 0))
        except (TypeError, ValueError):
            continue
        dx1, dy1 = dx0 + wdt * math.cos(rot), dy0 + wdt * math.sin(rot)
        horiz_door = abs(dy1 - dy0) < abs(dx1 - dx0)
        for kind_, c, lo_, hi_ in edges:
            if (kind_ == 'h') != horiz_door:
                continue
            if kind_ == 'h':
                if abs((dy0 + dy1) / 2.0 - c) > tol:
                    continue
                a, b = sorted((dx0, dx1))
                a, b = max(a, lo_), min(b, hi_)
                if b - a > 6.0:
                    out.append((a, c - tol, b, c + tol))
            else:
                if abs((dx0 + dx1) / 2.0 - c) > tol:
                    continue
                a, b = sorted((dy0, dy1))
                a, b = max(a, lo_), min(b, hi_)
                if b - a > 6.0:
                    out.append((c - tol, a, c + tol, b))
    return out


def _in_door_gap(gaps, x, y):
    return any(gx0 - 1.0 <= x <= gx1 + 1.0 and gy0 - 1.0 <= y <= gy1 + 1.0
               for gx0, gy0, gx1, gy1 in gaps)


def _rail_runs(L, gaps):
    runs = [(0.0, L)]
    for g0, g1 in gaps:
        new = []
        for a, b in runs:
            if g1 <= a or g0 >= b:
                new.append((a, b))
                continue
            if g0 > a:
                new.append((a, g0))
            if g1 < b:
                new.append((g1, b))
        runs = new
    return runs


def _deck_stair_side(lay, house_items=None):
    """Edge of the deck the stairs go on: a free side (not the ledger, not
    against the house), the one farthest from the house; with no house
    nearby, the side opposite the ledger as before."""
    led = (lay.get('ledger') or {}).get('edge')
    opp = {'y0': 'y1', 'y1': 'y0', 'x0': 'x1', 'x1': 'x0'}
    default = opp[led] if led else ('y1' if lay['joist_axis'] == 'x' else 'x1')
    rects = _house_rects(house_items)
    if not rects:
        return default
    x0, y0, x1, y1 = lay['bb']
    tol = _STAIR_HOUSE_TOL_IN
    segs = {'y0': (x0, y0, x1, y0), 'y1': (x0, y1, x1, y1),
            'x0': (x0, y0, x0, y1), 'x1': (x1, y0, x1, y1)}

    def touches(seg):
        sx0, sy0, sx1, sy1 = seg
        for rx0, ry0, rx1, ry1 in rects:
            dx = max(rx0 - sx1, sx0 - rx1, 0.0)
            dy = max(ry0 - sy1, sy0 - ry1, 0.0)
            if dx <= tol and dy <= tol:
                # a corner touch on a perpendicular edge is not "against" it
                along = (min(sx1, rx1) - max(sx0, rx0)) if sy0 == sy1 else (min(sy1, ry1) - max(sy0, ry0))
                if along > 1.0:
                    return True
        return False

    hx0 = min(r[0] for r in rects)
    hy0 = min(r[1] for r in rects)
    hx1 = max(r[2] for r in rects)
    hy1 = max(r[3] for r in rects)
    hcx, hcy = (hx0 + hx1) / 2.0, (hy0 + hy1) / 2.0
    free = [k for k, s in segs.items() if k != led and not touches(s)]
    if not free:
        return default
    # Walk #44 (Greek Revival) bug 1: a covered front porch whose stairs the
    # farthest-from-house rule put on a side edge (the east wing pulls the house
    # centre sideways) kept its front edge railing continuous, so nobody could walk
    # up from the front. A covered porch takes the outer edge opposite its ledger
    # when that edge is free and faces the plan front.
    if lay.get('covered_porch') and led and default in free:
        fd = lay.get('front_dir')
        if fd is not None:
            out_dir = {'y0': (0.0, -1.0), 'y1': (0.0, 1.0),
                       'x0': (-1.0, 0.0), 'x1': (1.0, 0.0)}[default]
            if out_dir[0] * float(fd[0]) + out_dir[1] * float(fd[1]) > 0.5:
                return default
    # Walk #45 (Italianate Villa) bug 1: the front loggia porch is ledgered on its
    # east edge, against the projecting SE wing, so the edge opposite the ledger is
    # the west side and the Batch 42 rule above never fired; the stairs went off the
    # west side into the yard. A covered porch that sits on the front side of the
    # enclosed house takes any free edge that faces the plan front, whichever edge
    # carries the ledger. (Appalachian Dogtrot's front porch lies along the side
    # perpendicular to its entry-based front direction; its side stairs stay.)
    # Batch 44: the rule above also required a ledger. A brick / masonry veneer
    # wall never takes a ledger (takeoff_rules.ledger_allowed, R507.9.1.1), and the
    # live app passes the estimator settings, so the brick Italianate Villa's porch
    # has ledger None and the stairs still left the west side in live 3D. The
    # Batch 43 headless test called build_model without est_settings (siding
    # default vinyl), so a ledger was found and the test passed. The ledger edge
    # plays no part in picking the front edge, so the rule no longer needs one.
    if lay.get('covered_porch'):
        fd = lay.get('front_dir')
        if fd is not None:
            enc = [_plan_rect(d) for d in (house_items or ())
                   if d.get('type') == 'room' and not _is_open_air_room(d)
                   and _item_story(d) == 1]
            enc = [r for r in enc if r is not None]
            in_front = False
            if enc:
                hx0 = min(r[0] for r in enc); hy0 = min(r[1] for r in enc)
                hx1 = max(r[2] for r in enc); hy1 = max(r[3] for r in enc)
                pcx, pcy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
                in_front = ((pcx - (hx0 + hx1) / 2.0) * float(fd[0])
                            + (pcy - (hy0 + hy1) / 2.0) * float(fd[1])) > 12.0
            if in_front:
                out_dirs = {'y0': (0.0, -1.0), 'y1': (0.0, 1.0),
                            'x0': (-1.0, 0.0), 'x1': (1.0, 0.0)}
                for k in ('y1', 'y0', 'x1', 'x0'):
                    if k in free and (out_dirs[k][0] * float(fd[0])
                                      + out_dirs[k][1] * float(fd[1])) > 0.5:
                        return k

    def away(k):
        sx0, sy0, sx1, sy1 = segs[k]
        mx, my = (sx0 + sx1) / 2.0, (sy0 + sy1) / 2.0
        return (math.hypot(mx - hcx, my - hcy), k == default)

    return max(free, key=away)


WALKOUT_SIDES = ('front', 'rear', 'left', 'right')
WALKOUT_CHOICES = (('auto', 'Auto (rear when the plan has basement rooms)'),
                   ('none', 'None (level lot)'), ('front', 'Front'), ('rear', 'Rear'),
                   ('left', 'Left'), ('right', 'Right'))


def walkout_plan(items, setting='auto', kind='basement', wall_h=96.0):
    """Hillside walk (Dec 16): where the lot falls away so drawn basement rooms show.

    Basement (story 0) Room-tool rooms on a sloped lot: the grade stays at the first
    floor on the high side and falls to just under the basement floor on the walkout
    side ('front' is the top of the plan, 'rear' the bottom). 'auto' is the rear;
    'none' keeps a level lot (basement buried). None when there is nothing to expose."""
    setting = str(setting or 'auto').lower()
    if setting == 'none':
        return None
    base = [d for d in items or () if d.get('type') == 'room' and _item_story(d) == 0
            and not _is_open_air_room(d)]
    rects = [r for r in (_plan_rect(d) for d in base) if r is not None]
    if not rects:
        return None
    x0 = min(r[0] for r in rects); y0 = min(r[1] for r in rects)
    x1 = max(r[2] for r in rects); y1 = max(r[3] for r in rects)
    side = setting if setting in WALKOUT_SIDES else 'rear'
    # Walkout ranch walk bug 1: Front / Rear / Left / Right are the plan's own sides
    # (the front entry's side, the one View > Front shows), not the plan's top / bottom.
    side = _walkout_plan_side(items, side)
    z_lo = min(_item_z0(d, wall_h) for d in base) - 4.0
    return {'side': side, 'bb': (x0, y0, x1, y1), 'z_hi': _grade_z(kind), 'z_lo': z_lo}


_WALKOUT_LOW_DIR = {'front': (0.0, -1.0), 'rear': (0.0, 1.0),
                    'left': (-1.0, 0.0), 'right': (1.0, 0.0)}


def _walkout_plan_side(items, side):
    """Plan side (top / bottom / left / right of the sheet, as _walkout_local reads it)
    that the named walkout side falls on. The named Front is the plan's front (the
    front entry side); with no entry door the sheet's top stays the front."""
    fd = front_direction(items)
    if fd is None:
        return side
    fx, fy = fd
    if abs(fx) < 0.5 and abs(fy) < 0.5:
        return side
    # sheet frame with the front at the top: front = F, rear = -F, and Left / Right are
    # the sheet's left / right when the front is at the top (they turn with the front).
    want = {'front': (fx, fy), 'rear': (-fx, -fy),
            'left': (-fy, fx), 'right': (fy, -fx)}.get(side)
    if want is None:
        return side
    return max(_WALKOUT_LOW_DIR, key=lambda k: (_WALKOUT_LOW_DIR[k][0] * want[0]
                                                + _WALKOUT_LOW_DIR[k][1] * want[1]))


def _is_open_air_room(d):
    lab = str(d.get('label', '') or '').lower()
    return (str(d.get('kind') or '') in ('Deck', 'Porch', 'Patio')
            or any(k in lab for k in _OPEN_AIR_WORDS))


def _ground(faces, bb, kind, walkout=None):
    if not bb:
        return
    minx, miny, maxx, maxy = bb
    pad = max(maxx - minx, maxy - miny) * 0.55 + 72
    z = _grade_z(kind)
    X0, Y0, X1, Y1 = minx - pad, miny - pad, maxx + pad, maxy + pad
    if not walkout:
        _add(faces, [(X0, Y0, z), (X1, Y0, z), (X1, Y1, z), (X0, Y1, z)], 'ground', 0)
        return
    # Walkout lot: the far yard is the low (walkout) grade; the house stands on a berm
    # at the normal grade that is cut down to the walkout grade along the basement's
    # walkout side, so the basement walls show there and nothing else floats.
    _walkout_terrain(faces, bb, walkout)


WALKOUT_PAD_IN = 120.0      # flat berm beyond the house on the sides
WALKOUT_FRONT_IN = 300.0    # flat berm on the high (street) side: drive and walk
WALKOUT_FALL_IN = 288.0     # berm edge falls to the walkout grade over 24 ft
WALKOUT_CUT_SIDE_IN = 144.0  # the cut side slopes (12 ft)


def _walkout_local(side):
    """(to_local, to_plan): plan (x, y) <-> (u across, v toward the low side)."""
    if side == 'rear':
        return (lambda x, y: (x, y)), (lambda u, v: (u, v))
    if side == 'front':
        return (lambda x, y: (x, -y)), (lambda u, v: (u, -v))
    if side == 'right':
        return (lambda x, y: (y, x)), (lambda u, v: (v, u))
    return (lambda x, y: (y, -x)), (lambda u, v: (-v, u))


def walkout_terrain_z(wo, house_bb, x, y):
    """Berm height at plan (x, y): normal grade around the house, the walkout grade in
    the far yard and down the cut along the basement's walkout side."""
    hi, lo = float(wo['z_hi']), float(wo['z_lo'])
    to_l, _to_p = _walkout_local(wo['side'])
    hx0, hy0, hx1, hy1 = house_bb
    cs = [to_l(hx0, hy0), to_l(hx1, hy1)]
    A0, A1 = min(c[0] for c in cs) - WALKOUT_PAD_IN, max(c[0] for c in cs) + WALKOUT_PAD_IN
    B0, B1 = min(c[1] for c in cs) - WALKOUT_FRONT_IN, max(c[1] for c in cs) + 24.0
    bx0, by0, bx1, by1 = wo['bb']
    bs = [to_l(bx0, by0), to_l(bx1, by1)]
    bu0, bu1 = min(c[0] for c in bs), max(c[0] for c in bs)
    bv0, bv1 = min(c[1] for c in bs), max(c[1] for c in bs)
    s0 = max(bv0, bv1 - 1.5 * (hi - lo))
    u, v = to_l(x, y)
    out = max(A0 - u, u - A1, B0 - v, v - B1, 0.0)
    z = hi - (hi - lo) * min(1.0, out / WALKOUT_FALL_IN)
    c = 0.0 if v <= s0 else min(1.0, (v - s0) / max(1.0, bv1 - s0))
    if u < bu0:
        lat = max(0.0, 1.0 - (bu0 - u) / WALKOUT_CUT_SIDE_IN)
    elif u > bu1:
        lat = max(0.0, 1.0 - (u - bu1) / WALKOUT_CUT_SIDE_IN)
    else:
        lat = 1.0
    return max(lo, z - (hi - lo) * c * lat)


def _walkout_terrain(faces, bb, wo):
    hi, lo = float(wo['z_hi']), float(wo['z_lo'])
    to_l, to_p = _walkout_local(wo['side'])
    minx, miny, maxx, maxy = bb
    pad = max(maxx - minx, maxy - miny) * 0.55 + 72
    far = pad + WALKOUT_FRONT_IN + WALKOUT_FALL_IN + 240.0
    X0, Y0, X1, Y1 = minx - far, miny - far, maxx + far, maxy + far
    # The open yard at the walkout grade (the viewer's big ground plane).
    _add(faces, [(X0, Y0, lo), (X1, Y0, lo), (X1, Y1, lo), (X0, Y1, lo)], 'ground', 0)
    cs = [to_l(minx, miny), to_l(maxx, maxy)]
    A0, A1 = min(c[0] for c in cs) - WALKOUT_PAD_IN, max(c[0] for c in cs) + WALKOUT_PAD_IN
    B0, B1 = min(c[1] for c in cs) - WALKOUT_FRONT_IN, max(c[1] for c in cs) + 24.0
    bx0, by0, bx1, by1 = wo['bb']
    bs = [to_l(bx0, by0), to_l(bx1, by1)]
    bu0, bu1 = min(c[0] for c in bs), max(c[0] for c in bs)
    bv0, bv1 = min(c[1] for c in bs), max(c[1] for c in bs)
    s0 = max(bv0, bv1 - 1.5 * (hi - lo))
    F, C = WALKOUT_FALL_IN, WALKOUT_CUT_SIDE_IN
    us = sorted({A0 - F, A0, bu0 - C, bu0, bu1, bu1 + C, A1, A1 + F})
    vs = sorted({B0 - F, B0, s0, bv1, B1, B1 + F})
    us = [u for u in us if A0 - F - 0.5 <= u <= A1 + F + 0.5]
    vs = [v for v in vs if B0 - F - 0.5 <= v <= B1 + F + 0.5]
    start = len(faces)

    def P(u, v):
        x, y = to_p(u, v)
        return (x, y, walkout_terrain_z(wo, bb, x, y) + 0.25)
    for i in range(len(us) - 1):
        for j in range(len(vs) - 1):
            q = [P(us[i], vs[j]), P(us[i + 1], vs[j]), P(us[i + 1], vs[j + 1]), P(us[i], vs[j + 1])]
            if all(p[2] <= lo + 0.3 for p in q):
                continue
            for tri in ((q[0], q[1], q[2]), (q[0], q[2], q[3])):
                ax, ay = tri[1][0] - tri[0][0], tri[1][1] - tri[0][1]
                bx, by = tri[2][0] - tri[0][0], tri[2][1] - tri[0][1]
                if ax * by - ay * bx < 0:
                    tri = (tri[0], tri[2], tri[1])
                _add(faces, list(tri), 'ground', 0)
    for f in faces[start:]:
        f['terrain'] = True


def _region_box(jf):
    x, y = float(jf.get('x', 0)), float(jf.get('y', 0))
    return x, y, float(jf.get('w', 0)), float(jf.get('h', 0))


def _draw_shared_cantilevers(faces, lay, z_top, kind, story):
    """Whole-house crawl Cantilever lines and interior posts (no pads)."""
    global _CRAWL_CANT_COUNTS
    _fl = framing_layout
    s = _fl_settings(kind)
    system = _fl.floor_system(s) or '2x10'
    joist = lay.get('joist') or ('2x12' if system == '2x12' else '2x10')
    z1 = float(z_top)
    z0 = z1 - float(_fl.floor_depth_in(system, s) or _fl.joist_depth_in(joist, 9.25))
    post_sp = float(lay.get('post_sp') or getattr(s, 'post_spacing_x_ft', 8) or 8)
    plans = lay.get('plans') or []
    bay_ft = (plans[0]['bay'] / 12.0) if plans else 16.0
    got = _fl._est()._house_girder(
        round(max(1.0, bay_ft), 1), post_sp,
        bool(getattr(s, 'prefer_2ply_beams', False)))
    spec = (got[0] if got else '3-2x10')
    try:
        plies = int(spec.split('-', 1)[0]) if '-' in spec else 2
    except ValueError:
        plies = 2
    member = spec.split('-', 1)[1].rstrip('+') if '-' in spec else '2x10'
    gd = _fl.joist_depth_in(member, 9.25)
    gw = 1.5 * max(1, plies) / 2.0
    gz0, gz1 = z0 - gd, z0
    gz = _grade_z(kind or 'crawl')
    n_lines = 0
    for ln in lay.get('lines') or ():
        a, c, length, ori = ln['a'], ln['c'], ln['length'], ln['ori']
        if ori == 'h':
            pts = [(a, c - gw), (a + length, c - gw),
                   (a + length, c + gw), (a, c + gw)]
        else:
            pts = [(c - gw, a), (c + gw, a),
                   (c + gw, a + length), (c - gw, a + length)]
        _prism(faces, pts, gz0, gz1, 'beam', story)
        _tally('cantilever')
        n_lines += 1
    ps_name = str(getattr(s, 'post_size', '') or '')
    if not ps_name:
        ps_name = str(_fl._est()._cant_post_size(s) or '6x6')
    ps = 5.5 if '6x6' in ps_name else 3.5
    n_posts = 0
    for px, py in lay.get('posts') or ():
        if gz is not None and gz0 - gz > 1.0:
            _axis_box(faces, px, py, ps, ps, gz, gz0, 'beam', story)
            _tally('cantilever_post')
            n_posts += 1
    _CRAWL_CANT_COUNTS = {'cantilever': n_lines, 'cantilever_post': n_posts}


def _draw_floor_region(faces, jf, z_top, story, upper=False, kind=None,
                      shared_crawl=None):
    """One joist region framed as the takeoff lists it (framing_layout.floor_layout):
    joists the short way at the takeoff spacing and count, the takeoff depth, a rim on
    all four sides, girder lines and the posts under them, and the blocking rows.
    shared_crawl is the whole-house crawl layout: first-floor beams and posts
    are drawn once from that plan, so this region skips its own girders."""
    _fl = framing_layout
    x, y, w, h = _region_box(jf)
    if w < 4 or h < 4:
        return None
    lay = _fl.floor_layout(jf, _fl_settings(kind), upper=upper)
    system = lay['system']
    z1 = float(z_top)
    z0 = z1 - float(lay['depth'])
    t = lay['rim_t']
    eng = system in ('tji', 'floor_truss')
    rim_m = 'osb_rim' if eng else 'joist'
    start = len(faces)
    _prism(faces, [(x, y), (x + w, y), (x + w, y + t), (x, y + t)], z0, z1, rim_m, story)
    _prism(faces, [(x, y + h - t), (x + w, y + h - t), (x + w, y + h), (x, y + h)],
           z0, z1, rim_m, story)
    _prism(faces, [(x, y), (x + t, y), (x + t, y + h), (x, y + h)], z0, z1, rim_m, story)
    _prism(faces, [(x + w - t, y), (x + w, y), (x + w, y + h), (x + w - t, y + h)],
           z0, z1, rim_m, story)
    if eng:
        _tag_kind(faces, start, 'osb_rim', 'osb_rim')
    _tally('rim', 4)
    along_x = lay['span_axis'] == 'x'      # joists run along x, spaced along y

    pieces = max(1, int(lay.get('pieces', 1) or 1))
    if pieces > 1:
        # Bay-length pieces lapped over the girder lines (the takeoff's pieces).
        cuts = (list(lay['girders']) if len(lay['girders']) == pieces - 1 else
                [lay['span_in'] * i / pieces for i in range(1, pieces)])
        for off in lay['joists']:
            bounds = [0.0] + cuts + [lay['span_in']]
            for i in range(pieces):
                s0 = max(0.0, bounds[i] - (6.0 if i else 0.0))
                s1 = min(lay['span_in'], bounds[i + 1] + (6.0 if i < pieces - 1 else 0.0))
                o = off + (0.75 if i % 2 else -0.75)
                if along_x:
                    pts = [(x + s0, y + o - 0.75), (x + s1, y + o - 0.75),
                           (x + s1, y + o + 0.75), (x + s0, y + o + 0.75)]
                else:
                    pts = [(x + o - 0.75, y + s0), (x + o + 0.75, y + s0),
                           (x + o + 0.75, y + s1), (x + o - 0.75, y + s1)]
                _prism(faces, pts, z0, z1, 'joist', story)
                _tally('floor_joist')
        lay = dict(lay, joists_drawn=True)

    def joist_at(off):
        if along_x:
            a, b = (x, y + off), (x + w, y + off)
        else:
            a, b = (x + off, y), (x + off, y + h)
        if system == 'tji':
            _tji_joist(faces, a[0], a[1], b[0], b[1], z0, z1, story)
        elif system == 'floor_truss':
            _floor_truss_joist(faces, a[0], a[1], b[0], b[1], z0, z1, story)
        elif along_x:
            _prism(faces, [(x, y + off - 0.75), (x + w, y + off - 0.75),
                           (x + w, y + off + 0.75), (x, y + off + 0.75)], z0, z1, 'joist', story)
        else:
            _prism(faces, [(x + off - 0.75, y), (x + off + 0.75, y),
                           (x + off + 0.75, y + h), (x + off - 0.75, y + h)], z0, z1, 'joist', story)
        _tally('floor_joist')
    if not lay.get('joists_drawn'):
        for off in lay['joists']:
            joist_at(off)
    # Solid blocking rows between every pair of joists (rims included).
    stations = [0.0] + list(lay['joists']) + [lay['bay_in']]
    for s_off in list(lay['blocks']) + list(lay.get('girder_blocks', ())):
        for a, b in zip(stations[:-1], stations[1:]):
            if b - a < 3.5:
                continue
            a0, b0 = a + 0.75, b - 0.75
            if along_x:
                pts = [(x + s_off - 0.75, y + a0), (x + s_off + 0.75, y + a0),
                       (x + s_off + 0.75, y + b0), (x + s_off - 0.75, y + b0)]
            else:
                pts = [(x + a0, y + s_off - 0.75), (x + b0, y + s_off - 0.75),
                       (x + b0, y + s_off + 0.75), (x + a0, y + s_off + 0.75)]
            _prism(faces, pts, z0 + 0.5, z1 - 0.5, 'joist', story)
            _tally('block')
    # Girder lines under the joists, along the bay; posts under them to grade.
    # A whole-house crawl draws those members once from the shared plan.
    if shared_crawl and not upper:
        return lay
    spec = str(lay.get('girder_spec') or '2-2x10')
    try:
        plies = int(spec.split('-', 1)[0]) if '-' in spec else 2
    except ValueError:
        plies = 2
    member = spec.split('-', 1)[1].rstrip('+') if '-' in spec else '2x10'
    gd = _fl.joist_depth_in(member, 9.25)
    gw = 1.5 * max(1, plies) / 2.0
    gz0, gz1 = z0 - gd, z0
    for g_off in lay['girders']:
        if along_x:
            pts = [(x + g_off - gw, y), (x + g_off + gw, y),
                   (x + g_off + gw, y + h), (x + g_off - gw, y + h)]
        else:
            pts = [(x, y + g_off - gw), (x + w, y + g_off - gw),
                   (x + w, y + g_off + gw), (x, y + g_off + gw)]
        _prism(faces, pts, gz0, gz1, 'beam', story)
        _tally('cantilever')
        if upper:
            continue
        gz = _grade_z(kind or 'crawl') if lay['girder_posts'] else None
        s = _fl_settings(kind)
        ps = 5.5 if str(getattr(s, 'post_size', '4x4')) == '6x6' else 3.5
        for p_off in lay['girder_posts']:
            p_off = min(max(p_off, ps / 2 + t), lay['bay_in'] - ps / 2 - t)
            px, py = (x + g_off, y + p_off) if along_x else (x + p_off, y + g_off)
            if gz is not None and gz0 - gz > 1.0:
                # Sawn framing (beam material), not a finished porch post.
                _axis_box(faces, px, py, ps, ps, gz, gz0, 'beam', story)
                _tally('cantilever_post')
    return lay


def _floor_frame(faces, bb, z0, z1, story, system=None):
    """Short-side joists and a rim. About 16 in on center, capped near 40 bays.

    system is tji / floor_truss / 2x10 / 2x12 / empty (solid joists). TJI joists
    are I-sections (tji_flange + tji_web) with a 1-3/4 in OSB/LVL rim.
    """
    minx, miny, maxx, maxy = bb
    w, h = maxx - minx, maxy - miny
    system = system if system is not None else _FLOOR_SYSTEM
    depth = _floor_depth_in(system, z1 - z0 if z1 - z0 >= 1 else 9.25)
    z0 = z1 - depth
    if w < 12 or h < 12 or z1 - z0 < 1:
        return
    t = 1.75 if system in ('tji', 'floor_truss') else 1.5
    rim_m = 'osb_rim' if system in ('tji', 'floor_truss') else 'joist'
    start = len(faces)
    _prism(faces, [(minx, miny), (maxx, miny), (maxx, miny + t), (minx, miny + t)],
           z0, z1, rim_m, story)
    _prism(faces, [(minx, maxy - t), (maxx, maxy - t), (maxx, maxy), (minx, maxy)],
           z0, z1, rim_m, story)
    _prism(faces, [(minx, miny), (minx + t, miny), (minx + t, maxy), (minx, maxy)],
           z0, z1, rim_m, story)
    _prism(faces, [(maxx - t, miny), (maxx, miny), (maxx, maxy), (maxx - t, maxy)],
           z0, z1, rim_m, story)
    if system in ('tji', 'floor_truss'):
        _tag_kind(faces, start, 'osb_rim', 'osb_rim')
    spacing = 16.0
    if w <= h:
        bay = h
        n = max(0, math.ceil(bay / spacing) - 1)
        if n > 40:
            spacing = bay / 41.0
        yy = miny + spacing
        guard = 0
        while yy < maxy - 1 and guard < 40:
            if system == 'tji':
                _tji_joist(faces, minx, yy, maxx, yy, z0, z1, story)
            elif system == 'floor_truss':
                _floor_truss_joist(faces, minx, yy, maxx, yy, z0, z1, story)
            else:
                _prism(faces, [(minx, yy - 0.75), (maxx, yy - 0.75),
                               (maxx, yy + 0.75), (minx, yy + 0.75)],
                       z0, z1, 'joist', story)
            yy += spacing
            guard += 1
    else:
        bay = w
        n = max(0, math.ceil(bay / spacing) - 1)
        if n > 40:
            spacing = bay / 41.0
        xx = minx + spacing
        guard = 0
        while xx < maxx - 1 and guard < 40:
            if system == 'tji':
                _tji_joist(faces, xx, miny, xx, maxy, z0, z1, story)
            elif system == 'floor_truss':
                _floor_truss_joist(faces, xx, miny, xx, maxy, z0, z1, story)
            else:
                _prism(faces, [(xx - 0.75, miny), (xx + 0.75, miny),
                               (xx + 0.75, maxy), (xx - 0.75, maxy)],
                       z0, z1, 'joist', story)
            xx += spacing
            guard += 1


def _fink_webs(faces, a0, a1, station, z_chord, rise, along_y):
    """Fink (W) webs in one truss. A span over 32 ft gets a double W.

    Each web is a 2x4. The four diagonals run from the heel up to the
    middle of that top chord, then down to the center of the bottom chord,
    and the same on the other side. The roof quads stay whole.
    """
    span = abs(a1 - a0)
    if span < 36.0 or rise < 4.0:
        return
    lo, hi = (a0, a1) if a0 <= a1 else (a1, a0)
    mid = (lo + hi) / 2.0
    z_peak = z_chord + rise
    run = max(mid - lo, 1.0)

    def z_at(x):
        return z_peak - abs(x - mid) / run * rise

    def board(xa, za, xb, zb):
        if along_y:
            p0, p1 = (xa, station, za), (xb, station, zb)
        else:
            p0, p1 = (station, xa, za), (station, xb, zb)
        _sloped_board(faces, p0, p1, 1.5, 3.5, min(za, zb) - 4.0, 'roof_frame')

    if span <= 32.0 * 12.0:
        left = (lo + mid) / 2.0
        right = (mid + hi) / 2.0
        pairs = (
            (lo, z_chord, left, z_at(left)),
            (left, z_at(left), mid, z_chord),
            (mid, z_chord, right, z_at(right)),
            (right, z_at(right), hi, z_chord),
        )
    else:
        def thirds(u, v):
            return u + (v - u) / 3.0, u + 2.0 * (v - u) / 3.0

        la, lb = thirds(lo, mid)
        ra, rb = thirds(mid, hi)
        b1 = lo + span * 0.25
        b3 = lo + span * 0.75
        pairs = (
            (lo, z_chord, la, z_at(la)),
            (la, z_at(la), b1, z_chord),
            (b1, z_chord, lb, z_at(lb)),
            (lb, z_at(lb), mid, z_chord),
            (mid, z_chord, ra, z_at(ra)),
            (ra, z_at(ra), b3, z_chord),
            (b3, z_chord, rb, z_at(rb)),
            (rb, z_at(rb), hi, z_chord),
        )
    for xa, za, xb, zb in pairs:
        board(xa, za, xb, zb)


def _mark_part(faces, start, part):
    for f in faces[start:]:
        f['part'] = part
        # Skirt (m 'girt') and truss-carrier bands (m 'header') are PT, not SPF/lumber.
        if part in ('skirt', 'carrier'):
            tag = 'pt'
            origin = f.get('origin') or (0.0, 0.0, 0.0)
            axis = f.get('axis') or (1.0, 0.0, 0.0)
            f['frame_tag'] = tag
            f['frame_key'] = 'framing:pt'
            f['pid'] = _frame_pid(tag, origin, axis)


def _rafter_tails(faces, a0, a1, station, z_heel, pitch, eave_in, along_y):
    """Extend each top chord past the wall by the Roof-page overhang.

    The in-wall heel-to-ridge stick is unchanged. The tail drops
    eave_in * (pitch/12) in z, same slope as the rafter.
    """
    e = max(0.0, float(eave_in or 0.0))
    if e < 0.2:
        return
    drop = e * (float(pitch) / 12.0)
    z_tail = z_heel - drop
    z_floor = z_tail - 6.0
    if along_y:
        _sloped_board(faces, (a0, station, z_heel), (a0 - e, station, z_tail),
                      1.5, 5.5, z_floor, 'roof_frame')
        _sloped_board(faces, (a1, station, z_heel), (a1 + e, station, z_tail),
                      1.5, 5.5, z_floor, 'roof_frame')
    else:
        _sloped_board(faces, (station, a0, z_heel), (station, a0 - e, z_tail),
                      1.5, 5.5, z_floor, 'roof_frame')
        _sloped_board(faces, (station, a1, z_heel), (station, a1 + e, z_tail),
                      1.5, 5.5, z_floor, 'roof_frame')


def _draw_hurricane_tie(faces, x, y, z, along_y, bb):
    """Small galvanized L at a truss-to-plate bearing."""
    minx, miny, maxx, maxy = bb
    thick, wide, tall = 0.125, 3.0, 6.0
    flange = 2.5
    start = len(faces)
    # A rafter that bears on a raised wall sits on that wall's taller plate.
    _rw = _raised_wall_at(x, y, z)
    if _rw is not None:
        z = _rw['top']
    if along_y:
        mid = (minx + maxx) / 2.0
        outward = -1.0 if x <= mid else 1.0
        # Strap on the exterior wall face, up the heel.
        _axis_box(faces, x + outward * (thick / 2.0), y, thick, wide,
                  z, z + tall, 'hurricane', 1)
        # Flange on top of the plate, toward the span.
        _axis_box(faces, x - outward * (flange / 2.0), y, flange, wide,
                  z + 3.5 - thick, z + 3.5, 'hurricane', 1)
    else:
        mid = (miny + maxy) / 2.0
        outward = -1.0 if y <= mid else 1.0
        _axis_box(faces, x, y + outward * (thick / 2.0), wide, thick,
                  z, z + tall, 'hurricane', 1)
        _axis_box(faces, x, y - outward * (flange / 2.0), wide, flange,
                  z + 3.5 - thick, z + 3.5, 'hurricane', 1)
    _mark_part(faces, start, 'tie')


def _ties_at_rafter_plates(faces, points, plate_z, along_flags, bb):
    '''One hurricane tie at each rafter-to-plate bearing (Wren 27c34f1 gate 3).'''
    n = 0
    for (x, y), along_y in zip(points, along_flags):
        _draw_hurricane_tie(faces, x, y, plate_z, along_y, bb)
        n += 1
    if n:
        _tally('hurricane', n)
    return n


def _add_overhang_members(faces, spec, bb, plate_z, pitch):
    """Subfascia, corner returns, fly rafters and lookouts (parts eave /
    barge / lookout). Nothing is drawn when the spec has no optional keys."""
    members = _roof_hw.overhang_members(spec, plate_z, pitch, bb)
    for kind, part in (('subfascia', 'eave'), ('return', 'eave'),
                       ('barge', 'barge'), ('lookout', 'lookout')):
        start = len(faces)
        for b in members[kind]:
            p0, p1 = b['p0'], b['p1']
            z_floor = min(p0[2], p1[2]) - b['d'] - 1.0
            _sloped_board(faces, p0, p1, b['w'], b['d'], z_floor, 'roof_frame')
        _mark_part(faces, start, part)
    return members


def _drop_faces(faces, ranges, dz):
    """Lower the faces in each (start, end) index range by dz inches."""
    for a, b in ranges:
        for f in faces[a:b]:
            f['v'] = [(v[0], v[1], v[2] - dz) for v in f['v']]


def _add_roof_hardware(faces, bb, plate_z, pitch, eave_in, stations, along_y,
                       spacing_in=24.0, overhang=False, roof_style=None,
                       roof_framing=None):
    """Hurricane ties and truss bracing, streamed as part tie/brace.

    Drawn from the plan-inch adapter (QB's schema, or the local fallback).
    These parts are not walls or roof, so they upload after the shell.
    With overhang=True the optional eave / rake keys (if the provider sent
    them) are drawn too. Returns the normalized spec, or None.
    """
    if not stations:
        return None
    spec = _roof_hw.resolve_roof_hardware(
        bb, plate_z, pitch, eave_in, stations,
        along_y=along_y, spacing_in=spacing_in, roof_style=roof_style,
        roof_framing=roof_framing)
    for t in spec['ties']:
        _draw_hurricane_tie(faces, t['x'], t['y'], t['z'], along_y, bb)
    start = len(faces)
    for run in spec['laterals']:
        z = run['z']
        _sloped_board(faces, (run['x1'], run['y1'], z), (run['x2'], run['y2'], z),
                      1.5, 3.5, z - 4.0, 'roof_frame')
    for run in spec['diagonals']:
        zlo = min(run['z1'], run['z2'])
        _sloped_board(faces,
                      (run['x1'], run['y1'], run['z1']),
                      (run['x2'], run['y2'], run['z2']),
                      1.5, 3.5, zlo - 4.0, 'roof_frame')
    for run in spec['gable_braces']:
        zlo = min(run['z1'], run['z2'])
        _sloped_board(faces,
                      (run['x1'], run['y1'], run['z1']),
                      (run['x2'], run['y2'], run['z2']),
                      1.5, 3.5, zlo - 4.0, 'roof_frame')
    _mark_part(faces, start, 'brace')
    if overhang:
        _add_overhang_members(faces, spec, bb, plate_z, pitch)
    return spec


def _build_roof_frame(faces, bb, plate_z, pitch, eave_in=0.0, roof_framing=None,
                      ceiling=None, eave_len=None):
    """Gable truss sticks under the roof sheathing. The roof quads stay whole.

    roof_framing is 'stick' or 'truss' (missing = stick, as the estimator
    reads it). Trusses get gable_mode 'dropped' from the provider, so the
    end trusses sit one lookout depth low; stick (gable_mode None) keeps
    the gable-end rafter full height with the lookouts over it.
    """
    roof_framing = _roof_hw.normalize_roof_framing(roof_framing)
    minx, miny, maxx, maxy = bb
    W, D = maxx - minx, maxy - miny
    if W < 24 or D < 24:
        return
    pitch = max(1, int(pitch or 4))
    along_y = _fl_ridge_along_y(W, D)  # same rule as the takeoff (B4-9)
    _fl = framing_layout
    stick = roof_framing == 'stick'
    stations = []
    end_chords = []  # top chords of the two gable-end trusses
    z_heel = plate_z + 3.5
    span = W if along_y else D
    chord = 5.5 if stick else _fl.truss_chord_depth_in(span, _EST_SETTINGS)
    run = D if along_y else W
    rise = (span / 2.0) * (pitch / 12.0)
    if eave_len and 0 < float(eave_len) <= run + 0.5:
        # The takeoff's eave (rooms, not the wall-outside box): same station
        # count, centred on the box (B4-7 counts must agree).
        _e = float(eave_len)
        offs = [o + (run - _e) / 2.0
                for o in _fl.roof_stations(_e, _EST_SETTINGS, 'stick' if stick else 'truss')]
    else:
        offs = _fl.roof_stations(run, _EST_SETTINGS, 'stick' if stick else 'truss')
    for i, off in enumerate(offs):
        own_cj = stick and ceiling is not None      # takeoff's per-room joists
        if along_y:
            y = miny + off
            stations.append(y)
            if not own_cj:
                _prism(faces, [(minx, y - 0.75), (maxx, y - 0.75),
                               (maxx, y + 0.75), (minx, y + 0.75)],
                       plate_z, plate_z + 3.5, 'roof_frame', 1)
            c0 = len(faces)
            midx = (minx + maxx) / 2.0
            _sloped_board(faces, (minx, y, z_heel), (midx, y, z_heel + rise),
                          1.5, chord, plate_z, 'roof_frame')
            _sloped_board(faces, (maxx, y, z_heel), (midx, y, z_heel + rise),
                          1.5, chord, plate_z, 'roof_frame')
            if i in (0, len(offs) - 1):
                end_chords.append((c0, len(faces)))
            _rafter_tails(faces, minx, maxx, y, z_heel, pitch, eave_in, True)
            if not stick:
                _fink_webs(faces, minx, maxx, y, z_heel, rise, True)
        else:
            x = minx + off
            stations.append(x)
            if not own_cj:
                _prism(faces, [(x - 0.75, miny), (x + 0.75, miny),
                               (x + 0.75, maxy), (x - 0.75, maxy)],
                       plate_z, plate_z + 3.5, 'roof_frame', 1)
            c0 = len(faces)
            midy = (miny + maxy) / 2.0
            _sloped_board(faces, (x, miny, z_heel), (x, midy, z_heel + rise),
                          1.5, chord, plate_z, 'roof_frame')
            _sloped_board(faces, (x, maxy, z_heel), (x, midy, z_heel + rise),
                          1.5, chord, plate_z, 'roof_frame')
            if i in (0, len(offs) - 1):
                end_chords.append((c0, len(faces)))
            _rafter_tails(faces, miny, maxy, x, z_heel, pitch, eave_in, False)
            if not stick:
                _fink_webs(faces, miny, maxy, x, z_heel, rise, False)
        if stick:
            _tally('rafter', 2)
            if not own_cj:
                _tally('ceiling_joist')
        else:
            _tally('truss')
    if stick and ceiling is not None:
        _draw_ceiling_joists(faces, ceiling, plate_z)
    _add_ridge_and_collars(faces, bb, plate_z, pitch, stations, along_y, roof_framing)
    spec = _add_roof_hardware(faces, bb, plate_z, pitch, eave_in, stations,
                              along_y, overhang=True, roof_framing=roof_framing)
    # Drop the gable-end rafter / truss one lookout depth so 2x4 outriggers
    # notch over it and run into the second rafter, carrying the fly rafter.
    # Truss: provider gable_mode 'dropped'. Stick: always drop when lookouts exist.
    looks = (spec and spec.get('lookouts')
             and _roof_hw.overhang_members(spec, plate_z, pitch, bb)['lookout'])
    drop = bool(looks) and (
        spec.get('gable_mode') == 'dropped'
        or _roof_hw.normalize_roof_framing(roof_framing) == 'stick')
    if drop:
        _drop_faces(faces, end_chords, _roof_hw.LOOKOUT_D)
    if stick and len(stations) >= 2:
        # Gable-end wall framing under the two end rafters (trusses bring
        # their own gable-end truss, as the takeoff).
        half = max(span / 2.0, 1.0)
        lo_s, hi_s = (minx, maxx) if along_y else (miny, maxy)
        z_drop = _roof_hw.LOOKOUT_D if drop else 0.0

        def zline(sv):
            return z_heel + rise * min(sv - lo_s, hi_s - sv) / half - chord - z_drop
        _gable_end_studs(faces, not along_y, [(stations[0], 1.0), (stations[-1], -1.0)],
                         lo_s, hi_s, plate_z, zline,
                         _fl.stud_spacing_in(_EST_SETTINGS))


# Rafter framing for every roof that is not the plain gable: hip, shed, flat,
# gambrel, mansard and drawn (explicit) roofs, including L / T outlines with
# valleys. Same lumber and spacing as the gable frame (2x6 at 24 in o.c.,
# top edge 3.5 in over the sheathing plane, as _build_roof_frame draws it);
# hip / valley rafters and the ridge board one size deeper (2x8).
PLANE_RAFTER_OC = 24.0
PLANE_RAFTER = (1.5, 5.5)
PLANE_HIP = (1.5, 7.25)
PLANE_TOP = 3.5


def _plane_of(verts):
    """(origin, unit normal with nz >= 0) of a roof polygon, or None."""
    o = np.asarray(verts[0], float)
    for i in range(1, len(verts) - 1):
        c = np.cross(np.asarray(verts[i], float) - o, np.asarray(verts[i + 1], float) - o)
        n = float(np.linalg.norm(c))
        if n > 1e-4:
            c = c / n
            return o, (-c if c[2] < 0 else c)
    return None


def _line_cuts(poly, t, s, u):
    """Even-odd intervals (w0, w1) along u of the plan line dot(p, t) = s in poly."""
    ws = []
    n = len(poly)
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        da = ax * t[0] + ay * t[1] - s
        db = bx * t[0] + by * t[1] - s
        if (da < 0.0) == (db < 0.0) or da == db:
            continue
        k = da / (da - db)
        x, y = ax + (bx - ax) * k, ay + (by - ay) * k
        ws.append(x * u[0] + y * u[1])
    ws.sort()
    return [(ws[i], ws[i + 1]) for i in range(0, len(ws) - 1, 2)]


def _flat_joists(faces, poly, z_top, bb):
    """Roof joists under a flat deck: 2x8 at 24 in o.c. across the short side."""
    minx, miny, maxx, maxy = bb
    across_x = (maxx - minx) <= (maxy - miny)       # joists run along the short side
    t, u = ((0.0, 1.0), (1.0, 0.0)) if across_x else ((1.0, 0.0), (0.0, 1.0))
    proj = [x * t[0] + y * t[1] for x, y in poly]
    s = min(proj) + 0.75
    while s <= max(proj) - 0.75 + 1e-6:
        for w0, w1 in _line_cuts(poly, t, s, u):
            if w1 - w0 < 6.0:
                continue
            p0 = (t[0] * s + u[0] * w0, t[1] * s + u[1] * w0, z_top)
            p1 = (t[0] * s + u[0] * w1, t[1] * s + u[1] * w1, z_top)
            _sloped_board(faces, p0, p1, PLANE_HIP[0], PLANE_HIP[1], z_top - PLANE_HIP[1], 'roof_frame')
        s += PLANE_RAFTER_OC



def _clip_wing_frame_to_shown(qraw, qb, shown):
    """Clip one wing's framing roof planes to the displayed roof faces of that wing.
    Matches each uncut wing slope in qraw against coplanar overlapping 'roof' faces
    in shown so multi-slope roofs (Gambrel, Mansard, A-frame) keep every slope while
    tied/clipped wings (e.g. U-shape Shed) stay strictly inside the displayed roof."""
    if not qraw or not shown:
        return qraw
    shown_planes = []
    for sf in shown:
        if sf.get('m') != 'roof' or len(sf.get('v') or []) < 3:
            continue
        svs = [tuple(map(float, p)) for p in sf['v']]
        spl = _plane_of(svs)
        if spl is None:
            continue
        so, sn = spl
        sxs = [p[0] for p in svs]; sys_ = [p[1] for p in svs]
        shown_planes.append((sf, svs, so, sn, min(sxs), min(sys_), max(sxs), max(sys_)))
    if not shown_planes:
        return qraw
    out = []
    for f in qraw:
        if f.get('m') != 'roof' or len(f.get('v') or []) < 3:
            out.append(f)
            continue
        vs = [tuple(map(float, p)) for p in f['v']]
        pl = _plane_of(vs)
        if pl is None:
            continue
        o, nrm = pl
        fx0 = min(p[0] for p in vs); fx1 = max(p[0] for p in vs)
        fy0 = min(p[1] for p in vs); fy1 = max(p[1] for p in vs)
        for sf, svs, so, sn, sx0, sy0, sx1, sy1 in shown_planes:
            if sx1 <= fx0 + 1.0 or sx0 >= fx1 - 1.0 or sy1 <= fy0 + 1.0 or sy0 >= fy1 - 1.0:
                continue
            if abs(float(np.dot(sn, nrm))) < 0.999:
                continue
            if abs(float(np.dot(so - o, nrm))) > 1.5:
                continue
            clipped = svs
            for axis, limit, keep_ge in ((0, fx0, True), (0, fx1, False),
                                         (1, fy0, True), (1, fy1, False)):
                clipped = _clip_poly_half(clipped, axis, limit, keep_ge)
                if len(clipped) < 3:
                    break
            if len(clipped) >= 3 and abs(_shoelace([(p[0], p[1]) for p in clipped])) >= 4.0:
                g = dict(sf)
                g['v'] = clipped
                out.append(g)
    return out


def _build_plane_frame(faces, roof_faces, bb, plate_z, rects=None,
                       pitch=6, eave_in=0.0, roof_style=None, rafters=True,
                       chords=True):
    """Rafters under arbitrary planar roof faces (the hip / shed / gambrel /
    mansard / flat / drawn-roof sheathing already built for this building).

    Common and jack rafters: one 2x6 per 24 in station on each sloped plane,
    running up the slope from the eave (tail included) to where the plane ends
    at a ridge, hip or valley, so jacks come out of the clipping. Hip, valley
    and ridge boards: one 2x8 along every plane edge that is not an eave or a
    rake. Ceiling joists: the gable bottom chord (2x4 at the plate, 24 in o.c.)
    across the short side of each roof rectangle. Returns the number of faces
    added. Stations sit on one grid from the building corner so rafters on the
    two sides of a hip line up."""
    start = len(faces)
    if not bb or bb[2] - bb[0] < 24 or bb[3] - bb[1] < 24:
        return 0
    edges = {}
    sloped = 0
    for f in roof_faces:
        if f.get('m') != 'roof' or len(f.get('v') or []) < 3:
            continue
        verts = [tuple(map(float, v)) for v in f['v']]
        pl = _plane_of(verts)
        if pl is None:
            continue
        o, nrm = pl
        poly = [(v[0], v[1]) for v in verts]
        if abs(_shoelace(poly)) < 4.0:
            continue
        if nrm[2] > 0.995:                         # flat roof or mansard deck
            _flat_joists(faces, poly, max(v[2] for v in verts), bb)
            continue
        if nrm[2] < 0.2:                           # wall-steep: not a roof plane
            continue
        sloped += 1
        if not rafters:                            # drawn by _build_hip_stick_frame
            continue
        g = np.array([-nrm[0], -nrm[1]]) / nrm[2]  # dz / d(plan) up the slope
        u = g / float(np.linalg.norm(g))
        t = (-u[1], u[0])
        zat = lambda x, y: float(o[2] + g[0] * (x - o[0]) + g[1] * (y - o[1]))
        proj = [x * t[0] + y * t[1] for x, y in poly]
        lo, hi = min(proj), max(proj)
        s0 = bb[0] * t[0] + bb[1] * t[1]
        k = math.ceil((lo + 0.75 - s0) / PLANE_RAFTER_OC)
        s = s0 + k * PLANE_RAFTER_OC
        while s <= hi - 0.75 + 1e-6:
            for w0, w1 in _line_cuts(poly, t, s, (u[0], u[1])):
                if w1 - w0 < 6.0:
                    continue
                a = (t[0] * s + u[0] * w0, t[1] * s + u[1] * w0)
                b = (t[0] * s + u[0] * w1, t[1] * s + u[1] * w1)
                za, zb = zat(*a) + PLANE_TOP, zat(*b) + PLANE_TOP
                _sloped_board(faces, (a[0], a[1], za), (b[0], b[1], zb),
                              PLANE_RAFTER[0], PLANE_RAFTER[1],
                              min(za, zb) - PLANE_RAFTER[1] - 1.0, 'roof_frame')
                _tally('plane_rafter')     # 24 in o.c. members (Wren b9d4d18 walk)
            s += PLANE_RAFTER_OC
        ze = min(v[2] for v in verts)
        n = len(verts)
        for i in range(n):
            p, q = verts[i], verts[(i + 1) % n]
            dx, dy = q[0] - p[0], q[1] - p[1]
            L = math.hypot(dx, dy)
            if L < 6.0:
                continue
            if max(p[2], q[2]) < ze + 2.0:         # eave edge
                continue
            along = abs(dx * u[0] + dy * u[1]) / L
            if along > 0.995:                      # rake: the end common covers it
                continue
            key = tuple(sorted(((round(p[0]), round(p[1])), (round(q[0]), round(q[1])))))
            edges.setdefault(key, (p, q))
    for p, q in edges.values():
        za, zb = p[2] + PLANE_TOP, q[2] + PLANE_TOP
        _sloped_board(faces, (p[0], p[1], za), (q[0], q[1], zb), PLANE_HIP[0], PLANE_HIP[1],
                      min(za, zb) - PLANE_HIP[1] - 1.0, 'roof_frame')
        _tally('plane_hip_valley')   # hips and valleys of a drawn roof
    # a flat roof's joists are its ceiling joists; sloped roofs get the chords
    _chord_rects = (rects or [tuple(bb)]) if sloped else ()
    for r in (_chord_rects if chords else ()):
        x0, y0, x1, y1 = (float(v) for v in r[:4])
        pz = float(r[4]) if len(r) >= 5 and r[4] is not None else plate_z
        if x1 - x0 < 24 or y1 - y0 < 24:
            continue
        if x1 - x0 <= y1 - y0:                     # chords span x, stations along y
            nst = max(2, int(math.ceil((y1 - y0) / PLANE_RAFTER_OC)) + 1)
            for i in range(nst):
                y = y0 + i * (y1 - y0) / (nst - 1)
                _prism(faces, [(x0, y - 0.75), (x1, y - 0.75), (x1, y + 0.75), (x0, y + 0.75)],
                       pz, pz + 3.5, 'roof_frame', 1)
        else:
            nst = max(2, int(math.ceil((x1 - x0) / PLANE_RAFTER_OC)) + 1)
            for i in range(nst):
                x = x0 + i * (x1 - x0) / (nst - 1)
                _prism(faces, [(x - 0.75, y0), (x + 0.75, y0), (x + 0.75, y1), (x - 0.75, y1)],
                       pz, pz + 3.5, 'roof_frame', 1)
    # Hurricane ties on hip / drawn / stepped-story roofs. Ties only: laterals, gable
    # braces and rake overhangs are a gable-truss layout and would cut through a shed or hip.
    if sloped and bb:
        for r in _chord_rects:
            minx, miny, maxx, maxy = (float(v) for v in r[:4])
            pz = float(r[4]) if len(r) >= 5 and r[4] is not None else plate_z
            if maxx - minx < 24 or maxy - miny < 24:
                continue
            rbb = (minx, miny, maxx, maxy)
            along_y = (maxx - minx) <= (maxy - miny)
            run = (maxy - miny) if along_y else (maxx - minx)
            nst = max(2, int(math.ceil(run / PLANE_RAFTER_OC)) + 1)
            if along_y:
                stations = [miny + i * run / (nst - 1) for i in range(nst)]
            else:
                stations = [minx + i * run / (nst - 1) for i in range(nst)]
            spec = _roof_hw.resolve_roof_hardware(
                rbb, pz, pitch, eave_in, stations,
                along_y=along_y, roof_style=roof_style or 'hip')
            for t in spec.get('ties') or []:
                _draw_hurricane_tie(faces, t['x'], t['y'], t['z'], along_y, rbb)
    return len(faces) - start


def _raised_ceiling_ledgers(faces, ln, plate_z):
    """Where a ceiling joist ends on a wall drawn taller for a raised eave
    (raised_wall_rises), that wall's top plate is above the ceiling, so the
    joist ends bear on a ceiling-level ledger in the wall, drawn once per
    wall run from the same raised-wall data."""
    if not _RAISED_EAVE_WALLS:
        return
    x0, y0, x1, y1 = ln['box']
    along_y = bool(ln.get('along_y'))
    for i, w in enumerate(_RAISED_EAVE_WALLS):
        if not (w['z0'] < plate_z - 1.5 and w['top'] > plate_z + 0.5):
            continue
        horiz = abs(w['y2'] - w['y1']) <= abs(w['x2'] - w['x1'])
        if horiz == along_y:        # joists run along x when along_y: their
            continue                # ends meet walls that run along y
        pos = (w['y1'] + w['y2']) / 2.0 if horiz else (w['x1'] + w['x2']) / 2.0
        edges = (x0, x1) if along_y else (y0, y1)
        if not any(abs(pos - e) <= 6.0 for e in edges):
            continue
        lo, hi = sorted((w['x1'], w['x2']) if horiz else (w['y1'], w['y2']))
        a0, a1 = (x0, x1) if horiz else (y0, y1)
        lo, hi = max(lo, a0), min(hi, a1)
        if hi - lo < 1.0:
            continue
        key = (i, round(plate_z, 1), round(lo), round(hi))
        if key in _CEILING_LEDGERS:
            continue
        _CEILING_LEDGERS.add(key)
        h = float(w.get('t') or 3.5) / 2.0
        if horiz:
            pts = [(lo, pos - h), (hi, pos - h), (hi, pos + h), (lo, pos + h)]
        else:
            pts = [(pos - h, lo), (pos + h, lo), (pos + h, hi), (pos - h, hi)]
        _prism(faces, pts, plate_z - 1.5, plate_z, 'plate', w.get('story') or 1)


def _draw_ceiling_joists(faces, lines, plate_z):
    """2x6 ceiling joists as the takeoff lists them: per line two boards from
    the walls, lapped side by side past the center (R802.3.2). Tally 2/line."""
    for ln in lines or ():
        x0, y0, x1, y1 = ln['box']
        _raised_ceiling_ledgers(faces, ln, plate_z)
        lap = float(ln.get('lap', 3.0))
        if ln.get('single'):
            # The span fits one stock board: one board wall to wall, no lap.
            for off in ln['offsets']:
                if ln['along_y']:
                    y = min(y1 - 0.75, max(y0 + 0.75, y0 + off))
                    _prism(faces, [(x0, y - 0.75), (x1, y - 0.75),
                                   (x1, y + 0.75), (x0, y + 0.75)],
                           plate_z, plate_z + 5.5, 'roof_frame', 1)
                else:
                    x = min(x1 - 0.75, max(x0 + 0.75, x0 + off))
                    _prism(faces, [(x - 0.75, y0), (x + 0.75, y0),
                                   (x + 0.75, y1), (x - 0.75, y1)],
                           plate_z, plate_z + 5.5, 'roof_frame', 1)
                _tally('ceiling_joist', 1)
            continue
        for off in ln['offsets']:
            if ln['along_y']:
                y = min(y1 - 0.75, max(y0 + 0.75, y0 + off))
                xm = (x0 + x1) / 2.0
                d = 1.5 if y + 2.25 <= y1 else -1.5
                _prism(faces, [(x0, y - 0.75), (xm + lap, y - 0.75),
                               (xm + lap, y + 0.75), (x0, y + 0.75)],
                       plate_z, plate_z + 5.5, 'roof_frame', 1)
                _prism(faces, [(xm - lap, y - 0.75 + d), (x1, y - 0.75 + d),
                               (x1, y + 0.75 + d), (xm - lap, y + 0.75 + d)],
                       plate_z, plate_z + 5.5, 'roof_frame', 1)
            else:
                x = min(x1 - 0.75, max(x0 + 0.75, x0 + off))
                ym = (y0 + y1) / 2.0
                d = 1.5 if x + 2.25 <= x1 else -1.5
                _prism(faces, [(x - 0.75, y0), (x + 0.75, y0),
                               (x + 0.75, ym + lap), (x - 0.75, ym + lap)],
                       plate_z, plate_z + 5.5, 'roof_frame', 1)
                _prism(faces, [(x - 0.75 + d, ym - lap), (x + 0.75 + d, ym - lap),
                               (x + 0.75 + d, y1), (x - 0.75 + d, y1)],
                       plate_z, plate_z + 5.5, 'roof_frame', 1)
            _tally('ceiling_joist', 2)


def _takeoff_eave_in(items, kind):
    """Eave length (in) the takeoff counts gable stations over, for one roof
    mass; None when the plan has several masses or no rooms."""
    try:
        groups = framing_layout.roof_room_groups(items, _fl_settings(kind))
        if len(groups) != 1:
            return None
        return framing_layout._est()._plan_span(groups[0])[1] * 12.0 or None
    except Exception:
        _crash_log.note_swallowed('viewer3d._takeoff_eave_in')
        return None


def _piece_ceiling_lines_for_3d(items, kind):
    """Per-drawn-piece ceiling joists from the takeoff (None: not piece mode)."""
    try:
        return framing_layout._est().piece_ceiling_joist_lines(items, _fl_settings(kind))
    except Exception:
        _crash_log.note_swallowed('viewer3d._piece_ceiling_lines_for_3d')
        return None


def _piece_frame_layout_for_3d(items, kind):
    """Takeoff per-piece stick layout (None: not piece mode; 3D keeps its path)."""
    try:
        return framing_layout._est().piece_roof_frame_layout(items, _fl_settings(kind))
    except Exception:
        _crash_log.note_swallowed('viewer3d._piece_frame_layout_for_3d')
        return None


def _piece_roof_faces(pieces, wall_h, roof_pitch, eave_default):
    """Sheathing for the clipped pieces the takeoff frames (nested dropped)."""
    faces = []
    gables = []
    for p in pieces or ():
        x0, y0, x1, y1 = p['box']
        if p['kind'] == 'hip':
            rect = (x0, y0, x1, y1, p['pitch'])
            faces.extend(_hip_roof_faces([rect], p['plate_in'], p['ov_in'], 1))
        else:
            gables.append({
                'type': 'roof', 'x': x0, 'y': y0, 'w': x1 - x0, 'h': y1 - y0,
                'ridge': p['ridge'], 'ridge_at': p['ridge_at'],
                'pitch': p['pitch'], 'plate_in': p['plate_in'],
                'overhang_in': p['ov_in'], 'label': p.get('label') or '',
                '_rake1': bool(p.get('rake1', True)), '_rake2': bool(p.get('rake2', True)),
            })
    if gables:
        faces.extend(_elev_roof_faces(gables, wall_h, roof_pitch, eave_default))
    return faces


def _gable_end_studs(faces, ridge_x, ends, s_lo, s_hi, z_plate, zline, spacing):
    """Gable-end wall framing (owner t934u): vertical 2x4 studs (3.5 in deep
    through the wall, 1.5 in wide) from the top plate up to the underside of
    the end rafter, the top cut to that slope so nothing reaches the rafter or
    the shingles. ends: (rafter centre on the ridge axis, +1 / -1 inward) per
    open gable end. zline(s): rafter underside at s across the span. Stud
    outer face is flush with the end rafter's outer face. End studs 3.5 in
    off each plate end, the rest at the stud spacing. Part gable_stud.
    Returns the number of studs."""
    spacing = float(spacing or 16.0)
    sw, dw = 1.5, 3.5
    cs = [s_lo + 3.5, s_hi - 3.5]
    k = 1
    while s_lo + k * spacing < s_hi - 3.5 - 4.0:
        v = s_lo + k * spacing
        if v > cs[0] + 4.0:
            cs.insert(len(cs) - 1, v)
        k += 1
    cs = sorted(cs)

    def xy(a, s):
        return (a, s) if ridge_x else (s, a)

    n = 0
    start = len(faces)
    for a_r, inward in ends:
        a_out = a_r - inward * 0.75
        a_lo, a_hi = sorted((a_out, a_out + inward * dw))
        for c in cs:
            sa, sb = c - sw / 2.0, c + sw / 2.0
            za, zb = zline(sa), zline(sb)
            if min(za, zb) - z_plate < 3.0:
                continue
            if zline(c) > max(za, zb) + 0.01:       # straddles the ridge
                za = zb = min(za, zb)
            bot = [xy(a_lo, sa), xy(a_hi, sa), xy(a_hi, sb), xy(a_lo, sb)]
            top = [(*bot[0], za), (*bot[1], za), (*bot[2], zb), (*bot[3], zb)]
            low = [(q[0], q[1], z_plate) for q in bot]
            _add(faces, top, 'roof_frame', 1)
            _add(faces, list(reversed(low)), 'roof_frame', 1)
            for i in range(4):
                j = (i + 1) % 4
                _add(faces, [low[i], low[j], top[j], top[i]], 'roof_frame', 1)
            n += 1
    _stamp_frame(faces, start, 'roof_frame')
    _mark_part(faces, start, 'gable_stud')
    return n


def _explicit_gable_studs(faces, recs):
    """Gable-end studs for drawn gable roofs framed from their planes (no
    takeoff piece layout): the open ends of each span_gable record."""
    sp = framing_layout.stud_spacing_in(_EST_SETTINGS)
    rw, rd = PLANE_RAFTER
    for r in recs:
        peak, ridge = r['peak'], r['ridge']

        def zline(sv, r=r, peak=peak, ridge=ridge):
            k = r['k_lo'] if sv <= ridge else r['k_hi']
            return peak - abs(ridge - sv) * k + PLANE_TOP - rd
        ends = []
        if r['open0']:
            ends.append((r['a0'] + 0.75, 1.0))
        if r['open1']:
            ends.append((r['a1'] - 0.75, -1.0))
        if ends:
            _gable_end_studs(faces, r['axis'] == 'x', ends, r['s0'], r['s1'],
                             r['plate'], zline, sp)


def _build_gable_piece_frame(faces, p, others=None):
    """Gable commons and ridge of one clipped piece, at the takeoff stations."""
    x0, y0, x1, y1 = p['box']
    plate = float(p['plate_in'])
    pitch = float(p['pitch'] or 4) / 12.0
    ov = float(p['ov_in'] or 0)
    ridge_x = p['ridge'] == 'x'
    t = float(p['ridge_at'] or 0.5)
    run1, run2 = float(p['run1_in']), float(p['run2_in'])
    ov1 = ov if p.get('eave1') else 0.0
    ov2 = ov if p.get('eave2') else 0.0
    rk1 = ov if p.get('rake1') else 0.0
    rk2 = ov if p.get('rake2') else 0.0
    rw, rd = PLANE_RAFTER
    hw, hd = PLANE_HIP

    def Z(d):
        return plate + PLANE_TOP + d * pitch

    # One peak from the takeoff's gable geometry (gable_roof_geometry): both
    # faces hold the drawn pitch; the short side's heel sits higher
    # (eave_in1 / eave_in2 above the plate).
    peak = (plate + PLANE_TOP + float(p['rise_in'])
            if p.get('rise_in') is not None else Z(max(run1, run2)))
    heel1 = plate + PLANE_TOP + float(p.get('eave_in1') or 0.0)
    heel2 = plate + PLANE_TOP + float(p.get('eave_in2') or 0.0)

    def board(p0, p1, w, dep):
        _sloped_board(faces, p0, p1, w, dep, min(p0[2], p1[2]) - dep - 1.0, 'roof_frame')

    n = 0
    if ridge_x:
        ry = y0 + t * (y1 - y0)
        for off in p['stations']:
            x = x0 + off
            board((x, y0 - ov1, heel1 - ov1 * pitch), (x, ry, peak), rw, rd)
            board((x, y1 + ov2, heel2 - ov2 * pitch), (x, ry, peak), rw, rd)
            n += 2
        a0, a1 = x0 - rk1, x1 + rk2
        pcs = [float(v) * 12.0 for v in (p.get('ridge_pcs') or [])] or [a1 - a0]
        pos, n_ridge = a0, 0
        for i, ln in enumerate(pcs):
            nxt = a1 if i == len(pcs) - 1 else min(a1, pos + ln)
            if nxt > pos + 0.5:
                board((pos, ry, peak), (nxt, ry, peak), hw, hd)
                n_ridge += 1
            pos = nxt
    else:
        rx = x0 + t * (x1 - x0)
        for off in p['stations']:
            y = y0 + off
            board((x0 - ov1, y, heel1 - ov1 * pitch), (rx, y, peak), rw, rd)
            board((x1 + ov2, y, heel2 - ov2 * pitch), (rx, y, peak), rw, rd)
            n += 2
        a0, a1 = y0 - rk1, y1 + rk2
        pcs = [float(v) * 12.0 for v in (p.get('ridge_pcs') or [])] or [a1 - a0]
        pos, n_ridge = a0, 0
        for i, ln in enumerate(pcs):
            nxt = a1 if i == len(pcs) - 1 else min(a1, pos + ln)
            if nxt > pos + 0.5:
                board((rx, pos, peak), (rx, nxt, peak), hw, hd)
                n_ridge += 1
            pos = nxt
    _tally('rafter', n)
    if n_ridge:
        _tally('ridge_beam', n_ridge)
    _piece_overhang_members(faces, p, plate, pitch, ov1, ov2, rk1, rk2,
                            heel1, heel2, peak, board, others)
    # Gable-end wall framing on every open gable end (the takeoff's rake flags;
    # an end that butts another roof is not a gable).
    st = [float(v) for v in (p.get('stations') or ())]
    if st and (p.get('rake1') or p.get('rake2')):
        lo_a, hi_a = (x0, x1) if ridge_x else (y0, y1)
        lo_s, hi_s = (y0, y1) if ridge_x else (x0, x1)
        sr = lo_s + t * (hi_s - lo_s)
        ends = []
        if p.get('rake1'):
            ends.append((lo_a + st[0], 1.0))
        if p.get('rake2'):
            ends.append((lo_a + st[-1], -1.0))
        # Rafter tops, as boards above: eave tail line to the peak.
        l1 = (lo_s - ov1, heel1 - ov1 * pitch)
        l2 = (hi_s + ov2, heel2 - ov2 * pitch)

        def zline(sv):
            za = l1[1] + (peak - l1[1]) * (sv - l1[0]) / max(sr - l1[0], 1.0)
            zb = l2[1] + (peak - l2[1]) * (l2[0] - sv) / max(l2[0] - sr, 1.0)
            return min(za, zb) - rd
        _gable_end_studs(faces, ridge_x, ends, lo_s, hi_s, plate, zline,
                         framing_layout.stud_spacing_in(_EST_SETTINGS))
    tp = p.get('tie_points') or ()
    if tp:
        _ties_at_rafter_plates(faces, [(t[0], t[1]) for t in tp], plate,
                               [t[2] for t in tp], (x0, y0, x1, y1))


def _piece_overhang_members(faces, p, plate, pitch, ov1, ov2, rk1, rk2,
                            heel1, heel2, peak, board, others=None):
    """Overhang framing of one drawn gable piece (owner t932u): a 2x6
    sub-fascia (gutter board) on each eave's tail ends, a 2x6 fly (barge)
    rafter on each rake and 2x4 lookouts 24 in o.c. from the gable wall out
    to it. Parts eave / barge / lookout, m roof_frame, like the plain gable
    (_add_overhang_members). The eave stops where another piece at this
    plate covers it, so an L / T valley gets no board through the other roof.
    """
    x0, y0, x1, y1 = p['box']
    ridge_x = p['ridge'] == 'x'
    t = float(p['ridge_at'] or 0.5)
    sw, sd = _roof_hw.SUBFASCIA_W, _roof_hw.SUBFASCIA_D
    bw, bd = _roof_hw.BARGE_W, _roof_hw.BARGE_D
    lw, ld = _roof_hw.LOOKOUT_W, _roof_hw.LOOKOUT_D
    if ridge_x:
        s0, s1, a0, a1 = y0, y1, x0, x1
    else:
        s0, s1, a0, a1 = x0, x1, y0, y1
    sr = s0 + t * (s1 - s0)

    def P(a, s, z):
        return (a, s, z) if ridge_x else (s, a, z)

    pieces, others = others, []
    for q in pieces or ():
        if abs(float(q['plate_in']) - plate) > 24.0:
            continue
        qx0, qy0, qx1, qy1 = q['box']
        qo = float(q.get('ov_in') or 0)
        others.append((qx0 - qo, qy0 - qo, qx1 + qo, qy1 + qo))

    def free_runs(s_line, b0, b1):
        cuts = []
        for qx0, qy0, qx1, qy1 in others:
            if ridge_x:
                if qy0 + 0.5 < s_line < qy1 - 0.5:
                    cuts.append((qx0, qx1))
            elif qx0 + 0.5 < s_line < qx1 - 0.5:
                cuts.append((qy0, qy1))
        return [(a, b) for a, b in _segments_minus_abs(b0, b1, cuts) if b - a > 6.0]

    b0, b1 = a0 - rk1, a1 + rk2
    start = len(faces)
    for ov, s_wall, sgn, heel in ((ov1, s0, -1.0, heel1), (ov2, s1, 1.0, heel2)):
        if ov < 1.0 or abs(sr - s_wall) < 1.0:
            continue
        s_line = s_wall + sgn * (ov - sw / 2.0)
        z = heel - ov * pitch
        for a, b in free_runs(s_wall + sgn * ov, b0, b1):
            board(P(a, s_line, z), P(b, s_line, z), sw, sd)
    _mark_part(faces, start, 'eave')
    start = len(faces)
    rakes = [(rk1, a0, -1.0), (rk2, a1, 1.0)]
    for rk, a_wall, sgn in rakes:
        if rk < 1.0:
            continue
        a_line = a_wall + sgn * (rk - bw / 2.0)
        for ov, s_wall, heel, ssgn in ((ov1, s0, heel1, -1.0), (ov2, s1, heel2, 1.0)):
            if abs(sr - s_wall) < 1.0:
                continue
            board(P(a_line, s_wall + ssgn * ov, heel - ov * pitch),
                  P(a_line, sr, peak), bw, bd)
    _mark_part(faces, start, 'barge')
    start = len(faces)
    n_lk = 0
    for rk, a_wall, sgn in rakes:
        if rk < 1.0:
            continue
        a_in = a_wall - sgn * 3.5          # over the gable-end top plate
        a_out = a_wall + sgn * (rk - bw)   # to the fly rafter's inside face
        for s_wall, heel, ssgn in ((s0, heel1, 1.0), (s1, heel2, -1.0)):
            run = abs(sr - s_wall)
            if run < 12.0:
                continue
            k = (peak - heel) / run
            d = lw / 2.0 + 12.0
            while d < run - 6.0:
                s = s_wall + ssgn * d
                z = heel + k * d
                board(P(a_in, s, z), P(a_out, s, z), lw, ld)
                n_lk += 1
                d += 24.0
    _mark_part(faces, start, 'lookout')
    return n_lk


def _segments_minus_abs(b0, b1, cuts):
    """[b0, b1] less the (a, b) intervals in cuts."""
    runs = [(b0, b1)]
    for c0, c1 in cuts:
        nxt = []
        for a, b in runs:
            if c1 <= a or c0 >= b:
                nxt.append((a, b))
                continue
            if c0 > a:
                nxt.append((a, c0))
            if c1 < b:
                nxt.append((c1, b))
        runs = nxt
    return runs


def _build_piece_stick_frame(faces, pieces):
    """Draw every clipped piece from the takeoff layout; tally per piece."""
    global _PIECE_FRAMING_TALLY
    _PIECE_FRAMING_TALLY = []
    pieces = list(pieces or ())
    for p in pieces:
        before = dict(_FRAMING_TALLY)
        if p['kind'] == 'hip':
            g = {'box': p['box'], 'run_ft': p['run_ft'], 'hip': True, 'pitch': p['pitch']}
            g['tie_points'] = p.get('tie_points') or ()
            _build_hip_stick_frame(faces, [g], p['plate_in'], p['pitch'],
                                   p['ov_in'], None, draw_edges=True,
                                   ridge_pcs=p.get('ridge_pcs'),
                                   layout=p.get('hip_layout'))
        else:
            _build_gable_piece_frame(faces, p, [q for q in pieces if q is not p])
        drawn = {}
        for k, v in _FRAMING_TALLY.items():
            d = v - before.get(k, 0)
            if d:
                drawn[k] = d
        _PIECE_FRAMING_TALLY.append({
            'label': p.get('label') or '', 'kind': p['kind'],
            'counts': dict(p.get('counts') or {}), 'drawn': drawn,
        })


def _roof_piece_plate_z(d, wall_h, items=None, n_stories=1):
    """Plate of one drawn roof piece, as _elev_roof_faces sets it."""
    plate = _num_or_none(d.get('plate_in'))
    if plate is None:
        story = _item_story(d)
        if story == 1 and _story_missing(d):
            story = _upper_storey_default(d, items, wall_h, n_stories)
        plate = 0.0 if story == 0 else max(1, story) * float(wall_h)
    return float(plate)


def _ceiling_lines_for_3d(items, kind):
    try:
        return framing_layout.ceiling_joist_lines(items, _fl_settings(kind))
    except Exception:
        _crash_log.note_swallowed('viewer3d._ceiling_lines_for_3d')
        return None


def _fl_ridge_along_y(w, h):
    return framing_layout.ridge_along_y(w, h)


def _hip_groups_for_3d(items, rects, kind=None):
    """The takeoff's stick hip boxes when 3D draws the same hips: every box
    matches one 3D hip rectangle (within 2 in). None otherwise (plane frame)."""
    if _roof_hw.normalize_roof_framing(_ROOF_FRAMING) != 'stick' or not rects:
        return None
    try:
        groups = framing_layout.roof_groups(items, _fl_settings(kind))
    except Exception:
        import logging
        logging.getLogger('denncad.viewer3d').warning(
            'hip layout: takeoff roof groups failed', exc_info=True)
        return None
    if not groups or not all(g['hip'] for g in groups) or len(groups) != len(rects):
        return None
    out = []
    for g in groups:
        hit = next((r for r in rects
                    if all(abs(float(a) - float(b)) <= 2.0 for a, b in zip(r[:4], g['box']))), None)
        if hit is None:
            return None
        out.append(dict(g, pitch=float(hit[4]) if len(hit) > 4 else None))
    return out


def _build_hip_stick_frame(faces, groups, plate_z, pitch, eave_in=0.0, kind=None,
                           draw_edges=False, ridge_pcs=None, layout=None):
    """Stick hip framing laid out by the takeoff (framing_layout.hip_layout ==
    estimator._calc_hip_rafters): commons both sides along the ridge, king
    commons, 4 hips (2x8) and jacks at the rafter spacing from every corner,
    ridge board L - W. Tops on the roof plane, 3.5 in over the plate at the wall
    line, tails out to the eave. Tallies rafter / hip_rafter / jack_rafter.

    draw_edges also draws the four hips and the ridge (piece mode has no
    plane-frame edges). ridge_pcs, when set, are the LVL stock lengths (ft)."""
    s = _fl_settings(kind)
    ov = max(0.0, float(eave_in or 0.0))
    rw, rd = PLANE_RAFTER
    hw, hd = PLANE_HIP
    for g in groups:
        x0, y0, x1, y1 = (float(v) for v in g['box'])
        lay = layout if layout is not None else framing_layout.hip_layout(
            g['box'], g['run_ft'], s)
        W, L, ridge = lay['W'], lay['L'], lay['ridge']
        if W < 24 or L < 24:
            continue
        p = float(g.get('pitch') or pitch or 6) / 12.0
        along_y = (x1 - x0) <= (y1 - y0)
        half = W / 2.0

        def P(a, b, d):
            z = plate_z + PLANE_TOP + d * p
            return ((x0 + a, y0 + b, z) if along_y else (x0 + b, y0 + a, z))

        def board(a0, b0, d0, a1, b1, d1, w, dep):
            q0, q1 = P(a0, b0, d0), P(a1, b1, d1)
            _sloped_board(faces, q0, q1, w, dep, min(q0[2], q1[2]) - dep - 1.0, 'roof_frame')

        n_rafter = n_jack = n_hip = 0
        for off in lay['commons']:
            b = half + off
            board(-ov, b, -ov, half, b, half, rw, rd)
            board(W + ov, b, -ov, half, b, half, rw, rd)
            n_rafter += 2
        board(half, -ov, -ov, half, min(half, L / 2.0), min(half, L / 2.0), rw, rd)
        board(half, L + ov, -ov, half, max(L - half, L / 2.0), min(half, L / 2.0), rw, rd)
        n_rafter += 2
        if lay['kings'] == 4:
            board(-ov, L / 2.0, -ov, half, L / 2.0, half, rw, rd)
            board(W + ov, L / 2.0, -ov, half, L / 2.0, half, rw, rd)
            n_rafter += 2
        for (ca, cb, sa, sb) in ((0.0, 0.0, 1, 1), (W, 0.0, -1, 1), (0.0, L, 1, -1), (W, L, -1, -1)):
            ea, eb = (half, half) if cb == 0.0 else (half, L - half)
            if draw_edges:
                board(ca - sa * ov, cb - sb * ov, -ov, ea, eb, half, hw, hd)
            n_hip += 1
            for x in lay['jacks']:
                x = min(x, half)
                # long-wall jack (runs across the short side), end-wall jack (along the long side)
                board(ca - sa * ov, cb + sb * x, -ov, ca + sa * x, cb + sb * x, x, rw, rd)
                board(ca + sa * x, cb - sb * ov, -ov, ca + sa * x, cb + sb * x, x, rw, rd)
                n_jack += 2
        n_ridge = 0
        if draw_edges and ridge > 0:
            pcs = [float(v) * 12.0 for v in (ridge_pcs or [])] or [ridge]
            pos = half
            end = L - half
            for i, ln in enumerate(pcs):
                nxt = end if i == len(pcs) - 1 else min(end, pos + ln)
                if nxt > pos + 0.5:
                    board(half, pos, half, half, nxt, half, hw, hd)
                    n_ridge += 1
                pos = nxt
        # Ridge board: the plane frame's ridge edge (drawn once) unless
        # draw_edges (piece mode) already put it in.
        _tally('rafter', n_rafter)
        _tally('hip_rafter', n_hip)
        _tally('jack_rafter', n_jack)
        if n_ridge:
            _tally('ridge_beam', n_ridge)
        if draw_edges and g.get('tie_points'):
            tp = g['tie_points']
            _ties_at_rafter_plates(faces, [(t[0], t[1]) for t in tp], plate_z,
                                   [t[2] for t in tp], (x0, y0, x1, y1))


def _pole_shell(walls, bb):
    """Exterior walls, or the footprint rectangle when the plan has none."""
    ext = [w for w in (walls or []) if w.get('ext')]
    if ext or not bb:
        return ext
    minx, miny, maxx, maxy = bb
    rect = (
        (minx, miny, maxx, miny),
        (maxx, miny, maxx, maxy),
        (maxx, maxy, minx, maxy),
        (minx, maxy, minx, miny),
    )
    out = []
    for x1, y1, x2, y2 in rect:
        seg = _seg(x1, y1, x2, y2)
        if not seg:
            continue
        out.append({
            'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2,
            'seg': seg, 't': 6.0, 'ext': True, 'story': 1, 'ops': [],
        })
    return out


def _build_trusses(faces, bb, plate_z, pitch, spacing_in, eave_in=0.0,
                   heel_out=0.0):
    """Post-frame trusses along the depth. The roof quads stay whole."""
    minx, miny, maxx, maxy = bb
    W, D = maxx - minx, maxy - miny
    if W < 24 or D < 24:
        return
    pitch = max(1, int(pitch or 4))
    spacing_in = max(24.0, float(spacing_in or 48.0))
    along_y = True  # trusses span the width, same axis as the metal takeoff
    stations = []
    z_heel = plate_z + 3.5
    if along_y:
        run, span = D, W
        rise = (span / 2.0) * (pitch / 12.0)
        n = max(2, min(36, int(math.ceil(run / spacing_in)) + 1))
        step = run / (n - 1)
        midx = (minx + maxx) / 2.0
        for i in range(n):
            y = miny + i * step
            stations.append(y)
            x0, x1 = minx - heel_out, maxx + heel_out
            _prism(faces, [(x0, y - 0.75), (x1, y - 0.75),
                           (x1, y + 0.75), (x0, y + 0.75)],
                   plate_z, plate_z + 3.5, 'roof_frame', 1)
            _sloped_board(faces, (minx, y, z_heel),
                          (midx, y, z_heel + rise),
                          1.5, 5.5, plate_z, 'roof_frame')
            _sloped_board(faces, (maxx, y, z_heel),
                          (midx, y, z_heel + rise),
                          1.5, 5.5, plate_z, 'roof_frame')
            _rafter_tails(faces, minx, maxx, y, z_heel, pitch, eave_in, True)
            _fink_webs(faces, minx, maxx, y, z_heel, rise, True)
    else:
        run, span = W, D
        rise = (span / 2.0) * (pitch / 12.0)
        n = max(2, min(36, int(math.ceil(run / spacing_in)) + 1))
        step = run / (n - 1)
        midy = (miny + maxy) / 2.0
        for i in range(n):
            x = minx + i * step
            stations.append(x)
            y0, y1 = miny - heel_out, maxy + heel_out
            _prism(faces, [(x - 0.75, y0), (x + 0.75, y0),
                           (x + 0.75, y1), (x - 0.75, y1)],
                   plate_z, plate_z + 3.5, 'roof_frame', 1)
            _sloped_board(faces, (x, miny, z_heel),
                          (x, midy, z_heel + rise),
                          1.5, 5.5, plate_z, 'roof_frame')
            _sloped_board(faces, (x, maxy, z_heel),
                          (x, midy, z_heel + rise),
                          1.5, 5.5, plate_z, 'roof_frame')
            _rafter_tails(faces, miny, maxy, x, z_heel, pitch, eave_in, False)
            _fink_webs(faces, miny, maxy, x, z_heel, rise, False)
    _tally('pb_truss', len(stations))     # OWNER5: 3D-vs-list tally
    _add_roof_hardware(faces, bb, plate_z, pitch, eave_in, stations, along_y,
                       spacing_in=spacing_in)


GUTTER_BOARD_T = 1.5      # nominal 2x6 gutter board (sub-fascia): actual 1-1/2 x 5-1/2 in
GUTTER_BOARD_W = 5.5


def _add_gutter_boards(faces, bb, plate_z, pitch, eave_in):
    """2x6 gutter board nailed across the plumb-cut ends of the eave truss tails.

    Pole barn / post-frame only (called from _build_pole_frame). Trusses span
    X, so the eave tails leave the minx and maxx sides. The board's inner face
    sits on the tail-end plane (x = bb edge -/+ eave_in), so it is outside the
    tails and its outer face is 1-1/2 in beyond them. It is 5-1/2 in tall,
    centred on the plumb-cut end, and runs the full length of the tail row.
    Ready for fascia. Faces are part 'gutter_board' (3D only, no takeoff line).
    """
    minx, miny, maxx, maxy = bb
    e = max(0.0, float(eave_in or 0.0))
    if e < 0.2:
        return
    pitch = max(1, int(pitch or 4))
    z_tail = (plate_z + 3.5) - e * (float(pitch) / 12.0)   # top of the tail at its plumb cut
    cut_h = 5.5                                           # _rafter_tails: 1.5 x 5.5 chord, plumb cut
    z_mid = z_tail - cut_h / 2.0
    z0 = z_mid - GUTTER_BOARD_W / 2.0
    z1 = z_mid + GUTTER_BOARD_W / 2.0
    y0, y1 = miny - 0.75, maxy + 0.75
    start = len(faces)
    for x_in, x_out in ((minx - e, minx - e - GUTTER_BOARD_T),
                        (maxx + e, maxx + e + GUTTER_BOARD_T)):
        _prism(faces, [(x_in, y0), (x_out, y0), (x_out, y1), (x_in, y1)],
               z0, z1, 'roof_frame', 1)
    _mark_part(faces, start, 'gutter_board')
    _stamp_frame(faces, start, 'roof_frame', axis=(0.0, 1.0, 0.0),
                 origin=(float(minx - e), float(y0), float(z0)))


def _build_pole_frame(faces, walls, bb, wall_h, col_in, girt_in, truss_in,
                      pitch, face, include_roof, eave_in=0.0, pole=None):
    """Posts, girts, and trusses. A pole barn is not a stud wall."""
    shell = _pole_shell(walls, bb)
    face = max(3.5, float(face or 5.5))
    col_in = max(48.0, float(col_in or 96.0))
    girt_in = max(12.0, float(girt_in or 36.0))
    spec = pole or {}
    embed_in = float(spec.get('embed_in', 48.0) or 48.0)
    purlin_in = float(spec.get('purlin_in', 24.0) or 24.0)
    skirt = str(spec.get('skirt', 'pt_skirt') or 'pt_skirt')
    for w in shell:
        w['_embed_in'] = embed_in
    placed_posts = set()
    for wall in shell:
        length, ux, uy, nx, ny = wall['seg']
        if length < 12:
            continue
        spacing = col_in
        if length / spacing > 40:
            spacing = length / 40.0
        garages = []
        for op in wall.get('ops') or []:
            width = op['s1'] - op['s0']
            if op.get('kind') == 'door' and width >= 72.0:
                board_h = 11.25 if width > 120.0 else 9.25
                head_top = min(wall_h, op['z1'] + board_h)
                garages.append((op['s0'], op['s1'], head_top))
        stations = [0.0]
        s = spacing
        while s < length - spacing * 0.45:
            if not any(a + 3.0 < s < b - 3.0 for a, b, _z in garages):
                stations.append(s)
            s += spacing
        if length - stations[-1] > 1.0:
            stations.append(length)
        for a, b, _z in garages:
            for edge in (a, b):
                if 0.0 <= edge <= length and not any(abs(edge - p) < 4.0 for p in stations):
                    stations.append(edge)
        stations.sort()

        embed = max(24.0, float(wall.get('_embed_in') or 48.0))
        def post_at(s_pos):
            px = wall['x1'] + ux * s_pos
            py = wall['y1'] + uy * s_pos
            # Corner posts are generated by both meeting walls; keep one.
            key = (round(px, 1), round(py, 1))
            if key in placed_posts:
                return
            placed_posts.add(key)
            # Owner 4:06 PM CT: do not draw the embed or the buried
            # footing pad; the post starts at finished grade. The takeoff
            # still lists full embed depth.
            _stick(faces, px, py, ux, uy, nx, ny, 0.0, wall_h, 'pole', 1, face, face)
            _tally('pb_post')
            start_ft = len(faces)
            # Visible grade collar / rat guard only (no below-grade pad).
            _axis_box(faces, px, py, face + 4.0, face + 4.0, 0.0, 3.0, 'footing', 1)
            _mark_part(faces, start_ft, 'footing')

        for s_pos in stations:
            post_at(s_pos)

        def girt_run(s_a, s_b, zc, depth=0):
            if depth > 8 or s_b - s_a < 4.0:
                return
            for a, b, head in garages:
                if s_b <= a + 0.5 or s_a >= b - 0.5 or zc >= head - 1.0:
                    continue
                if s_a < a - 1.0:
                    girt_run(s_a, min(s_b, a), zc, depth + 1)
                if s_b > b + 1.0:
                    girt_run(max(s_a, b), s_b, zc, depth + 1)
                return
            mid = (s_a + s_b) / 2.0
            off = face / 2.0 + 0.75
            _stick(faces,
                   wall['x1'] + ux * mid + nx * off,
                   wall['y1'] + uy * mid + ny * off,
                   ux, uy, nx, ny, zc - 2.75, zc + 2.75,
                   'girt', 1, s_b - s_a - 0.4, 1.5)
            _tally('pb_girt')

        z = girt_in
        rows = []
        while z < wall_h - 6.0:
            rows.append(z)
            z += girt_in
        rows.append(max(girt_in, wall_h - 2.75))
        for i in range(len(stations) - 1):
            for zc in rows:
                girt_run(stations[i] + face / 2.0, stations[i + 1] - face / 2.0, zc)

        for a, b, head_top in garages:
            board_h = 11.25 if (b - a) > 120.0 else 9.25
            top = head_top
            bot = top - board_h
            span = (b - a) + face
            mid = (a + b) / 2.0
            for sign in (1.0, -1.0):
                off = sign * (face / 2.0 + 0.75)
                _stick(faces,
                       wall['x1'] + ux * mid + nx * off,
                       wall['y1'] + uy * mid + ny * off,
                       ux, uy, nx, ny, bot, top, 'header', 1, span, 1.5)
                _tally('pb_header')
    # Skirt / splash board at grade (PT 2x8) on every shell wall.
    if skirt and skirt != 'none':
        start = len(faces)
        for wall in shell:
            length, ux, uy, nx, ny = wall['seg']
            if length < 12:
                continue
            off = face / 2.0 + 0.75
            _stick(faces,
                   wall['x1'] + ux * (length / 2.0) + nx * off,
                   wall['y1'] + uy * (length / 2.0) + ny * off,
                   ux, uy, nx, ny, 0.0, 7.25, 'girt', 1, length, 1.5)
        _mark_part(faces, start, 'skirt')
    _add_truss_carriers(faces, shell, wall_h, face,
                       band_size=str(spec.get('band_size', '') or ''),
                       along_y=True)
    _add_knee_braces(faces, shell, wall_h, face, col_in, bb=bb, along_y=True)
    if include_roof and bb:
        heel_out = face / 2.0 + 1.5  # covers the outer band top
        _build_trusses(faces, bb, wall_h, pitch, truss_in, eave_in,
                       heel_out=heel_out)
        _add_pole_purlins(faces, bb, wall_h, pitch, eave_in, purlin_in)
        _add_gutter_boards(faces, bb, wall_h, pitch, eave_in)


def _footprint(d):
    """Plan box of one serialised item, or None."""
    t = d.get('type')
    if t in ('room', 'roof'):
        x, y = float(d.get('x', 0)), float(d.get('y', 0))
        return (x, y, x + float(d.get('w', 0)), y + float(d.get('h', 0)))
    if t in ('wall', 'window'):
        xs = (float(d.get('x1', 0)), float(d.get('x2', 0)))
        ys = (float(d.get('y1', 0)), float(d.get('y2', 0)))
        return (min(xs), min(ys), max(xs), max(ys))
    if t == 'joist_fill':
        x, y = float(d.get('x', 0)), float(d.get('y', 0))
        return (x, y, x + float(d.get('w', 0)), y + float(d.get('h', 0)))
    if t == 'shape':
        x, y = float(d.get('x', 0)), float(d.get('y', 0))
        return (x, y, x + float(d.get('w', 0)), y + float(d.get('h', 0)))
    if t in ('door', 'cased_opening', 'post', 'fixture'):
        x, y = float(d.get('x', 0)), float(d.get('y', 0))
        return (x, y, x, y)
    return None


def _boxes_overlap(a, b):
    return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


def _inflate_box(bb, pad):
    return (bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad)


def _union_box(a, b):
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def _box_center(bb):
    return ((bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0)


def _point_near_boxes(pt, boxes, pad):
    x, y = pt
    for b in boxes:
        if b[0] - pad <= x <= b[2] + pad and b[1] - pad <= y <= b[3] + pad:
            return True
    return False


_HOME_PART_KINDS = frozenset((
    'stair', 'stair_l', 'stair_u', 'stair_spiral', 'deck', 'fence', 'shrub'))
_HOME_PART_WORDS = ('deck', 'porch', 'stair', 'step', 'awning', 'fence', 'railing',
                    'shrub', 'hedge', 'bush')


def _home_part_fixture(d):
    """A fixture that is part of the home (deck, porch, stairs, awning, fence, shrub).

    Only these follow the house at any distance. Cars, sheds, dumpsters and the
    other yard extras still need to be drawn near a building.
    """
    if d.get('type') != 'fixture':
        return False
    try:
        from fixture3d import classify_fixture
        spec = _specs().get(d.get('fixture_type', ''))
        ftype = d.get('fixture_type', '')
        label = spec[0] if spec else ftype
        cat = spec[1] if spec else ''
        if classify_fixture(ftype, label, cat, spec[4] if spec and len(spec) > 4 else None) \
                in _HOME_PART_KINDS:
            return True
        blob = f'{ftype} {label}'.lower()
        return any(w in blob for w in _HOME_PART_WORDS)
    except Exception:
        _crash_log.note_swallowed('viewer3d._home_part_fixture')
        return False


def _cluster_items(items, gap=36.0):
    """Group items whose footprints sit within ``gap`` inches of each other."""
    seeds = []
    loose = []
    for d in items:
        box = _footprint(d)
        if box is None:
            continue
        area = (box[2] - box[0]) * (box[3] - box[1])
        if d.get('type') in ('room', 'wall', 'joist_fill', 'roof') and area >= 16.0:
            seeds.append([d, box])
        else:
            loose.append(d)
    if not seeds:
        return [items] if items else []
    parent = list(range(len(seeds)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(seeds)):
        bi = _inflate_box(seeds[i][1], gap / 2.0)
        for j in range(i + 1, len(seeds)):
            if _boxes_overlap(bi, _inflate_box(seeds[j][1], gap / 2.0)):
                parent[find(j)] = find(i)
    groups = {}
    for i, (d, _box) in enumerate(seeds):
        groups.setdefault(find(i), []).append(d)
    result = list(groups.values())
    boxes = []
    for group in result:
        bb = _bbox_of(group)
        boxes.append(bb)
    for d in loose:
        box = _footprint(d)
        if box is None:
            continue
        cx, cy = _box_center(box)
        best, best_d = None, 1e18
        for group, bb in zip(result, boxes):
            if not bb:
                continue
            dx = 0.0 if bb[0] <= cx <= bb[2] else min(abs(cx - bb[0]), abs(cx - bb[2]))
            dy = 0.0 if bb[1] <= cy <= bb[3] else min(abs(cy - bb[1]), abs(cy - bb[3]))
            dist = math.hypot(dx, dy)
            if dist < best_d:
                best, best_d = group, dist
        if best is not None and (best_d <= gap * 3.0 or _home_part_fixture(d)):
            best.append(d)
    return result


_PATIO_BOXES: list = []


def _opening_symbol_fixture(d):
    """American Foursquare walk (#36) bug 1: a library window / door symbol
    (w_dh_30, d_single_24, ...) is a wall opening like a Window / Door tool item,
    so one set on a house wall along a deck / porch / patio edge stays with the
    house instead of joining the deck group (which dropped it from 3D)."""
    if d.get('type') != 'fixture':
        return False
    ft = str(d.get('fixture_type', ''))
    return ft.startswith('w_') or ft.startswith('d_')


def _plan_groups(items, gap=36.0):
    """Split the plan into buildings and drawn decks, each at its own box.

    A room whose name contains "deck", and a joist bay that sits outside
    every other room, is a deck. Everything else clusters into buildings.
    Rooms that touch stay one building. A shell drawn a few feet away
    stays its own building.
    """
    deck_boxes = []
    room_boxes = []
    _PATIO_BOXES.clear()
    for d in items:
        if d.get('type') != 'room':
            continue
        box = _footprint(d)
        if not box:
            continue
        import takeoff_rules as _dd
        _k = _dd.effective_kind(d)
        if _k == 'Patio':
            _PATIO_BOXES.append(box)
        elif _k in ('Deck', 'Porch'):
            deck_boxes.append(box)
        else:
            room_boxes.append(box)
    # A sheet whose only structure is joist bays (no rooms, walls, posts, doors,
    # windows, roofs or shapes) is a lone deck, not a building (no phantom pier,
    # plate or roof around it). Bays drawn with posts / doors keep the old grouping.
    lone_bays = not room_boxes and not deck_boxes and not any(
        d.get('type') in ('wall', 'post', 'door', 'cased_opening', 'window', 'roof', 'shape')
        for d in items)
    deck_items, rest = [], []
    patio_items = []
    for d in items:
        box = _footprint(d)
        if box is None:
            rest.append(d)
            continue
        center = _box_center(box)
        # A house wall / opening on the deck edge stays with the house (t815u): it used to
        # join the deck group, which widened the deck and dropped that wall from 3D.
        on_deck = (bool(deck_boxes) and _point_near_boxes(center, deck_boxes, 8.0)
                   and d.get('type') not in ('wall', 'door', 'window', 'cased_opening')
                   and not _opening_symbol_fixture(d))
        if (d.get('type') == 'room' and _PATIO_BOXES
                and __import__("takeoff_rules").is_patio(d)) or (
                _PATIO_BOXES and d.get('type') not in ('room', 'wall', 'door', 'window', 'cased_opening')
                and not _opening_symbol_fixture(d)
                and _point_near_boxes(center, _PATIO_BOXES, 8.0)
                and not _point_near_boxes(center, room_boxes, 4.0)):
            patio_items.append(d)
            continue
        outside = (d.get('type') == 'joist_fill'
                   and room_boxes
                   and not _point_near_boxes(center, room_boxes, 4.0)
                   and (box[2] - box[0]) >= 36.0
                   and (box[3] - box[1]) >= 36.0)
        lone = (lone_bays and d.get('type') == 'joist_fill'
                and (box[2] - box[0]) >= 36.0 and (box[3] - box[1]) >= 36.0)
        if on_deck or outside or lone or (
                d.get('type') == 'joist_fill' and deck_boxes and not room_boxes):
            deck_items.append(d)
        else:
            rest.append(d)
    groups = []
    for chunk, kind in ((rest, 'building'), (deck_items, 'deck'), (patio_items, 'patio')):
        if not chunk:
            continue
        for cluster in _cluster_items(chunk, gap):
            structural = [d for d in cluster
                          if d.get('type') in ('room', 'wall', 'joist_fill')]
            bb = _bbox_of(structural) or _bbox_of(cluster)
            if kind == 'deck' and lone_bays:
                # _bbox_of counts a joist bay by its corner only; a lone deck
                # needs the whole bay.
                for d in structural:
                    box = _footprint(d)
                    if box:
                        bb = box if bb is None or bb[0] == bb[2] else _union_box(bb, box)
            if bb:
                groups.append({'kind': kind, 'items': cluster, 'bb': bb})
    return groups


def _side_and_depth(house, deck):
    """Which side of ``house`` a drawn deck sits on, and its depth in inches."""
    if not house or not deck:
        return None, None
    hx0, hy0, hx1, hy1 = house
    dx0, dy0, dx1, dy1 = deck
    hcx, hcy = _box_center(house)
    cx, cy = _box_center(deck)
    ox = min(hx1, dx1) - max(hx0, dx0)
    oy = min(hy1, dy1) - max(hy0, dy0)
    if ox >= oy:
        side = 'front' if cy < hcy else 'rear'
        depth = dy1 - dy0
    else:
        side = 'left' if cx < hcx else 'right'
        depth = dx1 - dx0
    if depth < 36.0:
        return None, None
    choices = [ft * 12 for ft in DECK_DEPTHS_FT]
    snapped = min(choices, key=lambda c: abs(c - depth))
    return side, snapped


def deck_from_plan(item_dicts):
    """Return ``(side, depth_in)`` when a drawn deck sits against a building.

    ``side`` is none when the sheet has no separate deck. Depth is one of
    the viewer depths (8, 10, 12, 14, 16 ft).
    """
    items, _n = _prepare([dict(d) for d in item_dicts], 1)
    groups = _plan_groups(items)
    buildings = [g for g in groups if g['kind'] == 'building']
    decks = [g for g in groups if g['kind'] == 'deck']
    if not buildings or not decks:
        return None, None
    primary = max(buildings, key=lambda g: (g['bb'][2] - g['bb'][0]) * (g['bb'][3] - g['bb'][1]))
    deck = min(decks, key=lambda g: math.hypot(
        _box_center(g['bb'])[0] - _box_center(primary['bb'])[0],
        _box_center(g['bb'])[1] - _box_center(primary['bb'])[1]))
    return _side_and_depth(primary['bb'], deck['bb'])


def _xy_in_poly(x, y, poly):
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y):
            cross = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < cross:
                inside = not inside
        j = i
    return inside


def _near_poly(x, y, poly, pad):
    if _xy_in_poly(x, y, poly):
        return True
    pad2 = pad * pad
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        length2 = dx * dx + dy * dy
        if length2 < 1e-6:
            t = 0.0
        else:
            t = ((x - x0) * dx + (y - y0) * dy) / length2
            if t < 0.0:
                t = 0.0
            elif t > 1.0:
                t = 1.0
        qx, qy = x0 + t * dx, y0 + t * dy
        if (x - qx) * (x - qx) + (y - qy) * (y - qy) <= pad2:
            return True
    return False


def _tuck_shell_under_roof(faces):
    """Drop siding that stands up through a slope.

    The plate meets the roof on the wall centerline. The outside face is
    a few inches past that, so its top and the white cap sit above the
    shingles. Those vertices, and the cap's edge on the plane, drop just
    under the slope. The gable triangle is left alone.
    """
    roofs = []
    for face in faces:
        if face.get('m') != 'roof':
            continue
        verts = face.get('v') or []
        if len(verts) < 3:
            continue
        origin = np.asarray(verts[0], float)
        normal = None
        for i in range(1, len(verts) - 1):
            edge_b = np.asarray(verts[i], float) - origin
            edge_c = np.asarray(verts[i + 1], float) - origin
            cross = np.cross(edge_b, edge_c)
            length = float(np.linalg.norm(cross))
            if length > 1e-4:
                normal = cross / length
                break
        if normal is None:
            continue
        if float(normal[2]) < 0.0:
            normal = -normal
        if float(normal[2]) < 0.15:
            continue
        poly = [(float(p[0]), float(p[1])) for p in verts]
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        # A point outside the padded box can't be within the pad of the
        # outline, so the box test skips the full check without changing it.
        roofs.append((float(origin[0]), float(origin[1]), float(origin[2]),
                      float(normal[0]), float(normal[1]), float(normal[2]), poly,
                      min(xs) - 8.0, max(xs) + 8.0, min(ys) - 8.0, max(ys) + 8.0))
    if not roofs:
        return
    for face in faces:
        if face.get('m') not in ('wall_ext', 'trim'):
            continue
        moved = False
        new_verts = []
        top = max(float(p[2]) for p in face['v'])
        for point in face['v']:
            x, y, z = float(point[0]), float(point[1]), float(point[2])
            # Only the top of the wall. A lower roof must not shorten the
            # bottom of the story above it.
            if z < top - 1.0:
                new_verts.append((x, y, z))
                continue
            best_z = None
            best_poke = 8.0
            for ox, oy, oz, nx, ny, nz, poly, bx0, bx1, by0, by1 in roofs:
                if x < bx0 or x > bx1 or y < by0 or y > by1:
                    continue
                if not _near_poly(x, y, poly, 8.0):
                    continue
                rise = (nx * (x - ox)
                        + ny * (y - oy))
                z_plane = oz - rise / nz
                poke = z - z_plane
                # On the plane counts. The cap's inner edge sits there and
                # otherwise reads as a light line along the shingles.
                if -0.25 < poke < best_poke:
                    best_poke = poke
                    best_z = z_plane
            if best_z is not None:
                z = best_z - 0.85
                moved = True
            new_verts.append((x, y, z))
        if moved:
            face['v'] = new_verts



def _apply_pole_finishes(faces, roofing, pole):
    """Stamp Mac-D metal walls / roof / trim colors on a pole-barn model.

    Per-wall finish.cladding already on a face is honored. Houses never
    call this. Takeoff is not derived from these stamps.
    """
    from metal_palette import (
        DEFAULT_ROOF_COLOR, DEFAULT_TRIM_COLOR, DEFAULT_WALL_COLOR,
        normalize_metal_color,
    )
    spec = pole or {}
    wall_clad = str(spec.get('wall_cladding') or spec.get('pb_wall_cladding')
                    or 'metal').lower().replace('&', ' ').replace('_', ' ')
    metal_walls = not any(tok in wall_clad for tok in
                          ('board', 'batten', 'smart', 'vinyl', 'siding',
                           'shingle', 'lp ', 'wood'))
    wall_c = normalize_metal_color(
        spec.get('wall_color') or spec.get('pb_wall_color'), DEFAULT_WALL_COLOR)
    roof_c = normalize_metal_color(
        spec.get('roof_color') or spec.get('pb_roof_color'), DEFAULT_ROOF_COLOR)
    trim_c = normalize_metal_color(
        spec.get('trim_color') or spec.get('pb_trim_color'), DEFAULT_TRIM_COLOR)
    metal_roof = (roofing == 'metal')
    for f in faces:
        m = f.get('m')
        fin = dict(f.get('finish') or {})
        if metal_walls and m in ('wall_ext', 'gable'):
            clad = (fin.get('cladding') or '').lower()
            if not clad:
                f['finish'] = {'cladding': 'metal', 'color': wall_c, 'profile': 'mac_d'}
                f['detail'] = 'mac_d'
                f['rgb'] = wall_c
            elif clad == 'metal':
                col = normalize_metal_color(fin.get('color') or wall_c, wall_c)
                fin['color'] = col
                fin['profile'] = fin.get('profile') or 'mac_d'
                f['finish'] = fin
                f['detail'] = f.get('detail') or 'mac_d'
                if not f.get('rgb'):
                    f['rgb'] = col
        # Building-level metal wainscot (owner t792u). Honor an explicit
        # per-wall wainscot already on the face.
        if (metal_walls and m == 'wall_ext'
                and (spec.get('wainscot') or spec.get('pb_wainscot'))):
            fin = dict(f.get('finish') or {})
            if (fin.get('wainscot') or 'none') in ('', 'none', None):
                from metal_palette import DEFAULT_ROOF_COLOR
                wcol = normalize_metal_color(
                    spec.get('wainscot_color') or spec.get('pb_wainscot_color'),
                    DEFAULT_ROOF_COLOR)
                raw_h = spec.get('wainscot_height_in')
                if raw_h is None:
                    try:
                        raw_h = float(spec.get('wainscot_height_ft')
                                      or spec.get('pb_wainscot_height_ft')
                                      or 3.0) * 12.0
                    except (TypeError, ValueError):
                        raw_h = 36.0
                fin['wainscot'] = 'metal'
                fin['wainscot_height_in'] = _clamp_wainscot_height_in(raw_h)
                fin['wainscot_color'] = wcol
                if not fin.get('cladding'):
                    fin['cladding'] = 'metal'
                    fin['profile'] = fin.get('profile') or 'mac_d'
                f['finish'] = fin
        if metal_roof and m in ('roof', 'ridge'):
            if (f.get('detail') or '') in ('mac_d', 'macd', 'metal', ''):
                f['detail'] = 'mac_d'
                f['rgb'] = roof_c
        if m in ('fascia', 'soffit'):
            f['rgb'] = trim_c


def _building_wainscot_cfg(spec):
    """The per-structure wainscot (houses, sheds, garages) carried in the
    ``pole`` spec dict as ``wainscot_cfg``; None when it is off. Pole barns
    never read it (they keep the metal wainscot path)."""
    cfg = (spec or {}).get('wainscot_cfg')
    if not cfg:
        return None
    import wainscot_catalog as wc
    mid = str(cfg.get('material') or wc.DEFAULT_MATERIAL)
    name = wc.color_name(mid, cfg.get('color'))
    return {
        'material': mid, 'color': name,
        'rgb': cfg.get('rgb') or wc.color_hex(mid, name),
        'height_in': _clamp_wainscot_height_in(
            cfg.get('height_in') or float(cfg.get('height_ft') or 3.0) * 12.0),
    }


_FDN_T = 8.0                # CMU / poured wall thickness
_FDN_PROUD = 0.75           # flush with the 3/4 in base band above it
_FDN_RGB = '#a4a49f'        # gray CMU


def _add_house_foundation(faces, walls, bb, grade_z):
    """Continuous 8 in perimeter foundation under a house that would otherwise
    stand on a grid of posts (3D only; the takeoff is untouched): a CMU wall
    from grade up to the bottom of the siding under every ground-floor outside
    wall, plus a post only where an upper outside wall is cantilevered past the
    foundation (interior support)."""
    cx, cy = (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0
    ground = [w for w in walls if w.get('ext') and w.get('story') == 1
              and float(w.get('z0', 0.0) or 0.0) <= 6.0]
    # Owner t928u: the proud block face runs on past each outside corner by
    # its own projection, so the two faces meet in a crisp 90 deg corner
    # instead of leaving a notched / soft vertical strip at the corner.
    oc = _outside_corner_ends(ground, cx, cy)
    for wall in ground:
        ext = _wall_ext_sign(wall, cx, cy)
        half = float(wall.get('t') or 4.0) / 2.0
        top = float(wall.get('z0', 0.0) or 0.0)
        start = len(faces)
        _len = float(wall['seg'][0])
        e0 = _FDN_PROUD if (id(wall), 0.0) in oc else 0.0
        e1 = _FDN_PROUD if (id(wall), _len) in oc else 0.0
        ohds = sorted((float(op['s0']), float(op['s1']))
                      for op in (wall.get('ops') or ())
                      if op.get('style') == 'overhead' or op.get('kind') == 'overhead')
        # Batch 52 (Walk #54 bug 2): the overhead-door foundation opening is for a
        # garage door that drops to a slab at grade. A door whose wall stands on the
        # raised floor (bottom at the floor line, well above grade) keeps the stem
        # wall under it, so no foundation drop / open gap shows under its threshold.
        if top >= -0.5 and top - float(grade_z) > 8.0:
            ohds = []
        if top - grade_z > 0.5:
            segs = [(-half - e0, _len + half + e1)]
            for a, b in ohds:
                nxt = []
                for u0, u1 in segs:
                    if b <= u0 or a >= u1:
                        nxt.append((u0, u1))
                    else:
                        if a > u0 + 0.5:
                            nxt.append((u0, a))
                        if b < u1 - 0.5:
                            nxt.append((b, u1))
                segs = nxt
            for u0, u1 in segs:
                _wall_strip(faces, wall, u0, u1,
                            ext * (half - _FDN_T), ext * (half + _FDN_PROUD),
                            grade_z, top, material='foundation')
            for f in faces[start:]:
                f['part'] = 'foundation_wall'
                if _RICH:
                    f['m'] = 'wall_ext'
                    f['side'] = 'ext'
                    f['finish'] = {'wainscot': 'material', 'wainscot_material': 'split_face_block',
                                   'wainscot_color': _FDN_RGB, 'foundation_solid': True}
    # Cantilevered upper walls: a post where nothing below carries the wall line.
    def _dist(px, py, w):
        length, ux, uy, _nx, _ny = w['seg']
        t = max(0.0, min(length, (px - w['x1']) * ux + (py - w['y1']) * uy))
        return math.hypot(px - (w['x1'] + ux * t), py - (w['y1'] + uy * t))
    for wall in walls:
        if not wall.get('ext') or int(wall.get('story') or 1) < 2:
            continue
        length = float(wall['seg'][0])
        n_pts = max(2, int(math.ceil(length / 96.0)) + 1)
        for i in range(n_pts):
            s = length * i / (n_pts - 1)
            px, py = _wall_xy(wall, s, 0.0)
            if any(_dist(px, py, g) <= 8.0 for g in ground):
                continue
            ext = _wall_ext_sign(wall, cx, cy)
            half = float(wall.get('t') or 4.0) / 2.0
            qx, qy = _wall_xy(wall, s, ext * (half - 3.0))
            _axis_box(faces, qx, qy, 5.5, 5.5, grade_z,
                      float(wall.get('z0', 0.0) or 0.0) - 9.25, 'post', 1)


_WAIN_CASING_PAD = 5.0      # rich casing is 3.5 in wide, sill horns 4.5 in: stay clear
_WAIN_CAP_H = 1.5
_WAIN_MIN_BAND = 3.0


def _wain_columns(wall, base, h_abs, shutters):
    """Where the band stands on one wall: ``[(s0, s1, top_z)]``. The band never
    covers an opening: it stops short of every door / casing, and under a
    window whose sill is lower than the band top it steps down so the sill,
    casing and shutters stay clear (shutters hang on the siding above it)."""
    length = float(wall['seg'][0])
    half = float(wall.get('t') or 4.0) / 2.0
    cols = [[-half, length + half, h_abs]]
    for op in wall.get('ops') or []:
        s0, s1 = float(op['s0']), float(op['s1'])
        oz0 = float(op['z0'])
        if op.get('kind') == 'window':
            top = oz0 - 1.25 - 0.3 - _WAIN_CAP_H          # cap clears the sill
            if top >= h_abs:
                continue                                  # sill is above band + cap
            pad = _WAIN_CASING_PAD
            if shutters not in (None, '', 'none') and (s1 - s0) >= 18:
                pad += 1.2 + min(15.0, max(10.5, (s1 - s0) * 0.36)) + 0.6
        else:
            if oz0 > h_abs + _WAIN_CAP_H:
                continue
            top = base                                    # doors: no band at all
            pad = _WAIN_CASING_PAD + (1.0 if op.get('kind') == 'overhead' else 0.5)
        a, b = s0 - pad, s1 + pad
        nxt = []
        for c0, c1, ct in cols:
            if b <= c0 or a >= c1:
                nxt.append([c0, c1, ct])
                continue
            if a > c0:
                nxt.append([c0, a, ct])
            if top - base >= _WAIN_MIN_BAND:
                nxt.append([max(c0, a), min(c1, b), min(ct, top)])
            if b < c1:
                nxt.append([b, c1, ct])
        cols = nxt
    cols = [c for c in sorted(cols) if c[1] - c[0] > 1.0]
    # A short full-height stub squeezed between two openings reads as a stray
    # block: take it down to the lower neighbor (or drop it beside a door).
    for i, c in enumerate(cols):
        if c[2] < h_abs - 0.01 or c[1] - c[0] >= 24.0:
            continue
        if c[0] <= -half + 0.5 or c[1] >= length + half - 0.5:
            continue                                  # a corner piece, keep
        left = cols[i - 1] if i > 0 and abs(cols[i - 1][1] - c[0]) < 0.01 else None
        right = cols[i + 1] if i + 1 < len(cols) and abs(cols[i + 1][0] - c[1]) < 0.01 else None
        c[2] = min(left[2], right[2]) if left is not None and right is not None else base
    return [(c0, c1, ct) for c0, c1, ct in cols if c1 - c0 > 1.0 and ct - base >= _WAIN_MIN_BAND]


def _add_building_wainscot(faces, walls, bb, cfg, shutters='none'):
    """The building wainscot (3D only; the takeoff reads the estimator
    settings): a solid band against the ground-floor outside walls, cut around
    every window and door, with a cap / sill trim on top of each run. The band
    is its own geometry, so the siding, base trim and openings are untouched.
    A wall that is metal clad or has its own wainscot keeps it."""
    import wainscot_catalog as wc
    mat = wc.material(cfg['material'])
    cx, cy = (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0
    h = float(cfg['height_in'])
    proud = max(1.0, wc.proud_in(cfg['material']))        # clears the 3/4 in base band
    fin_band = {'wainscot': 'material', 'wainscot_material': cfg['material'],
                'wainscot_color': cfg['rgb'], 'wainscot_height_in': h,
                'wainscot_proud': proud, 'wainscot_solid': True}
    cap_rgb = cfg['rgb']
    if mat['renderer'] in wc.MASONRY_RENDERERS:
        q = QColor(cap_rgb)
        cap_rgb = QColor.fromRgbF(*(min(1.0, c * 0.35 + 0.65 * 0.82) for c in
                                    (q.redF(), q.greenF(), q.blueF()))).name()
    for wall in walls:
        if not wall.get('ext') or float(wall.get('z0', 0.0) or 0.0) > 6.0:
            continue
        if wall.get('wain_off'):
            continue
        wf = wall.get('finish') or {}
        if wf.get('cladding') == 'metal':
            continue
        if (wf.get('wainscot') or 'none') not in ('', 'none', None):
            continue
        ext = _wall_ext_sign(wall, cx, cy)
        half = float(wall.get('t') or 4.0) / 2.0
        out = ext * half
        base = float(wall.get('z0', 0.0) or 0.0)
        for s0, s1, top in _wain_columns(wall, base, base + h, shutters):
            if top - base < _WAIN_MIN_BAND:
                continue
            start = len(faces)
            _wall_strip(faces, wall, s0, s1, out - ext * 0.1, out + ext * proud,
                        base, top, material='sill')
            for f in faces[start:]:
                f['m'] = 'wall_ext'
                f['side'] = 'ext'
                f['part'] = 'wainscot'
                f['finish'] = dict(fin_band)
            start = len(faces)
            _wall_strip(faces, wall, s0 + 0.2, s1 - 0.2, out + ext * 0.05,
                        out + ext * (proud + 0.9), top, top + _WAIN_CAP_H,
                        material='sill')
            for f in faces[start:]:
                f['part'] = 'wainscot_cap'
                f['rgb'] = cap_rgb


def _build_floor_framing(faces, items, rooms, bb, wall_h, kind, n_stories):
    """Floor framing from the takeoff's regions and layout (CQ-21 Batch 4). On a framed
    foundation the first floor is the takeoff's house regions (drawn joist fills plus
    the bare conditioned rooms); otherwise only the drawn joist fills. Upper floors are
    the takeoff's upper regions."""
    _fl = framing_layout
    drawn = [d for d in items if d.get('type') == 'joist_fill']
    drawn_ids = {id(d) for d in drawn}
    shared = None
    first_z = None
    if kind in ('crawl', 'poured', 'piers'):
        _ff_items = [d for d in items if d.get('_garage_slab_z') is None]
        house_jf, deck_jf = _fl.house_floor_regions(_ff_items, _fl_settings(kind))
        regions = house_jf + deck_jf
        if not regions and bb and not rooms:
            minx, miny, maxx, maxy = bb
            regions = [{'type': 'joist_fill', 'x': minx, 'y': miny,
                        'w': maxx - minx, 'h': maxy - miny, 'spacing': 16}]
        if kind in ('crawl', 'poured'):
            shared = _fl.whole_house_crawl_layout(items, _fl_settings(kind))
    else:
        regions = drawn
    for jf in regions:
        story = _item_story(jf)
        if id(jf) in drawn_ids:
            z_top = _item_z0(jf, wall_h) + _item_height(jf, wall_h) - 1.0
        else:
            z_top = -SUBFLOOR_IN
        if first_z is None and story < 2:
            first_z = z_top
        _draw_floor_region(faces, jf, z_top, story, upper=story >= 2, kind=kind,
                           shared_crawl=shared if story < 2 else None)
    if shared:
        _draw_shared_cantilevers(faces, shared, first_z if first_z is not None else -SUBFLOOR_IN,
                                 kind, 1)
    if n_stories >= 2:
        upper = [r for r in rooms if _item_story(r) >= 2
                 and _num_or_none(r.get('elev_in')) is not None]
        if upper:
            for r in upper:
                z1 = _item_z0(r, wall_h)
                _draw_floor_region(faces, {'x': r['x'], 'y': r['y'], 'w': r['w'],
                                           'h': r['h'], 'spacing': 16},
                                   z1 - SUBFLOOR_IN, int(r.get('_story', 2)), upper=True,
                                   kind=kind)
        else:
            for story in range(2, n_stories + 1):
                z1 = (story - 1) * wall_h
                regs = _fl.upper_floor_regions(items, _fl_settings(kind), story) or (
                    [{'x': bb[0], 'y': bb[1], 'w': bb[2] - bb[0], 'h': bb[3] - bb[1],
                      'spacing': 16}] if bb else [])
                for jf in regs:
                    _draw_floor_region(faces, jf, z1 - SUBFLOOR_IN, story, upper=True, kind=kind)



# -- ranch walk 2026-12-16: roofs per wing / per footprint --

_OPEN_AIR_WORDS = ('porch', 'deck', 'patio', 'balcony', 'carport', 'pergola')


def _room_is_garage(d):
    if str(d.get('kind') or '').strip().lower() == 'garage':      # Cape Cod walk want 3
        return True
    return 'garage' in str(d.get('label') or d.get('name') or '').lower()


def _roofed_rooms(items):
    """Enclosed rooms on story 1 and up (no porch, deck, patio ... rooms)."""
    import takeoff_rules
    out = []
    for d in items or ():
        if d.get('type') != 'room' or _item_story(d) < 1 or d.get('_loft') or d.get('_attic'):
            continue
        if takeoff_rules.stored_kind(d) in ('Deck', 'Porch', 'Patio'):
            continue
        if any(k in str(d.get('label', '')).lower() for k in _OPEN_AIR_WORDS):
            continue
        try:
            x, y = float(d.get('x', 0)), float(d.get('y', 0))
            w, h = float(d.get('w', 0)), float(d.get('h', 0))
        except (TypeError, ValueError):
            continue
        if w < 12.0 or h < 12.0:
            continue
        out.append((d, (x, y, x + w, y + h)))
    return out


def _wing_rects(rects, fill_min=0.88, min_side=48.0, max_cells=1600):
    """Cover the union of plan rectangles with roof wings, widest span first.

    Each wing is a rectangle on the rooms' grid lines that is at least fill_min
    full of rooms (a small empty corner under a roof is fine) and does not overlap
    a wing already taken. An L gives two wings, a T or U three. None when the plan
    is too fine to grid."""
    xs = sorted({round(v, 3) for r in rects for v in (r[0], r[2])})
    ys = sorted({round(v, 3) for r in rects for v in (r[1], r[3])})
    nx, ny = len(xs) - 1, len(ys) - 1
    if nx < 1 or ny < 1 or nx * ny > max_cells:
        return None
    fill = [[0] * ny for _ in range(nx)]
    for i in range(nx):
        cx = (xs[i] + xs[i + 1]) / 2.0
        for j in range(ny):
            cy = (ys[j] + ys[j + 1]) / 2.0
            if any(r[0] <= cx <= r[2] and r[1] <= cy <= r[3] for r in rects):
                fill[i][j] = 1
    taken = [[0] * ny for _ in range(nx)]
    total = sum((xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j])
                for i in range(nx) for j in range(ny) if fill[i][j])

    def prefix(val):
        P = [[0.0] * (ny + 1) for _ in range(nx + 1)]
        for i in range(nx):
            for j in range(ny):
                P[i + 1][j + 1] = (val(i, j) + P[i][j + 1] + P[i + 1][j] - P[i][j])
        return P

    def area(P, i0, i1, j0, j1):
        return P[i1][j1] - P[i0][j1] - P[i1][j0] + P[i0][j0]

    wings = []
    left = total
    while left > 1.0:
        cell = lambda i, j: (xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j])
        Pf = prefix(lambda i, j: cell(i, j) if fill[i][j] and not taken[i][j] else 0.0)
        Pt = prefix(lambda i, j: 1.0 if taken[i][j] else 0.0)
        best = None
        for i0 in range(nx):
            for i1 in range(i0 + 1, nx + 1):
                w = xs[i1] - xs[i0]
                if w < min_side:
                    continue
                for j0 in range(ny):
                    for j1 in range(j0 + 1, ny + 1):
                        h = ys[j1] - ys[j0]
                        if h < min_side:
                            continue
                        if area(Pt, i0, i1, j0, j1) > 0.5:
                            continue
                        got = area(Pf, i0, i1, j0, j1)
                        if got < fill_min * w * h:
                            continue
                        # French Country walk bug 4/6: never let a mostly-empty border
                        # strip (e.g. an open porch between projecting wings, or empty
                        # air beside a rear wing) piggyback on a large room's fill %.
                        if (area(Pf, i0, i1, j0, j0 + 1) < 0.45 * w * (ys[j0 + 1] - ys[j0])
                                or area(Pf, i0, i1, j1 - 1, j1) < 0.45 * w * (ys[j1] - ys[j1 - 1])
                                or area(Pf, i0, i0 + 1, j0, j1) < 0.45 * (xs[i0 + 1] - xs[i0]) * h
                                or area(Pf, i1 - 1, i1, j0, j1) < 0.45 * (xs[i1] - xs[i1 - 1]) * h):
                            continue
                        # Widest span first (the tallest roof, so the wings
                        # tie in below its ridge), then the most rooms covered.
                        key = (round(min(w, h) / 12.0), got)
                        if best is None or key > best[0]:
                            best = (key, got, i0, i1, j0, j1)
        if best is None:
            break
        _key, got, i0, i1, j0, j1 = best
        for i in range(i0, i1):
            for j in range(j0, j1):
                taken[i][j] = 1
        left -= got
        wings.append((xs[i0], ys[j0], xs[i1], ys[j1]))
    return wings


def _wing_axis(rect, earlier):
    """Ridge of a wing: away from the wing it butts (a cross gable), else along the
    long side."""
    x0, y0, x1, y1 = rect
    best = None
    for (b, _ax) in earlier:
        ov_y = min(y1, b[3]) - max(y0, b[1])
        ov_x = min(x1, b[2]) - max(x0, b[0])
        if ov_y > 6.0 and (abs(x0 - b[2]) <= 1.5 or abs(x1 - b[0]) <= 1.5):
            cand = (ov_y, 'x')
        elif ov_x > 6.0 and (abs(y0 - b[3]) <= 1.5 or abs(y1 - b[1]) <= 1.5):
            cand = (ov_x, 'y')
        else:
            continue
        if best is None or cand[0] > best[0]:
            best = cand
    if best is not None:
        return best[1]
    return 'y' if framing_layout.ridge_along_y(max(x1 - x0, 1.0), max(y1 - y0, 1.0)) else 'x'


def _weighted_height(rooms, wall_h):
    tally = {}
    for d, r in rooms:
        hgt = round(_item_height(d, wall_h), 2)
        tally[hgt] = tally.get(hgt, 0.0) + (r[2] - r[0]) * (r[3] - r[1])
    return max(tally.items(), key=lambda kv: (kv[1], -kv[0]))[0]


def _rect_overlap_area(a, b):
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def _ridged_projections(wings, rooms):
    """Mediterranean walk bug 2: a small room with its own Ridge that sticks out past the
    end of the wing it is drawn on (a front bay off a wing's gable end) was swallowed by
    the wing rectangle (fill >= 88%), so it got no roof of its own. Returns
    {wing index: [(bay rect, ridge, pitch or None, side)]} and the bays' story."""
    out = {}
    for d, r in rooms or ():
        rd = (d or {}).get('ridge_dir')
        if rd not in ('x', 'y') or _item_story(d) != 1:
            continue
        for wi, w in enumerate(wings):
            if _rect_overlap_area(w, r) < 0.9 * max(1.0, (r[2] - r[0]) * (r[3] - r[1])):
                continue
            others = [q for _e, q in rooms if q != r and _rect_overlap_area(w, q) > 1.0]
            if not others:
                break
            ux0 = min(q[0] for q in others); uy0 = min(q[1] for q in others)
            ux1 = max(q[2] for q in others); uy1 = max(q[3] for q in others)
            side = None
            if r[3] > uy1 + 6.0 and r[1] >= uy1 - 6.0:
                side = 'y1'
            elif r[1] < uy0 - 6.0 and r[3] <= uy0 + 6.0:
                side = 'y0'
            elif r[2] > ux1 + 6.0 and r[0] >= ux1 - 6.0:
                side = 'x1'
            elif r[0] < ux0 - 6.0 and r[2] <= ux0 + 6.0:
                side = 'x0'
            if side is None:
                break
            across = (r[2] - r[0]) if side[0] == 'y' else (r[3] - r[1])
            wing_across = (w[2] - w[0]) if side[0] == 'y' else (w[3] - w[1])
            if across > wing_across - 12.0:
                break                        # as wide as the wing: a plain extension
            wax = _wing_ridge_override(w, rooms) or _wing_axis(w, [])
            if rd != wax:
                break        # ridge across the wing: the eave-side cross gable rule handles it
            base = {'y1': uy1, 'y0': uy0, 'x1': ux1, 'x0': ux0}[side]
            if side == 'y1':
                bay = (r[0], base, r[2], r[3])
            elif side == 'y0':
                bay = (r[0], r[1], r[2], base)
            elif side == 'x1':
                bay = (base, r[1], r[2], r[3])
            else:
                bay = (r[0], r[1], base, r[3])
            out.setdefault(wi, []).append((bay, rd, _num_or_none(d.get('roof_pitch')), side, base))
            break
    return out


def _clip_wing_projections(wings, rooms):
    """Wings pulled back off their ridged projecting bays (see _ridged_projections)."""
    proj = _ridged_projections(wings, rooms)
    out = []
    for wi, w in enumerate(wings):
        w = list(w)
        for _bay, _rd, _p, side, base in proj.get(wi, ()):
            if side == 'y1':
                w[3] = min(w[3], base)
            elif side == 'y0':
                w[1] = max(w[1], base)
            elif side == 'x1':
                w[2] = min(w[2], base)
            else:
                w[0] = max(w[0], base)
        out.append(tuple(w))
    return out, proj



AFRAME_COURT_OVER = 12.0     # A-frame eave kept on a side that faces the open courtyard


def _clip_poly_half(vs, axis, limit, keep_ge):
    """Sutherland-Hodgman clip of a polygon to axis >= limit (keep_ge) or axis <= limit."""
    out = []
    n = len(vs)
    if n < 3:
        return []

    def inside(p):
        return p[axis] >= limit - 1e-6 if keep_ge else p[axis] <= limit + 1e-6
    for i in range(n):
        p, q = vs[i], vs[(i + 1) % n]
        ip, iq = inside(p), inside(q)
        if ip:
            out.append(p)
        if ip != iq:
            d = q[axis] - p[axis]
            t = (limit - p[axis]) / d if abs(d) > 1e-12 else 0.0
            out.append(tuple(p[k] + (q[k] - p[k]) * t for k in range(3)))
    return out if len(out) >= 3 else []


def _aframe_court_sides(pieces, over=AFRAME_COURT_OVER):
    """Duplex A-frame follow-up: for each wing / bay piece, the clip limits on sides that
    face open ground inside the pieces' bounding box (the courtyard, the gap between the
    front bays). An A-frame's eaves run out to where the slope reaches 6 in over the floor
    (about 7.5 ft), so on those sides they met over the courtyard and roofed it.

    Returns [(rect, [(axis, limit, keep_ge), ...]), ...]."""
    rects = []
    for q in pieces or ():
        try:
            x, y, w, h = (float(q.get(k, 0) or 0) for k in ('x', 'y', 'w', 'h'))
        except (TypeError, ValueError):
            continue
        if w >= 1.0 and h >= 1.0:
            rects.append((x, y, x + w, y + h))
    if len(rects) < 3:
        return []
    bx0 = min(r[0] for r in rects)
    by0 = min(r[1] for r in rects)
    bx1 = max(r[2] for r in rects)
    by1 = max(r[3] for r in rects)

    def covered(px, py):
        return any(r[0] - 0.5 <= px <= r[2] + 0.5 and r[1] - 0.5 <= py <= r[3] + 0.5
                   for r in rects)
    out = []
    for r in rects:
        lims = []
        # (axis, side coord, outward sign, span on the other axis)
        for axis, coord, sg, s0, s1 in ((0, r[0], -1.0, r[1], r[3]), (0, r[2], 1.0, r[1], r[3]),
                                       (1, r[1], -1.0, r[0], r[2]), (1, r[3], 1.0, r[0], r[2])):
            probe = coord + sg * 3.0
            if axis == 0 and not (bx0 < probe < bx1):
                continue
            if axis == 1 and not (by0 < probe < by1):
                continue
            n = max(2, int((s1 - s0) / 12.0))
            opens = 0
            for i in range(n):
                s = s0 + (s1 - s0) * (i + 0.5) / n
                px, py = (probe, s) if axis == 0 else (s, probe)
                if not covered(px, py):
                    opens += 1
            if opens * 4 >= n:          # at least a quarter of the side faces open ground
                if sg < 0:
                    lims.append((axis, coord - over, True))
                else:
                    lims.append((axis, coord + over, False))
        out.append((r, lims))
    return out


def _poly_side(vs, hfun, sign):
    """The part of polygon vs where sign * hfun(p) >= 0 (None when empty)."""
    h = [sign * hfun(p) for p in vs]
    if min(h) >= -1e-6:
        return list(vs)
    if max(h) <= 1e-6:
        return None
    out = []
    n = len(vs)
    for i in range(n):
        p, q = vs[i], vs[(i + 1) % n]
        hp, hq = h[i], h[(i + 1) % n]
        if hp >= 0:
            out.append(tuple(p))
        if (hp >= 0) != (hq >= 0):
            t = hp / (hp - hq)
            out.append(tuple(p[k] + (q[k] - p[k]) * t for k in range(3)))
    return out if len(out) >= 3 else None


def _roof_planes(faces):
    """Upward-facing roof planes of one convex roof: [(nx, ny, nz, d)] with n.p = d, nz > 0."""
    out = []
    for f in faces:
        if f.get('m') != 'roof' or f.get('part') == 'eave_skirt':
            continue
        vs = f.get('v') or ()
        if len(vs) < 3:
            continue
        nx = ny = nz = 0.0
        for i in range(len(vs)):
            x1, y1, z1 = vs[i]
            x2, y2, z2 = vs[(i + 1) % len(vs)]
            nx += (y1 - y2) * (z1 + z2)
            ny += (z1 - z2) * (x1 + x2)
            nz += (x1 - x2) * (y1 + y2)
        ln = math.sqrt(nx * nx + ny * ny + nz * nz)
        if ln < 1e-9:
            continue
        nx, ny, nz = nx / ln, ny / ln, nz / ln
        if nz < 0:
            nx, ny, nz = -nx, -ny, -nz
        if nz < 0.05:
            continue
        d = sum(nx * p[0] + ny * p[1] + nz * p[2] for p in vs) / len(vs)
        if not any(abs(nx - a) < 1e-4 and abs(ny - b) < 1e-4 and abs(d - e) < 0.5
                   for a, b, _c, e in out):
            out.append((nx, ny, nz, d))
    return out


def _split_by_box(vs, box):
    """(inside, [outside pieces]) of polygon vs against the plan box (x0, y0, x1, y1)."""
    sides = ((lambda p: p[0] - box[0]), (lambda p: box[2] - p[0]),
             (lambda p: p[1] - box[1]), (lambda p: box[3] - p[1]))
    outside, rest = [], vs
    for fn in sides:
        o = _poly_side(rest, fn, -1.0)
        if o:
            outside.append(o)
        rest = _poly_side(rest, fn, 1.0)
        if not rest:
            break
    return rest, outside


def _clip_faces_above_roof(faces, planes, box=None):
    """Keep the part of each face on or above a convex roof (z >= the lowest of its planes),
    so a wing roof run into that roof stops on it in valleys. Only the part of a face over
    the plan box (x0, y0, x1, y1) of that roof is cut; the rest is kept as it is."""
    if not planes:
        return list(faces)
    funcs = [(lambda p, pl=pl: p[2] - (pl[3] - pl[0] * p[0] - pl[1] * p[1]) / pl[2])
             for pl in planes]
    out = []
    for f in faces:
        vs = [tuple(v) for v in (f.get('v') or ())]
        if len(vs) < 3:
            out.append(f)
            continue
        if box is not None:
            if (max(v[0] for v in vs) <= box[0] or min(v[0] for v in vs) >= box[2]
                    or max(v[1] for v in vs) <= box[1] or min(v[1] for v in vs) >= box[3]):
                out.append(f)
                continue
            inside, outside = _split_by_box(vs, box)
            if outside:
                for poly in outside:
                    g = dict(f)
                    g['v'] = poly
                    out.append(g)
                if not inside:
                    continue
                f = dict(f)
                f['v'] = inside
                vs = inside
        if any(min(fn(v) for v in vs) >= -1e-6 for fn in funcs):
            out.append(f)
            continue
        if all(max(fn(v) for v in vs) <= 1e-6 for fn in funcs):
            continue                                  # buried under the other roof
        rest, kept = [vs], []
        for fn in funcs:
            nxt = []
            for poly in rest:
                a = _poly_side(poly, fn, 1.0)
                b = _poly_side(poly, fn, -1.0)
                if a:
                    kept.append(a)
                if b:
                    nxt.append(b)
            rest = nxt
            if not rest:
                break
        for poly in kept:
            g = dict(f)
            g['v'] = poly
            out.append(g)
    return out


def _roof_axis_of_faces(faces):
    """'y' when a roof's slopes face +-x (its ridge runs along y), else 'x'."""
    sx = sy = 0.0
    for f in faces:
        if f.get('m') != 'roof' or len(f.get('v') or ()) < 3:
            continue
        vs = f['v']
        nx = ny = nz = 0.0
        for i in range(len(vs)):
            x1, y1, z1 = vs[i]
            x2, y2, z2 = vs[(i + 1) % len(vs)]
            nx += (y1 - y2) * (z1 + z2)
            ny += (z1 - z2) * (x1 + x2)
            nz += (x1 - x2) * (y1 + y2)
        sx += abs(nx)
        sy += abs(ny)
    return 'y' if sx >= sy else 'x'


def _tied_shape_wing_faces(pieces, wall_h, roof_pitch, eave_in, style, n_stories=1):
    """Shed / flat / gambrel / mansard / A-frame (and the other picks) on each wing piece,
    with the owner's roof tie-in standard: a wing whose ridge end butts another wing's
    eave side (same plate, its roof no taller) runs on into that roof up to its ridge and
    is cut off on that roof's slopes, so the two roofs meet in valleys instead of a butt
    joint with the wing's end wall standing up through the other roof."""
    pieces = [q for q in pieces or () if q.get('type') == 'roof']

    def rect(q):
        x, y = float(q.get('x', 0)), float(q.get('y', 0))
        return (x, y, x + float(q.get('w', 0)), y + float(q.get('h', 0)))

    def build(q, r=None, rakes=None):
        if r is not None:
            q = dict(q, x=r[0], y=r[1], w=r[2] - r[0], h=r[3] - r[1])
        if rakes is not None:
            q = dict(q, _gambrel_rakes=tuple(rakes))
        return _drawn_shape_roof_faces(pieces, wall_h, roof_pitch, eave_in, style,
                                       n_stories, pieces=[q]) or []

    built = [build(q) for q in pieces]
    info = []
    for q, fs in zip(pieces, built):
        roof = [f for f in fs if f.get('m') == 'roof']
        top = max((v[2] for f in roof for v in f['v']), default=None)
        info.append({'r': rect(q), 'axis': _roof_axis_of_faces(fs) if roof else None,
                     'top': top, 'plate': float(q.get('plate_in') or 0.0), 'faces': fs,
                     'ridge': [v for f in roof for v in f['v'] if top is not None
                               and v[2] >= top - 0.5]})
    def _roof_xy_box(b):
        pts = [v for f in b['faces'] if f.get('m') == 'roof' for v in (f.get('v') or ())]
        if pts:
            return (min(p[0] for p in pts) - 0.5, min(p[1] for p in pts) - 0.5,
                    max(p[0] for p in pts) + 0.5, max(p[1] for p in pts) + 0.5)
        rb = b['r']
        e = float(eave_in or 0.0) + 1.0
        return (rb[0] - e, rb[1] - e, rb[2] + e, rb[3] + e)

    out = []
    for i, (q, a) in enumerate(zip(pieces, info)):
        ra = a['r']
        ext = list(ra)
        partners = []
        if style == 'mansard':
            # Mansard has steep skirts on all 4 sides: any shorter/equal wing or bay
            # abutting a taller mansard extends into it and clips against its planes.
            for j, b in enumerate(info):
                if j == i or b['top'] is None or a['top'] is None:
                    continue
                if abs(b['plate'] - a['plate']) > 1.5 or b['top'] < a['top'] - 0.5:
                    continue
                if abs(b['top'] - a['top']) <= 0.5 and j > i:
                    continue
                rb = b['r']
                tied = False
                for lo, hi, cross in ((1, 3, (0, 2)), (0, 2, (1, 3))):
                    if ra[cross[0]] < rb[cross[0]] - 1.5 or ra[cross[1]] > rb[cross[1]] + 1.5:
                        continue
                    mid = (rb[lo] + rb[hi]) / 2.0
                    if abs(ra[lo] - rb[hi]) <= 1.5:
                        ext[lo] = min(ext[lo], mid)
                        tied = True
                    elif abs(ra[hi] - rb[lo]) <= 1.5:
                        ext[hi] = max(ext[hi], mid)
                        tied = True
                if tied:
                    partners.append(b)
        elif a['axis'] is not None:
            for j, b in enumerate(info):
                if j == i or b['axis'] is None or b['axis'] == a['axis'] or not b['ridge']:
                    continue
                if abs(b['plate'] - a['plate']) > 1.5 or b['top'] < a['top'] - 0.5:
                    continue
                rb = b['r']
                if a['axis'] == 'y':
                    lo, hi, cross = 1, 3, (0, 2)
                else:
                    lo, hi, cross = 0, 2, (1, 3)
                if ra[cross[0]] < rb[cross[0]] - 1.5 or ra[cross[1]] > rb[cross[1]] + 1.5:
                    continue
                k = 1 if a['axis'] == 'y' else 0
                ridge_at = sum(v[k] for v in b['ridge']) / len(b['ridge'])
                # b's high line has to sit about mid-way across it (a shed whose low eave a
                # butts would carry a's roof on across all of b): no tie then.
                half = (rb[hi] - rb[lo]) / 2.0 + float(eave_in or 0.0) + 1.0
                if abs(ra[lo] - rb[hi]) <= 1.5 and rb[hi] - ridge_at > half:
                    continue
                if abs(ra[hi] - rb[lo]) <= 1.5 and ridge_at - rb[lo] > half:
                    continue
                if abs(ra[lo] - rb[hi]) <= 1.5:              # b lies before a's low end
                    ext[lo] = min(ext[lo], min(ridge_at, rb[hi]))
                elif abs(ra[hi] - rb[lo]) <= 1.5:            # b lies past a's high end
                    ext[hi] = max(ext[hi], max(ridge_at, rb[lo]))
                else:
                    continue
                partners.append(b)
        if not partners:
            for f in a['faces']:
                f['_piece_idx'] = i
            out.extend(a['faces'])
            continue
        rk = None
        if style == 'gambrel':
            k_lo, k_hi = (1, 3) if a['axis'] == 'y' else (0, 2)
            rk = (ext[k_lo] >= ra[k_lo] - 0.5, ext[k_hi] <= ra[k_hi] + 0.5)
        fs = build(q, tuple(ext), rk)
        for b in partners:
            fs = _clip_faces_above_roof(fs, _roof_planes(b['faces']), _roof_xy_box(b))
        for f in fs:
            f['_piece_idx'] = i
        out.extend(fs)
    return out


def _clip_aframe_court(faces, pieces, over=AFRAME_COURT_OVER):
    """Clip each wing / bay A-frame's roof, end wings, side walls and fascia back to
    over past the wall on every side that faces open ground inside the plan box."""
    sides = _aframe_court_sides(pieces, over)
    if not sides or not faces:
        return faces
    groups = {}
    for f in faces:
        vs = f.get('v') or ()
        if not vs:
            continue
        pidx = f.get('_piece_idx')
        if pidx is not None and 0 <= pidx < len(sides):
            best = pidx
        else:
            cx = sum(p[0] for p in vs) / len(vs)
            cy = sum(p[1] for p in vs) / len(vs)
            best, bd = None, None
            for k, (r, _l) in enumerate(sides):
                dx = max(r[0] - cx, 0.0, cx - r[2])
                dy = max(r[1] - cy, 0.0, cy - r[3])
                d = dx * dx + dy * dy
                if bd is None or d < bd:
                    best, bd = k, d
        groups.setdefault(best, []).append(f)
    out = []
    for k, fs in groups.items():
        for f in fs:
            vs = [tuple(map(float, p)) for p in f['v']]
            for axis, limit, keep_ge in sides[k][1]:
                vs = _clip_poly_half(vs, axis, limit, keep_ge)
                if not vs:
                    break
            if vs:
                g = dict(f)
                g['v'] = vs
                out.append(g)
    return out


_OPEN_BOX_WING_STYLES = ('shed', 'flat', 'gambrel', 'mansard', 'aframe')
OPEN_BOX_FILL = 0.97        # wing pieces covering less of the plan box than this: roof per wing


def _wings_leave_open_box(pieces, fill=OPEN_BOX_FILL):
    """Duplex walk bug 4 (+ A-frame follow-up): True when there are 3 or more wing / bay
    pieces and together
    they leave part of their bounding box open (a U around a courtyard, an L, a front bay
    off a wing), so one roof over the box would cover open ground."""
    rects = []
    for q in pieces or ():
        try:
            x, y, w, h = (float(q.get(k, 0) or 0) for k in ('x', 'y', 'w', 'h'))
        except (TypeError, ValueError):
            continue
        if w >= 1.0 and h >= 1.0:
            rects.append((x, y, x + w, y + h))
    if len(rects) < 3:
        # a plain L (two pieces) keeps the one roof it had (its frame and takeoff are
        # pinned by the rend-frame / L-plan tests); U / courtyard / wings with bays split
        return False
    bx0 = min(r[0] for r in rects)
    by0 = min(r[1] for r in rects)
    bx1 = max(r[2] for r in rects)
    by1 = max(r[3] for r in rects)
    box = (bx1 - bx0) * (by1 - by0)
    if box <= 1e-6:
        return False
    # union area on the grid of piece edges (pieces may overlap)
    xs = sorted({v for r in rects for v in (r[0], r[2])})
    ys = sorted({v for r in rects for v in (r[1], r[3])})
    area = 0.0
    for i in range(len(xs) - 1):
        cx = (xs[i] + xs[i + 1]) / 2.0
        for j in range(len(ys) - 1):
            cy = (ys[j] + ys[j + 1]) / 2.0
            if any(r[0] <= cx <= r[2] and r[1] <= cy <= r[3] for r in rects):
                area += (xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j])
    return area < fill * box


def _wing_roof_pieces(items, wall_h, roof_pitch, eave_in):
    """Roof pieces (drawn-roof dicts for _elev_roof_faces) for a building drawn with
    rooms only: one gable per wing so an L or T meets in valleys (the R1 cross-gable
    tie), a garage roof at the garage's own wall height, and a roof on an upper
    room at its own plate (a bonus room over the garage).

    None when one plain gable over the plan box is already right (one rectangle,
    one height, or an upper floor that covers the floor below)."""
    if any(d.get('type') == 'roof' for d in items or ()):
        return None
    rooms = _roofed_rooms(items)
    if not rooms:
        return None
    zones = {}
    for d, r in rooms:
        story = _item_story(d)
        if story == 1:
            key = (1, 0.0, 'garage' if _room_is_garage(d) else 'house')
        else:
            key = (story, round(_item_z0(d, wall_h), 1), 'upper')
        zones.setdefault(key, []).append((d, r))
    plans = []
    for key, zr in sorted(zones.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2])):
        story = key[0]
        z0 = 0.0 if story == 1 else float(key[1])
        if story == 1 and key[2] == 'house':
            hgt = _weighted_height(zr, wall_h)
        elif story == 1:
            hgt = max(_item_height(d, wall_h) for d, _r in zr)
        else:
            hgt = _weighted_height(zr, wall_h)
        wings = _wing_rects([r for _d, r in zr])
        if not wings:
            return None
        wings, _proj = _clip_wing_projections(wings, zr)   # Mediterranean walk bug 2
        plans.append({'story': story, 'plate': z0 + hgt, 'wings': wings, 'rooms': zr,
                      'area': sum((r[2] - r[0]) * (r[3] - r[1]) for _d, r in zr),
                      'proj': _proj})
    # A floor all but covered by the floor above it needs no roof of its own.
    keep = []
    for p in plans:
        above = sum(_rect_overlap_area(a, b) for q in plans
                    if q['story'] > p['story'] for a in q['wings'] for b in p['wings'])
        if above >= 0.9 * p['area']:
            continue
        keep.append(p)
    if not keep:
        return None
    ridged = any((d or {}).get('ridge_dir') in ('x', 'y') for p in keep for d, _r in p['rooms'])
    if len(keep) == 1 and len(keep[0]['wings']) == 1 and not ridged:
        return None
    out = []
    for p in keep:
        done = []
        for wi, rect in enumerate(p['wings']):
            ov = _wing_ridge_override(rect, p.get('rooms'))
            axis = ov or _wing_axis(rect, done)
            # Detect a small ridged bay sticking out past an earlier wing's gable/eave edge
            # (now that _wing_rects keeps bays separate instead of swallowing them).
            is_bay = False
            if ov and p['story'] == 1:
                x0, y0, x1, y1 = rect
                for er, ea in done:
                    if ov != ea:
                        continue
                    ex0, ey0, ex1, ey1 = er
                    if ov == 'y' and (abs(y0 - ey1) <= 1.5 or abs(y1 - ey0) <= 1.5):
                        if x0 >= ex0 - 1.5 and x1 <= ex1 + 1.5 and (x1 - x0) <= (ex1 - ex0) - 12.0:
                            is_bay = True
                            break
                    if ov == 'x' and (abs(x0 - ex1) <= 1.5 or abs(x1 - ex0) <= 1.5):
                        if y0 >= ey0 - 1.5 and y1 <= ey1 + 1.5 and (y1 - y0) <= (ey1 - ey0) - 12.0:
                            is_bay = True
                            break
            done.append((rect, axis))
            pitch = _wing_room_pitch(rect, p.get('rooms'), roof_pitch)
            piece = {'type': 'roof', 'x': rect[0], 'y': rect[1],
                     'w': rect[2] - rect[0], 'h': rect[3] - rect[1],
                     'plate_in': float(p['plate']),
                     'pitch': pitch,
                     'overhang_in': float(eave_in), 'ridge': axis,
                     '_story': p['story'], '_wing': True}
            if is_bay:
                piece['_bay'] = True
                piece['_cross'] = True
            out.append(piece)
            for bay, brd, bp, _side, _base in (p.get('proj') or {}).get(wi, ()):
                out.append({'type': 'roof', 'x': bay[0], 'y': bay[1],
                            'w': bay[2] - bay[0], 'h': bay[3] - bay[1],
                            'plate_in': float(p['plate']), 'pitch': bp or pitch,
                            'overhang_in': float(eave_in), 'ridge': brd,
                            '_story': p['story'], '_wing': True, '_cross': True,
                            '_bay': True})
            for cr, cax, cp in _cross_gable_rects(rect, axis, p.get('rooms'), pitch):
                out.append({'type': 'roof', 'x': cr[0], 'y': cr[1],
                            'w': cr[2] - cr[0], 'h': cr[3] - cr[1],
                            'plate_in': float(p['plate']), 'pitch': cp,
                            'overhang_in': float(eave_in), 'ridge': cax,
                            '_story': p['story'], '_wing': True, '_cross': True})
    return out


def _wing_ridge_override(rect, rooms):
    """Tudor walk gap: a room covering most of a wing with its own Ridge (left-right 'x' /
    top-bottom 'y') turns that wing's ridge."""
    area = max(1.0, (rect[2] - rect[0]) * (rect[3] - rect[1]))
    best = None
    for d, r in rooms or ():
        rd = (d or {}).get('ridge_dir')
        if rd not in ('x', 'y'):
            continue
        ov = _rect_overlap_area(rect, r)
        if ov >= 0.6 * area and (best is None or ov > best[0]):
            best = (ov, rd)
    return best[1] if best else None


def _cross_gable_rects(rect, axis, rooms, pitch):
    """Tudor walk gap: a cross gable. A room on the eave side of a wing whose Ridge runs
    the other way gets a gable of its own from that eave wall back to the main ridge,
    so a front-facing gable meets the main roof in two valleys. Returns
    [(rect, ridge axis, pitch)]; a room wider than the wing's span (its ridge would stand
    over the main ridge) or one not on an eave wall gets none."""
    out = []
    x0, y0, x1, y1 = rect
    area = max(1.0, (x1 - x0) * (y1 - y0))
    for d, r in rooms or ():
        rd = (d or {}).get('ridge_dir')
        if rd not in ('x', 'y') or rd == axis:
            continue
        ra = max(1.0, (r[2] - r[0]) * (r[3] - r[1]))
        if _rect_overlap_area(rect, r) < 0.9 * ra or ra >= 0.6 * area:
            continue
        p = _num_or_none(d.get('roof_pitch')) or pitch
        if axis == 'x':                     # main ridge left-right: eaves top and bottom
            if r[2] - r[0] > (y1 - y0) + 1.0:
                continue
            mid = (y0 + y1) / 2.0
            if abs(r[1] - y0) <= 6.0:
                out.append(((r[0], y0, r[2], mid), 'y', p))
            elif abs(r[3] - y1) <= 6.0:
                out.append(((r[0], mid, r[2], y1), 'y', p))
        else:                               # main ridge top-bottom: eaves left and right
            if r[3] - r[1] > (x1 - x0) + 1.0:
                continue
            mid = (x0 + x1) / 2.0
            if abs(r[0] - x0) <= 6.0:
                out.append(((x0, r[1], mid, r[3]), 'x', p))
            elif abs(r[2] - x1) <= 6.0:
                out.append(((mid, r[1], x1, r[3]), 'x', p))
    return out


def _wing_room_pitch(rect, rooms, roof_pitch):
    """A-frame walk bug 3: a wing's roof keeps the Roof pitch typed on its room (a garage
    at 1/12 is a low-slope membrane roof, not a 6/12 shingle roof): the room covering the
    most of the wing that has a pitch of its own, else the building pitch."""
    best = None
    for d, r in rooms or ():
        p = _num_or_none((d or {}).get('roof_pitch'))
        if p is None or p < 0.01:
            continue
        ov = _rect_overlap_area(rect, r)
        if ov > 1.0 and (best is None or ov > best[0]):
            best = (ov, p)
    return float(best[1]) if best is not None else float(roof_pitch or 4)


def _dress_wing_gables(raw, pieces, ht):
    """_house_gable_dress for each wing roof: its gable ends move out to the wall
    face with a frieze, like the one-box house gable."""
    if ht <= 0:
        return raw
    done = set()
    extra = []
    for p in pieces:
        rect = (float(p['x']), float(p['y']), float(p['x']) + float(p['w']),
                float(p['y']) + float(p['h']))
        mine = []
        for f in raw:
            if id(f) in done or f.get('m') != 'gable' or len(f.get('v', ())) != 3:
                continue
            if all(rect[0] - 0.5 <= v[0] <= rect[2] + 0.5 and rect[1] - 0.5 <= v[1] <= rect[3] + 0.5
                   for v in f['v']):
                mine.append(f)
        if not mine:
            continue
        orig = {id(f): [tuple(v) for v in f['v']] for f in mine}
        out = _house_gable_dress(list(mine), rect, ht)
        others = [(float(q['x']) - ht - 1.0, float(q['y']) - ht - 1.0,
                   float(q['x']) + float(q['w']) + ht + 1.0,
                   float(q['y']) + float(q['h']) + ht + 1.0)
                  for q in pieces if q is not p
                  and abs(float(q.get('plate_in', 0)) - float(p.get('plate_in', 0))) < 1.5]
        for f in mine:
            done.add(id(f))
            o = orig[id(f)]
            vs = [list(v) for v in f['v']]
            axis = 0 if all(abs(v[0] - o[0][0]) < 1e-6 for v in o) else 1
            other = 1 - axis
            base = min(v[2] for v in vs)
            mid = sum(v[other] for v in o) / 3.0
            for i, v in enumerate(vs):
                if abs(v[2] - base) > 1e-6:
                    continue
                if any(r[0] < v[0] < r[2] and r[1] < v[1] < r[3] for r in others):
                    # The wall runs on into the next wing: the corner stays on the
                    # wall line and drops onto that wing's slope at the wall face.
                    v[other] = o[i][other]
                    v[2] = base - ht * float(p.get('pitch', 4.0)) / 12.0
            f['v'] = [tuple(v) for v in vs]
        extra.extend(out[len(mine):])
    return raw + extra


def _plan_rect(d):
    """(x0, y0, x1, y1) of a room, or the thin box of a wall, else None."""
    try:
        if d.get('type') == 'room':
            x, y = float(d.get('x', 0)), float(d.get('y', 0))
            return (x, y, x + float(d.get('w', 0)), y + float(d.get('h', 0)))
        if d.get('type') == 'wall':
            x1, y1, x2, y2 = (float(d[k]) for k in ('x1', 'y1', 'x2', 'y2'))
            return (min(x1, x2) - 1.0, min(y1, y2) - 1.0, max(x1, x2) + 1.0, max(y1, y2) + 1.0)
    except (KeyError, TypeError, ValueError):
        return None
    return None


def floor_elevation_below(d, items, wall_h):
    """Default floor elevation of an upper-story room or wall with no elevation of its
    own: the top of the room under it on the story below (ranch walk: a bonus room
    over a 12 ft garage sat at 8 ft). None when nothing is under it."""
    story = _item_story(d)
    r = _plan_rect(d)
    if story < 2 or r is None:
        return None
    best = None
    for o in items or ():
        if o is d or o.get('type') != 'room' or _item_story(o) != story - 1:
            continue
        if any(k in str(o.get('label', '')).lower() for k in _OPEN_AIR_WORDS):
            continue
        q = _plan_rect(o)
        if q is None:
            continue
        ov = _rect_overlap_area(r, q)
        if ov <= 1.0:
            continue
        if best is None or ov > best[0]:
            best = (ov, o)
    if best is None:
        return None
    o = best[1]
    return _item_z0(o, wall_h) + _item_height(o, wall_h)


def window_auto_sill(height_in, wall_h):
    """Sill of a window with no sill height of its own: head at 6'-8" (80 in) or 18 in
    over its height, under the plate, and never below 8 in."""
    wh = float(height_in or 48.0)
    head = min(float(wall_h or 96.0) - 8.0, max(wh + 18.0, 80.0))
    return max(8.0, head - wh)


def window_z_range(d, wall_h):
    """Lake house walk N4: (sill, head) of a window above its floor. A typed sill_in
    wins (head = sill + height); else the automatic sill above."""
    try:
        wh = float(d.get('height', 48))
    except (TypeError, ValueError):
        wh = 48.0
    sill = _num_or_none(d.get('sill_in'))
    if sill is not None and sill >= 0.0:
        return float(sill), float(sill) + wh
    s = window_auto_sill(wh, wall_h)
    return s, min(float(wall_h or 96.0) - 8.0, max(wh + 18.0, 80.0))


def room_below(d, items, wall_h):
    """Lake house walk carry-over 1: the room on the story below that an upper-story
    room or wall stands on (the one floor_elevation_below uses), else None."""
    z = floor_elevation_below(d, items, wall_h)
    if z is None:
        return None
    story = _item_story(d)
    r = _plan_rect(d)
    best = None
    for o in items or ():
        if o is d or o.get('type') != 'room' or _item_story(o) != story - 1:
            continue
        if any(k in str(o.get('label', '')).lower() for k in _OPEN_AIR_WORDS):
            continue
        q = _plan_rect(o)
        if q is None:
            continue
        ov = _rect_overlap_area(r, q)
        if ov > 1.0 and (best is None or ov > best[0]):
            best = (ov, o)
    return None if best is None else best[1]


def _upper_floor_elevations(items, wall_h):
    """Upper-story rooms and walls with no elev_in stand on the room below them.

    Hillside walk (Dec 16): an upper floor whose own elevation sits more than a foot
    under the top of the room below it by more than half a story (a bare 10 typed in the
    Floor box is 10 in, not 10 ft) is raised onto that room, so it can never be buried
    inside the floor below. A smaller deliberate drop (a 120 in floor over a 144 in
    garage) is kept as typed."""
    ups = [d for d in items if d.get('type') in ('room', 'wall') and _item_story(d) >= 2]
    for d in sorted(ups, key=_item_story):
        own = _num_or_none(d.get('elev_in'))
        z = floor_elevation_below(d, items, wall_h)
        if own is None:
            if z is not None and abs(z - _story_z0(_item_story(d), wall_h)) > 0.5:
                d['elev_in'] = float(z)
            continue
        if z is None:
            z = _story_z0(_item_story(d), wall_h)
        if own < float(z) - max(12.0, float(wall_h or 96.0) / 2.0):
            d['elev_in'] = float(z)
        elif own < float(z) - 0.5 and _auto_upper_elev(own, _item_story(d), wall_h):
            # Barndo walk bug 8: a 2nd floor left at the story default (8 ft, Add floor /
            # Design tab) over a taller room below (a 9 ft Great Room) stands on that
            # room's walls instead of sinking into it. A typed drop is kept as above.
            d['elev_in'] = float(z)


def _auto_upper_elev(own, story, wall_h):
    """True when an upper floor's elevation is only the story default stamped when it
    was drawn (story x 8 ft or story x the wall height), not a height the user typed."""
    n = max(1, int(story) - 1)
    return any(abs(float(own) - n * float(h)) < 0.5 for h in (96.0, float(wall_h or 96.0)))


def _auto_garage_doors(items, walls=None):
    """An overhead door on each garage room drawn with no door: 16x7 on a wall long
    enough, else 9x7, on the front (street) wall when it is outside, else the
    longest outside wall. Built as an ordinary overhead door item."""
    rooms = [(d, r) for d, r in _roofed_rooms(items) if _item_story(d) == 1]
    out = []
    for d, (x0, y0, x1, y1) in rooms:
        if not _room_is_garage(d):
            continue
        # Any door the plan already puts in the garage's walls wins: the garage
        # keeps the doors it was drawn with (no second door over them).
        has = False
        for o in items or ():
            if o.get('type') not in ('door', 'cased_opening') or _item_story(o) != 1:
                continue
            try:
                wdt = float(o.get('width_in', o.get('width', 36)))
                rot = math.radians(float(o.get('rotation', 0)))
                mx = float(o.get('x', 0)) + wdt / 2.0 * math.cos(rot)
                my = float(o.get('y', 0)) + wdt / 2.0 * math.sin(rot)
            except (TypeError, ValueError):
                continue
            if not (x0 - 12 <= mx <= x1 + 12 and y0 - 12 <= my <= y1 + 12):
                continue
            if min(abs(mx - x0), abs(mx - x1), abs(my - y0), abs(my - y1)) <= 12.0:
                has = True
                break
        if has:
            continue
        others = [r for o, r in rooms if o is not d]
        edges = [('front', (x0, y0, x1, y0)), ('rear', (x0, y1, x1, y1)),
                 ('left', (x0, y0, x0, y1)), ('right', (x1, y0, x1, y1))]

        def outside(e):
            ax, ay, bx, by = e
            for r in others:
                if ay == by:
                    if (abs(r[1] - ay) <= 1.5 or abs(r[3] - ay) <= 1.5) and \
                            min(bx, r[2]) - max(ax, r[0]) > 12.0:
                        return False
                else:
                    if (abs(r[0] - ax) <= 1.5 or abs(r[2] - ax) <= 1.5) and \
                            min(by, r[3]) - max(ay, r[1]) > 12.0:
                        return False
            return True

        ext = [(n, e) for n, e in edges if outside(e)]
        if not ext:
            continue
        front = [t for t in ext if t[0] == 'front']
        name, (ax, ay, bx, by) = front[0] if front else max(
            ext, key=lambda t: abs(t[1][2] - t[1][0]) + abs(t[1][3] - t[1][1]))
        length = abs(bx - ax) + abs(by - ay)
        if length >= 192.0 + 48.0:
            wdt = 192.0
        elif length >= 108.0 + 24.0:
            wdt = 108.0
        else:
            continue
        if ay == by:
            sx, sy, rot = (ax + bx) / 2.0 - wdt / 2.0, ay, 0.0
        else:
            sx, sy, rot = ax, (ay + by) / 2.0 - wdt / 2.0, 90.0
        out.append({'type': 'door', 'x': sx, 'y': sy, 'width': wdt, 'height': 84.0,
                    'rotation': rot, 'door_style': 'overhead', '_story': 1,
                    '_auto_garage_door': True, '_uid3d': d.get('_uid3d')})
    return out


def _posts_6x6():
    """The estimator's post size is 6x6 (Materials page 'Posts (6x6)')."""
    s = _EST_SETTINGS
    return s is not None and str(getattr(s, 'post_size', '') or '') == '6x6'


def _build_one(items, bb, wall_h, roof_pitch, include_roof, roof_style,
               eave_in, kind, n_stories, roofing, shutters, structure, pole):
    """One building: its own walls, frame, and roof, at its drawn box."""
    faces: list[dict] = []
    cx = (bb[0] + bb[2]) / 2
    cy = (bb[1] + bb[3]) / 2
    _attached_gar_ids = set()
    if (structure != 'pole' and kind in ('crawl', 'poured')
            and not _has_basement(items)):
        _gz_gar = float(_grade_z(kind))
        if _gz_gar < -8.0:
            _s1_enc = [d for d in items if d.get('type') == 'room'
                       and _item_story(d) == 1 and not _is_open_air_room(d)]
            _s1_gar = [d for d in _s1_enc if _room_is_garage(d)]
            _s1_hse = [d for d in _s1_enc if not _room_is_garage(d)]
            if _s1_gar and _s1_hse:
                _slab_z = _gz_gar + 4.0
                _gar_set = {id(d) for d in _s1_gar}
                _new_items = []
                for d in items:
                    if id(d) in _gar_set:
                        nd = dict(d)
                        nd['_garage_slab_z'] = _slab_z
                        nd['_garage_grade_z'] = _gz_gar
                        _new_items.append(nd)
                        _attached_gar_ids.add(id(nd))
                    else:
                        _new_items.append(d)
                items = _new_items
    rooms = [d for d in items if d.get('type') == 'room']
    # A drawn basement already forms the below-grade box; a grade-level
    # slab or crawl wall would sit inside it.
    # Pole barns are post-in-ground: skip the house slab/pier/crawl box so
    # the embedded posts and buried footings actually go into the grade.
    house_fdn = (structure != 'pole' and kind == 'piers'
                 and bool((pole or {}).get('house_foundation')))
    # Coastal Pier walk (#26): a house drawn with the Room tool only (enclosed
    # rooms, no Wall items) on Posts (6x6) stands on its open post grid, not on
    # the solid CMU perimeter wall, so the raised floor meets an attached 3 ft
    # deck and the posts show under the house. Joist-fill-only plans (decks)
    # keep their old drawing.
    pier_rooms_only = (house_fdn and _posts_6x6()
                       and not any(d.get('type') == 'wall' for d in items)
                       and any(d.get('type') == 'room' and not _is_open_air_room(d)
                               for d in items))
    if pier_rooms_only:
        house_fdn = False
    # cq-fix-b4b (owner 10:25, new houses on a block crawl): a house on a crawl
    # gets its CMU wall under the real outside walls (_add_house_foundation at
    # the crawl grade), not four bands round the plan box (odd-angle plans).
    if (structure != 'pole' and kind == 'crawl'
            and (bool((pole or {}).get('house_foundation')) or bool(_attached_gar_ids))
            and any(d.get('type') in ('wall', 'room') for d in items)):
        house_fdn = True
    if not _has_basement(items) and structure != 'pole':
        pier_pts = None
        if kind == 'piers':
            try:
                pier_pts = framing_layout.pier_points(items, _fl_settings(kind)) or None
                if pier_pts and house_fdn and not any(
                        d.get('type') == 'wall' for d in items):
                    # No walls (james sheindel: joist fills only) is a deck, not
                    # a house: the R507 path waits on the owner's type rule, so
                    # keep b9d4d18's drawing (no house post grid).
                    pier_pts = []
                if pier_pts and house_fdn and bb:
                    # Under a house only the posts inside its perimeter wall; a
                    # grid past the walls is a deck's (R507 path, owner rule).
                    pier_pts = [p for p in pier_pts
                                if bb[0] - 1 <= p[0] <= bb[2] + 1
                                and bb[1] - 1 <= p[1] <= bb[3] + 1]
            except Exception:
                _crash_log.note_swallowed('viewer3d.build_model.pier_points')
                pier_pts = None
        _foundation(faces, bb, kind, perimeter=house_fdn, points=pier_pts,
                    inset=(kind == 'crawl' and not house_fdn and structure != 'pole'
                           and bool((pole or {}).get('house_foundation'))))
    framed_floors = set()
    if structure != 'pole':
        if (not any(d.get('type') == 'joist_fill' for d in items)
                and kind in ('crawl', 'poured', 'piers')):
            framed_floors.add(1)
        framed_floors.update(range(2, int(n_stories) + 1))
    _floors(faces, rooms, wall_h, framed_floors)
    if not rooms and bb:
        if structure == 'pole':
            # Grade-level concrete slab, flush with the wall line, 4 in into
            # the grade so it cannot read as a floating white lip past the
            # walls (t787u finished-view review).
            minx, miny, maxx, maxy = bb
            start = len(faces)
            _prism(faces, [(minx, miny), (maxx, miny), (maxx, maxy), (minx, maxy)],
                   -4.0, 0.0, 'foundation', 1)
            _mark_part(faces, start, 'slab')
        else:
            _add(faces, [(bb[0], bb[1], 0), (bb[2], bb[1], 0),
                         (bb[2], bb[3], 0), (bb[0], bb[3], 0)], 'floor', 1)
    _lofts = [d for d in items if d.get('_loft')]
    framed = _build_walls(faces, [d for d in items if not d.get('_loft')] if _lofts else items,
                          wall_h, cx, cy, shutters or 'none')
    if _lofts:
        _loft_edges(faces, _lofts, items, wall_h)
    _clad_partition_ends_on_outside(faces)
    _clad_exposed_interior_faces(faces, items, wall_h)
    _swap_reversed_wall_skins(faces, items, wall_h)   # Walk #45 (Italianate Villa) bug 2
    if house_fdn and not _has_basement(items):
        _add_house_foundation(faces, framed, bb, _grade_z(kind))
        if _attached_gar_ids:
            _gz_s = float(_grade_z(kind))
            _gar_rects = [(float(d['x']), float(d['y']),
                           float(d['x']) + float(d['w']), float(d['y']) + float(d['h']))
                          for d in rooms if id(d) in _attached_gar_ids]
            for _w in framed:
                if _w.get('ext') or _w.get('story') != 1 or float(_w.get('z0', 0.0) or 0.0) < -1.0:
                    continue
                _mx = (_w['x1'] + _w['x2']) / 2.0
                _my = (_w['y1'] + _w['y2']) / 2.0
                if any((gx0 - 3.0 <= _mx <= gx1 + 3.0 and gy0 - 3.0 <= _my <= gy1 + 3.0
                        and (abs(_mx - gx0) <= 3.0 or abs(_mx - gx1) <= 3.0
                             or abs(_my - gy0) <= 3.0 or abs(_my - gy1) <= 3.0))
                       for gx0, gy0, gx1, gy1 in _gar_rects):
                    _hlf = float(_w.get('t') or 4.0) / 2.0
                    _st_s = len(faces)
                    _wall_strip(faces, _w, -_hlf, float(_w['seg'][0]) + _hlf,
                                -_hlf, _hlf, _gz_s, 0.0, material='foundation')
                    _mark_part(faces, _st_s, 'foundation_wall')
    access_plans = []
    # Cape Cod walk bug 12: a house with a basement keeps its front porch, stoop and
    # steps (1st-floor outside doors only; the ground stays at the same grade).
    if _RICH:
        import door_access3d as _da
        access_plans = _da.plan_door_access(sys.modules[__name__], framed, bb,
                                            _grade_z(kind), structure,
                                            patio_boxes=list(_PATIO_BOXES))
        if access_plans:
            _da.clear_landscaping(sys.modules[__name__], items, access_plans)
    if structure == 'pole':
        spec = pole or {}
        _build_pole_frame(
            faces, framed, bb, wall_h,
            float(spec.get('col_in', 96.0)),
            float(spec.get('girt_in', 36.0)),
            float(spec.get('truss_in', 48.0)),
            roof_pitch, float(spec.get('face', 5.5)), include_roof, eave_in,
            pole=spec)
        interior = [w for w in framed if not w.get('ext')]
        if interior:
            _build_studs(faces, interior, wall_h, bb, 1)
    else:
        _build_studs(faces, framed, wall_h, bb, n_stories)
        _posts_and_joists(faces, items, [r for r in rooms if r.get('_story', 1) == 1],
                          wall_h, bb)
        _build_floor_framing(faces, items, rooms, bb, wall_h, kind, n_stories)
    _fixtures(faces, items, wall_h, grade=_grade_z(kind))
    _shapes(faces, items, wall_h)
    _items_all, _dormers, _mixed = items, [], False
    # Barndo walk bugs 1 + 2: a pole barn (barndominium) builds its drawn roof pieces in
    # their roof style and its dormers the same way a house does (they were skipped).
    if include_roof:
        # Cape Cod walk bug 11: dormer pieces are built on the finished host roof below,
        # not as a flat roof patch inside it.
        _dormers = _dormer_pieces(items)
        if _dormers:
            _dids = {id(d) for d in _dormers}
            items = [d for d in items if id(d) not in _dids]
    if include_roof:
        # Pole barns default to exposed-fastener Mac-D rib (t787u). House
        # metal stays the existing 12 in rib profile. Explicit roofing= wins.
        if roofing == 'ribbed_metal' or (structure == 'pole' and roofing == 'metal'):
            detail = 'mac_d'
            if structure == 'pole':
                from metal_palette import DEFAULT_ROOF_COLOR, normalize_metal_color
                mac_rgb = normalize_metal_color(
                    (pole or {}).get('roof_color') or (pole or {}).get('pb_roof_color'),
                    DEFAULT_ROOF_COLOR)
            else:
                mac_rgb = None
        elif roofing == 'standing_seam':
            detail = 'standing_seam'
            mac_rgb = None
        elif roofing == 'metal':
            detail = 'metal'
            mac_rgb = None
        else:
            detail = 'shingles'
            mac_rgb = None
        plate_z = wall_h * n_stories
        explicit = [d for d in items if _roof_is_explicit(d)]
        piece_lay = (_piece_frame_layout_for_3d(items, kind)
                     if structure != 'pole' else None)
        # A 3D Roof pick of shed / flat / gambrel / mansard shapes each drawn roof piece
        # (it used to fall back to the gable or hip the takeoff frames).
        shape_raw = (_drawn_shape_roof_faces(items, wall_h, roof_pitch, eave_in, roof_style,
                                             n_stories)
                     if roof_style in _SHAPE_ROOF_STYLES else None)
        # Cape Cod walk bug 10: a piece with its own style (mainwindow stamps a building
        # Hip pick onto the drawn pieces) builds each drawn piece in its style (a saved
        # ridge used to force every piece to gable). roof_style='hip' alone keeps the
        # takeoff's framing of drawn pieces.
        _pcs = [d for d in items if d.get('type') == 'roof']
        if _pcs and any(str(d.get('roof_style') or '') in _ALL_PIECE_STYLES for d in _pcs):
            _mx = _mixed_style_roof_faces(items, wall_h, roof_pitch, eave_in, roof_style,
                                          n_stories)
            if any(f.get('m') == 'roof' for f in _mx):
                shape_raw, _mixed = _mx, True
        # Hillside walk (Dec 16): a rooms-only plan on more than one level (a 1-story
        # wing beside a 2-story mass, a bonus room over the garage) gets the picked
        # hip / shed / flat / gambrel / mansard on each wing at that wing's own plate,
        # the way gable already does, instead of one roof over the plan box at the
        # top plate (it floated over the 1-story part and left upper rooms open).
        wing_shape = False
        _wing_frame_pieces = None
        _wing_chord_pieces = None
        if (not shape_raw and not piece_lay and not explicit
                and roof_style in _SHAPE_ROOF_STYLES + ('hip',)):
            _wp = _wing_roof_pieces(items, wall_h, roof_pitch, eave_in) or []
            # Duplex walk bug 4 (+ A-frame follow-up): a one-level U / courtyard plan (or
            # wings with ridged bays) got one shed / flat / gambrel / mansard / A-frame over
            # the plan box: it roofed the open courtyard and left the bays with no roof of
            # their own. When 3+ wing pieces do not fill the plan box, each wing and bay
            # gets the picked roof (a plain L keeps its one roof).
            _open_box = (roof_style in _OPEN_BOX_WING_STYLES and _wings_leave_open_box(_wp))
            if (len({round(float(q.get('plate_in', 0))) for q in _wp}) > 1 or _open_box):
                # Owner roof tie-in standard: each wing runs back into the roof it meets
                # with valleys (no butt joints, no end walls poking through its slope).
                shape_raw = _tied_shape_wing_faces(_wp, wall_h, roof_pitch, eave_in,
                                                   roof_style, n_stories)
                if shape_raw and roof_style == 'aframe' and _open_box:
                    # Duplex A-frame follow-up: keep the long A-frame eaves off the courtyard
                    shape_raw = _clip_aframe_court(shape_raw, _wp)
                wing_shape = bool(shape_raw)
                if wing_shape:
                    _wing_chord_pieces = _wp
                if wing_shape and _open_box:
                    _wing_frame_pieces = _wp      # Duplex walk bug 4: framed per wing
        if shape_raw:
            piece_lay = None
            explicit = []
        _mon_split = None
        if (not shape_raw and not piece_lay and not explicit and structure != 'pole'
                and roof_style == 'gable'):
            _mon_split = _stepped_gable_split(items, wall_h, roof_pitch, eave_in)
            if not _mon_split:
                # Rooms-only plan: a roof per wing / garage / upper room (ranch walk).
                explicit = _wing_roof_pieces(items, wall_h, roof_pitch, eave_in) or []
        if shape_raw:
            raw = shape_raw
        elif piece_lay:
            raw = _piece_roof_faces(piece_lay, wall_h, roof_pitch, eave_in)
        elif explicit:
            _gable_rec = []
            raw = _elev_roof_faces(explicit, wall_h, roof_pitch, eave_in, n_stories,
                                   _gable_rec)
            if structure != 'pole' and all(d.get('_wing') for d in explicit):
                _ext_t = [w['t'] for w in framed if w.get('ext')]
                raw = _dress_wing_gables(raw, explicit,
                                         (max(_ext_t) / 2.0) if _ext_t else 0.0)
                for _wf in raw:
                    if _wf.get('part') == 'eave_soffit':
                        _wf['_wing_eave'] = True
        else:
            raw = None
            if roof_style == 'hip':
                _qa_split = (None if _hip_drawn_rects(items, roof_pitch)
                             else _stepped_hip_split(items, roof_pitch, eave_in))
                rects = (_hip_drawn_rects(items, roof_pitch) or (_qa_split[0] if _qa_split else None)
                         or _hip_room_rects(items, roof_pitch))
                if rects:
                    raw = _hip_roof_faces(rects, plate_z, eave_in, n_stories + 1)
                    if not any(f.get('m') == 'roof' for f in raw):
                        raw = None
                    elif not _hip_drawn_rects(items, roof_pitch):
                        raw = _hip_with_ridged_bays(raw, items, rects, wall_h, roof_pitch,
                                                    eave_in, plate_z, n_stories)
            if raw is None:
                if _mon_split and roof_style == 'gable':
                    _mon_ub, _mon_wings = _mon_split
                    _ext_t = [w['t'] for w in framed if w.get('ext')]
                    _mon_ht = (max(_ext_t) / 2.0) if _ext_t else 0.0
                    raw = _roof_faces(_mon_ub, plate_z, roof_pitch, 'gable',
                                      eave_in, n_stories + 1)
                    raw = _house_gable_dress(raw, _mon_ub, _mon_ht)
                    raw = list(raw) + _stepped_lower_shed_faces(
                        _mon_wings, items, wall_h, plate_z, roof_pitch,
                        eave_in, _mon_ht, 2, ub=_mon_ub)
                else:
                    raw = _roof_faces(bb, plate_z, roof_pitch, roof_style,
                                      eave_in, n_stories + 1)
                    if structure != 'pole' and roof_style == 'gable':
                        _ext_t = [w['t'] for w in framed if w.get('ext')]
                        raw = _house_gable_dress(
                            raw, bb, (max(_ext_t) / 2.0) if _ext_t else 0.0)
        _gg = (pole or {}).get('glass_gable')
        if _gg in ('front', 'both') and structure != 'pole':
            raw = _glass_gable_ends(raw, items, _gg, bb)     # A-frame walk bug 8
        if structure != 'pole':
            _ext_t2 = [float(w['t']) for w in framed if w.get('ext') and w.get('t')]
            _snap_soffits_to_walls(raw, (max(_ext_t2) / 2.0) if _ext_t2 else 0.0)
        else:
            _snap_soffits_to_walls(raw, 0.0)
        if roof_style == 'hip' and not shape_raw and not explicit and not piece_lay:
            # Queen Anne walk (#35) bug 2: the 1-story projection gets its own Hip
            # at the Story-1 plate, tied into the upper-story wall.
            try:
                _qa_sp2 = (None if _hip_drawn_rects(items, roof_pitch)
                           else _stepped_hip_split(items, roof_pitch, eave_in))
                if _qa_sp2:
                    _qa_low = _stepped_lower_hip_faces(_qa_sp2, wall_h, roof_pitch, eave_in)
                    for f in _qa_low:
                        f['detail'] = detail
                        if mac_rgb and f.get('m') in ('roof', 'ridge') and not f.get('rgb'):
                            f['rgb'] = mac_rgb
                    raw = list(raw) + _qa_low
            except Exception:
                _crash_log.note_swallowed('viewer3d._stepped_lower_hip_faces')
        for f in raw:
            f['detail'] = detail
            if mac_rgb and f.get('m') in ('roof', 'ridge') and not f.get('rgb'):
                f['rgb'] = mac_rgb
            faces.append(f)
        # Gable sticks run straight across. They would cut through a hip valley
        # and through a second roof that carries its own plate, so every other
        # roof (hip, shed, flat, gambrel, mansard, drawn roofs, L / T valleys)
        # is framed from its own planes.
        style = roof_style if roof_style in ROOF_STYLES else 'gable'
        if structure != 'pole':
            _ext_sec_pcs = [
                d for d in items
                if d.get('type') == 'roof' and (
                    str(d.get('roof_style') or '') in _EXTRA_PIECE_STYLES
                    or (str(d.get('roof_style') or '') == 'shed' and 'slope_dir' in d)
                )
            ]
            if _ext_sec_pcs:
                from roof_sections import build_section_framing
                build_section_framing(faces, _ext_sec_pcs, wall_h, roof_pitch, eave_in)
            if piece_lay:
                n0 = len(faces)
                _build_piece_stick_frame(faces, piece_lay)
                for _ln in (_piece_ceiling_lines_for_3d(items, kind) or ()):
                    _draw_ceiling_joists(faces, [_ln],
                                         _roof_piece_plate_z(_ln['rf'], wall_h, items, n_stories))
                for f in faces[n0:]:
                    f['nofit'] = True
            elif _mon_split and style == 'gable' and not explicit and not _mixed:
                _mon_ub, _mon_wings = _mon_split
                _mon_rects = [(_mon_ub[0], _mon_ub[1], _mon_ub[2], _mon_ub[3], float(plate_z))] + [
                    (r[0], r[1], r[2], r[3], float(wall_h)) for r, _s in _mon_wings
                ]
                _build_plane_frame(faces, raw, bb, plate_z, _mon_rects,
                                   pitch=roof_pitch, eave_in=eave_in,
                                   roof_style='gable', rafters=True, chords=True)
            elif style == 'gable' and not explicit and not _mixed:
                _build_roof_frame(faces, bb, plate_z, roof_pitch, eave_in,
                                  roof_framing=_ROOF_FRAMING,
                                  ceiling=_ceiling_lines_for_3d(items, kind),
                                  eave_len=_takeoff_eave_in(items, kind))
            else:
                rects = None
                if style == 'hip' and not explicit and not wing_shape and not _mixed:
                    _qa_split_f = (None if _hip_drawn_rects(items, roof_pitch)
                                   else _stepped_hip_split(items, roof_pitch, eave_in))
                    rects = ([r[:4] for r in _hip_drawn_rects(items, roof_pitch)]
                             or ([tuple(r[:4]) for r in _qa_split_f[0]] if _qa_split_f else None)
                             or [r[:4] for r in _hip_room_rects(items, roof_pitch)] or None)
                n0 = len(faces)
                # Stick hips the takeoff frames (house / garage masses): the same
                # commons, kings, hips and jacks (CQ-21 B4b); other roofs keep the
                # plane frame.
                hip_groups = None
                if style == 'hip' and not explicit and not wing_shape and not _mixed:
                    hip_groups = _hip_groups_for_3d(
                        items, _hip_drawn_rects(items, roof_pitch)
                        or (_qa_split_f[0] if _qa_split_f else None)
                        or _hip_room_rects(items, roof_pitch), kind)
                # Roofs framed per drawn piece: the takeoff's ceiling joists,
                # room to room (wall to wall) under each clipped piece at that
                # piece's plate, not chords across the plan box (owner 3:14 PM:
                # kyle2's joists floated outside the building).
                piece_cj = (_piece_ceiling_lines_for_3d(items, kind)
                            if explicit and not hip_groups else None)
                if _wing_frame_pieces:
                    # Duplex walk bug 4: each wing / bay roof framed under its own planes
                    # (one frame over the plan box poked through where wing roofs meet)
                    for _q in _wing_frame_pieces:
                        _qx, _qy = float(_q.get('x', 0)), float(_q.get('y', 0))
                        _qw, _qh = float(_q.get('w', 0)), float(_q.get('h', 0))
                        _qb = (_qx, _qy, _qx + _qw, _qy + _qh)
                        _qplate = float(_q.get('plate_in') or plate_z)
                        _qarea = max(1.0, _qw * _qh)
                        _cov_hi = sum(
                            _rect_overlap_area(
                                _qb,
                                (float(_o.get('x', 0)), float(_o.get('y', 0)),
                                 float(_o.get('x', 0)) + float(_o.get('w', 0)),
                                 float(_o.get('y', 0)) + float(_o.get('h', 0))),
                            )
                            for _o in _wing_frame_pieces
                            if float(_o.get('plate_in') or plate_z) > _qplate + 12.0
                        )
                        if _cov_hi >= 0.95 * _qarea:
                            continue
                        _qraw = _drawn_shape_roof_faces(items, wall_h, roof_pitch, eave_in,
                                                        roof_style, n_stories, pieces=[_q])
                        if roof_style == 'aframe':
                            _qraw = _clip_aframe_court(_qraw, _wing_frame_pieces)
                        # Mid-Century Shed walk bug 1: each wing is framed from its own
                        # uncut shed planes, but the displayed tied roof cuts the wing
                        # back where it runs into the roof it meets. Clip the wing's
                        # framing planes to that wing's displayed roof piece so rafters
                        # stop at the displayed roof edge instead of running on under
                        # the neighbouring roof.
                        _qraw = _clip_wing_frame_to_shown(_qraw, _qb, raw)
                        _build_plane_frame(faces, _qraw, _qb,
                                           float(_q.get('plate_in') or plate_z), None,
                                           pitch=roof_pitch, eave_in=eave_in,
                                           roof_style=style, rafters=True, chords=True)
                else:
                    _pf_rects = rects
                    if _pf_rects is None:
                        _wsrc = (explicit if (explicit and all(d.get('_wing') for d in explicit))
                                 else _wing_chord_pieces)
                        if _wsrc and len({round(float(q.get('plate_in') or plate_z)) for q in _wsrc}) > 1:
                            _pf_rects = [
                                (float(q.get('x', 0)), float(q.get('y', 0)),
                                 float(q.get('x', 0)) + float(q.get('w', 0)),
                                 float(q.get('y', 0)) + float(q.get('h', 0)),
                                 float(q.get('plate_in') or plate_z))
                                for q in _wsrc
                            ]
                        elif _mixed:
                            # Batch 48: clip manual-section ceiling chords to each drawn
                            # roof section's own footprint instead of spanning the whole
                            # plan bounding box into open air (Preset #48 north wall).
                            _mrects = []
                            for _mq in (items or ()):
                                if _mq.get('type') != 'roof':
                                    continue
                                if str(_mq.get('roof_style') or '').strip().lower() == 'valley_triangle':
                                    continue
                                try:
                                    _mx, _my = float(_mq.get('x', 0)), float(_mq.get('y', 0))
                                    _mw, _mh = float(_mq.get('w', 0)), float(_mq.get('h', 0))
                                except (TypeError, ValueError):
                                    continue
                                if _mw >= 24.0 and _mh >= 24.0:
                                    _mpz = _num_or_none(_mq.get('plate_in'))
                                    if _mpz is None:
                                        _mst = _item_story(_mq)
                                        _mpz = 0.0 if _mst == 0 else max(1, _mst) * float(wall_h)
                                    _mrects.append((_mx, _my, _mx + _mw, _my + _mh, float(_mpz)))
                            if _mrects:
                                _pf_rects = _mrects
                    _build_plane_frame(faces, raw, bb, plate_z, _pf_rects,
                                       pitch=roof_pitch, eave_in=eave_in,
                                       roof_style=style, rafters=not hip_groups,
                                       chords=piece_cj is None)
                for _ln in piece_cj or ():
                    _draw_ceiling_joists(faces, [_ln],
                                         _roof_piece_plate_z(_ln['rf'], wall_h, items, n_stories))
                if explicit and _gable_rec:
                    _explicit_gable_studs(faces, _gable_rec)
                if hip_groups:
                    _build_hip_stick_frame(faces, hip_groups, plate_z, roof_pitch,
                                           eave_in, kind)
                    _draw_ceiling_joists(faces, _ceiling_lines_for_3d(items, kind), plate_z)
                # The rafters only show at the framing stage; keep them out of the
                # camera fit and the size label so every other view stays as before.
                for f in faces[n0:]:
                    f['nofit'] = True
    if structure != 'pole' and _RICH:
        # Before the tuck, so trim tops drop under the roof slopes like the siding.
        _add_house_siding_trim(faces, framed, bb)
    _tuck_shell_under_roof(faces)
    _clip_attic_rooms(faces, items)          # Tudor walk bug 1: rooms in the attic
    if _dormers:
        items = _items_all
        _host = _RoofSurface(faces)
        for _d in _dormers:
            try:
                _dfaces = _dormer_faces(_d, _host, wall_h, roof_pitch, items, n_stories)
                for _df in _dfaces:
                    if _df.get('m') in ('roof', 'ridge'):
                        _df['detail'] = detail
                        if mac_rgb and not _df.get('rgb'):
                            _df['rgb'] = mac_rgb
                faces.extend(_dfaces)
            except Exception:
                _crash_log.note_swallowed('viewer3d._build_one.dormer')
    items = _items_all
    # Barndo walk bug 5: a stone (or other) wainscot picked for the building shows on a
    # pole barn / barndominium too (the metal pole wainscot keeps its own path).
    wain_cfg = _building_wainscot_cfg(pole)
    if wain_cfg is not None and _RICH and structure != 'pole':
        _add_building_wainscot(faces, framed, bb, wain_cfg, shutters or 'none')
    if access_plans:
        for _plan in access_plans:
            _da.build_access(sys.modules[__name__], faces, _plan, roofing)
    if structure == 'pole':
        _apply_pole_finishes(faces, roofing, pole)
        if (wain_cfg is not None and _RICH
                and ((pole or {}).get('wainscot_cfg') or {}).get('pole_ok')):
            # After the pole finishes, which would re-skin it as the metal wall. Only the
            # Building Stone accent asks for it on a pole barn (pole_ok); the house
            # wainscot setting alone still leaves the pole barn's own metal wainscot.
            _add_building_wainscot(faces, framed, bb, wain_cfg, shutters or 'none')
        spec = pole or {}
        face = float(spec.get('face', 5.5) or 5.5)
        from metal_palette import (
            DEFAULT_ROOF_COLOR, DEFAULT_TRIM_COLOR, normalize_metal_color,
        )
        trim_c = normalize_metal_color(
            spec.get('trim_color') or spec.get('pb_trim_color'), DEFAULT_TRIM_COLOR)
        roof_c = normalize_metal_color(
            spec.get('roof_color') or spec.get('pb_roof_color'), DEFAULT_ROOF_COLOR)
        _add_pole_corner_trim(faces, bb, wall_h * n_stories, face, trim_c)
        _styled = bool(include_roof and (shape_raw or _mixed or _dormers))
        if include_roof and roofing == 'metal' and not _styled:
            # Replace the thin 5 in flush cap with a proud Mac-D ridge cap. A styled roof
            # (barndo walk bug 1: hip, shed, flat ...) keeps its own ridge pieces.
            faces[:] = [f for f in faces if f.get('m') != 'ridge']
            _add_metal_ridge_cap(faces, bb, wall_h * n_stories, roof_pitch,
                                 eave_in, roof_c)
        wall_clad = str(spec.get('wall_cladding') or spec.get('pb_wall_cladding')
                        or 'metal').lower().replace('&', ' ').replace('_', ' ')
        metal_walls = not any(tok in wall_clad for tok in
                              ('board', 'batten', 'smart', 'vinyl', 'siding',
                               'shingle', 'lp ', 'wood'))
        if metal_walls and framed:
            _add_pole_j_mold(faces, framed, bb, trim_c)
            _add_pole_rat_guard(faces, framed, bb, trim_c)
            if spec.get('wainscot') or spec.get('pb_wainscot'):
                raw_h = spec.get('wainscot_height_in')
                if raw_h is None:
                    try:
                        raw_h = float(spec.get('wainscot_height_ft')
                                      or spec.get('pb_wainscot_height_ft')
                                      or 3.0) * 12.0
                    except (TypeError, ValueError):
                        raw_h = 36.0
                _add_pole_wainscot_trim(
                    faces, framed, bb,
                    _clamp_wainscot_height_in(raw_h, wall_h * n_stories),
                    trim_c)
    _drop_buried_lower_roof(faces)           # Victorian walk bug 2
    try:
        _clip_stepped_lower_roof(faces, _items_all, wall_h, roof_pitch, eave_in,
                                 roof_style)   # Brick Saltbox walk (#27) bug 2
    except Exception:
        _crash_log.note_swallowed('viewer3d._clip_stepped_lower_roof')
    return faces


def build_model(item_dicts: list[dict], wall_height_in: float = 96.0,
                roof_pitch: int = 6, include_roof: bool = True,
                roof_style: str = 'gable', ground: bool = True,
                eave_in: float = 16.0, foundation: str = 'slab',
                stories: int = 1, roofing: str | None = None,
                shutters: str | None = None, deck: str = 'none',
                deck_depth_in: float = DEFAULT_DECK_DEPTH_IN,
                structure: str = 'stick', pole: dict | None = None,
                rich: bool = False, roof_framing: str | None = None,
                floor_system: str | None = None, plate_count=None,
                est_settings=None, walkout: str | None = 'auto') -> list[dict]:
    """Build shaded faces from serialised scene items.

    ``rich`` is for the Quick 3D view: faces also carry the runtime item id
    (``_uid3d`` on the item dict), per-wall finish tags, and real window and
    door units per door style. The Classic 3D list is unchanged when False.

    Each separate footprint keeps its own walls and roof, so a house, a
    garage, and a deck sit where they were drawn. A room named deck, or a
    joist bay outside the rooms, is drawn as a deck instead of a second roof.
    ``stories`` 2 stacks a drawn second floor (items tagged ``_upper_ref``)
    or, when the plan is only one level, repeats the shell one storey up.
    ``shutters`` is none, louver, panel, or board. Leaves sit beside each
    window when that side of the wall has room. ``None`` (the default)
    means louver on a house and none on a pole barn; pass an explicit
    style to override. Old files with no shutter setting follow that
    default.
    ``roofing`` None picks metal (Mac-D rib) for a pole structure and
    shingles otherwise. An explicit 'metal' or 'shingles' value is honored
    and is never overridden by the structure-type default.
    ``deck`` is none, front, rear, left, or right. ``deck_depth_in`` is how
    far that side projects from the wall. A side that already has a drawn
    deck is left as drawn.
    ``structure`` ``pole`` draws posts, girts, and trusses instead of studs.
    ``roof_framing`` is the estimator's stick / truss setting (or a .acad
    dict to read it from). Missing or None is stick, as the estimator reads
    it; it picks the gable-end detail in the Framing view.
    ``est_settings`` is the estimator's EstimatorSettings (MainWindow._build_est_settings).
    The framing (joists, rim, blocking, girders, deck framing, cover posts, crawl height,
    rafter / truss / stud spacing) reads its counts and sizes through framing_layout,
    the takeoff's own functions. None reads the estimator defaults.
    """
    global _RICH, _STAMP, _ROOF_FRAMING, _FLOOR_SYSTEM, _POLE_SLIM_OPENINGS, _PLATE_COUNT
    global _EST_SETTINGS
    prev = (_RICH, _STAMP, _ROOF_FRAMING, _FLOOR_SYSTEM, _POLE_SLIM_OPENINGS, _PLATE_COUNT,
            _EST_SETTINGS)
    _RICH, _STAMP = bool(rich), None
    _EST_SETTINGS = est_settings
    _FRAMING_TALLY.clear()
    _PIECE_FRAMING_TALLY.clear()
    _CRAWL_CANT_COUNTS.clear()
    _RAISED_EAVE_WALLS.clear()
    wall_clad = str((pole or {}).get('wall_cladding')
                    or (pole or {}).get('pb_wall_cladding')
                    or 'metal').lower().replace('&', ' ').replace('_', ' ')
    _POLE_SLIM_OPENINGS = (
        structure == 'pole'
        and not any(tok in wall_clad for tok in
                    ('board', 'batten', 'smart', 'vinyl', 'siding',
                     'shingle', 'lp ', 'wood')))
    if isinstance(roof_framing, dict):
        _ROOF_FRAMING = _roof_hw.roof_framing_from_acad(roof_framing)
        if floor_system is None:
            floor_system = roof_framing
    else:
        _ROOF_FRAMING = _roof_hw.normalize_roof_framing(roof_framing)
    _FLOOR_SYSTEM = _normalize_floor_system(floor_system)
    if plate_count is None and isinstance(roof_framing, dict):
        _est = roof_framing.get('estimator') if isinstance(roof_framing.get('estimator'), dict) else roof_framing
        plate_count = (_est or {}).get('plate_count')
    try:
        _PLATE_COUNT = 1 if int(plate_count) == 1 else 2
    except (TypeError, ValueError):
        _PLATE_COUNT = 2
    if structure == 'pole':
        _PLATE_COUNT = 2
    if roofing is None:
        roofing = 'metal' if structure == 'pole' else 'shingles'
    if shutters is None:
        shutters = 'none' if structure == 'pole' else 'louver'
    item_dicts = _with_typed_sections(item_dicts, est_settings)
    try:
        return _build_model_body(
            item_dicts, wall_height_in, roof_pitch, include_roof, roof_style,
            ground, eave_in, foundation, stories, roofing, shutters, deck,
            deck_depth_in, structure, pole, walkout)
    finally:
        (_RICH, _STAMP, _ROOF_FRAMING, _FLOOR_SYSTEM, _POLE_SLIM_OPENINGS, _PLATE_COUNT,
         _EST_SETTINGS) = prev


def _with_typed_sections(item_dicts, est_settings):
    """A file with walls and no rooms (kyles) plus the sections typed in
    Sections (Rear Deck, Porch): the takeoff's own rooms for it, the wall box
    as the house and the open sections attached to it, so the 3D deck is the
    takeoff's deck (GC-check-INTEG follow-up to 0e4b883). The house box goes
    in with them, so the roof and framing paths see the same rooms the takeoff
    does. Anything else is returned unchanged."""
    if est_settings is None or not item_dicts:
        return item_dicts
    items = [d for d in item_dicts if isinstance(d, dict)]
    if any(d.get('type') == 'room' for d in items):
        return item_dicts
    walls = [d for d in items if d.get('type') == 'wall']
    if not walls:
        return item_dicts
    from estimator import MaterialEstimator
    est = MaterialEstimator()
    sections = list(getattr(est_settings, 'building_sections', None) or []) or [
        {'label': 'Main',
         'width_ft': getattr(est_settings, 'building_width_ft', 28) or 28,
         'length_ft': getattr(est_settings, 'building_length_ft', 40) or 40}]
    classify = str(getattr(est_settings, 'building_type', 'building')) == 'building'
    rooms = est._rooms_from_walls_and_sections(
        walls, sections, classify, est._stories_count(est_settings))
    if not any(r.get('_typed_section') for r in rooms):
        return item_dicts
    return list(item_dicts) + [
        {'type': 'room', 'x': r['x'], 'y': r['y'], 'w': r['w'], 'h': r['h'],
         'label': r['label']} for r in rooms]


def _build_model_body(item_dicts, wall_height_in, roof_pitch, include_roof,
                      roof_style, ground, eave_in, foundation, stories, roofing,
                      shutters, deck, deck_depth_in, structure, pole, walkout='auto'):
    items, _n_stories = _prepare([dict(d) for d in item_dicts], int(stories))
    wall_h = max(72.0, float(wall_height_in))
    _upper_floor_elevations(items, wall_h)
    _mark_lofts(items, roof_style, roof_pitch)
    for _ad in _mark_attic_rooms(items, roof_style, roof_pitch, wall_h):
        _ad['_attic_z0'] = _item_z0(_ad, wall_h)     # Tudor walk bug 1
    _mark_porch_side_doors(items)                  # Victorian walk bug 3
    global _OPEN_AIR_RECTS
    _OPEN_AIR_RECTS = []
    for _od in items:
        if _od.get('type') == 'room' and _is_open_air_room(_od):
            try:
                _OPEN_AIR_RECTS.append((_od, float(_od['x']), float(_od['y']),
                                        float(_od['w']), float(_od['h'])))
            except (KeyError, TypeError, ValueError):
                pass
    groups = _plan_groups(items)
    if not groups:
        bb = _bbox_of(items)
        if not bb:
            return []
        groups = [{'kind': 'building', 'items': items, 'bb': bb}]
    kind = foundation if foundation in ('slab', 'crawl', 'poured', 'piers', 'grade', 'basement') else 'slab'
    buildings = [g for g in groups if g['kind'] == 'building']
    primary = None
    if buildings:
        primary = max(
            buildings,
            key=lambda g: (g['bb'][2] - g['bb'][0]) * (g['bb'][3] - g['bb'][1]))
    drawn_sides = set()
    if primary:
        for g in groups:
            if g['kind'] != 'deck':
                continue
            side, _depth = _side_and_depth(primary['bb'], g['bb'])
            if side:
                drawn_sides.add(side)
    synthetic = None
    if primary and deck not in drawn_sides:
        synthetic = _deck_bounds(primary['bb'], deck, deck_depth_in, kind)
    ground_bb = None
    for g in groups:
        ground_bb = g['bb'] if ground_bb is None else _union_box(ground_bb, g['bb'])
    if synthetic and ground_bb:
        ground_bb = _union_box(ground_bb, synthetic)
    faces: list[dict] = []
    _wo = walkout_plan(items, walkout, kind, wall_h) if kind == 'basement' else None
    _terrain_z_at = (lambda x, y, _w=_wo, _bb=ground_bb: walkout_terrain_z(_w, _bb, x, y)) if (_wo and ground_bb) else None
    if ground and ground_bb:
        _ground(faces, ground_bb, kind, _wo)
        # H-plan walk bug 1: the ground carries the plan's street side (the front entry's
        # side, the one View > Front shows) so the yard dressing does not guess it again.
        _fd = front_direction(items)
        if _fd is not None:
            for _gf in faces:
                if _gf.get('m') == 'ground':
                    _gf['front_dir'] = _fd
    _dcov = (pole or {}).get('deck_cover') if structure != 'pole' else None
    _wrap_covers: dict = {}      # Walk #33 bug 2b: cover face ranges per deck
    _wrap_seams_all: list = []
    _dsurf = (pole or {}).get('deck_surface') if structure != 'pole' else None
    for g in groups:
        if g['kind'] == 'patio':
            import takeoff_rules as _dd
            for _pr in g['items']:
                if _pr.get('type') == 'room':
                    _add_kind_deck(faces, g, kind, [], _dd.design_deck(_pr), terrain_z=_terrain_z_at)
            _patio_rfs = [d for d in g['items'] if d.get('type') == 'roof']
            if _patio_rfs and include_roof:
                _add_deck_roof_sections(
                    faces, _patio_rfs, items, wall_h, roof_pitch, eave_in,
                    roof_style, _n_stories, roofing, pole, _grade_z(kind), _grade_z(kind),
                    house_bb=(primary or {}).get('bb'), is_porch=False, structure=structure)
            continue
        if g['kind'] == 'deck':
            import takeoff_rules as _dd
            _kr = [d for d in g['items'] if d.get('type') == 'room'
                   and _dd.stored_kind(d) in ('Deck', 'Porch')]
            if _kr:
                # Walkout ranch walk bug 2: doors too, so a deck railing gets a gap at a door.
                _house = [d for d in items if d.get('type') in ('room', 'wall', 'door') and d not in g['items']]
                _fx = [d for d in items if d.get('type') == 'fixture']
                _has_roof = any(d.get('type') == 'roof' for d in g['items'])
                _lays = []
                for _dr in _kr:
                    _lay = _dd.design_deck(_dr, _house, _EST_SETTINGS, _fx)
                    _lay = _slab_threshold_deck(_lay, _dr, kind, _house)
                    _lay = _upper_story_deck(_lay, _dr, kind, wall_h)
                    if (_lay and _dd.stored_kind(_dr) == 'Porch'
                            and (_room_cover(_dr, _dcov) is not None or _has_roof)):
                        _lay = dict(_lay)
                        _lay['covered_porch'] = True
                        _lay['front_dir'] = front_direction(items)
                    _lays.append((_dr, _lay))
                # Walk #33 bug 2: seams shared with adjoining decks at the same level.
                _all_kd = []
                for _g2 in groups:
                    if _g2['kind'] != 'deck':
                        continue
                    for _d2 in _g2['items']:
                        if _d2.get('type') == 'room' and _dd.stored_kind(_d2) in ('Deck', 'Porch'):
                            _h2 = [d for d in items if d.get('type') in ('room', 'wall', 'door')
                                   and d not in _g2['items']]
                            _l2 = _dd.design_deck(_d2, _h2, _EST_SETTINGS,
                                                  [d for d in items if d.get('type') == 'fixture'])
                            _l2 = _slab_threshold_deck(_l2, _d2, kind, _h2)
                            _l2 = _upper_story_deck(_l2, _d2, kind, wall_h)
                            if (_l2 and _dd.stored_kind(_d2) == 'Porch'
                                    and (_room_cover(_d2, _dcov) is not None
                                         or any(d.get('type') == 'roof' for d in _g2['items']))):
                                _l2 = dict(_l2)
                                _l2['covered_porch'] = True
                                _l2['front_dir'] = front_direction(items)
                            _all_kd.append((_d2, _l2))
                _shared_all, _seams = _wrap_shared_seams(_all_kd)
                for _sm in _seams:
                    if not any(_sm['a'] is q['a'] and _sm['b'] is q['b'] for q in _wrap_seams_all):
                        _wrap_seams_all.append(_sm)
                for _dr, _lay in _lays:
                    _sh = _wrap_edge_gaps(_shared_all, _dr, _lay['bb']) if _lay else {}
                    _add_kind_deck(faces, g, kind, _house, _lay, terrain_z=_terrain_z_at,
                                   shared_edges=_sh)
                    # Deck cover (awning / pergola) on a Deck-tool deck against the house:
                    # it was only drawn for old label decks, so a checked awning never showed.
                    # H-plan walk bug 4: a deck / porch with its own cover uses it.
                    _cv = _room_cover(_dr, _dcov)
                    if _cv and primary and _lay and not _lay.get('patio') and not _has_roof:
                        _frk = _drawn_deck_frame(primary['bb'], _lay['bb'])
                        if _frk:
                            if _deck_outer_enclosed(_frk, _house):
                                _frk['enclosed_outer'] = True
                            else:
                                # Batch 47: when a same-story enclosed wing projects alongside
                                # a porch end, keep cover posts/beam span intact, stop beam
                                # overhang at the wing wall, and trim the awning roof board
                                # clear of a 1-story wing's overhanging eave.
                                _sx_c = _frk['side_x']
                                _h_c, _o_c = _frk['house'], _frk['outward']
                                _a0_c = min(_frk['along0'], _frk['along1'])
                                _a1_c = max(_frk['along0'], _frk['along1'])
                                _up_rects = [_plan_rect(_ur) for _ur in _house
                                             if _ur.get('type') == 'room' and not _is_open_air_room(_ur)
                                             and _item_story(_ur) >= 2]
                                _up_rects = [r for r in _up_rects if r is not None]
                                _ev_trim = max(0.0, float(eave_in))
                                for _hr in _house:
                                    if _hr.get('type') != 'room' or _is_open_air_room(_hr) or _item_story(_hr) != 1:
                                        continue
                                    _hbb = _plan_rect(_hr)
                                    if not _hbb:
                                        continue
                                    _ws0, _ws1 = (_hbb[0], _hbb[2]) if _sx_c else (_hbb[1], _hbb[3])
                                    _wa0, _wa1 = (_hbb[1], _hbb[3]) if _sx_c else (_hbb[0], _hbb[2])
                                    _proj = (_ws1 - _h_c) if _o_c > 0 else (_h_c - _ws0)
                                    if _proj < 12.0:
                                        continue
                                    # Check if this wing has a 2nd story or taller custom wall
                                    _tall = (
                                        float(_hr.get('wall_height_in') or wall_h) > float(wall_h) + 6.0
                                        or str(_hr.get('kind') or '').strip().lower() == 'garage'
                                        or str(_hr.get('label') or '').strip().lower() == 'garage'
                                    )
                                    if not _tall:
                                        for _ur in _up_rects:
                                            if (min(_hbb[2], _ur[2]) - max(_hbb[0], _ur[0]) > 6.0
                                                    and min(_hbb[3], _ur[3]) - max(_hbb[1], _ur[1]) > 6.0):
                                                _tall = True
                                                break
                                    if abs(_wa1 - _a0_c) <= 2.5:
                                        _frk['no_overhang_lo'] = True
                                        if not _tall and (_a1_c - _a0_c - _ev_trim) >= 36.0:
                                            _frk['roof_trim_lo'] = _ev_trim
                                    if abs(_wa0 - _a1_c) <= 2.5:
                                        _frk['no_overhang_hi'] = True
                                        if not _tall and (_a1_c - _a0_c - _ev_trim) >= 36.0:
                                            _frk['roof_trim_hi'] = _ev_trim
                            _wrap_cover_slot(_wrap_covers, _dr, len(faces))
                            _sg = None
                            _st = _lay.get('stairs') or {}
                            if _st.get('risers', 0) >= 1 and _st.get('treads', 0) >= 1:
                                _os = (('x1' if _frk['outward'] > 0 else 'x0') if _frk['side_x']
                                       else ('y1' if _frk['outward'] > 0 else 'y0'))
                                if _deck_stair_side(_lay, _house) == _os:
                                    _Lcov = abs(_frk['along1'] - _frk['along0'])
                                    _sw = float(_st.get('width_in') or 36.0)
                                    _sg = (_Lcov / 2.0 - _sw / 2.0, _Lcov / 2.0 + _sw / 2.0)
                            _add_deck_cover(faces, _frk, _cv, wall_h, _grade_z(kind),
                                            deck_h_in=float(_lay['height_in']), stair_gap=_sg)
                            _wrap_cover_done(_wrap_covers, _dr, faces, _frk, _cv)
                # Batch 48: render manual roof sections placed over a Deck or Porch
                # in both 3D Furnished and 3D Framing (preserving legacy Porch roof items).
                _deck_rfs = [d for d in g['items'] if d.get('type') == 'roof']
                if _deck_rfs and include_roof:
                    _d_top = _grade_z(kind) + float(_kr[0].get('deck_height_in') or 36.0)
                    _add_deck_roof_sections(
                        faces, _deck_rfs, items, wall_h, roof_pitch, eave_in,
                        roof_style, _n_stories, roofing, pole, _d_top, _grade_z(kind),
                        house_bb=(primary or {}).get('bb'),
                        is_porch=(_dd.stored_kind(_kr[0]) == 'Porch'),
                        structure=structure)
                continue
            _fr = _drawn_deck_frame(primary['bb'], g['bb']) if primary else None
            _hr = [d for d in (primary or {}).get('items', ())
                   if d.get('type') == 'room' and _item_story(d) == 1]
            _pw = [d for d in (primary or {}).get('items', ()) if d.get('type') == 'wall']
            if _pw and not any(
                    not any(k in str(d.get('label', '')).lower()
                            for k in ('porch', 'deck', 'patio', 'balcony'))
                    for d in _hr):
                # Walls and no house room (kyles): the wall box is the house,
                # the same box the takeoff gives its deck to attach to.
                _wb = _bbox_of(_pw)
                if _wb:
                    _hr = list(_hr) + [{
                        'type': 'room', 'x': _wb[0], 'y': _wb[1],
                        'w': _wb[2] - _wb[0], 'h': _wb[3] - _wb[1]}]
            if _EST_SETTINGS is not None and not framing_layout._est().deck_has_band(
                    _EST_SETTINGS):
                _hr = []            # slab: no floor band to bolt a ledger to
            _sp = next((d.get('spacing') for d in g['items']
                        if d.get('type') == 'joist_fill' and d.get('spacing')), None)
            # The deck's drawn posts, as the takeoff assigns them (_post_at_room, CQ r9).
            _fl = framing_layout
            _gb = g['bb']
            _room = next((d for d in g['items'] if d.get('type') == 'room'), None) or {
                'x': _gb[0], 'y': _gb[1], 'w': _gb[2] - _gb[0], 'h': _gb[3] - _gb[1]}
            _dp = [d for d in items if d.get('type') == 'post'
                   and _fl._est()._post_at_room(d, _room)]
            _add_drawn_deck(faces, g['bb'], kind, surface=_dsurf, frame=_fr,
                            house_rooms=_hr, spacing=_sp, drawn_posts=_dp)
            _leg_rfs = [d for d in g['items'] if d.get('type') == 'roof']
            _cv = _room_cover(_room, _dcov)
            if _fr and _cv and not _leg_rfs:
                _add_deck_cover(faces, _fr, _cv, wall_h, _grade_z(kind))
            if _leg_rfs and include_roof:
                _add_deck_roof_sections(
                    faces, _leg_rfs, items, wall_h, roof_pitch, eave_in,
                    roof_style, _n_stories, roofing, pole, 0.0, _grade_z(kind),
                    house_bb=(primary or {}).get('bb'), is_porch=False, structure=structure)
            continue
        # A-frame walk bug 5: a loft tucked inside the roof is not a story of its own
        # (the roof stands on the floor below's plate, over it).
        levels = max((_item_story(d) for d in g['items']
                      if not d.get('_loft') and not d.get('_attic')), default=1)
        levels = max(1, levels)
        faces.extend(_build_one(
            g['items'], g['bb'], _group_wall_h(g['items'], wall_h), roof_pitch,
            include_roof, roof_style,
            eave_in, kind, levels, roofing, shutters, structure, pole))
    if _wrap_seams_all and _wrap_covers:
        _wrap_miter_covers(faces, _wrap_seams_all, _wrap_covers)
    if primary and synthetic:
        _add_deck(faces, primary['bb'], deck, deck_depth_in, kind)
    if (pole or {}).get('lower_stone'):
        if not _lower_level_stone(faces):
            # Split-foyer walk bug 2: with no exposed basement walls (slab /
            # crawl) "Lower-level stone" showed nothing; dress the lower band
            # of the ground-floor outside walls instead.
            _lower_level_stone_band(faces)
    return _finish_trees(faces, items, wall_h)


def _deck_shed_tie_plate(rb, rf, pz, house_bb, roof_pitch, plate_z, deck_top_z):
    """Batch 52: low-edge plate for a manual deck Shed whose high side abuts the main
    building, so the high edge meets the main plate line. None = leave pz unchanged."""
    try:
        x0, y0, x1, y1 = (float(v) for v in rb)
        hx0, hy0, hx1, hy1 = (float(v) for v in house_bb)
    except (TypeError, ValueError):
        return None
    sd = int(rf.get('slope_dir', 0) or 0) % 4
    tol = 3.0
    if sd == 0:      # high at miny (north)
        abuts = abs(y0 - hy1) <= tol and min(x1, hx1) - max(x0, hx0) >= 6.0
        run = y1 - y0
    elif sd == 2:    # high at maxy (south)
        abuts = abs(y1 - hy0) <= tol and min(x1, hx1) - max(x0, hx0) >= 6.0
        run = y1 - y0
    elif sd == 1:    # high at maxx (east)
        abuts = abs(x1 - hx0) <= tol and min(y1, hy1) - max(y0, hy0) >= 6.0
        run = x1 - x0
    else:            # 3: high at minx (west)
        abuts = abs(x0 - hx1) <= tol and min(y1, hy1) - max(y0, hy0) >= 6.0
        run = x1 - x0
    if not abuts or run <= 1.0:
        return None
    pitch = _num_or_none(rf.get('pitch', rf.get('roof_pitch')))
    if pitch is None or pitch < 0.01:
        pitch = float(roof_pitch or 4.0)
    rise = run * float(pitch) / 12.0
    if pz + rise <= plate_z + 0.5:
        return None                      # already ties in at or under the main plate
    new_pz = plate_z - rise
    # Sensible minimum clearance: keep the outer eave plate at least 3 ft above the
    # deck surface; never raise the section above its current plate.
    new_pz = max(new_pz, float(deck_top_z) + 36.0)
    if new_pz >= pz - 0.25:
        return None
    return new_pz


def _add_deck_roof_sections(faces, roof_items, all_items, wall_h, roof_pitch, eave_in,
                            roof_style, n_stories, roofing, pole, deck_top_z, grade_z,
                            house_bb=None, is_porch=False, structure='stick'):
    """Batch 48: build manual roof sections placed over a Deck, Porch, or Patio in
    both 3D Furnished and 3D Framing, with outer-edge support posts and header beam."""
    if not roof_items:
        return
    _pr_det = ('mac_d' if roofing == 'ribbed_metal' else
               'standing_seam' if roofing == 'standing_seam' else
               'metal' if roofing == 'metal' else 'shingles')
    _mac_rgb = None
    if roofing == 'ribbed_metal':
        _rc = (pole or {}).get('roof_color') if isinstance(pole, dict) else None
        if _rc:
            _mac_rgb = _mac_panel_rgb(_rc)
    for _rf in roof_items:
        _rb = _footprint(_rf)
        if not _rb:
            continue
        _st_raw = str(_rf.get('roof_style') or '').strip().lower()
        if _st_raw in _ALL_PIECE_STYLES:
            _pz = _num_or_none(_rf.get('plate_in'))
            if _pz is None:
                if float(deck_top_z) <= 6.0:
                    _pz = min(float(wall_h), float(deck_top_z) + 88.0)
                else:
                    _pz = float(deck_top_z) + float(wall_h)
            # Batch 52 (Walk #54 bug 1): a manual Shed over a Deck / Porch / Patio whose
            # high side abuts the main building ties its high edge into the main
            # wall-plate / eave line instead of anchoring the outer eave at full plate
            # height (which pushed the high edge ~3.5 ft above the eave on the 14 ft
            # pole-barn lean-to). Outer eave, posts and header beam drop with it so the
            # saved pitch is kept; only when the section has no explicit plate.
            if (_st_raw == 'shed' and 'slope_dir' in _rf
                    and _num_or_none(_rf.get('plate_in')) is None and house_bb is not None):
                _tie = _deck_shed_tie_plate(_rb, _rf, float(_pz), house_bb, roof_pitch,
                                            float(wall_h) * max(1, int(n_stories or 1)),
                                            float(deck_top_z))
                if _tie is not None:
                    _pz = _tie
            _rf_c = dict(_rf, plate_in=float(_pz))
            if _st_raw == 'gable':
                _rf_faces = _elev_roof_faces(
                    [dict(_rf_c, ridge=_rf_c.get('ridge') or 'y')],
                    wall_h, roof_pitch, eave_in, n_stories) or []
            else:
                _rf_faces = _drawn_shape_roof_faces(
                    all_items, wall_h, roof_pitch, eave_in, _st_raw,
                    n_stories, pieces=[_rf_c]) or []
            for _f in _rf_faces:
                _f['detail'] = _pr_det
                if _mac_rgb and _f.get('m') in ('roof', 'ridge') and not _f.get('rgb'):
                    _f['rgb'] = _mac_rgb
                faces.append(_f)
            # Outer-edge support posts (6x6) + header beam so the deck roof is supported
            _x0, _y0, _x1, _y1 = _rb
            _bd = 7.5
            _ps = 5.5
            _z_bot = float(deck_top_z)
            _z_top = float(_pz)
            if _z_top - _z_bot > 24.0:
                _edges = []
                if _st_raw == 'shed' and 'slope_dir' in _rf_c:
                    _sd = int(_rf_c.get('slope_dir', 0) or 0) % 4
                    if _sd == 0:
                        _edges.append(('y', _y1 - _ps * 0.5, _x0, _x1))
                    elif _sd == 2:
                        _edges.append(('y', _y0 + _ps * 0.5, _x0, _x1))
                    elif _sd == 1:
                        _edges.append(('x', _x0 + _ps * 0.5, _y0, _y1))
                    else:
                        _edges.append(('x', _x1 - _ps * 0.5, _y0, _y1))
                elif house_bb is not None:
                    _frk = _drawn_deck_frame(house_bb, _rb)
                    if _frk:
                        _ou = _frk['outer']
                        _a0 = min(_frk['along0'], _frk['along1'])
                        _a1 = max(_frk['along0'], _frk['along1'])
                        _ins = -_ps * 0.5 if _frk['outward'] > 0 else _ps * 0.5
                        _edges.append(('x' if _frk['side_x'] else 'y', _ou + _ins, _a0, _a1))
                if not _edges:
                    _edges = [('y', _y0 + _ps * 0.5, _x0, _x1), ('y', _y1 - _ps * 0.5, _x0, _x1)]
                for _ax, _pos, _a0, _a1 in _edges:
                    _span = _a1 - _a0
                    if _span < 12.0:
                        continue
                    _n_posts = max(2, int(math.ceil(_span / 96.0)) + 1)
                    for _pi in range(_n_posts):
                        _a = (_a0 + _ps * 0.5) + _pi * max(0.0, _span - _ps) / max(1, _n_posts - 1)
                        if _ax == 'y':
                            _pts = [(_a - _ps * 0.5, _pos - _ps * 0.5), (_a + _ps * 0.5, _pos - _ps * 0.5),
                                    (_a + _ps * 0.5, _pos + _ps * 0.5), (_a - _ps * 0.5, _pos + _ps * 0.5)]
                        else:
                            _pts = [(_pos - _ps * 0.5, _a - _ps * 0.5), (_pos + _ps * 0.5, _a - _ps * 0.5),
                                    (_pos + _ps * 0.5, _a + _ps * 0.5), (_pos - _ps * 0.5, _a + _ps * 0.5)]
                        _st_idx = len(faces)
                        _prism(faces, _pts, _z_bot, _z_top - _bd, 'cover_frame', 1)
                        _tag_faces(faces, _st_idx, 'coverpost', None)
                    # Header beam across the posts
                    if _ax == 'y':
                        _bpts = [(_a0, _pos - 1.5), (_a1, _pos - 1.5), (_a1, _pos + 1.5), (_a0, _pos + 1.5)]
                    else:
                        _bpts = [(_pos - 1.5, _a0), (_pos + 1.5, _a0), (_pos + 1.5, _a1), (_pos - 1.5, _a1)]
                    _prism(faces, _bpts, _z_top - _bd, _z_top, 'cover_frame', 1)
            # 3D Framing rafters & ledger/fascia beams
            if structure != 'pole':
                _n0 = len(faces)
                if _st_raw in _EXTRA_PIECE_STYLES or (_st_raw == 'shed' and 'slope_dir' in _rf_c):
                    from roof_sections import build_section_framing
                    build_section_framing(faces, [_rf_c], wall_h, roof_pitch, eave_in,
                                          shed_wall_studs=False)
                else:
                    _p_val = float(_num_or_none(_rf_c.get('pitch', _rf_c.get('roof_pitch'))) or roof_pitch or 6.0)
                    _e_val = float(_num_or_none(_rf_c.get('overhang_in')) or eave_in)
                    _build_plane_frame(
                        faces, _rf_faces, _rb, float(_pz),
                        [(_rb[0], _rb[1], _rb[2], _rb[3], float(_pz))],
                        pitch=_p_val, eave_in=_e_val, roof_style=_st_raw,
                        rafters=True, chords=True)
                for _ff in faces[_n0:]:
                    _ff['nofit'] = True
        elif is_porch:
            _rz = float(deck_top_z) + float(wall_h)
            _pst = roof_style if roof_style in ROOF_STYLES else 'gable'
            _hg = (roof_style == 'gable' and house_bb is not None
                   and not any(_roof_is_explicit(d) for d in all_items))
            for _f in _porch_roof_faces(
                    _rb, _rz, roof_pitch, _pst, eave_in,
                    house_bb, wall_h * max(1, int(n_stories)), _hg):
                if _f.get('m') in ('roof', 'ridge'):
                    _f['detail'] = _pr_det
                faces.append(_f)


def _lower_level_stone(faces):
    """Hillside walk want 3: stone on the outside of walls wholly below the first
    floor (exposed basement / walkout walls)."""
    n = 0
    for f in faces:
        if f.get('m') != 'wall_ext' or f.get('side', 'ext') != 'ext' or not f.get('v'):
            continue
        if max(p[2] for p in f['v']) <= 1.0:
            f['finish'] = dict(f.get('finish') or {}, cladding='stone')
            n += 1
    return n


LOWER_STONE_BAND_IN = 36.0      # band height on the ground-floor outside walls
_LOWER_STONE_IN = 0.15          # band back face, just off the siding face
_LOWER_STONE_OUT = 1.25         # band front face, proud of the 3/4 in base band
LOWER_STONE_RGB = '#9a8f80'     # fieldstone tone (classic 3D fill)


def _lower_level_stone_band(faces):
    """Split-foyer walk bug 2: a solid stone band (3 ft) on the ground-floor
    outside walls when "Lower-level stone" is picked and the building has no
    exposed basement walls. Built from the outside wall faces themselves, so
    door gaps and the wall pieces under windows are respected; own geometry
    proud of the siding (no z-fighting). 3D only."""
    ext = []
    for f in faces:
        if f.get('m') != 'wall_ext' or f.get('side') not in ('ext', None) or not f.get('v'):
            continue
        if f.get('part') not in (None, 'wall'):
            continue
        vs = f['v']
        z0 = min(p[2] for p in vs)
        z1 = max(p[2] for p in vs)
        if z0 > 6.0 or z1 - z0 < 3.0:
            continue
        xs = [p[0] for p in vs]
        ys = [p[1] for p in vs]
        if min(max(xs) - min(xs), max(ys) - min(ys)) > 1.0:
            continue                      # not a vertical axis-aligned face
        ext.append(f)
    if not ext:
        return 0
    allp = [p for f in ext for p in f['v']]
    cx = (min(p[0] for p in allp) + max(p[0] for p in allp)) / 2.0
    cy = (min(p[1] for p in allp) + max(p[1] for p in allp)) / 2.0
    def _plane(f):
        vs = f['v']
        xs = [p[0] for p in vs]
        ys = [p[1] for p in vs]
        if max(xs) - min(xs) <= 1.0:
            return 'x', sum(xs) / len(xs), min(ys), max(ys)
        return 'y', sum(ys) / len(ys), min(xs), max(xs)

    planes = [_plane(f) for f in ext]

    def _skin(axis, c, a0, a1, sgn):
        # The inside face of an outside wall has the outside skin just beyond
        # it (a wall thickness away): only the outside skin gets the band.
        for ax, cc, b0, b1 in planes:
            if ax != axis:
                continue
            d = (cc - c) * sgn
            if 0.5 < d <= 12.0 and min(a1, b1) - max(a0, b0) > 1.0:
                return False
        return True

    seen = set()
    out_faces = []
    for f in ext:
        vs = f['v']
        z0 = min(p[2] for p in vs)
        top = min(max(p[2] for p in vs), z0 + LOWER_STONE_BAND_IN)
        if top - z0 < 3.0:
            continue
        axis, c, a0, a1 = _plane(f)
        sgn = (1.0 if c >= cx else -1.0) if axis == 'x' else (1.0 if c >= cy else -1.0)
        if not _skin(axis, c, a0, a1, sgn):
            continue
        key = (axis, round(c, 1), round(a0, 1), round(a1, 1), round(z0, 1), round(top, 1))
        if key in seen:
            continue
        seen.add(key)
        i0, i1 = c + sgn * _LOWER_STONE_IN, c + sgn * _LOWER_STONE_OUT
        lo, hi = min(i0, i1), max(i0, i1)
        if axis == 'x':
            box = _stone_box(lo, hi, a0, a1, z0, top)
            n_out = (sgn, 0.0)
        else:
            box = _stone_box(a0, a1, lo, hi, z0, top)
            n_out = (0.0, sgn)
        for q in box:
            out_faces.append({
                'v': q, 'm': 'wall_ext', 'lift': f.get('lift', 1),
                'part': 'lower_stone', 'side': 'ext', 'ext_wall': True,
                'out': n_out, 'rgb': LOWER_STONE_RGB,
                'finish': {'wainscot': 'material', 'wainscot_material': 'stone_veneer',
                           'wainscot_color': LOWER_STONE_RGB,
                           'wainscot_height_in': LOWER_STONE_BAND_IN,
                           'wainscot_proud': _LOWER_STONE_OUT,
                           'wainscot_solid': True, 'lower_stone_band': True}})
    faces.extend(out_faces)
    return len(out_faces)


def _stone_box(x0, x1, y0, y1, z0, z1):
    """Six quads of an axis-aligned box."""
    p = lambda x, y, z: (x, y, z)
    return [
        [p(x0, y0, z0), p(x1, y0, z0), p(x1, y0, z1), p(x0, y0, z1)],
        [p(x1, y1, z0), p(x0, y1, z0), p(x0, y1, z1), p(x1, y1, z1)],
        [p(x0, y1, z0), p(x0, y0, z0), p(x0, y0, z1), p(x0, y1, z1)],
        [p(x1, y0, z0), p(x1, y1, z0), p(x1, y1, z1), p(x1, y0, z1)],
        [p(x0, y0, z1), p(x1, y0, z1), p(x1, y1, z1), p(x0, y1, z1)],
        [p(x0, y1, z0), p(x1, y1, z0), p(x1, y0, z0), p(x0, y0, z0)],
    ]


def _finish_trees(faces, items, wall_h):
    """Deciduous canopies. The fixture pass draws trunks and cones only."""
    specs = _specs()
    for d in items:
        if d.get('type') != 'fixture':
            continue
        ftype = d.get('fixture_type', '')
        spec = specs.get(ftype)
        label = spec[0] if spec else ftype
        cat = spec[1] if spec else ''
        if _fixture_kind(ftype, label, cat) != 'tree':
            continue
        blob = f'{ftype} {label}'.lower()
        if 'palm' in blob or 'ev' in ftype or 'evergreen' in blob:
            continue
        w, h = float(d.get('w', 24)), float(d.get('h', 24))
        story = _item_story(d)
        zbase = _item_z0(d, wall_h)
        if d.get('_gz_fix') is not None:
            zbase = float(d['_gz_fix'])          # same ground base the trunk got in _fixtures
        rot = float(d.get('rotation', 0))
        px, py = float(d.get('x', 0)), float(d.get('y', 0))
        cx, cy = _xform(w / 2, h / 2, w, h, rot, px, py)
        reach = max(w, h)
        trunk_h = reach * 0.85
        from fixture3d import lump, _hash01
        ident = lambda lx, ly: (lx, ly)
        sd = _hash01(cx, cy, reach)
        crown = []
        for i, (ox, oy, rs, zz) in enumerate(((0, 0, 0.36, 0.0), (0.24, 0.08, 0.26, 0.05),
                                              (-0.2, 0.14, 0.27, 0.02), (0.02, -0.24, 0.25, 0.04))):
            lump(crown, ident, story, cx + ox * reach, cy + oy * reach,
                 zbase + trunk_h * (0.6 + zz), reach * rs, reach * rs * 1.05,
                 sd * 77 + i, 'tree', ('#2f6b3a', '#3e7a45', '#336e3c', '#44804a')[i])
        rec = {'kind': 'tree', 'pts': [_xform(0, 0, w, h, rot, px, py), _xform(w, 0, w, h, rot, px, py),
                                       _xform(w, h, w, h, rot, px, py), _xform(0, h, w, h, rot, px, py)],
               'w': w, 'h': h, 'z': zbase, 'story': story, 'blob': blob, 'uid': d.get('_uid3d'),
               'key': ('tree', round(cx, 1), round(cy, 1))}
        for f in crown:
            f['plant'] = rec
        faces.extend(crown)
    return faces


# ── camera and paint ──────────────────────────────────────────────────────────

def _camera_matrix(az, el):
    ca, sa = math.cos(az), math.sin(az)
    ce, se = math.cos(el), math.sin(el)
    rz = np.array([[ca, -sa, 0], [sa, ca, 0], [0, 0, 1.0]])
    rx = np.array([[1, 0, 0], [0, ce, -se], [0, se, ce]])
    return rx @ rz


def _normal(v):
    nverts = len(v)
    for i in range(nverts):
        a = np.array(v[i])
        b = np.array(v[(i + 1) % nverts])
        c = np.array(v[(i + 2) % nverts])
        n = np.cross(b - a, c - a)
        ln = np.linalg.norm(n)
        if ln > 1e-6:
            return n / ln
    return np.array([0.0, 0.0, 1.0])


def _mul(c: QColor, fac: float, alpha: int | None = None) -> QColor:
    return QColor(max(0, min(255, int(c.red() * fac))),
                  max(0, min(255, int(c.green() * fac))),
                  max(0, min(255, int(c.blue() * fac))),
                  c.alpha() if alpha is None else alpha)


def _lerp(p, q, t):
    return QPointF(p.x() + (q.x() - p.x()) * t, p.y() + (q.y() - p.y()) * t)


def _project(R, center, f, dist, cx, cy, p, proj='persp'):
    """Screen point. Perspective divides by depth. Ortho uses f/dist, which
    equals the camera scale, so a point at the model center stays the same
    size when the lens changes and when the view switches to an elevation.

    The film plane stays vertical. Depth for the divide is the horizontal
    forward axis, so a plumb edge keeps one screen x as the view tips.
    """
    cv = R @ (np.asarray(p, float) - center)
    if proj == 'ortho':
        denom = dist if abs(dist) > 1e-6 else 1.0
        return cv, QPointF(cx + f * cv[0] / denom, cy - f * cv[2] / denom)
    ce = float(R[2, 2])
    se = -float(R[1, 2])
    yaw_y = ce * float(cv[1]) + se * float(cv[2])
    d = yaw_y + dist
    if d < 1.0:
        d = 1.0
    return cv, QPointF(cx + f * float(cv[0]) / d, cy - f * float(cv[2]) / d)


def _sun_from_hour(hour):
    """Direction toward the sun. 8 is east, 12 is high, 16 is west.

    The default picture never calls this. It keeps _LIGHT.
    """
    ang = (float(hour) % 24.0 - 6.0) / 12.0 * math.pi
    alt = math.sin(ang)
    if alt < 0.08:
        alt = 0.08
    vec = np.array([math.cos(ang), -0.35, alt * 1.4], float)
    nrm = float(np.linalg.norm(vec)) or 1.0
    return vec / nrm


def _clip_half(verts, origin, normal):
    """Sutherland–Hodgman. Keep the half where dot(p - origin, normal) <= 0."""
    if len(verts) < 3:
        return []
    origin = np.asarray(origin, float)
    normal = np.asarray(normal, float)

    def side(p):
        return float(np.dot(np.asarray(p, float) - origin, normal))

    out = []
    n = len(verts)
    for i in range(n):
        cur, nxt = verts[i], verts[(i + 1) % n]
        sc, sn = side(cur), side(nxt)
        if sc <= 1e-6:
            out.append(cur)
        if sc * sn < 0.0:
            t = sc / (sc - sn)
            out.append(tuple(cur[k] + (nxt[k] - cur[k]) * t for k in range(3)))
    cleaned = []
    for p in out:
        if not cleaned or math.dist(cleaned[-1], p) > 0.05:
            cleaned.append(p)
    if len(cleaned) >= 2 and math.dist(cleaned[0], cleaned[-1]) < 0.05:
        cleaned.pop()
    return cleaned if len(cleaned) >= 3 else []


def _lifted(p, lift, explode):
    return (p[0], p[1], p[2] + max(0, int(lift) - 1) * float(explode))


def _story_keeps(mat, lift, story, top):
    """0 shows every floor. -1 is the basement. The roof stays with the top storey. The ground stays."""
    story = int(story) if story not in (None, '') else 0
    if story == 0:
        return True
    if mat == 'ground':
        return True
    if story < 0:
        # Basement isolate: below-grade lift 0, plus the foundation.
        if mat in _ROOF_MATS:
            return False
        return int(lift) == 0 or mat == 'foundation'
    if mat in _ROOF_MATS:
        return int(story) >= int(top)
    return int(lift) == story


def _section_planes(faces, section, explode=0.0):
    """Clip planes for one cut or a section box. The ground is not a bound,
    so a pad larger than the building does not move the cut."""
    if not section or not isinstance(section, dict):
        return []
    pts = []
    for fc in faces:
        if fc.get('m') == 'ground':
            continue
        lift = fc.get('lift', 1)
        for p in fc.get('v', ()):
            pts.append(_lifted(p, lift, explode))
    if not pts:
        return []
    arr = np.asarray(pts, float)
    lo = arr.min(axis=0)
    hi = arr.max(axis=0)
    planes = []

    def add(axis, frac, keep_low):
        span = float(hi[axis] - lo[axis])
        if span < 1e-6:
            return
        origin = lo.copy()
        origin[axis] = float(lo[axis]) + float(frac) * span
        normal = np.zeros(3)
        normal[axis] = 1.0 if keep_low else -1.0
        planes.append((origin, normal))

    axis_name = section.get('axis')
    if axis_name in ('x', 'y', 'z'):
        ax = {'x': 0, 'y': 1, 'z': 2}[axis_name]
        keep = float(section.get('keep', 0.5))
        if keep < 0.0:
            keep = 0.0
        elif keep > 1.0:
            keep = 1.0
        add(ax, keep, True)
        return planes
    for ax, name in ((0, 'x'), (1, 'y'), (2, 'z')):
        a = float(section.get(f'{name}0', 0.0) or 0.0)
        b = float(section.get(f'{name}1', 1.0) or 1.0)
        if a < 0.0:
            a = 0.0
        if b > 1.0:
            b = 1.0
        if a > 0.001:
            add(ax, a, False)
        if b < 0.999:
            add(ax, b, True)
    return planes


def _clip_planes(verts, planes):
    """Sutherland–Hodgman over several planes, plus each new cut edge."""
    cut = []
    cur = list(verts)
    for origin, normal in planes:
        nxt = _clip_half(cur, origin, normal)
        if len(nxt) < 3:
            return [], cut
        fresh = [p for p in nxt if all(math.dist(p, q) > 0.15 for q in cur)]
        if len(fresh) >= 2:
            cut.append((fresh[0], fresh[-1]))
        elif len(fresh) == 1:
            origin_v = np.asarray(origin, float)
            normal_v = np.asarray(normal, float)
            on_plane = [
                p for p in nxt
                if abs(float(np.dot(np.asarray(p, float) - origin_v, normal_v))) < 0.25
            ]
            if len(on_plane) >= 2:
                cut.append((on_plane[0], on_plane[-1]))
        cur = nxt
    return cur, cut


def _inches_label(inches):
    inches = float(inches)
    sign = '-' if inches < 0 else ''
    inches = abs(inches)
    feet = int(inches // 12.0)
    rem = int(round(inches - feet * 12.0))
    if rem == 12:
        feet += 1
        rem = 0
    return f"{sign}{feet}'-{rem}\""


def _bounds_label(faces):
    """Overall width, depth, eave, and peak from the model, in feet and inches."""
    pts = [v for f in faces if f.get('m') != 'ground' and not f.get('nofit')
           for v in f.get('v', ())]
    if len(pts) < 2:
        return ''
    xs = [v[0] for v in pts]
    ys = [v[1] for v in pts]
    roof_z = [v[2] for f in faces if f.get('m') == 'roof' for v in f.get('v', ())]
    zs = [v[2] for v in pts]
    eave = min(roof_z) if roof_z else max(zs)
    peak = max(roof_z) if roof_z else max(zs)
    return (f"{_inches_label(max(xs) - min(xs))} wide  ×  "
            f"{_inches_label(max(ys) - min(ys))} deep  ·  "
            f"eave {_inches_label(eave)}  ·  peak {_inches_label(peak)}")


def _model_bounds(faces, explode=0.0):
    bf = [f for f in faces if f['m'] != 'ground' and not f.get('nofit')] or faces
    pts = []
    for f in bf:
        for p in f['v']:
            pts.append(_lifted(p, f.get('lift', 1), explode))
    arr = np.array(pts) if pts else np.zeros((1, 3))
    lo, hi = arr.min(axis=0), arr.max(axis=0)
    center = (lo + hi) / 2
    diag = float(np.linalg.norm(hi - lo)) or 1.0
    return center, diag


def _draw_contact_shadow(painter, R, center, f, dist, cx, cy, base_pts, light,
                         proj='persp'):
    xs = [p[0] for p in base_pts]
    ys = [p[1] for p in base_pts]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    ccx, ccy = (minx + maxx) / 2, (miny + maxy) / 2
    lx, ly = -float(light[0]), -float(light[1])
    ln = math.hypot(lx, ly) or 1.0
    lx, ly = lx / ln, ly / ln
    off = 0.06 * max(maxx - minx, maxy - miny) + 12
    painter.setPen(Qt.PenStyle.NoPen)
    for grow, alpha in ((1.16, 34), (1.09, 52), (1.03, 74)):
        poly = QPolygonF()
        for (x, y) in ((minx, miny), (maxx, miny), (maxx, maxy), (minx, maxy)):
            ex = ccx + (x - ccx) * grow + lx * off
            ey = ccy + (y - ccy) * grow + ly * off
            _, sp = _project(R, center, f, dist, cx, cy, (ex, ey, 0.3), proj)
            poly.append(sp)
        painter.setBrush(QBrush(QColor(0, 0, 0, alpha)))
        painter.drawPolygon(poly)


def _draw_glass(painter, pts, base, colors):
    poly = QPolygonF(pts)
    if len(pts) == 4:
        g = QLinearGradient(pts[0], pts[2])
        g.setColorAt(0.0, _mul(base, 0.62))
        g.setColorAt(0.5, _mul(base, 1.0))
        g.setColorAt(1.0, _mul(base, 1.28))
        painter.setBrush(QBrush(g))
    else:
        painter.setBrush(QBrush(base))
    trim = QColor(colors.get('trim', '#ffffff'))
    painter.setPen(QPen(trim, 0))
    painter.drawPolygon(poly)
    if len(pts) == 4:
        painter.setPen(QPen(_mul(trim, 0.9), 0))
        painter.drawLine(_lerp(pts[0], pts[1], 0.5), _lerp(pts[3], pts[2], 0.5))
        painter.drawLine(_lerp(pts[0], pts[3], 0.5), _lerp(pts[1], pts[2], 0.5))
        painter.setPen(QPen(QColor(255, 255, 255, 130), 0))
        painter.drawLine(_lerp(pts[3], pts[1], 0.12), _lerp(pts[3], pts[1], 0.46))


MEMBRANE_COLOR = '#b9bab5'      # light gray single-ply (TPO / EPDM) on a flat roof
MEMBRANE_MAX_PITCH = 2.0        # in 12: below this a roof gets membrane, not shingles


def low_slope_membrane(verts, detail=None):
    """Colonial walk bug 6: a flat or near-flat roof face (under 2 in 12) is a membrane
    roof, not shingles (shingles need 2 in 12 or more, IRC R905.2.2). Metal stays metal."""
    if not verts or len(verts) < 3 or (detail or '') in ('metal', 'mac_d', 'macd'):
        return False
    nx = ny = nz = 0.0
    n = len(verts)
    for i in range(n):
        a, b = verts[i], verts[(i + 1) % n]
        nx += (float(a[1]) - float(b[1])) * (float(a[2]) + float(b[2]))
        ny += (float(a[2]) - float(b[2])) * (float(a[0]) + float(b[0]))
        nz += (float(a[0]) - float(b[0])) * (float(a[1]) + float(b[1]))
    ln = math.sqrt(nx * nx + ny * ny + nz * nz)
    if ln < 1e-9:
        return False
    return abs(nz) / ln > 12.0 / math.hypot(12.0, MEMBRANE_MAX_PITCH)


def low_slope_cap(rec, detail=None):
    """A-frame walk bug 3: the ridge cap of a low-slope (under 2 in 12) shingle roof is
    membrane too (the cap strip itself is tilted, so its pitch comes from the roof)."""
    if (detail or '') in ('metal', 'mac_d', 'macd'):
        return False
    try:
        p = float((rec or {}).get('pitch'))
    except (TypeError, ValueError):
        return False
    return p < MEMBRANE_MAX_PITCH


def _courses_read(verts):
    """Shingle lines only help on a near-rectangle. On a hip they converge
    into a web, so those slopes stay a solid plane."""
    if len(verts) != 4:
        return False

    def dist(i, j):
        return math.dist(verts[i], verts[j])

    a, b = dist(0, 1), dist(2, 3)
    c, e = dist(1, 2), dist(3, 0)
    short = min(a, b, c, e)
    if short < 1.0:
        return False
    return max(a, b) / min(a, b) < 1.25 and max(c, e) / min(c, e) < 1.25


def _bands(painter, pts, n, color, across=True):
    if len(pts) != 4 or n < 2:
        return
    painter.setPen(QPen(color, 0))
    for i in range(1, n):
        t = i / n
        if across:
            painter.drawLine(_lerp(pts[0], pts[3], t), _lerp(pts[1], pts[2], t))
        else:
            painter.drawLine(_lerp(pts[0], pts[1], t), _lerp(pts[3], pts[2], t))


def _edge_hits(verts, pts, value, axis):
    """Where a constant-axis plane cuts the polygon. World point + screen point."""
    found = []
    n = len(verts)
    for i in range(n):
        j = (i + 1) % n
        a, b = verts[i][axis], verts[j][axis]
        den = b - a
        if abs(den) < 1e-6:
            continue
        t = (value - a) / den
        if -1e-4 <= t <= 1.0 + 1e-4:
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
            world = tuple(verts[i][k] + (verts[j][k] - verts[i][k]) * t
                          for k in range(3))
            found.append((world, _lerp(pts[i], pts[j], t)))
    uniq = []
    for item in found:
        if any(math.dist(item[0], prev[0]) < 0.35 for prev in uniq):
            continue
        uniq.append(item)
    return uniq


def _horiz_axis(verts):
    xs = [v[0] for v in verts]
    ys = [v[1] for v in verts]
    return 0 if (max(xs) - min(xs)) >= (max(ys) - min(ys)) else 1


def _ordered_pair(verts, pts, z, along):
    """The two farthest hits of a horizontal cut, sorted along the wall."""
    uniq = _edge_hits(verts, pts, z, 2)
    if len(uniq) < 2:
        return None
    best = None
    pair = None
    for i in range(len(uniq)):
        for j in range(i + 1, len(uniq)):
            dist = math.dist(uniq[i][0], uniq[j][0])
            if best is None or dist > best:
                best = dist
                pair = (uniq[i], uniq[j])
    if best is None or best < 0.5:
        return None
    a, b = pair
    if a[0][along] > b[0][along]:
        a, b = b, a
    return a[0], b[0], a[1], b[1]


def _station_point(pair, station, along):
    if not pair:
        return None
    w0, w1, s0, s1 = pair
    den = w1[along] - w0[along]
    if abs(den) < 1e-4:
        return None
    t = (station - w0[along]) / den
    if t < -0.02 or t > 1.02:
        return None
    return _lerp(s0, s1, min(1.0, max(0.0, t)))


def _course_poly(verts, pts, za, zb, along):
    lo = _ordered_pair(verts, pts, za, along)
    hi = _ordered_pair(verts, pts, zb, along)
    if not lo or not hi:
        return None
    poly = QPolygonF([lo[2], lo[3], hi[3], hi[2]])
    return lo, hi, poly


def _iter_courses(verts, exposure):
    zs = [v[2] for v in verts]
    z_lo, z_hi = min(zs), max(zs)
    if z_hi - z_lo < 1.2 or exposure < 0.8:
        return
    z = math.floor(z_lo / exposure) * exposure
    n = 0
    while z < z_hi - 0.12 and n < 500:
        za = max(z, z_lo)
        zb = min(z + exposure, z_hi)
        if zb - za >= 0.35:
            yield z, za, zb, int(round(z / exposure))
        z += exposure
        n += 1


def _brush_between(p, q, c0, c1):
    if math.hypot(p.x() - q.x(), p.y() - q.y()) < 0.4:
        return QBrush(c1)
    g = QLinearGradient(p, q)
    g.setColorAt(0.0, c0)
    g.setColorAt(1.0, c1)
    return QBrush(g)


def _span_list(s0, s1, course_i, kind):
    """Shingle or masonry unit intervals, anchored at world 0 so tiles match."""
    if kind == 'shake':
        widths = (8.5, 12.0, 7.5, 13.5, 10.0)
        offset = (sum(widths) / len(widths)) * 0.5 if course_i % 2 else 0.0
    elif kind == 'scallop':
        widths = None
        offset = 0.0
    elif kind == 'half':
        widths = (8.0,)
        offset = 4.0 if course_i % 2 else 0.0
    elif kind == 'stone':
        widths = (14.0, 22.0, 10.0, 18.0, 16.0, 12.0)
        offset = (0.0, 8.0, 3.5, 13.0, 6.0)[course_i % 5]
    else:
        widths = (8.0,)
        offset = 4.0 if course_i % 2 else 0.0
    if widths is None:
        return []
    cycle = sum(widths)
    pos = offset + (math.floor((s0 - offset) / cycle) - 1) * cycle
    spans = []
    i = 0
    while pos < s1 - 0.2 and i < 800:
        w = widths[i % len(widths)]
        a, b = pos, pos + w
        if b > s0 + 0.3 and a < s1 - 0.3:
            spans.append((max(a, s0), min(b, s1)))
        pos = b
        i += 1
    return spans


def _fill_station_quad(painter, lo, hi, along, s_a, s_b, color):
    p0 = _station_point(lo, s_a, along)
    p1 = _station_point(lo, s_b, along)
    p2 = _station_point(hi, s_b, along)
    p3 = _station_point(hi, s_a, along)
    if not (p0 and p1 and p2 and p3):
        return False
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(color))
    painter.drawPolygon(QPolygonF([p0, p1, p2, p3]))
    return True


def _fill_course(painter, verts, pts, along, za, zb, color):
    if zb - za < 0.08:
        return
    got = _course_poly(verts, pts, za, zb, along)
    if not got:
        return
    _lo, _hi, poly = got
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(color))
    painter.drawPolygon(poly)


def _paint_lap_course(painter, verts, pts, along, za, zb, base, sh, style):
    # Color follows the board, not the screen. A screen gradient runs
    # downhill in perspective and restarts on every wall slice, which
    # reads as a vertical seam.
    exp = zb - za
    if exp < 0.35:
        return
    butt = min(exp * 0.30, 1.2)
    if style.get('joint') == 'top':
        body = _mul(base, sh * style['lo'])
        shadow = _mul(base, sh * style['hi'])
        _fill_course(painter, verts, pts, along, za + butt, zb, body)
        _fill_course(painter, verts, pts, along, za, min(zb, za + butt), shadow)
        line_z = za + 0.06
    else:
        body = _mul(base, sh * style['hi'])
        shadow = _mul(base, sh * style['lo'])
        _fill_course(painter, verts, pts, along, za, zb - butt, body)
        _fill_course(painter, verts, pts, along, max(za, zb - butt), zb, shadow)
        line_z = zb - 0.06
    edge = _ordered_pair(verts, pts, line_z, along)
    if not edge:
        return
    span = math.hypot(edge[2].x() - edge[3].x(), edge[2].y() - edge[3].y())
    if span < 2.2:
        return
    painter.setPen(QPen(shadow, 1.0))
    painter.drawLine(edge[2], edge[3])


def _paint_shake(painter, verts, pts, along, z, za, zb, course_i, base, sh):
    got = _course_poly(verts, pts, za + 0.05, zb - 0.05, along)
    if not got:
        return
    lo, hi, poly = got
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(_mul(base, sh * 0.98)))
    painter.drawPolygon(poly)
    s0 = min(lo[0][along], hi[0][along], lo[1][along], hi[1][along])
    s1 = max(lo[0][along], hi[0][along], lo[1][along], hi[1][along])
    spans = _span_list(s0, s1, course_i, 'shake')
    # The course above overlaps the top of each shingle, so the keyway
    # stops short of the top edge. A full-height joint reads as brick.
    exp = zb - za
    key_top = min(zb - 0.08, za + max(0.8, exp * 0.62))
    key_hi = _ordered_pair(verts, pts, key_top, along)
    painter.setPen(QPen(_mul(base, sh * 0.55), 1.0))
    if key_hi:
        for _a, b in spans[:-1] if len(spans) > 1 else ():
            p0 = _station_point(lo, b, along)
            p1 = _station_point(key_hi, b, along)
            if p0 and p1:
                painter.drawLine(p0, p1)
    span = math.hypot(lo[2].x() - lo[3].x(), lo[2].y() - lo[3].y())
    if span >= 2.2:
        painter.setPen(QPen(_mul(base, sh * 0.42), 1.0))
        painter.drawLine(lo[2], lo[3])


def _paint_scallop(painter, verts, pts, along, z, za, zb, course_i, base, sh, style):
    _paint_shake_band = _course_poly(verts, pts, za + 0.05, max(za + 0.4, zb - 0.05), along)
    if _paint_shake_band:
        _lo, _hi, poly = _paint_shake_band
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(_mul(base, sh * 0.98)))
        painter.drawPolygon(poly)
    lo = _ordered_pair(verts, pts, min(z + 0.4, zb - 0.05), along)
    hi = _ordered_pair(verts, pts, max(za, min(zb - 0.05, z + style['exposure'] * 0.95)), along)
    if not lo or not hi:
        return
    s0 = min(lo[0][along], hi[0][along])
    s1 = max(lo[1][along], hi[1][along])
    width = style['width']
    offset = width * 0.5 if course_i % 2 else 0.0
    cycle = width
    pos = offset + (math.floor((s0 - offset) / cycle) - 1) * cycle
    rise = style['rise']
    exp = style['exposure']
    cache = {}
    pen = QPen(_mul(base, sh * 0.45), 1.0)
    painter.setPen(pen)
    guard = 0
    while pos < s1 - 0.3 and guard < 400:
        a, b = pos, pos + width
        if b > s0 + 0.3 and a < s1 - 0.3:
            arc = []
            for k in range(8):
                t = k / 7.0
                station = a + (b - a) * t
                zz = z + 0.25 + (1.0 - math.sin(t * math.pi)) * exp * rise
                key = round(zz, 2)
                if key not in cache:
                    cache[key] = _ordered_pair(verts, pts, zz, along)
                sp = _station_point(cache[key], station, along)
                if sp is not None:
                    arc.append(sp)
            top_z = min(zb - 0.08, z + exp * 0.96)
            key = round(top_z, 2)
            if key not in cache:
                cache[key] = _ordered_pair(verts, pts, top_z, along)
            top_l = _station_point(cache[key], a, along)
            top_r = _station_point(cache[key], b, along)
            if top_l and top_r and len(arc) >= 4:
                tone = 0.94 + 0.08 * (((int(a) + course_i * 3) % 5) / 5.0)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(_mul(base, sh * tone)))
                painter.drawPolygon(QPolygonF([top_l, *arc, top_r]))
                painter.setPen(QPen(_mul(base, sh * 0.48), 1.0))
                for p, q in zip(arc, arc[1:]):
                    painter.drawLine(p, q)
        pos = b
        guard += 1


def _paint_masonry(painter, rec, base, sh, style):
    verts, pts = rec['verts'], rec['pts']
    along = _horiz_axis(verts)
    mortar = _mul(QColor('#d5cbbd'), sh * 0.92)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(mortar))
    painter.drawPolygon(QPolygonF(pts))
    joint = 0.42 if style['bond'] == 'half' else 0.58
    kind = 'half' if style['bond'] == 'half' else 'stone'
    for z, za, zb, course_i in _iter_courses(verts, style['exposure']):
        got = _course_poly(verts, pts, za + joint * 0.45, zb - joint * 0.45, along)
        if not got:
            continue
        lo, hi, _poly = got
        s0 = min(lo[0][along], hi[0][along])
        s1 = max(lo[1][along], hi[1][along])
        spans = _span_list(s0, s1, course_i, kind)
        for i, (a, b) in enumerate(spans):
            tone = 0.92 + 0.10 * (((int(a) * 13 + course_i * 7) % 10) / 10.0)
            if kind == 'half':
                tone = 0.98 if course_i % 2 == 0 else 0.94
            inset = joint * 0.35
            _fill_station_quad(
                painter, lo, hi, along, a + inset, b - inset,
                _mul(base, sh * tone))
    # Hairline joints stay visible when a whole house makes the mortar gap
    # thinner than a pixel.
    painter.setPen(QPen(mortar, 1.0))
    for z, za, zb, course_i in _iter_courses(verts, style['exposure']):
        edge = _ordered_pair(verts, pts, za, along)
        if edge:
            painter.drawLine(edge[2], edge[3])
        got = _course_poly(verts, pts, za + 0.05, zb - 0.05, along)
        if not got:
            continue
        lo, hi, _poly = got
        s0 = min(lo[0][along], hi[0][along])
        s1 = max(lo[1][along], hi[1][along])
        spans = _span_list(s0, s1, course_i, kind)
        for a, b in spans[:-1] if len(spans) > 1 else ():
            p0 = _station_point(lo, b, along)
            p1 = _station_point(hi, b, along)
            if p0 and p1:
                painter.drawLine(p0, p1)


def _paint_strip(painter, verts, pts, along, s0, s1, color):
    """A vertical band of world width, following a wall or a gable edge."""
    zs = [v[2] for v in verts]
    z0, z1 = min(zs), max(zs)
    if z1 - z0 < 0.8 or s1 - s0 < 0.15:
        return
    step = max(2.5, (z1 - z0) / 32.0)
    left, right = [], []

    def flush():
        nonlocal left, right
        if len(left) >= 2:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(color))
            painter.drawPolygon(QPolygonF(left + list(reversed(right))))
        left, right = [], []

    z = z0
    while z <= z1 + 0.01:
        pair = _ordered_pair(verts, pts, z, along)
        p0 = _station_point(pair, s0, along) if pair else None
        p1 = _station_point(pair, s1, along) if pair else None
        if p0 and p1:
            left.append(p0)
            right.append(p1)
        else:
            flush()
        z += step
    flush()


def _paint_batten(painter, verts, pts, base, sh, style):
    along = _horiz_axis(verts)
    coords = [v[along] for v in verts]
    smin, smax = min(coords), max(coords)
    spacing = style['spacing']
    half = max(0.3, float(style['batten']) / 2.0)
    raised = float(style['batten']) >= 1.2
    k0 = int(math.floor((smin - half) / spacing)) - 1
    k1 = int(math.ceil((smax + half) / spacing)) + 1
    field = _mul(base, sh * (0.72 if raised else 0.58))
    edge = _mul(base, sh * 1.08)
    for k in range(k0, k1 + 1):
        station = k * spacing
        if station + half < smin - 0.2 or station - half > smax + 0.2:
            continue
        _paint_strip(painter, verts, pts, along, station - half, station + half, field)
        if raised:
            _paint_strip(painter, verts, pts, along,
                         station - half, station - half + 0.4, edge)


def _draw_siding(painter, rec, base, sh, colors):
    """World-inch courses so a 48 in wall slice continues the next slice."""
    verts, pts = rec['verts'], rec['pts']
    if len(verts) < 3 or len(pts) != len(verts):
        return
    fin = rec.get('finish') or {}
    det = rec.get('detail') or ''
    if fin.get('lower_stone_band'):
        # Split-foyer walk bug 2: the lower-level stone band reads as stone,
        # not as the wall's siding courses.
        _paint_masonry(painter, rec, base, sh, {'bond': 'stone', 'exposure': 6.0})
        return
    if (fin.get('cladding') == 'metal' or det in ('metal', 'mac_d', 'macd')):
        oc = 9.0 if (det in ('mac_d', 'macd')
                     or (fin.get('profile') or '') in ('mac_d', 'macd')) else 12.0
        along = _horiz_axis(verts)
        lo = min(v[along] for v in verts)
        hi = max(v[along] for v in verts)
        painter.setPen(QPen(_mul(base, sh * 0.62), 1.15))
        x = math.floor(lo / oc) * oc
        while x <= hi + 1e-6:
            hits = _edge_hits(verts, pts, x, along)
            if len(hits) >= 2:
                hits = sorted(hits, key=lambda it: it[0][2])
                painter.drawLine(hits[0][1], hits[-1][1])
            x += oc
        return
    style = _siding_of(colors)
    kind = style['kind']
    if kind == 'smooth':
        # The wall is already one flat color. A screen gradient on each
        # slice restarts and leaves a vertical band.
        return
    if kind in ('batten', 'macdrib'):
        _paint_batten(painter, verts, pts, base, sh, style)
        return
    if kind == 'masonry':
        _paint_masonry(painter, rec, base, sh, style)
        return
    along = _horiz_axis(verts)
    for z, za, zb, course_i in _iter_courses(verts, style['exposure']):
        if kind == 'lap':
            _paint_lap_course(painter, verts, pts, along, za, zb, base, sh, style)
        elif kind == 'shake':
            _paint_shake(painter, verts, pts, along, z, za, zb, course_i, base, sh)
        else:
            _paint_scallop(painter, verts, pts, along, z, za, zb, course_i,
                           base, sh, style)


def _draw_shutter_face(painter, rec, base, sh):
    detail = rec.get('detail')
    pts, verts = rec['pts'], rec['verts']
    if detail == 'louver' and len(pts) >= 3:
        painter.setPen(QPen(_mul(base, sh * 0.55), 1.0))
        z0 = min(v[2] for v in verts) + 1.2
        z1 = max(v[2] for v in verts) - 1.2
        z = z0
        along = _horiz_axis(verts)
        while z < z1:
            edge = _ordered_pair(verts, pts, z, along)
            if edge:
                painter.drawLine(edge[2], edge[3])
            z += 2.25
        return
    if detail == 'panel' and len(pts) == 4:
        def band(t0, t1):
            return [
                _lerp(pts[0], pts[3], t0), _lerp(pts[1], pts[2], t0),
                _lerp(pts[1], pts[2], t1), _lerp(pts[0], pts[3], t1),
            ]
        painter.setPen(QPen(_mul(base, sh * 0.42), 1.0))
        for t0, t1 in ((0.08, 0.46), (0.54, 0.92)):
            quad = band(t0, t1)
            c = QPointF(sum(p.x() for p in quad) / 4, sum(p.y() for p in quad) / 4)
            frame = [_lerp(c, p, 0.86) for p in quad]
            inner = [_lerp(c, p, 0.62) for p in quad]
            painter.setBrush(QBrush(_mul(base, sh * 0.62)))
            painter.drawPolygon(QPolygonF(frame))
            painter.setBrush(QBrush(_mul(base, sh * 1.18)))
            painter.drawPolygon(QPolygonF(inner))
        return
    if detail == 'board' and len(pts) == 4:
        painter.setPen(QPen(_mul(base, sh * 0.50), 1.4))
        for t in (0.34, 0.66):
            painter.drawLine(_lerp(pts[0], pts[1], t), _lerp(pts[3], pts[2], t))


def _face_style(rec):
    style = rec.get('style') or 'shaded'
    if style not in ('shaded', 'clay', 'lines'):
        style = 'shaded'
    return style, float(rec.get('ghost') or 0.0)


def _overlay_face(painter, rec, poly):
    """Section profile, then optional edges. A shaded face with neither is untouched."""
    style, _ghost = _face_style(rec)
    cuts = rec.get('cuts') or ()
    draw_edges = (bool(rec.get('edges')) and style != 'lines'
                  and rec['mat'] not in _TILED_MATS)
    if not cuts and not draw_edges:
        return
    if cuts:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(40, 24, 12), 3.4))
        for a, b in cuts:
            painter.drawLine(a, b)
        painter.setPen(QPen(QColor(255, 176, 64), 1.6))
        for a, b in cuts:
            painter.drawLine(a, b)
    if draw_edges:
        painter.setPen(QPen(QColor(18, 22, 28, 170), 0.9))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolygon(poly)


def _tone(base, sh, alpha):
    if alpha is None:
        return _mul(base, sh)
    return _mul(base, sh, alpha)


def _draw_face(painter, rec, colors):
    mat, pts, sh = rec['mat'], rec['pts'], rec['shade']
    if rec.get('rgb'):
        base = QColor(rec['rgb'])
    elif mat == 'ridge' and (rec.get('detail') or '') in ('metal', 'shingles', 'shingle'):
        base = QColor(colors.get('roof', '#888888'))     # ridge cap = roof material (owner rule)
    else:
        base = QColor(colors.get(mat, '#888888'))
    membrane = ((mat == 'roof' and low_slope_membrane(rec.get('verts'), rec.get('detail')))
                or (mat == 'ridge' and low_slope_cap(rec, rec.get('detail'))))
    if membrane:
        base = QColor(MEMBRANE_COLOR)            # Colonial walk bug 6: no shingle courses
    # A dim face used to pull white siding down to gray. Course shadows
    # carry the relief, so the field color stays close to the swatch.
    if mat in ('wall_ext', 'gable', 'shutter', 'rail'):
        sh = 0.74 + 0.26 * min(1.0, max(0.0, (sh - 0.30) / 0.76))
    stage = rec.get('stage') or 'furnished'
    if stage in ('sheathing', 'exterior', 'drywall') and mat == 'floor':
        base = QColor('#c9a66b')
    style, ghost = _face_style(rec)
    alpha = None
    if style == 'lines':
        base = QColor('#f4f1ea')
        sh = 1.0
    elif style == 'clay' and mat != 'glass':
        base = QColor('#c8bba8')
    if ghost > 0.0 and mat in ('wall_ext', 'wall_int', 'trim'):
        alpha = int(round(255 * (1.0 - 0.70 * min(1.0, ghost))))
    if (stage == 'sheathing' and mat in ('wall_ext', 'gable', 'roof')
            and style == 'shaded' and ghost <= 0.0):
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(_mul(QColor('#d8b56a'), sh)))
        painter.drawPolygon(QPolygonF(pts))
        _overlay_face(painter, rec, QPolygonF(pts))
        return
    if mat == 'glass':
        _draw_glass(painter, pts, _mul(base, sh), colors)
        _overlay_face(painter, rec, QPolygonF(pts))
        return
    poly = QPolygonF(pts)
    if mat in ('wall_ext', 'gable'):
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(_tone(base, sh, alpha)))
        painter.drawPolygon(poly)
        if style == 'shaded' and ghost <= 0.0:
            _draw_siding(painter, rec, base, sh, colors)
        elif style == 'lines' and mat == 'wall_ext':
            painter.setPen(QPen(QColor(32, 36, 42), 1.15))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolygon(poly)
        _overlay_face(painter, rec, poly)
        return
    if mat == 'shutter':
        painter.setPen(QPen(_mul(base, sh * 0.45), 1.0))
        painter.setBrush(QBrush(_mul(base, sh)))
        painter.drawPolygon(poly)
        if rec.get('detail') and style == 'shaded':
            _draw_shutter_face(painter, rec, base, sh)
        _overlay_face(painter, rec, poly)
        return
    if mat == 'wall_int' and len(pts) == 4 and style != 'lines':
        b = _lerp(pts[0], pts[1], 0.5)
        t = _lerp(pts[3], pts[2], 0.5)
        g = QLinearGradient(b, t)
        if alpha is None:
            g.setColorAt(0.0, _mul(base, sh * 0.68))
            g.setColorAt(0.4, _mul(base, sh * 0.92))
            g.setColorAt(1.0, _mul(base, sh * 1.08))
        else:
            g.setColorAt(0.0, _mul(base, sh * 0.68, alpha))
            g.setColorAt(0.4, _mul(base, sh * 0.92, alpha))
            g.setColorAt(1.0, _mul(base, sh * 1.08, alpha))
        painter.setBrush(QBrush(g))
    else:
        painter.setBrush(QBrush(_tone(base, sh, alpha)))
    # Tiled planes share a normal. A stroke on every tile turns a hip or a
    # gable end into a spiderweb; the fill alone reads as one surface.
    if style == 'lines':
        if mat in _TILED_MATS:
            painter.setPen(Qt.PenStyle.NoPen)
        else:
            painter.setPen(QPen(QColor(32, 36, 42), 1.15))
    elif mat in _TILED_MATS:
        painter.setPen(Qt.PenStyle.NoPen)
    elif mat == 'deck':
        painter.setPen(QPen(_mul(base, sh * 0.32), 1.0))
    else:
        painter.setPen(QPen(_mul(base, sh * 0.45), 0))
    painter.drawPolygon(poly)
    if style == 'shaded' and mat == 'roof' and not membrane and _courses_read(rec['verts']):
        det = rec.get('detail') or ''
        metal = det in ('metal', 'mac_d')
        if metal:
            span = math.dist(rec['verts'][0], rec['verts'][1])
            oc = 9.0 if det == 'mac_d' else 24.0
            cap = 80 if det == 'mac_d' else 48
            n = max(4, min(cap, int(round(span / oc))))
            _bands(painter, pts, n, _mul(base, sh * 0.7), across=False)
        else:
            span = math.dist(rec['verts'][0], rec['verts'][3])
            n = max(8, min(60, int(round(span / 10.0))))
            _bands(painter, pts, n, _mul(base, sh * 0.7), across=True)
    elif rec.get('detail') == 'panel' and len(pts) == 4:
        c = QPointF(sum(p.x() for p in pts) / 4, sum(p.y() for p in pts) / 4)
        inner = [_lerp(c, p, 0.78) for p in pts]
        painter.setBrush(QBrush(_mul(base, sh * 1.18)))
        painter.setPen(QPen(_mul(base, sh * 0.55), 0))
        painter.drawPolygon(QPolygonF(inner))
        painter.drawLine(_lerp(inner[0], inner[3], 0.5), _lerp(inner[1], inner[2], 0.5))
    _overlay_face(painter, rec, poly)


def _draw_hud(painter, w, h, hud, colors):
    painter.setPen(QColor(232, 242, 255, 230))
    ft = QFont('Segoe UI', 11)
    ft.setBold(True)
    painter.setFont(ft)
    painter.drawText(16, 26, hud.get('title', 'DennCad · 3D'))
    painter.setFont(QFont('Segoe UI', 8))
    painter.setPen(QColor(168, 196, 224, 210))
    painter.drawText(16, 44, hud.get('line', ''))
    note = hud.get('note') or ''
    painter.setPen(QPen(QColor(colors.get('trim', '#8fd8ff')), 2))
    if note:
        painter.setPen(QColor(168, 196, 224, 210))
        painter.drawText(16, 60, note)
        painter.setPen(QPen(QColor(colors.get('trim', '#8fd8ff')), 2))
        painter.drawLine(16, 68, 220, 68)
    else:
        painter.drawLine(16, 51, 148, 51)
    size = hud.get('size') or ''
    if size:
        painter.setPen(QColor(200, 214, 228, 220))
        painter.setFont(QFont('Segoe UI', 8))
        painter.drawText(16, h - 14, size)


def _draw_compass(painter, w, h, R):
    """Front of the plan, in screen space. It is the front wall, not a north arrow."""
    direction = R @ np.array([0.0, -1.0, 0.0])
    sx, sy = float(direction[0]), float(-direction[2])
    span = math.hypot(sx, sy) or 1.0
    sx, sy = sx / span, sy / span
    ox, oy = w - 58.0, h - 52.0
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(168, 196, 224, 180), 1))
    painter.drawEllipse(QPointF(ox, oy), 16, 16)
    painter.setPen(QPen(QColor(143, 216, 255, 230), 2))
    painter.drawLine(QPointF(ox, oy), QPointF(ox + sx * 13, oy + sy * 13))
    painter.setPen(QColor(232, 242, 255, 220))
    painter.setFont(QFont('Segoe UI', 7))
    painter.drawText(int(ox - 14), int(oy + 30), 'Front')


def _draw_elev_dims(painter, R, center, f, dist, cx, cy, proj, faces):
    """Overall width and height on an orthographic elevation."""
    if proj != 'ortho':
        return
    pts = [v for fc in faces if fc.get('m') != 'ground' for v in fc.get('v', ())]
    if len(pts) < 2:
        return
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    zs = [p[2] for p in pts]

    def scr(p):
        _cv, sp = _project(R, center, f, dist, cx, cy, p, proj)
        return sp

    origin = scr((0.0, 0.0, 0.0))
    ax = scr((1.0, 0.0, 0.0))
    ay = scr((0.0, 1.0, 0.0))
    az = scr((0.0, 0.0, 1.0))
    use_x = abs(ax.x() - origin.x()) >= abs(ay.x() - origin.x())
    if use_x:
        span = max(xs) - min(xs)
        p0 = scr((min(xs), min(ys), min(zs)))
        p1 = scr((max(xs), min(ys), min(zs)))
    else:
        span = max(ys) - min(ys)
        p0 = scr((min(xs), min(ys), min(zs)))
        p1 = scr((min(xs), max(ys), min(zs)))
    y = max(p0.y(), p1.y()) + 18
    x0, x1 = sorted((p0.x(), p1.x()))
    painter.setFont(QFont('Segoe UI', 8))
    painter.setPen(QPen(QColor(232, 242, 255, 210), 1))
    if abs(x1 - x0) >= 12:
        painter.drawLine(QPointF(x0, y), QPointF(x1, y))
        painter.drawLine(QPointF(x0, y - 4), QPointF(x0, y + 4))
        painter.drawLine(QPointF(x1, y - 4), QPointF(x1, y + 4))
        painter.drawText(int((x0 + x1) / 2 - 24), int(y - 6), _inches_label(span))
    if abs(az.y() - origin.y()) < 0.15:
        return
    hspan = max(zs) - min(zs)
    q0 = scr((min(xs), min(ys), min(zs)))
    q1 = scr((min(xs), min(ys), max(zs)))
    x = min(q0.x(), q1.x()) - 26
    y0, y1 = sorted((q0.y(), q1.y()))
    if abs(y1 - y0) < 12:
        return
    painter.drawLine(QPointF(x, y0), QPointF(x, y1))
    painter.drawLine(QPointF(x - 4, y0), QPointF(x + 4, y0))
    painter.drawLine(QPointF(x - 4, y1), QPointF(x + 4, y1))
    painter.drawText(int(x - 6), int((y0 + y1) / 2), _inches_label(hspan))


def _draw_grid(painter, R, center, f, dist, cx, cy, verts, proj='persp'):
    xs = [v[0] for v in verts]
    ys = [v[1] for v in verts]
    z = verts[0][2] + 0.4
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    step = 120.0
    painter.setPen(QPen(QColor(255, 255, 255, 28), 0))
    x = math.ceil(minx / step) * step
    while x <= maxx:
        _, a = _project(R, center, f, dist, cx, cy, (x, miny, z), proj)
        _, b = _project(R, center, f, dist, cx, cy, (x, maxy, z), proj)
        painter.drawLine(a, b)
        x += step
    y = math.ceil(miny / step) * step
    while y <= maxy:
        _, a = _project(R, center, f, dist, cx, cy, (minx, y, z), proj)
        _, b = _project(R, center, f, dist, cx, cy, (maxx, y, z), proj)
        painter.drawLine(a, b)
        y += step


def paint_faces(painter: QPainter, faces, w, h, cam, colors,
                mode='exterior', hud=None, reflect=False, filters=None):
    colors = _palette(colors)
    filters = filters or {}
    explode = float(cam.get('explode', 0) or 0)
    view_proj = cam.get('proj') or 'persp'
    if view_proj not in ('persp', 'ortho'):
        view_proj = 'persp'
    fov = float(cam.get('fov', 1.0) or 1.0)
    if fov < 0.35:
        fov = 0.35
    elif fov > 3.0:
        fov = 3.0
    style = filters.get('style') or 'shaded'
    if style not in ('shaded', 'clay', 'lines'):
        style = 'shaded'
    sky_name = filters.get('sky')
    if style == 'lines' and sky_name not in SKY_LOOKS:
        sky_top, sky_bot = '#f7f5f0', '#e7e2d8'
    elif sky_name in SKY_LOOKS:
        sky_top, sky_bot = SKY_LOOKS[sky_name]
    else:
        sky_top = colors.get('sky_top', '#16202c')
        sky_bot = colors.get('sky_bot', '#33475a')
    sky = QLinearGradient(0, 0, 0, h)
    sky.setColorAt(0.0, QColor(sky_top))
    sky.setColorAt(1.0, QColor(sky_bot))
    painter.fillRect(0, 0, w, h, QBrush(sky))
    glow = QRadialGradient(w * 0.5, h * 0.68, max(w, h) * 0.78)
    glow.setColorAt(0.0, QColor(255, 255, 255, 30))
    glow.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.fillRect(0, 0, w, h, QBrush(glow))

    R = _camera_matrix(cam['az'], cam['el'])
    center = np.asarray(cam['center'], float)
    dist = float(cam.get('dist', 1000.0)) * fov
    focal = cam['scale'] * dist
    cx = w / 2 + cam.get('panx', 0)
    cy = h / 2 + cam.get('pany', 0)
    view_world = R.T @ np.array([0.0, 1.0, 0.0])
    view_right = R.T @ np.array([1.0, 0.0, 0.0])
    show_framing = filters.get('framing', True) or bool(filters.get('framing_ghost'))
    show_fixtures = filters.get('fixtures', True)
    cutaway = bool(filters.get('cutaway'))
    stage = filters.get('stage') or 'furnished'
    rank = _STAGE_RANK.get(stage, 4)
    hour = filters.get('hour', None)
    light = _LIGHT if hour is None else _sun_from_hour(hour)
    edges = bool(filters.get('edges'))
    ghost = float(filters.get('ghost') or 0.0)
    story = int(filters.get('story') or 0)
    section = filters.get('section') or None
    planes = _section_planes(faces, section, explode) if section else []
    top_lift = 1
    if story:
        lifts = [int(fc.get('lift', 1)) for fc in faces
                 if fc.get('m') not in _ROOF_MATS and fc.get('m') != 'ground']
        top_lift = max(lifts) if lifts else 1

    ground, building, base_pts = [], [], []
    interior_skip = interior_hidden(faces, center, view_world) if mode == 'interior' else None
    maxz = 1.0
    for fc in faces:
        mat = fc['m']
        if not _stage_allows(stage_mat(fc), rank, filters.get('framing_ghost'), filters.get('subfloor', True)):
            continue
        if not show_framing and mat in _FRAMING:
            continue
        if not show_fixtures and mat in _FIXTURES:
            continue
        if filters.get('roof_off') and mat in _ROOF_LID:
            continue
        if filters.get('foliage') is False and mat in FOLIAGE_MATS:
            continue                    # Duplex walk bug 6: Foliage off hides plan trees
        lift = fc.get('lift', 1)
        if not _story_keeps(mat, lift, story, top_lift):
            continue
        verts = [_lifted(p, lift, explode) for p in fc['v']]
        cen = np.mean(np.asarray(verts, float), axis=0)
        # A solid outside view keeps the shell closed. Ceilings and joists
        # are huge quads whose centroids sort in front of the roof. Pulling
        # the model apart (explode) or cutting it open brings them back.
        if (mode == 'exterior' and not cutaway and explode < 1.0
                and mat in _INSIDE and rank != 0):
            continue
        if interior_skip is not None and id(fc) in interior_skip:
            continue
        cuts_world = []
        clip_list = []
        if cutaway and mat in _CUT:
            clip_list.append((center, view_right))
        if planes and mat != 'ground':
            clip_list.extend(planes)
        if clip_list:
            verts, cuts_world = _clip_planes(verts, clip_list)
            if len(verts) < 3:
                continue
        n = _normal(verts)
        cvs, pts = [], []
        for p in verts:
            cv, sp = _project(R, center, focal, dist, cx, cy, p, view_proj)
            cvs.append(cv)
            pts.append(sp)
        cuts = []
        for a, b in cuts_world:
            _ca, sa = _project(R, center, focal, dist, cx, cy, a, view_proj)
            _cb, sb = _project(R, center, focal, dist, cx, cy, b, view_proj)
            cuts.append((sa, sb))
        depth = sum(cv[1] for cv in cvs) / len(cvs)
        # The ridge cap sits on the slope. A few inches toward the camera
        # keeps that thin board from sorting under the shingle quad.
        if mat == 'ridge':
            depth -= 8.0
        ndl = abs(float(np.dot(n, light)))
        nfl = max(0.0, float(np.dot(n, _FILL)))
        shade = 0.30 + 0.60 * ndl + 0.16 * nfl
        rgb = fc.get('rgb')
        if mode == 'interior' and mat == 'ceiling' and not rgb:
            rgb = '#f7f4ee'
        rec = {'depth': depth, 'pts': pts, 'mat': mat, 'shade': shade,
               'verts': verts, 'detail': fc.get('detail'), 'rgb': rgb,
               'finish': fc.get('finish'),
               'stage': stage, 'style': style, 'edges': edges,
               'ghost': ghost, 'cuts': cuts, 'pitch': fc.get('pitch')}
        if mat == 'ground':
            ground.append(rec)
        else:
            building.append(rec)
            maxz = max(maxz, max(v[2] for v in verts))
            if mat in ('wall_ext', 'wall_int', 'foundation',
                       'deck', 'deck_frame', 'porch'):
                base_pts += [(v[0], v[1]) for v in verts if v[2] < 2]

    if mode == 'exterior':
        for rec in ground:
            if style == 'lines':
                gb = QColor('#dedad2')
            else:
                gb = QColor(colors.get('ground', '#4b5744'))
            rg = QRadialGradient(w * 0.5, h * 0.6, max(w, h) * 0.85)
            rg.setColorAt(0.0, _mul(gb, 1.18))
            rg.setColorAt(1.0, _mul(gb, 0.5))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(rg))
            painter.drawPolygon(QPolygonF(rec['pts']))
            if rec['verts']:
                _draw_grid(painter, R, center, focal, dist, cx, cy, rec['verts'],
                           view_proj)
        if base_pts:
            _draw_contact_shadow(painter, R, center, focal, dist, cx, cy,
                                 base_pts, light, view_proj)
        if reflect and style != 'lines':
            refl = []
            for rec in building:
                if rec['mat'] in ('floor', 'ceiling', 'foundation'):
                    continue
                proj = [_project(R, center, focal, dist, cx, cy, (vx, vy, -vz),
                                 view_proj)
                        for (vx, vy, vz) in rec['verts']]
                pts = [sp for _cv, sp in proj]
                depth = sum(cv[1] for cv, _sp in proj) / len(proj)
                avgz = sum(v[2] for v in rec['verts']) / len(rec['verts'])
                fade = max(0.10, 1.0 - 0.9 * avgz / maxz)
                refl.append((depth, pts, rec['mat'], rec['shade'] * 0.8,
                             int(80 * fade), rec.get('rgb')))
            refl.sort(key=lambda t: t[0], reverse=True)
            painter.setPen(Qt.PenStyle.NoPen)
            for _d, pts, mat, sh, alpha, rgb in refl:
                col = QColor(rgb) if rgb else QColor(colors.get(mat, '#888888'))
                painter.setBrush(QBrush(_mul(col, sh, alpha)))
                painter.drawPolygon(QPolygonF(pts))

    # One roof quad spans the whole slope, so its centroid sorts behind a
    # near floor tile or wall cap and those paint through the shingles.
    # Draw the shell after the body. Fascia hangs under the eave and sorts
    # with the shell, so it stays a board instead of a row of dashes.
    cap_mats = {'roof', 'gable', 'ridge', 'parapet', 'fascia'}
    if mode == 'interior':
        cap_mats = set(cap_mats) | {'ceiling'}
    body = [r for r in building if r['mat'] not in cap_mats]
    cap = [r for r in building if r['mat'] in cap_mats]
    for group in (body, cap):
        group.sort(key=lambda r: r['depth'], reverse=True)
        for rec in group:
            _draw_face(painter, rec, colors)

    vg = QRadialGradient(w * 0.5, h * 0.5, max(w, h) * 0.75)
    vg.setColorAt(0.0, QColor(0, 0, 0, 0))
    vg.setColorAt(0.80, QColor(0, 0, 0, 0))
    vg.setColorAt(1.0, QColor(0, 0, 0, 120))
    painter.fillRect(0, 0, w, h, QBrush(vg))
    if view_proj == 'ortho':
        _draw_elev_dims(painter, R, center, focal, dist, cx, cy, view_proj, faces)
    if hud:
        _draw_hud(painter, w, h, hud, colors)
        _draw_compass(painter, w, h, R)


def render_model_png(faces, path, w=960, h=680, az=0.85, el=0.58,
                     colors=None, mode='exterior', hud=None, reflect=True,
                     filters=None, explode=0.0):
    colors = colors or COLOR_PRESETS[DEFAULT_PRESET]
    img = QImage(w, h, QImage.Format.Format_RGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    center, diag = _model_bounds(faces, explode)
    cam = {'az': az, 'el': el, 'center': center, 'scale': 0.60 * min(w, h) / diag,
           'dist': 2.6 * diag, 'panx': 0, 'pany': 0, 'explode': explode}
    paint_faces(p, faces, w, h, cam, colors, mode=mode, hud=hud,
                reflect=reflect, filters=filters)
    p.end()
    img.save(path)
    return path


_STORY_ITEM_TYPES = {
    'room', 'wall', 'door', 'cased_opening', 'window', 'post', 'joist_fill', 'roof',
    'fixture', 'shape',
}


def story_count_from_items(items) -> int:
    """Distinct plan stories actually present.

    A missing _story is the 1st floor. Basement counts only when an item
    carries _story 0. This is not max(story)+1 and ignores 3D roof lifts.
    """
    found = set()
    for d in items or ():
        typ = d.get('type')
        if typ not in _STORY_ITEM_TYPES:
            kids = d.get('children')
            if kids:
                found.update(_stories_in_items(kids))
            continue
        found.add(_item_story(d, 1))
        kids = d.get('children')
        if kids:
            found.update(_stories_in_items(kids))
    return max(1, len(found))


def _stories_in_items(items):
    found = set()
    for d in items or ():
        typ = d.get('type')
        if typ in _STORY_ITEM_TYPES:
            found.add(_item_story(d, 1))
        kids = d.get('children')
        if kids:
            found.update(_stories_in_items(kids))
    return found


def _storey_count(faces=None, items=None) -> int:
    """Storeys shown in the 3D header.

    Prefer the plan items: count distinct stories, and count a basement
    only if _story 0 items exist. A two-storey plan (1st + 2nd) is 2, not
    3, even when roof framing uses a higher lift.
    """
    if items is not None:
        return story_count_from_items(items)
    # Face fallback (no items): unique wall/floor lifts, never max(lift)+1.
    count_mats = ('wall', 'wall_ext', 'wall_int', 'siding', 'floor', 'ceiling')
    lifts = set()
    has_basement = False
    for f in faces or ():
        m = f.get('m')
        if m not in count_mats:
            continue
        lift = int(f.get('lift', 1) or 0)
        zs = [pt[2] for pt in f.get('v') or ()]
        if zs and min(zs) < -12.0 and lift == 0:
            has_basement = True
            continue
        if lift >= 1:
            lifts.add(lift)
    n = len(lifts)
    if has_basement:
        n += 1
    return max(1, n)


class Viewer3DWidget(QWidget):
    """Orbit, zoom, pan, and optional walk.

    A right-click with no drag asks the window for its menu. A right-drag
    still pans.
    """

    menu_requested = Signal(QPoint)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(640, 460)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._init_state()

    def _init_state(self):
        """View state of a just-built viewer (also used to recycle one)."""
        self._faces: list[dict] = []
        self._story_items: list[dict] = []
        self._colors = dict(COLOR_PRESETS[DEFAULT_PRESET])
        self._siding_id = DEFAULT_SIDING
        self._wall_hex = None
        self._wall_label = ''
        self._shutter_style = 'louver'
        self._shutter_hex = None
        self._deck_side = 'none'
        self._deck_depth_ft = 12.0
        self._mode = 'exterior'
        self._reflect = True
        self._preset_name = DEFAULT_PRESET
        self._roof_style = 'gable'
        self._foundation = 'Slab'
        self._cutaway = False
        self._framing = True
        self._subfloor = True             # session-only view option: sub-floor installed (default yes)
        self._framing_ghost = False       # Phase 1: framing stays visible (ghosted walls) at every stage
        self._deck_look = None            # (kind, hex): deck surface look, session only
        self._fixtures = True
        self._stage = 'furnished'
        self._walk = False
        self._roof_off = False
        self._style = 'shaded'
        self._edges = False
        self._ghost = 0.0
        self._hour = None
        self._story = 0
        self._sky = None
        self._section = None
        self._scenes = []
        self._cam = {'az': 0.85, 'el': 0.58, 'center': np.zeros(3),
                     'scale': 1.0, 'dist': 1000.0, 'panx': 0.0, 'pany': 0.0,
                     'explode': 0.0, 'proj': 'persp', 'fov': 1.0}
        self._last = None
        self._press = None
        self._btn = None
        self._dragged = False

    def set_model(self, faces, reset=True, items=None):
        mats = {fc.get('m') for fc in (faces or ())}
        self._warmup_only = (
            bool(faces)
            and not items
            and (
                any(isinstance(fc, dict) and fc.get('_warmup') for fc in faces)
                or (len(faces) <= 2 and mats <= {'ground', 'wall_ext', 'wall_int', 'wall'})
            ))
        self._faces = faces
        if items is not None:
            self._story_items = list(items)
        if reset:
            self.reset_view()
        else:
            self.update()

    def set_story_items(self, items):
        self._story_items = list(items or ())
        self.update()

    def front_az(self) -> float:
        """Barndo walk bug 3: the preset turn for this drawing's front entry."""
        try:
            return front_azimuth(getattr(self, '_story_items', None) or ())
        except Exception:
            _crash_log.note_swallowed('viewer3d.Viewer3DWidget.front_az')
            return 0.0

    def _view_was_reset(self):
        """Barndo walk bug 4: the camera went back to Corner; the window's View list
        follows (it kept showing Rear / Front after a reopen)."""
        cb = getattr(self, 'on_view_reset', None)
        if cb is not None:
            try:
                cb()
            except RuntimeError:
                pass

    def set_colors(self, colors):
        self._colors = dict(colors)
        self.update()

    def set_siding(self, sid):
        self._siding_id = sid if sid in SIDING_BY_ID else DEFAULT_SIDING
        self.update()

    def set_wall_color(self, hex_or_none, label=''):
        self._wall_hex = hex_or_none or None
        self._wall_label = label or ''
        self.update()

    def set_trim_color(self, hex_or_none):
        """Owner t929u: trim colour (corner trim, J-mold, base band), separate
        from the siding colour. None follows the colour preset."""
        self._trim_hex = hex_or_none or None
        self.update()

    def set_shutter_style(self, style):
        self._shutter_style = style if style in SHUTTER_LABEL or style == 'none' else 'none'
        self.update()

    def set_shutter_color(self, hex_or_none):
        self._shutter_hex = hex_or_none or None
        self.update()

    def set_deck(self, side, depth_ft):
        self._deck_side = side if side in ('front', 'rear', 'left', 'right') else 'none'
        try:
            self._deck_depth_ft = float(depth_ft)
        except (TypeError, ValueError):
            self._deck_depth_ft = 12.0
        self.update()

    def _paint_colors(self):
        c = dict(self._colors)
        if self._wall_hex:
            c['wall_ext'] = self._wall_hex
        if getattr(self, '_trim_hex', None):
            c['trim'] = self._trim_hex
            c['fascia'] = self._trim_hex   # eave + rake fascia follow the trim
        c['gable'] = c.get('wall_ext', c.get('gable', '#e4e0d6'))
        if self._shutter_hex:
            c['shutter'] = self._shutter_hex
        else:
            c['shutter'] = _auto_shutter_hex(c.get('wall_ext', '#ece8de'))
        c['_siding'] = self._siding_id
        return c

    def set_mode(self, mode):
        self._mode = mode
        self.update()

    def set_preset_name(self, name):
        self._preset_name = name
        self.update()

    def set_roof_style(self, style):
        self._roof_style = style

    def set_foundation_name(self, name):
        self._foundation = name
        self.update()

    def set_view(self, az, el):
        self._cam['az'] = az
        self._cam['el'] = el
        self._cam['proj'] = 'persp'
        self.update()

    def set_elevation(self, name):
        spec = ELEVATION_VIEWS.get(name)
        if not spec:
            return
        proj, az, el = spec
        if name != 'Plan':
            az = az + self.front_az()          # Barndo walk bug 3
        self._cam['proj'] = proj
        self._cam['az'] = az
        self._cam['el'] = el
        self._cam['panx'] = 0.0
        self._cam['pany'] = 0.0
        self.update()

    def set_style(self, style):
        self._style = style if style in ('shaded', 'clay', 'lines') else 'shaded'
        self.update()

    def set_edges(self, on):
        self._edges = bool(on)
        self.update()

    def set_ghost(self, amount):
        self._ghost = max(0.0, min(1.0, float(amount or 0.0)))
        self.update()

    def set_hour(self, hour):
        self._hour = None if hour is None else float(hour) % 24.0
        self.update()

    def set_story(self, story):
        try:
            self._story = int(story or 0)
        except (TypeError, ValueError):
            self._story = 0
        self.update()

    def set_sky(self, name):
        self._sky = name if name in SKY_LOOKS else None
        self.update()

    def set_section(self, section):
        if isinstance(section, dict) and section:
            self._section = dict(section)
        else:
            self._section = None
        self.update()

    def set_perspective(self, amount):
        try:
            fov = float(amount)
        except (TypeError, ValueError):
            fov = 1.0
        self._cam['fov'] = max(0.35, min(3.0, fov))
        self.update()

    def remember_scene(self):
        """Keep the camera and the display. Eight scenes, then the oldest drops."""
        if len(self._scenes) >= 8:
            self._scenes.pop(0)
            for i, sc in enumerate(self._scenes):
                sc['name'] = f'Scene {i + 1}'
        name = f'Scene {len(self._scenes) + 1}'
        self._scenes.append({
            'name': name,
            'az': self._cam['az'],
            'el': self._cam['el'],
            'proj': self._cam.get('proj', 'persp'),
            'fov': self._cam.get('fov', 1.0),
            'panx': self._cam.get('panx', 0.0),
            'pany': self._cam.get('pany', 0.0),
            'scale': self._cam.get('scale', 1.0),
            'center': np.array(self._cam['center'], float).copy(),
            'style': self._style,
            'edges': self._edges,
            'ghost': self._ghost,
            'hour': self._hour,
            'story': self._story,
            'sky': self._sky,
            'section': dict(self._section) if self._section else None,
            'cutaway': self._cutaway,
            'reflect': self._reflect,
            'roof_off': self._roof_off,
        })
        return name

    def restore_scene(self, index):
        if index < 0 or index >= len(self._scenes):
            return
        sc = self._scenes[index]
        self._cam['az'] = sc['az']
        self._cam['el'] = sc['el']
        self._cam['proj'] = sc['proj']
        self._cam['fov'] = sc['fov']
        self._cam['panx'] = sc['panx']
        self._cam['pany'] = sc['pany']
        self._cam['scale'] = sc['scale']
        self._cam['center'] = np.array(sc['center'], float)
        self._style = sc['style']
        self._edges = sc['edges']
        self._ghost = sc['ghost']
        self._hour = sc['hour']
        self._story = sc['story']
        self._sky = sc['sky']
        self._section = dict(sc['section']) if sc.get('section') else None
        self._cutaway = sc['cutaway']
        self._reflect = sc['reflect']
        self._roof_off = bool(sc.get('roof_off'))
        self.update()

    def set_reflection(self, on):
        self._reflect = bool(on)
        self.update()

    def set_cutaway(self, on):
        self._cutaway = bool(on)
        self.update()

    def stage_changed_hook(self):
        pass

    def set_framing(self, on):
        self._framing = bool(on)
        self.update()

    def set_fixtures(self, on):
        self._fixtures = bool(on)
        self.update()

    def set_framing_ghost(self, on):
        self._framing_ghost = bool(on)
        self.update()

    def set_subfloor(self, on):
        self._subfloor = bool(on)
        self.update()

    def set_selection(self, mats=()):
        """Tint the faces of these materials (the picked roof / floor framing / stair). View only."""
        mats = tuple(sorted(mats or ()))
        if mats != tuple(getattr(self, '_sel_mats', ())):
            self._sel_mats = mats
            self.update()

    def set_deck_look(self, kind=None, hexv=None):
        """Deck surface: None = the plan's default, or ('pt'|'cedar'|'redwood'|'compg'|'comps', hex)."""
        self._deck_look = (str(kind), str(hexv)) if kind else None
        self.update()

    def set_stage(self, stage):
        self._stage = stage if stage in _STAGE_RANK else 'furnished'
        self.stage_changed_hook()
        self.update()

    def set_explode(self, inches):
        self._cam['explode'] = max(0.0, float(inches))
        self.update()

    def set_roof_off(self, on):
        """Drop the roof and the ceiling so the floor plan shows at every stage."""
        self._roof_off = bool(on)
        self.update()

    def set_walk(self, on):
        self._walk = bool(on)
        if on:
            self.setFocus()
        self.update()

    def _filters(self):
        gh = bool(getattr(self, '_framing_ghost', False))
        return {'cutaway': self._cutaway, 'framing': self._framing or gh,
                'framing_ghost': gh, 'subfloor': bool(getattr(self, '_subfloor', True)), 'sel_mats': tuple(getattr(self, '_sel_mats', ())), 'deck_look': getattr(self, '_deck_look', None),
                'fixtures': self._fixtures, 'stage': self._stage,
                'style': self._style, 'edges': self._edges,
                'ghost': max(self._ghost, 0.62) if gh else self._ghost,
                'hour': self._hour, 'story': self._story, 'sky': self._sky,
                'section': self._section, 'roof_off': self._roof_off,
                'foliage': foliage_on()}

    def _hud(self):
        levels = _storey_count(self._faces, getattr(self, '_story_items', None) or None)
        mode = 'Interior' if self._mode == 'interior' else 'Exterior'
        if self._cutaway:
            mode += ' · cutaway'
        if self._roof_off:
            mode += ' · roof off'
        if self._cam.get('proj') == 'ortho':
            mode += ' · ortho'
        if self._style == 'clay':
            mode += ' · clay'
        elif self._style == 'lines':
            mode += ' · hidden line'
        if self._section:
            mode += ' · section'
        if self._hour is not None:
            mode += f" · sun {int(round(self._hour))}:00"
        siding = SIDING_BY_ID.get(self._siding_id, SIDING_BY_ID[DEFAULT_SIDING])
        head = self._wall_label or self._preset_name
        shutter = SHUTTER_LABEL.get(self._shutter_style, '')
        shutter_bit = f"  ·  {shutter}" if shutter else ''
        deck_bit = ''
        if self._deck_side in ('front', 'rear', 'left', 'right'):
            deck_bit = f"  ·  {self._deck_side.title()} deck {self._deck_depth_ft:g} ft"
        stage_name = next((label for label, key in BUILD_STAGES
                           if key == self._stage), 'Furnished')
        note = ''
        if self._roof_style == 'hip':
            pitches = set()
            for f in self._faces:
                if f.get('m') != 'roof' or f.get('pitch') is None:
                    continue
                pitches.add(round(float(f['pitch']), 2))
            if len(pitches) > 1:
                note = 'This roof uses more than one pitch.'
        return {
            'title': 'DennCad · 3D',
            'preset': self._preset_name,
            'roof': self._roof_style,
            'mode': mode,
            'note': note,
            'size': _bounds_label(self._faces),
            'line': (f"{head}  ·  {siding['label']}{shutter_bit}{deck_bit}  ·  "
                     f"{self._roof_style} roof  ·  {self._foundation}  ·  "
                     f"{levels} storey{'' if levels == 1 else 's'}  ·  "
                     f"{stage_name}  ·  {mode}"),
        }

    def save_png(self, path, supersample=2):
        """Save Image writes the picture on screen: same renderer, camera, toggles and
        size (QB-A02 / QB-A13).  Only when the view cannot be grabbed does it fall back
        to the painter, then scaled back to the view's size."""
        img = self._screen_image(supersample)
        if img is None or img.isNull():
            img = self._painter_image(supersample)
        return bool(img is not None and not img.isNull() and img.save(path))

    def _view_px(self):
        dpr = float(self.devicePixelRatioF() or 1.0)
        return max(1, int(round(self.width() * dpr))), max(1, int(round(self.height() * dpr)))

    def _screen_image(self, supersample=1):
        """The widget exactly as drawn on screen (children included), or None."""
        try:
            pm = self.grab()
        except Exception:
            _crash_log.note_swallowed('viewer3d.Viewer3DWidget._screen_image')
            return None
        if pm is None or pm.isNull():
            return None
        return pm.toImage().convertToFormat(QImage.Format.Format_RGB32)

    def _painter_image(self, supersample=2):
        supersample = max(1, int(supersample or 1))
        w = max(1, self.width()) * supersample
        h = max(1, self.height()) * supersample
        img = QImage(w, h, QImage.Format.Format_RGB32)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cam = dict(self._cam)
        cam['scale'] *= supersample
        cam['panx'] = cam.get('panx', 0) * supersample
        cam['pany'] = cam.get('pany', 0) * supersample
        paint_faces(p, self._faces, w, h, cam, self._paint_colors(),
                    mode=self._mode, hud=self._hud(), reflect=self._reflect,
                    filters=self._filters())
        p.end()
        if supersample > 1:
            vw, vh = self._view_px()
            img = img.scaled(vw, vh, Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        return img

    def reset_view(self):
        w = max(1, self.width())
        hh = max(1, self.height())
        center, diag = _model_bounds(self._faces, self._cam.get('explode', 0))
        self._cam.update({'az': camera_view('Corner', self.front_az())[0], 'el': 0.58,
                          'center': center,
                          'scale': 0.60 * min(w, hh) / diag, 'dist': 2.6 * diag,
                          'panx': 0.0, 'pany': 0.0, 'proj': 'persp', 'fov': 1.0})
        self.update()
        self._view_was_reset()

    def _paint_view_chrome(self, painter):
        """Compass, sizes, and the corner shade over a depth-buffer picture."""
        w, h = self.width(), self.height()
        vg = QRadialGradient(w * 0.5, h * 0.5, max(w, h) * 0.75)
        vg.setColorAt(0.0, QColor(0, 0, 0, 0))
        vg.setColorAt(0.80, QColor(0, 0, 0, 0))
        vg.setColorAt(1.0, QColor(0, 0, 0, 120))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(vg))
        painter.drawRect(self.rect())
        cam = self._cam
        fov = float(cam.get('fov', 1.0) or 1.0)
        if fov < 0.35:
            fov = 0.35
        elif fov > 3.0:
            fov = 3.0
        R = _camera_matrix(cam['az'], cam['el'])
        center = np.asarray(cam['center'], float)
        dist = float(cam.get('dist', 1000.0)) * fov
        focal = cam['scale'] * dist
        cx = w / 2 + cam.get('panx', 0)
        cy = h / 2 + cam.get('pany', 0)
        proj = cam.get('proj') or 'persp'
        if proj == 'ortho':
            _draw_elev_dims(painter, R, center, focal, dist, cx, cy, proj,
                            self._faces)
        _draw_hud(painter, w, h, self._hud(), _palette(self._paint_colors()))
        _draw_compass(painter, w, h, R)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._faces:
            img = None
            try:
                from viewer3d_gl import render_image
                img = render_image(
                    self._faces, self.width(), self.height(),
                    float(self.devicePixelRatioF()),
                    self._cam, self._paint_colors(),
                    mode=self._mode, reflect=self._reflect,
                    filters=self._filters())
            except Exception:
                _crash_log.note_swallowed('viewer3d.Viewer3DWidget.paintEvent')
                img = None
            if img is not None and not img.isNull():
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                p.drawImage(self.rect(), img)
                self._paint_view_chrome(p)
            else:
                paint_faces(p, self._faces, self.width(), self.height(),
                            self._cam, self._paint_colors(), mode=self._mode,
                            hud=self._hud(), reflect=self._reflect,
                            filters=self._filters())
        else:
            p.fillRect(self.rect(), QColor('#0e1116'))
            p.setPen(QColor('#889'))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                       'Nothing to show.\nDraw or load a floor plan, then open 3D.')
        p.end()

    def mousePressEvent(self, e):
        self._last = e.position()
        self._press = e.position()
        self._btn = e.button()
        self._dragged = False
        self.setFocus()

    def mouseMoveEvent(self, e):
        if self._last is None or self._press is None:
            return
        # A short right-click is the menu. Panning starts after a small drag.
        if self._btn == Qt.MouseButton.RightButton and not self._dragged:
            moved = math.hypot(e.position().x() - self._press.x(),
                               e.position().y() - self._press.y())
            if moved < 5:
                return
        dx = e.position().x() - self._last.x()
        dy = e.position().y() - self._last.y()
        self._last = e.position()
        self._dragged = True
        if self._btn == Qt.MouseButton.LeftButton:
            k = self._orbit_rate()
            self._cam['az'] += dx * k * getattr(self, 'ORBIT_SIGN', 1.0)
            self._cam['el'] = max(self._min_elev(), min(ELEV_LIMIT, self._cam['el'] + dy * k))
        else:
            self._cam['panx'] += dx
            self._cam['pany'] += dy
        self.update()

    # Orbit speed, radians per screen (logical) pixel. Tudor walk bug 8: 0.015 x the
    # display scale turned about 150 degrees for a 90 px drag on a scaled monitor; a CAD
    # feel is about 0.45 degrees per pixel (90 px ~ 40 degrees) on every monitor.
    ORBIT_RAD_PER_PX = math.radians(0.45)

    def _orbit_rate(self):
        return self.ORBIT_RAD_PER_PX

    def mouseReleaseEvent(self, e):
        show_menu = (
            self._btn == Qt.MouseButton.RightButton and not self._dragged
        )
        was_drag = bool(self._dragged)
        pos = e.globalPosition().toPoint()
        self._last = None
        self._press = None
        self._btn = None
        self._dragged = False
        if was_drag and (self._mode == 'interior' or self._cutaway):
            self.update()                  # the held cut view rebuilds once, now (CQ-22)
        if show_menu:
            self.menu_requested.emit(pos)

    def _cut_cam_key(self):
        """Camera part of the scene key in Interior / Cutaway views, where the cut follows the
        camera. While an orbit / pan drag is live the key holds the value from the drag's start,
        so the scene is rebuilt once on release instead of on almost every frame (CQ-22)."""
        cam = self._cam
        cur = (round(float(cam['az']), 2), round(float(cam['el']), 2),
               tuple(np.round(np.asarray(cam['center'], float), 0).tolist()))
        held = getattr(self, '_cut_key_held', None)
        if getattr(self, '_press', None) is not None and getattr(self, '_dragged', False) and held is not None:
            return held
        self._cut_key_held = cur
        return cur

    def wheelEvent(self, e):
        steps = wheel_zoom_delta(e)
        if not steps:
            e.ignore()
            return
        e.accept()
        self._zoom_by(1.0015 ** steps)
        self.update()

    # Orbit / zoom limits (QB-A11, QB-A12), from this model's own size and grade.
    EYE_OVER_GRADE_IN = 12.0
    MAX_FOV_DEG = 75.0
    MAX_ZOOM_X_FIT = 20.0

    def _grade_z(self):
        faces = self._faces or ()
        key = (id(faces), len(faces))
        if getattr(self, '_grade_key', None) != key:
            gz = [max(p[2] for p in fc['v']) for fc in faces if fc.get('m') == 'ground' and fc.get('v')]
            if not gz:
                gz = [min(p[2] for p in fc['v']) for fc in faces if fc.get('v')]
            self._grade_key, self._grade_val = key, (max(gz) if gz else 0.0)
        return self._grade_val

    def _min_elev(self):
        """Lowest orbit elevation that keeps the eye above the grade.  A section view is
        the deliberate way under the ground and keeps the old free range."""
        try:
            if self._filters().get('section'):
                return -1.5
        except Exception:
            _crash_log.note_swallowed('viewer3d.Viewer3DWidget._min_elev')
        cam = self._cam
        fovm = max(0.35, min(3.0, float(cam.get('fov', 1.0) or 1.0)))
        dist = float(cam.get('dist', 1000.0) or 1000.0) * fovm
        tz = float(np.asarray(cam.get('center', (0.0, 0.0, 0.0)), float)[2])
        # eye_z = target_z + sin(el) * dist (camera above when el > 0).
        s = (self._grade_z() + self.EYE_OVER_GRADE_IN - tz) / max(dist, 1e-6)
        return max(-1.5, math.asin(max(-1.0, min(1.0, s))))

    def _zoom_range(self):
        """(min, max) camera scale: never wider than MAX_FOV_DEG, never closer than
        MAX_ZOOM_X_FIT times the Reset View fit."""
        cam = self._cam
        w, h = max(1, self.width()), max(1, self.height())
        fovm = max(0.35, min(3.0, float(cam.get('fov', 1.0) or 1.0)))
        raw = float(cam.get('dist', 1000.0) or 1000.0)
        lo = (h / 2.0) / (raw * fovm * math.tan(math.radians(self.MAX_FOV_DEG / 2.0)))
        fit = 0.60 * min(w, h) * 2.6 / raw          # reset_view: scale 0.6*min/diag, dist 2.6*diag
        return lo, max(lo, fit * self.MAX_ZOOM_X_FIT)

    def _zoom_by(self, f):
        """Multiply the zoom by f inside the limits; returns the factor applied."""
        old = float(self._cam.get('scale', 1.0) or 1.0)
        lo, hi = self._zoom_range()
        new = old * f
        if f < 1.0:
            new = max(new, min(old, lo))
        elif f > 1.0:
            new = min(new, max(old, hi))
        self._cam['scale'] = new
        return new / old if old else 1.0

    def keyPressEvent(self, e):
        if not self._walk:
            super().keyPressEvent(e)
            return
        key = e.key()
        R = _camera_matrix(self._cam['az'], self._cam['el'])
        fwd = R.T @ np.array([0.0, 1.0, 0.0])
        right = R.T @ np.array([1.0, 0.0, 0.0])
        fwd[2] = 0.0
        right[2] = 0.0
        fn = float(np.linalg.norm(fwd)) or 1.0
        rn = float(np.linalg.norm(right)) or 1.0
        fwd, right = fwd / fn, right / rn
        step = 72.0 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 36.0
        move = np.zeros(3)
        if key == Qt.Key.Key_W:
            move += fwd * step
        elif key == Qt.Key.Key_S:
            move -= fwd * step
        elif key == Qt.Key.Key_D:
            move += right * step
        elif key == Qt.Key.Key_A:
            move -= right * step
        elif key == Qt.Key.Key_Q:
            move += np.array([0.0, 0.0, step * 0.5])
        elif key == Qt.Key.Key_E:
            move -= np.array([0.0, 0.0, step * 0.5])
        else:
            super().keyPressEvent(e)
            return
        self._cam['center'] = np.asarray(self._cam['center'], float) + move
        self.update()


_BASE_VIEW_KEYS = None


def _base_view_keys(parent=None):
    """Attribute names a plain Viewer3DWidget sets up: the view state every renderer shares."""
    global _BASE_VIEW_KEYS
    if _BASE_VIEW_KEYS is None:
        w = Viewer3DWidget(parent)
        _BASE_VIEW_KEYS = frozenset(vars(w))
        w.hide()
        w.deleteLater()
    return _BASE_VIEW_KEYS


RENDERER_ENV = 'DENNCAD_RENDERER'


def renderer_override():
    """'denngl' | 'quick' | 'classic' from DENNCAD_RENDERER, else None."""
    v = os.environ.get(RENDERER_ENV, '').strip().lower()
    return v if v in ('denngl', 'quick', 'classic') else None


def effective_renderer(renderer):
    """The renderer a 3D window should use: the env override wins."""
    r = renderer_override() or str(renderer or 'quick').lower()
    return r if r in ('denngl', 'quick', 'classic') else 'quick'


ROOF_PICK_PARTS = ('roof', 'ridge')    # pick parts that mean "the roof" (Phase 2)


def roof_edit_available(host):
    """The roof can be edited from 3D: the host has the write-back and shows the Roof-page rows
    (pole barns and plans with no roof hide them)."""
    if host is None or not hasattr(host, '_est_set_roof_edit'):
        return False
    for row in ('_est_pitch_row', '_est_overhang_row'):
        w = getattr(host, row, None)
        if w is None or w.isHidden():
            return False
    return True


def roof_properties_dialog(parent, host):
    """Pitch (Roof-page list) and eave overhang (inches). OK applies through the host's
    ``_est_set_roof_edit``: one undo step. Returns the (not yet shown) dialog."""
    from PySide6.QtWidgets import QDialogButtonBox, QFormLayout
    dlg = QDialog(parent)
    dlg.setWindowTitle('Roof properties')
    form = QFormLayout(dlg)
    pitch = QComboBox()
    src = host._est_pitch
    for i in range(src.count()):
        pitch.addItem(src.itemText(i))
    pitch.setCurrentText(src.currentText())
    oh = QSpinBox()
    oh.setRange(host._est_rafter_overhang.minimum(), host._est_rafter_overhang.maximum())
    oh.setSuffix(' in')
    oh.setValue(int(host._est_rafter_overhang.value()))
    form.addRow('Pitch (rise / 12):', pitch)
    form.addRow('Eave overhang:', oh)
    note = QLabel('Changes the Roof page; the estimate follows. One undo step.')
    note.setStyleSheet('color:#8aa; font-size:8pt;')
    form.addRow(note)
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    form.addRow(bb)
    dlg._pitch, dlg._overhang, dlg._buttons = pitch, oh, bb

    def _apply():
        host._est_set_roof_edit(pitch=int(pitch.currentText().split('/')[0]),
                                overhang_in=oh.value())
        dlg.accept()

    bb.accepted.connect(_apply)
    bb.rejected.connect(dlg.reject)
    return dlg


# -- Phase 2 slice 2: floor framing and stairs ---------------------------------------------------
FLOOR_PICK_PARTS = ('joist', 'tji_flange', 'tji_web', 'osb_rim', 'lvl', 'floor')
SEL_TINT = {
    'roof': ('m:roof', 'm:ridge'),
    'floor': tuple('m:' + m for m in FLOOR_PICK_PARTS),
}


def floor_edit_available(host):
    """A framed floor can be edited from 3D: enclosed building on a framed foundation (Floor system,
    Crawl space on the Materials page) or a deck (Joist size)."""
    if host is None or not hasattr(host, '_est_set_floor_edit'):
        return False
    fs = getattr(host, '_est_floor_system_row', None)
    js = getattr(host, '_est_joist_sz_row', None)
    fdn = ''
    try:
        fdn = host._est_foundation.currentText()
    except Exception:
        _crash_log.note_swallowed('viewer3d.floor_edit_available')
        pass
    enclosed = fs is not None and not fs.isHidden() and not fdn.startswith('Concrete Pad')
    deck = js is not None and not js.isHidden()
    return bool(enclosed or deck)


def stair_pick_item(host, item, part):
    """The drawing item behind a picked stair, or None: a stair fixture, or a door whose exterior access has a flight."""
    if host is None or item is None:
        return None
    if part == 'fixture' and hasattr(host, '_fix_set_size'):
        ft = str(getattr(item, '_ftype', None) or getattr(item, 'fixture_type', '') or '').lower()
        return item if ft.startswith('stairs') else None
    if part == 'door_access' and hasattr(host, '_door_access_apply'):
        acc = getattr(item, 'access', None) or {}
        if acc.get('access', 'none') != 'none' and acc.get('stair_dir', 'out') != 'none':
            return item
    return None


def sel_tint_for(kind, item=None, uid=None):
    """Selection-tint tokens for scene3d (face material 'm:<mat>' or one item's faces 'u:<uid>:<part>')."""
    if kind in SEL_TINT:
        return SEL_TINT[kind]
    if kind == 'stair' and uid is not None:
        return ('u:%s:fixture' % uid, 'u:%s:door_access' % uid)
    return ()


def _props_dialog(parent, title, note, apply):
    from PySide6.QtWidgets import QDialogButtonBox, QFormLayout
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    form = QFormLayout(dlg)
    dlg._form = form
    n = QLabel(note)
    n.setWordWrap(True)
    n.setStyleSheet('color:#8aa; font-size:8pt;')
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    dlg._buttons, dlg._note = bb, n

    def _finish():
        form.addRow(n)
        form.addRow(bb)

    dlg._finish = _finish
    bb.accepted.connect(lambda: (apply(), dlg.accept()))
    bb.rejected.connect(dlg.reject)
    return dlg


def floor_properties_dialog(parent, host):
    """Floor system (joist size, spacing, rim), crawl-space height, deck joist size: whatever the
    Materials page shows for this plan. OK applies through ``_est_set_floor_edit`` (one undo step)."""
    from PySide6.QtWidgets import QDoubleSpinBox
    f = {}

    def _apply():
        kw = {}
        if 'fs' in f:
            kw['floor_system'] = f['fs'].currentData()
        if 'crawl' in f:
            kw['crawl_ht'] = f['crawl'].value()
        if 'joist' in f:
            kw['joist_size'] = f['joist'].currentText()
        host._est_set_floor_edit(**kw)

    dlg = _props_dialog(parent, 'Floor properties',
                        'Changes the Materials page (floor system, crawl space, joist size); the estimate follows. '
                        'One undo step. Joist depth and spacing come from the floor system; drawn joist sections '
                        'and per-door deck frames are edited in 2D / the door panel.', _apply)
    fs_row = getattr(host, '_est_floor_system_row', None)
    if fs_row is not None and not fs_row.isHidden():
        c = QComboBox()
        src = host._est_floor_system
        for i in range(src.count()):
            c.addItem(src.itemText(i), src.itemData(i))
        c.setCurrentIndex(max(0, c.findData(src.currentData())))
        f['fs'] = c
        dlg._form.addRow('Floor system:', c)
    cr = getattr(host, '_est_crawl_row', None)
    if cr is not None and not cr.isHidden() and 'fs' in f:
        s = QDoubleSpinBox()
        src = host._est_crawl_ht
        s.setRange(src.minimum(), src.maximum())
        s.setDecimals(0)
        s.setSingleStep(src.singleStep())
        s.setSuffix(' in')
        s.setValue(src.value())
        f['crawl'] = s
        dlg._form.addRow('Floor height above grade (crawl space):', s)
    jr = getattr(host, '_est_joist_sz_row', None)
    if jr is not None and not jr.isHidden():
        c = QComboBox()
        src = host._est_joist_sz
        for i in range(src.count()):
            c.addItem(src.itemText(i))
        c.setCurrentText(src.currentText())
        f['joist'] = c
        dlg._form.addRow('Deck joist size:', c)
    dlg._fields = f
    dlg._finish()
    return dlg


def stairs_properties_dialog(parent, host, item, part):
    """Stairs: a door's exterior-access flight (risers, tread, width, stringers, platform elevation,
    all 0 = Auto) or a stair fixture (width, length). Written back as one undo step."""
    from PySide6.QtWidgets import QDoubleSpinBox
    f = {}
    if part == 'door_access':
        def _apply():
            ch = {'stair_n': int(f['n'].value()), 'stair_tread': float(f['tread'].value()),
                  'stair_w': float(f['w'].value()), 'stair_stringers': int(f['str'].value()),
                  'access_h': float(f['h'].value())}
            host._door_access_apply(item, ch, 'Edit stairs')
        dlg = _props_dialog(parent, 'Stair properties',
                            'Edits this door\'s exterior-access stairs (same values as the door\'s Exterior access '
                            'panel; 0 = Auto). One undo step.', _apply)
        acc = item.access
        for key, label, lo, hi, dec, auto, suf in (
                ('n', 'Risers:', 0, 30, 0, 'Auto', ''), ('tread', 'Tread depth:', 0, 16, 2, 'Auto (10.5)', ' in'),
                ('w', 'Stair width:', 0, 96, 0, 'Auto (43)', ' in'), ('str', 'Stringers:', 0, 8, 0, 'Auto', ''),
                ('h', 'Platform elevation:', 0, 120, 1, 'From threshold', ' in')):
            s = QDoubleSpinBox()
            s.setRange(lo, hi)
            s.setDecimals(dec)
            s.setSpecialValueText(auto)
            s.setSuffix(suf)
            k = {'n': 'stair_n', 'tread': 'stair_tread', 'w': 'stair_w', 'str': 'stair_stringers',
                 'h': 'access_h'}[key]
            s.setValue(float(acc.get(k, 0) or 0))
            f[key] = s
            dlg._form.addRow(label, s)
    else:
        def _apply():
            host._fix_set_size(item, float(f['w'].value()), float(f['l'].value()))
        dlg = _props_dialog(parent, 'Stair properties',
                            'Width and length of this stair on the plan (same as Properties). Rise and tread '
                            'are not stored on a stair fixture (3D picks them from the wall height). One undo step.',
                            _apply)
        for key, label, v in (('w', 'Width:', item._w), ('l', 'Length (run):', item._h)):
            s = QDoubleSpinBox()
            s.setRange(12, 600)
            s.setDecimals(0)
            s.setSuffix(' in')
            s.setValue(float(v))
            f[key] = s
            dlg._form.addRow(label, s)
    dlg._fields = f
    dlg._finish()
    return dlg


class Viewer3DDialog(QDialog):
    """3D window: colours, siding, shutters, deck, roof, cutaway, walk."""

    def __init__(self, faces, parent=None, wall_height_in=96.0,
                 roof_pitch=6, roof_style='gable', rebuild=None,
                 foundation='slab', stories=1, siding=None,
                 deck='none', deck_depth_in=DEFAULT_DECK_DEPTH_IN,
                 items=None, renderer='quick', load_qml=True, shutters=None):
        super().__init__(parent)
        self._quick_load_qml = bool(load_qml)
        self._setup(faces, wall_height_in, roof_pitch, roof_style, rebuild, foundation,
                    stories, siding, deck, deck_depth_in, items, renderer,
                    shutters=shutters)

    def reload(self, faces, wall_height_in=96.0, roof_pitch=6, roof_style='gable',
               rebuild=None, foundation='slab', stories=1, siding=None, deck='none',
               deck_depth_in=DEFAULT_DECK_DEPTH_IN, items=None, renderer='quick',
               shutters=None):
        """Show a new drawing in this same window.

        Every control and the view are rebuilt exactly as a new dialog would
        build them; only the top-level window (and with it the GPU device and
        its compiled shader pipelines) is kept, so Quick 3D opens in well
        under a second instead of compiling everything again.
        """
        old_view = getattr(self, '_view', None)
        # A working Quick 3D view is kept and reset (a new one costs a new
        # QML scene and ~0.4 s of stalled UI); anything else is rebuilt.
        keep = None
        want = effective_renderer(renderer)
        if (want != 'classic' and self.renderer_kind in ('quick', 'denngl')
                and self.renderer_kind == want
                and getattr(old_view, 'recycle', None) is not None
                and not getattr(old_view, '_failed', True)):
            keep = old_view
        else:
            rel = getattr(old_view, 'release', None)
            if rel is not None:
                rel()
        self._view = None
        self._hint = None
        # Old controls (and a replaced view) are hidden now and deleted on a
        # later event loop turn, so the new view is up first.
        for ch in self.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
            if ch is keep:
                continue
            ch.hide()
            ch.deleteLater()
        self._recycled_view = keep.recycle() if keep is not None else None
        lay = self.layout()
        if lay is not None:
            import shiboken6
            while lay.count():
                lay.takeAt(0)
            shiboken6.delete(lay)
        self._setup(faces, wall_height_in, roof_pitch, roof_style, rebuild, foundation,
                    stories, siding, deck, deck_depth_in, items, renderer,
                    shutters=shutters)

    def apply_drawing(self, faces, wall_height_in=96.0, roof_pitch=6, roof_style='gable',
                      rebuild=None, foundation='slab', stories=1, siding=None, deck='none',
                      deck_depth_in=None, items=None, renderer='quick', shutters=None):
        """Swap the model in the kept QQuickWidget. Do not rebuild chrome,
        delete the layout, or recreate the HWND / swapchain."""
        if deck_depth_in is None:
            deck_depth_in = DEFAULT_DECK_DEPTH_IN
        view = getattr(self, '_view', None)
        if (view is None or getattr(view, '_failed', False)
                or self.renderer_kind != effective_renderer(renderer)):
            self.reload(faces, wall_height_in=wall_height_in, roof_pitch=roof_pitch,
                        roof_style=roof_style, rebuild=rebuild, foundation=foundation,
                        stories=stories, siding=siding, deck=deck,
                        deck_depth_in=deck_depth_in, items=items, renderer=renderer,
                        shutters=shutters)
            return
        self._rebuild = rebuild
        self._wall_h = wall_height_in
        self._pitch = roof_pitch
        self._roof_style = roof_style if roof_style in ROOF_STYLES else 'gable'
        self._stories = 2 if int(stories or 1) >= 2 else 1
        try:
            fc0 = int(view.frame_count() or 0)
        except Exception:
            _crash_log.note_swallowed('viewer3d.Viewer3DDialog.apply_drawing')
            fc0 = 0
        self._denncad_house_fc0 = fc0
        # Invalidate warmup-scene warm_done immediately so a reveal cannot
        # race ahead of the new drawing's first compiled frame. The Quick
        # view rebuilds _scene inside set_model so it is not left None.
        swap = getattr(view, 'begin_model_swap', None)
        if swap is not None:
            swap()
        else:
            try:
                view._scene = None
                view._staged = True
                view._pending_keys = {'__pending__'}
                view._geo_key = None
                view._uploaded_n = 0
                view._house_push_fc = None
                view._push_scheduled = False
                view._ground_first_done = False
                view._shell_sent = False
            except Exception:
                _crash_log.note_swallowed('viewer3d.Viewer3DDialog.apply_drawing')
                pass
        # Update existing bars in place; never shiboken6.delete the layout.
        def _set_combo(attr, value, by_data=False):
            w = getattr(self, attr, None)
            if w is None:
                return
            try:
                w.blockSignals(True)
                if by_data:
                    i = w.findData(value)
                    if i >= 0:
                        w.setCurrentIndex(i)
                elif isinstance(value, str) and w.findText(value) >= 0:
                    w.setCurrentText(value)
            except Exception:
                _crash_log.note_swallowed('viewer3d.Viewer3DDialog.apply_drawing._set_combo')
                pass
            finally:
                try:
                    w.blockSignals(False)
                except Exception:
                    _crash_log.note_swallowed('viewer3d.Viewer3DDialog.apply_drawing._set_combo')
                    pass
        _set_combo('_roof', self._roof_style)
        _set_combo('_fdn', foundation, by_data=True)
        if siding:
            _set_combo('_siding', siding, by_data=True)
        # Pole Barn walk bug 1: the kept (pre-warmed) view kept its previous siding
        # (default lap) because the combo above is set with signals blocked, so a
        # reopened .acad / House preset showed horizontal lap siding on the first
        # 3D open. Push the combo's siding into the view before the model swap.
        try:
            view.set_siding(self._siding.currentData())
        except Exception:
            _crash_log.note_swallowed('viewer3d.Viewer3DDialog.apply_drawing.siding')
        if shutters is not None:
            _set_combo('_shutters', shutters, by_data=True)
        view.set_model(faces, reset=True, items=items)
        if items is not None:
            try:
                view.set_story_items(items)
            except Exception:
                _crash_log.note_swallowed('viewer3d.Viewer3DDialog.apply_drawing')
                pass
        # The kept dialog must describe the NEW drawing, as a fresh one does: the build
        # sequence list and the caption came from the previous (often the pre-warm)
        # model before, so the same plan showed 10 stages or 2 (QB-A04 / W-010).
        try:
            view.set_roof_style(self._roof_style)
            view.set_foundation_name(self._fdn.currentText())
            view.set_stage(self._stage_key or 'furnished')
        except Exception:
            _crash_log.note_swallowed('viewer3d.Viewer3DDialog.apply_drawing')
        self._seq_refresh()
        try:
            view.set_deck(deck, (float(deck_depth_in) / 12.0) if deck_depth_in else 12.0)
        except Exception:
            _crash_log.note_swallowed('viewer3d.Viewer3DDialog.apply_drawing')
            pass
        try:
            view._request_frame()
        except Exception:
            _crash_log.note_swallowed('viewer3d.Viewer3DDialog.apply_drawing')
            pass

    def reject(self):
        """Esc (and reject) must tuck through the same hook as the X button."""
        hook = getattr(self, '_on_user_close', None)
        if hook is not None:
            from PySide6.QtGui import QCloseEvent
            ev = QCloseEvent()
            hook(self, ev)
            return
        super().reject()

    def done(self, result):
        hook = getattr(self, '_on_user_close', None)
        if hook is not None:
            from PySide6.QtGui import QCloseEvent
            ev = QCloseEvent()
            hook(self, ev)
            return
        super().done(result)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.reject()
            e.accept()
            return
        if self._is_alt_v(e) or self._is_alt_then_v(e):
            self._forward_alt_v()
            e.accept()
            return
        super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() in (Qt.Key.Key_Alt, Qt.Key.Key_AltGr) and not e.isAutoRepeat():
            self._alt_menu_armed = True
        super().keyReleaseEvent(e)

    def _is_alt_v(self, e):
        return (e.key() == Qt.Key.Key_V
                and bool(e.modifiers() & Qt.KeyboardModifier.AltModifier))

    def _is_alt_then_v(self, e):
        if e.key() == Qt.Key.Key_V and getattr(self, '_alt_menu_armed', False):
            self._alt_menu_armed = False
            return True
        if e.key() not in (Qt.Key.Key_Alt, Qt.Key.Key_AltGr, Qt.Key.Key_V):
            self._alt_menu_armed = False
        return False

    def _setup(self, faces, wall_height_in, roof_pitch, roof_style, rebuild, foundation,
               stories, siding, deck, deck_depth_in, items, renderer, shutters=None):
        self.setWindowTitle('DennCad 3D')
        self.renderer_kind = 'classic'
        self.renderer_note = ''
        self.renderer_log = []
        self.resize(1180, 820)
        self.setStyleSheet(
            'QDialog{background:#0e1116;} QLabel{color:#cfe0f0;font-size:9pt;} '
            'QComboBox,QPushButton{background:#182131;color:#dbe8f5;'
            'border:1px solid #2b3a4d;border-radius:5px;padding:4px 10px;} '
            'QComboBox:hover,QPushButton:hover{border-color:#4a86c0;} '
            'QComboBox QAbstractItemView{background:#182131;color:#dbe8f5;'
            'selection-background-color:#2b5a8a;} '
            'QCheckBox{color:#cfe0f0;font-size:9pt;} '
            'QSlider::groove:horizontal{height:4px;background:#2b3a4d;border-radius:2px;} '
            'QSlider::handle:horizontal{width:12px;margin:-5px 0;'
            'background:#8fd8ff;border-radius:6px;}')
        self._rebuild = rebuild
        self._wall_h = wall_height_in
        self._pitch = roof_pitch
        self._roof_style = roof_style if roof_style in ROOF_STYLES else 'gable'
        self._stories = 2 if int(stories) >= 2 else 1

        root = QVBoxLayout(self)
        shown = QHBoxLayout()
        bar = QHBoxLayout()
        bar.addWidget(QLabel('Colors'))
        self._preset = QComboBox()
        self._preset.addItems(list(COLOR_PRESETS.keys()))
        self._preset.currentTextChanged.connect(self._on_preset)
        bar.addWidget(self._preset)
        bar.addWidget(QLabel('Roof'))
        self._roof = QComboBox()
        self._roof.addItems(list(ROOF_STYLES))
        self._roof.setCurrentText(self._roof_style)
        self._roof.currentTextChanged.connect(self._on_roof)
        self._roof.setEnabled(rebuild is not None)
        bar.addWidget(self._roof)
        bar.addWidget(QLabel('Foundation'))
        self._fdn = QComboBox()
        for label, key in FOUNDATIONS:
            self._fdn.addItem(label, key)
        idx = max(0, self._fdn.findData(foundation))
        self._fdn.setCurrentIndex(idx)
        self._fdn.currentIndexChanged.connect(lambda _i: self._refresh())
        self._fdn.setEnabled(rebuild is not None)
        bar.addWidget(self._fdn)
        self._camview = QComboBox()
        self._camview.addItems(list(CAMERA_VIEWS.keys()))
        self._camview.currentTextChanged.connect(self._on_view)
        bar.addStretch()

        bar2 = QHBoxLayout()
        self._stage = QComboBox()
        for label, key in BUILD_STAGES:
            self._stage.addItem(label, key)
        self._stage.setCurrentIndex(4)
        self._stage.setToolTip(
            'Framing shows the structure. A house is studs, plates, joists, '
            'and roof sticks. A pole barn is posts, girts, and trusses. '
            'Sheathing, the outside, drywall, and furnishings come on in order.')
        self._interior = QCheckBox('Interior')
        self._interior.toggled.connect(self._on_mode)
        bar2.addWidget(self._interior)
        self._cut = QCheckBox('Cutaway')
        self._cut.toggled.connect(lambda on: self._view.set_cutaway(on))
        bar2.addWidget(self._cut)
        self._refl = QCheckBox('Reflection')
        self._refl.setChecked(True)
        self._refl.toggled.connect(lambda on: self._view.set_reflection(on))
        bar2.addWidget(self._refl)
        self._framing = QCheckBox('Framing')
        self._framing.setChecked(False)
        self._framing.setToolTip(
            'Follows the Build stage. Framing shows the frame. '
            'Every later stage hides it.')
        self._framing.toggled.connect(lambda on: self._view.set_framing(on))
        bar2.addWidget(self._framing)
        self._fix = QCheckBox('Fixtures')
        self._fix.setChecked(True)
        self._fix.toggled.connect(lambda on: self._view.set_fixtures(on))
        bar2.addWidget(self._fix)
        self._upper = QCheckBox('Upper floor')
        self._upper.setChecked(self._stories >= 2)
        self._upper.setEnabled(rebuild is not None and self._stories >= 2)
        self._upper_user_off = False     # Colonial walk bug 5: the owner turned it off
        self._upper_auto_off = False     # Interior turned it off (back on when it ends)
        self._upper.setToolTip('Show the upper floor. Interior turns it off so the rooms '
                               'and doors below show; it comes back when Interior ends.')
        self._upper.toggled.connect(self._on_upper)
        bar2.addWidget(self._upper)
        self._walk = QCheckBox('Walk')
        self._walk.toggled.connect(self._on_walk)
        bar2.addWidget(self._walk)
        bar2.addWidget(QLabel('Explode'))
        self._explode = QSlider(Qt.Orientation.Horizontal)
        self._explode.setRange(0, 80)
        self._explode.setFixedWidth(110)
        self._explode.valueChanged.connect(lambda v: self._view.set_explode(float(v)))
        bar2.addWidget(self._explode)
        bar2.addStretch()
        save = QPushButton('Save Image')
        save.clicked.connect(self._on_save)
        reset = QPushButton('Reset View')
        reset.clicked.connect(lambda: self._view.reset_view())

        self._wall_hex = None
        self._wall_name = ''
        self._shutter_hex = None
        self._shutter_name = ''
        bar3 = QHBoxLayout()
        self._siding = QComboBox()
        for i, style in enumerate(SIDING_STYLES):
            self._siding.addItem(style['label'], style['id'])
            self._siding.setItemData(i, style['tip'], Qt.ItemDataRole.ToolTipRole)
        self._siding.setMinimumWidth(138)
        self._wall_btn = QPushButton('Preset')
        self._wall_btn.setToolTip(
            'Siding color. Preset follows the Colors menu. '
            'A picked color changes the walls and the gable only.')
        self._wall_btn.clicked.connect(self._popup_wall_colors)
        # Owner t929u: trim colour separate from the siding colour.
        self._trim_hex = None
        self._trim_name = ''
        self._trim_btn = QPushButton('Preset')
        self._trim_btn.setToolTip(
            'Trim color: corner trim, J-mold around windows, under the soffit '
            'and at the bottom of the siding. Saved with the drawing.')
        self._trim_btn.clicked.connect(self._popup_trim_colors)
        self.on_colors_changed = None
        self.on_siding_changed = None
        self.on_roof_material_picked = None
        self._roof_mat = QComboBox()
        for _rmk, _rml in ROOF_MATERIAL_CHOICES:
            self._roof_mat.addItem(_rml, _rmk)
        self._roof_mat.setMinimumWidth(148)
        self._roof_mat.setToolTip(
            'Roof material for main, garage, wing and dormer roofs. Saved with the drawing.')
        self._roof_mat.currentIndexChanged.connect(self._on_roof_material)
        bar3.addWidget(QLabel('Shutters'))
        self._shutters = QComboBox()
        for label, key in SHUTTER_STYLES:
            self._shutters.addItem(label, key)
        shutter0 = shutters if shutters in ('none', 'louver', 'panel', 'board') else 'louver'
        self._shutters.setCurrentIndex(max(0, self._shutters.findData(shutter0)))
        self._shutters.setEnabled(rebuild is not None)
        self._shutters.setToolTip(
            'Shutters sit beside each window. A side is left off when the '
            'next opening is too close for a full shutter.')
        bar3.addWidget(self._shutters)
        bar3.addWidget(QLabel('Shutter color'))
        self._shutter_btn = QPushButton('Auto')
        self._shutter_btn.setToolTip(
            'Auto picks black on a light wall and cream on a dark wall.')
        self._shutter_btn.clicked.connect(self._popup_shutter_colors)
        bar3.addWidget(self._shutter_btn)
        bar3.addWidget(QLabel('Deck'))
        self._deck = QComboBox()
        for label, key in DECK_SIDES:
            self._deck.addItem(label, key)
        self._deck.setEnabled(rebuild is not None)
        self._deck.setToolTip(
            'A deck drawn on the plan shows up here. Picking a side adds '
            'boards, joists, posts, a rail, and stairs on that side. '
            'None leaves a plan that has no deck unchanged.')
        bar3.addWidget(self._deck)
        bar3.addWidget(QLabel('Depth'))
        self._deck_depth = QComboBox()
        for ft in DECK_DEPTHS_FT:
            self._deck_depth.addItem(f'{ft} ft', ft * 12)
        self._deck_depth.setCurrentIndex(max(0, self._deck_depth.findData(144)))
        self._deck_depth.setEnabled(rebuild is not None)
        self._deck_depth.setToolTip('How far the deck projects from the wall.')
        bar3.addWidget(self._deck_depth)
        bar3.addStretch()
        shown.addWidget(QLabel('Build'))
        shown.addWidget(self._stage)
        shown.addWidget(QLabel('View'))
        shown.addWidget(self._camview)
        shown.addWidget(QLabel('Roof'))
        shown.addWidget(self._roof_mat)
        shown.addWidget(QLabel('Siding'))
        shown.addWidget(self._siding)
        shown.addWidget(QLabel('Wall'))
        shown.addWidget(self._wall_btn)
        shown.addWidget(QLabel('Trim'))
        shown.addWidget(self._trim_btn)
        shown.addStretch()
        shown.addWidget(save)
        shown.addWidget(reset)
        root.addLayout(shown)
        self._stage_key = 'furnished'
        self._seq_avail = list(range(len(BUILD_SEQUENCE)))
        self._seq_timer = QTimer(self)
        self._seq_timer.setInterval(1100)
        self._seq_timer.timeout.connect(self._seq_tick)
        root.addLayout(self._build_seq_row())
        for extra in (bar, bar2, bar3):
            host = QWidget(self)
            host.setLayout(extra)
            host.hide()

        self._view = self._make_view(renderer)
        self._view.on_view_reset = self._sync_view_combo
        self._view.menu_requested.connect(self._show_menu)
        self._story_items = list(items or ())
        self._view.set_model(faces, items=self._story_items)
        self._view.set_preset_name(self._preset.currentText())
        self._view.set_roof_style(self._roof_style)
        self._view.set_foundation_name(self._fdn.currentText())
        if siding:
            sidx = self._siding.findData(siding)
            if sidx >= 0:
                self._siding.setCurrentIndex(sidx)
        tip_id = self._siding.currentData() or DEFAULT_SIDING
        self._siding.setToolTip(SIDING_BY_ID.get(tip_id, SIDING_BY_ID[DEFAULT_SIDING])['tip'])
        self._view.set_siding(self._siding.currentData())
        if deck and deck != 'none':
            didx = self._deck.findData(deck)
            if didx >= 0:
                self._deck.setCurrentIndex(didx)
        depth_idx = self._deck_depth.findData(int(deck_depth_in or 144))
        if depth_idx >= 0:
            self._deck_depth.setCurrentIndex(depth_idx)
        self._view.set_stage(self._stage.currentData() or 'furnished')
        self._seq_refresh()
        self._sync_edit_ui()
        # Alt+V must open the main window's View menu even while this
        # dialog holds focus (menu mnemonics otherwise stay on the parent).
        try:
            # WindowShortcut fires while this dialog is focused; keep an
            # application shortcut too so Alt+V still works if a child
            # widget holds focus. The Quick window is a native HWND, so
            # also watch application and native key events (below).
            sc = QShortcut(QKeySequence('Alt+V'), self)
            sc.setContext(Qt.ShortcutContext.WindowShortcut)
            sc.activated.connect(self._forward_alt_v)
            self._alt_v_shortcut = sc
            sc2 = QShortcut(QKeySequence('Alt+V'), self)
            sc2.setContext(Qt.ShortcutContext.ApplicationShortcut)
            sc2.activated.connect(self._forward_alt_v)
            self._alt_v_shortcut_app = sc2
        except Exception:
            _crash_log.note_swallowed('viewer3d.Viewer3DDialog._setup')
            pass
        self._install_alt_v_filters()
        self._sync_framing_to_stage()
        self._view.set_shutter_style(self._shutters.currentData() or 'none')
        self._view.set_deck(
            self._deck.currentData() or 'none',
            int(self._deck_depth.currentData() or 144) / 12.0)
        self._restyle_swatch(self._wall_btn, self._current_wall_hex(), 'Preset')
        if not getattr(self, '_trim_hex', None) and hasattr(self, '_trim_btn'):
            self._restyle_swatch(self._trim_btn, self._current_trim_hex(), 'Preset')
        self._restyle_swatch(self._shutter_btn, self._current_shutter_hex(), 'Auto')
        self._stage.currentIndexChanged.connect(self._on_stage)
        self._siding.currentIndexChanged.connect(self._on_siding)
        self._shutters.currentIndexChanged.connect(self._on_shutters)
        self._deck.currentIndexChanged.connect(self._on_deck)
        self._deck_depth.currentIndexChanged.connect(self._on_deck)
        root.addWidget(self._view, 1)

        hint = QLabel(self._hint_text())
        hint.setStyleSheet('color:#8aa; font-size:8pt; padding:2px;')
        self._hint = hint
        root.addWidget(hint)

    def _show_menu(self, global_pos):
        item, res = self._pick_under(global_pos)
        menu = self._build_menu(item, res)
        menu.exec(global_pos)

    # -- Phase 1 (owner t813u): Edit in 3D switch, build-sequence scrubber, framing ghost --------
    def _build_seq_row(self):
        row = QHBoxLayout()
        self._edit_btn = QPushButton('Edit in 3D: OFF')
        self._edit_btn.setCheckable(True)
        self._edit_btn.setToolTip(
            'OFF (default): drag orbits, right-drag pans, wheel zooms; nothing in the drawing can change.\n'
            'ON: drag a wall or a door / window to move it (one undo step per drag).')
        self._edit_btn.toggled.connect(self._on_edit_toggle)
        row.addWidget(self._edit_btn)
        row.addSpacing(14)
        row.addWidget(QLabel('Build sequence'))
        self._seq_prev = QPushButton('\u25c0')
        self._seq_next = QPushButton('\u25b6')
        self._seq_play = QPushButton('Play')
        for b in (self._seq_prev, self._seq_next):
            b.setFixedWidth(34)
        self._seq_prev.setToolTip('Previous stage')
        self._seq_next.setToolTip('Next stage')
        self._seq_prev.clicked.connect(lambda: self._seq_step(-1))
        self._seq_next.clicked.connect(lambda: self._seq_step(1))
        self._seq_play.clicked.connect(self._seq_toggle_play)
        self._seq_slider = QSlider(Qt.Orientation.Horizontal)
        self._seq_slider.setMinimumWidth(260)
        self._seq_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self._seq_slider.setTickInterval(1)
        self._seq_slider.setRange(0, len(BUILD_SEQUENCE) - 1)
        self._seq_slider.setValue(len(BUILD_SEQUENCE) - 1)
        self._seq_slider.valueChanged.connect(self._on_seq_slider)
        self._seq_label = QLabel(BUILD_SEQUENCE[-1][0])
        self._seq_label.setMinimumWidth(190)
        self._seq_label.setStyleSheet('font-weight:600;')
        self._ghost_chk = QCheckBox('Framing ghost')
        self._ghost_chk.setToolTip('Keep the studs, joists, rafters and trusses visible (walls ghosted) at every stage.')
        self._ghost_chk.toggled.connect(lambda on: self._view.set_framing_ghost(on))
        self._subfloor_chk = QCheckBox('Sub-floor')
        self._subfloor_chk.setChecked(True)
        self._subfloor_chk.setToolTip('Sub-floor installed (checked) or not installed (unchecked), so the floor framing shows. View only; the estimate is not affected.')
        self._subfloor_chk.toggled.connect(lambda on: self._view.set_subfloor(on))
        for w in (self._seq_prev, self._seq_slider, self._seq_next, self._seq_play, self._seq_label):
            row.addWidget(w)
        row.addSpacing(10)
        row.addWidget(self._ghost_chk)
        row.addWidget(self._subfloor_chk)
        row.addStretch()
        self._restyle_edit_btn(False)
        return row

    def _restyle_edit_btn(self, on):
        self._edit_btn.setText('Edit in 3D: ON' if on else 'Edit in 3D: OFF')
        self._edit_btn.setStyleSheet(
            'QPushButton{background:#b5651d;color:#fff;font-weight:700;border:1px solid #ffb066;'
            'border-radius:5px;padding:4px 12px;}' if on else
            'QPushButton{background:#26303c;color:#9fb2c4;border:1px solid #3a4b5d;'
            'border-radius:5px;padding:4px 12px;}')

    def _edit_host(self):
        return getattr(self._view, '_edit_host', None)

    def _can_edit_3d(self):
        return self.renderer_kind in ('quick', 'denngl') and self._edit_host() is not None

    def _sync_edit_ui(self):
        host = self._edit_host()
        on = bool(getattr(host, '_edit3d_on', False)) if host is not None else False
        can = self._can_edit_3d()
        self._edit_btn.blockSignals(True)
        self._edit_btn.setChecked(on and can)
        self._edit_btn.blockSignals(False)
        self._edit_btn.setEnabled(can)
        self._restyle_edit_btn(on and can)
        if not can:
            self._edit_btn.setToolTip('Classic 3D is view-only. Quick 3D and DennGL can edit.')

    def set_edit_mode(self, on):
        """Turn Edit in 3D on or off (button, menu, tests). Session only; never saved."""
        host = self._edit_host()
        if host is None or not self._can_edit_3d():
            on = False
        if host is not None:
            host._edit3d_on = bool(on)
            if not on:
                host._3d_sel_kind = None
                host._3d_roof_selected = False
                if hasattr(host, '_3d_apply_sel_tint'):
                    host._3d_apply_sel_tint()
        self._sync_edit_ui()
        ed = getattr(self._view, '_editor', None)       # UX2: edge markers follow the switch
        if ed is not None and hasattr(ed, 'sync_markers'):
            ed.sync_markers()
        self._view.setCursor(Qt.CursorShape.SizeAllCursor if on else Qt.CursorShape.ArrowCursor)
        hint = getattr(self, '_hint', None)
        if hint is not None:
            hint.setText(self._hint_text())
        return bool(on)

    def _on_edit_toggle(self, on):
        self.set_edit_mode(bool(on))

    def _seq_refresh(self):
        """Recompute which sequence stages show something for this model."""
        mats = {stage_mat(fc) for fc in getattr(self._view, '_faces', ()) or ()}
        self._seq_avail = available_sequence(mats)
        self._seq_slider.blockSignals(True)
        self._seq_slider.setRange(0, len(self._seq_avail) - 1)
        key = self._stage_key
        pos = len(self._seq_avail) - 1
        for p, i in enumerate(self._seq_avail):
            if BUILD_SEQUENCE[i][1] == key:
                pos = p
        self._seq_slider.setValue(pos)
        self._seq_slider.blockSignals(False)
        self._seq_slider.setToolTip(' > '.join(BUILD_SEQUENCE[i][0] for i in self._seq_avail))
        lab = getattr(self, '_seq_label', None)
        if lab is not None and self._seq_avail:
            lab.setText(f'{pos + 1}/{len(self._seq_avail)}  {BUILD_SEQUENCE[self._seq_avail[pos]][0]}')

    def _seq_set_pos(self, pos):
        pos = max(0, min(len(self._seq_avail) - 1, int(pos)))
        self._seq_slider.setValue(pos)

    def _on_seq_slider(self, pos):
        pos = max(0, min(len(self._seq_avail) - 1, int(pos)))
        idx = self._seq_avail[pos]
        label, key = BUILD_SEQUENCE[idx]
        self._stage_key = key
        self._seq_label.setText(f'{pos + 1}/{len(self._seq_avail)}  {label}')
        self._apply_stage_key(key)
        # keep the classic combo honest: it shows the classic stage only when asked for directly
        self._stage.blockSignals(True)
        if key == 'furnished':
            self._stage.setCurrentIndex(4)
        self._stage.blockSignals(False)

    def _apply_stage_key(self, key):
        self._view.set_stage(key)
        rank = _STAGE_RANK.get(key, 4)
        show = key == 'framing' or (SEQ_BASE <= rank <= SEQ_BASE + 4)
        self._framing.blockSignals(True)
        self._framing.setChecked(show)
        self._framing.blockSignals(False)
        self._view.set_framing(show)

    def _seq_step(self, d):
        self._seq_set_pos(self._seq_slider.value() + d)

    def _seq_toggle_play(self):
        if self._seq_timer.isActive():
            self._seq_timer.stop()
            self._seq_play.setText('Play')
            return
        if self._seq_slider.value() >= self._seq_slider.maximum():
            self._seq_set_pos(0)
        self._seq_play.setText('Pause')
        self._seq_timer.start()

    def _seq_tick(self):
        if self._seq_slider.value() >= self._seq_slider.maximum():
            self._seq_timer.stop()
            self._seq_play.setText('Play')
            return
        self._seq_step(1)

    def _pick_under(self, global_pos):
        """(drawing item, pick result) under a global point, or (None, None)."""
        host = self._edit_host()
        pick = getattr(self._view, 'pick_at', None)
        if host is None or pick is None:
            return None, None
        try:
            lp = self._view.mapFromGlobal(global_pos)
            res = pick(float(lp.x()), float(lp.y()), emit=False)
            return host._3d_item_for_pick(res), res
        except Exception:
            _crash_log.note_swallowed('viewer3d.Viewer3DDialog._pick_under')
            return None, None

    def _menu_edit3d(self, menu, item, res):
        """3D editing settings and the actions for what is under the cursor."""
        host = self._edit_host()
        can = self._can_edit_3d()
        sub = menu.addMenu('3D editing')
        on = sub.addAction('Edit in 3D')
        on.setCheckable(True)
        on.setChecked(bool(getattr(host, '_edit3d_on', False)) and can)
        on.setEnabled(can)
        on.triggered.connect(lambda v: self._edit_btn.setChecked(bool(v)) if self._edit_btn.isEnabled()
                             else None)
        sub.addSeparator()
        canvas = getattr(host, '_canvas', None)
        snap = sub.addAction('Snap to grid')
        snap.setCheckable(True)
        snap.setChecked(bool(getattr(canvas, '_snap_enabled', True)))
        snap.setEnabled(canvas is not None)
        snap.triggered.connect(lambda v: setattr(canvas, '_snap_enabled', bool(v)))
        step = float(getattr(canvas, '_snap', 12) or 12)
        fine = bool(getattr(host, '_edit3d_fine', False))
        for label, is_fine in ((f'Step: grid ({step:g} in)', False), ('Step: 1 in (fine)', True)):
            a = sub.addAction(label)
            a.setCheckable(True)
            a.setChecked(fine == is_fine)
            a.setEnabled(host is not None)
            a.triggered.connect(lambda _v=False, f=is_fine: setattr(host, '_edit3d_fine', f))
        sub.addSeparator()
        kinds = set(getattr(host, '_edit3d_kinds', {'wall', 'opening', 'resize'}))
        for label, k in (('Walls are editable', 'wall'), ('Doors and windows are editable', 'opening'),
                         ('Edge markers, rooms and items resize', 'resize')):
            a = sub.addAction(label)
            a.setCheckable(True)
            a.setChecked(k in kinds)
            a.setEnabled(host is not None)
            a.triggered.connect(lambda v, kk=k: (host._edit3d_kinds.add(kk) if v
                                                 else host._edit3d_kinds.discard(kk)))
        d = sub.addAction('Deck items are editable (2D only for now)')
        d.setCheckable(True)
        d.setEnabled(False)
        if not can:
            sub.setToolTip('Classic 3D is view-only.')
        if (item is None and host is not None and can and getattr(host, '_edit3d_on', False)
                and res and res.get('hit') and (res.get('part') or '') in ROOF_PICK_PARTS
                and roof_edit_available(host)):
            menu.addSeparator()
            head = menu.addAction('Roof')
            head.setEnabled(False)
            menu.addAction('Roof properties...', lambda: roof_properties_dialog(self, host).exec())
            return
        part = (res.get('part') or '') if (res and res.get('hit')) else ''
        edit_on = bool(host is not None and can and getattr(host, '_edit3d_on', False))
        if item is None and edit_on and part in FLOOR_PICK_PARTS and floor_edit_available(host):
            menu.addSeparator()
            head = menu.addAction('Floor')
            head.setEnabled(False)
            menu.addAction('Floor properties...', lambda: floor_properties_dialog(self, host).exec())
            return
        stair = stair_pick_item(host, item, part) if edit_on else None
        if stair is not None:
            menu.addSeparator()
            head = menu.addAction('Stairs')
            head.setEnabled(False)
            menu.addAction('Stair properties...',
                           lambda it=stair, p=part: stairs_properties_dialog(self, host, it, p).exec())
        if item is None or host is None:
            return
        menu.addSeparator()
        name = type(item).__name__.replace('Item', '')
        wt = getattr(item, 'wall_type', '')
        head = menu.addAction(f'{name}{" - " + wt if wt else ""}')
        head.setEnabled(False)
        menu.addAction('Select', lambda: host._select_3d_item(item))
        def _props():
            host._select_3d_item(item)
            host.raise_()
            host.activateWindow()
        menu.addAction('Properties (main window)', _props)
        dele = menu.addAction('Delete')
        def _del():
            host._select_3d_item(item)
            host._delete_selected()
        dele.triggered.connect(_del)
        from items import WallItem as _WI
        if isinstance(item, _WI) and hasattr(host, '_add_wainscot_menu'):
            host._select_3d_item(item)
            host._add_wainscot_menu(menu, [item])

    def _menu_deck_look(self, menu):
        """Deck surface look (wood species or composite, grooved / solid, colour): view only."""
        if not any(fc.get('m') == 'deck' for fc in (getattr(self._view, '_faces', None) or ())):
            return None
        sub = menu.addMenu('Deck material')
        cur = getattr(self._view, '_deck_look', None)
        a = sub.addAction('Plan default')
        a.setCheckable(True)
        a.setChecked(cur is None)
        a.triggered.connect(lambda _v=False: self._deck_pick(None))
        sub.addSeparator()
        for kind, label, hx in DECK_LOOKS:
            w = sub.addAction('Wood: ' + label)
            w.setCheckable(True)
            w.setChecked(bool(cur) and cur[0] == kind)
            w.triggered.connect(lambda _v=False, k=kind, h=hx: self._deck_pick(k, h))
        for kind, title in (('compg', 'Composite, grooved'), ('comps', 'Composite, solid face')):
            m = sub.addMenu(title)
            for name, hx in DECK_COMPOSITE_COLORS:
                c = m.addAction(name)
                c.setCheckable(True)
                c.setChecked(bool(cur) and cur[0] == kind and cur[1].lower() == hx.lower())
                c.triggered.connect(lambda _v=False, k=kind, h=hx, nm=name: self._deck_pick(k, h, nm))
        return sub

    def _deck_host(self):
        """Main window for drawing-level deck choices (DennGL / Quick; Classic is view-only)."""
        if getattr(self, 'renderer_kind', '') not in ('quick', 'denngl'):
            return None
        h = getattr(self, '_denncad_host', None) or self._edit_host()
        return h if h is not None and hasattr(h, '_set_deck_opts') else None

    def _deck_pick(self, kind, hx=None, name=''):
        """Deck material from the menu: the look, and (composite or back to wood) the
        drawing's deck surface so the estimate follows (owner t815u)."""
        self._view.set_deck_look(kind, hx) if kind else self._view.set_deck_look(None)
        h = self._deck_host()
        if h is None:
            return
        if kind in ('compg', 'comps'):
            h._set_deck_opts(material='composite',
                             comp_style='grooved' if kind == 'compg' else 'solid',
                             comp_color=name)
        else:
            h._set_deck_opts(material='wood')

    def _menu_deck_cover(self, menu):
        """Awning / pergola over a deck drawn against the house (estimate + 3D)."""
        h = self._deck_host()
        if h is None or not any(fc.get('m') == 'deck' for fc in (getattr(self._view, '_faces', None) or ())):
            return None
        o = dict(getattr(h, '_deck_opts', None) or {})
        sub = menu.addMenu('Deck cover (awning / pergola)')
        cur_s, cur_r = o.get('cover', 'none'), o.get('cover_roofing', 'metal')
        import deck_cover as _dcv
        for label, st, rf in _dcv.CHOICES:      # the same list as the plan menu / Properties
            a = sub.addAction(label)
            a.setCheckable(True)
            a.setChecked(cur_s == st and (rf is None or cur_r == rf))
            kw = {'cover': st}
            if rf:
                kw['cover_roofing'] = rf
            a.triggered.connect(lambda _v=False, k=kw: h._set_deck_opts(**k))
        pm = sub.addMenu('Awning pitch')
        for pv in (1.0, 2.0, 3.0, 4.0):
            a = pm.addAction(f'{pv:g} in 12')
            a.setCheckable(True)
            a.setChecked(abs(float(o.get('cover_pitch', 2.0)) - pv) < 1e-6)
            a.triggered.connect(lambda _v=False, p=pv: h._set_deck_opts(cover_pitch=p))
        pm.setEnabled(cur_s == 'awning')
        sub.addSeparator()
        n = sub.addAction('On decks drawn against the house; listed in the estimate')
        n.setEnabled(False)
        return sub

    def _menu_sequence(self, menu):
        sub = menu.addMenu('Build sequence')
        for pos, idx in enumerate(self._seq_avail):
            label, key = BUILD_SEQUENCE[idx]
            a = sub.addAction(f'{pos + 1}. {label}')
            a.setCheckable(True)
            a.setChecked(key == self._stage_key)
            a.triggered.connect(lambda _v=False, p=pos: self._seq_set_pos(p))
        sub.addSeparator()
        sub.addAction('Previous', lambda: self._seq_step(-1))
        sub.addAction('Next', lambda: self._seq_step(1))
        sub.addAction('Play / pause', self._seq_toggle_play)
        sub.addSeparator()
        g = sub.addAction('Framing ghost')
        g.setCheckable(True)
        g.setChecked(self._ghost_chk.isChecked())
        g.triggered.connect(lambda v: self._ghost_chk.setChecked(bool(v)))
        sf = sub.addAction('Sub-floor installed')
        sf.setCheckable(True)
        sf.setChecked(self._subfloor_chk.isChecked())
        sf.triggered.connect(lambda v: self._subfloor_chk.setChecked(bool(v)))
        return sub

    # ── renderer: Quick 3D (default) or Classic 3D ────────────────────────
    def closeEvent(self, event):
        hook = getattr(self, '_on_user_close', None)
        if hook is not None:
            hook(self, event)
            return
        super().closeEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        ov = getattr(self, '_loading', None)
        if ov is not None and ov.isVisible():
            ov.setGeometry(self.rect())

    def set_loading(self, on, text='Loading 3D...'):
        """Lightweight overlay so an early open never looks like a frozen UI."""
        ov = getattr(self, '_loading', None)
        if on:
            if ov is None:
                ov = QLabel(text, self)
                ov.setAlignment(Qt.AlignmentFlag.AlignCenter)
                ov.setStyleSheet(
                    'QLabel{background:rgba(14,17,22,220);color:#dbe8f5;'
                    'font-size:18pt;font-weight:600;}')
                self._loading = ov
            else:
                ov.setText(text)
            ov.setGeometry(self.rect())
            ov.show()
            ov.raise_()
        elif ov is not None:
            ov.hide()

    def _install_alt_v_filters(self):
        """Catch Alt+V at the application level when this dialog is on top.

        A native MSG hook was tried and crashed (bad voidptr cast on the
        Qt event), so we only watch Qt application events here.
        """
        try:
            from PySide6.QtWidgets import QApplication
            app = QApplication.instance()
            if app is not None:
                app.installEventFilter(self)
        except Exception:
            _crash_log.note_swallowed('viewer3d.Viewer3DDialog._install_alt_v_filters')
            pass

    def _alt_v_dialog_active(self):
        try:
            if not self.isVisible() or float(self.windowOpacity()) < 0.5:
                return False
            if getattr(self, '_denncad_prewarm', False):
                return False
        except Exception:
            _crash_log.note_swallowed('viewer3d.Viewer3DDialog._alt_v_dialog_active')
            return False
        return True

    def eventFilter(self, obj, e):
        try:
            from PySide6.QtCore import QEvent
            t = e.type()
            if self._alt_v_dialog_active():
                if t in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride, QEvent.Type.KeyRelease):
                    if t != QEvent.Type.KeyRelease and (self._is_alt_v(e) or self._is_alt_then_v(e)):
                        self._forward_alt_v()
                        return True
                    if t == QEvent.Type.KeyRelease and e.key() in (
                            Qt.Key.Key_Alt, Qt.Key.Key_AltGr) and not e.isAutoRepeat():
                        self._alt_menu_armed = True
        except Exception:
            _crash_log.note_swallowed('viewer3d.Viewer3DDialog.eventFilter')
            pass
        return super().eventFilter(obj, e)

    def _forward_alt_v(self):
        """Open the main window's View menu (Alt+V) from this dialog."""
        import time
        now = time.perf_counter()
        last = getattr(self, '_alt_v_last', 0.0)
        if now - last < 0.25:
            return
        self._alt_v_last = now
        self._alt_menu_armed = False
        p = self.parent() or getattr(self, '_denncad_host', None)
        while p is not None and not hasattr(p, 'menuBar'):
            try:
                p = p.parent()
            except Exception:
                _crash_log.note_swallowed('viewer3d.Viewer3DDialog._forward_alt_v')
                p = None
                break
        if p is None:
            try:
                from PySide6.QtWidgets import QApplication
                for w in QApplication.topLevelWidgets():
                    if w is self or not hasattr(w, 'menuBar'):
                        continue
                    title = (w.windowTitle() or '')
                    if title.startswith('DennCad'):
                        p = w
                        break
            except Exception:
                _crash_log.note_swallowed('viewer3d.Viewer3DDialog._forward_alt_v')
                p = None
        if p is None:
            return
        try:
            mb = p.menuBar()
        except Exception:
            _crash_log.note_swallowed('viewer3d.Viewer3DDialog._forward_alt_v')
            return
        for act in mb.actions():
            try:
                menu = act.menu()
            except Exception:
                _crash_log.note_swallowed('viewer3d.Viewer3DDialog._forward_alt_v')
                menu = None
            if menu is None:
                continue
            label = (act.text() or '').replace('&', '').strip().lower()
            if label == 'view':
                try:
                    mb.setActiveAction(act)
                    # Pop over this dialog so an unparented 3D window does
                    # not hide the main menu bar's popup.
                    pos = self.mapToGlobal(self.rect().topLeft())
                    pos.setY(pos.y() + 8)
                    pos.setX(pos.x() + 8)
                    menu.popup(pos)
                    menu.raise_()
                    try:
                        menu.activateWindow()
                    except Exception:
                        _crash_log.note_swallowed('viewer3d.Viewer3DDialog._forward_alt_v')
                        pass
                except Exception:
                    try:
                        menu.show()
                        menu.raise_()
                    except Exception:
                        _crash_log.note_swallowed('viewer3d.Viewer3DDialog._forward_alt_v')
                        pass
                return

    def _make_view(self, renderer):
        """Pick the 3D view: DennGL (opt-in), then Quick 3D, then Classic 3D.

        ``DENNCAD_RENDERER`` (denngl | quick | classic) forces the choice.
        DennGL stays opt-in until CQ-14 Phase 5: it is only built when asked
        for. A view that cannot start, or later emits failed(), drops to
        Classic 3D with a note why.
        """
        renderer = effective_renderer(renderer)
        view = getattr(self, '_recycled_view', None)
        self._recycled_view = None
        if view is not None and renderer != 'classic':
            kind = 'denngl' if getattr(view, 'renderer_name', '') == 'denngl' else 'quick'
            view.failed.connect(self._quick_failed)
            self.renderer_kind = kind
            return view
        if renderer == 'denngl':
            try:
                from viewer3d_denngl import DennGLWidget, denngl_available
                ok, why = denngl_available()
                if ok:
                    view = DennGLWidget(self)
                    view.failed.connect(self._quick_failed)
                    self.renderer_kind = 'denngl'
                    return view
                self.renderer_note = f'DennGL unavailable: {why}'[:160]
                self._log_renderer('denngl', why)
            except Exception as exc:  # never crash the 3D window
                self.renderer_note = f'DennGL unavailable: {type(exc).__name__}: {exc}'[:160]
                self._log_renderer('denngl', f'{type(exc).__name__}: {exc}')
        if renderer != 'classic':
            try:
                from viewer3d_quick import QuickViewer3DWidget, quick_available
                ok, why = quick_available()
                if ok:
                    view = QuickViewer3DWidget(self, load_qml=getattr(self, "_quick_load_qml", True))
                    view.failed.connect(self._quick_failed)
                    self.renderer_kind = 'quick'
                    return view
                self.renderer_note = why
                self._log_renderer('quick', why)
            except Exception as exc:  # never crash the 3D window
                self.renderer_note = f'{type(exc).__name__}: {exc}'
                self._log_renderer('quick', self.renderer_note)
        self.renderer_kind = 'classic'
        return Viewer3DWidget(self)

    def _hint_text(self):
        host = getattr(getattr(self, '_view', None), '_edit_host', None)
        if getattr(host, '_edit3d_on', False) and self.renderer_kind in ('quick', 'denngl'):
            return ('EDIT IN 3D IS ON: drag a wall or a door / window to move it (Shift = 1 in, Esc cancels, '
                    'Ctrl+Z undoes).    Right-click = all 3D editing settings')
        tip = ('Drag = orbit    Right-drag = pan    Right-click = menu    '
               'Wheel = zoom    '
               'Menu: elevations, section, clay, sun, floors    '
               'Walk: click the view, then WASD, Q/E height, Shift = faster')
        if self.renderer_kind in ('quick', 'denngl'):
            return tip.replace('Wheel = zoom', 'Wheel = zoom to cursor    Click = pick')
        if self.renderer_note:
            return f'Classic 3D ({self.renderer_note})    ' + tip
        return tip

    def _log_renderer(self, kind, reason):
        """Keep (renderer, reason) for every renderer that could not start or draw (CQ-10)."""
        log = list(getattr(self, 'renderer_log', None) or [])
        log.append((kind, str(reason)[:160]))
        self.renderer_log = log
        import logging
        logging.getLogger('denncad.3d').warning('3D renderer %s unavailable: %s', kind, str(reason)[:160])

    def _quick_failed(self, reason):
        """The live view could not draw: swap in the next renderer of the one ordered chain
        (DennGL, then Quick 3D, then Classic 3D) with the same view state (CQ-10). Each
        reason is kept in ``renderer_log`` and the note names every renderer that failed."""
        old = self._view
        if self.renderer_kind not in ('quick', 'denngl') or old is None:
            return
        failed_kind = 'DennGL' if self.renderer_kind == 'denngl' else 'Quick 3D'
        self._log_renderer(self.renderer_kind, reason)
        rel = getattr(old, 'release', None) if failed_kind == 'DennGL' else None
        if rel is not None:
            try:
                rel()
            except Exception:
                _crash_log.note_swallowed('viewer3d.Viewer3DDialog._quick_failed')
                pass
        new, kind = None, 'classic'
        if failed_kind == 'DennGL':
            try:
                from viewer3d_quick import QuickViewer3DWidget, quick_available
                ok, why = quick_available()
                if ok:
                    new = QuickViewer3DWidget(self, load_qml=getattr(self, "_quick_load_qml", True))
                    kind = 'quick'
                else:
                    self._log_renderer('quick', why)
            except Exception as exc:  # never crash the 3D window
                self._log_renderer('quick', f'{type(exc).__name__}: {exc}')
                new = None
        if new is None:
            new = Viewer3DWidget(self)
        # Carry the shared view state (camera, stage, toggles, faces). Only keys every 3D view
        # has: a renderer's own internals (GL objects, upload queues) never cross over.
        shared = _base_view_keys(self)
        for key in list(vars(new)):
            if key in vars(old) and (kind == 'classic' or key in shared):
                setattr(new, key, getattr(old, key))
        lay = self.layout()
        lay.replaceWidget(old, new)
        old.hide()
        old.deleteLater()
        new.menu_requested.connect(self._show_menu)
        if kind != 'classic':
            new.failed.connect(self._quick_failed)
        self._view = new
        self.renderer_kind = kind
        names = {'denngl': 'DennGL', 'quick': 'Quick 3D'}
        self.renderer_note = '; '.join(f'{names.get(k, k)} unavailable: {r}'
                                       for k, r in self.renderer_log)[:160]
        hint = getattr(self, '_hint', None)
        if hint is not None:
            hint.setText(self._hint_text())
        if self._rebuild is not None:
            self._refresh()
        new.update()

    def _build_menu(self, item=None, res=None):
        self._sync_edit_ui()
        menu = QMenu(self)
        menu.setStyleSheet(
            'QMenu{background:#182131;color:#dbe8f5;border:1px solid #2b3a4d;'
            'padding:4px;}'
            'QMenu::item{padding:5px 28px 5px 22px;}'
            'QMenu::item:selected{background:#2b5a8a;color:#ffffff;}'
            'QMenu::item:disabled{color:#6a7a8a;}'
            'QMenu::separator{height:1px;background:#2b3a4d;margin:4px 8px;}'
        )
        self._menu_edit3d(menu, item, res)
        menu.addSeparator()
        self._menu_sequence(menu)
        self._menu_deck_look(menu)
        self._menu_deck_cover(menu)
        stage_labels = [self._stage.itemText(i) for i in range(self._stage.count())]
        self._menu_choices(menu, 'Build (classic 5 stages)', stage_labels, self._stage.currentText(),
                           lambda name: self._stage.setCurrentText(name))
        self._menu_choices(menu, 'Camera', list(CAMERA_VIEWS),
                           self._camview.currentText(),
                           lambda name: self._camview.setCurrentText(name))
        self._menu_elevation(menu)
        self._menu_display(menu)
        self._menu_sun(menu)
        self._menu_section(menu)
        self._menu_lens(menu)
        self._menu_floors(menu)
        self._menu_scenes(menu)
        self._menu_choices(menu, 'Colors', list(COLOR_PRESETS),
                           self._preset.currentText(),
                           lambda name: self._preset.setCurrentText(name))
        roof = self._menu_choices(
            menu, 'Roof', list(ROOF_STYLES), self._roof.currentText(),
            lambda name: self._roof.setCurrentText(name), title_case=True)
        roof.setEnabled(self._rebuild is not None)
        labels = [self._fdn.itemText(i) for i in range(self._fdn.count())]
        found = self._menu_choices(
            menu, 'Foundation', labels, self._fdn.currentText(),
            lambda name: self._fdn.setCurrentText(name))
        found.setEnabled(self._rebuild is not None)
        siding_labels = [self._siding.itemText(i) for i in range(self._siding.count())]
        self._menu_choices(menu, 'Siding', siding_labels, self._siding.currentText(),
                           lambda name: self._siding.setCurrentText(name))
        self._menu_color_list(
            menu, 'Wall color', (('Match preset', None),) + WALL_COLORS,
            self._wall_name or 'Match preset', self._apply_wall_color)
        shutter_labels = [self._shutters.itemText(i)
                          for i in range(self._shutters.count())]
        shutters = self._menu_choices(
            menu, 'Shutters', shutter_labels, self._shutters.currentText(),
            lambda name: self._shutters.setCurrentText(name))
        shutters.setEnabled(self._shutters.isEnabled())
        self._menu_color_list(
            menu, 'Shutter color', (('Auto', None),) + SHUTTER_COLORS,
            self._shutter_name or 'Auto', self._apply_shutter_color)
        deck_labels = [self._deck.itemText(i) for i in range(self._deck.count())]
        deck_menu = self._menu_choices(
            menu, 'Deck', deck_labels, self._deck.currentText(),
            lambda name: self._deck.setCurrentText(name))
        deck_menu.setEnabled(self._deck.isEnabled())
        depth_labels = [self._deck_depth.itemText(i)
                        for i in range(self._deck_depth.count())]
        depth_menu = self._menu_choices(
            menu, 'Deck depth', depth_labels, self._deck_depth.currentText(),
            lambda name: self._deck_depth.setCurrentText(name))
        depth_menu.setEnabled(self._deck_depth.isEnabled())
        menu.addSeparator()
        roof_off = menu.addAction('Roof off')
        roof_off.setCheckable(True)
        roof_off.setChecked(self._view._roof_off)
        roof_off.setToolTip(
            'Takes off the roof, the gables, and the ceiling so the floor '
            'plan shows. Build still switches framing, sheathing, the outside, '
            'drywall, and furnishings. Plan looks straight down.')
        roof_off.triggered.connect(lambda on: self._view.set_roof_off(on))
        for box in (self._interior, self._cut, self._refl, self._framing,
                    self._fix, self._upper, self._walk):
            act = menu.addAction(box.text())
            act.setCheckable(True)
            act.setChecked(box.isChecked())
            act.setEnabled(box.isEnabled())
            act.triggered.connect(lambda on, b=box: b.setChecked(on))
        try:                        # QB: owner yard switches (DennGL; no effect in Quick / Classic)
            from denngl_passes.veg_lib import toggles as veg_sw
        except Exception:
            _crash_log.note_swallowed('viewer3d.Viewer3DDialog._build_menu')
            veg_sw = None
        for label, get, put in (() if veg_sw is None else (
                ('Foliage', veg_sw.foliage_enabled, veg_sw.set_foliage_enabled),
                ('Yard props', veg_sw.yard_props_enabled, veg_sw.set_yard_props_enabled))):
            act = menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(get())
            act.triggered.connect(lambda on, p=put: (p(on), self._view.update()))
        explode = menu.addMenu('Explode')
        cur = self._explode.value()
        steps = (('Together', 0), ('2 ft', 24), ('4 ft', 48), ('6 ft', 72))
        nearest = min(steps, key=lambda pair: abs(pair[1] - cur))[1]
        for label, inches in steps:
            act = explode.addAction(label)
            act.setCheckable(True)
            act.setChecked(inches == nearest)
            act.triggered.connect(lambda _, v=inches: self._explode.setValue(v))
        menu.addSeparator()
        menu.addAction('Reset View', self._view.reset_view)
        menu.addAction('Save Image…', self._on_save)
        return menu

    def _add_checks(self, menu, pairs, current, choose, enabled=None):
        for label, value in pairs:
            act = menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(value == current)
            if enabled is not None:
                act.setEnabled(enabled(value))
            act.triggered.connect(lambda _on=False, v=value: choose(v))
        return menu

    def _matching_elevation(self):
        cam = self._view._cam
        if cam.get('proj') != 'ortho':
            return ''
        for name, (_proj, az, el) in ELEVATION_VIEWS.items():
            if name != 'Plan':
                az = az + self._view.front_az()
            if abs(cam['az'] - az) < 0.02 and abs(cam['el'] - el) < 0.02:
                return name
        return ''

    def _menu_elevation(self, menu):
        sub = menu.addMenu('Elevation')
        current = self._matching_elevation()
        for name in ELEVATION_VIEWS:
            act = sub.addAction(name)
            act.setCheckable(True)
            act.setChecked(name == current)
            act.triggered.connect(lambda _on=False, n=name: self._on_elevation(n))
        return sub

    def _on_elevation(self, name):
        """Duplex walk bug 1: an Elevation pick (right-click menu) also shows in the View
        list (it kept the old view's name)."""
        self._view.set_elevation(name)
        self._sync_view_combo(ELEVATION_TO_VIEW.get(name, 'Corner'))

    def _menu_display(self, menu):
        sub = menu.addMenu('Display')
        styles = (('Shaded', 'shaded'), ('Clay', 'clay'), ('Hidden line', 'lines'))
        self._add_checks(sub, styles, self._view._style, self._view.set_style)
        edges = sub.addAction('Profile edges')
        edges.setCheckable(True)
        edges.setChecked(self._view._edges)
        edges.triggered.connect(lambda on: self._view.set_edges(on))
        ghost = sub.addAction('Transparent walls')
        ghost.setCheckable(True)
        ghost.setChecked(self._view._ghost > 0.2)
        ghost.triggered.connect(lambda on: self._view.set_ghost(0.72 if on else 0.0))
        sub.addSeparator()
        skies = (('Default sky', None), ('Day', 'day'), ('Dusk', 'dusk'), ('Night', 'night'))
        self._add_checks(sub, skies, self._view._sky, self._view.set_sky)
        return sub

    def _menu_sun(self, menu):
        sub = menu.addMenu('Sun')
        current = self._view._hour
        for label, hour in SUN_HOURS:
            act = sub.addAction(label)
            act.setCheckable(True)
            if hour is None:
                act.setChecked(current is None)
            else:
                act.setChecked(current is not None and abs(current - hour) < 0.1)
            act.triggered.connect(lambda _on=False, h=hour: self._view.set_hour(h))
        return sub

    def _menu_section(self, menu):
        sub = menu.addMenu('Section')
        current = self._view._section
        for label, section in SECTION_PRESETS:
            act = sub.addAction(label)
            act.setCheckable(True)
            act.setChecked(section == current or (
                section is not None and current is not None and section == current))
            act.triggered.connect(lambda _on=False, s=section: self._view.set_section(s))
        return sub

    def _menu_lens(self, menu):
        sub = menu.addMenu('Perspective')
        fov = float(self._view._cam.get('fov', 1.0) or 1.0)
        for label, amount in PERSPECTIVE_STOPS:
            act = sub.addAction(label)
            act.setCheckable(True)
            act.setChecked(abs(fov - amount) < 0.05)
            act.triggered.connect(lambda _on=False, a=amount: self._view.set_perspective(a))
        return sub

    def _menu_floors(self, menu):
        sub = menu.addMenu('Floor')
        current = int(self._view._story or 0)
        for label, story in FLOOR_VIEWS:
            act = sub.addAction(label)
            act.setCheckable(True)
            act.setChecked(story == current)
            act.setEnabled(story != 2 or self._stories >= 2)
            act.triggered.connect(lambda _on=False, s=story: self._view.set_story(s))
        return sub

    def _menu_scenes(self, menu):
        sub = menu.addMenu('Scenes')
        sub.addAction('Remember this view',
                      lambda _on=False: self._view.remember_scene())
        for i, sc in enumerate(self._view._scenes):
            sub.addAction(_qt_amp(sc['name']), lambda _on=False, n=i: self._view.restore_scene(n))
        return sub

    def _menu_choices(self, menu, title, names, current, choose, title_case=False):
        sub = menu.addMenu(title)
        for name in names:
            act = sub.addAction(_qt_amp(name.title() if title_case else name))
            act.setCheckable(True)
            act.setChecked(name == current)
            act.triggered.connect(lambda _, n=name: choose(n))
        return sub

    def _on_preset(self, name):
        self._view.set_preset_name(name)
        self._view.set_colors(COLOR_PRESETS.get(name, COLOR_PRESETS[DEFAULT_PRESET]))
        self._wall_hex = None
        self._wall_name = ''
        self._view.set_wall_color(None, '')
        self._restyle_swatch(self._wall_btn, self._current_wall_hex(), 'Preset')
        if not getattr(self, '_trim_hex', None) and hasattr(self, '_trim_btn'):
            self._restyle_swatch(self._trim_btn, self._current_trim_hex(), 'Preset')
        if not self._shutter_hex:
            self._restyle_swatch(self._shutter_btn, self._current_shutter_hex(), 'Auto')

    def _sync_framing_to_stage(self):
        """The Framing check matches the Build stage, so Framing shows the frame."""
        show = (self._stage.currentData() or 'furnished') == 'framing'
        self._framing.blockSignals(True)
        self._framing.setChecked(show)
        self._framing.blockSignals(False)
        self._view.set_framing(show)

    def _on_stage(self, _index):
        self._stage_key = self._stage.currentData() or 'furnished'
        self._view.set_stage(self._stage_key)
        self._sync_framing_to_stage()
        self._seq_refresh()

    def _on_siding(self, _index):
        sid = self._siding.currentData()
        tip = SIDING_BY_ID.get(sid, {}).get('tip', '')
        self._siding.setToolTip(tip)
        self._view.set_siding(sid)
        # Hillside walk bug 3: the pick is the project's siding (saved with the plan).
        cb = getattr(self, 'on_siding_changed', None)
        if cb is not None and not self._siding.signalsBlocked():
            try:
                cb(sid)
            except (RuntimeError, AttributeError, TypeError, ValueError):
                _crash_log.note_swallowed('viewer3d.Viewer3DDialog._on_siding')

    def _on_shutters(self, _index):
        self._view.set_shutter_style(self._shutters.currentData() or 'none')
        self._refresh()

    def _on_deck(self, _index=None):
        side = self._deck.currentData() or 'none'
        depth = int(self._deck_depth.currentData() or DEFAULT_DECK_DEPTH_IN)
        self._view.set_deck(side, depth / 12.0)
        self._refresh()

    def _current_wall_hex(self):
        if self._wall_hex:
            return self._wall_hex
        name = self._preset.currentText()
        preset = COLOR_PRESETS.get(name, COLOR_PRESETS[DEFAULT_PRESET])
        return preset.get('wall_ext', '#ece8de')

    def _current_shutter_hex(self):
        if self._shutter_hex:
            return self._shutter_hex
        return _auto_shutter_hex(self._current_wall_hex())

    def _restyle_swatch(self, button, hex_color, text):
        color = QColor(hex_color)
        lum = 0.30 * color.red() + 0.59 * color.green() + 0.11 * color.blue()
        fg = '#1a1a1a' if lum > 150 else '#f5f5f5'
        button.setText(text)
        button.setStyleSheet(
            f'QPushButton{{background:{hex_color};color:{fg};'
            'border:1px solid #2b3a4d;border-radius:5px;padding:4px 10px;}'
            'QPushButton:hover{border-color:#4a86c0;}')

    def _style_menu(self, menu):
        menu.setStyleSheet(
            'QMenu{background:#182131;color:#dbe8f5;border:1px solid #2b3a4d;'
            'padding:4px;}'
            'QMenu::item{padding:5px 28px 5px 22px;}'
            'QMenu::item:selected{background:#2b5a8a;color:#ffffff;}')

    def _fill_color_menu(self, menu, pairs, current, choose, pick_custom):
        for name, hexv in pairs:
            act = menu.addAction(_qt_amp(name))
            act.setCheckable(True)
            act.setChecked(name == current)
            act.triggered.connect(lambda _=False, n=name, h=hexv: choose(h, n))
        menu.addSeparator()
        custom = menu.addAction('Custom…')
        custom.setCheckable(True)
        custom.setChecked(current == 'Custom')
        custom.triggered.connect(pick_custom)

    def _menu_color_list(self, menu, title, pairs, current, choose):
        sub = menu.addMenu(title)
        pick = self._pick_custom_wall if title.startswith('Wall') else self._pick_custom_shutter
        self._fill_color_menu(sub, pairs, current, choose, pick)
        return sub

    def _popup_wall_colors(self):
        menu = QMenu(self)
        self._style_menu(menu)
        self._fill_color_menu(
            menu, (('Match preset', None),) + WALL_COLORS,
            self._wall_name or 'Match preset', self._apply_wall_color,
            self._pick_custom_wall)
        menu.exec(self._wall_btn.mapToGlobal(QPoint(0, self._wall_btn.height())))

    def _popup_shutter_colors(self):
        menu = QMenu(self)
        self._style_menu(menu)
        self._fill_color_menu(
            menu, (('Auto', None),) + SHUTTER_COLORS,
            self._shutter_name or 'Auto', self._apply_shutter_color,
            self._pick_custom_shutter)
        menu.exec(self._shutter_btn.mapToGlobal(QPoint(0, self._shutter_btn.height())))

    def _apply_wall_color(self, hexv, name, notify=True):
        if name == 'Match preset' or not hexv:
            self._wall_hex = None
            self._wall_name = ''
            self._view.set_wall_color(None, '')
            self._restyle_swatch(self._wall_btn, self._current_wall_hex(), 'Preset')
        else:
            self._wall_hex = hexv
            self._wall_name = name
            self._view.set_wall_color(hexv, name)
            self._restyle_swatch(self._wall_btn, hexv, name)
        if not self._shutter_hex:
            self._restyle_swatch(self._shutter_btn, self._current_shutter_hex(), 'Auto')
        if notify:
            self._notify_colors()

    def _current_trim_hex(self):
        if self._trim_hex:
            return self._trim_hex
        name = self._preset.currentText()
        preset = COLOR_PRESETS.get(name, COLOR_PRESETS[DEFAULT_PRESET])
        return preset.get('trim', '#f4f1ea')

    def _popup_trim_colors(self):
        menu = QMenu(self)
        self._style_menu(menu)
        self._fill_color_menu(
            menu, (('Match preset', None),) + WALL_COLORS,
            self._trim_name or 'Match preset', self._apply_trim_color,
            self._pick_custom_trim)
        menu.exec(self._trim_btn.mapToGlobal(QPoint(0, self._trim_btn.height())))

    def _apply_trim_color(self, hexv, name, notify=True):
        if name == 'Match preset' or not hexv:
            self._trim_hex = None
            self._trim_name = ''
            self._view.set_trim_color(None)
            self._restyle_swatch(self._trim_btn, self._current_trim_hex(), 'Preset')
        else:
            self._trim_hex = hexv
            self._trim_name = name
            self._view.set_trim_color(hexv)
            self._restyle_swatch(self._trim_btn, hexv, name)
        if notify:
            self._notify_colors()

    def _pick_custom_trim(self):
        picked = QColorDialog.getColor(QColor(self._current_trim_hex()), self, 'Trim color')
        if picked.isValid():
            self._apply_trim_color(picked.name(), 'Custom')

    def house_colors(self):
        """{'siding_color', 'trim_color'}: picked hex or None (= follow preset)."""
        return {'siding_color': self._wall_hex or None,
                'trim_color': getattr(self, '_trim_hex', None) or None}

    def set_house_colors(self, siding_hex=None, trim_hex=None):
        """Apply the project's saved siding / trim colours (no change callback)."""
        self._apply_wall_color(siding_hex, 'Custom' if siding_hex else 'Match preset',
                               notify=False)
        self._apply_trim_color(trim_hex, 'Custom' if trim_hex else 'Match preset',
                               notify=False)

    def _notify_colors(self):
        cb = getattr(self, 'on_colors_changed', None)
        if cb is not None:
            try:
                cb(self.house_colors())
            except Exception:
                _crash_log.note_swallowed('viewer3d.Viewer3DDialog._notify_colors')

    def _apply_shutter_color(self, hexv, name):
        if name == 'Auto' or not hexv:
            self._shutter_hex = None
            self._shutter_name = ''
            self._view.set_shutter_color(None)
            self._restyle_swatch(self._shutter_btn, self._current_shutter_hex(), 'Auto')
        else:
            self._shutter_hex = hexv
            self._shutter_name = name
            self._view.set_shutter_color(hexv)
            self._restyle_swatch(self._shutter_btn, hexv, name)

    def _pick_custom_wall(self):
        picked = QColorDialog.getColor(QColor(self._current_wall_hex()), self, 'Siding color')
        if picked.isValid():
            self._apply_wall_color(picked.name(), 'Custom')

    def _pick_custom_shutter(self):
        picked = QColorDialog.getColor(
            QColor(self._current_shutter_hex()), self, 'Shutter color')
        if picked.isValid():
            self._apply_shutter_color(picked.name(), 'Custom')

    def _on_upper(self, on):
        """Colonial walk bug 5: Upper floor off hides the upper floor's walls and slab."""
        self._upper_user_off = not on
        if on:
            self._upper_auto_off = False
        self._refresh()

    def _on_mode(self, on):
        self._view.set_mode('interior' if on else 'exterior')
        # Colonial walk bug 5: Interior looks into the first floor, so the upper floor
        # (its walls and its slab over the rooms) steps aside while Interior is on.
        up = getattr(self, '_upper', None)
        if up is None:
            return
        if on and up.isEnabled() and up.isChecked():
            self._upper_auto_off = True
            up.setChecked(False)
        elif not on and getattr(self, '_upper_auto_off', False):
            self._upper_auto_off = False
            up.setChecked(True)

    def reset_for_open(self):
        """Colonial walk bug 5: opening 3D again (F3) starts outside with every floor,
        not stuck in Interior with the upper slab floating."""
        it = getattr(self, '_interior', None)
        if it is not None and it.isChecked():
            it.blockSignals(True)
            it.setChecked(False)
            it.blockSignals(False)
            self._view.set_mode('exterior')
        self._upper_auto_off = False
        self._upper_user_off = False
        # A-frame walk bug 4: F3 also puts the camera back on the default outside view.
        wk = getattr(self, '_walk', None)
        if wk is not None and wk.isChecked():
            wk.blockSignals(True)
            wk.setChecked(False)
            wk.blockSignals(False)
            try:
                self._view.set_walk(False)
            except Exception:
                _crash_log.note_swallowed('viewer3d.Viewer3DDialog.reset_for_open')
        try:
            self._view.set_mode('exterior')
            self._view.reset_view()
            self._sync_view_combo('Corner')
        except Exception:
            _crash_log.note_swallowed('viewer3d.Viewer3DDialog.reset_for_open')

    def set_roof_material(self, key):
        cmb = getattr(self, '_roof_mat', None)
        if cmb is None:
            return
        idx = cmb.findData(str(key or DEFAULT_ROOF_MATERIAL))
        if idx >= 0 and idx != cmb.currentIndex():
            cmb.blockSignals(True)
            cmb.setCurrentIndex(idx)
            cmb.blockSignals(False)

    def _on_roof_material(self, _index):
        key = self._roof_mat.currentData() or DEFAULT_ROOF_MATERIAL
        hook = getattr(self, 'on_roof_material_picked', None)
        if hook is not None:
            try:
                hook(key)
            except RuntimeError:
                pass
            except Exception:
                _crash_log.note_swallowed('viewer3d.Viewer3DDialog._on_roof_material')
        self._refresh()

    def _on_roof(self, style):
        self._roof_style = style
        # Duplex walk bug 5: the pick is the plan's roof style before the rebuild, so F3 /
        # Refresh 3D (which rebuild from the plan) keep it.
        hook = getattr(self, 'on_roof_picked', None)
        if hook is not None:
            try:
                hook(style)
            except RuntimeError:
                pass
            except Exception:
                _crash_log.note_swallowed('viewer3d.Viewer3DDialog._on_roof')
        self._view.set_roof_style(style)
        self._refresh()

    def _on_view(self, name):
        az, el = camera_view(name, self._view.front_az())
        self._view.set_view(az, el)

    def _sync_view_combo(self, name='Corner'):
        """Barndo walk bug 4: the View list shows the camera the view really has."""
        cmb = getattr(self, '_camview', None)
        if cmb is None or cmb.currentText() == name:
            return
        cmb.blockSignals(True)
        cmb.setCurrentText(name)
        cmb.blockSignals(False)

    def _on_walk(self, on):
        self._view.set_walk(on)

    def set_story_items(self, items):
        self._story_items = list(items or ())
        self._view.set_story_items(self._story_items)

    def _refresh(self):
        if self._rebuild is None:
            return
        style = self._roof.currentText()
        fdn = self._fdn.currentData()
        stories = 2 if self._upper.isChecked() else 1
        shutters = self._shutters.currentData() or 'none'
        deck = self._deck.currentData() or 'none'
        depth = int(self._deck_depth.currentData() or DEFAULT_DECK_DEPTH_IN)
        self._view.set_shutter_style(shutters)
        self._view.set_deck(deck, depth / 12.0)
        try:
            faces = self._rebuild(style, foundation=fdn, stories=stories,
                                  shutters=shutters, deck=deck,
                                  deck_depth_in=depth)
        except TypeError:
            try:
                faces = self._rebuild(style, foundation=fdn, stories=stories,
                                      shutters=shutters)
            except TypeError:
                try:
                    faces = self._rebuild(style, foundation=fdn, stories=stories)
                except TypeError:
                    faces = self._rebuild(style)
        if faces is not None:
            self._view.set_model(faces, reset=False, items=getattr(self, '_story_items', None))
            self._seq_refresh()
            self._view.set_roof_style(style)
            self._view.set_foundation_name(self._fdn.currentText())

    def _on_save(self):
        import store_license
        if not store_license.allow(self):
            return
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(
            self, 'Save 3D Image', 'archcad_3d.png', 'PNG Image (*.png)')
        if not path:
            return
        if not path.lower().endswith('.png'):
            path += '.png'
        self._view.save_png(path, supersample=2)

def shutdown_all_3d_windows():
    """Destroy every 3D dialog and stop the dxbc worker before interpreter exit."""
    try:
        import d3d_shader_cache as dsc
        dsc.stop_background_compile(join=True, timeout=3.0, shutdown=True)
    except Exception:
        _crash_log.note_swallowed('viewer3d.shutdown_all_3d_windows')
        pass
    try:
        from PySide6.QtWidgets import QApplication
        import shiboken6
        app = QApplication.instance()
        if app is None:
            return
        for w in list(app.topLevelWidgets()):
            if type(w).__name__ not in ('Viewer3DDialog',):
                continue
            try:
                w._on_user_close = None
                w._denncad_prewarm = False
            except Exception:
                _crash_log.note_swallowed('viewer3d.shutdown_all_3d_windows')
                pass
            try:
                rel = getattr(getattr(w, '_view', None), 'release', None)
                if rel is not None:
                    rel()
            except Exception:
                _crash_log.note_swallowed('viewer3d.shutdown_all_3d_windows')
                pass
            try:
                w.close()
            except Exception:
                _crash_log.note_swallowed('viewer3d.shutdown_all_3d_windows')
                pass
            try:
                if shiboken6.isValid(w):
                    shiboken6.delete(w)
            except Exception:
                _crash_log.note_swallowed('viewer3d.shutdown_all_3d_windows')
                pass
        app.processEvents()
        try:
            import d3d_shader_cache as dsc
            dsc.stop_background_compile(join=True, timeout=3.0, shutdown=True)
        except Exception:
            _crash_log.note_swallowed('viewer3d.shutdown_all_3d_windows')
            pass
    except Exception:
        _crash_log.note_swallowed('viewer3d.shutdown_all_3d_windows')
        pass
