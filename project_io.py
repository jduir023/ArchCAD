"""Project file I/O shared by the canvas and the estimator (CQ-21 Batch 1).

* ``atomic_write_json``: write a whole .acad in ONE pass to a temp file in the
  same folder, flush + fsync, keep a ``.bak`` copy of the last good file, then
  ``os.replace`` over the target. A crash, full disk or OneDrive/antivirus lock
  never leaves a half-written project; on failure the original is untouched.
* Version check + migration chain for the .acad schema (CQ-07). Files newer
  than this build are reported so the caller can open them read-only.

No Qt imports here so the module is testable without a QApplication.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import time

log = logging.getLogger('denncad.project_io')

CURRENT_VERSION = 3
CURRENT_SCHEMA = 'denncad-v3-hosted-openings'

# Top-level keys this build reads and writes itself. Anything else in a file
# (written by a newer build or a tool) is carried through a re-save untouched.
KNOWN_TOP_KEYS = frozenset((
    'version', 'schema', 'scale_ratio', 'paper_w', 'paper_h', 'layers',
    'items', 'foundation',
))


class ProjectFileError(Exception):
    """A project could not be read or written. ``str()`` is user-facing."""


class ProjectSaveError(ProjectFileError):
    pass


class ProjectOpenError(ProjectFileError):
    pass


# ── Atomic save ──────────────────────────────────────────────────────────────

def backup_path(path: str) -> str:
    return str(path) + '.bak'


def atomic_write_json(path: str, data, *, indent: int = 2,
                      keep_backup: bool = True, retries: int = 4,
                      retry_delay: float = 0.25) -> None:
    """Write ``data`` as JSON to ``path`` atomically.

    The text is produced first (a TypeError never touches the disk), written
    to ``.<name>.<random>.tmp`` beside the target, flushed and fsynced, then
    moved over the target with ``os.replace``. Text mode with the platform
    newline is kept so a saved file is byte-identical to what the old
    ``open(path, 'w')`` + ``json.dump`` produced.

    A ``PermissionError`` on the final rename (OneDrive sync, antivirus or a
    second DennCad holding the file) is retried a few times, then raised as
    ``ProjectSaveError`` with a plain message. The original file is never
    truncated and the temp file is always removed.
    """
    path = os.fspath(path)
    text = json.dumps(data, indent=indent)
    folder = os.path.dirname(os.path.abspath(path)) or '.'
    base = os.path.basename(path)
    try:
        fd, tmp = tempfile.mkstemp(prefix=f'.{base}.', suffix='.tmp', dir=folder)
    except OSError as exc:
        raise ProjectSaveError(
            f'Could not write to the folder\n{folder}\n\n{exc}') from exc
    try:
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
        except OSError as exc:
            raise ProjectSaveError(
                f'Could not write the project (disk full or not writable?)\n'
                f'{path}\n\n{exc}\n\nThe file on disk was not changed.') from exc
        # A locked target fails fast with the plain message BEFORE the .bak copy
        # (Wren gate 6a): never copy or replace while another program holds it.
        _check_not_locked(path, base, retries, retry_delay)
        if keep_backup and os.path.isfile(path):
            _rotate_backup(path)
        last_exc = None
        for attempt in range(max(1, int(retries))):
            try:
                os.replace(tmp, path)
                return
            except PermissionError as exc:
                last_exc = exc
                log.warning('save: %s is locked (attempt %d): %s',
                            base, attempt + 1, exc)
                time.sleep(retry_delay)
            except OSError as exc:
                raise ProjectSaveError(
                    f'Could not replace the project file\n{path}\n\n{exc}\n\n'
                    'The file on disk was not changed.') from exc
        raise ProjectSaveError(_locked_message(base, last_exc))
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                log.warning('save: could not remove temp file %s', tmp)


def _locked_message(base: str, exc) -> str:
    return (f'{base} is locked by another program (OneDrive sync, antivirus '
            f'or another DennCad window).\n\nThe file on disk was not changed. '
            f'Wait a moment and save again, or use Save As.\n\n{exc}')


def _check_not_locked(path: str, base: str, retries: int, retry_delay: float) -> None:
    """Open the existing target for read+write (no truncate, no write) and close
    it. A sharing violation means another program holds the file: retry a few
    times, then raise ``ProjectSaveError``. Missing files and other errors are
    left to the replace step."""
    if not os.path.isfile(path):
        return
    flags = os.O_RDWR | getattr(os, 'O_BINARY', 0)
    last_exc = None
    for attempt in range(max(1, int(retries))):
        try:
            fd = os.open(path, flags)
        except PermissionError as exc:
            last_exc = exc
            log.warning('save: %s is locked (probe %d): %s', base, attempt + 1, exc)
            time.sleep(retry_delay)
            continue
        except OSError:
            return
        os.close(fd)
        return
    raise ProjectSaveError(_locked_message(base, last_exc))


def _rotate_backup(path: str) -> None:
    """Copy the current file to ``<path>.bak`` (atomically). Best effort."""
    bak = backup_path(path)
    folder = os.path.dirname(os.path.abspath(path)) or '.'
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(prefix=f'.{os.path.basename(bak)}.',
                                   suffix='.tmp', dir=folder)
        os.close(fd)
        shutil.copy2(path, tmp)
        os.replace(tmp, bak)
        tmp = None
    except Exception as exc:  # best effort: a failed .bak never blocks the save
        log.warning('save: could not refresh backup %s: %s', bak, exc)
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


# ── Read + version check / migration ────────────────────────────────────────

def read_project_json(path: str) -> dict:
    """Parse a .acad file. Raises ``ProjectOpenError`` with a plain message."""
    name = os.path.basename(os.fspath(path))
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except json.JSONDecodeError as exc:
        raise ProjectOpenError(
            f'{name} is damaged or is not a DennCad project '
            f'(line {exc.lineno}, column {exc.colno}: {exc.msg}).') from exc
    except UnicodeDecodeError as exc:
        raise ProjectOpenError(
            f'{name} is not a DennCad project (not UTF-8 text).') from exc
    except OSError as exc:
        raise ProjectOpenError(f'Could not read {name}:\n{exc}') from exc
    if not isinstance(data, dict):
        raise ProjectOpenError(f'{name} is not a DennCad project (no project data).')
    if not isinstance(data.get('items', []), list):
        raise ProjectOpenError(f'{name} is damaged: the item list is not a list.')
    if 'layers' in data and not isinstance(data.get('layers'), list):
        raise ProjectOpenError(f'{name} is damaged: the layer list is not a list.')
    return data


def file_version(data: dict) -> int:
    """Schema version of a parsed project. Missing or unreadable = 1."""
    v = data.get('version', 1)
    try:
        if isinstance(v, bool):
            return 1
        return int(v)
    except (TypeError, ValueError):
        return 1


def _v1_to_v2(data: dict) -> dict:
    # v1 had no page block; the loader already falls back to the canvas
    # defaults when 'scale_ratio' is absent, so nothing is rewritten here.
    return data


def _v2_to_v3(data: dict) -> dict:
    # v3 added wall-hosted openings; free openings in v2 files are bound in
    # place by Canvas.bind_openings_in_place() after loading.
    return data


# from_version -> function returning the data at from_version + 1.
MIGRATIONS = {1: _v1_to_v2, 2: _v2_to_v3}


class MigrationResult:
    __slots__ = ('data', 'from_version', 'newer', 'steps')

    def __init__(self, data, from_version, newer, steps):
        self.data = data
        self.from_version = from_version
        self.newer = newer
        self.steps = steps


def migrate(data: dict) -> MigrationResult:
    """Bring ``data`` up to CURRENT_VERSION through the MIGRATIONS chain.

    Never drops fields. A file newer than this build comes back unchanged
    with ``newer=True`` so the caller can open it read-only.
    """
    v = file_version(data)
    if v > CURRENT_VERSION:
        return MigrationResult(data, v, True, [])
    steps = []
    cur = max(1, v)
    while cur < CURRENT_VERSION:
        fn = MIGRATIONS.get(cur)
        if fn is None:
            raise ProjectOpenError(f'No upgrade path from file version {cur}.')
        data = fn(data)
        steps.append(f'{cur}->{cur + 1}')
        cur += 1
    return MigrationResult(data, v, False, steps)


def extra_top_level(data: dict) -> dict:
    """Top-level keys this build does not own; carried through a re-save."""
    return {k: v for k, v in data.items() if k not in KNOWN_TOP_KEYS}
