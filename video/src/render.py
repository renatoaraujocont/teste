"""Renderiza o vídeo vertical (1080x1920, 30 fps) quadro a quadro com PIL.

Uso: python3 src/render.py <build_dir> <src_frames_dir> <saida.mp4> [--frames 0,90,300] [--workers 4]

Paleta ARAMATTI (sem azul-escuro): creme/champanhe, dourado em degradê, marrom café.
"""
import math
import os
import subprocess
import sys
from functools import lru_cache
from multiprocessing import Pool

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from timeline import FPS, H, W, default_timeline  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ASSETS = os.path.join(ROOT, "assets")
FONTS = os.path.join(ASSETS, "fonts")

BUILD = SRC = None
TL = None

# ---------------------------------------------------------------- paleta
ESP = (46, 32, 18)          # marrom café (texto principal)
SOFT = (118, 92, 62)        # marrom suave (texto secundário)
GOLD_D = (122, 83, 10)
GOLD = (185, 138, 42)
GOLD_L = (231, 198, 117)
CREAM = (252, 248, 243)
PAPER = (255, 253, 249)
RED = (163, 39, 26)
COLORS = {"esp": ESP, "soft": SOFT, "goldd": GOLD_D, "gold_s": GOLD, "red": RED, "cream": CREAM, "paper": PAPER}

G_FILL = [(0, (143, 95, 16)), (.22, (201, 154, 46)), (.42, (246, 220, 138)), (.6, (201, 154, 46)), (.8, (179, 130, 42)), (1, (122, 83, 10))]
G_TEXT = [(0, (107, 69, 10)), (.3, (168, 118, 28)), (.5, (214, 169, 63)), (.75, (154, 108, 23)), (1, (107, 69, 10))]
G_RIB = [(0, (143, 92, 18)), (.28, (228, 184, 90)), (.5, (255, 243, 194)), (.7, (201, 154, 46)), (1, (138, 87, 16))]

# ---------------------------------------------------------------- easing
def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def lerp(a, b, t):
    return a + (b - a) * t


def prog(t, t0, d):
    return clamp((t - t0) / d) if d > 0 else float(t >= t0)


def e_out(x):
    return 1 - (1 - x) ** 3


def e_in(x):
    return x ** 3


def e_io(x):
    return 4 * x ** 3 if x < .5 else 1 - (-2 * x + 2) ** 3 / 2


def e_back(x, s=1.9):
    x -= 1
    return 1 + (s + 1) * x ** 3 + s * x ** 2


def e_expo(x):
    return 1.0 if x >= 1 else 1 - 2 ** (-10 * x)


def bump(t, t0, d=0.26):
    x = (t - t0) / d
    return math.sin(math.pi * x) if 0 <= x <= 1 else 0.0


# ---------------------------------------------------------------- primitivas
def grad_img(w, h, stops, angle=135):
    a = math.radians(angle)
    dx, dy = math.sin(a), -math.cos(a)
    xs = np.arange(w, dtype=np.float32) - w / 2
    ys = np.arange(h, dtype=np.float32) - h / 2
    proj = xs[None, :] * dx + ys[:, None] * dy
    half = abs(w * dx) / 2 + abs(h * dy) / 2
    p = (proj + half) / (2 * half)
    pos = [s[0] for s in stops]
    out = np.zeros((h, w, 3), np.float32)
    for c in range(3):
        out[..., c] = np.interp(p, pos, [s[1][c] for s in stops])
    return Image.fromarray(out.astype(np.uint8), "RGB")


def fill_from(mask, fill, angle=135):
    w, h = mask.size
    if fill == "gold":
        col = grad_img(w, h, G_TEXT, angle).convert("RGBA")
    elif fill == "goldfill":
        col = grad_img(w, h, G_FILL, angle).convert("RGBA")
    else:
        c = COLORS.get(fill, fill)
        col = Image.new("RGBA", (w, h), tuple(c) + (255,))
    col.putalpha(mask)
    return col


def rr_mask(w, h, r, ss=3):
    m = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], radius=r * ss, fill=255)
    return m.resize((w, h), Image.LANCZOS)


def fade(img, a):
    if a >= 0.999:
        return img
    im = img.copy()
    im.putalpha(im.getchannel("A").point(lambda v: int(v * a + 0.5)))
    return im


def comp(canvas, img, x, y):
    cw, ch = canvas.size
    x, y = int(round(x)), int(round(y))
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(cw, x + img.width), min(ch, y + img.height)
    if x1 <= x0 or y1 <= y0:
        return
    if (x0, y0, x1, y1) != (x, y, x + img.width, y + img.height):
        img = img.crop((x0 - x, y0 - y, x1 - x, y1 - y))
    canvas.alpha_composite(img, (x0, y0))


def put(canvas, img, cx, cy, scale=1.0, alpha=1.0, sx=None, sy=None, rot=0.0):
    if alpha <= 0.004 or img is None:
        return
    sx = scale if sx is None else sx * scale
    sy = scale if sy is None else sy * scale
    if abs(sx - 1) > 1e-3 or abs(sy - 1) > 1e-3:
        nw, nh = max(1, int(round(img.width * sx))), max(1, int(round(img.height * sy)))
        img = img.resize((nw, nh), Image.BICUBIC)
    if abs(rot) > 0.01:
        img = img.rotate(rot, Image.BICUBIC, expand=True)
    img = fade(img, alpha)
    comp(canvas, img, cx - img.width / 2, cy - img.height / 2)


@lru_cache(None)
def font(weight, size):
    return ImageFont.truetype(os.path.join(FONTS, f"Poppins-{weight}.ttf"), size)


@lru_cache(maxsize=4096)
def text_img(text, weight="ExtraBold", size=80, fill="esp", track=0, stroke=0, stroke_fill=CREAM, shadow=0):
    f = font(weight, size)
    widths = [f.getlength(c) for c in text] if track else None
    tw = (sum(widths) + track * (len(text) - 1)) if track else f.getlength(text)
    asc, desc = f.getmetrics()
    pad = stroke + int(size * 0.12) + (shadow * 2 if shadow else 0)
    w, h = int(math.ceil(tw)) + 2 * pad, asc + desc + 2 * pad

    def draw(dr, sw=0):
        if track:
            x = pad
            for c, cw in zip(text, widths):
                dr.text((x, pad), c, font=f, fill=255, stroke_width=sw, stroke_fill=255)
                x += cw + track
        else:
            dr.text((pad, pad), text, font=f, fill=255, stroke_width=sw, stroke_fill=255)

    mask = Image.new("L", (w, h), 0)
    draw(ImageDraw.Draw(mask))
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    outer = mask
    if stroke:
        outer = Image.new("L", (w, h), 0)
        draw(ImageDraw.Draw(outer), stroke)
    if shadow:
        sh = Image.new("RGBA", (w, h), (92, 58, 20, 0))
        sh.putalpha(outer.filter(ImageFilter.GaussianBlur(shadow)).point(lambda v: int(v * 0.42)))
        img.alpha_composite(sh, (0, int(shadow * 0.8)) if shadow * 0.8 < h else (0, 0))
    if stroke:
        img.alpha_composite(fill_from(outer, stroke_fill))
    img.alpha_composite(fill_from(mask, fill))
    return img.crop(img.getbbox() or (0, 0, 1, 1)) if not shadow else img


