"""Direct3D 11 bytecode for the Quick 3D material shader cache.

Quick 3D keeps the shaders it generates for 3D materials in a disk cache
(``q3dshadercache.qsbc``), but only as HLSL source. With Direct3D 11 every
launch then compiles that HLSL again (D3DCompile, ~0.1-0.4 s per material
pass) on the UI thread: the window freezes while a 3D view opens. A QShader
that also carries DXBC bytecode is used as is (QRhiD3D11 looks for DXBC
before HLSL), so this module:

* compiles the HLSL of every cached shader in a background thread and keeps
  the bytecode in a side file (``denncad-dxbc.bin``), keyed by the SHA-1 of
  the source, target and entry point;
* before the first 3D view starts, adds that bytecode to the cache file, so
  Quick 3D loads shaders that need no compiling.

Nothing here is needed for Vulkan or OpenGL. Any read or format problem
leaves the cache file untouched (the file is only replaced after the rebuilt
data parses back to the same shaders).
"""
from __future__ import annotations

import hashlib
import io
import logging
import os
import shutil
import struct
import threading
import time
import zlib

LOG = logging.getLogger(__name__)

MAGIC = 0x3933333335346337
HEADER = 8 + 1 + 4 + 8
QSBC_VERSION = 0x20                    # QQsbCollection::Version::Two
SIDE_MAGIC = b'DNCDXBC1'

# QShader::Source / Variant / Stage values used here
SPIRV, GLSL, HLSL, DXBC = 0, 1, 2, 3
STAGE_TARGET = {0: b'vs_5_0', 1: b'hs_5_0', 2: b'ds_5_0', 3: b'gs_5_0', 4: b'ps_5_0', 5: b'cs_5_0'}

# QSB versions (qshader_p.h)
V_NO_IO_BLOCKS = 8
V_NO_EXT_STORAGE = 7
V_NO_NATIVE_INFO = 6
V_NO_SEPARATE = 5
V_NO_ARRAYDIMS = 4


class FormatError(Exception):
    pass


class _R:
    """Big-endian QDataStream reader (Qt_5_10 / Qt_6_0 basic types)."""

    def __init__(self, data, pos=0):
        self.d = data
        self.p = pos

    def _take(self, n):
        if self.p + n > len(self.d):
            raise FormatError('truncated')
        b = self.d[self.p:self.p + n]
        self.p += n
        return b

    def i32(self):
        return struct.unpack('>i', self._take(4))[0]

    def u32(self):
        return struct.unpack('>I', self._take(4))[0]

    def i64(self):
        return struct.unpack('>q', self._take(8))[0]

    def u8(self):
        return self._take(1)[0]

    def size(self):
        n = self.u32()
        if n == 0xFFFFFFFE:                       # Qt 6.7 extended size
            n = self.i64()
        return n

    def bytes_(self):
        n = self.u32()
        if n == 0xFFFFFFFF:
            return None
        if n == 0xFFFFFFFE:
            n = self.i64()
        return self._take(n)

    def qstring(self):
        n = self.u32()
        if n == 0xFFFFFFFF:
            return None
        return self._take(n)


def _w_bytes(b):
    if b is None:
        return struct.pack('>I', 0xFFFFFFFF)
    return struct.pack('>I', len(b)) + b


# -- QShader ----------------------------------------------------------------

def _skip_decorations(r, v):
    r.i32(); r.i32(); r.i32(); r.i32(); r.i32()
    if v > V_NO_ARRAYDIMS:
        for _ in range(r.i32()):
            r.i32()
    if v > V_NO_NATIVE_INFO:
        r.u8()


def _skip_block_member(r, v):
    r.qstring(); r.i32(); r.i32(); r.i32()
    for _ in range(r.i32()):
        r.i32()
    r.i32(); r.i32(); r.u8()
    for _ in range(r.i32()):
        _skip_block_member(r, v)


