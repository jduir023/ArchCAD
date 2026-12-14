"""Deck feature fixes after the Wren gate on 81d917f: Properties shows Kind and the deck
rows, a Kind room is not also a house room or a legacy label deck, explicit Attached keeps a small gap
or says why it did not."""
import copy

import pytest

import takeoff_rules as dd
from tests._offscreen import app

from PySide6.QtWidgets import QMessageBox

HOUSE = {'type': 'room', 'id': 'h', 'x': 0, 'y': 0, 'w': 360, 'h': 240, 'label': 'Living'}


def deck(**kw):
    d = {'type': 'room', 'id': 'd', 'x': 0, 'y': 240, 'w': 192, 'h': 144,
         'label': '', 'kind': 'Deck', 'deck_height_in': 40}
    d.update(kw)
    return d


def _est(items):
    from estimator import MaterialEstimator, EstimatorSettings
    return MaterialEstimator().run(copy.deepcopy(items), EstimatorSettings())


def _rows(rep):
    return [(l.category, l.description, round(l.qty, 3), l.unit) for l in rep.lines]


# -- D2a: a Deck / Porch / Patio Kind room is not a house room ----------------------------------

@pytest.mark.parametrize('kind', ['Deck', 'Porch', 'Patio'])
def test_kind_room_adds_no_house_lines(kind):
    base = _rows(_est([HOUSE]))
    both = _est([HOUSE, deck(kind=kind)])
    pre = {'Deck': 'Deck: ', 'Porch': 'Porch: ', 'Patio': 'Patio: '}[kind]
    house_part = [r for r in _rows(both) if not r[1].startswith(pre)]
    assert house_part == base          # subfloor, footings, drywall, siding: exactly the house alone


def test_name_only_legacy_deck_is_untouched():
    items = [HOUSE, deck(kind=None, label='Deck')]
    assert dd.house_items(items) == items                      # nothing filtered without a Kind
    legacy = _rows(_est(items))
    assert any('Deck board' in r[1] for r in legacy)            # the legacy label takeoff still runs
    assert not any('deck joists @' in r[1] for r in legacy)     # and no Kind lines


# -- D2b: Kind wins over the label, one framing set ---------------------------------------------

def test_kind_deck_labelled_deck_counts_once():
    named = _est([HOUSE, deck(label='Back Deck')])
    descs = [r[1] for r in _rows(named)]
    assert [r for r in _rows(named) if not r[1].startswith('Back Deck: ')] == _rows(_est([HOUSE]))
    assert not any('Back Deck' in d and ('Deck board' in d or 'Butt-joint' in d) for d in descs)
    assert sum('deck joists @' in d for d in descs) == 1
    assert sum('ledger x' in d for d in descs) == 1
    assert sum(' beam x ' in d for d in descs) == 1
    assert sum('guard 36' in d for d in descs) == 1
    assert sum('stairs 36' in d for d in descs) == 1
    # the same deck unnamed gives the same quantities
    plain = [r for r in _rows(_est([HOUSE, deck()])) if r[1].startswith('Deck: ')]
    nm = [(r[0], r[1].replace('Back Deck: ', 'Deck: '), r[2], r[3]) for r in _rows(named)
          if r[1].startswith('Back Deck: ')]
    assert nm == plain


def test_code_check_has_one_guard_row_for_a_kind_deck():
    from estimator import CodeChecker, EstimatorSettings
    cr = CodeChecker().run(copy.deepcopy([HOUSE, deck(label='Back Deck')]), EstimatorSettings())
    mine = [i for i in cr.issues if 'Back Deck' in str(i.provided) or 'Back Deck' in str(i.location)]
    assert mine and all('(Kind)' in i.element for i in mine)
    assert sum(i.element == 'Deck guard (Kind)' for i in cr.issues) == 1


# -- advisory: an explicit Attached is honored across a small gap, or says why not ---------------

WALL = {'type': 'wall', 'id': 'w', 'x1': 0, 'y1': 240, 'x2': 360, 'y2': 240, 'wall_type': 'exterior'}


