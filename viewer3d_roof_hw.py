"""Plan-inch roof hardware for the 3D framing view.

Hurricane ties, bottom-chord laterals, diagonals, and a gable brace
are drawn from a small dict. QB's estimator data function will return
this schema; until that lands, a local fallback fills the same keys.

Schema, all values in plan inches (Z is model Z, inches):

    {
      'overhang_in': float,
      'ties': [ {'x': float, 'y': float, 'z': float}, ... ],
      'laterals': [ {'x1':, 'y1':, 'x2':, 'y2':, 'z':}, ... ],
      'diagonals': [ {'x1':, 'y1':, 'z1':, 'x2':, 'y2':, 'z2':}, ... ],
      'gable_braces': [ {'x1':, 'y1':, 'z1':, 'x2':, 'y2':, 'z2':}, ... ],
    }

A single 'gable_brace' dict is also accepted and folded into the list.
Nothing here is saved to a .acad file or written into a takeoff.

Optional eave / rake keys (docs/roof-geometry-schema.md) are copied only
when the provider sends them: 'tail_ends', 'subfascia_runs',
'barge_lines', 'lookouts' and 'gable_mode'. When they are absent the
normalized spec has exactly the five keys above and the 3D frame is
drawn exactly as before. overhang_members() turns them into boards
(2x6 subfascia, 2x6 fly rafters, 2x4 flat lookouts, 2x4 corner returns).
"""
from __future__ import annotations

import importlib
import math

# Bottom-chord laterals, about 10 ft on center along the span.
LATERAL_OC_IN = 120.0

# Optional eave / rake keys. Absent keys keep the old drawing.
OPTIONAL_RUN_KEYS = ('subfascia_runs', 'barge_lines', 'lookouts')
OPTIONAL_KEYS = ('tail_ends',) + OPTIONAL_RUN_KEYS
GABLE_MODES = ('dropped', 'outlooker')

# Board sections, inches (width across the run, depth down from the top).
SUBFASCIA_W, SUBFASCIA_D = 1.5, 5.5   # 2x6 on edge, nailed to the tail ends
BARGE_W, BARGE_D = 1.5, 5.5           # 2x6 fly rafter on each rake
LOOKOUT_W, LOOKOUT_D = 3.5, 1.5       # 2x4 flat
RETURN_W, RETURN_D = 1.5, 3.5         # 2x4 level return at each eave corner
# Plan distance at which a barge eave end meets a subfascia end.
CORNER_TOL_IN = 2.0
# Viewer top chords sit 3.5 in above the plate (heel), see viewer3d.
HEEL_IN = 3.5

# Roof framing, read the same way as estimator.normalize_roof_framing /
# estimator.roof_framing_from_acad (key estimator.roof_framing; a missing
# or blank value is stick, as old files calculated at d7bd24f). Mirrored
# here so the 3D view does not import the estimator.
ROOF_FRAMING_WHEN_MISSING = 'stick'
_TRUSS_WORDS = ('truss', 'trusses')
_STICK_WORDS = ('stick', 'stick-built', 'stick built', 'rafter', 'rafters',
                'stick-built (rafters)')


def normalize_roof_framing(value, *, missing=ROOF_FRAMING_WHEN_MISSING):
    """'stick' or 'truss'. None, blank, or unknown text uses *missing*."""
    if value is None:
        return missing
    text = str(value).strip().lower()
    if not text:
        return missing
    if text in _TRUSS_WORDS:
        return 'truss'
    if text in _STICK_WORDS:
        return 'stick'
    return missing


def roof_framing_from_acad(data):
    """Stick or truss from a .acad JSON (or a bare estimator blob)."""
    if not isinstance(data, dict):
        return ROOF_FRAMING_WHEN_MISSING
    est = data.get('estimator')
    if not isinstance(est, dict):
        est = data if ('items' not in data and 'layers' not in data) else {}
    if 'roof_framing' not in est:
        return ROOF_FRAMING_WHEN_MISSING
    return normalize_roof_framing(est.get('roof_framing'))

# Optional callable, or a module attribute QB can drop later.
# Signature: fn(*, bb, plate_z, pitch, eave_in, stations, along_y, spacing_in) -> dict
_PROVIDER = None


