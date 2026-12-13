"""Owner t928u / t929u (Dec 13, 2026): crisp 90 deg outside corners on the
siding, water-table band and CMU foundation; separate siding / trim colours;
house corner trim (4 in reveal), pole-barn corner trim (6 in), 1 in J-mold
around windows, under the soffit and at the bottom of the siding."""
import json
import os
from pathlib import Path

import pytest

import viewer3d as v3

ROOT = Path(__file__).resolve().parent
HOME = ROOT / 'owner-test-drawings' / 'OWNER4-home.acad'


def _items(path=HOME):
    with open(path, encoding='utf-8') as fh:
        return [dict(i) for i in json.load(fh)['items']]


@pytest.fixture(scope='module')
def rich_home():
    # house_foundation: the CMU crawl wall follows the real outside walls
    # (_add_house_foundation), the path the owner's screenshot shows.
    return v3.build_model(_items(), rich=True, foundation='crawl',
                          pole={'house_foundation': True})


def _outside_box(faces, part):
    xs = [p[0] for f in faces if f.get('part') == part for p in f['v']]
    ys = [p[1] for f in faces if f.get('part') == part for p in f['v']]
    return min(xs), min(ys), max(xs), max(ys)


def _has_vertex(faces, part, x, y, tol=0.02):
    return any(abs(p[0] - x) < tol and abs(p[1] - y) < tol
               for f in faces if f.get('part') == part for p in f['v'])


def test_foundation_outside_corners_are_square(rich_home):
    assert any(f.get('part') == 'foundation_wall' for f in rich_home)
    wraps = [(f, q) for f in rich_home for q in f.get('wrap') or ()]
    assert len(wraps) >= 8
    for f, (qx, qy, dx, dy) in wraps:
        ox, oy = f['out']
        x, y = qx + (dx + ox) * v3._FDN_PROUD, qy + (dy + oy) * v3._FDN_PROUD
        assert _has_vertex(rich_home, 'foundation_wall', x, y), (x, y)


def test_no_end_cap_in_the_meeting_wall_skin_at_outside_corners(rich_home):
    # End caps are the only wall_ext faces narrower than the wall thickness
    # that face along the wall; at outside corners none may remain (they
    # z-fought into the soft vertical strip the owner saw).
    xs = [p[0] for f in rich_home if f.get('side') == 'ext' for p in f['v']]
    ys = [p[1] for f in rich_home if f.get('side') == 'ext' for p in f['v']]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    caps = []
    for f in rich_home:
        if f.get('m') != 'wall_ext' or f.get('side') == 'ext' or f.get('part') != 'wall':
            continue
        vx = [p[0] for p in f['v']]
        vy = [p[1] for p in f['v']]
        on_x = max(vx) - min(vx) < 0.01 and min(abs(vx[0] - x0), abs(vx[0] - x1)) < 0.01
        on_y = max(vy) - min(vy) < 0.01 and min(abs(vy[0] - y0), abs(vy[0] - y1)) < 0.01
        near_corner = (min(abs(min(vy) - y0), abs(max(vy) - y1)) < 0.01 if on_x else
                       min(abs(min(vx) - x0), abs(max(vx) - x1)) < 0.01 if on_y else False)
        if (on_x or on_y) and near_corner:
            caps.append(f)
    assert caps == []


def _boards(faces, part):
    """Group a part's prisms (6 faces each, _prism order) into xy boxes."""
    fs = [f for f in faces if f.get('part') == part]
    out = []
    for i in range(0, len(fs), 6):
        vs = [p for f in fs[i:i + 6] for p in f['v']]
        xs, ys, zs = [p[0] for p in vs], [p[1] for p in vs], [p[2] for p in vs]
        out.append((max(xs) - min(xs), max(ys) - min(ys), min(zs), max(zs)))
    return out


def test_house_corner_trim_shows_4_in_on_each_face(rich_home):
    boards = _boards(rich_home, 'house_corner_trim')
    corners = {(round(q[0], 1), round(q[1], 1)) for f in rich_home for q in f.get('wrap') or ()}
    assert len(corners) >= 4 and len(boards) >= 8 and len(boards) % 2 == 0   # 2 boards per outside corner
    for dx, dy, _z0, _z1 in boards:
        assert sorted((round(dx, 3), round(dy, 3))) == [1.0, 4.0]
    assert v3.HOUSE_CORNER_REVEAL_IN == 4.0


def test_pole_corner_trim_reveal_is_6_in_and_capped():
    faces = []
    v3._add_pole_corner_trim(faces, (0.0, 0.0, 360.0, 480.0), 144.0, 5.5, '#292d2d')
    legs = _boards(faces, 'corner_trim')
    assert len(legs) == 8
    for dx, dy, _a, _b in legs:
        thick, leg = sorted((round(dx, 3), round(dy, 3)))
        assert thick == 0.6 and round(leg + thick, 3) == 6.0
    faces = []
    v3._add_pole_corner_trim(faces, (0.0, 0.0, 360.0, 480.0), 144.0, 5.5, None, reveal=9.0)
    assert all(round(sum(sorted((dx, dy))), 3) == 6.0 for dx, dy, _a, _b in _boards(faces, 'corner_trim'))


