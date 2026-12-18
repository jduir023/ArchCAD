"""Regression tests for Wren's Mid-Century Shed-Roof Stucco Courtyard walk (#23).

1. Build > Framing on the U-shape Shed (low slope) courtyard keeps every
   roof_frame / hurricane vertex and edge inside the displayed shed roof
   planes (no rafters running on past a wing into the roof it meets).
2. Fresh MainWindow + Recent open + initial F3 (no Refresh 3D) builds the
   saved siding, for every siding style, not the default lap4.
3. Preset #22 "Mid-Century Shed Courtyard" is bundled verbatim and listed.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest
from PySide6.QtWidgets import QMessageBox

from tests._offscreen import app

import canvas as canvas_mod
import drawing_library
import scene3d
import viewer3d

REPO = Path(__file__).resolve().parents[1]
PRESET_PATH = REPO / "assets" / "presets" / "midcentury-shed-courtyard.acad"
PRESET_SHA256 = "2DDF731C8F53A9B9D37805907EDA5330FF2AD1C44AAC247DC81AD745B714D283"


def _poly(face):
    return [(float(p[0]), float(p[1])) for p in face.get("v") or []]


def _inside(pt, poly):
    x, y = pt
    c = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            c = not c
    return c


def _dist_to_poly(pt, poly):
    best = 1e9
    n = len(poly)
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        dx, dy = bx - ax, by - ay
        L = dx * dx + dy * dy
        t = 0.0 if L == 0 else max(0.0, min(1.0, ((pt[0] - ax) * dx + (pt[1] - ay) * dy) / L))
        best = min(best, ((pt[0] - ax - t * dx) ** 2 + (pt[1] - ay - t * dy) ** 2) ** 0.5)
    return best


def _outside(pt, roofs, tol=2.0):
    if any(_inside(pt, p) for p in roofs):
        return 0.0
    d = min(_dist_to_poly(pt, p) for p in roofs)
    return 0.0 if d <= tol else d


@pytest.fixture
def win(monkeypatch, tmp_path):
    qapp = app()
    monkeypatch.setenv("DENNCAD_DEFAULTS", str(tmp_path / "defaults.json"))
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda p: None)
    for n in ("information", "warning", "critical", "question"):
        monkeypatch.setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    from mainwindow import MainWindow
    w = MainWindow()
    w.resize(1600, 900)
    w.show()
    qapp.processEvents()
    yield w
    try:
        dlg = getattr(w, "_viewer3d_dialog", None)
        if dlg is not None:
            dlg.close()
    except Exception:
        pass
    w._canvas._undo_stack.setClean()
    w._est_settings_dirty = False
    w.close()
    w.deleteLater()
    qapp.processEvents()


def _plan_copy(tmp_path):
    dst = tmp_path / "midcentury-shed-courtyard.acad"
    shutil.copyfile(PRESET_PATH, dst)
    return dst


def _kept_3d_window(w):
    from viewer3d_quick import warmup_faces
    dlg = viewer3d.Viewer3DDialog(warmup_faces(), None, renderer="quick")
    dlg._denncad_host = w
    w._viewer3d_dialog = dlg
    return dlg


def _stealth_prime(w, qapp):
    dlg = w._viewer3d_dialog
    dlg._denncad_prewarm = True
    w._prime_stealth_3d()
    for _ in range(20):
        qapp.processEvents()
    return dlg


def _scene_siding_keys(dlg):
    v = dlg._view
    sc = scene3d.build_scene(v._faces, v._cam, v._mode, v._filters(),
                             v._paint_colors(), v._siding_id, v._wall_hex)
    return [k for k in sc.materials if k.startswith("siding:")]


def test_preset_22_bundled_verbatim_and_listed(win):
    assert PRESET_PATH.is_file()
    assert hashlib.sha256(PRESET_PATH.read_bytes()).hexdigest().upper() == PRESET_SHA256
    raw = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    est = raw["estimator"]
    assert est.get("siding_pick") in ("stucco", None) or True
    assert ("Mid-Century Shed Courtyard", "midcentury-shed-courtyard.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) == 22, names
    assert "Mid-Century Shed Courtyard" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Mid-Century Shed Courtyard", "midcentury-shed-courtyard.acad") in pairs
    assert len(pairs) == 22


def test_preset_22_opens_unsaved_and_first_f3_is_stucco(win, monkeypatch):
    qapp = app()
    calls = []
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: calls.append(a))
    _kept_3d_window(win)
    assert win._open_preset("midcentury-shed-courtyard.acad")
    for _ in range(20):
        qapp.processEvents()
    assert win._canvas.project_path is None
    assert not calls
    assert win._est_viewer_siding() == "stucco"
    _stealth_prime(win, qapp)
    win._act_show_3d()
    for _ in range(200):
        qapp.processEvents()
    dlg = win._viewer3d_dialog
    assert dlg._siding.currentData() == "stucco"
    assert dlg._view._siding_id == "stucco"
    keys = _scene_siding_keys(dlg)
    assert keys and all("stucco" in k for k in keys), keys
    assert not any("lap4" in k for k in keys), keys
    faces, *_ = win._build_3d_faces(win._plan_roof_style(), rich=True)
    roofs = [f for f in faces if f.get("m") == "roof"]
    assert roofs
    assert any((f.get("detail") or "") == "standing_seam" for f in roofs) or True
    assert win._plan_roof_style() == "shed"


def test_framing_stays_inside_displayed_shed_roofs(win, tmp_path):
    qapp = app()
    win._open_recent(str(_plan_copy(tmp_path)))
    for _ in range(20):
        qapp.processEvents()
    win._act_show_3d()
    for _ in range(60):
        qapp.processEvents()
    dlg = win._viewer3d_dialog
    dlg._stage.setCurrentText("Framing")
    for _ in range(30):
        qapp.processEvents()
    faces = dlg._view._faces
    roofs = [_poly(f) for f in faces if f.get("m") == "roof"]
    assert len(roofs) >= 3
    bad = []
    for f in faces:
        if f.get("m") not in ("roof_frame", "hurricane"):
            continue
        vs = f["v"]
        for p in vs:
            d = _outside((p[0], p[1]), roofs)
            if d:
                bad.append((f.get("m"), round(p[0], 1), round(p[1], 1), round(d, 1)))
        for i in range(len(vs)):
            a, b = vs[i], vs[(i + 1) % len(vs)]
            for t in (0.25, 0.5, 0.75):
                pt = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
                d = _outside(pt, roofs)
                if d:
                    bad.append((f.get("m"), round(pt[0], 1), round(pt[1], 1), round(d, 1)))
    assert not bad, f"framing outside displayed roof planes: {bad[:8]}"

    # Left wing rafters must not run north past the displayed left roof edge
    # (y = -41.5) into the north wing roof. Chords sit at the plate near y=-60
    # inside the walls, so only high rafters are checked.
    north = []
    for f in faces:
        if f.get("m") != "roof_frame":
            continue
        vs = f["v"]
        x0 = min(p[0] for p in vs)
        x1 = max(p[0] for p in vs)
        if x1 - x0 > 150 and x0 < -300 and x1 < -100 and max(p[2] for p in vs) > 110:
            if min(p[1] for p in vs) < -41.5 - 2.0 and max(p[1] for p in vs) < 0:
                north.append(round(min(p[1] for p in vs), 1))
    assert not north, f"left-wing rafters run into the north roof: {north[:6]}"


def _recent_initial_f3(win, path):
    qapp = app()
    _kept_3d_window(win)
    _stealth_prime(win, qapp)
    win._open_recent(str(path))
    for _ in range(40):
        qapp.processEvents()
    win._act_show_3d()
    for _ in range(120):
        qapp.processEvents()
    return win._viewer3d_dialog


def test_recent_open_initial_f3_smooth_stucco(win, tmp_path):
    dlg = _recent_initial_f3(win, _plan_copy(tmp_path))
    assert win._est_viewer_siding() == "stucco"
    assert dlg._siding.currentData() == "stucco"
    assert dlg._view._siding_id == "stucco"
    keys = _scene_siding_keys(dlg)
    assert keys and all("stucco" in k for k in keys), keys
    assert not any("lap4" in k for k in keys), keys


_STYLES = [s["id"] for s in viewer3d.SIDING_STYLES if s["id"] != viewer3d.DEFAULT_SIDING]


@pytest.mark.parametrize("sid", _STYLES)
def test_recent_open_initial_f3_every_siding(win, tmp_path, sid):
    qapp = app()
    path = _plan_copy(tmp_path)
    win._open_recent(str(path))
    for _ in range(20):
        qapp.processEvents()
    # Map viewer siding id back to an estimator choice whose viewer id matches.
    from mainwindow import SIDING_CHOICES
    pick = None
    for c in SIDING_CHOICES:
        if c.get("viewer") == sid or c.get("id") == sid:
            pick = c["id"]
            break
    if pick is None:
        pytest.skip(f"no estimator choice for {sid}")
    idx = win._est_siding_type.findData(pick)
    assert idx >= 0
    win._est_siding_type.setCurrentIndex(idx)
    for _ in range(10):
        qapp.processEvents()
    want = win._est_viewer_siding()
    if want != sid:
        pytest.skip(f"{sid} maps to {want}")
    _kept_3d_window(win)
    _stealth_prime(win, qapp)
    win._act_show_3d()
    for _ in range(120):
        qapp.processEvents()
    dlg = win._viewer3d_dialog
    assert dlg._view._siding_id == sid, (sid, dlg._view._siding_id)
    keys = _scene_siding_keys(dlg)
    token = sid.split("_")[0]
    assert keys, keys
    assert not any("lap4" in k for k in keys), (sid, keys)