def set_roof_hardware_provider(fn):
    """Install (or clear, with None) the plan-inch data function."""
    global _PROVIDER
    _PROVIDER = fn


def get_roof_hardware_provider():
    """Return the installed provider, or QB's module if it is importable."""
    if _PROVIDER is not None:
        return _PROVIDER
    try:
        mod = importlib.import_module('roof_hardware_data')
    except ImportError:
        return None
    return getattr(mod, 'roof_hardware_points', None)


def _f(v, default=0.0):
    try:
        if v is None:
            return float(default)
        return float(v)
    except (TypeError, ValueError):
        return float(default)


def _point(rec, *keys, z_default=0.0):
    """Accept a dict or an (x, y) / (x, y, z) sequence."""
    if rec is None:
        return None
    if isinstance(rec, (tuple, list)):
        if len(rec) < 2:
            return None
        x, y = _f(rec[0]), _f(rec[1])
        z = _f(rec[2], z_default) if len(rec) >= 3 else _f(z_default)
        return {'x': x, 'y': y, 'z': z}
    if not isinstance(rec, dict):
        return None
    if 'x' in rec and 'y' in rec:
        return {'x': _f(rec['x']), 'y': _f(rec['y']),
                'z': _f(rec.get('z'), z_default)}
    return None


def _run2d(rec, z_default=0.0):
    if rec is None:
        return None
    if isinstance(rec, dict):
        if not all(k in rec for k in ('x1', 'y1', 'x2', 'y2')):
            return None
        return {
            'x1': _f(rec['x1']), 'y1': _f(rec['y1']),
            'x2': _f(rec['x2']), 'y2': _f(rec['y2']),
            'z': _f(rec.get('z'), z_default),
        }
    return None


def _run3d(rec):
    if rec is None:
        return None
    if isinstance(rec, dict):
        need = ('x1', 'y1', 'z1', 'x2', 'y2', 'z2')
        if not all(k in rec for k in need):
            return None
        return {k: _f(rec[k]) for k in need}
    return None


def _seg3(rec, z_default=0.0):
    """((x1, y1, z1), (x2, y2, z2)) or an x1..z2 dict -> x1..z2 dict."""
    if rec is None:
        return None
    if isinstance(rec, dict):
        if not all(k in rec for k in ('x1', 'y1', 'x2', 'y2')):
            return None
        z = _f(rec.get('z'), z_default)
        return {
            'x1': _f(rec['x1']), 'y1': _f(rec['y1']), 'z1': _f(rec.get('z1'), z),
            'x2': _f(rec['x2']), 'y2': _f(rec['y2']), 'z2': _f(rec.get('z2'), z),
        }
    if isinstance(rec, (tuple, list)) and len(rec) == 2:
        a = _point(rec[0], z_default=z_default)
        b = _point(rec[1], z_default=z_default)
        if a and b:
            return {'x1': a['x'], 'y1': a['y'], 'z1': a['z'],
                    'x2': b['x'], 'y2': b['y'], 'z2': b['z']}
    return None


def has_overhang_keys(spec):
    """True when the spec carries any optional eave / rake key."""
    return isinstance(spec, dict) and any(k in spec for k in OPTIONAL_KEYS)


def normalize_roof_hardware(raw, plate_z=0.0, eave_in=0.0):
    """Coerce a provider or fallback dict into the drawing schema."""
    src = raw if isinstance(raw, dict) else {}
    z_plate = _f(plate_z)
    z_chord = z_plate + 3.5
    ties = []
    for rec in src.get('ties') or []:
        pt = _point(rec, z_default=z_plate)
        if pt:
            ties.append(pt)
    laterals = []
    for rec in src.get('laterals') or []:
        run = _run2d(rec, z_default=z_chord)
        if run:
            laterals.append(run)
    diagonals = []
    for rec in src.get('diagonals') or []:
        run = _run3d(rec)
        if run:
            diagonals.append(run)
    braces = []
    gable = src.get('gable_braces', src.get('gable_brace'))
    if isinstance(gable, dict):
        gable = [gable]
    for rec in gable or []:
        run = _run3d(rec)
        if run:
            braces.append(run)
    out = {
        'overhang_in': _f(src.get('overhang_in'), eave_in),
        'ties': ties,
        'laterals': laterals,
        'diagonals': diagonals,
        'gable_braces': braces,
    }
    # Optional keys: copied only when present, so old specs stay 5 keys.
    if 'tail_ends' in src:
        pts = (_point(rec, z_default=z_plate) for rec in src.get('tail_ends') or [])
        out['tail_ends'] = [p for p in pts if p]
    for key in OPTIONAL_RUN_KEYS:
        if key in src:
            runs = (_seg3(rec, z_default=z_plate) for rec in src.get(key) or [])
            out[key] = [r for r in runs if r]
    if 'gable_mode' in src:
        mode = str(src.get('gable_mode') or '').lower()
        out['gable_mode'] = mode if mode in GABLE_MODES else None
    return out


