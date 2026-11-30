# Roof hardware geometry schema

Plan-inch data for hurricane ties, bottom-chord laterals, diagonals, the
gable brace, and the eave overhang. The 3D viewer on `cq-3d5`
(`viewer3d_roof_hw.py`, `2c1f226`) draws this dict. The estimator module
`roof_hardware_data.roof_hardware_points` returns it so the viewer can call
that function directly.

Nothing in this schema is saved to a `.acad` file.

## Function

```text
roof_hardware_points(*, bb, plate_z, pitch, eave_in, stations,
                     along_y=True, spacing_in=24.0, **kwargs) -> dict
```

| Argument    | Type | Meaning |
|-------------|------|---------|
| `bb`        | 4-tuple | `(minx, miny, maxx, maxy)` in plan inches |
| `plate_z`   | float | top-of-plate / bearing height, model Z inches |
| `pitch`     | float | rise per 12 |
| `eave_in`   | float | eave overhang, plan inches |
| `stations`  | list of float | truss (or rafter-pair) positions along the ridge, plan inches |
| `along_y`   | bool | `True`: ridge along Y, span along X |
| `spacing_in`| float | member spacing, inches (kept for the viewer signature) |

Optional kwargs used only by the estimator (the viewer does not pass them):
`roof_framing`, `cathedral_ceiling`, `rafter_size`, `truss_type`,
`include_gable_braces`.

## Returned dict (required keys)

All values are plan inches (Z is model Z, inches). List order is the order
the layout is built: ties by station (near plate, then far plate), laterals
from the first span station toward the far plate, diagonals along the same
chain, then the start-end gable brace and the far-end gable brace.

```text
{
  'overhang_in': float,
  'ties': [ {'x': float, 'y': float, 'z': float}, ... ],
  'laterals': [ {'x1': float, 'y1': float, 'x2': float, 'y2': float, 'z': float}, ... ],
  'diagonals': [ {'x1': float, 'y1': float, 'z1': float,
                  'x2': float, 'y2': float, 'z2': float}, ... ],
  'gable_braces': [ {'x1': float, 'y1': float, 'z1': float,
                     'x2': float, 'y2': float, 'z2': float}, ... ],
}
```

A single `gable_brace` dict is also accepted by the viewer's
`normalize_roof_hardware` and folded into `gable_braces`. This function
always returns the list form.

Layout rules (same as the viewer's local fallback):

- Two hurricane ties per station, one at each plate bearing, `z = plate_z`.
- Bottom-chord laterals about 10 ft (`120` in) on center along the span,
  stopping 18 in short of the far plate; if that yields none and the span
  is at least 96 in, one lateral at mid-span. `z = plate_z + 3.5`.
- One diagonal per bay between laterals (and from each wall to the nearest
  lateral), in the bottom-chord plane (`z1 = z2 = plate_z + 3.5`).
- One gable brace at each end: peak of the end truss down to the bottom
  chord of the first interior truss at mid-span, omitted when there is no
  interior station, the rise is under 4 in, the roof is a hip, or the roof
  is stick-built.

Stick-built calls (`roof_framing='stick'`) still return the five keys, with
`ties` filled and `laterals` / `diagonals` / `gable_braces` empty.

## Optional extra key

`ridge_type` is added only for stick-built calls:

- `2x8_ridge_board` — a 2x8 ridge board is deep enough and ceiling joists
  or rafter ties are present
- `engineered_ridge_beam` — the rafter plumb cut is deeper than a 2x8
  (7.25 in, IRC R802.3) or the ridge has no ceiling joists / rafter ties
  (cathedral). Size is not picked; the takeoff says "size by LVL supplier
  or licensed PE".

The viewer's `normalize_roof_hardware` copies only the five required keys,
so this extra key does not break its schema. Truss calls omit it, so the
raw dict keys match the viewer's fallback.


## Optional keys (eave, barge, lookouts)

These keys are added so the 3D viewer can draw the eave, fly rafter and
lookouts. They do not change the five required keys, their types, or their
order. Units are plan inches; `z` is at the plate unless a key notes
otherwise. Geometry uses the same `eave_in` / `overhang_in` already passed
into the function.

```text
'tail_ends':       [ (x, y, z), ... ]
                   One plumb-cut point per truss or rafter, at the
                   overhang, on both eaves. z = plate_z.

'subfascia_runs':  [ ((x1, y1, z), (x2, y2, z)), ... ]
                   One run per eave, at the tail ends, for the full
                   building length. The corners go out by the overhang
                   so they meet the barge lines (the overhang returns).
                   A hip roof has four eaves. z = plate_z.

'barge_lines':     [ ((x_eave, y_eave, z_eave), (x_ridge, y_ridge, z_ridge)), ... ]
                   One per rake side, offset past the gable wall by the
                   overhang, at roof pitch, from the eave corner to the
                   ridge. A gable has four (two rakes at each end).
                   z_eave is plate_z; z_ridge is plate_z plus the rise
                   over (half-span + overhang). Hip roofs have no rakes:
                   the list is empty.

'lookouts':        [ ((x1, y1, z), (x2, y2, z)), ... ]
                   24 in o.c. across the span, from the first inside
                   truss/rafter over the gable end to the barge, both
                   ends. Count is (floor(span_in / 24) + 1) * 2, the
                   same formula as the estimator takeoff. z follows the
                   roof plane so the outer end meets the barge. Empty
                   on a hip roof.

'gable_mode':      'dropped' or 'outlooker' for a truss roof
                   ('dropped' unless gable_mode is passed in),
                   and None for stick.
```

The required-key layout rules above are unchanged. Stick-built calls still
return the five required keys with `ties` filled and `laterals` /
`diagonals` / `gable_braces` empty, plus `ridge_type` and these optional
keys.
