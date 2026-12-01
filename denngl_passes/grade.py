"""Florida colour grade (CP, task 6.5): a 33^3 display-space 3D LUT baked in code.

Own work: a few analytic operations, no reference image was sampled or matched.
  1. split tone - slightly cool shadows, warm (sunlit) highlights, neutral mids
  2. vibrance  - saturation lift weighted toward less-saturated colours (lawn, sky)
  3. soft S-curve contrast in sRGB space
The LUT maps sRGB-encoded tonemapped colour -> graded sRGB colour.  Neutral greys stay
near-neutral, black stays black, the ramp is monotonic (tests in test_cp_grade.py).
"""
from __future__ import annotations

import numpy as np

LUT_SIZE = 33
GRADE_STRENGTH = 1.0          # tonemap mix; frame.sky['grade'] overrides (0 = off)
SHADOW_TINT = (0.975, 1.0, 1.03)
HIGHLIGHT_TINT = (1.025, 1.0, 0.96)
VIBRANCE = 0.22
CONTRAST = 0.12
_W = np.array([0.2126, 0.7152, 0.0722])


def _to_lin(s):
    return np.where(s <= 0.04045, s / 12.92, ((s + 0.055) / 1.055) ** 2.4)


def _to_srgb(c):
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1.0 / 2.4) - 0.055)


def _smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def florida_grade(srgb):
    """srgb: (..., 3) array in [0, 1] -> graded sRGB (..., 3)."""
    s = np.clip(np.asarray(srgb, dtype=np.float64), 0.0, 1.0)
    lin = _to_lin(s)
    ls = (s * _W).sum(-1, keepdims=True)
    k = _smooth(0.15, 0.75, ls)
    # fade the tint out at pure black and pure white so the end points stay put
    amt = _smooth(0.0, 0.08, ls) * (1.0 - _smooth(0.92, 1.0, ls))
    tint = np.asarray(SHADOW_TINT) * (1.0 - k) + np.asarray(HIGHLIGHT_TINT) * k
    lin = lin * (1.0 + (tint - 1.0) * amt)
    y = (lin * _W).sum(-1, keepdims=True)
    mx, mn = lin.max(-1, keepdims=True), lin.min(-1, keepdims=True)
    sat = (mx - mn) / np.maximum(mx, 1e-6)
    lin = y + (lin - y) * (1.0 + VIBRANCE * (1.0 - sat))
    out = _to_srgb(lin)
    out = out + CONTRAST * (out * out * (3.0 - 2.0 * out) - out)
    return np.clip(out, 0.0, 1.0)


def bake_lut(n: int = LUT_SIZE) -> np.ndarray:
    """(n, n, n, 4) float16 RGBA, indexed [b, g, r] (x = r fastest, the GL 3D texture layout)."""
    g = np.linspace(0.0, 1.0, n)
    b_, g_, r_ = np.meshgrid(g, g, g, indexing='ij')
    rgb = florida_grade(np.stack([r_, g_, b_], -1))
    out = np.ones((n, n, n, 4), dtype=np.float16)
    out[..., :3] = rgb
    return out