def _unit(dx, dy):
    n = math.hypot(dx, dy)
    if n < 1e-9:
        return None
    return dx / n, dy / n


def overhang_members(spec, plate_z, pitch, bb):
    """Eave and rake boards from the optional keys, model inches.

    Returns {'subfascia', 'barge', 'lookout', 'return'}: lists of
    {'p0', 'p1', 'w', 'd'} where p0 / p1 are the top centerline ends and
    the board hangs d inches below them (plumb ends). Every list is empty
    when the spec has no optional keys or the overhang is under 0.2 in.

    The schema puts the eave datum at plate_z at the overhang. The viewer's
    rafter tops are HEEL_IN above the plate at the wall and drop
    overhang * pitch / 12 to the tail, so every optional z is lifted by
    HEEL_IN - overhang * pitch / 12 to sit on the rafter-top plane.
    """
    out = {'subfascia': [], 'barge': [], 'lookout': [], 'return': []}
    if not has_overhang_keys(spec):
        return out
    eave = max(0.0, _f(spec.get('overhang_in')))
    if eave < 0.2:
        return out
    p = max(1.0, _f(pitch, 4.0))
    dz = HEEL_IN - eave * (p / 12.0)
    minx, miny, maxx, maxy = (_f(v) for v in bb)
    cx, cy = (minx + maxx) / 2.0, (miny + maxy) / 2.0

    def outward(r):
        """Plan unit normal of a run that points away from the building."""
        u = _unit(r['x2'] - r['x1'], r['y2'] - r['y1'])
        if u is None:
            return None
        nx, ny = -u[1], u[0]
        mx, my = (r['x1'] + r['x2']) / 2.0, (r['y1'] + r['y2']) / 2.0
        if (mx - cx) * nx + (my - cy) * ny < 0:
            nx, ny = -nx, -ny
        return nx, ny

    def board(x1, y1, z1, x2, y2, z2, w, d):
        return {'p0': (x1, y1, z1), 'p1': (x2, y2, z2), 'w': w, 'd': d}

    # 2x6 subfascia on the outside of the tail ends (outer face at
    # overhang + 1.5), corner to corner along each eave.
    subs = []
    for r in spec.get('subfascia_runs') or []:
        n = outward(r)
        if n is None:
            continue
        o = SUBFASCIA_W / 2.0
        subs.append(r)
        out['subfascia'].append(board(
            r['x1'] + n[0] * o, r['y1'] + n[1] * o, r['z1'] + dz,
            r['x2'] + n[0] * o, r['y2'] + n[1] * o, r['z2'] + dz,
            SUBFASCIA_W, SUBFASCIA_D))

    # 2x6 fly rafter, outer face flush with the rake line, at pitch.
    for r in spec.get('barge_lines') or []:
        n = outward(r)
        if n is None:
            continue
        o = BARGE_W / 2.0
        out['barge'].append(board(
            r['x1'] - n[0] * o, r['y1'] - n[1] * o, r['z1'] + dz,
            r['x2'] - n[0] * o, r['y2'] - n[1] * o, r['z2'] + dz,
            BARGE_W, BARGE_D))
        # Overhang return: where the barge's eave end meets a subfascia
        # end, a level 2x4 runs from that corner back toward the wall,
        # just inside the fly rafter, for the overhang length.
        ex, ey = r['x1'], r['y1']
        hit = None
        for s_run in subs:
            for sx, sy in ((s_run['x1'], s_run['y1']), (s_run['x2'], s_run['y2'])):
                if math.hypot(sx - ex, sy - ey) <= CORNER_TOL_IN:
                    hit = (sx, sy)
                    break
            if hit:
                break
        u = _unit(r['x2'] - r['x1'], r['y2'] - r['y1'])
        if hit and u is not None:
            o2 = BARGE_W + RETURN_W / 2.0
            bx, by = ex - n[0] * o2, ey - n[1] * o2
            zt = r['z1'] + dz
            out['return'].append(board(
                bx, by, zt, bx + u[0] * eave, by + u[1] * eave, zt,
                RETURN_W, RETURN_D))

    # 2x4 flat lookouts, inner truss to the inside face of the barge.
    for r in spec.get('lookouts') or []:
        u = _unit(r['x2'] - r['x1'], r['y2'] - r['y1'])
        if u is None:
            continue
        ln = math.hypot(r['x2'] - r['x1'], r['y2'] - r['y1'])
        trim = min(BARGE_W, max(0.0, ln - 1.0))
        out['lookout'].append(board(
            r['x1'], r['y1'], r['z1'] + dz,
            r['x2'] - u[0] * trim, r['y2'] - u[1] * trim, r['z2'] + dz,
            LOOKOUT_W, LOOKOUT_D))
    return out


