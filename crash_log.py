"""Crash net for DennCad (CQ-08).

* ``setup_logging()``: rotating log file ``denncad.log`` under the per-user
  app data folder (``%LOCALAPPDATA%\\DennTech\\DennCad\\logs``; tests and the
  live harness redirect LOCALAPPDATA, so they never touch the owner's folder).
  ``DENNCAD_LOG_DIR`` overrides the folder.
* ``install_crash_handlers()``: ``sys.excepthook`` + ``threading.excepthook``
  log the traceback and show one plain error dialog (rate-limited), and a Qt
  message handler sends Qt warnings to the log while still echoing them to
  stderr like Qt's default handler.

Only exception types, messages and tracebacks are logged; no environment,
settings or license data.
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import sys
import threading
import time
import traceback
from pathlib import Path

LOGGER_NAME = 'denncad'
LOG_FILE = 'denncad.log'
_MAX_BYTES = 1_000_000
_BACKUPS = 3
_DIALOG_GAP_S = 5.0

_state = {'handler': None, 'installed': False, 'last_dialog': 0.0,
          'in_dialog': False, 'prev_qt': None}


def log_dir() -> Path:
    override = os.environ.get('DENNCAD_LOG_DIR', '').strip()
    if override:
        return Path(override)
    base = os.environ.get('LOCALAPPDATA') or str(Path.home() / 'AppData' / 'Local')
    return Path(base) / 'DennTech' / 'DennCad' / 'logs'


def log_path() -> Path:
    return log_dir() / LOG_FILE


def setup_logging(level=logging.INFO) -> logging.Logger:
    """Attach the rotating file handler to the 'denncad' logger (idempotent)."""
    logger = logging.getLogger(LOGGER_NAME)
    if _state['handler'] is not None:
        return logger
    try:
        folder = log_dir()
        folder.mkdir(parents=True, exist_ok=True)
        h = logging.handlers.RotatingFileHandler(
            folder / LOG_FILE, maxBytes=_MAX_BYTES, backupCount=_BACKUPS,
            encoding='utf-8', delay=True)
    except OSError:
        # No writable app-data folder: keep running, log to stderr only.
        h = logging.StreamHandler(sys.stderr)
    h.setFormatter(logging.Formatter(
        '%(asctime)s %(levelname)s %(name)s: %(message)s'))
    # On the root logger so module loggers (mainwindow, canvas, ...) land in
    # the file too; root stays at WARNING, the app's own 'denncad.*' at INFO.
    root = logging.getLogger()
    root.addHandler(h)
    if root.level == logging.NOTSET or root.level > logging.WARNING:
        root.setLevel(logging.WARNING)
    logger.setLevel(level)
    _state['handler'] = h
    return logger


def _dialogs_enabled() -> bool:
    if os.environ.get('DENNCAD_NO_CRASH_DIALOG', '').strip():
        return False
    if os.environ.get('QT_QPA_PLATFORM', '').strip().lower() in ('offscreen', 'minimal'):
        return False
    return 'pytest' not in sys.modules


def _dialog_parent(app):
    """The active window, else the first visible main window, else None."""
    try:
        w = app.activeWindow()
        if w is not None:
            return w.window()
        from PySide6.QtWidgets import QMainWindow
        tops = [t for t in app.topLevelWidgets()
                if isinstance(t, QMainWindow) and t.isVisible()]
        return tops[0] if tops else None
    except Exception:
        return None


def build_error_box(title: str, text: str, detail: str = '', parent=None):
    """The crash box, parented to and centred on the main window (its screen),
    or on the screen under the mouse when there is no window yet."""
    from PySide6.QtGui import QCursor, QGuiApplication
    from PySide6.QtWidgets import QMessageBox
    box = QMessageBox(QMessageBox.Icon.Critical, title, text,
                      QMessageBox.StandardButton.Ok, parent)
    if detail:
        box.setDetailedText(detail)
    try:
        box.adjustSize()
        if parent is not None:
            area = parent.frameGeometry()
        else:
            scr = (QGuiApplication.screenAt(QCursor.pos())
                   or QGuiApplication.primaryScreen())
            area = scr.availableGeometry()
        r = box.frameGeometry()
        r.moveCenter(area.center())
        box.move(r.topLeft())
    except Exception:
        pass
    return box


def show_error_dialog(title: str, text: str, detail: str = '') -> None:
    """One modal error box at a time, at most one per few seconds."""
    if not _dialogs_enabled() or _state['in_dialog']:
        return
    now = time.monotonic()
    if now - _state['last_dialog'] < _DIALOG_GAP_S:
        return
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
    except Exception:
        return
    app = QApplication.instance()
    if app is None or threading.current_thread() is not threading.main_thread():
        return
    _state['in_dialog'] = True
    _state['last_dialog'] = now
    try:
        box = build_error_box(title, text, detail, _dialog_parent(app))
        box.exec()
    except Exception:
        pass
    finally:
        _state['in_dialog'] = False
        _state['last_dialog'] = time.monotonic()


def _excepthook(exc_type, exc, tb):
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    detail = ''.join(traceback.format_exception(exc_type, exc, tb))
    logging.getLogger(LOGGER_NAME).error('Unhandled exception\n%s', detail)
    try:
        sys.__stderr__.write(detail)
    except Exception:
        pass
    show_error_dialog(
        'DennCad - Unexpected error',
        f'Something went wrong: {exc_type.__name__}: {exc}\n\n'
        'DennCad will keep running. Save your work under a new name if '
        f'anything looks wrong.\n\nDetails were written to:\n{log_path()}',
        detail)


def _thread_hook(args):
    if args.exc_type is SystemExit:
        return
    detail = ''.join(traceback.format_exception(
        args.exc_type, args.exc_value, args.exc_traceback))
    name = getattr(args.thread, 'name', '?')
    logging.getLogger(LOGGER_NAME).error('Unhandled exception in thread %s\n%s',
                                         name, detail)


def _qt_message_handler(mode, context, message):
    try:
        from PySide6.QtCore import QtMsgType
        lvl = {QtMsgType.QtDebugMsg: logging.DEBUG,
               QtMsgType.QtInfoMsg: logging.INFO,
               QtMsgType.QtWarningMsg: logging.WARNING,
               QtMsgType.QtCriticalMsg: logging.ERROR,
               QtMsgType.QtFatalMsg: logging.CRITICAL}.get(mode, logging.WARNING)
    except Exception:
        lvl = logging.WARNING
    if lvl >= logging.WARNING:
        logging.getLogger(LOGGER_NAME + '.qt').log(lvl, '%s', message)
    try:
        sys.__stderr__.write(f'{message}\n')
    except Exception:
        pass


def install_crash_handlers(qt: bool = True) -> None:
    """Install the excepthooks (and the Qt message handler). Idempotent."""
    setup_logging()
    if _state['installed']:
        return
    sys.excepthook = _excepthook
    threading.excepthook = _thread_hook
    if qt:
        try:
            from PySide6.QtCore import qInstallMessageHandler
            _state['prev_qt'] = qInstallMessageHandler(_qt_message_handler)
        except Exception:
            pass
    _state['installed'] = True
    logging.getLogger(LOGGER_NAME).info('DennCad started (Python %s)',
                                        sys.version.split()[0])


_swallowed: dict = {}


def note_swallowed(where: str, limit: int = 3) -> None:
    """Log an exception a handler deliberately ignores (CQ-08).

    Call it first thing inside the except block. The handler keeps doing what
    it did (pass, fall back, return a default); this only writes the traceback
    to denncad.log, at most `limit` times per site per session, and never
    raises. With no logging set up (scripts, bare tests) it stays quiet."""
    try:
        n = _swallowed.get(where, 0)
        _swallowed[where] = n + 1
        if n >= limit:
            return
        log = logging.getLogger(LOGGER_NAME + '.swallowed')
        if not log.hasHandlers():
            return
        more = ' (further ones not logged)' if n + 1 == limit else ''
        log.warning('%s: ignored exception%s', where, more, exc_info=True)
    except Exception:   # noqa: BLE001 - logging must never break the caller
        pass


def get_logger(name: str = '') -> logging.Logger:
    return logging.getLogger(f'{LOGGER_NAME}.{name}' if name else LOGGER_NAME)
