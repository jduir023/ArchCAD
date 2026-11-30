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
"""
from __future__ import annotations

import importlib
import math

# Bottom-chord laterals, about 10 ft on center along the span.
LATERAL_OC_IN = 120.0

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
    return {
        'overhang_in': _f(src.get('overhang_in'), eave_in),
        'ties': ties,
        'laterals': laterals,
        'diagonals': diagonals,
        'gable_braces': braces,
    }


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
                          along_y=True, spacing_in=24.0, provider=None):
    """Return a normalized spec from the provider, or the local fallback."""
    fn = provider if provider is not None else get_roof_hardware_provider()
    raw = None
    if fn is not None:
        raw = fn(
            bb=bb, plate_z=plate_z, pitch=pitch, eave_in=eave_in,
            stations=stations, along_y=along_y, spacing_in=spacing_in)
    if not isinstance(raw, dict):
        raw = fallback_roof_hardware(
            bb, plate_z, pitch, eave_in, stations,
            along_y=along_y, spacing_in=spacing_in)
    return normalize_roof_hardware(raw, plate_z=plate_z, eave_in=eave_in)
