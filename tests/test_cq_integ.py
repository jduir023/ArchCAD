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