# -*- coding: utf-8 -*-
"""Plan-inch roof hardware schema for the estimator and the 3D viewer.

The 3D viewer (cq-3d5 viewer3d_roof_hw.py) imports this module as
``roof_hardware_data`` and calls ``roof_hardware_points`` with the keyword
arguments below. Return value uses that viewer's plan-inch schema exactly
(same keys, units, ordering and types). See docs/roof-geometry-schema.md.

All coordinates are plan inches. Z is model Z, inches.
"""
from __future__ import annotations

import math

# Bottom-chord laterals, about 10 ft on center along the span.
# Same constant the 3D viewer's fallback uses (viewer3d_roof_hw.LATERAL_OC_IN).
LATERAL_OC_IN = 120.0

# Actual dressed depths (inches). Same numbers as code_tables.NOMINAL_TO_ACTUAL.
_ACTUAL_DEPTH_IN = {
    '2x4': 3.5,
    '2x6': 5.5,
    '2x8': 7.25,
    '2x10': 9.25,
    '2x12': 11.25,
}
RIDGE_2X8_DEPTH_IN = 7.25

# Optional extra key (the viewer ignores unknown keys).
RIDGE_TYPE_2X8 = '2x8_ridge_board'
RIDGE_TYPE_LVL = 'engineered_ridge_beam'

# Stock lengths used to nest truss bracing (owner: 10/12/16 ft + 10% waste).
BRACE_STOCK_FT = (10, 12, 16)


def _f(v, default=0.0):
    try:
        if v is None:
            return float(default)
        return float(v)
    except (TypeError, ValueError):
        return float(default)


def truss_stations_in(length_in, spacing_in):
    """Truss (or rafter-pair) stations along the eave, both end walls included."""
    length_in = float(length_in)
    spacing_in = float(spacing_in) or 24.0
    if length_in <= 0:
        return []
    total = int(math.floor(length_in / spacing_in)) + 1
    if total <= 1:
        return [0.0, length_in] if length_in > 0 else [0.0]
    return [i * spacing_in for i in range(total - 1)] + [length_in]


def plumb_cut_depth_in(rafter_size: str, pitch) -> float:
    """Plumb-cut depth of a rafter at the ridge, in inches.

    IRC R802.3: a ridge board shall be not less in depth than the cut end
    of the rafter. depth / cos(atan(pitch/12)), equivalently depth times
    sqrt(1 + (pitch/12)^2).
    """
    depth = _ACTUAL_DEPTH_IN.get(str(rafter_size).lower(), 5.5)
    p = max(0.0, _f(pitch))
    return depth * math.sqrt(1.0 + (p / 12.0) ** 2)


def ridge_needs_engineered(pitch, cathedral=False, rafter_size: str = '2x6') -> bool:
    """True when a 2x8 ridge board will not work.

    (a) the rafter plumb cut is deeper than a 2x8 (7.25 in), or
    (b) there are no ceiling joists or rafter ties (cathedral).
    """
    if cathedral:
        return True
    return plumb_cut_depth_in(rafter_size, pitch) > RIDGE_2X8_DEPTH_IN + 1e-9


def ridge_type_for_stick(pitch, cathedral=False, rafter_size: str = '2x6') -> str:
    """'engineered_ridge_beam' or '2x8_ridge_board'."""
    if ridge_needs_engineered(pitch, cathedral=cathedral, rafter_size=rafter_size):
        return RIDGE_TYPE_LVL
    return RIDGE_TYPE_2X8


def hardware_run_length_in(rec: dict) -> float:
    """Plan or 3D length of a laterals/diagonals/gable_braces run, inches."""
    if not rec:
        return 0.0
    dx = _f(rec.get('x2')) - _f(rec.get('x1'))
    dy = _f(rec.get('y2')) - _f(rec.get('y1'))
    if 'z1' in rec or 'z2' in rec:
        dz = _f(rec.get('z2')) - _f(rec.get('z1'))
        return math.hypot(dx, dy, dz)
    return math.hypot(dx, dy)


