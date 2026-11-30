# -*- coding: utf-8 -*-
"""cq-r13: deck-height parse forms (bare number = feet) and UI hyphen chrome."""
from __future__ import annotations

import ast
from pathlib import Path

from tests._offscreen import app
from items import RoomItem
from mainwindow import (
    parse_deck_height_in,
    parse_pb_hole_dia,
    parse_pb_bags_per_hole,
    _DECK_HEIGHT_HINT,
    _canon_project_type,
    _combo_set_text,
    _plain_hyphens,
    _siding_profile_id,
    _PROJECT_TYPE_ALIASES,
    PROJECT_TYPES,
)


FANCY = ("\u2013", "\u2014", "\u2212")

PARSE_CASES = [
    ('4\'6"', 54.0),
    ("4'6", 54.0),
    ('4\'-6"', 54.0),
    ('4\' 6"', 54.0),
    ("4ft", 48.0),
    ("4 ft 6 in", 54.0),
    ("4.5'", 54.0),
    ('54"', 54.0),
    ("54in", 54.0),
    ("54 in", 54.0),
    ("4", 48.0),
]


def _window():
    qapp = app()
    from mainwindow import MainWindow
    w = MainWindow()
    qapp.processEvents()
    return qapp, w


def _close(qapp, w):
    w.close()
    qapp.processEvents()


def _porch(w):
    room = RoomItem(180, 120)
    room.label = "Front Porch"
    w._canvas.scene().addItem(room)
    room.setSelected(True)
    w._on_selection_changed([room])
    return room


def test_cq_r13_parse_deck_height_forms():
    for raw, want in PARSE_CASES:
        got, err = parse_deck_height_in(raw)
        assert err is None, (raw, err)
        assert got is not None and abs(got - want) < 1e-9, (raw, got, want)
    inches, err = parse_deck_height_in("0")
    assert inches == 0.0 and err is None
    inches, err = parse_deck_height_in("0.0")
    assert inches == 0.0 and err is None
    inches, err = parse_deck_height_in("")
    assert inches is None and err is None
    inches, err = parse_deck_height_in("   ")
    assert inches is None and err is None
    inches, err = parse_deck_height_in("nope")
    assert inches is None and err and "Cannot read deck height" in err
    inches, err = parse_deck_height_in("-4")
    assert inches is None and err
    print("test_cq_r13_parse_deck_height_forms: PASS")


def test_cq_r13_deck_height_field_forms_error_and_blank():
    qapp, w = _window()
    try:
        hint = w._prop_deck_height.placeholderText()
        tip = w._prop_deck_height.toolTip() or ""
        assert "bare number" in hint.lower() and "feet" in hint.lower()
        assert hint == _DECK_HEIGHT_HINT
        assert "bare number" in tip.lower() and "feet" in tip.lower()

        porch = _porch(w)
        for raw, want in PARSE_CASES:
            w._prop_deck_height.setStyleSheet("")
            w._prop_deck_height.setText(raw)
            w._prop_commit_deck_height()
            qapp.processEvents()
            assert porch.deck_height_in is not None
            assert abs(porch.deck_height_in - want) < 0.01, (raw, porch.deck_height_in, want)
            if want:
                assert porch.to_dict()["deck_height_in"] == porch.deck_height_in
            assert "c04040" not in (w._prop_deck_height.styleSheet() or "").lower()

        w._prop_deck_height.setText("0")
        w._prop_commit_deck_height()
        qapp.processEvents()
        assert porch.deck_height_in == 0.0
        assert porch.to_dict().get("deck_height_in") == 0.0

        w._prop_deck_height.clear()
        w._prop_commit_deck_height()
        qapp.processEvents()
        assert porch.deck_height_in is None
        assert "deck_height_in" not in porch.to_dict()
        assert "c04040" not in (w._prop_deck_height.styleSheet() or "").lower()

        w._prop_deck_height.setText("nope")
        w._prop_commit_deck_height()
        qapp.processEvents()
        assert porch.deck_height_in is None
        assert "deck_height_in" not in porch.to_dict()
        assert w._prop_deck_height.text() == "nope"
        sheet = w._prop_deck_height.styleSheet() or ""
        assert "c04040" in sheet.lower() or "red" in sheet.lower() or "border" in sheet.lower()
        msg = w._status.currentMessage() or ""
        assert "Cannot read deck height" in msg
        assert "nope" in msg
    finally:
        _close(qapp, w)
    print("test_cq_r13_deck_height_field_forms_error_and_blank: PASS")


