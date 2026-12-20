# -*- coding: utf-8 -*-
"""cq-r9: cased-opening symbol — wall break, one label, round-trip, not a door."""
from __future__ import annotations

import inspect
import json
import math
import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath

from tests._offscreen import app
from items import (
    CASED_WIDTHS, CasedOpeningItem, DoorItem, RoomItem, WallItem,
    cased_opening_label, clamp_cased_width, set_print_mode,
)
from canvas import CADCanvas
from estimator import EstimatorSettings, MaterialEstimator

REVIEW_DIR = Path(r"E:\Moved-from-C\C\Users\Jduir\wren-walk\denncad-20261127\cqr9-cased")
WIDTHS = (24, 36, 48, 72)


def _scene():
    app()
    c = CADCanvas()
    return c, c.scene()


def _place(scene, wall: WallItem, width: float, along: float, thick: float):
    it = CasedOpeningItem(width, thick)
    ln = wall.line()
    p = wall.pos()
    x1, y1 = p.x() + ln.x1(), p.y() + ln.y1()
    x2, y2 = p.x() + ln.x2(), p.y() + ln.y2()
    length = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    it.setPos(x1 + ux * along, y1 + uy * along)
    it.setRotation(math.degrees(math.atan2(uy, ux)))
    scene.addItem(it)
    it._refresh_host_walls()
    return it


def test_cq_r9_cased_catalog_and_labels():
    from fixtures_catalog import CATALOG_SPECS
    for w in (24, 30, 32, 36, 48, 60, 72, 96):
        key = f"o_cased_{w}"
        assert key in CATALOG_SPECS, key
        label, cat, ww, _h, _fn = CATALOG_SPECS[key]
        assert cat == "Doors", cat
        assert "Opening" in label and "Cased" in label
        assert int(ww) == w
    assert "o_cased_custom" in CATALOG_SPECS
    assert cased_opening_label(36) == "3'-0\" CO"
    assert cased_opening_label(24) == "2'-0\" CO"
    assert cased_opening_label(30) == "2'-6\" CO"
    assert cased_opening_label(48) == "4'-0\" CO"
    assert cased_opening_label(72) == "6'-0\" CO"
    assert clamp_cased_width(12) == 24
    assert clamp_cased_width(120) == 96
    print("test_cq_r9_cased_catalog_and_labels: PASS")


def test_cq_r9_cased_wall_break_no_arc_one_label():
    c, sc = _scene()
    results = []
    for thick, wtype, y in ((4.0, "interior", 0.0), (6.0, "exterior_6", 120.0)):
        wall = WallItem(0, y, 480, y, wtype)
        sc.addItem(wall)
        assert wall.thickness_in() == thick
        along = 24.0
        for w in WIDTHS:
            it = _place(sc, wall, w, along, thick)
            gaps = wall.cased_opening_gaps()
            hit = [g for g in gaps if abs(g[0] - along) < 1.5 and abs(g[1] - (along + w)) < 1.5]
            assert hit, (thick, w, gaps)
            src = inspect.getsource(CasedOpeningItem.paint)
            assert "arcTo" not in src and "drawArc" not in src
            assert "drawPie" not in src and "drawChord" not in src
            # Exactly one plan label, and no leaf/swing primitives.
            recorded = []
            class Probe(QPainter):
                pass
            img = QImage(8, 8, QImage.Format.Format_ARGB32)
            img.fill(QColor("white"))
            painter = QPainter(img)
            import items as items_mod
            orig = items_mod._lbl
            def _hook(p, text, cx, cy):
                recorded.append(text)
                return orig(p, text, cx, cy)
            items_mod._lbl = _hook
            try:
                it.paint(painter, None, None)
            finally:
                items_mod._lbl = orig
                painter.end()
            assert recorded == [cased_opening_label(w)], (w, recorded)
            assert abs(it.wall_thickness_in - thick) < 0.05
            results.append((thick, w, it))
            along += w + 36.0
    c.deleteLater()
    print("test_cq_r9_cased_wall_break_no_arc_one_label: PASS")