def _skip_inout(r, v):
    r.qstring(); r.i32()
    _skip_decorations(r, v)
    if v > V_NO_IO_BLOCKS:
        for _ in range(r.i32()):
            _skip_block_member(r, v)


def _skip_builtin(r, v):
    r.i32()
    if v > V_NO_IO_BLOCKS:
        r.i32()
        for _ in range(r.i32()):
            r.i32()


def _skip_description(r, v):
    for _ in range(r.i32()):
        _skip_inout(r, v)
    for _ in range(r.i32()):
        _skip_inout(r, v)
    for _ in range(r.i32()):                  # uniform blocks
        r.qstring(); r.qstring(); r.i32(); r.i32(); r.i32()
        for _ in range(r.i32()):
            _skip_block_member(r, v)
    for _ in range(r.i32()):                  # push constants
        r.qstring(); r.i32()
        for _ in range(r.i32()):
            _skip_block_member(r, v)
    for _ in range(r.i32()):                  # storage blocks
        r.qstring(); r.qstring(); r.i32(); r.i32(); r.i32()
        for _ in range(r.i32()):
            _skip_block_member(r, v)
        if v > V_NO_EXT_STORAGE:
            r.i32(); r.i32()
    for _ in range(r.i32()):                  # combined image samplers
        r.qstring(); r.i32(); _skip_decorations(r, v)
    for _ in range(r.i32()):                  # storage images
        r.qstring(); r.i32(); _skip_decorations(r, v)
    r.u32(); r.u32(); r.u32()
    if v > V_NO_SEPARATE:
        for _ in range(r.i32()):
            r.qstring(); r.i32(); _skip_decorations(r, v)
        for _ in range(r.i32()):
            r.qstring(); r.i32(); _skip_decorations(r, v)
    if v > V_NO_NATIVE_INFO:
        r.u32(); r.u32(); r.u32(); r.u32()
        for _ in range(r.i32()):
            _skip_builtin(r, v)
        for _ in range(r.i32()):
            _skip_builtin(r, v)


def _key(r):
    return (r.i32(), r.i32(), r.i32(), r.i32())


def _w_key(k):
    return struct.pack('>iiii', *k)


