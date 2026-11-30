"""CP: DennGL look defaults (offscreen, no GL)."""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from denngl_passes import frame_view as fv  # noqa: E402

CLASSIC_KEY_QUICK = (-0.4331, 0.7364, 0.5198)   # to_quick(viewer3d._LIGHT): the old DennGL sun
CORNER_CAM_AZ = -56.0                          # default Corner camera azimuth, atan2(x, z) (live 4:28 PM)


def _az(d):
    return math.degrees(math.atan2(d[0], d[2]))


def test_default_sun_is_side_lit_not_behind_the_camera(monkeypatch):
    monkeypatch.delenv('DENNCAD_DENNGL_SUN', raising=False)
    d = fv.default_sun_dir()
    assert abs(math.sqrt(sum(x * x for x in d)) - 1.0) < 1e-9
    assert abs(math.degrees(math.asin(d[1])) - 40.0) < 1e-6
    assert abs(_az(d) - 19.0) < 1e-6
    off = abs((_az(d) - CORNER_CAM_AZ + 180.0) % 360.0 - 180.0)
    assert 60.0 <= off <= 120.0                      # side light: shadows visible from Corner
    assert abs((_az(CLASSIC_KEY_QUICK) - CORNER_CAM_AZ + 180.0) % 360.0 - 180.0) < 20.0   # the bug


def test_default_sun_env_override(monkeypatch):
    monkeypatch.setenv('DENNCAD_DENNGL_SUN', '-90,30')
    d = fv.default_sun_dir()
    assert abs(_az(d) + 90.0) < 1e-6 and abs(math.degrees(math.asin(d[1])) - 30.0) < 1e-6
    monkeypatch.setenv('DENNCAD_DENNGL_SUN', 'junk')
    assert abs(_az(fv.default_sun_dir()) - 19.0) < 1e-6              # bad value -> default
    monkeypatch.setenv('DENNCAD_DENNGL_SUN', '0,120')                  # clamped elevation
    assert math.degrees(math.asin(fv.default_sun_dir()[1])) <= 89.0 + 1e-9