def test_cq_r9_cased_round_trip():
    c, sc = _scene()
    wall = WallItem(0, 0, 240, 0, "interior")
    sc.addItem(wall)
    it = _place(sc, wall, 36, 48, 4)
    it.show_header = True
    d = it.to_dict()
    assert d["type"] == "cased_opening"
    assert d["width_in"] == 36
    assert d["wall_thickness_in"] == 4
    assert "show_header" in d
    assert "x" in d and "y" in d and "rotation" in d
    back = CasedOpeningItem.from_dict(d)
    assert back.width_in == 36
    assert back.wall_thickness_in == 4
    assert back.show_header is True
    assert abs(back.pos().x() - it.pos().x()) < 0.01

    # Canvas save/open must keep the new type; an old door file stays a door.
    path = tempfile.NamedTemporaryFile(suffix=".acad", delete=False).name
    try:
        # Use the canvas writer if present; otherwise dump the same schema.
        data = {
            "version": 2,
            "items": [wall.to_dict(), it.to_dict(), DoorItem(36).to_dict()],
        }
        Path(path).write_text(json.dumps(data), encoding="utf-8")
        c2 = CADCanvas()
        assert c2.open_project(path)
        types = sorted(
            getattr(i, "item_type", "")
            for i in c2.scene().items()
            if hasattr(i, "item_type")
        )
        assert types.count("cased_opening") == 1
        assert types.count("door") == 1
        assert types.count("wall") == 1
        co = next(i for i in c2.scene().items() if isinstance(i, CasedOpeningItem))
        assert co.width_in == 36 and co.wall_thickness_in == 4
        door = next(i for i in c2.scene().items() if isinstance(i, DoorItem))
        assert door.item_type == "door"
        c2.deleteLater()
    finally:
        Path(path).unlink(missing_ok=True)
    c.deleteLater()
    print("test_cq_r9_cased_round_trip: PASS")


def _door_hw(report):
    doors = levers = hinges = stops = 0
    for ln in report.lines:
        desc = ln.description
        if "pre-hung door" in desc:
            doors += ln.qty
        elif "lever/knob" in desc:
            levers += ln.qty
        elif "hinge pair" in desc:
            hinges += ln.qty
        elif "Door stop" in desc:
            stops += ln.qty
    return doors, levers, hinges, stops


def test_cq_r9_cased_estimator_door_count_unchanged():
    room = RoomItem(240, 240)
    room.setPos(0, 0)
    wall = WallItem(0, 0, 240, 0, "interior")
    door = DoorItem(36, 80)
    door.setPos(48, 0)
    base = [room.to_dict(), wall.to_dict(), door.to_dict()]
    extra = []
    along = 96
    for w in WIDTHS:
        extra.append({
            "type": "cased_opening",
            "id": f"co{w}",
            "x": along, "y": 0, "rotation": 0,
            "width_in": w, "wall_thickness_in": 4, "show_header": True,
        })
        along += w + 12
    settings = EstimatorSettings(
        drawn_only=True,
        include_doors_windows=True,
        include_substructure=False,
        include_decking=False,
        include_roof=False,
        include_roofing=False,
        include_siding=False,
        include_trim=False,
        include_fixtures=False,
        include_flooring=False,
        include_insulation=False,
        include_drywall=False,
        include_concrete=False,
        include_hardware=True,
        include_walls=True,
        building_type="house",
        foundation_type="slab",
    )
    a = _door_hw(MaterialEstimator().run(base, settings))
    b = _door_hw(MaterialEstimator().run(base + extra, settings))
    assert a == b, (a, b)
    assert a[0] == 1, a
    # And a cased opening is not itself listed as a pre-hung door.
    report = MaterialEstimator().run(extra, settings)
    assert _door_hw(report)[0] == 0
    print("test_cq_r9_cased_estimator_door_count_unchanged: PASS")


