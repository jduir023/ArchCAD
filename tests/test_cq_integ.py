"""cq-fix-integ: B1 (layer undo) x B6 (layer state) meet in canvas.py.

B1 added an undo snapshot restorer and B6 a per-item layer-state rule under the
same name; the integration renames B1's to _restore_layer_state so neither
shadows the other. These check both behaviours together.
"""
import ast
from pathlib import Path

from PySide6.QtWidgets import QGraphicsItem

from tests._offscreen import ROOT
from tests.test_cp_b6_editor_ui import win, _wall  # noqa: F401  (fixture)

MOV = QGraphicsItem.GraphicsItemFlag.ItemIsMovable
SEL = QGraphicsItem.GraphicsItemFlag.ItemIsSelectable


def test_cadcanvas_has_no_shadowed_methods():
    tree = ast.parse((Path(ROOT) / 'canvas.py').read_text(encoding='utf-8'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'CADCanvas')
    names = [n.name for n in cls.body if isinstance(n, ast.FunctionDef)]
    dups = sorted({n for n in names if names.count(n) > 1})
    assert dups == []
    assert '_apply_layer_state' in names and '_restore_layer_state' in names


def test_layer_lock_undo_redo_keeps_hand_lock(win):  # noqa: F811
    c = win._canvas
    w = _wall(c, 0, 0, 120, 0)
    w.setSelected(True)
    win._set_selected_locked(True)
    stack = c._undo_stack
    c.set_layer_locked(0, True)
    assert stack.undoText() == 'Lock layer'
    assert not (w.flags() & SEL)
    stack.undo()                       # layer unlocked again by undo
    assert w._locked
    assert not (w.flags() & MOV)       # hand lock (CP-UI-032) survives
    assert w.flags() & SEL
    stack.redo()
    assert not (w.flags() & MOV) and not (w.flags() & SEL)


def test_delete_layer_is_undoable_and_resyncs(win):  # noqa: F811
    c = win._canvas
    idx = c.add_layer('Temp')
    c.set_layer_visible(idx, False)
    w = _wall(c, 0, 0, 120, 0)
    w._layer_idx = idx
    c._apply_layer_state(w)
    assert not w.isVisible()
    c.delete_layer(idx)
    assert w._layer_idx == 0 and w.isVisible()      # CP-UI-033: takes Layer 0 state
    assert c._undo_stack.undoText() == 'Delete layer'
    c._undo_stack.undo()
    assert w._layer_idx == idx and len(c.get_layers()) == idx + 1
    assert not w.isVisible()


# ── cq-fix-integ ruling 2026-12-06 11:44 CT (b4b wins over B2 on old files) ──
def _boxes(w):
    return (w._est_chk_roof.isChecked(), w._est_chk_roofing.isChecked(),
            w._est_chk_roof_extras.isChecked())


def test_new_project_gets_b2_house_roof_boxes(win):  # noqa: F811
    win._canvas.new_project()
    assert _boxes(win) == (True, True, False)       # house: roof + roofing, no extras


def test_start_a_house_gets_b2_house_roof_boxes(win):  # noqa: F811
    assert win._load_preset_by_label('House 2BR/1BA - 24x40')
    assert win._est_chk_roof.isChecked() and win._est_chk_roofing.isChecked()


# Owner ruling 2026-12-06 12:53 CT (option a): B2's house roof rule also runs
# when an old file opens (EST_B2_ROOF_RULE_ON_OPEN). A file with no saved type
# opens as House (as in B2), so it gets roof + roofing, no extras.
def test_old_house_file_opens_with_b2_house_roof_boxes(win):  # noqa: F811
    import mainwindow as MW
    assert MW.EST_B2_ROOF_RULE_ON_OPEN is True
    win._est_bldg_type.setCurrentText('Deck')        # previous plan had them off
    assert _boxes(win) == (False, False, False)
    assert win._canvas.open_project(str(Path(ROOT) / 'samples' / 'house.acad'))
    assert _boxes(win) == (True, True, False)


def test_saved_deck_type_keeps_the_deck_rule_on_open(win, tmp_path):  # noqa: F811
    import json
    d = json.loads((Path(ROOT) / 'samples' / 'deck.acad').read_text(encoding='utf-8'))
    d['estimator'] = {'building_type': 'deck', 'building_type_label': 'Deck'}
    p = tmp_path / 'deck-typed.acad'
    p.write_text(json.dumps(d), encoding='utf-8')
    win._canvas.new_project()                        # house boxes on first
    assert win._canvas.open_project(str(p))
    assert win._est_bldg_type.currentText() == 'Deck'
    assert _boxes(win) == (False, False, False)


def test_option_a_resave_adds_no_roof_field_and_reopens_the_same(win, tmp_path):  # noqa: F811
    import shutil
    p = tmp_path / 'house.acad'
    shutil.copyfile(Path(ROOT) / 'samples' / 'house.acad', p)
    assert win._canvas.open_project(str(p))
    assert 'include_roof' not in win._est_fill_block({})   # equals the House default
    win._act_calculate_materials()
    t1 = sorted((l.category, l.description, l.qty) for l in win._estimator_report.lines)
    assert win._canvas.save_project()
    first = p.read_bytes()
    assert win._canvas.open_project(str(p))
    win._act_calculate_materials()
    t2 = sorted((l.category, l.description, l.qty) for l in win._estimator_report.lines)
    assert t2 == t1
    assert win._canvas.save_project()
    assert p.read_bytes() == first
    # Unticking roof framing differs from the House default: the field is saved.
    win._est_chk_roof.setChecked(False)
    assert win._est_fill_block({}).get('include_roof') is False


def test_flag_off_restores_ruling_b_open_path(win, monkeypatch):  # noqa: F811
    import mainwindow as MW
    monkeypatch.setattr(MW, 'EST_B2_ROOF_RULE_ON_OPEN', False)
    win._canvas.new_project()                        # start-up / previous plan had them on
    assert win._canvas.open_project(str(Path(ROOT) / 'samples' / 'house.acad'))
    assert _boxes(win) == (False, False, False)


def test_user_type_change_still_applies_the_rule(win):  # noqa: F811
    assert win._canvas.open_project(str(Path(ROOT) / 'samples' / 'house.acad'))
    assert _boxes(win) == (True, True, False)        # option a: on at open
    win._est_bldg_type.setCurrentText('Deck')
    assert _boxes(win) == (False, False, False)
    win._est_bldg_type.setCurrentText('House - Single Story')
    assert _boxes(win) == (True, True, False)
