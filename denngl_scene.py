"""DennGL scene upload (CQ-14 Phase 1): scene3d.Scene -> GPU buffers.

Meshes are batched per material (one VBO + IBO per material key), so a
house is tens of draw calls, not hundreds. Picking never reads these
buffers (it is scene3d.cpu_pick on the CPU), so batching is free.

Vertex layout is scene3d's STRIDE_F = 14 floats, Quick Y-up frame:
pos3 normal3 uv2 tangent3 binormal3. Everything here needs a current
moderngl context; nothing touches QSettings, the registry or a cache dir.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

STRIDE_F = 14
VERTEX_FORMAT = '3f 3f 2f 3f 3f'
VERTEX_ATTRS = ('in_pos', 'in_nrm', 'in_uv', 'in_tan', 'in_bin')


def hex_rgb(h, default=(0.5, 0.5, 0.5)):
    """'#rrggbb' -> linear-ish 0..1 sRGB floats (shader linearises)."""
    s = str(h or '').strip().lstrip('#')
    if len(s) >= 6:
        try:
            return tuple(int(s[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
        except ValueError:
            pass
    return default


@dataclass
class Batch:
    key: str
    spec: object                 # scene3d.MaterialSpec
    vbo: object
    ibo: object
    n_index: int
    tris: int
    blend: bool
    albedo: str | None = None
    vaos: dict = field(default_factory=dict)   # program id -> VAO


def group_meshes(scene):
    """Material key -> (verts float32 (n,14), index uint32) with rebased indices.

    Pure numpy (no GL); tested headless. pick_only meshes are skipped.
    """
    acc: dict = {}
    for m in scene.meshes:
        if getattr(m, 'pick_only', False) or len(m.index) == 0:
            continue
        acc.setdefault(m.material, []).append(m)
    out = {}
    for key, ms in acc.items():
        verts = []
        idx = []
        base = 0
        for m in ms:
            v = np.asarray(m.verts, np.float32).reshape(-1, STRIDE_F)
            verts.append(v)
            idx.append(np.asarray(m.index, np.uint32) + np.uint32(base))
            base += len(v)
        out[key] = (np.ascontiguousarray(np.concatenate(verts)),
                    np.ascontiguousarray(np.concatenate(idx)))
    return out


def ground_quad(scene):
    """The ground plane as (verts (4,14), index) in the Quick frame, or None.

    Same placement as viewer3d_quick.SceneBridge: y = z - 0.05, centred on the
    scene, size max(4000, 40 * radius); uv in tiles.
    """
    g = getattr(scene, 'ground', None)
    if not g:
        return None
    from scene3d import to_quick
    c = to_quick(scene.center)
    y = float(g['z']) - 0.05
    size = max(4000.0, float(scene.radius) * 40.0)
    tile = float(g.get('tile') or 120.0)
    hs = size / 2.0
    rows = []
    for dx, dz in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        x, z = c[0] + dx * hs, c[2] + dz * hs
        rows.append((x, y, z, 0.0, 1.0, 0.0, x / tile, -z / tile,
                     1.0, 0.0, 0.0, 0.0, 0.0, -1.0))
    v = np.asarray(rows, np.float32)
    i = np.asarray([0, 2, 1, 0, 3, 2], np.uint32)
    return v, i, {'cx': c[0], 'cz': c[2], 'y': y, 'size': size, 'tile': tile,
                  'key': g.get('key')}


class GpuScene:
    """GPU copy of one scene3d.Scene for a moderngl context."""

    def __init__(self, ctx, scene, textures=True):
        self.ctx = ctx
        self.scene = scene
        self.batches: list[Batch] = []
        self.textures: dict = {}
        self.ground = None
        self.uploaded_meshes = 0
        self.tris = 0
        self._textures_on = bool(textures)
        self._upload()

    # -- upload --------------------------------------------------------------
    def _upload(self):
        ctx = self.ctx
        mats = getattr(self.scene, 'materials', {}) or {}
        for key, (v, i) in group_meshes(self.scene).items():
            spec = mats.get(key)
            blend = bool(spec is not None and (getattr(spec, 'blend', False)
                                               or float(getattr(spec, 'opacity', 1.0)) < 0.999))
            b = Batch(key=key, spec=spec, vbo=ctx.buffer(v.tobytes()), ibo=ctx.buffer(i.tobytes()),
                      n_index=int(len(i)), tris=int(len(i) // 3), blend=blend,
                      albedo=getattr(spec, 'albedo', None) if spec is not None else None)
            self.batches.append(b)
            self.tris += b.tris
        # Opaque first, then blended (sorted far-to-near per frame is Phase 2).
        self.batches.sort(key=lambda b: b.blend)
        self.uploaded_meshes = sum(1 for m in self.scene.meshes if not getattr(m, 'pick_only', False))
        gq = ground_quad(self.scene)
        if gq is not None:
            v, i, info = gq
            spec = mats.get(info['key'])
            self.ground = Batch(key='__ground__', spec=spec, vbo=ctx.buffer(v.tobytes()),
                                ibo=ctx.buffer(i.tobytes()), n_index=6, tris=2, blend=True,
                                albedo=getattr(spec, 'albedo', None) if spec is not None else None)
            self.ground_info = info

    def texture(self, name):
        """Albedo texture (RGBA8, mipmapped, repeat) for a procedural name."""
        if not name or not self._textures_on:
            return None
        t = self.textures.get(name)
        if t is None:
            from scene3d import _TEX_SIZE, texture_rgba
            data = texture_rgba(name, 'albedo')
            t = self.ctx.texture((_TEX_SIZE, _TEX_SIZE), 4, data)
            t.repeat_x = t.repeat_y = True
            t.build_mipmaps()
            try:
                import moderngl
                t.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
                t.anisotropy = min(8.0, float(getattr(self.ctx, 'max_anisotropy', 1.0) or 1.0))
            except Exception:
                pass
            self.textures[name] = t
        return t

    def vao(self, batch, prog):
        """VAO of ``batch`` for ``prog``; unused attributes are skipped."""
        key = id(prog)
        va = batch.vaos.get(key)
        if va is None:
            have = set(prog)
            fmt = []
            names = []
            for (f, n, sz) in zip(VERTEX_FORMAT.split(), VERTEX_ATTRS, (12, 12, 8, 12, 12)):
                if n in have:
                    fmt.append(f)
                    names.append(n)
                else:
                    fmt.append(f'{sz}x')
            va = self.ctx.vertex_array(prog, [(batch.vbo, ' '.join(fmt), *names)],
                                       index_buffer=batch.ibo, index_element_size=4)
            batch.vaos[key] = va
        return va

    # -- teardown --------------------------------------------------------------
    def release(self):
        for b in self.batches + ([self.ground] if self.ground else []):
            for va in b.vaos.values():
                try:
                    va.release()
                except Exception:
                    pass
            for o in (b.vbo, b.ibo):
                try:
                    o.release()
                except Exception:
                    pass
        for t in self.textures.values():
            try:
                t.release()
            except Exception:
                pass
        self.batches = []
        self.textures = {}
        self.ground = None
