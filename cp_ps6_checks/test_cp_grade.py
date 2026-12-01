"""CP task 6.5: Florida grade LUT (own code), exposure and haze balance."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from denngl_passes import grade, frame_view, sky_ibl, tonemap  # noqa: E402


def test_lut_shape_and_end_points():
    lut = grade.bake_lut()
    n = grade.LUT_SIZE
    assert lut.shape == (n, n, n, 4) and lut.dtype == np.float16
    assert np.abs(lut[0, 0, 0, :3].astype(float)).max() < 0.01           # black stays black
    assert lut[-1, -1, -1, :3].astype(float).min() > 0.97                # white stays white
    assert abs(float(lut[0, 0, -1, 0]) - float(grade.florida_grade([1.0, 0.0, 0.0])[0])) < 2e-3  # [b, g, r] layout


def test_grey_ramp_neutral_and_monotonic():
    g = np.linspace(0, 1, 64)
    out = grade.florida_grade(np.stack([g, g, g], -1))
    assert (out.max(-1) - out.min(-1)).max() < 0.03                      # greys stay near-neutral
    assert np.all(np.diff(out, axis=0) >= -1e-9)                          # monotonic per channel
    assert np.abs(out.mean(-1) - g).max() < 0.06                          # no big tone shift


def test_split_tone_and_vibrance():
    lo, hi = grade.florida_grade([0.2, 0.2, 0.2]), grade.florida_grade([0.8, 0.8, 0.8])
    assert lo[2] > lo[0] and hi[0] > hi[2]                                # cool shadows, warm highs
    lawn = np.array([0.30, 0.42, 0.20])
    o = grade.florida_grade(lawn)
    assert (o.max() - o.min()) > (lawn.max() - lawn.min())                # more saturated


def test_exposure_haze_and_shader():
    assert tonemap.KEY == 0.20
    assert frame_view.HAZE_DENSITY == 1.0e-5
    c = np.array(sky_ibl.haze_color((0.80, 0.70, 0.85)))
    h = np.array((0.80, 0.70, 0.85)) * 0.9
    w = np.array([0.2126, 0.7152, 0.0722])
    assert abs(c @ w - h @ w) < 1e-6                                      # same brightness
    assert (c.max() - c.min()) < (h.max() - h.min())                      # less tinted
    frag = (ROOT / 'shaders' / 'tonemap.frag.glsl').read_text()
    assert 'sampler3D u_lut' in frag and 'u_lut_mix' in frag
    src = (ROOT / 'denngl_passes' / 'tonemap.py').read_text()
    assert 'texture3d' in src and "'u_lut', self.lut, 3" in src