class Shader:
    """A deserialized QShader: description kept as raw bytes."""

    def __init__(self, blob):
        if blob is None or len(blob) < 4:
            raise FormatError('empty shader')
        raw = zlib.decompress(blob[4:])
        if struct.unpack('>I', blob[:4])[0] != len(raw):
            raise FormatError('bad length')
        r = _R(raw)
        self.version = r.i32()
        if self.version != 9 and self.version != 8 and self.version != 7:
            raise FormatError('qsb version %d' % self.version)
        self.stage = r.i32()
        start = r.p
        _skip_description(r, self.version)
        self.desc = raw[start:r.p]
        self.codes = []
        for _ in range(r.i32()):
            k = _key(r)
            self.codes.append((k, r.bytes_(), r.bytes_()))
        self.bindings = []
        for _ in range(r.i32()):
            k = _key(r)
            m = [(r.i32(), r.i32(), r.i32()) for _ in range(r.i32())]
            self.bindings.append((k, m))
        self.combined = []
        for _ in range(r.i32()):
            k = _key(r)
            m = [(r.bytes_(), r.i32(), r.i32()) for _ in range(r.i32())]
            self.combined.append((k, m))
        self.native = []
        if self.version > V_NO_NATIVE_INFO:
            for _ in range(r.i32()):
                k = _key(r)
                fl = r.i32()
                m = [(r.i32(), r.i32()) for _ in range(r.i32())]
                self.native.append((k, fl, m))
        if r.p != len(raw):
            raise FormatError('trailing data')
        self._raw = raw

    def raw(self):
        out = [struct.pack('>ii', self.version, self.stage), self.desc,
               struct.pack('>i', len(self.codes))]
        for k, code, entry in self.codes:
            out += [_w_key(k), _w_bytes(code), _w_bytes(entry)]
        out.append(struct.pack('>i', len(self.bindings)))
        for k, m in self.bindings:
            out += [_w_key(k), struct.pack('>i', len(m))]
            out += [struct.pack('>iii', *t) for t in m]
        out.append(struct.pack('>i', len(self.combined)))
        for k, m in self.combined:
            out += [_w_key(k), struct.pack('>i', len(m))]
            out += [_w_bytes(n) + struct.pack('>ii', a, b) for n, a, b in m]
        if self.version > V_NO_NATIVE_INFO:
            out.append(struct.pack('>i', len(self.native)))
            for k, fl, m in self.native:
                out += [_w_key(k), struct.pack('>ii', fl, len(m))]
                out += [struct.pack('>ii', *t) for t in m]
        return b''.join(out)

    def blob(self):
        raw = self.raw()
        return struct.pack('>I', len(raw)) + zlib.compress(raw)

    def hlsl(self):
        """(source, entry point) of the shader-model-5.0 standard variant."""
        for k, code, entry in self.codes:
            if k == (HLSL, 50, 0, 0):
                return code, entry
        return None, None

    def has_dxbc(self):
        return any(k == (DXBC, 50, 0, 0) for k, _c, _e in self.codes)

    def add_dxbc(self, code, entry):
        """Add DXBC with the same resource maps as the HLSL it came from."""
        if self.has_dxbc():
            return False
        src = (HLSL, 50, 0, 0)
        dst = (DXBC, 50, 0, 0)
        self.codes.append((dst, code, entry))
        for lst in (self.bindings, self.combined):
            for item in list(lst):
                if item[0] == src:
                    lst.append((dst,) + tuple(item[1:]))
        for item in list(self.native):
            if item[0] == src:
                self.native.append((dst,) + tuple(item[1:]))
        return True

    def target(self):
        return STAGE_TARGET.get(self.stage)


def side_key(source, entry, target):
    h = hashlib.sha1(source)
    h.update(b'\0' + (entry or b'') + b'\0' + target)
    return h.hexdigest().encode()


# -- qsbc collection ----------------------------------------------------------

def read_collection(path):
    """[(key, desc_bytes, featureset_raw, vert_blob, frag_blob)], qt_version."""
    with open(path, 'rb') as fh:
        data = fh.read()
    if len(data) < HEADER:
        raise FormatError('short file')
    start, ver, qtver, magic = struct.unpack('>qBIQ', data[-HEADER:])
    if magic != MAGIC or ver != QSBC_VERSION or not 0 <= start < len(data):
        raise FormatError('not a qsbc file')
    r = _R(data, start)
    index = []
    for _ in range(r.size()):
        index.append((r.bytes_(), r.i64()))
    entries = []
    for key, off in index:
        e = _R(data, off)
        desc = e.bytes_()
        fs0 = e.p
        for _ in range(e.size()):
            e.bytes_(); e.u8()
        fs = data[fs0:e.p]
        vert = e.bytes_()
        frag = e.bytes_()
        entries.append((key, desc, fs, vert, frag))
    return entries, qtver


def write_collection(entries, qtver):
    buf = io.BytesIO()
    index = []
    for key, desc, fs, vert, frag in entries:
        index.append((key, buf.tell()))
        buf.write(_w_bytes(desc) + fs + _w_bytes(vert) + _w_bytes(frag))
    start = buf.tell()
    buf.write(struct.pack('>I', len(index)))
    for key, off in index:
        buf.write(_w_bytes(key) + struct.pack('>q', off))
    buf.write(struct.pack('>qBIQ', start, QSBC_VERSION, qtver, MAGIC))
    return buf.getvalue()


# -- side file of compiled bytecode -------------------------------------------