def test_attached_honors_a_small_gap_to_a_wall():
    d = deck(y=245, attachment='attached')                       # 5 in off the wall
    g = dd.design_deck(d, [WALL])
    assert g['attachment'] == 'attached' and g['ledger'] and g['edge'] == 'y0'
    assert not g['warnings']


def test_attached_far_from_a_wall_warns_instead_of_silently_switching():
    d = deck(y=300, attachment='attached')                       # 5 ft off the wall
    g = dd.design_deck(d, [WALL])
    assert g['attachment'] == 'freestanding' and g['ledger'] is None
    assert g['warnings'] and 'attached' in g['warnings'][0] and 'freestanding' in g['warnings'][0]
    from estimator import CodeChecker, EstimatorSettings
    cr = CodeChecker().run(copy.deepcopy([WALL, d]), EstimatorSettings())
    rows = [i for i in cr.issues if i.element == 'Deck attachment (Kind)']
    assert rows and rows[0].severity == 'WARN'
    rep = _est([WALL, d])
    assert any('designed as freestanding' in w for w in rep.warnings)


# -- D1: Properties shows the selected room's Kind and deck rows ---------------------------------

@pytest.fixture
def win(monkeypatch, tmp_path):
    qapp = app()
    monkeypatch.setenv('DENNCAD_DEFAULTS', str(tmp_path / 'defaults.json'))
    for n in ('information', 'warning', 'critical'):
        monkeypatch.setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    from mainwindow import MainWindow
    w = MainWindow()
    w.resize(1600, 900)
    w.show()
    qapp.processEvents()
    yield w
    w._canvas._undo_stack.setClean()
    w.close()
    w.deleteLater()
    qapp.processEvents()


def _add(win, d):
    from items import RoomItem
    r = RoomItem.from_dict(dict(d))
    win._canvas.scene().addItem(r)
    return r


def _select(win, item):
    win._canvas.scene().clearSelection()
    item.setSelected(True)
    app().processEvents()


def test_properties_show_kind_attachment_and_deck_rows(win):
    deckitem = _add(win, deck(attachment='attached', decking='composite', joist_spacing=12.0))
    room = _add(win, dict(HOUSE, id='h2', x=600))
    _select(win, deckitem)
    assert win._prop_kind.currentText() == 'Deck'
    assert win._prop_deck_opts['attachment'][1].currentText() == 'attached'
    assert win._prop_deck_opts['decking'][1].currentText() == 'composite'
    assert win._prop_deck_opts['joist_spacing'][1].currentText() == '12'
    for lbl, c in win._prop_deck_opts.values():
        assert not c.isHidden() and not lbl.isHidden()
    assert not win._prop_deck_height.isHidden()                  # the height of a tool-drawn deck
    _select(win, room)
    assert win._prop_kind.currentText() == 'Room'
    for lbl, c in win._prop_deck_opts.values():
        assert c.isHidden() and lbl.isHidden()
    assert win._prop_deck_height.isHidden()
    _select(win, deckitem)
    assert win._prop_deck_opts['attachment'][1].currentText() == 'attached'


def test_properties_kind_follows_changes_and_patio_has_no_deck_rows(win):
    r = _add(win, deck())
    _select(win, r)
    win._prop_kind.setCurrentText('Patio')
    win._prop_commit_kind()
    assert r.kind == 'Patio'
    assert win._prop_kind.currentText() == 'Patio'
    for lbl, c in win._prop_deck_opts.values():
        assert c.isHidden()
    win._prop_kind.setCurrentText('Porch')
    win._prop_commit_kind()
    assert r.kind == 'Porch' and not win._prop_deck_opts['attachment'][1].isHidden()
    win._canvas._undo_stack.undo()
    assert r.kind == 'Patio' and win._prop_kind.currentText() == 'Patio'


