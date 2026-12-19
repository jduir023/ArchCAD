"""
DennCad — Entry point
Phase 1: Core canvas (grid, rooms, walls, select/move, zoom/pan, save/load)
"""

import os
import sys
from pathlib import Path


def _per_monitor_v2() -> None:
    """Ask Windows for PerMonitorV2 before Qt starts, so the window scales."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        return


def settings_ini_dir(value=None):
    """Folder for the optional DENNCAD_SETTINGS_INI settings profile, or None.

    The value may be a folder or a path to a .ini file (its folder is used)."""
    if value is None:
        value = os.environ.get("DENNCAD_SETTINGS_INI", "")
    value = (value or "").strip().strip('"')
    if not value:
        return None
    path = Path(value).expanduser()
    if path.suffix.lower() == ".ini":
        path = path.parent
    return path


def apply_settings_ini_override():
    """Optional QSettings isolation (Wren walks): when DENNCAD_SETTINGS_INI is
    set, every default-format QSettings goes to an INI file under that folder
    instead of HKCU. Unset or empty: nothing changes."""
    folder = settings_ini_dir()
    if folder is None:
        return None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        from PySide6.QtCore import QSettings
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(folder))
    except Exception:
        return None
    return folder


_per_monitor_v2()
apply_settings_ini_override()

import qt_compat  # noqa: F401  PySide6 shims; load before any item code
from PySide6.QtWidgets import QApplication
from PySide6.QtGui     import QPalette, QColor, QFont, QIcon
from mainwindow import MainWindow

_ICON_PATH = Path(__file__).resolve().with_name('icon.ico')


# Near-black Fusion palette + stylesheet.  Accent = orange selection (#ff6600).
_APP_QSS = """
QWidget {
    background-color: #0a0a0a;
    color: #e6e6e6;
    font-family: 'Segoe UI';
    font-size: 9pt;
}
QMainWindow, QDialog, QMessageBox {
    background-color: #0a0a0a;
    color: #e6e6e6;
}
QMenuBar {
    background: #050505;
    color: #e6e6e6;
    border-bottom: 1px solid #222;
    padding: 2px 0;
}
QMenuBar::item { background: transparent; padding: 4px 10px; }
QMenuBar::item:selected { background: #1a1a1a; color: #ff8833; }
QMenu {
    background: #111;
    color: #e6e6e6;
    border: 1px solid #333;
}
QMenu::item:selected { background: #2a2a2a; color: #ff8833; }
QMenu::separator { height: 1px; background: #2a2a2a; margin: 4px 8px; }

QDockWidget {
    color: #cccccc;
    titlebar-close-icon: none;
}
QDockWidget::title {
    background: #111;
    color: #dddddd;
    padding: 4px 8px;
    border-bottom: 1px solid #222;
    font-weight: bold;
}
QDockWidget > QWidget { background: #0d0d0d; }

QStatusBar {
    background: #050505;
    color: #888;
    border-top: 1px solid #222;
}
QStatusBar QLabel { background: transparent; color: #888; }

QScrollArea, QAbstractScrollArea {
    background: #0d0d0d;
    border: none;
}
QScrollBar:vertical {
    background: #0a0a0a; width: 12px; margin: 0;
}
QScrollBar::handle:vertical {
    background: #333; min-height: 24px; border-radius: 4px;
}
QScrollBar::handle:vertical:hover { background: #4a4a4a; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal {
    background: #0a0a0a; height: 12px; margin: 0;
}
QScrollBar::handle:horizontal {
    background: #333; min-width: 24px; border-radius: 4px;
}
QScrollBar::handle:horizontal:hover { background: #4a4a4a; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {
    background: #141414;
    color: #e6e6e6;
    border: 1px solid #333;
    border-radius: 3px;
    padding: 3px 6px;
    selection-background-color: #c85a14;
}
QComboBox:hover, QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover {
    border-color: #555;
}
QComboBox::drop-down { border: none; width: 18px; }
QComboBox QAbstractItemView {
    background: #111;
    color: #e6e6e6;
    selection-background-color: #c85a14;
    border: 1px solid #333;
    outline: none;
}

QPushButton {
    background: #1a1a1a;
    color: #e6e6e6;
    border: 1px solid #333;
    border-radius: 3px;
    padding: 4px 10px;
}
QPushButton:hover { background: #242424; border-color: #555; }
QPushButton:pressed { background: #111; }
QPushButton:disabled { color: #555; border-color: #222; }

QToolButton {
    background: transparent;
    color: #e6e6e6;
    border: 1px solid transparent;
    border-radius: 3px;
}
QToolButton:hover { background: #222; border-color: #444; }
QToolButton:checked { background: #2a1a0e; border-color: #c85a14; }

QCheckBox { color: #e6e6e6; spacing: 6px; }
QCheckBox::indicator {
    width: 14px; height: 14px;
    border: 1px solid #444; border-radius: 2px; background: #141414;
}
QCheckBox::indicator:checked { background: #c85a14; border-color: #e07020; }
/* CP-UI-040: partly ticked (= auto) must not look like unticked. */
QCheckBox::indicator:indeterminate {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #141414, stop:0.42 #141414, stop:0.43 #8a5a30,
        stop:0.57 #8a5a30, stop:0.58 #141414, stop:1 #141414);
    border-color: #c85a14;
}
QRadioButton { color: #e6e6e6; spacing: 6px; }
QRadioButton::indicator {
    width: 13px; height: 13px; border-radius: 7px;
    border: 1px solid #444; background: #141414;
}
QRadioButton::indicator:checked { background: #c85a14; border-color: #e07020; }

/* CP-UI-072: visible spin-box arrows on the dark theme. */
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {
    background: #1e1e1e; border-left: 1px solid #333; width: 16px;
}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover { background: #2a2a2a; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {
    width: 0; height: 0;
    border-left: 4px solid transparent; border-right: 4px solid transparent;
    border-bottom: 5px solid #d0d0d0;
}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    width: 0; height: 0;
    border-left: 4px solid transparent; border-right: 4px solid transparent;
    border-top: 5px solid #d0d0d0;
}
QSpinBox::up-arrow:disabled, QDoubleSpinBox::up-arrow:disabled { border-bottom-color: #555; }
QSpinBox::down-arrow:disabled, QDoubleSpinBox::down-arrow:disabled { border-top-color: #555; }
QComboBox::down-arrow {
    width: 0; height: 0;
    border-left: 4px solid transparent; border-right: 4px solid transparent;
    border-top: 5px solid #d0d0d0;
}

/* CP-UI-073: explicit dark rules instead of the Fusion fallback. */
QGroupBox {
    border: 1px solid #2a2a2a; border-radius: 4px;
    margin-top: 10px; padding-top: 6px; color: #e6e6e6;
}
QGroupBox::title {
    subcontrol-origin: margin; left: 8px; padding: 0 4px; color: #ff8833;
}
QTextEdit, QPlainTextEdit, QTextBrowser {
    background: #0d0d0d; color: #e6e6e6; border: 1px solid #222;
    selection-background-color: #c85a14;
}
QProgressBar {
    background: #141414; color: #e6e6e6; border: 1px solid #333;
    border-radius: 3px; text-align: center;
}
QProgressBar::chunk { background: #c85a14; border-radius: 2px; }

QHeaderView::section {
    background: #111;
    color: #ccc;
    border: none;
    border-right: 1px solid #222;
    border-bottom: 1px solid #222;
    padding: 4px 6px;
}
QTableWidget, QTableView, QTreeWidget {
    background: #0d0d0d;
    alternate-background-color: #141414;
    color: #e6e6e6;
    gridline-color: #222;
    selection-background-color: #c85a14;
    selection-color: #fff;
    border: 1px solid #222;
}
QTableWidget::item:selected, QTreeWidget::item:selected {
    background: #c85a14; color: #fff;
}

QTabWidget::pane { border: 1px solid #222; background: #0d0d0d; }
QToolTip {
    background: #111; color: #eee;
    border: 1px solid #444; padding: 4px;
}
QInputDialog, QFileDialog { background: #0a0a0a; color: #e6e6e6; }
"""


def _dark_palette() -> QPalette:
    p = QPalette()
    bg, alt, txt, btn = QColor('#0a0a0a'), QColor('#141414'), QColor('#e6e6e6'), QColor('#1a1a1a')
    p.setColor(QPalette.ColorRole.Window,          bg)
    p.setColor(QPalette.ColorRole.WindowText,      txt)
    p.setColor(QPalette.ColorRole.Base,            QColor('#0d0d0d'))
    p.setColor(QPalette.ColorRole.AlternateBase,   alt)
    p.setColor(QPalette.ColorRole.ToolTipBase,     QColor('#111111'))
    p.setColor(QPalette.ColorRole.ToolTipText,     txt)
    p.setColor(QPalette.ColorRole.Text,            txt)
    p.setColor(QPalette.ColorRole.Button,          btn)
    p.setColor(QPalette.ColorRole.ButtonText,      txt)
    p.setColor(QPalette.ColorRole.BrightText,      QColor('#ff5050'))
    p.setColor(QPalette.ColorRole.Highlight,       QColor('#c85a14'))
    p.setColor(QPalette.ColorRole.HighlightedText, QColor('#ffffff'))
    p.setColor(QPalette.ColorRole.Link,            QColor('#5aa0ff'))
    p.setColor(QPalette.ColorRole.PlaceholderText, QColor('#777777'))
    p.setColor(QPalette.ColorRole.Light,           QColor('#2a2a2a'))
    p.setColor(QPalette.ColorRole.Mid,             QColor('#1a1a1a'))
    p.setColor(QPalette.ColorRole.Dark,            QColor('#050505'))
    p.setColor(QPalette.ColorRole.Shadow,          QColor('#000000'))
    return p


def _startup_path() -> str:
    """First real file on the command line. The installer passes a double-clicked .acad."""
    for arg in sys.argv[1:]:
        if not arg or arg.startswith('-'):
            continue
        if Path(arg).is_file():
            return str(Path(arg))
    return ''


def main():
    try:
        import d3d_shader_cache as dsc
        dsc.isolate_qt_caches()
    except Exception:
        pass
    try:
        # After isolate_qt_caches: a redirected LOCALAPPDATA keeps probe logs
        # out of the owner's folder. Rotating log + error dialog (CQ-08).
        import crash_log
        crash_log.install_crash_handlers()
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setApplicationName('DennCad')
    app.setOrganizationName('DennTech')
    import qt_compat as _qtc
    app.setStyle(_qtc.menu_style('Fusion'))   # Fusion + forgiving submenus (ranch walk)
    app.setPalette(_dark_palette())
    app.setStyleSheet(_APP_QSS)
    app.setFont(QFont('Segoe UI', 9))
    if _ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(_ICON_PATH)))
    try:
        import d3d_shader_cache as dsc
        dsc.assert_cache_location_isolated()
        dsc._ensure_quit_hook()
    except RuntimeError:
        raise
    except Exception:
        pass

    w = MainWindow()
    if _ICON_PATH.exists():
        w.setWindowIcon(QIcon(str(_ICON_PATH)))
    opened = _startup_path()
    if opened and w._canvas.open_project(opened):
        w._sync_title()
        w._refresh_sheet_start()
    # Lake house walk N8: reopen maximized / where it was closed.
    if w.restore_window_geometry():
        w.showMaximized()
    else:
        w.show()
    showed_disclaimer = _first_launch_note(w)
    from store_license import maybe_ask_review
    maybe_ask_review(w, showed_disclaimer=showed_disclaimer)
    sys.exit(app.exec())


def _first_launch_note(window) -> bool:
    """One dialog the first time the app is opened. Tests do not call main()."""
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QMessageBox
    from app_defaults import DISCLAIMER
    settings = QSettings()
    seen = settings.value('disclaimer_seen')
    if seen in (True, 'true', '1', 1):
        return False
    QMessageBox.information(
        window, 'Check the numbers',
        DISCLAIMER + '\n\nThis note is also in Help, About, and on every estimate.')
    settings.setValue('disclaimer_seen', True)
    return True


if __name__ == '__main__':
    main()
