"""Run the existing 3D tests under PySide6 (offscreen, isolated, PyQt6 blocked).

    .venv-ps6\\Scripts\\python.exe cp_ps6_checks\\make_testtree.py
    .venv-ps6\\Scripts\\python.exe cp_ps6_checks\\run_tests_ps6.py [pytest args]

Runs in .cp_scratch/testtree (this branch's HEAD + QB's committed PySide6
test files, see make_testtree.py): CQ's real ported core, no conversion.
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
    _iso.use_tree(_iso.TESTTREE)
    import pytest
    args = sys.argv[1:] or DEFAULT
    rc = pytest.main(['-q', '-rf', '-p', 'no:cacheprovider', '-o', 'addopts=',
                      '--tb=short'] + args)
    leaked = [k for k, v in sys.modules.items() if k.startswith('PyQt6') and v is not None]
    print('PYQT6_LOADED', leaked, flush=True)
    sys.exit(int(rc))