def test_j_mold_around_windows_under_soffit_and_at_siding_bottom(rich_home):
    j = _boards(rich_home, 'house_j_mold')
    assert j, 'no J-mold'
    heights = [round(z1 - z0, 3) for _dx, _dy, z0, z1 in j]
    assert heights.count(1.0) >= 4               # 1 in reveal runs (heads, sills, top, bottom)
    walls_top = max(f.get('wz0', 0.0) for f in rich_home if f.get('side') == 'ext')
    ztops = {round(z1, 2) for _dx, _dy, _z0, z1 in j}
    zbots = {round(z0, 2) for _dx, _dy, z0, _z1 in j}
    # bottom of siding: top of the 7.25 in water-table band on the ground floor
    assert round(0.0 + v3._SIDING_BASE_BAND_IN, 2) in zbots or any(
        abs(z - (f.get('wz0', 0.0) + 7.25)) < 0.01 for z in zbots for f in rich_home if f.get('side') == 'ext')
    # under the soffit: a run that ends at the wall top
    wall_tops = {round(f['v'][0][2], 2) for f in rich_home if f.get('m') == 'trim'
                 and f.get('part') == 'wall'}
    assert ztops & wall_tops or max(ztops) >= walls_top + 80.0
    # windows: four sides each
    n_win = sum(1 for d in _items() if (d.get('type') or d.get('kind')) == 'window')
    if n_win:
        assert len(j) >= n_win * 4


def test_classic_faces_unchanged_by_trim():
    classic = v3.build_model(_items(), foundation='crawl')
    assert not any(f.get('part') in v3.HOUSE_TRIM_PARTS for f in classic)


def test_trim_colour_is_separate_from_siding_colour(rich_home):
    import scene3d
    sc = scene3d.build_scene(rich_home, colors={'trim': '#123456', 'wall_ext': '#c8b89a'},
                             wall_hex='#c8b89a')
    trim = [m for m in sc.meshes if m.part in v3.HOUSE_TRIM_PARTS]
    assert trim and all(m.material == 'trimpaint:#123456' for m in trim)
    skins = [m for m in sc.meshes if m.part == 'wall' and not m.material.startswith('trimpaint:')]
    assert skins and not any(m.material == 'trimpaint:#123456' for m in skins)


def test_base_band_closes_outside_corners(rich_home):
    import scene3d
    sc = scene3d.build_scene(rich_home)
    base = [m for m in sc.meshes if m.part == 'base']
    assert base
    import numpy as np
    pts = np.concatenate([m.verts[:, 0:3] for m in base])
    # Quick frame: model (x, y, z) -> (x, z, -y)
    xs, ys = pts[:, 0], -pts[:, 2]
    wraps = [(f, q) for f in rich_home for q in f.get('wrap') or ()]
    assert len(wraps) >= 8
    for f, (qx, qy, dx, dy) in wraps:
        ox, oy = f['out']
        cx, cy = qx + (dx + ox) * 0.75, qy + (dy + oy) * 0.75   # the square outer corner
        assert np.any((np.abs(xs - cx) < 0.02) & (np.abs(ys - cy) < 0.02)), (cx, cy)


def test_house_colours_read_old_and_new_files(tmp_path):
    import mainwindow as mw
    assert mw._read_house_colors(str(HOME)) == {'siding_color': None, 'trim_color': None}
    d = json.loads(HOME.read_text(encoding='utf-8'))
    d.setdefault('estimator', {})
    d['estimator']['siding_color'] = '#C8B89A'
    d['estimator']['trim_color'] = '#ffffff'
    p = tmp_path / 'x.acad'
    p.write_text(json.dumps(d), encoding='utf-8')
    assert mw._read_house_colors(str(p)) == {'siding_color': '#c8b89a', 'trim_color': '#ffffff'}
    d['estimator']['trim_color'] = 'red'
    p.write_text(json.dumps(d), encoding='utf-8')
    assert mw._read_house_colors(str(p))['trim_color'] is None
    assert {'siding_color', 'trim_color'} <= mw._EST_MANAGED_KEYS


def test_dialog_trim_and_siding_round_trip(qapp=None):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    dlg = v3.Viewer3DDialog(v3.build_model(_items()), None, renderer='classic')
    try:
        seen = []
        dlg.on_colors_changed = seen.append
        dlg.set_house_colors('#c8b89a', '#1f2a44')
        assert seen == []                            # applying saved colours is silent
        assert dlg.house_colors() == {'siding_color': '#c8b89a', 'trim_color': '#1f2a44'}
        assert dlg._view._paint_colors()['trim'] == '#1f2a44'
        assert dlg._view._paint_colors()['wall_ext'] == '#c8b89a'
        dlg._apply_trim_color('#ffffff', 'White')
        assert seen[-1] == {'siding_color': '#c8b89a', 'trim_color': '#ffffff'}
        dlg._apply_trim_color(None, 'Match preset')
        assert seen[-1]['trim_color'] is None
    finally:
        dlg.hide()
        dlg.deleteLater()
        app.processEvents()

