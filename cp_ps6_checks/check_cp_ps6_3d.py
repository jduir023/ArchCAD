"""CP PySide6 checks for the 3D layer (run with the worktree's .venv-ps6).

    .venv-ps6\\Scripts\\python.exe -m pytest -q -p no:cacheprovider cp_ps6_checks\\check_cp_ps6_3d.py

Imports only CP-owned 3D modules straight from this worktree (no overlay),
offscreen, isolated, with PyQt6 blocked: proves the 3D layer itself is
PySide6-only.  Not named test_* so a repo-wide pytest run (QB's lists) does
not collect it.
"""
from __future__ import annotations

import os
import re
import sys
import warnings
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _iso  # noqa: E402

_iso.isolate('check-cp-ps6-3d')
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(_iso.WT))

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])
CP_FILES = ['viewer3d_quick.py', 'viewer3d.py', 'viewer3d_gl.py', 'edit3d.py',
            'd3d_shader_cache.py', 'viewer3d_quick.qml']


def _faces():
    return [
        {'v': [(0, 0, 0), (120, 0, 0), (120, 0, 96), (0, 0, 96)],
         'm': 'wall_ext', 'uid': 1, 'part': 'wall', 'side': 'ext'},
        {'v': [(40, 2, 12), (80, 2, 12), (80, 2, 84), (40, 2, 84)],
         'm': 'door', 'uid': 7, 'part': 'opening'},
    ]


def test_cache_location_is_isolated():
    loc = _iso.assert_isolated(APP)
    assert '.cp_scratch' in loc


def test_cp_sources_have_no_pyqt_or_sip():
    bad = re.compile(r'PyQt6|PyQt5|pyqtSignal|pyqtSlot|pyqtProperty|\bsip\b|exec_\(')
    for name in CP_FILES:
        text = (_iso.WT / name).read_text(encoding='utf-8')
        hits = [ln for ln in text.splitlines() if bad.search(ln)]
        assert not hits, (name, hits[:3])


def test_modules_import_under_pyside6_only():
    import d3d_shader_cache  # noqa: F401
    import edit3d  # noqa: F401
    import viewer3d
    import viewer3d_gl  # noqa: F401
    import viewer3d_quick as vq
    assert vq.QObject.__module__.startswith('PySide6')
    assert viewer3d.QWidget.__module__.startswith('PySide6')
    assert not [k for k, v in sys.modules.items() if k.startswith('PyQt6') and v is not None]


def test_signals_are_pyside6():
    from PySide6.QtCore import Signal
    import viewer3d
    import viewer3d_quick as vq
    for owner, name in ((vq.SceneBridge, 'sceneReady'), (vq.SceneBridge, 'cameraChanged'),
                        (vq.QuickViewer3DWidget, 'failed'), (vq.QuickViewer3DWidget, 'picked'),
                        (viewer3d.Viewer3DWidget, 'menu_requested')):
        assert isinstance(owner.__dict__.get(name) or getattr(owner, name), Signal), name


def test_bridge_slots_reach_qml_with_variant_maps():
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    import viewer3d_quick as vq
    sc = vq.build_scene(_faces())
    br = vq.SceneBridge()
    br.set_scene(sc)
    eng = QQmlEngine()
    eng.rootContext().setContextProperty('bridge', br)
    comp = QQmlComponent(eng)
    comp.setData(b'import QtQml\nQtObject {\n'
                 b' property int n: bridge.meshCount()\n'
                 b' property string part: bridge.meshInfo(0).part\n'
                 b' property real rough: bridge.materialSpec("nope").roughness\n'
                 b' property bool ground: bridge.groundInfo().visible === true || bridge.groundInfo().visible === false\n'
                 b' property var geo: bridge.meshGeometry(0)\n'
                 b' property var tex: bridge.texture("groundfade", "alpha")\n'
                 b'}\n', QUrl())
    obj = comp.create()
    assert obj is not None, [e.toString() for e in comp.errors()]
    assert obj.property('n') == len(sc.meshes) >= 2
    assert obj.property('part') == sc.meshes[0].part
    assert abs(obj.property('rough') - 0.8) < 1e-6
    assert obj.property('ground') is True
    assert obj.property('geo') is br._geoms[0]
    tex = obj.property('tex')
    assert tex is not None and tex.textureData().size() == 256 * 256 * 4
    got = []
    br.cameraChanged.connect(lambda m: got.append(m))
    br.cameraChanged.emit({'az': 1.0, 'el': 0.5})
    assert got == [{'az': 1.0, 'el': 0.5}]
    br.reportPick(7, 'opening', 'door', 1.0, 2.0, 3.0, True)
    assert br.last_pick == {'hit': True, 'uid': 7, 'part': 'opening', 'material': 'door',
                            'pos': (1.0, -3.0, 2.0)}


def test_geometry_and_sky_buffers_match_numpy_bytes():
    import viewer3d_quick as vq
    sc = vq.build_scene(_faces())
    Geo = vq._geometry_cls()
    m = sc.meshes[0]
    g = Geo(m)
    assert bytes(g.vertexData()) == m.verts.tobytes()
    assert bytes(g.indexData()) == m.index.tobytes()
    assert g.stride() == vq.STRIDE_F * 4 and g.attributeCount() == 6
    br = vq.SceneBridge()
    td = br.skyTexture()
    assert td.textureData().size() == vq.SKY_W * vq.SKY_H * 8


