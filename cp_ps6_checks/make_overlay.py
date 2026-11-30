"""Build .cp_scratch/overlay: a throwaway PySide6 copy of the whole app.

Scratch only.  It copies every tracked file of this worktree into
.cp_scratch/overlay.  CP-owned 3D files are copied as-is (already ported on
cp-ps6-3d).  Every OTHER file that still imports PyQt6 (CQ's core, QB's
tests) gets a mechanical preview conversion in the copy, so the 3D layer
can be exercised end to end under PySide6 before CQ/QB land their ports.
It never writes a tracked file and nothing in the overlay is committed.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

WT = Path(__file__).resolve().parents[1]
OUT = WT / '.cp_scratch' / 'overlay'
CP_FILES = {'viewer3d_quick.py', 'viewer3d_quick.qml', 'viewer3d.py',
            'viewer3d_gl.py', 'edit3d.py', 'd3d_shader_cache.py'}


def convert(src):
    s = src
    s = re.sub(r'from PyQt6 import sip', 'import shiboken6', s)
    s = re.sub(r'not\s+sip\.isdeleted\(', 'shiboken6.isValid(', s)
    s = re.sub(r'sip\.isdeleted\(([^()]*)\)', r'(not shiboken6.isValid(\1))', s)
    s = re.sub(r'\bsip\.delete\(', 'shiboken6.delete(', s)
    s = s.replace('from PyQt6.', 'from PySide6.').replace('from PyQt6 import', 'from PySide6 import')
    s = s.replace('import PyQt6.', 'import PySide6.')
    s = re.sub(r'\bpyqtSignal\b', 'Signal', s)
    s = re.sub(r'\bpyqtSlot\b', 'Slot', s)
    s = re.sub(r'\bpyqtProperty\b', 'Property', s)
    s = re.sub(r'\.exec_\(', '.exec(', s)
    return s


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    files = subprocess.run(['git', 'ls-files'], cwd=WT, capture_output=True,
                           text=True, check=True).stdout.splitlines()
    converted = []
    for rel in files:
        if rel.startswith(('packaging/', 'cp_ps6_checks/')):
            continue
        src = WT / rel
        if not src.is_file():
            continue
        dst = OUT / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if rel.endswith('.py') and Path(rel).name not in CP_FILES:
            text = src.read_text(encoding='utf-8', errors='surrogateescape')
            if 'PyQt6' in text or 'pyqtSignal' in text:
                dst.write_text(convert(text), encoding='utf-8', errors='surrogateescape',
                               newline='')
                converted.append(rel)
                continue
        shutil.copy2(src, dst)
    (OUT / '_overlay_converted.txt').write_text('\n'.join(converted) + '\n', encoding='utf-8')
    print('overlay', OUT, 'files', len(files), 'preview-converted', len(converted))


if __name__ == '__main__':
    main()