def read_side(path):
    out = {}
    try:
        with open(path, 'rb') as fh:
            data = fh.read()
    except OSError:
        return out
    if not data.startswith(SIDE_MAGIC):
        return out
    r = _R(data, len(SIDE_MAGIC))
    try:
        while r.p < len(data):
            k = r.bytes_()
            v = r.bytes_()
            out[k] = v
    except FormatError:
        pass
    return out


def write_side(path, table):
    parts = [SIDE_MAGIC]
    for k in sorted(table):
        parts.append(_w_bytes(k) + _w_bytes(table[k]))
    tmp = path + '.tmp'
    with open(tmp, 'wb') as fh:
        fh.write(b''.join(parts))
    os.replace(tmp, path)


# -- D3DCompile -----------------------------------------------------------------

_d3dc = None


def _compiler():
    global _d3dc
    if _d3dc is None:
        import ctypes
        lib = ctypes.WinDLL('d3dcompiler_47.dll')
        fn = lib.D3DCompile
        fn.restype = ctypes.c_long
        fn.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_void_p,
                       ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint,
                       ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p),
                       ctypes.POINTER(ctypes.c_void_p)]
        _d3dc = fn
    return _d3dc


def compile_hlsl(source, entry, target):
    """DXBC for one HLSL source (same call and flags as QRhiD3D11), or None."""
    import ctypes
    fn = _compiler()
    code = ctypes.c_void_p()
    err = ctypes.c_void_p()
    src = ctypes.create_string_buffer(source, len(source))
    hr = fn(src, len(source), None, None, None, entry or b'main', target, 0, 0,
            ctypes.byref(code), ctypes.byref(err))

    def blob(p):
        # ID3DBlob: vtbl[3] GetBufferPointer, vtbl[4] GetBufferSize, vtbl[2] Release
        vt = ctypes.cast(ctypes.cast(p, ctypes.POINTER(ctypes.c_void_p))[0],
                         ctypes.POINTER(ctypes.c_void_p))
        gp = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p)(vt[3])
        gs = ctypes.WINFUNCTYPE(ctypes.c_size_t, ctypes.c_void_p)(vt[4])
        rel = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vt[2])
        data = ctypes.string_at(gp(p), gs(p))
        rel(p)
        return data

    if err.value:
        blob(err.value)
    if hr < 0 or not code.value:
        return None
    return blob(code.value)


# -- the two jobs ---------------------------------------------------------------

def cache_dir():
    """Writable cache root: DENNCAD_SHADER_CACHE_DIR, else Qt CacheLocation.

    The env override is for tests and probes. Production leaves it unset so
    the user cache is %LOCALAPPDATA%\\DennTech\\DennCad\\cache. Callers that
    construct a QQuickWindow must also route Qt's pipeline cache through
    this same directory (see pipeline_cache_files); the override alone does
    not change Qt's default CacheLocation.
    """
    isolate_qt_caches()
    override = os.environ.get('DENNCAD_SHADER_CACHE_DIR', '').strip()
    if override:
        return override
    from PySide6.QtCore import QStandardPaths
    return QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation) or ''



def _real_user_localappdata():
    """The owner's Local AppData, even after isolate_qt_caches redirected it."""
    saved = os.environ.get('DENNCAD_OWNER_LOCALAPPDATA', '').strip()
    if saved:
        return saved
    up = os.environ.get('DENNCAD_OWNER_USERPROFILE', '').strip()
    if up:
        return os.path.join(up, 'AppData', 'Local')
    override = os.environ.get('DENNCAD_SHADER_CACHE_DIR', '').strip()
    up = os.environ.get('USERPROFILE', '').strip()
    if up and (not override or not os.path.normcase(os.path.abspath(up)).startswith(
            os.path.normcase(os.path.abspath(override)))):
        return os.path.join(up, 'AppData', 'Local')
    return ''


