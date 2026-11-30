"""Shared offscreen setup for CQ FAIL tests."""
import os
import sys
from pathlib import Path

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.argv = ['archcad']

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import qt_compat  # noqa: F401  PySide6 shims; load before any item code
from PySide6.QtWidgets import QApplication
import store_license

store_license.force(False)
store_license.suppress_prompt(True)

_app = None


def app():
    global _app
    inst = QApplication.instance()
    if inst is None:
        inst = QApplication(sys.argv)
    _app = inst
    return inst
