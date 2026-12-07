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


def station_count(length_in, spacing_in) -> int:
    """Rafter pairs / trusses / joists along a run, both ends included:
    ceil(L / s) + 1, so no bay is wider than the spacing (GC-check-B4 B4-7,
    owner formula (L/s + 1) rounded up; IRC R802.4 spacing is a maximum).
    Exact multiples are unchanged (480/16 -> 31)."""
    length_in = float(length_in or 0.0)
    spacing_in = float(spacing_in or 0.0) or 24.0
    if length_in <= 0:
        return 0
    return int(math.ceil(length_in / spacing_in - 1e-9)) + 1


def truss_stations_in(length_in, spacing_in):
    """Truss (or rafter-pair) stations along the eave, both end walls included.
    The last bay is the short one (station_count)."""
    length_in = float(length_in)
    spacing_in = float(spacing_in) or 24.0
    if length_in <= 0:
        return []
    total = station_count(length_in, spacing_in)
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


def gable_roof_geometry(span_ft, ridge_at=0.5, pitch=4.0, ov1_ft=0.0, ov2_ft=0.0):
    """One gable geometry from the drawing, for the stick takeoff, trusses
    and the 3D view (GC-check-INTEG-28a4434 B).

    span_ft is the plate-to-plate span, ridge_at the ridge as a fraction of
    it from the low edge. Owner ruling (Dec 6 2026, 9:17 PM CT): with the ridge off-centre BOTH
    slopes keep the drawn pitch and the eave heights differ. The peak sits
    the longest run times the pitch above the plate; each face's eave
    (heel) sits its own run below that, so the short side's eave is raised
    by (long run - short run) x pitch / 12.
    ov1_ft / ov2_ft are the eave overhangs on the low / far side (plan ft).

    Returns run1, run2 (ft), rise (ft, plate to peak = the long side's
    eave plate), eave_rise1, eave_rise2 (ft, each face's heel above the
    plate, 0 on the long side), slope1, slope2 (both pitch / 12), pitch1,
    pitch2 (both the drawn pitch), fac1, fac2 (slope factors) and len1,
    len2 (sloped rafter length incl. overhang, ft).
    """
    try:
        t = float(ridge_at)
    except (TypeError, ValueError):
        t = 0.5
    t = max(0.08, min(0.92, t))
    span = max(0.0, float(span_ft or 0.0))
    p = max(0.0, float(pitch or 0.0))
    run1, run2 = span * t, span * (1.0 - t)
    slope1 = slope2 = p / 12.0
    rise = max(run1, run2) * slope1
    eave1 = rise - run1 * slope1
    eave2 = rise - run2 * slope2
    fac1 = math.sqrt(1.0 + slope1 ** 2)
    fac2 = math.sqrt(1.0 + slope2 ** 2)
    return {
        't': t, 'run1': run1, 'run2': run2, 'rise': rise,
        'eave_rise1': eave1, 'eave_rise2': eave2,
        'slope1': slope1, 'slope2': slope2,
        'pitch1': slope1 * 12.0, 'pitch2': slope2 * 12.0,
        'fac1': fac1, 'fac2': fac2,
        'len1': (run1 + float(ov1_ft or 0.0)) * fac1,
        'len2': (run2 + float(ov2_ft or 0.0)) * fac2,
        'offset': abs(t - 0.5) > 1e-6,
    }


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


def gable_lookout_count(span_in: float, eave_in: float | None = None,
                        pitch: float | None = None) -> int:
    """Lookouts on both gable ends.

    With the eave overhang and pitch (OWNER6, GC P1-S7, the count the
    estimator lists): 24 in o.c. along each rake on the slope, eave edge to
    ridge, 4 rakes = 4 x ceil(rake / 24). Without them (legacy callers):
    (floor(span_in / 24) + 1) * 2.
    """
    if span_in <= 0:
        return 0
    if eave_in is not None and pitch is not None:
        rake = ((float(span_in) / 2.0 + float(eave_in))
                * math.sqrt(1.0 + (float(pitch) / 12.0) ** 2))
        return 4 * int(math.ceil(rake / 24.0 - 1e-9))
    return (int(math.floor(float(span_in) / 24.0)) + 1) * 2