def isolate_qt_caches():
    """Stop Qt writing the owner's CacheLocation when tests/probes set
    DENNCAD_SHADER_CACHE_DIR.

    Quick 3D's C++ shader cache writes to QStandardPaths CacheLocation,
    which is under LOCALAPPDATA, regardless of DENNCAD_SHADER_CACHE_DIR
    or the QT_* variables. This also redirects LOCALAPPDATA, APPDATA,
    TEMP and TMP into the override directory. Production leaves the
    override unset, so the user's own cache is unchanged. Call before
    QApplication (and again later is safe).
    """
    override = os.environ.get('DENNCAD_SHADER_CACHE_DIR', '').strip()
    if not override:
        return False
    if not os.environ.get('DENNCAD_OWNER_USERPROFILE', '').strip():
        os.environ['DENNCAD_OWNER_USERPROFILE'] = os.environ.get(
            'USERPROFILE', '') or os.environ.get('HOME', '')
    if not os.environ.get('DENNCAD_OWNER_LOCALAPPDATA', '').strip():
        os.environ['DENNCAD_OWNER_LOCALAPPDATA'] = (
            os.environ.get('LOCALAPPDATA', '') or _real_user_localappdata())
    if not os.environ.get('DENNCAD_OWNER_APPDATA', '').strip():
        os.environ['DENNCAD_OWNER_APPDATA'] = os.environ.get('APPDATA', '')
    if not os.environ.get('DENNCAD_OWNER_TEMP', '').strip():
        os.environ['DENNCAD_OWNER_TEMP'] = (
            os.environ.get('TEMP') or os.environ.get('TMP') or '')
    # Qt on Windows builds CacheLocation from USERPROFILE\\AppData\\Local
    # (Known Folders / home layout), not from the LOCALAPPDATA variable
    # alone. Give the override a fake profile so CacheLocation lands in
    # the temp dir.
    local = os.path.join(override, 'AppData', 'Local')
    roaming = os.path.join(override, 'AppData', 'Roaming')
    tmp = os.path.join(local, 'Temp')
    for d in (local, roaming, tmp):
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass
    os.environ['USERPROFILE'] = override
    os.environ['HOME'] = override
    drive, path = os.path.splitdrive(os.path.abspath(override))
    if drive:
        os.environ['HOMEDRIVE'] = drive
        os.environ['HOMEPATH'] = path or '\\'
    os.environ['LOCALAPPDATA'] = local
    os.environ['APPDATA'] = roaming
    os.environ['TEMP'] = tmp
    os.environ['TMP'] = tmp
    os.environ['QT_DISABLE_SHADER_DISK_CACHE'] = '1'
    # Do not set QSG_RHI_DISABLE_DISK_CACHE: that also blocks the explicit
    # setPipelineCacheLoadFile seeds. Automatic CacheLocation writes are
    # already off via setAutomaticPipelineCache(False).
    os.environ['QT_QUICK3D_NO_SHADER_CACHE_LOAD'] = '1'
    qml = os.path.join(override, 'qmlcache')
    try:
        os.makedirs(qml, exist_ok=True)
    except OSError:
        qml = override
    os.environ['QML_DISK_CACHE_PATH'] = qml
    return True


def cache_location_leaks_to_owner():
    """True if Qt CacheLocation is under the owner's DennCad folder.

    Isolated runs often put their temp tree in the user's %TEMP%, which
    on Windows is already under Local AppData (Local\\Temp\\...). That
    is not a leak: the folder we must never write is DennTech\\DennCad.
    """
    try:
        from PySide6.QtCore import QStandardPaths
        loc = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.CacheLocation) or ''
    except Exception:
        return False
    if not loc:
        return False
    owner = _real_user_localappdata()
    if not owner:
        return False
    owner_denncad = os.path.join(owner, 'DennTech', 'DennCad')
    loc_n = os.path.normcase(os.path.abspath(loc))
    owner_n = os.path.normcase(os.path.abspath(owner_denncad))
    return loc_n == owner_n or loc_n.startswith(owner_n + os.sep)


