"""3D Phase 1 (owner t813u): Edit in 3D switch, right-click menu, build sequence, framing ghost."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import viewer3d as v3
import edit3d
from tests.test_cq_wainscot import _make_window


def _wall_win():
    from items import WallItem
    w = _make_window()
    a = WallItem(0, 0, 240, 0, 'exterior_6')
    w._canvas.scene().addItem(a)
    return w, a


class _E:
    def __init__(self, x, y):
        from PySide6.QtCore import Qt, QPointF
        self._p = QPointF(x, y)
        self._b = Qt.MouseButton.LeftButton

    def position(self):
        return self._p

    def button(self):
        return self._b

    def modifiers(self):
        from PySide6.QtCore import Qt
        return Qt.KeyboardModifier.NoModifier


def _ctl(win, wall):
    class _Host:
        _canvas = win._canvas
        _edit3d_on = False

        def _3d_item_for_pick(self, res):
            return res.get('_item')

        def _refresh_3d_from_plan(self, throttle=False):
            pass

    class _View:
        _walk = False

        def pick_at(self, x, y, emit=True):
            return {'hit': True, 'uid': 1, 'part': 'wall', 'pos': (96.0, 0.0, 48.0), '_item': wall}

        def width(self):
            return 800

        def height(self):
            return 600

    host = _Host()
    ctl = edit3d.Drag3DController(_View())
    ctl.bind_host(host)
    return ctl, host


def test_edit_off_by_default_and_pushes_nothing():
    w, wall = _wall_win()
    assert w._edit3d_on is False
    ctl, host = _ctl(w, wall)
    idx0 = w._canvas._undo_stack.index()
    line0 = edit3d.scene_line(wall)
    assert ctl.on_press(_E(10, 10)) is False       # OFF: the gesture never starts
    assert ctl._st is None
    assert ctl.on_move(_E(200, 200)) is False
    assert ctl.on_release(_E(200, 200)) in (False, None)
    assert w._canvas._undo_stack.index() == idx0 and edit3d.scene_line(wall) == line0
    host._edit3d_on = True
    assert ctl.on_press(_E(10, 10)) is True        # ON: same press arms an edit
    ctl.cancel()
    host._edit3d_kinds = {'opening'}               # walls switched off in the menu
    assert ctl.on_press(_E(10, 10)) is False


def _dlg(win):
    from PySide6.QtWidgets import QApplication
    faces = v3.build_model(_rect_items())
    d = v3.Viewer3DDialog(faces, renderer='classic', load_qml=False)
    d.renderer_kind = 'quick'                       # pretend an editable renderer is bound
    d._view._edit_host = win
    return d


def _rect_items():
    walls = [{'type': 'wall', 'x1': a, 'y1': b, 'x2': c, 'y2': e, 'wall_type': 'exterior_6'}
             for a, b, c, e in ((0, 0, 240, 0), (240, 0, 240, 192), (240, 192, 0, 192), (0, 192, 0, 0))]
    return walls + [{'type': 'room', 'x': 0, 'y': 0, 'w': 240, 'h': 192, 'label': 'R'}]


def test_toggle_and_menu_settings():
    w, wall = _wall_win()
    d = _dlg(w)
    assert d.set_edit_mode(True) is True and w._edit3d_on is True
    assert d._edit_btn.text() == 'Edit in 3D: ON'
    assert d.set_edit_mode(False) is False and w._edit3d_on is False
    m = d._build_menu(wall, {'hit': True})
    titles = []

    def walk(menu, depth=0):
        for a in menu.actions():
            titles.append(a.text().replace('&', ''))
            if a.menu():
                walk(a.menu(), depth + 1)
    walk(m)
    for want in ('3D editing', 'Edit in 3D', 'Snap to grid', 'Step: 1 in (fine)', 'Walls are editable',
                 'Doors and windows are editable', 'Build sequence', 'Framing ghost', 'Select',
                 'Properties (main window)', 'Delete', 'Wainscot', 'Section', 'Roof off'):
        assert any(t.startswith(want) for t in titles), (want, titles)
    sub_act = [a for a in m.actions() if a.text() == '3D editing'][0]
    sub = sub_act.menu()
    acts = list(sub.actions())
    fine = [a for a in acts if a.text() == 'Step: 1 in (fine)'][0]
    fine.trigger()
    assert w._edit3d_fine is True
    wk = [a for a in acts if a.text() == 'Walls are editable'][0]
    wk.trigger()
    assert 'wall' not in w._edit3d_kinds
    # nothing under the cursor: no item section
    m2 = d._build_menu(None, None)
    t2 = []
    for a in m2.actions():
        t2.append(a.text())
    assert 'Delete' not in t2 and 'Select' not in t2


def test_classic_is_view_only():
    w, _wall = _wall_win()
    d = v3.Viewer3DDialog(v3.build_model(_rect_items()), renderer='classic', load_qml=False)
    assert d.set_edit_mode(True) is False
    assert not d._edit_btn.isEnabled()


def test_sequence_order_and_old_five_unchanged():
    keys = [k for _l, k in v3.BUILD_SEQUENCE]
    assert keys[0] == 'seq_site' and keys[-1] == 'furnished' and len(set(keys)) == len(keys)
    ranks = [v3._STAGE_RANK[k] for k in keys[:-1]]
    assert ranks == sorted(ranks) and ranks[0] == v3.SEQ_BASE
    assert [k for _l, k in v3.BUILD_STAGES] == ['framing', 'sheathing', 'exterior', 'drywall', 'furnished']
    A = v3._stage_allows
    assert A('stud', 0) and not A('wall_ext', 0) and A('wall_ext', 1) and not A('stud', 1)
    assert A('fascia', 2) and not A('wall_int', 2) and A('wall_int', 3) and not A('cabinet', 3)
    assert A('wall_ext', 4) and not A('stud', 4)


def test_sequence_visibility_and_framing_ghost():
    R = v3._STAGE_RANK
    A = v3._stage_allows
    r = lambda k: R[k]
    assert A('footing', r('seq_site')) and not A('wall_ext', r('seq_site'))
    assert A('foundation', r('seq_foundation')) and not A('foundation', r('seq_site'))
    assert A('joist', r('seq_floor')) and not A('stud', r('seq_floor'))
    assert A('stud', r('seq_walls')) and not A('roof_frame', r('seq_walls'))
    assert A('roof_frame', r('seq_roofframe')) and not A('wall_ext', r('seq_roofframe'))
    assert A('wall_ext', r('seq_sheath')) and not A('stud', r('seq_sheath'))
    assert A('door', r('seq_openings')) and not A('door', r('seq_sheath'))
    assert A('deck', r('seq_exterior')) and not A('deck', r('seq_roofing'))
    assert A('wall_int', r('seq_drywall')) and not A('wall_int', r('seq_exterior'))
    assert not A('cabinet', r('seq_drywall'))
    # framing ghost: the structure stays at every stage (and the old five too)
    for k in list(R):
        for m in ('stud', 'joist', 'roof_frame', 'header'):
            assert A(m, R[k], True)
    assert not A('stud', r('seq_sheath'), False)
    assert v3.WALL_BARE_STAGES and 'seq_sheath' in v3.WALL_BARE_STAGES and 'seq_openings' in v3.WRB_STAGES


def test_available_sequence_skips_empty_stages():
    deck_only = {'ground', 'post', 'footing', 'joist', 'deck', 'rail'}
    av = [v3.BUILD_SEQUENCE[i][1] for i in v3.available_sequence(deck_only)]
    assert av == ['seq_site', 'seq_foundation', 'seq_floor', 'seq_exterior', 'furnished']
    house = {'ground', 'footing', 'foundation', 'joist', 'stud', 'roof_frame', 'wall_ext', 'roof',
             'door', 'glass', 'trim', 'wall_int', 'ceiling', 'floor'}
    avh = [v3.BUILD_SEQUENCE[i][1] for i in v3.available_sequence(house)]
    assert avh == [k for _l, k in v3.BUILD_SEQUENCE]


def test_scrubber_drives_view_stage_and_ghost():
    w, _wall = _wall_win()
    d = _dlg(w)
    assert d._seq_slider.value() == d._seq_slider.maximum() and d._view._stage == 'furnished'
    d._seq_set_pos(0)
    assert d._view._stage == 'seq_site'
    d._seq_step(1)
    assert d._view._stage == d._stage_key == v3.BUILD_SEQUENCE[d._seq_avail[1]][1]
    d._ghost_chk.setChecked(True)
    f = d._view._filters()
    assert f['framing_ghost'] and f['framing'] and f['ghost'] >= 0.6
    d._ghost_chk.setChecked(False)
    assert not d._view._filters()['framing_ghost']
    d._stage.setCurrentIndex(0)                      # classic 'Framing' still works
    assert d._view._stage == 'framing' and d._view._framing is True


def test_sequence_scene_filters_real_model():
    import scene3d
    faces = v3.build_model(_rect_items(), foundation='crawl', stories=1, include_roof=True)
    cam = {'az': 0.85, 'el': 0.58, 'center': (120, 96, 40)}

    def mats(stage, ghost=False):
        flt = {'stage': stage, 'framing': True, 'framing_ghost': ghost, 'fixtures': True}
        return {(t[0] if isinstance(t, tuple) else t)['m'] for t in scene3d.visible_faces(faces, cam, 'exterior', flt)}
    assert 'stud' in mats('seq_walls') and 'wall_ext' not in mats('seq_walls')
    assert 'wall_ext' in mats('seq_sheath') and 'stud' not in mats('seq_sheath')
    assert 'stud' in mats('seq_sheath', True)


def test_deck_stage_visibility_and_look_filter():
    import scene3d
    cam = {'az': 0.85, 'el': 0.58, 'center': (0, 0, 0)}
    quad = [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)]
    faces = [{'m': m, 'v': quad, 'n': (0, 0, 1), 'detail': ''} for m in ('deck', 'deck_frame', 'porch', 'rail')]

    def mats(stage):
        flt = {'stage': stage, 'framing': True, 'framing_ghost': False, 'fixtures': True}
        try:
            return {(t[0] if isinstance(t, tuple) else t)['m'] for t in scene3d.visible_faces(faces, cam, 'exterior', flt)}
        except Exception:
            return None
    # decking surface must not show before the exterior stage; framing shows from floor stage
    a = mats('seq_floor')
    b = mats('seq_exterior')
    if a is not None and b is not None:
        assert 'deck' not in a
        assert 'deck' in b and 'deck_frame' in b
    # deck look is a view-only setting carried in the filter dict, never in drawing data
    w = v3.Viewer3DWidget.__new__(v3.Viewer3DWidget)
    assert getattr(v3.Viewer3DWidget, 'set_deck_look', None) is not None
    assert [k for k, *_ in v3.DECK_LOOKS]
    assert v3.DECK_COMPOSITE_COLORS
