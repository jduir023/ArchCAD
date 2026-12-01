"""Dev-only asset bake for assets/veg/ (QB).  Not imported by the app or the passes.

    python -m denngl_passes.veg_lib.bake <LeafSet024_1K-JPG dir> <Bark012_1K-JPG dir> [out dir]

Sources (CC0 1.0, ambientCG, see assets/ASSETS.md): LeafSet024 (Color + Opacity) and
Bark012 (Color).  Everything else is procedural (fixed seeds): leaf clusters are
composited from the LeafSet024 leaves, palm fronds / decals are drawn here, impostor cards
are CPU-rendered side views of the veg_meshes plants.  Needs Pillow (dev box only).
"""
from __future__ import annotations

import math
import os
import sys

import numpy as np


def _pil():
    from PIL import Image, ImageDraw, ImageFilter
    return Image, ImageDraw, ImageFilter


def leaf_sprites(src_dir, name='LeafSet024'):
    Image, _, _ = _pil()
    col = Image.open(os.path.join(src_dir, f'{name}_1K-JPG_Color.jpg')).convert('RGB')
    op = Image.open(os.path.join(src_dir, f'{name}_1K-JPG_Opacity.jpg')).convert('L')
    W, H = col.size
    out = []
    for gy in range(3):
        for gx in range(3):
            box = (gx * W // 3, gy * H // 3, (gx + 1) * W // 3, (gy + 1) * H // 3)
            a = op.crop(box)
            bb = a.point(lambda v: 255 if v > 40 else 0).getbbox()
            if not bb:
                continue
            c = col.crop(box).crop(bb)
            m = a.crop(bb)
            s = c.convert('RGBA')
            s.putalpha(m)
            out.append(s)
    return out


def _tint(img, mul):
    arr = np.asarray(img, 'f4').copy()
    arr[..., :3] *= np.asarray(mul, 'f4')
    return _pil()[0].fromarray(np.clip(arr, 0, 255).astype('u1'), 'RGBA')


def cluster(sprites, size, n, leaf_px, seed, dome=False, twigs=True, shade=False):
    Image, ImageDraw, _ = _pil()
    rng = np.random.default_rng(seed)
    canvas = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)
    cx, base = size / 2, size * 0.98
    pts = []
    if twigs:
        for k in range(7):
            a = math.radians(-90 + rng.uniform(-55, 55))
            L = size * rng.uniform(0.35, 0.55)
            x1, y1 = cx + math.cos(a) * L, base + math.sin(a) * L
            d.line([(cx, base), (x1, y1)], fill=(74, 58, 40, 255), width=max(2, size // 160))
            for t in np.linspace(0.3, 1.0, 9):
                pts.append((cx + (x1 - cx) * t, base + (y1 - base) * t))
    for k in range(n):
        if dome or not pts:
            r = size * 0.42 * math.sqrt(rng.uniform(0, 1))
            a = rng.uniform(0, 2 * math.pi)
            if shade:                              # lobed, irregular outline (not a disc)
                r *= 0.82 + 0.18 * math.sin(5 * a + 1.3) * math.cos(3 * a)
                if k < n * 0.3:                    # dark, larger backing leaves: an opaque core
                    r *= 0.7
            x, y = size / 2 + math.cos(a) * r, size / 2 + math.sin(a) * r * 0.9
        else:
            px, py = pts[rng.integers(len(pts))]
            x, y = px + rng.normal(0, size * 0.06), py + rng.normal(0, size * 0.06)
        sp = sprites[rng.integers(len(sprites))]
        L = leaf_px * rng.uniform(0.75, 1.25) * (1.5 if shade and k < n * 0.3 else 1.0)
        sc = L / max(sp.size)
        s = sp.resize((max(2, int(sp.size[0] * sc)), max(2, int(sp.size[1] * sc))))
        s = s.rotate(rng.uniform(0, 360), expand=True, resample=Image.BICUBIC)
        depth = k / max(n - 1, 1)                  # back -> front: darker -> brighter
        mul = np.array([0.55, 0.62, 0.5]) + depth * 0.45 + rng.normal(0, 0.05, 3)
        if shade:                                  # self-shadow: darker toward the cluster's lower edge
            mul *= 0.62 + 0.38 * (1.0 - float(np.clip(y / size, 0.0, 1.0))) ** 0.7
        mul[0] *= rng.uniform(0.9, 1.1)
        s = _tint(s, mul)
        canvas.alpha_composite(s, (int(x - s.size[0] / 2), int(y - s.size[1] / 2)))
    return canvas


def frond(sprites, w, h, seed):
    """Palm frond strip: rachis along x (base left), drooping leaflets both sides."""
    Image, ImageDraw, ImageFilter = _pil()
    rng = np.random.default_rng(seed)
    ref = np.asarray(sprites[0].convert('RGBA'), 'f4')
    a = ref[..., 3] > 128
    base = ref[..., :3][a].mean(0) if a.any() else np.array([70, 110, 50.0])
    canvas = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)
    cy = h / 2
    n = 70
    for k in range(n):
        t = (k + 0.5) / n
        x0 = 20 + t * (w - 40)
        env = math.sin(math.pi * min(1.0, t * 1.1 + 0.04))
        for side in (-1, 1):
            L = (h * 0.47) * (0.35 + 0.65 * env) * rng.uniform(0.85, 1.05)
            ang = math.radians(rng.uniform(32, 48))
            wid = max(3.0, 9.0 * (0.5 + 0.5 * env))
            tipx = x0 + math.cos(ang) * L
            tipy = cy + side * math.sin(ang) * L
            midx, midy = (x0 + tipx) / 2, (cy + tipy) / 2 + side * L * 0.06
            nx, ny = -(tipy - cy) / L, (tipx - x0) / L
            poly = [(x0 - nx * wid / 2, cy - ny * wid / 2), (midx - nx * wid / 2, midy - ny * wid / 2), (tipx, tipy),
                    (midx + nx * wid / 2, midy + ny * wid / 2), (x0 + nx * wid / 2, cy + ny * wid / 2)]
            c = base * rng.uniform(0.75, 1.15) * np.array([rng.uniform(0.9, 1.1), 1.0, rng.uniform(0.8, 1.0)])
            if rng.uniform() < 0.08:
                c = c * np.array([1.35, 1.1, 0.6])        # a few yellowed tips
            d.polygon(poly, fill=(*np.clip(c, 0, 255).astype(int).tolist(), 255))
            d.line([(x0, cy), (tipx, tipy)], fill=(*np.clip(c * 0.8, 0, 255).astype(int).tolist(), 255), width=1)
    d.line([(0, cy), (w, cy)], fill=(96, 104, 62, 255), width=6)
    return canvas


def leaf_atlas(leaf_dir, out_path):
    Image, _, _ = _pil()
    sp = leaf_sprites(leaf_dir)
    atlas = Image.new('RGBA', (1024, 1024), (0, 0, 0, 0))
    atlas.paste(cluster(sp, 512, 620, 34, seed=11, dome=True, twigs=False, shade=True), (0, 0))      # dense broadleaf (v2)
    atlas.paste(cluster(sp, 512, 260, 44, seed=12, dome=True, twigs=False), (512, 0))
    atlas.paste(frond(sp, 1024, 512, seed=13), (0, 512))
    # bleed colour into transparent texels (no dark halos when mipmapped)
    arr = np.asarray(atlas, 'u1').copy()
    rgb = Image.fromarray(arr[..., :3], 'RGB')
    from PIL import ImageFilter
    blur = np.asarray(rgb.filter(ImageFilter.BoxBlur(6)), 'u1')
    m = arr[..., 3] < 8
    arr[..., :3][m] = blur[m]
    Image.fromarray(arr, 'RGBA').save(out_path, optimize=True)
    return out_path


def bark(bark_dir, out_path):
    Image, _, _ = _pil()
    im = Image.open(os.path.join(bark_dir, 'Bark012_1K-JPG_Color.jpg')).convert('RGB')
    W, H = im.size
    im = im.crop((W // 4, 0, W // 4 + W // 2, H)).resize((256, 512), Image.LANCZOS)
    im.save(out_path, quality=85, optimize=True)
    return out_path


MOSS_RGB = (140, 145, 122)       # sRGB of veg_plant.frag's procedural moss (0.55, 0.57, 0.48)
FAN_RGB = (92, 120, 69)          # sRGB of veg_leaf.glsl's sabal fan blade FAN_RGB (0.36, 0.47, 0.27)
DRY_MUL = (1.25, 0.95, 0.5)      # dry fronds / fans at card scale


MOSS_TEX = (112, 256)            # px of the card-scale moss strand texture (u across, v up)


def moss_alpha(u, v):
    """numpy twin of veg_leaf.glsl veg_moss_alpha (uv 0..1, v = 1 at the top): ~7 wavy hanging
    strands, each its own length, thinning toward the tip.  1 = strand."""
    u, v = np.asarray(u, 'f8'), np.asarray(v, 'f8')
    wav = u * 7.0 + 0.18 * np.sin(v * 17.0 + u * 3.0)
    sid = np.floor(wav)
    f = np.abs(wav - sid - 0.5)
    hsh = np.sin(sid * 127.1 + 7.0 * 311.7) * 43758.5453
    ln = 0.45 + 0.55 * (hsh - np.floor(hsh))
    down = 1.0 - v
    thick = 0.32 * (1.0 - 0.6 * down / ln)
    return ((down < ln) & (f < thick)).astype('f8')


def _moss_texture():
    """QB-15x11: the moss strands as an RGBA texture for the impostor bake (was a solid alpha-150
    veil over every moss card, which the card's alpha test turned into gray blocks)."""
    Image, _, _ = _pil()
    w, h = MOSS_TEX
    vv, uu = np.mgrid[0:h, 0:w]
    a = moss_alpha((uu + 0.5) / w, 1.0 - (vv + 0.5) / h)
    arr = np.zeros((h, w, 4), 'u1')
    arr[..., :3] = MOSS_RGB
    arr[..., 3] = (a * 255).astype('u1')
    return Image.fromarray(arr, 'RGBA')


def _raster_species(m, atlas, bark_rgb, k=0):
    """CPU side view of a veg_meshes mesh family (orthographic, looking along +y) into its
    aspect-fit cell (meshes.impostor_rect_px / impostor_extent); k = azimuth view (QB-15x16:
    meshes.view_mesh turns the mesh by -2 pi k / IMPOSTOR_VIEWS first; the light stays fixed to
    the view, so every view is shaded alike)."""
    Image, ImageDraw, _ = _pil()
    from .meshes import view_mesh, impostor_extent, impostor_rect_px
    v, idx = view_mesh(m, k)
    W, H = impostor_rect_px(m)[2:]
    half, top = impostor_extent(m)
    sx = lambda x: (x / half * 0.5 + 0.5) * (W - 1)
    sz = lambda z: (1.0 - z / top) * (H - 1)
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    A = atlas
    moss_tex = _moss_texture()
    L = np.array([-0.4, -0.6, 0.7])
    L /= np.linalg.norm(L)
    tris = idx.reshape(-1, 3)
    depth = v[tris, 1].mean(1)
    for t in tris[np.argsort(-depth)]:          # far (+y) first
        P = [(sx(v[k, 0]), sz(v[k, 2])) for k in t]
        n = v[t, 3:6].mean(0)
        n /= max(np.linalg.norm(n), 1e-6)
        shade = 0.45 + 0.55 * max(0.0, float(np.dot(n, L))) * (0.6 + 0.4 * v[t, 9].mean())
        mat = int(round(v[t[0], 10]))
        mask = Image.new('L', (W, H), 0)
        ImageDraw.Draw(mask).polygon(P, fill=255)
        if mat == 0:
            col = tuple(int(c * shade) for c in bark_rgb) + (255,)
            img.paste(Image.new('RGBA', (W, H), col), (0, 0), mask)
            continue
        if mat in (5, 6):                       # sabal fan blade: solid (QB-15x9)
            mul = (shade,) * 3 if mat == 5 else tuple(shade * k for k in DRY_MUL)
            col = tuple(int(min(255, c * k)) for c, k in zip(FAN_RGB, mul)) + (255,)
            img.paste(Image.new('RGBA', (W, H), col), (0, 0), mask)
            continue
        src = A
        if mat == 4:                            # Spanish moss: the shader's strands (moss_alpha), not a veil
            src = moss_tex
        # affine dest(x, y) -> src(u px, v px) from the 3 vertices
        D = np.array([[P[0][0], P[0][1], 1], [P[1][0], P[1][1], 1], [P[2][0], P[2][1], 1]], 'f8')
        SW, SH = src.size
        S = np.array([[v[k, 6] * SW, (1 - v[k, 7]) * SH] for k in t], 'f8')
        try:
            coef = np.linalg.solve(D, S)
        except np.linalg.LinAlgError:
            continue
        a, b, c = coef[:, 0]
        d_, e, f = coef[:, 1]
        tex = src.transform((W, H), Image.AFFINE, (a, b, c, d_, e, f), resample=Image.BILINEAR)
        tex = _tint(tex, (shade, shade, shade) if mat != 3 else tuple(shade * k for k in DRY_MUL))
        al = np.minimum(np.asarray(tex)[..., 3], np.asarray(mask))
        tex.putalpha(Image.fromarray(al.astype('u1'), 'L'))
        img.alpha_composite(tex)
    return img


def impostors(atlas_path, bark_path, out_path):
    """IMPOSTOR_VIEWS aspect-fit cells per mesh family (QB-15x10 / x16: veg_lib.meshes.impostor_atlas,
    one strip of azimuth views per family, shelf-packed, fitted to each crown's radial bounds).  Needs only the two derived files (atlas, bark), so it
    re-bakes without the ambientCG sources:
        python -m denngl_passes.veg_lib.bake --impostors"""
    Image, _, _ = _pil()
    from .meshes import N_MESHES, IMPOSTOR_VIEWS, impostor_atlas, impostor_rect_px
    atlas = Image.open(atlas_path).convert('RGBA')
    b = np.asarray(Image.open(bark_path).convert('RGB'), 'f4').reshape(-1, 3).mean(0)
    out = Image.new('RGBA', impostor_atlas()['size'], (0, 0, 0, 0))
    for m in range(N_MESHES):
        for k in range(IMPOSTOR_VIEWS):
            out.paste(_raster_species(m, atlas, tuple(int(x) for x in b), k), impostor_rect_px(m, k)[:2])
    _save_palette(out, out_path)
    return out_path


def _save_palette(img, out_path):
    """QB-15x16: 8 views per family -> a 256-colour palette PNG with alpha (tRNS) keeps the atlas
    small (~0.34 MB vs 1.6 MB RGBA).  Fully transparent pixels and every fully transparent palette
    entry are (0, 0, 0, 0), as the card's alpha un-weighting needs.  Deterministic (FASTOCTREE)."""
    Image, _, _ = _pil()
    arr = np.asarray(img, 'u1').copy()
    arr[arr[..., 3] == 0] = 0
    q = Image.fromarray(arr, 'RGBA').quantize(colors=256, method=Image.Quantize.FASTOCTREE,
                                              dither=Image.Dither.NONE)
    pal = np.asarray(q.getpalette(rawmode='RGBA'), 'u1').reshape(-1, 4).copy()
    pal[pal[:, 3] == 0] = 0
    idx = np.asarray(q, 'u1')
    zero = arr[..., 3] == 0
    if zero.any():
        t = np.nonzero(pal[:, 3] == 0)[0]
        if not len(t):
            t = [len(pal) - 1]
            pal[t[0]] = 0
        idx = idx.copy()
        idx[zero] = t[0]
    out = Image.fromarray(idx, 'P')
    out.putpalette(pal.reshape(-1).tolist(), rawmode='RGBA')
    out.save(out_path, optimize=True)


def _fbm(rng, n, oct_=5):
    acc = np.zeros((n, n), 'f8')
    amp, tot = 1.0, 0.0
    for o in range(oct_):
        g = 2 ** (o + 2)
        base = rng.uniform(0, 1, (g + 1, g + 1))
        xs = np.linspace(0, g, n, endpoint=False)
        i = xs.astype(int)
        f = xs - i
        f = f * f * (3 - 2 * f)
        a = base[np.ix_(i, i)] * (1 - f)[None, :] + base[np.ix_(i, i + 1)] * f[None, :]
        b2 = base[np.ix_(i + 1, i)] * (1 - f)[None, :] + base[np.ix_(i + 1, i + 1)] * f[None, :]
        acc += amp * (a * (1 - f)[:, None] + b2 * f[:, None])
        tot += amp
        amp *= 0.5
    return acc / tot


def decal_atlas(out_path, cell=256):
    """4 procedural decals in one row: oil stain, crack, rust streak, dirt splash.
    RGB = colour (sRGB), A = coverage."""
    Image, ImageDraw, ImageFilter = _pil()
    rng = np.random.default_rng(21)
    n = cell
    yy, xx = np.mgrid[0:n, 0:n] / (n - 1) * 2 - 1
    r = np.sqrt(xx * xx + yy * yy)
    out = np.zeros((n, n * 4, 4), 'f8')
    # oil: irregular dark blob, glossy (colour dark brown-black)
    f = _fbm(rng, n)
    blob = np.clip((0.75 - r + (f - 0.5) * 0.7) * 3.0, 0, 1)
    ring = np.clip(1 - abs(r - 0.55 - (f - 0.5) * 0.3) * 8, 0, 1) * 0.25
    out[:, 0:n, :3] = np.array([22, 20, 18]) / 255
    out[:, 0:n, 3] = np.clip(blob * 0.7 + ring, 0, 0.85)
    # crack: branching random walk
    im = Image.new('L', (n, n), 0)
    d = ImageDraw.Draw(im)
    for k in range(3):
        x, y = rng.uniform(0.1, 0.3) * n, rng.uniform(0.2, 0.8) * n
        a = rng.uniform(-0.4, 0.4)
        while 0 < x < n and 0 < y < n:
            a += rng.normal(0, 0.35)
            nx, ny = x + math.cos(a) * 6, y + math.sin(a) * 6
            d.line([(x, y), (nx, ny)], fill=255, width=2)
            if rng.uniform() < 0.06:
                bx, by, ba = nx, ny, a + rng.choice([-1, 1]) * rng.uniform(0.6, 1.2)
                for _ in range(int(rng.integers(4, 12))):
                    ex, ey = bx + math.cos(ba) * 5, by + math.sin(ba) * 5
                    d.line([(bx, by), (ex, ey)], fill=170, width=1)
                    bx, by, ba = ex, ey, ba + rng.normal(0, 0.3)
            x, y = nx, ny
    c = np.asarray(im.filter(ImageFilter.GaussianBlur(0.6)), 'f8') / 255
    halo = np.asarray(im.filter(ImageFilter.GaussianBlur(4)), 'f8') / 255
    out[:, n:2 * n, :3] = np.array([30, 28, 26]) / 255
    out[:, n:2 * n, 3] = np.clip(c * 0.95 + halo * 0.25, 0, 1)
    # rust streak: source at the top, streaks running down and fading
    f2 = _fbm(rng, n, 4)
    cols = np.zeros(n)
    for k in range(int(rng.integers(5, 9))):
        cx = rng.uniform(0.3, 0.7) * n
        cols += np.exp(-((np.arange(n) - cx) / rng.uniform(3, 10)) ** 2) * rng.uniform(0.4, 1.0)
    cols = np.clip(cols, 0, 1)
    fall = np.clip(1 - np.linspace(0, 1, n) ** 0.8, 0, 1)[:, None]
    streak = cols[None, :] * fall * (0.6 + 0.4 * f2)
    out[:, 2 * n:3 * n, :3] = np.array([120, 62, 28]) / 255
    out[:, 2 * n:3 * n, 3] = np.clip(streak * 0.8, 0, 0.8)
    # dirt splash: bottom-heavy band, speckled
    f3 = _fbm(rng, n, 6)
    up = np.linspace(0, 1, n)[:, None]          # row 0 = top of the image
    band = np.clip((up - 0.35) * 1.6, 0, 1) ** 1.5 * (0.55 + 0.45 * f3)
    speck = (rng.uniform(0, 1, (n, n)) > 0.985) * (up > 0.25) * 0.6
    out[:, 3 * n:, :3] = np.array([92, 74, 52]) / 255
    out[:, 3 * n:, 3] = np.clip(band * 0.75 + speck, 0, 0.85)
    # soft cell borders so no decal shows a hard edge
    edge = np.clip((1 - np.maximum(abs(xx), abs(yy))) * 8, 0, 1)
    for k in range(4):
        out[:, k * n:(k + 1) * n, 3] *= edge
    Image.fromarray((np.clip(out, 0, 1) * 255).astype('u1'), 'RGBA').save(out_path, optimize=True)
    return out_path


def bake_all(leaf_dir, bark_dir, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    a = leaf_atlas(leaf_dir, os.path.join(out_dir, 'veg_leaf_atlas.png'))
    b = bark(bark_dir, os.path.join(out_dir, 'veg_bark.jpg'))
    i = impostors(a, b, os.path.join(out_dir, 'veg_impostors.png'))
    d = decal_atlas(os.path.join(out_dir, 'decal_atlas.png'))
    return [a, b, i, d]


if __name__ == '__main__':
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if sys.argv[1:2] == ['--impostors']:
        d = os.path.join(here, 'assets', 'veg')
        p = impostors(os.path.join(d, 'veg_leaf_atlas.png'), os.path.join(d, 'veg_bark.jpg'),
                      os.path.join(d, 'veg_impostors.png'))
        print(p, os.path.getsize(p))
        sys.exit(0)
    out = sys.argv[3] if len(sys.argv) > 3 else os.path.join(here, 'assets', 'veg')
    for p in bake_all(sys.argv[1], sys.argv[2], out):
        print(p, os.path.getsize(p))