def assert_cache_location_isolated():
    """Abort when a probe would still write the owner's Qt cache.

    Only applies when DENNCAD_SHADER_CACHE_DIR is set. Call after
    QApplication exists (so QStandardPaths is valid) and before any
    window is shown.
    """
    if not os.environ.get('DENNCAD_SHADER_CACHE_DIR', '').strip():
        return
    if cache_location_leaks_to_owner():
        try:
            from PySide6.QtCore import QStandardPaths
            loc = QStandardPaths.writableLocation(
                QStandardPaths.StandardLocation.CacheLocation) or ''
        except Exception:
            loc = '?'
        raise RuntimeError(
            'QStandardPaths CacheLocation is under the owner path (%s). '
            'Redirect LOCALAPPDATA, APPDATA, TEMP and TMP and call '
            'isolate_qt_caches() before QApplication.' % loc)


# Apply on import if a probe/test already set the override, so a late
# QApplication still does not write the owner's cache.
if os.environ.get('DENNCAD_SHADER_CACHE_DIR', '').strip():
    isolate_qt_caches()


def cache_paths():
    from PySide6.QtCore import QSysInfo
    base = cache_dir()
    if not base:
        return None, None
    sub = 'q3dshadercache-' + QSysInfo.buildAbi()
    d = os.path.join(base, sub)
    return os.path.join(d, 'q3dshadercache.qsbc'), os.path.join(d, 'denncad-dxbc.bin')


SEED_QSBC = 'q3dshadercache.qsbc'
SEED_SIDE = 'denncad-dxbc.bin'
SEED_PIPE = {
    'd3d11': 'qtpipelinecache-d3d11.bin',
    'vulkan': 'qtpipelinecache-vulkan.bin',
    'd3d12': 'qtpipelinecache-d3d12.bin',
    'opengl': 'qtpipelinecache-opengl.bin',
}


def seed_paths():
    """Read-only DXBC/qsbc seed shipped next to the app, or (None, None)."""
    d = os.path.dirname(os.path.abspath(__file__))
    q = os.path.join(d, SEED_QSBC)
    s = os.path.join(d, SEED_SIDE)
    return (q if os.path.isfile(q) else None,
            s if os.path.isfile(s) else None)


def _app_dir():
    return os.path.dirname(os.path.abspath(__file__))


def pipeline_seed_path(api):
    """Read-only per-API pipeline-cache seed next to the app, or None."""
    name = SEED_PIPE.get(api)
    if not name:
        return None
    p = os.path.join(_app_dir(), name)
    return p if os.path.isfile(p) else None


def pipeline_user_path(api):
    """Writable per-API pipeline-cache file under cache_dir(), or None."""
    from PySide6.QtCore import QSysInfo
    base = cache_dir()
    name = SEED_PIPE.get(api)
    if not base or not name:
        return None
    d = os.path.join(base, 'qtpipelinecache-' + QSysInfo.buildAbi())
    return os.path.join(d, name)


def install_pipeline_seed(api, dest=None):
    """Copy the shipped pipeline-cache seed into the writable cache if missing.

    Never overwrites a cache the user (or a later session) already wrote.
    Returns 1 if a file was copied, else 0.
    """
    src = pipeline_seed_path(api)
    if dest is None:
        dest = pipeline_user_path(api)
    if not src or not dest or os.path.exists(dest):
        return 0
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(src, dest)
        return 1
    except OSError:
        LOG.exception('could not install the Quick 3D pipeline-cache seed')
        return 0


def pipeline_cache_files(api):
    """(load_file or None, save_file or None) for QQuickGraphicsConfiguration.

    Load the user cache if it exists (after a seed install or a previous
    session); otherwise the read-only shipped seed. Always save to the
    writable user path so Qt does not write its default CacheLocation file.
    """
    save = pipeline_user_path(api)
    if save:
        try:
            os.makedirs(os.path.dirname(save), exist_ok=True)
        except OSError:
            save = None
    load = save if (save and os.path.isfile(save)) else pipeline_seed_path(api)
    return load, save