def _overhang_draw_keys(*, bb, plate_z, pitch, eave, stations, along_y,
                        is_stick, is_hip, gable_mode):
    """Optional plan-inch keys so the 3D viewer can draw eaves, barges and lookouts.

    Tuples are exactly the shapes Code Queen asked for. Z is at the plate
    unless a key notes otherwise (barge and lookouts follow roof pitch).
    """
    minx, miny, maxx, maxy = (_f(v) for v in bb)
    z_plate = _f(plate_z)
    pitch = max(1.0, _f(pitch, 4.0))
    eave = max(0.0, _f(eave))
    stations = [_f(s) for s in (stations or [])]
    tail_ends = []
    subfascia_runs = []
    barge_lines = []
    lookouts = []
    mode = None if is_stick else (gable_mode if gable_mode in ('dropped', 'outlooker')
                                  else 'dropped')

    if along_y:
        s0, s1, r0, r1 = minx, maxx, miny, maxy

        def xy(span_pos, ridge_pos):
            return span_pos, ridge_pos
    else:
        s0, s1, r0, r1 = miny, maxy, minx, maxx

        def xy(span_pos, ridge_pos):
            return ridge_pos, span_pos

    def xyz(span_pos, ridge_pos, z=z_plate):
        x, y = xy(span_pos, ridge_pos)
        return (x, y, z)

    e_lo, e_hi = s0 - eave, s1 + eave
    g_lo, g_hi = r0 - eave, r1 + eave
    mid_s = (s0 + s1) / 2.0
    half = abs(s1 - s0) / 2.0
    z_ridge = z_plate + (half + eave) * (pitch / 12.0)

    for r in stations:
        tail_ends.append(xyz(e_lo, r, z_plate))
        tail_ends.append(xyz(e_hi, r, z_plate))

    # One run per eave, full building length, corners out to the barge.
    subfascia_runs.append((xyz(e_lo, g_lo), xyz(e_lo, g_hi)))
    subfascia_runs.append((xyz(e_hi, g_lo), xyz(e_hi, g_hi)))
    if is_hip:
        subfascia_runs.append((xyz(e_lo, g_lo), xyz(e_hi, g_lo)))
        subfascia_runs.append((xyz(e_lo, g_hi), xyz(e_hi, g_hi)))

    if (not is_hip) and stations:
        for g in (g_lo, g_hi):
            barge_lines.append((xyz(e_lo, g, z_plate), xyz(mid_s, g, z_ridge)))
            barge_lines.append((xyz(e_hi, g, z_plate), xyz(mid_s, g, z_ridge)))

        def z_plane(span_pos):
            if span_pos <= mid_s:
                den = mid_s - e_lo
                t = 0.0 if abs(den) < 1e-9 else (span_pos - e_lo) / den
                return z_plate + t * (z_ridge - z_plate)
            den = e_hi - mid_s
            t = 0.0 if abs(den) < 1e-9 else (span_pos - mid_s) / den
            return z_ridge + t * (z_plate - z_ridge)

        # OWNER6: 24 in along each rake on the slope, from the eave edge
        # up both rakes (same count as the list, gable_lookout_count).
        n_side = gable_lookout_count(abs(s1 - s0), eave, pitch) // 4
        # Spread evenly from each gable wall line up to the ridge, so every
        # lookout sits over the end wall and the first rafter.
        step = half / n_side if n_side else 0.0
        xs = ([s0 + i * step for i in range(n_side)]
              + [s1 - i * step for i in range(n_side)])
        if len(stations) >= 2:
            inner_lo, inner_hi = stations[1], stations[-2]
            for s in xs:
                z = z_plane(s)
                lookouts.append((xyz(s, inner_lo, z), xyz(s, g_lo, z)))
                lookouts.append((xyz(s, inner_hi, z), xyz(s, g_hi, z)))

    return {
        'tail_ends': tail_ends,
        'subfascia_runs': subfascia_runs,
        'barge_lines': barge_lines,
        'lookouts': lookouts,
        'gable_mode': mode,
    }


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
    if is_stick:
        is_hip = str(kwargs.get('stick_roof_style') or '').lower() == 'hip'
        gable_mode = None
    else:
        is_hip = (truss_type == 'hip')
        raw_mode = str(kwargs.get('gable_mode') or '').lower()
        gable_mode = raw_mode if raw_mode in ('dropped', 'outlooker') else 'dropped'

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

    def _attach_overhang():
        empty.update(_overhang_draw_keys(
            bb=(minx, miny, maxx, maxy), plate_z=z_plate, pitch=pitch,
            eave=eave, stations=stations, along_y=along_y,
            is_stick=is_stick, is_hip=is_hip, gable_mode=gable_mode))

    if len(stations) < 1:
        _attach_overhang()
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

    # Stick-built roofs use this function for tie positions, overhang,
    # ridge type, and the optional eave/barge/lookout keys. Truss laterals
    # / diagonals / gable braces stay off.
    if is_stick:
        _attach_overhang()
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

    _attach_overhang()
    return empty