def test_cq_r13_bare_4_is_48_in_and_guard_error():
    qapp, w = _window()
    try:
        porch = _porch(w)
        w._prop_deck_height.setText("4")
        w._prop_commit_deck_height()
        qapp.processEvents()
        assert porch.deck_height_in == 48.0
        assert porch.to_dict()["deck_height_in"] == 48.0
        report = w._run_code_check(show_summary=False)
        qapp.processEvents()
        rows = [i for i in report.issues if i.element == "Guard R312.1.1"]
        assert rows, [i.element for i in report.issues]
        assert rows[0].severity == "ERROR", (rows[0].severity, rows[0].required, rows[0].check)
        blob = " ".join(filter(None, [rows[0].required, rows[0].check, rows[0].provided]))
        assert "48" in blob, blob
    finally:
        _close(qapp, w)
    print("test_cq_r13_bare_4_is_48_in_and_guard_error: PASS")


def test_cq_r13_old_style_name_aliases():
    assert _canon_project_type("House \u2014 Two Story") == "House - Two Story"
    assert _canon_project_type("House - Two Story") == "House - Two Story"
    assert _canon_project_type("Garage \u2014 Detached") == "Garage - Detached"
    assert _siding_profile_id("vinyl_lap4") == "vinyl_lap4"
    assert _siding_profile_id('Vinyl \u2014 Clapboard 4"') == "vinyl_lap4"
    assert _siding_profile_id('Vinyl - Clapboard 4"') == "vinyl_lap4"

    qapp, w = _window()
    try:
        assert w._est_bldg_type.currentText() == "House - Single Story"
        assert _combo_set_text(w._est_bldg_type, "House \u2014 Two Story")
        assert w._est_bldg_type.currentText() == "House - Two Story"
        assert _combo_set_text(w._est_bldg_type, "Garage \u2014 Attached")
        assert w._est_bldg_type.currentText() == "Garage - Attached"
        w._est_bldg_type.setCurrentText("Garage — Detached")
        assert w._est_bldg_type.currentText() == "Garage - Detached"

        labels = [w._est_siding_type.itemText(i) for i in range(w._est_siding_type.count())]
        vinyl = [t for t in labels if t.startswith("Vinyl")]
        assert len(vinyl) == 13, labels
        assert all("\u2014" not in t and "\u2013" not in t and "\u2212" not in t for t in labels)
        assert any('Vinyl - Clapboard 4"' in t for t in labels)
        w._est_pick_data(w._est_siding_type, _siding_profile_id('Vinyl \u2014 Dutch lap'))
        assert w._est_siding_type.currentData() == "vinyl_dutch"

        assert w.windowTitle().startswith("DennCad  -  ")
        assert all(ch not in w.windowTitle() for ch in FANCY)
        kinds = [w._cmb_opening_kind.itemText(i) for i in range(w._cmb_opening_kind.count())]
        assert "Opening - Cased" in kinds
        assert all("\u2013" not in t and "\u2014" not in t for t in kinds)
        tip = w._est_preset_sel.toolTip() or ""
        assert "Pick a preset - " in tip
        assert all(ch not in tip for ch in FANCY)
        groups = [w._est_preset_cat.itemText(i) for i in range(w._est_preset_cat.count())]
        assert any("Floor Plans - 1 Story" in t for t in groups)
        assert all(ch not in t for t in groups for ch in FANCY)
    finally:
        _close(qapp, w)
    print("test_cq_r13_old_style_name_aliases: PASS")


def test_cq_r13_pb_range_warnings_use_hyphens():
    _val, warn = parse_pb_hole_dia(99, lo=0, hi=36, default=0.0)
    assert warn and "-" in warn and "\u2013" not in warn and "\u2014" not in warn
    _val, warn = parse_pb_bags_per_hole(99, lo=0, hi=40, default=0.0)
    assert warn and "-" in warn and "\u2013" not in warn and "\u2014" not in warn
    print("test_cq_r13_pb_range_warnings_use_hyphens: PASS")


def _docstring_ids(tree):
    found = set()

    def consider(node):
        body = getattr(node, "body", None)
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            found.add(id(body[0].value))

    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            consider(node)
    return found


def _string_consts(node):
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            yield child, child.value
        elif isinstance(child, ast.JoinedStr):
            for part in child.values:
                if isinstance(part, ast.Constant) and isinstance(part.value, str):
                    yield part, part.value


def _target_name(t):
    if isinstance(t, ast.Name):
        return t.id
    if isinstance(t, ast.Attribute):
        return t.attr
    return ""


def _is_dash_only(s: str) -> bool:
    return any(ch in FANCY for ch in s) and all(
        ch in FANCY or ch in " \t-x\u00d7\u00b0'\"/()%.,+" for ch in s
    )


