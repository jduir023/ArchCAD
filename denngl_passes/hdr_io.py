"""Radiance .hdr (RGBE) reader, numpy only (CP).  Used for the CC0 Poly Haven HDRIs.

Supports the new-style RLE scanlines Poly Haven ships and flat RGBE.  Returns
float32 (H, W, 3), row 0 = top of the image.  No network, no third-party deps.
"""
from __future__ import annotations

import numpy as np


def read_hdr(path: str) -> np.ndarray:
    with open(path, 'rb') as fh:
        data = fh.read()
    pos = 0
    header = []
    while True:
        end = data.index(b'\n', pos)
        line = data[pos:end].decode('ascii', 'replace')
        pos = end + 1
        if line == '':
            break
        header.append(line)
    if not header or not header[0].startswith('#?'):
        raise ValueError(f'not a Radiance HDR: {path}')
    if not any(h.startswith('FORMAT=32-bit_rle_rgbe') for h in header):
        raise ValueError('only 32-bit_rle_rgbe is supported')
    end = data.index(b'\n', pos)
    res = data[pos:end].decode('ascii').split()
    pos = end + 1
    if res[0] != '-Y' or res[2] != '+X':
        raise ValueError(f'unsupported orientation {res}')
    h, w = int(res[1]), int(res[3])
    buf = np.frombuffer(data, np.uint8, offset=pos)
    out = np.empty((h, w, 4), np.uint8)
    p = 0
    for y in range(h):
        if w < 8 or w > 0x7fff or buf[p] != 2 or buf[p + 1] != 2 or buf[p + 2] & 0x80:
            out[y] = buf[p:p + w * 4].reshape(w, 4)        # flat scanline
            p += w * 4
            continue
        if (int(buf[p + 2]) << 8 | int(buf[p + 3])) != w:
            raise ValueError('bad scanline width')
        p += 4
        for c in range(4):
            x = 0
            row = out[y, :, c]
            while x < w:
                n = int(buf[p])
                p += 1
                if n > 128:
                    n -= 128
                    row[x:x + n] = buf[p]
                    p += 1
                else:
                    row[x:x + n] = buf[p:p + n]
                    p += n
                x += n
    e = out[..., 3].astype(np.int32)
    scale = np.where(e > 0, np.ldexp(1.0, e - 136), 0.0).astype(np.float32)
    return out[..., :3].astype(np.float32) * scale[..., None]
