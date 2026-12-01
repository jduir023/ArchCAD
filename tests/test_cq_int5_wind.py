"""CQ int5: one yard wind path after merging CP bfd7f97 (grass shared gust, 9.8) and QB 501a333
(plant wind, QB-15x5).  QB's VegPrePass publishes frame.targets['wind'] once per frame; CP's
grass.wind_uniforms() reads it.  These checks keep the two sides from drifting apart or both
adding the big gust to the grass."""
import pathlib
import re
from types import SimpleNamespace as NS

from denngl_passes import grass, veg_plants

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_grass_reads_the_plants_wind():
    u = grass.wind_uniforms(NS(targets={'wind': veg_plants.wind_state()}))
    assert u['u_wind_dir'] == tuple(float(x) for x in veg_plants.WIND_DIR)
    assert u['u_wind_strength'] == float(veg_plants.WIND_STRENGTH)
    assert u['u_gust2'] == tuple(float(x) for x in veg_plants.GUST)


def test_unpublished_grass_wind_matches_the_plants_defaults():
    u = grass.wind_uniforms(NS(targets={}))
    assert u['u_wind_dir'] == tuple(float(x) for x in veg_plants.WIND_DIR)
    assert u['u_wind_strength'] == float(veg_plants.WIND_STRENGTH)
    assert u['u_gust2'] == (0.0, 0.0)


def test_wind_published_in_one_place():
    hits = []
    for p in (ROOT / 'denngl_passes').rglob('*.py'):
        for ln in p.read_text(encoding='utf-8').splitlines():
            if re.search(r"""\[\s*['"]wind['"]\s*\]\s*=""", ln):
                hits.append(p.name)
    assert hits == ['veg_plants.py']


def test_big_gust_added_once_per_grass_shader():
    for name in ('grass.vert.glsl', 'grass_card.vert.glsl'):
        src = (ROOT / 'shaders' / name).read_text(encoding='utf-8')
        assert len(re.findall(r'value_noise\([^;]*u_gust2\.x', src)) == 1, name
    for name in ('veg_plant.vert.glsl', 'veg_card.vert.glsl', 'veg_wind.glsl'):
        assert 'u_gust2' not in (ROOT / 'shaders' / name).read_text(encoding='utf-8'), name