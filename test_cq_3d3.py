"""cq-3d3: Direct3D 11 bytecode cache, graphics API choice, Vulkan fallback hook."""
import os
import struct
import zlib

import pytest

import d3d_shader_cache as D


def _desc_v9():
    # in/out vars, uniform, push, storage, combined, storage images: none
    b = struct.pack('>iiiiiii', 0, 0, 0, 0, 0, 0, 0)
    b += struct.pack('>III', 0, 0, 0)            # local size
    b += struct.pack('>ii', 0, 0)                # separate images / samplers
    b += struct.pack('>IIII', 0, 0, 0, 0)        # tessellation
    b += struct.pack('>ii', 0, 0)                # builtins in / out
    return b


def _bytes(x):
    return struct.pack('>I', len(x)) + x


def _shader_blob(stage=4, hlsl=b'float4 main() : SV_Target { return 1; }'):
    raw = struct.pack('>ii', 9, stage) + _desc_v9()
    codes = [((0, 100, 0, 0), b'\x03\x02\x23\x07'), ((2, 50, 0, 0), hlsl)]
    raw += struct.pack('>i', len(codes))
    for k, c in codes:
        raw += struct.pack('>iiii', *k) + _bytes(c) + _bytes(b'main')
    raw += struct.pack('>i', 1) + struct.pack('>iiii', 2, 50, 0, 0) + struct.pack('>i', 1) + struct.pack('>iii', 1, 0, -1)
    raw += struct.pack('>i', 0)                  # combined image maps
    raw += struct.pack('>i', 0)                  # native shader info
    return struct.pack('>I', len(raw)) + zlib.compress(raw), raw


def test_shader_round_trip_is_exact():
    blob, raw = _shader_blob()
    sh = D.Shader(blob)
    assert sh.raw() == raw
    assert sh.target() == b'ps_5_0'
    src, entry = sh.hlsl()
    assert entry == b'main' and src.startswith(b'float4')
    assert not sh.has_dxbc()


def test_add_dxbc_copies_binding_map():
    blob, _raw = _shader_blob()
    sh = D.Shader(blob)
    assert sh.add_dxbc(b'DXBCfake', b'main')
    assert not sh.add_dxbc(b'DXBCfake', b'main')       # only once
    again = D.Shader(sh.blob())
    assert again.has_dxbc()
    keys = [k for k, _m in again.bindings]
    assert (3, 50, 0, 0) in keys and (2, 50, 0, 0) in keys


def test_collection_round_trip_and_merge(tmp_path):
    v, _ = _shader_blob(stage=0, hlsl=b'float4 main() : SV_Position { return 0; }')
    f, _ = _shader_blob()
    fs = struct.pack('>I', 1) + _bytes(b'hasLighting') + b'\x01'
    data = D.write_collection([(b'abc', b'mat key', fs, v, f)], 0x060b00)
    q = tmp_path / 'q3dshadercache.qsbc'
    q.write_bytes(data)
    ents, qtv = D.read_collection(str(q))
    assert qtv == 0x060b00 and len(ents) == 1
    assert D.write_collection(ents, qtv) == data
    side = tmp_path / 'denncad-dxbc.bin'
    sf = D.Shader(f)
    src, entry = sf.hlsl()
    D.write_side(str(side), {D.side_key(src, entry, b'ps_5_0'): b'DXBCps'})
    assert D.read_side(str(side))
    assert D.merge_into_cache(str(q), str(side)) == 1
    ents2, _ = D.read_collection(str(q))
    assert D.Shader(ents2[0][4]).has_dxbc()
    assert not D.Shader(ents2[0][3]).has_dxbc()
    assert D.merge_into_cache(str(q), str(side)) == 0       # nothing new


def test_bad_cache_file_is_left_alone(tmp_path):
    q = tmp_path / 'q3dshadercache.qsbc'
    q.write_bytes(b'not a cache file at all, just bytes' * 3)
    side = tmp_path / 'denncad-dxbc.bin'
    D.write_side(str(side), {b'k': b'v'})
    with pytest.raises(D.FormatError):
        D.merge_into_cache(str(q), str(side))
    assert q.read_bytes().startswith(b'not a cache')


@pytest.mark.skipif(os.name != 'nt', reason='D3DCompile is Windows only')
def test_compile_hlsl_makes_dxbc():
    code = D.compile_hlsl(b'float4 main() : SV_Target { return float4(1,0,0,1); }', b'main', b'ps_5_0')
    assert code and code[:4] == b'DXBC'
    assert D.compile_hlsl(b'this is not hlsl', b'main', b'ps_5_0') is None


def test_no_vulkan_hook(monkeypatch):
    import viewer3d_quick as vq
    monkeypatch.setenv('DENNCAD_3D_NO_VULKAN', '1')
    assert vq._vulkan_ok() is False


def _choose(monkeypatch, env):
    import viewer3d_quick as vq
    from PySide6.QtQuick import QQuickWindow
    got = []
    monkeypatch.setattr(QQuickWindow, 'setGraphicsApi', staticmethod(lambda a: got.append(a)))
    monkeypatch.setattr(vq, '_API_SET', False)
    monkeypatch.setattr(vq, '_shader_bytecode', lambda d3d11: got.append(('dxbc', d3d11)))
    for k in ('QSG_RHI_BACKEND', 'QT_WIDGETS_RHI_BACKEND', 'DENNCAD_3D_API', 'DENNCAD_3D_NO_VULKAN'):
        monkeypatch.delenv(k, raising=False)
    for k, val in env.items():
        monkeypatch.setenv(k, val)
    vq._choose_graphics_api()
    return vq.CHOSEN_API, got


def test_api_map_has_d3d11(monkeypatch):
    from PySide6.QtQuick import QSGRendererInterface
    G = QSGRendererInterface.GraphicsApi
    chosen, got = _choose(monkeypatch, {'DENNCAD_3D_API': 'd3d11'})
    assert chosen == 'd3d11' and G.Direct3D11 in got and ('dxbc', True) in got
    chosen, got = _choose(monkeypatch, {'DENNCAD_3D_API': 'opengl'})
    assert chosen == 'opengl' and G.OpenGL in got and ('dxbc', False) in got


def test_auto_falls_back_to_d3d11_without_vulkan(monkeypatch):
    from PySide6.QtQuick import QSGRendererInterface
    chosen, got = _choose(monkeypatch, {'DENNCAD_3D_NO_VULKAN': '1'})
    assert chosen == 'd3d11' and QSGRendererInterface.GraphicsApi.Direct3D11 in got


def test_user_backend_wins(monkeypatch):
    chosen, got = _choose(monkeypatch, {'QSG_RHI_BACKEND': 'opengl', 'DENNCAD_3D_API': 'd3d11'})
    assert chosen == 'user' and all(isinstance(g, tuple) for g in got)