def test_code_check_shows_pe_flags_for_a_kind_deck():
    from estimator import CodeChecker, EstimatorSettings
    st = EstimatorSettings()
    st.ground_snow_psf = 50
    cr = CodeChecker().run(copy.deepcopy([HOUSE, deck()]), st)
    rows = [i for i in cr.issues if i.element == 'Deck PE (Kind)']
    assert rows and rows[0].severity == 'WARN' and 'snow' in rows[0].provided


def test_deck_height_field_shows_design_height_not_blank(win):
    import takeoff_rules as dd
    d = deck()
    d.pop('deck_height_in', None)
    r = _add(win, d)
    assert r.deck_height_in is None
    _select(win, r)
    txt = win._prop_deck_height.text()
    assert txt.strip() != ''
    from mainwindow import parse_deck_height_in
    assert abs(parse_deck_height_in(txt)[0] - dd.DECK_DEFAULT_HEIGHT_IN) < 0.01
    n = win._canvas._undo_stack.count()
    win._prop_commit_deck_height()            # the shown default is not an edit
    assert r.deck_height_in is None
    assert win._canvas._undo_stack.count() == n
    win._prop_deck_height.setText('4\'')
    win._prop_commit_deck_height()
    assert abs(r.deck_height_in - 48.0) < 0.01



def test_kind_change_rebuilds_the_3d(win):
    """The kept 3D view is only rebuilt when the drawing key changes; a Kind
    change (garage room -> Deck) must change it."""
    r = _add(win, dict(deck(), kind='Room', label='Garage'))
    d0 = win._scene_dicts_for_3d()
    k0 = win._3d_drawing_key(d0, 'gable', 'none', 144, 'denngl', 'vinyl')
    _select(win, r)
    win._prop_kind.setCurrentText('Deck')
    win._prop_commit_kind()
    assert r.kind == 'Deck'
    d1 = win._scene_dicts_for_3d()
    k1 = win._3d_drawing_key(d1, 'gable', 'none', 144, 'denngl', 'vinyl')
    assert k1 != k0
    # same drawing, same key (no needless rebuilds)
    assert win._3d_drawing_key(win._scene_dicts_for_3d(), 'gable', 'none', 144,
                               'denngl', 'vinyl') == k1


def _outside_interior_faces(items):
    import takeoff_rules as dd
    import viewer3d
    rects = [(float(i['x']) - 6, float(i['y']) - 6, float(i['x']) + float(i['w']) + 6,
              float(i['y']) + float(i['h']) + 6)
             for i in items if i.get('type') == 'room' and dd.effective_kind(i) == 'Room']
    bad = []
    for f in viewer3d.build_model([dict(i) for i in items], include_roof=False, rich=True):
        if f.get('m') != 'wall_int':
            continue
        n = viewer3d._vface_normal(f['v'])
        if n is None:
            continue
        xs = [p[0] for p in f['v']]
        ys = [p[1] for p in f['v']]
        if max(xs) - min(xs) + max(ys) - min(ys) <= 8.0:
            continue
        cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
        qx, qy = cx + n[0] * 12, cy + n[1] * 12
        bx, by = cx - n[0] * 12, cy - n[1] * 12
        if (not any(a <= qx <= c and b <= qy <= e for a, b, c, e in rects)
                and any(a <= bx <= c and b <= by <= e for a, b, c, e in rects)):
            bad.append(f)
    return bad


def test_kind_flip_garage_to_deck_leaves_no_interior_skin_outside():
    house = dict(HOUSE)
    side = {'type': 'room', 'id': 'g', 'x': 360, 'y': 0, 'w': 288, 'h': 240,
            'label': 'Garage', 'kind': 'Room'}
    part = {'type': 'wall', 'id': 'pw', 'x1': 360, 'y1': 0, 'x2': 360, 'y2': 240,
            'wall_type': 'interior'}
    assert _outside_interior_faces([house, side, part]) == []
    for k in ('Deck', 'Porch', 'Patio'):
        assert _outside_interior_faces([house, dict(side, kind=k), part]) == [], k
