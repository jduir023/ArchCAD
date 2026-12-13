"""cq-walk9 (owner pt942u item 6): 3D viewer settings reach the model."""
import os
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import viewer3d as v3

ROOT = Path(__file__).resolve().parent.parent


def test_block_foundation_is_offered_and_maps_to_footer_cmu():
    labels = dict(v3.FOUNDATIONS)
    label = next(k for k, v in labels.items() if v == 'crawl')
    assert 'Block' in label and 'CMU' in label
    assert v3.framing_layout.FOUNDATION_3D.get('footer_block') == 'crawl'


def test_no_shutters_is_a_named_choice():
    assert ('No shutters', 'none') in v3.SHUTTER_STYLES
    assert v3.SHUTTER_STYLES[0][1] == 'none'


def test_3d_roof_pick_reaches_drawn_roofs(qapp=None):
    from PySide6.QtWidgets import QApplication
    import mainwindow as mw
    app = QApplication.instance() or QApplication([])
    win = mw.MainWindow()
    try:
        assert win._canvas.open_project(str(ROOT / 'owner-test-drawings' / 'OWNER4-home.acad'))
        app.processEvents()
        win._est_set_stick_roof_style('gable')

        def roof_n():
            faces = win._build_3d_faces('gable', rich=False)[0]
            return sum(1 for f in faces if f['m'] == 'roof')
        gable = roof_n()
        assert win._roof_style_from_3d('hip') is True
        assert win._est_stick_style.currentText() == 'Hip'
        assert roof_n() > gable                     # the drawn pieces are hips now
        assert win._roof_style_from_3d('hip') is False   # no-op when already set
        assert win._roof_style_from_3d('flat') is False  # drawn roofs: Gable / Hip only
        assert win._est_stick_style.currentText() == 'Hip'
        assert win._roof_style_from_3d('gable') is True
        assert roof_n() == gable
    finally:
        win.close()
        app.processEvents()


def _win_with_drawn_roof():
    from PySide6.QtWidgets import QApplication
    import mainwindow as mw
    app = QApplication.instance() or QApplication([])
    win = mw.MainWindow()
    assert win._canvas.open_project(str(ROOT / 'owner-test-drawings' / 'OWNER4-home.acad'))
    app.processEvents()
    return app, win


def test_3d_roof_pick_drives_truss_type_on_truss_framed_drawn_roofs():
    """cq-walk10 (lead call): with Truss framing a 3D Hip pick sets truss type Hip and the
    takeoff hip rule follows; Gable returns to Fink (common). A non-hip gable truss is kept."""
    import estimator
    app, win = _win_with_drawn_roof()
    try:
        rs = win._est_roof_system
        rs.setCurrentText(next(rs.itemText(i) for i in range(rs.count()) if rs.itemText(i).startswith('Truss')))
        win._est_truss_type.setCurrentText('Scissor (vaulted)')
        assert win._roof_style_from_3d('gable') is False        # gable truss kept
        assert win._est_truss_type.currentText() == 'Scissor (vaulted)'
        assert win._roof_style_from_3d('hip') is True
        assert win._est_truss_type.currentText() == 'Hip'
        st = win._build_est_settings()
        if st is not None:
            assert estimator.MaterialEstimator._stick_roof_is_hip(st, []) is True
        assert win._roof_style_from_3d('gable') is True
        assert win._est_truss_type.currentText() == 'Fink (common)'
    finally:
        win.close()
        app.processEvents()