def test_cq_r13_ui_chrome_has_no_fancy_dashes():
    root = Path(__file__).resolve().parents[1]
    ui_files = [
        "mainwindow.py",
        "viewer3d.py",
        "canvas.py",
        "items.py",
        "auto_draw.py",
        "fixture_panel.py",
    ]
    offenders = []
    for rel in ui_files:
        src = (root / rel).read_text(encoding="utf-8")
        tree = ast.parse(src)
        allowed = set(_docstring_ids(tree))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = node.func
                fname = (
                    fn.id if isinstance(fn, ast.Name)
                    else fn.attr if isinstance(fn, ast.Attribute)
                    else ""
                )
                if fname in ("replace", "translate"):
                    for arg in list(node.args) + [
                        k.value for k in node.keywords
                    ]:
                        for n, s in _string_consts(arg):
                            if any(ch in s for ch in FANCY):
                                allowed.add(id(n))
            if isinstance(node, ast.Assign):
                names = [_target_name(t) for t in node.targets]
                if any(
                    n and (
                        "ALIAS" in n.upper()
                        or n.endswith("_ALIASES")
                        or n in ("_TWO_STORY_LABELS", "keep", "_aka")
                    )
                    for n in names
                ):
                    for n, _s in _string_consts(node.value):
                        allowed.add(id(n))
        for node in ast.walk(tree):
            pieces = []
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                pieces.append((node, node.value))
            elif isinstance(node, ast.JoinedStr):
                for part in node.values:
                    if isinstance(part, ast.Constant) and isinstance(part.value, str):
                        pieces.append((part, part.value))
            for n, s in pieces:
                if not any(ch in s for ch in FANCY):
                    continue
                if id(n) in allowed or _is_dash_only(s):
                    continue
                offenders.append(f"{rel}:{n.lineno}: {s!r}")
    assert not offenders, "fancy dashes in UI chrome:\n" + "\n".join(offenders)

    # Tooltips (preset item tips and widget tips) must also stay hyphenated.
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QComboBox, QWidget
    qapp, w = _window()
    try:
        tip_offenders = []
        for cat in range(w._est_preset_cat.count()):
            w._est_preset_cat.setCurrentIndex(cat)
            qapp.processEvents()
            for i in range(w._est_preset_sel.count()):
                tip = w._est_preset_sel.itemData(i, Qt.ItemDataRole.ToolTipRole)
                if tip and any(ch in str(tip) for ch in FANCY):
                    tip_offenders.append(
                        f"preset[{w._est_preset_cat.currentText()}][{i}] "
                        f"{w._est_preset_sel.itemText(i)}: {tip!r}")
        for wdg in [w, *w.findChildren(QWidget)]:
            tip = wdg.toolTip() or ""
            if tip and any(ch in tip for ch in FANCY):
                tip_offenders.append(
                    f"{wdg.objectName() or wdg.__class__.__name__}: {tip!r}")
            if isinstance(wdg, QComboBox):
                for i in range(wdg.count()):
                    item_tip = wdg.itemData(i, Qt.ItemDataRole.ToolTipRole)
                    if item_tip and any(ch in str(item_tip) for ch in FANCY):
                        tip_offenders.append(
                            f"{wdg.objectName() or wdg.__class__.__name__}[{i}]: {item_tip!r}")
        assert not tip_offenders, "fancy dashes in tooltips:\n" + "\n".join(tip_offenders)
        # The 12 floor-plan tips use a hyphen, not an em dash.
        w._est_preset_cat.setCurrentIndex(
            next(i for i in range(w._est_preset_cat.count())
                 if "Floor Plans - 1 Story" in w._est_preset_cat.itemText(i)))
        qapp.processEvents()
        tips = [str(w._est_preset_sel.itemData(i, Qt.ItemDataRole.ToolTipRole) or "")
                for i in range(w._est_preset_sel.count())]
        assert any("Tiny Home - Studio" in t for t in tips), tips
        assert all("\u2014" not in t and "\u2013" not in t for t in tips)
    finally:
        _close(qapp, w)

    # aliases must still mention the old names
    assert _PROJECT_TYPE_ALIASES
    assert any(EM in k for k in _PROJECT_TYPE_ALIASES for EM in FANCY)
    assert ("House - Two Story", "building") in PROJECT_TYPES
    print("test_cq_r13_ui_chrome_has_no_fancy_dashes: PASS")


if __name__ == "__main__":
    test_cq_r13_parse_deck_height_forms()
    test_cq_r13_deck_height_field_forms_error_and_blank()
    test_cq_r13_bare_4_is_48_in_and_guard_error()
    test_cq_r13_old_style_name_aliases()
    test_cq_r13_pb_range_warnings_use_hyphens()
    test_cq_r13_ui_chrome_has_no_fancy_dashes()