def test_pipeline_cache_config_stays_in_scratch():
    import viewer3d_quick as vq
    for api in ('vulkan', 'd3d11'):
        cfg = vq.make_pipeline_cache_config(api)
        assert not cfg.isAutomaticPipelineCacheEnabled()
        assert '.cp_scratch' in cfg.pipelineCacheSaveFile()
        assert ('qtpipelinecache-%s.bin' % api) in cfg.pipelineCacheSaveFile()


def test_qsbc_round_trip_and_lock_in_scratch(tmp_path):
    import d3d_shader_cache as D
    q, s = D.cache_paths()
    assert '.cp_scratch' in q and '.cp_scratch' in s
    data = D.write_collection([], 0x060B00)
    p = tmp_path / 'x.qsbc'
    p.write_bytes(data)
    entries, ver = D.read_collection(str(p))
    assert entries == [] and ver == 0x060B00


def test_graphics_api_chain(monkeypatch):
    import viewer3d_quick as vq
    from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
    G = QSGRendererInterface.GraphicsApi
    got = []
    monkeypatch.setattr(QQuickWindow, 'setGraphicsApi', staticmethod(lambda a: got.append(a)))
    monkeypatch.setattr(vq, '_shader_bytecode', lambda d3d11: got.append(('dxbc', d3d11)))
    for env, want, api in (({'DENNCAD_3D_NO_VULKAN': '1'}, 'd3d11', G.Direct3D11),
                           ({'DENNCAD_3D_API': 'vulkan'}, 'vulkan', G.Vulkan),
                           ({'DENNCAD_3D_API': 'opengl'}, 'opengl', G.OpenGL)):
        got.clear()
        monkeypatch.setattr(vq, '_API_SET', False)
        for k in ('QSG_RHI_BACKEND', 'QT_WIDGETS_RHI_BACKEND', 'DENNCAD_3D_API', 'DENNCAD_3D_NO_VULKAN'):
            monkeypatch.delenv(k, raising=False)
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        vq._choose_graphics_api()
        assert vq.CHOSEN_API == want and api in got


def test_classic_fallback_and_shiboken_teardown():
    import shiboken6
    import viewer3d
    dlg = viewer3d.Viewer3DDialog(_faces(), None, renderer='quick')
    APP.processEvents()
    # Offscreen: Quick is unavailable, so the dialog is on Classic.
    assert dlg.renderer_kind == 'classic'
    assert type(dlg._view).__name__ == 'Viewer3DWidget'
    img = dlg._view.grab().toImage()
    assert not img.isNull() and img.width() > 10
    dlg.show()
    APP.processEvents()
    viewer3d.shutdown_all_3d_windows()
    APP.processEvents()
    assert not shiboken6.isValid(dlg)


def test_quick_widget_recycle_disconnect_is_quiet():
    import viewer3d_quick as vq
    v = vq.QuickViewer3DWidget(load_qml=False)
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        v.recycle()           # nothing connected: must not warn or raise
        v.failed.connect(lambda r: None)
        v.recycle()
    v.release()
    v.deleteLater()
    APP.processEvents()


def test_drag_controller_math_under_pyside6():
    import edit3d
    from PySide6.QtCore import QPointF, Qt

    class _View:
        _walk = False
        _cam = {'az': 0.0, 'el': 0.4, 'dist': 800.0, 'center': (0.0, 0.0, 48.0), 'scale': 1.0,
                'panx': 0.0, 'pany': 0.0, 'fov': 1.0, 'proj': 'persp', 'explode': 0.0}

        def width(self):
            return 800

        def height(self):
            return 600

    p = edit3d.plan_point_on_z(_View(), 400.0, 300.0, 0.0)
    assert p is not None and all(abs(c) < 1e4 for c in p)

    class _E:
        def position(self):
            return QPointF(1.0, 2.0)

        def modifiers(self):
            return Qt.KeyboardModifier.ShiftModifier

    ctl = edit3d.Drag3DController(_View())
    assert ctl._fine(_E()) is True


def test_edit3d_scene_walks_keep_cpp_ownership():
    """PySide6 6.11: parentItem() returning None hands a top-level item to
    Python. edit3d must not do that, or scene items die with the last ref."""
    import gc
    import shiboken6
    import edit3d
    from PySide6.QtWidgets import QGraphicsRectItem, QGraphicsScene

    class _Op(QGraphicsRectItem):
        wall_id = 'w1'

        def host_state(self):
            return ('state', self.wall_id)

        def apply_host_pose(self):
            pass

    class _Wall(QGraphicsRectItem):
        item_id = 'w1'

    sc = QGraphicsScene()
    for _ in range(3):
        sc.addItem(_Op())
    wall = _Wall()
    sc.addItem(wall)
    child = _Op(wall)
    assert len(edit3d.scene_opening_states(sc)) == 3
    assert len(edit3d.hosted_on_walls([wall])) == 3
    assert all(not shiboken6.ownedByPython(it) for it in sc.items())
    del child
    gc.collect()
    assert len(sc.items()) == 5
