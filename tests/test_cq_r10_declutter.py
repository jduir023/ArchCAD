# -*- coding: utf-8 -*-
"""cq-r10: hide opening plan labels when the view is zoomed out."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QStyleOptionGraphicsItem

from tests._offscreen import app
from items import (
    CasedOpeningItem, DoorItem, WindowItem,
    LBL_MIN_LOD, _lbl, _lbl_visible, _paint_lod, cased_opening_label,
    set_print_mode,
)
from canvas import CADCanvas
from items import WallItem

REVIEW_DIR = Path(r"E:\Moved-from-C\C\Users\Jduir\wren-walk\denncad-20261127\cqr10-declutter")


def _opaque_count(img: QImage) -> int:
    n = 0
    for y in range(img.height()):
        for x in range(img.width()):
            if (img.pixel(x, y) >> 24) & 0xFF:
                n += 1
    return n


def _painter_at(scale: float, size: int = 240):
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0, 0))
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    painter.scale(scale, scale)
    return img, painter


def test_cq_r10_lbl_hides_below_lod_threshold():
    app()
    set_print_mode(False)
    assert LBL_MIN_LOD == 1.0

    img_hi, p_hi = _painter_at(2.0)
    assert _paint_lod(p_hi) >= LBL_MIN_LOD
    assert _lbl_visible(p_hi) is True
    _lbl(p_hi, cased_opening_label(36), 60, 60)
    p_hi.end()
    assert _opaque_count(img_hi) > 20

    img_lo, p_lo = _painter_at(0.4)
    assert _paint_lod(p_lo) < LBL_MIN_LOD
    assert _lbl_visible(p_lo) is False
    _lbl(p_lo, cased_opening_label(36), 60, 60)
    p_lo.end()
    assert _opaque_count(img_lo) == 0

    # Identity transform (LOD 1) still shows the label — existing paint tests rely on this.
    img_id, p_id = _painter_at(1.0)
    assert abs(_paint_lod(p_id) - 1.0) < 1e-6
    assert _lbl_visible(p_id) is True
    _lbl(p_id, '36"', 60, 60)
    p_id.end()
    assert _opaque_count(img_id) > 20
    print("test_cq_r10_lbl_hides_below_lod_threshold: PASS")


def test_cq_r10_print_mode_keeps_labels_when_zoomed_out():
    app()
    set_print_mode(True)
    try:
        img, painter = _painter_at(0.25)
        assert _paint_lod(painter) < LBL_MIN_LOD
        assert _lbl_visible(painter) is True
        _lbl(painter, cased_opening_label(24), 60, 60)
        painter.end()
        assert _opaque_count(img) > 20
    finally:
        set_print_mode(False)
    print("test_cq_r10_print_mode_keeps_labels_when_zoomed_out: PASS")


def test_cq_r10_opening_symbols_stay_visible_without_labels():
    """Cased opening, door, and window: symbol strokes remain; labels hide."""
    app()
    set_print_mode(False)
    items = (
        CasedOpeningItem(36, 4.0),
        DoorItem(36),
        WindowItem(36, 0),
    )
    for it in items:
        img, painter = _painter_at(0.35, size=400)
        # Translate so the item geometry lands on the image at this scale.
        painter.translate(40, 80)
        it.paint(painter, None, None)
        lod = _paint_lod(painter)
        painter.end()
        assert lod < LBL_MIN_LOD, (type(it).__name__, lod)
        # Cosmetic strokes still ink some pixels; the hidden label must not
        # be the only ink, and there must be ink from the symbol itself.
        assert _opaque_count(img) > 10, type(it).__name__
    print("test_cq_r10_opening_symbols_stay_visible_without_labels: PASS")


def test_cq_r10_view_lod_matches_canvas_scale():
    app()
    c = CADCanvas()
    c.resetTransform()
    c.scale(0.5, 0.5)
    xform = c.viewportTransform()
    lod = float(QStyleOptionGraphicsItem.levelOfDetailFromTransform(xform))
    assert lod < LBL_MIN_LOD
    c.resetTransform()
    c.scale(2.0, 2.0)
    xform = c.viewportTransform()
    lod = float(QStyleOptionGraphicsItem.levelOfDetailFromTransform(xform))
    assert lod >= LBL_MIN_LOD
    c.deleteLater()
    print("test_cq_r10_view_lod_matches_canvas_scale: PASS")


def _ensure_offscreen_fonts():
    from PySide6.QtGui import QFont, QFontDatabase
    import items as items_mod
    for name in ("arial.ttf", "arialbd.ttf", "segoeui.ttf", "tahoma.ttf"):
        path = Path(r"C:\Windows\Fonts") / name
        if path.is_file():
            QFontDatabase.addApplicationFont(str(path))
    font = QFont("Arial")
    font.setPixelSize(9)
    items_mod._LBL_FONT = font


def _place_cased(scene, wall: WallItem, width: float, along: float, thick: float):
    import math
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


def _render_pngs():
    """Save dark-canvas review shots at zoomed-out, fit, and zoomed-in scales."""
    qapp = app()
    _ensure_offscreen_fonts()
    set_print_mode(False)
    REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    c = CADCanvas()
    sc = c.scene()
    c._show_grid = True
    wall = WallItem(0, 0, 480, 0, "interior")
    sc.addItem(wall)
    along = 36.0
    for w in (24, 36, 48, 72):
        _place_cased(sc, wall, w, along, 4.0)
        along += w + 48.0
    # A door and a window on a second wall so those labels declutter too.
    wall2 = WallItem(0, 144, 480, 144, "exterior_6")
    sc.addItem(wall2)
    door = DoorItem(36)
    door.setPos(60, 144)
    sc.addItem(door)
    win = WindowItem(48, 0)
    win.setPos(180, 144)
    sc.addItem(win)
    _place_cased(sc, wall2, 36, 280, 6.0)

    c.resize(1400, 900)
    c.show()
    qapp.processEvents()
    br = sc.itemsBoundingRect()
    mid = br.center()

    def _shot(path: Path, scale: float | None = None, source: QRectF | None = None,
              view_w: int = 1400, view_h: int = 900):
        c.resize(view_w, view_h)
        qapp.processEvents()
        c.resetTransform()
        if source is not None:
            c.fitInView(source, Qt.AspectRatioMode.KeepAspectRatio)
        else:
            c.scale(scale, scale)
            c.centerOn(mid)
        qapp.processEvents()
        pix = c.grab()
        assert pix.save(str(path), "PNG"), path
        return path

    # out: 0.5 px/in, below LBL_MIN_LOD — labels hidden, symbols remain.
    # fit: the two walls in view — labels visible (~2 px/in).
    # in: first cased opening close-up — labels visible.
    pad = br.adjusted(-36, -72, 36, 72)
    paths = [
        _shot(REVIEW_DIR / "cqr10-declutter-out.png", scale=0.5, view_h=900),
        _shot(REVIEW_DIR / "cqr10-declutter-fit.png", source=pad, view_h=800),
        _shot(REVIEW_DIR / "cqr10-declutter-in.png",
              source=QRectF(-18, -60, 220, 100), view_h=700),
    ]
    c.close()
    c.deleteLater()
    qapp.processEvents()
    return paths


def test_cq_r10_declutter_review_pngs():
    paths = _render_pngs()
    for p in paths:
        assert p.is_file() and p.stat().st_size > 1000, p
    print("test_cq_r10_declutter_review_pngs: PASS")
    for p in paths:
        print("  wrote", p)


if __name__ == "__main__":
    test_cq_r10_lbl_hides_below_lod_threshold()
    test_cq_r10_print_mode_keeps_labels_when_zoomed_out()
    test_cq_r10_opening_symbols_stay_visible_without_labels()
    test_cq_r10_view_lod_matches_canvas_scale()
    test_cq_r10_declutter_review_pngs()