def roof_hardware_points(*, bb, plate_z, pitch, eave_in, stations,
                         along_y=True, spacing_in=24.0, **kwargs):
    """Return the plan-inch roof-hardware dict the 3D viewer draws.

    Required keyword arguments (same as
    viewer3d_roof_hw.resolve_roof_hardware / fallback_roof_hardware):

        bb          (minx, miny, maxx, maxy) plan inches
        plate_z     plate / bearing height, model Z inches
        pitch       rise per 12
        eave_in     eave overhang, plan inches
        stations    truss (or rafter-pair) positions along the ridge, inches
        along_y     True: ridge runs along Y, span is X (default)
        spacing_in  member spacing, inches (kept for the viewer signature)

    Optional kwargs (ignored by the viewer):

        roof_framing        'truss' (default) or 'stick'
        cathedral_ceiling   bool
        rafter_size         default '2x6'
        truss_type          e.g. 'hip' (no gable braces in a hip takeoff)
        include_gable_braces  override, default is not-hip

    Returns a dict:

        {
          'overhang_in': float,
          'ties': [ {'x', 'y', 'z'}, ... ],
          'laterals': [ {'x1', 'y1', 'x2', 'y2', 'z'}, ... ],
          'diagonals': [ {'x1', 'y1', 'z1', 'x2', 'y2', 'z2'}, ... ],
          'gable_braces': [ {'x1', 'y1', 'z1', 'x2', 'y2', 'z2'}, ... ],
        }

    For a stick-built roof an extra key ``ridge_type`` is added:
    ``2x8_ridge_board`` or ``engineered_ridge_beam``. The viewer's
    normalize_roof_hardware ignores unknown keys, so this does not break
    its schema. Truss calls omit the key so the raw dict matches the
    viewer's fallback keys.
    """
    minx, miny, maxx, maxy = (_f(v) for v in bb)
    z_plate = _f(plate_z)
    z_chord = z_plate + 3.5
    pitch = max(1.0, _f(pitch, 4.0))
    eave = max(0.0, _f(eave_in))
    stations = [_f(s) for s in (stations or [])]
    framing = str(kwargs.get('roof_framing') or 'truss').lower()
    is_stick = framing.startswith('stick')
    cathedral = bool(kwargs.get('cathedral_ceiling', False))
    truss_type = str(kwargs.get('truss_type') or '').lower()
    if 'include_gable_braces' in kwargs:
        want_gable = bool(kwargs.get('include_gable_braces'))
    else:
        want_gable = (truss_type != 'hip') and not is_stick

    ties = []
    laterals = []
    diagonals = []
    gable_braces = []
    empty = {
        'overhang_in': eave, 'ties': ties, 'laterals': laterals,
        'diagonals': diagonals, 'gable_braces': gable_braces,
    }

    if is_stick:
        empty['ridge_type'] = ridge_type_for_stick(
            pitch, cathedral=cathedral,
            rafter_size=str(kwargs.get('rafter_size') or '2x6'))

    if len(stations) < 1:
        return empty

    if along_y:
        a0, a1 = minx, maxx
        mid = (minx + maxx) / 2.0
        rise = ((maxx - minx) / 2.0) * (pitch / 12.0)
        for y in stations:
            ties.append({'x': minx, 'y': y, 'z': z_plate})
            ties.append({'x': maxx, 'y': y, 'z': z_plate})

        def span_pt(a, b):
            return a, b
    else:
        a0, a1 = miny, maxy
        mid = (miny + maxy) / 2.0
        rise = ((maxy - miny) / 2.0) * (pitch / 12.0)
        for x in stations:
            ties.append({'x': x, 'y': miny, 'z': z_plate})
            ties.append({'x': x, 'y': maxy, 'z': z_plate})

        def span_pt(a, b):
            return b, a

    # Stick-built roofs use this function for tie positions, overhang and
    # ridge type only. Truss laterals / diagonals / gable braces stay off.
    if is_stick:
        return empty

    y0, y1 = stations[0], stations[-1]
    xs = []
    x = a0 + LATERAL_OC_IN
    while x <= a1 - 18.0:
        xs.append(x)
        x += LATERAL_OC_IN
    if not xs and (a1 - a0) >= 96.0:
        xs.append((a0 + a1) / 2.0)
    for a in xs:
        x1, yA = span_pt(a, y0)
        x2, yB = span_pt(a, y1)
        laterals.append({'x1': x1, 'y1': yA, 'x2': x2, 'y2': yB, 'z': z_chord})

    # Diagonals in the bottom-chord plane, one per bay between laterals
    # (and from each wall to the nearest lateral).
    chain = [a0] + xs + [a1]
    for i in range(len(chain) - 1):
        a, b = chain[i], chain[i + 1]
        if abs(b - a) < 24.0:
            continue
        x1, yA = span_pt(a, y0)
        x2, yB = span_pt(b, y1)
        diagonals.append({
            'x1': x1, 'y1': yA, 'z1': z_chord,
            'x2': x2, 'y2': yB, 'z2': z_chord,
        })

    # One gable brace at each end: peak of the end truss down to the
    # bottom chord of the first interior truss at mid-span.
    z_peak = z_chord + rise
    if want_gable and len(stations) >= 2 and rise >= 4.0:
        interior = stations[1]
        gx, gy = span_pt(mid, stations[0])
        ix, iy = span_pt(mid, interior)
        gable_braces.append({
            'x1': gx, 'y1': gy, 'z1': z_peak,
            'x2': ix, 'y2': iy, 'z2': z_chord,
        })
        if stations[-1] != stations[0]:
            interior2 = stations[-2]
            gx2, gy2 = span_pt(mid, stations[-1])
            ix2, iy2 = span_pt(mid, interior2)
            gable_braces.append({
                'x1': gx2, 'y1': gy2, 'z1': z_peak,
                'x2': ix2, 'y2': iy2, 'z2': z_chord,
            })

    return empty