def fallback_roof_hardware(bb, plate_z, pitch, eave_in, stations,
                           along_y=True, spacing_in=24.0):
    """Local plan-inch layout used until QB's data function is wired.

    Two hurricane ties per truss (each plate bearing). Bottom-chord
    laterals about 10 ft o.c. along the span, diagonals in the chord
    plane, and one gable brace at each end truss.
    """
    minx, miny, maxx, maxy = (float(v) for v in bb)
    z_plate = float(plate_z)
    z_chord = z_plate + 3.5
    pitch = max(1.0, float(pitch or 4))
    eave = max(0.0, float(eave_in or 0.0))
    stations = [float(s) for s in (stations or [])]
    ties = []
    laterals = []
    diagonals = []
    gable_braces = []
    if len(stations) < 1:
        return {
            'overhang_in': eave, 'ties': ties, 'laterals': laterals,
            'diagonals': diagonals, 'gable_braces': gable_braces,
        }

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
    if len(stations) >= 2 and rise >= 4.0:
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

    return {
        'overhang_in': eave,
        'ties': ties,
        'laterals': laterals,
        'diagonals': diagonals,
        'gable_braces': gable_braces,
    }


def resolve_roof_hardware(bb, plate_z, pitch, eave_in, stations,
                          along_y=True, spacing_in=24.0, provider=None,
                          roof_style=None, roof_framing=None):
    """Return a normalized spec from the provider, or the local fallback.

    roof_style='hip' asks the provider for a hip (truss_type='hip') and
    always clears barge_lines and lookouts: a hip has no rakes.
    roof_framing ('stick' / 'truss', already normalized by the caller) is
    passed through as the provider's roof_framing kwarg. A provider that
    does not take the extra kwargs is called with the seven base ones.
    """
    fn = provider if provider is not None else get_roof_hardware_provider()
    hip = str(roof_style or '').lower() == 'hip'
    raw = None
    if fn is not None:
        kw = dict(bb=bb, plate_z=plate_z, pitch=pitch, eave_in=eave_in,
                  stations=stations, along_y=along_y, spacing_in=spacing_in)
        extra = {}
        if roof_framing is not None:
            extra['roof_framing'] = roof_framing
        if hip:
            extra['truss_type'] = 'hip'
            if roof_framing == 'stick':
                extra['stick_roof_style'] = 'hip'
        if extra:
            try:
                raw = fn(**extra, **kw)
            except TypeError:
                raw = fn(**kw)
        else:
            raw = fn(**kw)
    if not isinstance(raw, dict):
        raw = fallback_roof_hardware(
            bb, plate_z, pitch, eave_in, stations,
            along_y=along_y, spacing_in=spacing_in)
    spec = normalize_roof_hardware(raw, plate_z=plate_z, eave_in=eave_in)
    if hip:
        for key in ('barge_lines', 'lookouts'):
            if key in spec:
                spec[key] = []
    return spec