def install_seed(qsbc=None, side=None):
    """Copy the shipped seed into the writable cache if a file is missing.

    Never overwrites a cache the user (or a later session) already wrote.
    Returns the number of files copied.
    """
    src_q, src_s = seed_paths()
    if qsbc is None or side is None:
        dest_q, dest_s = cache_paths()
        if qsbc is None:
            qsbc = dest_q
        if side is None:
            side = dest_s
    if not qsbc:
        return 0
    try:
        os.makedirs(os.path.dirname(qsbc), exist_ok=True)
    except OSError:
        return 0
    n = 0
    try:
        if src_q and not os.path.exists(qsbc):
            shutil.copyfile(src_q, qsbc)
            n += 1
        if src_s and side and not os.path.exists(side):
            shutil.copyfile(src_s, side)
            n += 1
    except OSError:
        LOG.exception('could not install the Quick 3D shader seed')
    return n


def _lock(qsbc):
    from PySide6.QtCore import QLockFile
    lk = QLockFile(qsbc + '.lck')
    lk.setStaleLockTime(30000)
    return lk


def merge_into_cache(qsbc, side):
    """Add known bytecode to the cache file. Returns shaders added."""
    table = read_side(side)
    if not table or not os.path.exists(qsbc):
        return 0
    lk = _lock(qsbc)
    if not lk.tryLock(2000):
        return 0
    try:
        entries, qtver = read_collection(qsbc)
        added = 0
        out = []
        for key, desc, fs, vert, frag in entries:
            blobs = []
            for b in (vert, frag):
                try:
                    sh = Shader(b)
                except (FormatError, zlib.error):
                    blobs.append(b)
                    continue
                src, entry = sh.hlsl()
                tgt = sh.target()
                code = table.get(side_key(src, entry, tgt)) if src and tgt else None
                if code and sh.add_dxbc(code, entry):
                    added += 1
                    blobs.append(sh.blob())
                else:
                    blobs.append(b)
            out.append((key, desc, fs, blobs[0], blobs[1]))
        if not added:
            return 0
        data = write_collection(out, qtver)
        # Parse it back before replacing anything.
        check, _v = read_collection_bytes(data)
        if len(check) != len(entries):
            raise FormatError('rebuilt cache does not parse')
        for c in check:
            Shader(c[3]); Shader(c[4])
        tmp = qsbc + '.denncad.tmp'
        with open(tmp, 'wb') as fh:
            fh.write(data)
        os.replace(tmp, qsbc)
        return added
    finally:
        lk.unlock()


def read_collection_bytes(data):
    import tempfile
    fd, p = tempfile.mkstemp(suffix='.qsbc')
    try:
        with os.fdopen(fd, 'wb') as fh:
            fh.write(data)
        return read_collection(p)
    finally:
        try:
            os.remove(p)
        except OSError:
            pass


def compile_missing(qsbc, side, stop=None, limit=None, pause=0.0):
    """Compile the cache's HLSL that has no bytecode yet. Returns count."""
    if not os.path.exists(qsbc):
        return 0
    lk = _lock(qsbc)
    if not lk.tryLock(2000):
        return 0
    try:
        entries, _qt = read_collection(qsbc)
    finally:
        lk.unlock()
    table = read_side(side)
    todo = []
    for _key, _d, _fs, vert, frag in entries:
        for b in (vert, frag):
            try:
                sh = Shader(b)
            except (FormatError, zlib.error):
                continue
            if sh.has_dxbc():
                continue
            src, entry = sh.hlsl()
            tgt = sh.target()
            if not src or not tgt:
                continue
            k = side_key(src, entry, tgt)
            if k not in table:
                todo.append((k, src, entry, tgt))
    done = 0
    seen = set()
    for k, src, entry, tgt in todo:
        if stop is not None and stop.is_set():
            break
        if k in seen:
            continue
        seen.add(k)
        if pause and stop is not None and stop.wait(pause):
            break
        code = compile_hlsl(src, entry, tgt)
        if code:
            table[k] = code
            done += 1
            if limit and done >= limit:
                break
    if done:
        write_side(side, table)
    return done