def test_cq_r9_cased_3d_is_empty_opening_with_header():
    from viewer3d import build_model
    wall = {
        "type": "wall", "x1": 0, "y1": 0, "x2": 240, "y2": 0,
        "wall_type": "interior",
    }
    opening = {
        "type": "cased_opening", "id": "co36",
        "x": 60, "y": 0, "rotation": 0,
        "width_in": 36, "wall_thickness_in": 4, "show_header": True,
    }
    faces = build_model([wall, opening], include_roof=False, ground=False, deck="none")
    mats = {f.get("m") for f in faces}
    assert "door" not in mats, mats
    assert "frame" in mats or "wall_int" in mats or "wall_ext" in mats
    print("test_cq_r9_cased_3d_is_empty_opening_with_header: PASS")


def _ensure_offscreen_fonts():
    """The offscreen Qt platform starts with no system fonts (labels become tofu)."""
    from PySide6.QtGui import QFont, QFontDatabase
    import items as items_mod
    for name in ("arial.ttf", "arialbd.ttf", "segoeui.ttf", "tahoma.ttf"):
        path = Path(r"C:\Windows\Fonts") / name
        if path.is_file():
            QFontDatabase.addApplicationFont(str(path))
    font = QFont("Arial")
    font.setPixelSize(9)
    items_mod._LBL_FONT = font


def _render_pngs():
    """Save dark-canvas review shots at three zoom levels via a real view."""
    qapp = app()
    _ensure_offscreen_fonts()
    REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    c, sc = _scene()
    c._show_grid = True
    c.setBackgroundBrush(c.backgroundBrush())
    # Two 40 ft walls, 4" and 6", with 24/36/48/72 openings.
    layouts = (
        (0.0, "interior", 4.0, 'Interior 4" wall'),
        (144.0, "exterior_6", 6.0, 'Exterior 6" wall'),
    )
    for y, wtype, thick, _title in layouts:
        wall = WallItem(0, y, 480, y, wtype)
        sc.addItem(wall)
        along = 36.0
        for w in WIDTHS:
            _place(sc, wall, w, along, thick)
            along += w + 48.0

    # Use the live CADCanvas view so labels use the same font path as the app.
    c.resize(1400, 900)
    c.show()
    qapp.processEvents()

    def _shot(path: Path, source: QRectF, view_w: int, view_h: int):
        c.resize(view_w, view_h)
        qapp.processEvents()
        c.resetTransform()
        c.fitInView(source, Qt.AspectRatioMode.KeepAspectRatio)
        qapp.processEvents()
        pix = c.grab()
        assert pix.save(str(path), "PNG"), path
        return path

    br = sc.itemsBoundingRect().adjusted(-36, -72, 36, 72)
    paths = [
        _shot(REVIEW_DIR / "cqr9-cased-out.png", br.adjusted(-180, -160, 180, 160), 1400, 900),
        _shot(REVIEW_DIR / "cqr9-cased-fit.png", br, 1400, 800),
        _shot(REVIEW_DIR / "cqr9-cased-in.png",
              QRectF(-18, -60, 220, 100), 1400, 700),
    ]
    c.close()
    c.deleteLater()
    qapp.processEvents()
    return paths


def test_cq_r9_cased_review_pngs():
    paths = _render_pngs()
    for p in paths:
        assert p.is_file() and p.stat().st_size > 1000, p
    print("test_cq_r9_cased_review_pngs: PASS")
    for p in paths:
        print("  wrote", p)


if __name__ == "__main__":
    test_cq_r9_cased_catalog_and_labels()
    test_cq_r9_cased_wall_break_no_arc_one_label()
    test_cq_r9_cased_round_trip()
    test_cq_r9_cased_estimator_door_count_unchanged()
    test_cq_r9_cased_3d_is_empty_opening_with_header()
    test_cq_r9_cased_review_pngs()
