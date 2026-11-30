"""Build .cp_scratch/testtree for the existing 3D tests (no conversion).

The tree is `git archive HEAD` of cp-ps6-3d (CQ's ported core + qt_compat +
CP's 3D) plus QB's PySide6 test files taken verbatim from qb-ps6-tests
(their committed port).  Nothing is edited or converted; it only exists
because the 3D test files are QB's and still name PyQt6 on this branch.
Never writes a tracked file.
"""
from __future__ import annotations

import io
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

WT = Path(__file__).resolve().parents[1]
OUT = WT / '.cp_scratch' / 'testtree'
QB_REF = 'qb-ps6-tests'
QB_FILES = ['conftest.py', 'pytest.ini', 'tests/_offscreen.py',
            'test_edit3d.py', 'test_cq_3d3.py', 'test_cq_3d4.py', 'test_picks_openings.py',
            'tests/test_3d1_quick_scene.py', 'tests/test_3d2_quick.py',
            'tests/test_cp_3d_roof_hw.py', 'tests/test_fail7b_basement_3d.py']


def git(*a, text=True):
    return subprocess.run(['git', *a], cwd=WT, capture_output=True, text=text, check=True).stdout


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    tar = git('archive', '--format=tar', 'HEAD', text=False)
    with tarfile.open(fileobj=io.BytesIO(tar)) as tf:
        tf.extractall(OUT, filter='data')
    qb = git('rev-parse', QB_REF).strip()
    took = []
    for rel in QB_FILES:
        try:
            data = subprocess.run(['git', 'show', '%s:%s' % (qb, rel)], cwd=WT,
                                  capture_output=True, check=True).stdout
        except subprocess.CalledProcessError:
            continue
        (OUT / rel).parent.mkdir(parents=True, exist_ok=True)
        (OUT / rel).write_bytes(data)
        took.append(rel)
    head = git('rev-parse', 'HEAD').strip()
    (OUT / '_testtree.txt').write_text('HEAD %s\nQB %s %s\n%s\n' % (head, QB_REF, qb, '\n'.join(took)),
                                       encoding='utf-8')
    print('testtree HEAD', head[:7], 'QB', qb[:7], 'files', len(took))


if __name__ == '__main__':
    sys.exit(main())
