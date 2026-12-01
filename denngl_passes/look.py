"""Look options for the round-4 effects (CP task 9.x).

look_options(targets, gpu) -> dict merged from LOOK_DEFAULTS, the widget attribute
``gpu.view._denngl_look`` (a dict; the live harness and a future UI toggle set it) and
``Frame.targets['look']`` (per frame, highest priority).  Unknown keys are ignored and values are
coerced to the default's type, so a bad setting can never reach a shader as NaN.
"""
from __future__ import annotations

import math

EV_LIMIT = 4.0                # exposure compensation clamp (stops)

LOOK_DEFAULTS = {
    'contact': True,          # screen-space contact shadows (Tier.contact_shadows gates it too)
    'film': True,             # film grain + vignette (Tier.film_grain / Tier.vignette; off on Low)
    'ev': 0.0,                # camera exposure compensation in stops, on top of auto exposure
}


def _coerce(default, v):
    try:
        if isinstance(default, bool):
            if isinstance(v, str):
                return v.strip().lower() not in ('0', 'off', 'false', 'no', '')
            return bool(v)
        if isinstance(default, float):
            f = float(v)
            return f if math.isfinite(f) else default
        if isinstance(default, str):
            return str(v).strip().lower()
    except (TypeError, ValueError):
        return default
    return v


def look_options(targets=None, gpu=None) -> dict:
    out = dict(LOOK_DEFAULTS)
    srcs = []
    v = getattr(gpu, 'view', None) if gpu is not None else None
    srcs.append(getattr(v, '_denngl_look', None))
    srcs.append((targets or {}).get('look'))
    for src in srcs:
        if not isinstance(src, dict):
            continue
        for k, val in src.items():
            if k in LOOK_DEFAULTS:
                out[k] = _coerce(LOOK_DEFAULTS[k], val)
    out['ev'] = min(max(out['ev'], -EV_LIMIT), EV_LIMIT)
    return out
