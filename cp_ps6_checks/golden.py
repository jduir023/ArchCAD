"""Golden-image tool for DennGL (CP; plan section 7 "Look" gate: SSIM >= 0.98).

  python cp_ps6_checks/golden.py capture --out DIR [--tier high] [--size 640x360] [--views all]
  python cp_ps6_checks/golden.py compare GOLDEN.png TEST.png [--threshold 0.98] [--diff OUT.png]
  python cp_ps6_checks/golden.py check  --golden DIR [--tier high] [--threshold 0.98]
  python cp_ps6_checks/golden.py demo   --out DIR

Renders offscreen (moderngl standalone context, no window), writes PNGs with a
built-in zlib PNG codec, and compares with a numpy-only SSIM (Wang et al. 2004:
11x11 Gaussian, sigma 1.5, K1 0.01, K2 0.03, on BT.601 luma, 8-bit range).  No
GPL deps (numpy + stdlib only for SSIM/PNG; moderngl MIT for rendering).

Every render runs inside isolation (cp_ps6_checks/_iso.isolate: USERPROFILE / HOME /
LOCALAPPDATA / APPDATA / TEMP / TMP to scratch, QSettings to INI, PyQt6 blocked) and
asserts the CacheLocation is not the owner's.  No network calls.
Golden images are per machine/GPU (driver rasterisation differs); keep one approved
set per machine.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys
import time
import zlib
from pathlib import Path

import numpy as np

WT = Path(__file__).resolve().parents[1]

# Demo fixture views: name -> (plan eye, plan target, hour, sky[, edges])
# sky: '' (default), 'day', 'dusk', 'night' = the viewer3d sky menu (Frame.sky).
VIEWS = {
    'front_pm': ((-420.0, -620.0, 190.0), (0.0, 0.0, 70.0), 15.5, ''),
    'side_am': ((650.0, -300.0, 140.0), (0.0, 0.0, 60.0), 9.5, ''),
    'grass_low': ((-200.0, -420.0, 40.0), (0.0, 0.0, 40.0), 16.5, ''),
    'dusk_hdri': ((-420.0, -620.0, 190.0), (0.0, 0.0, 70.0), 18.0, 'dusk'),
    'window_glass': ((-150.0, -330.0, 70.0), (-150.0, 0.0, 60.0), 13.0, ''),
    'aerial': ((-900.0, -900.0, 900.0), (0.0, 0.0, 0.0), 12.5, 'day'),
    'front_edges': ((-420.0, -620.0, 190.0), (0.0, 0.0, 70.0), 15.5, '', True),
    'lawn_far': ((60.0, -420.0, 62.0), (900.0, -4200.0, 0.0), 15.0, ''),   # away from the house: blades -> cards
}


# -- PNG (8-bit RGB, non-interlaced) -----------------------------------------
def write_png(path, rgb: np.ndarray):
    rgb = np.ascontiguousarray(rgb, np.uint8)
    h, w, c = rgb.shape
    assert c == 3
    raw = b''.join(b'\x00' + rgb[y].tobytes() for y in range(h))

    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) \
        + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b'')
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(png)


def read_png(path) -> np.ndarray:
    data = Path(path).read_bytes()
    assert data[:8] == b'\x89PNG\r\n\x1a\n', 'not a PNG'
    pos, idat, w = 8, b'', None
    while pos < len(data):
        n, = struct.unpack('>I', data[pos:pos + 4])
        t = data[pos + 4:pos + 8]
        d = data[pos + 8:pos + 8 + n]
        pos += 12 + n
        if t == b'IHDR':
            w, h, bd, ct, _, _, il = struct.unpack('>IIBBBBB', d)
            if bd != 8 or ct not in (2, 6) or il != 0:
                raise ValueError('only 8-bit RGB/RGBA non-interlaced PNG')
            ch = 3 if ct == 2 else 4
        elif t == b'IDAT':
            idat += d
        elif t == b'IEND':
            break
    raw = np.frombuffer(zlib.decompress(idat), np.uint8)
    stride = w * ch
    out = np.zeros((h, stride), np.int32)
    prev = np.zeros(stride, np.int32)
    for y in range(h):
        f = raw[y * (stride + 1)]
        line = raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)].astype(np.int32)
        if f == 0:
            cur = line
        elif f == 2:
            cur = (line + prev) & 255
        else:
            cur = np.zeros(stride, np.int32)
            for x in range(stride):
                a = cur[x - ch] if x >= ch else 0
                b = prev[x]
                c = prev[x - ch] if x >= ch else 0
                if f == 1:
                    p = a
                elif f == 3:
                    p = (a + b) >> 1
                else:
                    pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                    p = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                cur[x] = (line[x] + p) & 255
        out[y] = cur
        prev = cur
    return out.reshape(h, w, ch)[..., :3].astype(np.uint8)


# -- SSIM (numpy only) --------------------------------------------------------
def _gauss(n=11, sigma=1.5):
    x = np.arange(n) - n // 2
    g = np.exp(-x * x / (2 * sigma * sigma))
    return g / g.sum()


def _filt(img, g):
    from numpy.lib.stride_tricks import sliding_window_view as sw
    k = len(g)
    t = np.tensordot(sw(img, k, axis=1), g, axes=([-1], [0]))
    return np.tensordot(sw(t, k, axis=0), g, axes=([-1], [0]))


def luma(rgb):
    rgb = rgb.astype(np.float64)
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def ssim(a: np.ndarray, b: np.ndarray, return_map=False):
    """Mean SSIM of two uint8 RGB images (same size), on luma, 'valid' windows."""
    if a.shape != b.shape:
        raise ValueError(f'size mismatch {a.shape} vs {b.shape}')
    x, y = luma(a), luma(b)
    g = _gauss()
    C1, C2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    mx, my = _filt(x, g), _filt(y, g)
    sxx = _filt(x * x, g) - mx * mx
    syy = _filt(y * y, g) - my * my
    sxy = _filt(x * y, g) - mx * my
    m = ((2 * mx * my + C1) * (2 * sxy + C2)) / ((mx * mx + my * my + C1) * (sxx + syy + C2))
    return (float(m.mean()), m) if return_map else float(m.mean())


def diff_image(smap, shape):
    """Heat map of 1 - SSIM, padded back to the image size (white = identical)."""
    h, w = shape[:2]
    d = np.clip((1.0 - smap) * 4.0, 0, 1)
    pad_y, pad_x = (h - d.shape[0]) // 2, (w - d.shape[1]) // 2
    full = np.zeros((h, w))
    full[pad_y:pad_y + d.shape[0], pad_x:pad_x + d.shape[1]] = d
    img = np.stack([255 * np.ones_like(full), 255 * (1 - full), 255 * (1 - full)], -1)
    return img.astype(np.uint8)


def compare(golden, test, threshold=0.98, diff=None):
    a, b = read_png(golden), read_png(test)
    s, smap = ssim(a, b, return_map=True)
    if diff:
        write_png(diff, diff_image(smap, a.shape))
    return {'golden': str(golden), 'test': str(test), 'ssim': round(s, 5), 'threshold': threshold,
            'pass': s >= threshold}


# -- offscreen render ---------------------------------------------------------
def _isolated_context(tag):
    sys.path.insert(0, str(WT))
    from cp_ps6_checks import _iso
    root = _iso.isolate(tag)
    try:
        from tests import _iso_settings
        _iso_settings.install()
    except Exception:
        pass
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance() or QGuiApplication(['golden'])
    loc = _iso.assert_isolated(app)
    import moderngl
    ctx = moderngl.create_standalone_context(require=330)
    return app, ctx, {'iso_root': str(root), 'cache_location': loc,
                      'gl_renderer': ctx.info.get('GL_RENDERER'), 'gl_version': ctx.info.get('GL_VERSION')}


def render_views(ctx, tier, size, views, frames=None):
    from denngl_passes._headless import HeadlessRenderer
    w, h = size
    r = HeadlessRenderer(ctx, w, h, tier)
    r.load_demo()
    out = {}
    try:
        for name in views:
            eye, tgt, hour, sky = VIEWS[name][:4]
            r.view._edges = VIEWS[name][4] if len(VIEWS[name]) > 4 else None
            r.probe = None
            f = r.make_frame(eye, tgt, hour=hour, sky=sky)
            if r.tier.probes:
                r.capture_probe(f)
            n = frames or (8 if r.tier.taa else 2)     # TAA converges; auto exposure settles
            t0 = time.perf_counter()
            for i in range(n):
                f = r.make_frame(eye, tgt, hour=hour, sky=sky, t=0.0)   # frozen wind: deterministic
                r.render(f)
            ctx.finish()
            ms = (time.perf_counter() - t0) * 1000 / n
            out[name] = (r.read_rgb(f), round(ms, 2), f.targets.get('grass_drawn'))
        render_views.last_stats = dict(r.stats(), cards_drawn=f.targets.get('cards_drawn'))
    finally:
        r.release()
    return out


def cmd_capture(a):
    app, ctx, info = _isolated_context('golden-capture')
    views = list(VIEWS) if a.views == 'all' else a.views.split(',')
    w, h = map(int, a.size.split('x'))
    res = {'info': info, 'tier': a.tier, 'size': [w, h], 'views': {}}
    for name, (img, ms, grass) in render_views(ctx, a.tier, (w, h), views).items():
        p = Path(a.out) / f'{name}_{a.tier}.png'
        write_png(p, img)
        res['views'][name] = {'png': str(p), 'ms_per_frame': ms, 'grass_blades': grass}
    ctx.release()
    print(json.dumps(res, indent=1))
    return res


def cmd_check(a):
    app, ctx, info = _isolated_context('golden-check')
    w, h = map(int, a.size.split('x'))
    views = list(VIEWS) if a.views == 'all' else a.views.split(',')
    rows = []
    tmp = Path(os.environ['TEMP']) / 'golden-check'
    for name, (img, ms, _) in render_views(ctx, a.tier, (w, h), views).items():
        t = tmp / f'{name}_{a.tier}.png'
        write_png(t, img)
        g = Path(a.golden) / f'{name}_{a.tier}.png'
        rows.append(compare(g, t, a.threshold, diff=tmp / f'{name}_{a.tier}_diff.png') if g.exists()
                    else {'golden': str(g), 'missing': True, 'pass': False})
    ctx.release()
    ok = all(r['pass'] for r in rows)
    print(json.dumps({'info': info, 'results': rows, 'pass': ok}, indent=1))
    return 0 if ok else 1


def cmd_demo(a):
    """Capture a golden, re-render and compare (expect >= 0.98), then show a failing case."""
    app, ctx, info = _isolated_context('golden-demo')
    out = Path(a.out)
    w, h = 480, 270
    first = render_views(ctx, 'high', (w, h), ['front_pm'])['front_pm'][0]
    write_png(out / 'golden_front_pm_high.png', first)
    again = render_views(ctx, 'high', (w, h), ['front_pm'])['front_pm'][0]
    write_png(out / 'test_front_pm_high.png', again)
    VIEWS['front_pm_late'] = (VIEWS['front_pm'][0], VIEWS['front_pm'][1], 17.5, '')
    moved = render_views(ctx, 'high', (w, h), ['front_pm_late'])['front_pm_late'][0]
    write_png(out / 'test_front_pm_sun_moved.png', moved)
    low = render_views(ctx, 'low', (w, h), ['front_pm'])['front_pm'][0]
    write_png(out / 'test_front_pm_low_tier.png', low)
    edges = render_views(ctx, 'high', (w, h), ['front_edges'])['front_edges'][0]
    write_png(out / 'test_front_pm_edges_on.png', edges)
    ctx.release()
    rows = [compare(out / 'golden_front_pm_high.png', out / n, 0.98, diff=out / n.replace('.png', '_diff.png'))
            for n in ('test_front_pm_high.png', 'test_front_pm_sun_moved.png', 'test_front_pm_low_tier.png',
                      'test_front_pm_edges_on.png')]
    # self-check of the codec + SSIM: identical arrays give 1.0
    rows.append({'self': 'golden vs itself', 'ssim': round(ssim(first, read_png(out / 'golden_front_pm_high.png')), 5)})
    print(json.dumps({'info': info, 'results': rows}, indent=1))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('capture'); c.add_argument('--out', required=True); c.add_argument('--tier', default='high')
    c.add_argument('--size', default='640x360'); c.add_argument('--views', default='all')
    k = sub.add_parser('check'); k.add_argument('--golden', required=True); k.add_argument('--tier', default='high')
    k.add_argument('--size', default='640x360'); k.add_argument('--views', default='all')
    k.add_argument('--threshold', type=float, default=0.98)
    m = sub.add_parser('compare'); m.add_argument('golden'); m.add_argument('test')
    m.add_argument('--threshold', type=float, default=0.98); m.add_argument('--diff')
    d = sub.add_parser('demo'); d.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    if a.cmd == 'compare':
        r = compare(a.golden, a.test, a.threshold, a.diff)
        print(json.dumps(r))
        return 0 if r['pass'] else 1
    return {'capture': lambda: (cmd_capture(a), 0)[1], 'check': lambda: cmd_check(a),
            'demo': lambda: (cmd_demo(a), 0)[1]}[a.cmd]()


if __name__ == '__main__':
    sys.exit(main())