_thread = None
_stop = threading.Event()
# Once the app is closing, do not start another worker: destroying a
# QQuickView writes the material cache and would otherwise restart the
# thread after we had already joined it, then Qt teardown AVs.
_shutdown = False
_quit_hooked = False


def _ensure_quit_hook():
    """Join the worker from aboutToQuit, before Qt tears itself down."""
    global _quit_hooked
    if _quit_hooked:
        return
    try:
        from PySide6.QtCore import QCoreApplication
        app = QCoreApplication.instance()
        if app is None:
            return
        app.aboutToQuit.connect(
            lambda: stop_background_compile(join=True, timeout=3.0, shutdown=True))
        _quit_hooked = True
    except Exception:
        pass


def allow_background_compile():
    """Re-enable the worker after a test called stop(..., shutdown=True)."""
    global _shutdown
    _shutdown = False


def _low_priority():
    try:
        import ctypes
        k = ctypes.windll.kernel32
        k.SetThreadPriority(k.GetCurrentThread(), -2)       # THREAD_PRIORITY_LOWEST
    except Exception:
        pass


def start_background_compile(delay_s=0.0, qsbc=None, side=None):
    """Compile cached HLSL off the UI thread and flush DXBC into the
    cache file as soon as that finishes, not only when the view is destroyed.
    """
    global _thread
    if os.name != 'nt':
        return
    if _shutdown:
        return
    if os.environ.get('DENNCAD_NO_DXBC', '').strip() not in ('', '0'):
        return
    if _thread is not None and _thread.is_alive():
        return
    if qsbc is None or side is None:
        qsbc, side = cache_paths()
    if not qsbc:
        return
    _stop.clear()

    def work():
        _low_priority()
        if delay_s and _stop.wait(delay_s):
            return
        try:
            # Seed (or a previous session) may already have the file. If not,
            # wait until Quick 3D writes it (on view destroy) so this session
            # can still compile and flush, rather than only the next launch.
            deadline = time.monotonic() + 180.0
            while not os.path.exists(qsbc):
                if _stop.wait(0.25) or time.monotonic() > deadline:
                    return
            n = compile_missing(qsbc, side, stop=_stop, pause=0.15)
            if n:
                LOG.info('compiled %d Quick 3D shaders to D3D11 bytecode', n)
            if os.path.exists(side):
                m = merge_into_cache(qsbc, side)
                if m:
                    LOG.info('flushed D3D11 bytecode into %d cached Quick 3D shaders', m)
        except Exception:
            LOG.exception('D3D11 shader bytecode compile failed')

    _thread = threading.Thread(target=work, name='dxbc-compile', daemon=True)
    try:
        _thread.start()
        _ensure_quit_hook()
    except RuntimeError:
        _thread = None


def stop_background_compile(join=True, timeout=3.0, shutdown=False):
    """Stop the dxbc-compile worker and wait so interpreter exit is clean.

    ``shutdown=True`` also refuses later start_background_compile calls, so
    a real close (window X / File>Exit) cannot restart the worker while Qt
    is tearing down. Tests that need the worker again call
    allow_background_compile().
    """
    global _thread, _shutdown
    if shutdown:
        _shutdown = True
    _stop.set()
    t = _thread
    if join and t is not None and t.is_alive():
        try:
            t.join(timeout)
        except Exception:
            pass
    if t is not None and not t.is_alive():
        _thread = None


def _atexit_stop_compile():
    stop_background_compile(join=True, timeout=3.0, shutdown=True)


try:
    import atexit
    atexit.register(_atexit_stop_compile)
except Exception:
    pass
