"""Texture loading for PBR sets (CP).  Open: move the GPU cache into gpu.py's
texture cache once it exists; the decode + mip + aniso policy stays here.

Images decode with PySide6's QImage (LGPL, already shipped); Pillow is only a
fallback for headless dev boxes.  No network access.
"""
from __future__ import annotations

import os

import numpy as np


def load_rgba8(path: str, max_size: int | None = None) -> np.ndarray:
    """Decode an image file to uint8 (H, W, 4), row 0 = bottom (GL convention)."""
    try:
        from PySide6.QtGui import QImage
        from PySide6.QtCore import Qt
        img = QImage(path)
        if img.isNull():
            raise OSError(f'QImage could not read {path}')
        if max_size and max(img.width(), img.height()) > max_size:
            img = img.scaled(max_size, max_size, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        img = img.convertToFormat(QImage.Format.Format_RGBA8888)
        w, h = img.width(), img.height()
        arr = np.frombuffer(img.constBits(), np.uint8, count=img.sizeInBytes())
        arr = arr.reshape(h, img.bytesPerLine())[:, :w * 4].reshape(h, w, 4).copy()
    except ImportError:
        from PIL import Image  # dev-box fallback only
        im = Image.open(path).convert('RGBA')
        if max_size and max(im.size) > max_size:
            im = im.resize((max_size, max_size))
        arr = np.asarray(im, np.uint8).copy()
    return arr[::-1].copy()


class TextureCache:
    """moderngl textures keyed by (path, max_size); mipmapped + anisotropic, repeat wrap."""

    def __init__(self, ctx, aniso: float = 16.0):
        self.ctx = ctx
        self.aniso = aniso
        self._tex = {}

    def get(self, path: str, max_size: int | None = None, srgb: bool = False):
        key = (os.path.normcase(os.path.abspath(path)), max_size)
        t = self._tex.get(key)
        if t is None:
            import moderngl
            a = load_rgba8(path, max_size)
            t = self.ctx.texture((a.shape[1], a.shape[0]), 4, a.tobytes())
            t.build_mipmaps()
            t.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
            t.anisotropy = self.aniso
            self._tex[key] = t
        return t

    def release(self):
        for t in self._tex.values():
            t.release()
        self._tex.clear()
