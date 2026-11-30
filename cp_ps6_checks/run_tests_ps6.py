"""Run existing 3D tests under PySide6 (offscreen, isolated, PyQt6 blocked).

    .venv-ps6\\Scripts\\python.exe cp_ps6_checks\\run_tests_ps6.py [pytest args]

Tests run from the scratch overlay (make_overlay.py) because QB's test files
and CQ's core still import PyQt6 on their branches.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _iso  # noqa: E402

DEFAULT = ['test_edit3d.py', 'test_cq_3d3.py', 'test_cq_3d4.py', 'test_picks_openings.py',
           'tests/test_3d1_quick_scene.py', 'tests/test_3d2_quick.py',
           'tests/test_cp_3d_roof_hw.py', 'tests/test_fail7b_basement_3d.py']

if __name__ == '__main__':
    _iso.isolate('pytest')
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    _iso.use_overlay()
    _iso.keepalive_parent_item()  # CQ-core preview only, see _iso.py
    import pytest
    args = sys.argv[1:] or DEFAULT
    # --noconftest: QB's conftest os._exit()s before the report prints;
    # its cache isolation is already done by _iso.isolate().
    rc = pytest.main(['-q', '-rf', '-p', 'no:cacheprovider', '--noconftest', '-o', 'addopts=',
                      '--tb=short'] + args)
    leaked = [k for k, v in sys.modules.items() if k.startswith('PyQt6') and v is not None]
    print('PYQT6_LOADED', leaked)
    sys.exit(int(rc))