def hstack(imgs, gap=16, valign="c"):
    w = sum(i.width for i in imgs) + gap * (len(imgs) - 1)
    h = max(i.height for i in imgs)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    x = 0
    for i in imgs:
        out.alpha_composite(i, (x, (h - i.height) // 2))
        x += i.width + gap
    return out


@lru_cache(None)
def arrow_img(size=60, fill="soft"):
    ss = 4
    s = size * ss
    m = Image.new("L", (s, int(s * 0.7)), 0)
    d = ImageDraw.Draw(m)
    y = m.height / 2
    d.line([(s * 0.05, y), (s * 0.78, y)], fill=255, width=int(s * 0.12))
    d.polygon([(s * 0.55, y - s * 0.28), (s * 0.97, y), (s * 0.55, y + s * 0.28)], fill=255)
    m = m.resize((size, int(size * 0.7)), Image.LANCZOS)
    return fill_from(m, fill)


@lru_cache(None)
def check_img(size=46, fill="goldd"):
    ss = 4
    s = size * ss
    m = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(m)
    d.ellipse([0, 0, s - 1, s - 1], fill=255)
    d.line([(s * .27, s * .52), (s * .44, s * .69), (s * .74, s * .34)], fill=0, width=int(s * .11), joint="curve")
    return fill_from(m.resize((size, size), Image.LANCZOS), fill)


@lru_cache(None)
def star_img(size=60):
    ss = 4
    s = size * ss
    m = Image.new("L", (s, s), 0)
    c = s / 2
    pts = []
    for k in range(8):
        ang = math.pi / 4 * k
        r = c * (0.98 if k % 2 == 0 else 0.22)
        pts.append((c + r * math.sin(ang), c - r * math.cos(ang)))
    ImageDraw.Draw(m).polygon(pts, fill=255)
    m = m.resize((size, size), Image.LANCZOS)
    glow = m.filter(ImageFilter.GaussianBlur(size * 0.12))
    out = fill_from(glow, (255, 236, 170))
    out.alpha_composite(fill_from(m, "goldfill"))
    return out


@lru_cache(None)
def panel(w, h, r=40, fill=PAPER, border=True, bw=5, shadow=True, fill_style=None):
    pad = 70 if shadow else 6
    img = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    if shadow:
        sm = Image.new("L", img.size, 0)
        sm.paste(rr_mask(w, h, r), (pad, pad + 22))
        sh = Image.new("RGBA", img.size, (110, 72, 26, 0))
        sh.putalpha(sm.filter(ImageFilter.GaussianBlur(26)).point(lambda v: int(v * 0.30)))
        img.alpha_composite(sh)
    if border:
        img.alpha_composite(fill_from(rr_mask(w, h, r), "goldfill"), (pad, pad))
        inner = rr_mask(w - 2 * bw, h - 2 * bw, max(1, r - bw))
        img.alpha_composite(fill_from(inner, fill_style or fill), (pad + bw, pad + bw))
    else:
        img.alpha_composite(fill_from(rr_mask(w, h, r), fill_style or fill), (pad, pad))
    return img


@lru_cache(None)
def pill(text, weight="Bold", size=40, fg="esp", bg="goldfill", padx=34, pady=16, track=2, border=False):
    t = text_img(text, weight, size, fg, track)
    w, h = t.width + 2 * padx, t.height + 2 * pady
    base = panel(w, h, r=h // 2, border=border, bw=3, shadow=False, fill=PAPER, fill_style=bg)
    base = base.copy()
    base.alpha_composite(t, ((base.width - t.width) // 2, (base.height - t.height) // 2))
    return base


# ---------------------------------------------------------------- fundo
def bezier(p, n=500):
    t = np.linspace(0, 1, n)[:, None]
    p0, p1, p2, p3 = [np.array(q, np.float32) for q in p]
    return (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3


def ribbon_poly(pts, wmax):
    d = np.gradient(pts, axis=0)
    nrm = np.stack([-d[:, 1], d[:, 0]], 1)
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-6
    n = len(pts)
    prof = np.sin(np.linspace(0, math.pi, n)) ** 0.8 * wmax / 2 + 0.6
    left = pts + nrm * prof[:, None]
    right = pts - nrm * prof[:, None]
    return [tuple(p) for p in np.concatenate([left, right[::-1]])]


@lru_cache(None)
def ribbons():
    ss, pad = 2, 120
    rw, rh = W + 2 * pad, H + 2 * pad
    mask = Image.new("L", (rw * ss, rh * ss), 0)
    d = ImageDraw.Draw(mask)
    groups = [
        ([(-60, 760), (180, 420), (420, 120), (820, -60)], [(0, 9), (26, 3), (-22, 2)]),
        ([(1260, 1400), (980, 1700), (700, 1880), (240, 2120)], [(0, 10), (30, 3), (-26, 2.5)]),
        ([(1250, 380), (1080, 520), (980, 640), (900, 760)], [(0, 3)]),
    ]
    for ctrl, strands in groups:
        base = bezier(ctrl)
        for off, wmax in strands:
            pts = (base + np.array([off * 0.7, off * 0.7]) + pad) * ss
            d.polygon(ribbon_poly(pts, wmax * ss), fill=255)
    mask = mask.resize((rw, rh), Image.LANCZOS)
    out = Image.new("RGBA", (rw, rh), (0, 0, 0, 0))
    glow = fill_from(mask.filter(ImageFilter.GaussianBlur(10)).point(lambda v: int(v * 0.55)), (246, 214, 140))
    out.alpha_composite(glow)
    gold = grad_img(rw, rh, G_RIB, 120).convert("RGBA")
    gold.putalpha(mask)
    out.alpha_composite(gold)
    return out, pad


@lru_cache(None)
def base_bg():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt(((xx - 540) / 950) ** 2 + ((yy - 820) / 1350) ** 2)
    d = np.clip(d, 0, 1) ** 1.5
    c0 = np.array([252, 246, 240], np.float32)
    c1 = np.array([236, 220, 211], np.float32)
    img = c0 * (1 - d[..., None]) + c1 * d[..., None]
    rng = np.random.default_rng(7)
    img += rng.normal(0, 1.6, img.shape)
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")


@lru_cache(None)
def particle(size):
    m = Image.new("L", (size * 3, size * 3), 0)
    ImageDraw.Draw(m).ellipse([size, size, size * 2, size * 2], fill=255)
    m = m.filter(ImageFilter.GaussianBlur(size * 0.45))
    return fill_from(m, (232, 196, 112))


PARTS = [(np.random.default_rng(3).random(), np.random.default_rng(100 + i).random(4)) for i in range(18)]


def draw_bg(t, ribbon_alpha=1.0):
    c = base_bg().copy()
    rib, pad = ribbons()
    if ribbon_alpha > 0:
        dx = 16 * math.sin(t * 0.45)
        dy = 12 * math.cos(t * 0.38)
        comp(c, fade(rib, ribbon_alpha) if ribbon_alpha < 1 else rib, -pad + dx, -pad + dy)
    for i, (_, r) in enumerate(PARTS):
        size = int(10 + r[0] * 22)
        x = (r[1] * W + 30 * math.sin(t * 0.6 + i)) % W
        y = (r[2] * H - t * (18 + 30 * r[3])) % H
        a = 0.25 + 0.35 * (0.5 + 0.5 * math.sin(t * 1.3 + i * 2.1))
        put(c, particle(size), x, y, alpha=a)
    return c


@lru_cache(None)
def light_sweep():
    w, h = 520, 2800
    xs = np.linspace(-1, 1, w)
    prof = np.exp(-(xs / 0.35) ** 2)
    a = np.tile((prof * 150).astype(np.uint8), (h, 1))
    im = Image.new("RGBA", (w, h), (255, 250, 236, 0))
    im.putalpha(Image.fromarray(a))
    return im.rotate(-24, Image.BICUBIC, expand=True)


# ---------------------------------------------------------------- tela do app (card)
CROP_Y0, CROP_Y1 = 650, 2195
CW, CH = 1206, CROP_Y1 - CROP_Y0
S0 = 960 / CW
TARGET = (540, 900)


@lru_cache(None)
def card_mask():
    return rr_mask(CW, CH, 46)


@lru_cache(None)
def card_border():
    outer = rr_mask(CW, CH, 46)
    inner = Image.new("L", (CW, CH), 0)
    inner.paste(rr_mask(CW - 14, CH - 14, 40), (7, 7))
    ring = Image.fromarray(np.clip(np.asarray(outer, np.int16) - np.asarray(inner, np.int16), 0, 255).astype(np.uint8))
    return fill_from(ring, "goldfill")


@lru_cache(None)
def card_shadow():
    pad = 160
    m = Image.new("L", (CW + 2 * pad, CH + 2 * pad), 0)
    m.paste(card_mask(), (pad, pad + 40))
    m = m.filter(ImageFilter.GaussianBlur(48)).point(lambda v: int(v * 0.42))
    sh = Image.new("RGBA", m.size, (104, 66, 22, 0))
    sh.putalpha(m)
    return sh, pad


@lru_cache(maxsize=6)
def card_frame(idx):
    im = Image.open(os.path.join(SRC, f"{idx:04d}.jpg")).convert("RGB").crop((0, CROP_Y0, CW, CROP_Y1)).convert("RGBA")
    im.putalpha(card_mask())
    im.alpha_composite(card_border())
    return im


NSRC = None


def card_at(ts):
    idx = int(round(clamp(ts, 0, 99) * 30)) + 1
    return card_frame(max(1, min(idx, NSRC)))


def affine_draw(canvas, img, fx, fy, s, tx, ty, off=(0, 0)):
    """Desenha img (coords de origem) com escala s, levando o ponto (fx,fy) para (tx,ty) no canvas."""
    ox, oy = off
    data = (1 / s, 0, fx + ox - tx / s, 0, 1 / s, fy + oy - ty / s)
    layer = img.transform((W, H), Image.AFFINE, data, resample=Image.BICUBIC, fillcolor=(0, 0, 0, 0))
    canvas.alpha_composite(layer)


def src_to_canvas(x, y, cam):
    fx, fy, s, tx, ty = cam
    return (x - fx) * s + tx, (y - fy) * s + ty


# ---------------------------------------------------------------- legendas
CAPTION_SPLIT = [2, 2, 3, 2, 3, 3, 3, 2, 2, 3, 3, 3, 2, 3, 3, 2, 4, 3, 2]


def build_captions():
    t0, t1 = TL.T["E1"], TL.T["Iout"]
    ws = [w for w in TL.words if t0 - 0.05 <= w[0] < t1]
    chunks, k = [], 0
    for n in CAPTION_SPLIT:
        chunks.append(ws[k:k + n])
        k += n
    if k < len(ws):
        chunks.append(ws[k:])
    chunks = [c for c in chunks if c]
    out = []
    for k, ch in enumerate(chunks):
        start = ch[0][0]
        end = chunks[k + 1][0][0] if k + 1 < len(chunks) else min(t1, ch[-1][0] + ch[-1][1] + 0.4)
        end = min(end, ch[-1][0] + ch[-1][1] + 0.7)
        out.append((start, end, ch))
    return out


CAPS = None


def draw_captions(c, t, y=1712):
    for start, end, ch in CAPS:
        if not (start <= t < end):
            continue
        p = prog(t, start, 0.16)
        sc = lerp(0.82, 1.0, e_back(p))
        imgs = [text_img(w.upper(), "ExtraBold", 74, "esp", 0, 9, CREAM) for _, _, w in ch]
        gap = 22
        tw = sum(i.width for i in imgs) + gap * (len(imgs) - 1)
        hh = max(i.height for i in imgs)
        layer = Image.new("RGBA", (tw + 60, hh + 50), (0, 0, 0, 0))
        x = 30
        for (wt, wd, _), im in zip(ch, imgs):
            if wt <= t < wt + max(wd, 0.18) + 0.12:
                hl = fill_from(rr_mask(im.width + 14, im.height + 6, 18), "goldfill")
                layer.alpha_composite(hl, (x - 7, (layer.height - im.height) // 2 - 3))
            layer.alpha_composite(im, (x, (layer.height - im.height) // 2))
            x += im.width + gap
        put(c, layer, 540, y, scale=sc, alpha=min(1, p * 2))
        break


# ---------------------------------------------------------------- cenas
def scene_hook(c, t):
    a = TL.at
    p = prog(t, 0.0, 0.38)
    put(c, text_img("EM", "SemiBold", 62, "goldd", 18), 540, 430, alpha=0.35 + 0.65 * prog(t, 0.1, 0.25))
    put(c, text_img("2027", "Black", 340, "gold", 0, 0, CREAM, 14), 540, 640,
        scale=lerp(1.18, 1.0, e_expo(p)) * (1 + 0.015 * math.sin(t * 2)))
    ts = a("sua") - 0.06
    if t >= ts:
        p = e_out(prog(t, ts, 0.38))
        put(c, text_img("SUA MARGEM", "ExtraBold", 118, "esp"), 540, 945 + (1 - p) * 70, alpha=p)
    tp = a("pode") - 0.04
    if t >= tp:
        p = e_out(prog(t, tp, 0.3))
        put(c, text_img("PODE", "ExtraBold", 118, "esp"), 540, 1080 + (1 - p) * 60, alpha=p)
    te = a("encolher") - 0.02
    if t >= te:
        p = prog(t, te, 0.3)
        sq = lerp(1.0, 0.6, e_io(prog(t, te + 0.25, 0.75)))
        put(c, text_img("ENCOLHER", "Black", 150, "red"), 540, 1232, scale=lerp(1.35, 1, e_back(p)), sx=sq, alpha=clamp(p * 3))
        # setinhas apertando
        if t >= te + 0.25:
            pa = prog(t, te + 0.25, 0.3)
            gapx = 455 * sq + 40
            put(c, arrow_img(70, "red"), 540 - gapx - 10, 1232, alpha=pa)
            put(c, arrow_img(70, "red"), 540 + gapx + 10, 1232, alpha=pa, rot=180)
    tv = a("e", 1) - 0.02
    if t >= tv:
        words = [("e", a("e", 1)), ("você", a("você", 1)), ("nem", a("nem")), ("vai", a("vai")), ("perceber...", a("perceber"))]
        imgs = []
        for w, wt in words:
            if t >= wt - 0.02:
                imgs.append((w, prog(t, wt - 0.02, 0.18)))
        if imgs:
            full = text_img("e você nem vai perceber...", "SemiBold", 62, "soft")
            x = 540 - full.width / 2
            for w, pp in imgs:
                im = text_img(w, "SemiBold", 62, "soft")
                put(c, im, x + im.width / 2, 1430 + (1 - e_out(pp)) * 30, alpha=pp)
                x += im.width + font("SemiBold", 62).getlength(" ")


def chip(text, w, h, style="gold", tsize=140, tag=None):
    key = (text, w, h, style, tsize, tag)
    if key in _chip_cache:
        return _chip_cache[key]
    if style == "gold":
        base = panel(w, h, 44, border=False, fill_style="goldfill").copy()
        t = text_img(text, "Black", tsize, "esp")
    else:
        base = panel(w, h, 44, border=True, fill=PAPER).copy()
        t = text_img(text, "Black", tsize, "esp")
    base.alpha_composite(t, ((base.width - t.width) // 2, (base.height - t.height) // 2 + 4))
    if tag:
        tg = pill(tag, "Bold", 26, "goldd", PAPER, 18, 8, 3)
        base.alpha_composite(tg, (base.width - 70 - tg.width + 10, 70 - tg.height // 2 + 4))
    _chip_cache[key] = base
    return base


_chip_cache = {}


def scene_taxes(c, t):
    a = TL.at
    tc = a("chegam") - 0.05
    if t >= tc:
        p = e_out(prog(t, tc, 0.3))
        put(c, text_img("CHEGAM", "Bold", 56, "goldd", 16), 540, 470 + (1 - p) * 30, alpha=p)
    for word, x in (("ibs", 300), ("cbs", 780)):
        tw = a(word) - 0.03
        if t >= tw:
            p = prog(t, tw, 0.32)
            put(c, chip(word.upper(), 420, 250, "gold", 132, "NOVO"), x, 720, scale=lerp(0.4, 1, e_back(p)), alpha=clamp(p * 3))
    tsai = a("pis") - 0.3
    if t >= tsai:
        p = e_out(prog(t, tsai, 0.3))
        put(c, text_img("SAEM", "Bold", 56, "goldd", 16), 540, 1015 + (1 - p) * 30, alpha=p)
    for word, x, k in (("pis", 300, 0), ("cofins", 780, 1)):
        tw = a(word) - 0.03
        if t < tw:
            continue
        p = prog(t, tw, 0.3)
        tstrike = a("deixam") + 0.05 + 0.2 * k
        ps = e_out(prog(t, tstrike, 0.25))
        dim = lerp(1, 0.5, prog(t, tstrike + 0.2, 0.3))
        im = chip(word.upper(), 420, 220, "paper", 110 if word == "pis" else 92).copy()
        if ps > 0:
            d = ImageDraw.Draw(im)
            x0, y0 = 70 + 30, im.height // 2 + 4
            d.line([(x0, y0), (x0 + (im.width - 200) * ps, y0)], fill=RED + (255,), width=12)
        put(c, im, x, 1245, scale=lerp(0.4, 1, e_back(p)) * lerp(1, 0.95, prog(t, tstrike, 0.3)), alpha=clamp(p * 3) * dim)
    tx = a("existir") - 0.03
    if t >= tx:
        p = prog(t, tx, 0.2)
        put(c, stamp("EXTINTOS", 84), 540, 1500, scale=lerp(1.9, 1, e_out(p)), alpha=clamp(p * 3), rot=6)


@lru_cache(None)
def stamp(text, size):
    t = text_img(text, "Black", size, "red", 10)
    w, h = t.width + 80, t.height + 40
    im = Image.new("RGBA", (w + 20, h + 20), (0, 0, 0, 0))
    m = rr_mask(w, h, 22)
    inner = Image.new("L", (w, h), 0)
    inner.paste(rr_mask(w - 16, h - 16, 16), (8, 8))
    ring = Image.fromarray(np.clip(np.asarray(m, np.int16) - np.asarray(inner, np.int16), 0, 255).astype(np.uint8))
    bgp = fill_from(inner.point(lambda v: int(v * 0.85)), (255, 248, 242))
    im.alpha_composite(bgp, (10, 10))
    im.alpha_composite(fill_from(ring, "red"), (10, 10))
    im.alpha_composite(t, ((im.width - t.width) // 2, (im.height - t.height) // 2))
    return im


def scene_price(c, t):
    a = TL.at
    t0 = TL.T["C"] + 0.05
    p = e_out(prog(t, t0, 0.35))
    put(c, text_img("O PREÇO QUE", "SemiBold", 64, "soft", 6), 540, 470 + (1 - p) * 30, alpha=p)
    put(c, text_img("FUNCIONA HOJE", "ExtraBold", 100, "esp"), 540, 565 + (1 - p) * 30, alpha=p)
    tshake = a("não", 1) - 0.05
    shake = 0
    if tshake <= t < tshake + 0.45:
        shake = 16 * math.sin((t - tshake) * 70) * (1 - prog(t, tshake, 0.45))
    tf = a("fechar") + 0.08
    base = panel(860, 470, 46).copy()
    lab = pill("HOJE" if t < tf else "2027", "Bold", 36, "esp" if t < tf else "paper", "goldfill" if t < tf else "red", 30, 12, 4)
    base.alpha_composite(lab, (base.width // 2 - lab.width // 2, 70 + 40))
    val = text_img("R$ 1.570,00", "ExtraBold", 136, "esp")
    base.alpha_composite(val, (base.width // 2 - val.width // 2, 70 + 190))
    put(c, base, 540 + shake, 950, scale=lerp(0.7, 1, e_back(prog(t, t0 + 0.05, 0.4))), alpha=clamp(prog(t, t0, 0.2)), rot=shake * 0.15)
    if t >= tf:
        ps = prog(t, tf, 0.2)
        put(c, stamp("NÃO FECHA", 96), 560, 1000, scale=lerp(2.0, 1, e_out(ps)), alpha=clamp(ps * 3), rot=8)
    tc = a("conta") - 0.08
    if t >= tc:
        pc = e_out(prog(t, tc, 0.32))
        put(c, text_img("A CONTA AMANHÃ", "ExtraBold", 92, "gold", 0, 0, CREAM, 8), 540, 1385 + (1 - pc) * 40, alpha=pc)


def scene_reveal(c, t):
    a = TL.at
    T = TL.T
    t0 = T["D"]
    tm = a("precificação") - 0.3
    tcard = T["card"]
    logo = logo_feather()
    pin = prog(t, t0, 0.35)
    pm = e_io(prog(t, tm, 0.45))
    pout = e_in(prog(t, tcard, 0.4))
    scale = lerp(lerp(0.78, 0.84, prog(t, t0, 1.6)), 0.46, pm)
    cy = lerp(880, 520, pm) - 300 * pout
    put(c, logo, 540, cy, scale=scale * lerp(1.06, 1, e_out(pin)), alpha=clamp(pin * 1.5) * (1 - pout))
    tp = a("precificação") - 0.04
    if t >= tp:
        p = e_out(prog(t, tp, 0.38))
        al = p * (1 - pout)
        put(c, text_img("Precificação", "ExtraBold", 118, "gold", 0, 0, CREAM, 10), 540, 895 + (1 - p) * 50 - 300 * pout, alpha=al)
        p2 = e_out(prog(t, a("na") - 0.04, 0.35))
        put(c, text_img("na Reforma", "ExtraBold", 118, "esp"), 540, 1030 + (1 - p2) * 50 - 300 * pout, alpha=p2 * (1 - pout))
    tb = a("criou") + 0.1
    if t >= tb:
        p = prog(t, tb, 0.3)
        put(c, retri_badge(), 540, 1300 - 300 * pout, scale=lerp(0.3, 0.42, e_back(p)), alpha=clamp(p * 3) * (1 - pout))


@lru_cache(None)
def logo_feather():
    return Image.open(os.path.join(ASSETS, "logo_feather.png")).convert("RGBA")


@lru_cache(None)
def retri_badge():
    b = Image.open(os.path.join(ASSETS, "retri_badge.png")).convert("RGBA")
    pad = 50
    out = Image.new("RGBA", (b.width + 2 * pad, b.height + 2 * pad), (0, 0, 0, 0))
    m = Image.new("L", out.size, 0)
    m.paste(b.getchannel("A"), (pad, pad + 18))
    sh = Image.new("RGBA", out.size, (90, 58, 20, 0))
    sh.putalpha(m.filter(ImageFilter.GaussianBlur(22)).point(lambda v: int(v * 0.35)))
    out.alpha_composite(sh)
    ring = fill_from(rr_mask(b.width + 12, b.height + 12, 66), "goldfill")
    out.alpha_composite(ring, (pad - 6, pad - 6))
    out.alpha_composite(b, (pad, pad))
    return out


@lru_cache(None)
def top_band():
    a = np.clip(np.linspace(1.15, 0, 250), 0, 1) ** 1.3 * 245
    band = Image.new("RGBA", (W, 250), (250, 243, 236, 0))
    band.putalpha(Image.fromarray(np.tile(a.astype(np.uint8)[:, None], (1, W))))
    return band


@lru_cache(None)
def header_pill():
    rt = pill("ReTri", "Bold", 34, "esp", "goldfill", 22, 8, 1)
    tx = text_img("Precificação na Reforma", "SemiBold", 36, "esp")
    inner = hstack([rt, tx], 18)
    w, h = inner.width + 40, inner.height + 26
    base = panel(w, h, h // 2, border=True, bw=3, shadow=False, fill=PAPER).copy()
    base.alpha_composite(inner, ((base.width - inner.width) // 2, (base.height - inner.height) // 2))
    return base


# --- câmera da tela do app
def cam_state(t):
    T, a = TL.T, TL.at
    keys = [
        (T["E1"], 1.6, (603, 772, 1.06)),
        (T["E2"], 0.45, (605, 1060, 1.22)),
        (a("hoje", 2) - 0.2, 0.9, (605, 1060, 1.30)),
        (T["F1"], 0.45, (605, 808, 1.25)),
        (a("crédito") - 0.15, 0.35, (850, 808, 1.62)),
        (T["F2"], 0.45, (605, 995, 1.25)),
        (a("imposto") - 0.12, 0.35, (850, 995, 1.62)),
        (T["F3"], 0.45, (605, 868, 1.25)),
        (a("margem", 2) - 0.1, 0.5, (605, 845, 1.36)),
        (T["G"], 0.45, (605, 1258, 1.28)),
        (a("exato") - 0.12, 0.4, (605, 1235, 1.48)),
        (T["H"], 0.5, (605, 905, 1.12)),
        (a("2032") - 0.2, 0.6, (605, 905, 1.18)),
    ]
    st = (603, 772, 1.0)
    for k0, d, s in keys:
        if t < k0:
            break
        p = e_io(prog(t, k0, d))
        st = tuple(lerp(x, y, p) for x, y in zip(st, s))
    return st


def src_time(t):
    T, a = TL.T, TL.at
    segs = [
        (T["card"] - 0.3, T["E2"], 0.0, 3.4),
        (T["E2"], T["E2"] + 0.45, 5.05, 5.5),
        (T["E2"] + 0.45, T["F1"], 5.5, 5.5),
        (T["F1"], T["F2"], 9.0, 9.0),
        (T["F2"], T["F3"], 15.0, 15.0),
        (T["F3"], T["H"], 19.0, 19.0),
        (T["H"], T["H"] + 1.0, 22.0, 23.0),
        (T["H"] + 1.0, 99, 23.0, 23.0),
    ]
    for t0, t1, s0, s1 in segs:
        if t0 <= t < t1:
            return lerp(s0, s1, (t - t0) / (t1 - t0))
    return 0.0


HL = {  # caixas de destaque (coords da tela recortada)
    "E2": (95, 798, 1115, 1024),
    "F1": (95, 652, 1115, 964),
    "F2": (100, 824, 1110, 1166),
    "F3": (92, 676, 1118, 1062),
    "G": (92, 1092, 1118, 1424),
    "H": (92, 532, 1118, 1292),
}


def draw_highlight(c, box, cam, p):
    if p <= 0:
        return
    x0, y0 = src_to_canvas(box[0], box[1], cam)
    x1, y1 = src_to_canvas(box[2], box[3], cam)
    grow = lerp(30, 0, e_out(p))
    x0, y0, x1, y1 = x0 - grow, y0 - grow, x1 + grow, y1 + grow
    w, h = int(x1 - x0), int(y1 - y0)
    if w < 10 or h < 10:
        return
    pad = 30
    ss = 2
    m = Image.new("L", ((w + 2 * pad) * ss, (h + 2 * pad) * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle([pad * ss, pad * ss, (pad + w) * ss, (pad + h) * ss], radius=34 * ss, outline=255, width=8 * ss)
    m = m.resize((w + 2 * pad, h + 2 * pad), Image.LANCZOS)
    layer = fill_from(m.filter(ImageFilter.GaussianBlur(9)), (240, 200, 110))
    layer.alpha_composite(fill_from(m, "goldfill"))
    comp(c, fade(layer, clamp(p * 2)), x0 - pad, y0 - pad)


def stat(label, value_img, w=840):
    key = (label, w, value_img.height)
    base = _stat_cache.get(key)
    if base is None:
        h = value_img.height + 120
        base = panel(w, h, 40).copy()
        lab = text_img(label, "Bold", 32, "goldd", 5)
        base.alpha_composite(lab, ((base.width - lab.width) // 2, 70 + 26))
        _stat_cache[key] = base
    out = base.copy()
    out.alpha_composite(value_img, ((out.width - value_img.width) // 2, 70 + 80))
    return out


_stat_cache = {}


def brl(v):
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return "R$ " + s


def pct(v):
    return f"{v:.1f}".replace(".", ",") + "%"


def callouts(c, t):
    a, T = TL.at, TL.T
    Y = 1440

    def show(t0, t1, img, y=Y):
        if t0 <= t < t1:
            p = prog(t, t0, 0.32)
            q = prog(t, t1 - 0.18, 0.18)
            put(c, img, 540, y, scale=lerp(0.55, 1, e_back(p)) * lerp(1, 0.9, q), alpha=clamp(p * 3) * (1 - q))

    # nota por nota
    tn = a("nota", 1) - 0.05
    show(tn, T["F1"], pill("NOTA POR NOTA", "Black", 52, "esp", "goldfill", 44, 18, 4), 1440)
    # crédito
    tcr = a("volta") - 0.05
    v = hstack([text_img("+ R$ 62,53", "ExtraBold", 104, "gold")], 0)
    show(tcr, T["F2"], stat("CRÉDITO A MAIS EM 2027", v))
    # imposto
    ti = a("imposto") - 0.05
    v = hstack([text_img("20,0%", "ExtraBold", 104, "esp"), arrow_img(70, "soft"), text_img("25,4%", "ExtraBold", 104, "red")], 22)
    show(ti, T["F3"], stat("IMPOSTO SOBRE O PREÇO", v))
    # margem (contagem)
    tm = a("sobra") - 0.05
    if tm <= t < T["G"] + 0.2:
        pv = e_io(prog(t, tm + 0.15, 0.55))
        v = hstack([text_img("40,7%", "ExtraBold", 104, "esp"), arrow_img(70, "soft"), text_img(pct(lerp(40.7, 39.3, pv)), "ExtraBold", 104, "red")], 22)
        show(tm, T["G"] + 0.2, stat("MARGEM DESTA OPERAÇÃO", v))
    # preço para manter a margem
    te = a("exato") - 0.05
    if te <= t < T["H"]:
        pv = e_out(prog(t, te + 0.1, 0.6))
        v = text_img(brl(lerp(1570.00, 1599.78, pv)), "Black", 118, "gold", 0, 0, CREAM, 0)
        show(te, T["H"], stat("PREÇO PARA MANTER A MARGEM", v))
        tsp = te + 0.55
        if t >= tsp:
            for k, (dx, dy, sz) in enumerate(((-380, -120, 70), (390, -90, 54), (-300, 120, 46), (350, 130, 64))):
                pp = prog(t, tsp + k * 0.07, 0.45)
                if 0 < pp < 1:
                    put(c, star_img(sz), 540 + dx, Y + dy, scale=math.sin(pp * math.pi) * 1.1, rot=pp * 90)
    # ano a ano
    ty = a("ano", 1) - 0.05
    if ty <= t < T["Iout"]:
        py = prog(t, ty + 0.25, a("2032") - ty - 0.25)
        yr = int(round(lerp(2026, 2032, e_io(py))))
        v = hstack([text_img("2026", "ExtraBold", 104, "esp"), arrow_img(70, "soft"), text_img(str(yr), "ExtraBold", 104, "gold")], 22)
        show(ty, T["Iout"] - 0.05, stat("SIMULAÇÃO ANO A ANO", v))


def scene_demo(c, t):
    T = TL.T
    tcard = T["card"]
    pin = e_out(prog(t, tcard, 0.6))
    pout = e_in(prog(t, T["Iout"] - 0.32, 0.36))
    fx, fy, z = cam_state(t)
    float_y = 6 * math.sin(t * 1.4)
    s = S0 * z * lerp(1, 0.8, pout)
    tx, ty = TARGET[0], TARGET[1] + (1 - pin) * 1500 + pout * 1600 + float_y
    cam = (fx, fy, s, tx, ty)
    sh, pad = card_shadow()
    affine_draw(c, sh, fx + pad, fy + pad, s, tx, ty)
    affine_draw(c, card_at(src_time(t)), fx, fy, s, tx, ty)
    for key, t0, t1 in (("E2", T["E2"] + 0.5, T["F1"]), ("F1", T["F1"] + 0.35, T["F2"]), ("F2", T["F2"] + 0.35, T["F3"]),
                        ("F3", T["F3"] + 0.35, T["G"]), ("G", T["G"] + 0.4, T["H"]), ("H", T["H"] + 0.45, T["Iout"] - 0.3)):
        if t0 <= t < t1:
            draw_highlight(c, HL[key], cam, prog(t, t0, 0.3) * (1 - prog(t, t1 - 0.12, 0.12)))
    callouts(c, t)
    hp = e_out(prog(t, tcard + 0.35, 0.4)) * (1 - pout)
    if hp > 0:
        comp(c, fade(top_band(), hp), 0, 0)
    put(c, header_pill(), 540, 128 - (1 - hp) * 40, alpha=hp)
    if t < T["Iout"] - 0.05:
        draw_captions(c, t)


def clock_img(t):
    s, ss = 300, 2
    m = Image.new("L", (s * ss, s * ss), 0)
    d = ImageDraw.Draw(m)
    c0 = s * ss / 2
    d.ellipse([14, 14, s * ss - 14, s * ss - 14], outline=255, width=16 * ss)
    for k in range(12):
        ang = k * math.pi / 6
        r0, r1 = c0 * 0.70, c0 * 0.80
        d.line([(c0 + r0 * math.sin(ang), c0 - r0 * math.cos(ang)), (c0 + r1 * math.sin(ang), c0 - r1 * math.cos(ang))], fill=255, width=6 * ss)
    for ang, ln, wd in ((t * 7.0, 0.62, 9), (t * 0.6, 0.42, 12)):
        d.line([(c0, c0), (c0 + c0 * ln * math.sin(ang), c0 - c0 * ln * math.cos(ang))], fill=255, width=wd * ss)
    d.ellipse([c0 - 14 * ss, c0 - 14 * ss, c0 + 14 * ss, c0 + 14 * ss], fill=255)
    m = m.resize((s, s), Image.LANCZOS)
    out = fill_from(m.filter(ImageFilter.GaussianBlur(8)).point(lambda v: int(v * 0.5)), (240, 200, 110))
    out.alpha_composite(fill_from(m, "goldfill"))
    return out


def scene_wait(c, t):
    a = TL.at
    tn = a("não", 2) - 0.03
    if t >= tn - 0.15:
        pc = prog(t, tn - 0.15, 0.35)
        put(c, clock_img(t - tn), 540, 560, scale=lerp(0.4, 1, e_back(pc)) * (1 + 0.04 * bump(t, tn, 0.3)), alpha=clamp(pc * 3))
    if t >= tn:
        p = prog(t, tn, 0.24)
        put(c, text_img("NÃO ESPERE", "Black", 150, "esp", 0, 0, CREAM, 10), 540, 880, scale=lerp(1.8, 1, e_out(p)), alpha=clamp(p * 3))
    tr = a("reforma", 2) - 0.2
    if t >= tr:
        p = e_out(prog(t, tr, 0.35))
        put(c, text_img("a Reforma chegar", "ExtraBold", 104, "gold", 0, 0, CREAM, 8), 540, 1050 + (1 - p) * 50, alpha=p)
        # sublinhado dourado
        pl = e_out(prog(t, tr + 0.2, 0.4))
        if pl > 0:
            bar = fill_from(rr_mask(max(2, int(760 * pl)), 12, 6), "goldfill")
            put(c, bar, 540, 1140)
    td = a("descobrir") - 0.12
    if t >= td:
        p = e_out(prog(t, td, 0.3))
        put(c, text_img("pra descobrir.", "SemiBold", 76, "soft"), 540, 1235 + (1 - p) * 40, alpha=p)


def scene_cta(c, t):
    a, T = TL.at, TL.T
    t0 = T["J"]
    p = e_out(prog(t, t0 + 0.2, 0.6))
    put(c, logo_feather(), 540, 560 + (1 - p) * 40, scale=0.66 * lerp(0.92, 1, p) * (1 + 0.012 * math.sin(t * 1.5)), alpha=clamp(p * 1.4))
    tf = a("faça") - 0.05
    if t >= tf:
        pp = e_out(prog(t, tf, 0.32))
        put(c, text_img("Faça o diagnóstico", "Bold", 70, "esp"), 540, 1060 + (1 - pp) * 40, alpha=pp)
    tr = a("radar") - 0.06
    if t >= tr:
        pp = prog(t, tr, 0.35)
        put(c, text_img("RADAR ARAMATTI", "Black", 90, "gold", 3, 0, CREAM, 8), 540, 1168, scale=lerp(1.4, 1, e_out(pp)), alpha=clamp(pp * 3))
    tu = a("aramatti", 3) - 0.08
    if t >= tu:
        pp = prog(t, tu, 0.35)
        # anéis de radar pulsando atrás do botão
        for k in range(3):
            ph = ((t - tu) * 0.8 + k / 3) % 1.0
            put(c, ring_img(), 540, 1385, scale=lerp(0.55, 1.35, ph), alpha=(1 - ph) * 0.55 * clamp(pp * 2))
        btn = pill("aramatti.com.br", "ExtraBold", 80, "esp", "goldfill", 70, 30, 1)
        pulse = 1 + 0.03 * math.sin((t - tu) * 5.5)
        put(c, btn, 540, 1385, scale=lerp(0.5, 1, e_back(pp)) * pulse, alpha=clamp(pp * 3))
    for k, (word, label, x) in enumerate((("três", "CERCA DE 3 MINUTOS", 540), ("documentos", "SEM DOCUMENTOS", 540))):
        tw = a(word) - 0.15
        if t >= tw:
            pp = prog(t, tw, 0.32)
            im = hstack([check_img(48, "goldd"), text_img(label, "Bold", 44, "esp", 3)], 18)
            box = panel(im.width + 70, im.height + 36, (im.height + 36) // 2, border=True, bw=3, shadow=False).copy()
            box.alpha_composite(im, ((box.width - im.width) // 2, (box.height - im.height) // 2))
            put(c, box, x, 1610 + k * 125, scale=lerp(0.5, 1, e_back(pp)), alpha=clamp(pp * 3))


@lru_cache(None)
def insta_icon(s=116):
    ss = 4
    S = s * ss
    out = fill_from(rr_mask(s, s, int(s * 0.28)), "goldfill")
    m = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(m)
    pad, w = S * 0.2, int(S * 0.075)
    d.rounded_rectangle([pad, pad, S - pad, S - pad], radius=S * 0.17, outline=255, width=w)
    c, r = S / 2, S * 0.15
    d.ellipse([c - r, c - r, c + r, c + r], outline=255, width=w)
    rd, cx, cy = S * 0.04, S * 0.67, S * 0.33
    d.ellipse([cx - rd, cy - rd, cx + rd, cy + rd], fill=255)
    out.alpha_composite(fill_from(m.resize((s, s), Image.LANCZOS), "esp"))
    return out


@lru_cache(None)
def whats_icon(s=116):
    ss = 4
    S = s * ss
    out = fill_from(rr_mask(s, s, int(s * 0.28)), "goldfill")
    m = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(m)
    c, R, w = S / 2, S * 0.30, int(S * 0.07)
    d.ellipse([c - R, c - R, c + R, c + R], outline=255, width=w)
    d.polygon([(c - R * 0.86, c + R * 0.36), (c - R * 1.08, c + R * 1.08), (c - R * 0.36, c + R * 0.86)], fill=255)
    r2 = R * 0.50
    d.arc([c - r2, c - r2, c + r2, c + r2], start=55, end=215, fill=255, width=int(S * 0.08))
    for ang in (55, 215):
        ex, ey = c + r2 * math.cos(math.radians(ang)), c + r2 * math.sin(math.radians(ang))
        re = S * 0.065
        d.ellipse([ex - re, ey - re, ex + re, ey + re], fill=255)
    out.alpha_composite(fill_from(m.resize((s, s), Image.LANCZOS), "esp"))
    return out


@lru_cache(None)
def contact_btn(kind, label, value, w=880, h=184):
    base = panel(w, h, 46).copy()
    isz = 116
    ic = insta_icon(isz) if kind == "ig" else whats_icon(isz)
    base.alpha_composite(ic, (70 + 36, 70 + (h - isz) // 2))
    lab = text_img(label, "Bold", 30, "goldd", 5)
    val = text_img(value, "ExtraBold", 60, "esp")
    x = 70 + 36 + isz + 34
    top = 70 + (h - (lab.height + 14 + val.height)) // 2
    base.alpha_composite(lab, (x, top))
    base.alpha_composite(val, (x, top + lab.height + 14))
    return base


def scene_contact(c, t):
    a, T = TL.at, TL.T
    k = T["K"]
    p = e_out(prog(t, k + 0.1, 0.5))
    put(c, logo_feather(), 540, 330 + (1 - p) * 30, scale=0.40 * (1 + 0.012 * math.sin(t * 1.5)), alpha=p)
    te = a("entre") - 0.05
    if t >= te:
        pp = prog(t, te, 0.3)
        put(c, text_img("ENTRE EM CONTATO", "ExtraBold", 96, "esp"), 540, 690, scale=lerp(1.3, 1, e_out(pp)), alpha=clamp(pp * 3))
    for word, kind, lab, val, y in (("instagram", "ig", "INSTAGRAM", "@aramattisolucoes", 895),
                                    ("whatsapp", "wa", "WHATSAPP", "(67) 99664-6220", 1105)):
        tw = a(word) - 0.08
        if t >= tw:
            pp = prog(t, tw, 0.35)
            pulse = 1 + 0.016 * math.sin((t - tw) * 4.5 + (0 if kind == "ig" else 1.6))
            dx = (1 - e_out(pp)) * (-260 if kind == "ig" else 260)
            put(c, contact_btn(kind, lab, val), 540 + dx, y, scale=lerp(0.7, 1, e_back(pp)) * pulse, alpha=clamp(pp * 3))
    tp = a("para") - 0.05
    if t >= tp:
        pp = e_out(prog(t, tp, 0.35))
        put(c, text_img("para ter acesso ao nosso", "SemiBold", 54, "soft"), 540, 1320 + (1 - pp) * 30, alpha=pp)
    tac = a("acompanhamento") - 0.05
    if t >= tac:
        pp = prog(t, tac, 0.4)
        put(c, text_img("ACOMPANHAMENTO DA", "Black", 70, "gold", 2, 0, CREAM, 6), 540, 1425, scale=lerp(1.25, 1, e_out(pp)), alpha=clamp(pp * 3))
        pp2 = prog(t, a("reforma", 3) - 0.05, 0.4)
        put(c, text_img("REFORMA TRIBUTÁRIA", "Black", 70, "gold", 2, 0, CREAM, 6), 540, 1520, scale=lerp(1.25, 1, e_out(pp2)), alpha=clamp(pp2 * 3))
    put(c, text_img("aramatti.com.br", "Bold", 42, "goldd", 2), 540, 1745, alpha=p)


@lru_cache(None)
def ring_img():
    s = 900
    ss = 2
    m = Image.new("L", (s * ss, s * ss), 0)
    ImageDraw.Draw(m).ellipse([10, 10, s * ss - 10, s * ss - 10], outline=255, width=5 * ss)
    m = m.resize((s, s), Image.LANCZOS)
    return fill_from(m, GOLD)


def transform_layer(layer, scale=1.0, dx=0, dy=0, alpha=1.0, blur_x=0, blur_y=0):
    if blur_y > 1:
        arr = np.asarray(layer).astype(np.float32)
        n = 6
        acc = np.zeros_like(arr)
        for k in range(n):
            acc += np.roll(arr, int(blur_y * k / n), axis=0)
        layer = Image.fromarray((acc / n).astype(np.uint8), "RGBA")
    if blur_x > 1:
        arr = np.asarray(layer).astype(np.float32)
        n = 6
        acc = np.zeros_like(arr)
        for k in range(n):
            acc += np.roll(arr, int(blur_x * k / n), axis=1)
        layer = Image.fromarray((acc / n).astype(np.uint8), "RGBA")
    if abs(scale - 1) > 1e-3:
        nw, nh = int(W * scale), int(H * scale)
        layer = layer.resize((nw, nh), Image.BICUBIC)
        dx += (W - nw) / 2
        dy += (H - nh) / 2
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    comp(out, fade(layer, alpha), dx, dy)
    return out


# ---------------------------------------------------------------- quadro
def frame(i):
    t = i / FPS
    T, a = TL.T, TL.at
    c = draw_bg(t, ribbon_alpha=1.0)

    def layer(fn):
        L = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        fn(L, t)
        return L

    # gancho -> impostos: zoom atravessando
    if t < T["B"] + 0.3:
        tz = T["B"] - 0.16
        if t < tz:
            c.alpha_composite(layer(scene_hook))
        else:
            p = prog(t, tz, 0.3)
            c.alpha_composite(transform_layer(layer(scene_hook), scale=lerp(1, 2.2, e_in(p)), alpha=1 - p))
    if T["B"] - 0.05 <= t < T["C"] + 0.3:
        L = layer(scene_taxes)
        pin = prog(t, T["B"] - 0.05, 0.3)
        tw = T["C"] - 0.12
        pw = prog(t, tw, 0.3)
        if pw > 0:
            c.alpha_composite(transform_layer(L, dx=-e_in(pw) * W * 1.1, blur_x=60 * math.sin(pw * math.pi)))
        else:
            c.alpha_composite(transform_layer(L, scale=lerp(0.85, 1, e_out(pin)), alpha=clamp(pin * 2)) if pin < 1 else L)
    if T["C"] - 0.1 <= t < T["D"] + 0.05:
        L = layer(scene_price)
        pw = prog(t, T["C"] - 0.1, 0.32)
        if pw < 1:
            L = transform_layer(L, dx=(1 - e_out(pw)) * W * 1.1, blur_x=60 * math.sin(pw * math.pi))
        c.alpha_composite(L)
    if T["D"] <= t < T["card"] + 0.45:
        scene_reveal(c, t)
    if T["card"] - 0.05 <= t < T["Iout"] + 0.1:
        scene_demo(c, t)
    if T["Iout"] - 0.1 <= t < T["J"] + 0.1:
        L = layer(scene_wait)
        po = prog(t, T["J"] - 0.25, 0.3)
        c.alpha_composite(transform_layer(L, scale=lerp(1, 0.7, e_in(po)), alpha=1 - po) if po > 0 else L)
    if t >= T["J"] - 0.25:
        # cortina circular dourada -> creme
        tw = T["J"] - 0.25
        p1 = e_out(prog(t, tw, 0.3))
        p2 = e_out(prog(t, tw + 0.22, 0.32))
        if p2 < 1:
            m = Image.new("L", (W, H), 0)
            d = ImageDraw.Draw(m)
            R = 1200 * p1
            d.ellipse([540 - R, 960 - R, 540 + R, 960 + R], fill=255)
            gold = fill_from(m, "goldfill")
            c.alpha_composite(gold)
        if p2 > 0:
            m = Image.new("L", (W, H), 0)
            R = 1200 * p2
            ImageDraw.Draw(m).ellipse([540 - R, 960 - R, 540 + R, 960 + R], fill=255)
            nb = draw_bg(t)
            k = T["K"]
            if t < k + 0.45:
                po = prog(t, k, 0.4)
                if po > 0:
                    nb.alpha_composite(transform_layer(layer(scene_cta), dy=-e_in(po) * 700, alpha=1 - po, blur_y=50 * math.sin(po * math.pi)))
                else:
                    scene_cta(nb, t)
            if t >= k + 0.05:
                pi_ = prog(t, k + 0.05, 0.45)
                L2 = layer(scene_contact)
                nb.alpha_composite(transform_layer(L2, dy=(1 - e_out(pi_)) * 700, alpha=clamp(pi_ * 2), blur_y=50 * math.sin(pi_ * math.pi)) if pi_ < 1 else L2)
            c.paste(nb, (0, 0), m)

    # luz que atravessa na revelação da marca e no final
    for ts_ in (T["D"] + 0.45, a("exato") + 0.5, T["J"] + 0.5, a("acompanhamento") + 0.15):
        ps = prog(t, ts_, 0.7)
        if 0 < ps < 1:
            sw = light_sweep()
            comp(c, sw, lerp(-sw.width, W, e_io(ps)), (H - sw.height) / 2)

    # flash na revelação
    fl = 1 - prog(t, T["D"], 0.35) if t >= T["D"] else 0
    if fl > 0:
        c.alpha_composite(Image.new("RGBA", (W, H), (255, 252, 246, int(255 * fl))))

    # barra de progresso
    pw = int(W * t / TL.dur)
    if pw > 2:
        c.alpha_composite(fill_from(Image.new("L", (pw, 8), 255), "goldfill"), (0, 0))

    # punch-in nos tempos fortes
    punch = 0
    for tp in (a("em 2027") + 0.05, a("ibs"), a("cbs"), a("existir"), a("fechar") + 0.1, T["D"], a("crédito"), a("imposto"),
               a("margem", 2), a("exato"), a("não", 2), a("aramatti", 3), a("instagram"), a("whatsapp")):
        punch = max(punch, bump(t, tp))
    out = c.convert("RGB")
    if punch > 0:
        s = 1 + 0.045 * punch
        nw, nh = int(W * s), int(H * s)
        out = out.resize((nw, nh), Image.BICUBIC).crop(((nw - W) // 2, (nh - H) // 2, (nw - W) // 2 + W, (nh - H) // 2 + H))
    return out


def init(build, src):
    global BUILD, SRC, TL, NSRC, CAPS
    BUILD, SRC = build, src
    TL = default_timeline(build)
    NSRC = len([f for f in os.listdir(src) if f.endswith(".jpg")])
    CAPS = build_captions()


def render_bytes(i):
    return frame(i).tobytes()


def main():
    build, src, out = sys.argv[1:4]
    args = sys.argv[4:]
    workers = 4
    only = None
    if "--workers" in args:
        workers = int(args[args.index("--workers") + 1])
    if "--frames" in args:
        only = [int(x) for x in args[args.index("--frames") + 1].split(",")]
    init(build, src)
    n = int(round(TL.dur * FPS))
    if only is not None:
        os.makedirs(out, exist_ok=True)
        for i in only:
            frame(i).save(os.path.join(out, f"f{i:04d}.png"))
        print("ok", only)
        return
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-c:v", "libx264", "-preset", "slow", "-crf", "17", "-pix_fmt", "yuv420p", "-profile:v", "high", "-movflags", "+faststart", out]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    with Pool(workers, initializer=init, initargs=(build, src)) as pool:
        for k, b in enumerate(pool.imap(render_bytes, range(n), chunksize=3)):
            ff.stdin.write(b)
            if k % 150 == 0:
                print(f"quadro {k}/{n}", flush=True)
    ff.stdin.close()
    ff.wait()
    print("vídeo:", out, n, "quadros")


if __name__ == "__main__":
    main()
