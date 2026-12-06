"""Behind The Badge – engine v2: cinematic diorama style.
python3 engine.py story.json out_dir [--stills]
Scene length = voice-over length ("audio_dur") when present, else word count x SPW.
"""
import json, math, os, subprocess, sys, wave, random, hashlib
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops

W, H, FPS = 1080, 1920, 30
FD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts") + "/"
BOLD, MED = FD + "Poppins-Bold.ttf", FD + "Poppins-Medium.ttf"
ORANGE, WHITE, GREY, RED, GOLD = (255, 106, 36), (255, 255, 255), (176, 182, 196), (232, 48, 52), (255, 196, 64)
SPW, LEAD, SS = 0.36, 0.22, 2
VLEAD, VTAIL = 0.12, 0.35
_fc = {}
def F(p, s):
    if (p, s) not in _fc: _fc[(p, s)] = ImageFont.truetype(p, s)
    return _fc[(p, s)]
def cl(x, a=0.0, b=1.0): return max(a, min(b, x))
def eo(t): return 1 - (1 - t) ** 3
def eio(t): return 3 * t * t - 2 * t * t * t
def bo(t, s=1.7): t -= 1; return t * t * ((s + 1) * t + s) + 1
def pr(t, a, b): return cl((t - a) / (b - a)) if b > a else float(t >= a)

# ------------------------------------------------------------ primitives
def vgrad(w, h, top, bot):
    a = np.linspace(0, 1, h)[:, None, None]
    arr = (np.array(top)[None, None, :] * (1 - a) + np.array(bot)[None, None, :] * a)
    return Image.fromarray(np.repeat(arr, w, axis=1).astype(np.uint8), "RGB")

def glow(r, col, strength=1.0):
    y, x = np.mgrid[-r:r, -r:r]
    d = np.sqrt(x * x + y * y) / r
    a = np.clip(1 - d, 0, 1) ** 2.2 * 255 * strength
    img = np.zeros((2 * r, 2 * r, 4), np.uint8)
    img[..., :3] = col; img[..., 3] = a.astype(np.uint8)
    return Image.fromarray(img, "RGBA")

def soft_ellipse(w, h, alpha=170, blur=30):
    pad = blur * 3
    im = Image.new("L", (w + 2 * pad, h + 2 * pad), 0)
    ImageDraw.Draw(im).ellipse([pad, pad, pad + w, pad + h], fill=alpha)
    im = im.filter(ImageFilter.GaussianBlur(blur))
    out = Image.new("RGBA", im.size, (0, 0, 0, 0)); out.putalpha(im)
    return out

def fill_poly_grad(img, pts, top, bot, y0, y1):
    """polygon filled with vertical gradient (pts in img coords)."""
    m = Image.new("L", img.size, 0); ImageDraw.Draw(m).polygon(pts, fill=255)
    g = np.zeros((img.size[1], img.size[0], 3), np.float32)
    a = np.clip((np.arange(img.size[1]) - y0) / max(1, y1 - y0), 0, 1)[:, None, None]
    g[:] = np.array(top) * (1 - a) + np.array(bot) * a
    gi = Image.fromarray(g.astype(np.uint8), "RGB").convert("RGBA")
    img.paste(gi, (0, 0), m)

def paste_c(dst, spr, cx, cy, alpha=1.0):
    if alpha <= 0.01: return
    if alpha < 1:
        spr = spr.copy(); spr.putalpha(spr.split()[3].point(lambda v: int(v * alpha)))
    dst.alpha_composite(spr, (int(cx - spr.width / 2), int(cy - spr.height / 2)))

def add_glow(dst, spr, cx, cy, alpha=1.0):
    """additive light"""
    x0, y0 = int(cx - spr.width / 2), int(cy - spr.height / 2)
    box = (max(0, x0), max(0, y0), min(dst.width, x0 + spr.width), min(dst.height, y0 + spr.height))
    if box[2] <= box[0] or box[3] <= box[1]: return
    region = dst.crop(box)
    s = spr.crop((box[0] - x0, box[1] - y0, box[2] - x0, box[3] - y0))
    a = np.asarray(s.split()[3], np.float32)[..., None] / 255 * alpha
    r = np.asarray(region, np.float32)
    r[..., :3] = np.minimum(255, r[..., :3] + np.asarray(s, np.float32)[..., :3] * a)
    dst.paste(Image.fromarray(r.astype(np.uint8), "RGBA"), box[:2])

def text_sprite(text, font, fill, stroke=0, shadow=True):
    tw = int(font.getlength(text)) + 40 + stroke * 2; th = int(font.size * 1.5) + stroke * 2
    L = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    if shadow:
        S = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
        ImageDraw.Draw(S).text((20 + stroke, stroke + 8), text, font=font, fill=(0, 0, 0, 170), stroke_width=stroke, stroke_fill=(0, 0, 0, 170))
        L.alpha_composite(S.filter(ImageFilter.GaussianBlur(8)))
    ImageDraw.Draw(L).text((20 + stroke, stroke), text, font=font, fill=fill + (255,), stroke_width=stroke, stroke_fill=(12, 12, 16, 255))
    return L

def ctext(img, cx, cy, text, font, fill, alpha=1.0, scale=1.0, stroke=0, shadow=True):
    if alpha <= 0.01 or not text: return
    L = text_sprite(text, font, fill, stroke, shadow)
    if abs(scale - 1) > 0.005: L = L.resize((max(1, int(L.width * scale)), max(1, int(L.height * scale))), Image.BICUBIC)
    paste_c(img, L, cx, cy, alpha)

def wrap(text, font, maxw):
    lines, cur = [], ""
    for w in text.split():
        s = (cur + " " + w).strip()
        if font.getlength(s) <= maxw: cur = s
        else: lines.append(cur); cur = w
    return lines + ([cur] if cur else [])

# ------------------------------------------------------------ sprites (drawn at SS x, downsampled = antialiased)
_cache = {}
def car_sprite(color, wheel_ang, scale=1.0):
    key = ("car", color, round(wheel_ang % (2 * math.pi / 5), 2), round(scale, 2))
    if key in _cache: return _cache[key]
    s = SS * scale; Wd, Hd = int(820 * s), int(330 * s)
    im = Image.new("RGBA", (Wd, Hd), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    P = lambda x, y: (x * s, y * s)
    body = [P(30, 230), P(36, 190), P(120, 170), P(260, 150), P(360, 92), P(500, 86), P(610, 140),
            P(760, 165), P(800, 200), P(795, 240), P(30, 245)]
    light = tuple(min(255, int(c * 1.35 + 30)) for c in color); dark = tuple(int(c * 0.45) for c in color)
    fill_poly_grad(im, body, light, dark, 90 * s, 245 * s)
    d.polygon([P(140, 176), P(260, 156), P(362, 100), P(500, 94), P(560, 126), P(360, 118), P(260, 168)], fill=(255, 255, 255, 70))
    win = [P(380, 106), P(495, 100), P(585, 145), P(330, 150)]
    fill_poly_grad(im, win, (70, 82, 105), (18, 20, 28), 100 * s, 150 * s)
    d.line([P(470, 104), P(430, 148)], fill=(200, 215, 240, 110), width=int(10 * s))
    d.line([P(495, 100), P(497, 150)], fill=dark + (255,), width=int(9 * s))
    d.line([P(60, 222), P(780, 222)], fill=dark + (200,), width=int(4 * s))
    d.polygon([P(760, 170), P(798, 190), P(790, 200), P(752, 186)], fill=(255, 240, 200, 255))
    d.polygon([P(32, 196), P(60, 192), P(58, 206), P(34, 210)], fill=(255, 40, 40, 255))
    for wx in (195, 640):
        cx, cy, R = wx * s, 240 * s, 72 * s
        d.ellipse([cx - R - 10 * s, cy - R - 14 * s, cx + R + 10 * s, cy + R], fill=(10, 10, 14, 255))
        d.ellipse([cx - R, cy - R, cx + R, cy + R], fill=(22, 22, 26, 255))
        r2 = R * 0.66
        d.ellipse([cx - r2, cy - r2, cx + r2, cy + r2], fill=(150, 156, 170, 255))
        d.ellipse([cx - r2 * .85, cy - r2 * .85, cx + r2 * .85, cy + r2 * .85], fill=(60, 64, 74, 255))
        for k in range(5):
            a = wheel_ang + k * 2 * math.pi / 5
            d.line([(cx, cy), (cx + r2 * .9 * math.cos(a), cy + r2 * .9 * math.sin(a))], fill=(210, 214, 224, 255), width=int(13 * s))
        d.ellipse([cx - 12 * s, cy - 12 * s, cx + 12 * s, cy + 12 * s], fill=(230, 232, 238, 255))
    im = im.resize((Wd // SS, Hd // SS), Image.LANCZOS)
    if len(_cache) > 400: _cache.clear()
    _cache[key] = im; return im

def oldcar_sprite(ang, scale=1.0):
    key = ("old", round(ang % (math.pi / 6), 2), round(scale, 2))
    if key in _cache: return _cache[key]
    s = SS * scale; Wd, Hd = int(700 * s), int(480 * s)
    im = Image.new("RGBA", (Wd, Hd), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    P = lambda x, y: (x * s, y * s)
    fill_poly_grad(im, [P(160, 250), P(520, 250), P(540, 300), P(150, 300)], (150, 100, 60), (80, 50, 28), 250 * s, 300 * s)
    fill_poly_grad(im, [P(200, 170), P(330, 170), P(330, 250), P(200, 250)], (120, 40, 40), (70, 20, 20), 170 * s, 250 * s)
    d.line([P(520, 250), P(600, 150)], fill=(40, 36, 34, 255), width=int(10 * s)); d.ellipse([*P(585, 135), *P(615, 165)], fill=(40, 36, 34, 255))
    d.rectangle([*P(380, 220), *P(470, 250)], fill=(90, 92, 100, 255))
    for (wx, wy, R, n) in ((230, 340, 120, 12), (560, 380, 80, 10)):
        cx, cy, r = wx * s, wy * s, R * s
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(30, 28, 28, 255), width=int(14 * s))
        for k in range(n):
            a = ang + k * 2 * math.pi / n
            d.line([(cx, cy), (cx + r * .92 * math.cos(a), cy + r * .92 * math.sin(a))], fill=(200, 170, 110, 255), width=int(6 * s))
        d.ellipse([cx - 14 * s, cy - 14 * s, cx + 14 * s, cy + 14 * s], fill=(60, 56, 54, 255))
    im = im.resize((Wd // SS, Hd // SS), Image.LANCZOS)
    _cache[key] = im; return im

def tractor_sprite(ang, scale=1.0):
    key = ("tr", round(ang % (math.pi / 4), 2), round(scale, 2))
    if key in _cache: return _cache[key]
    s = SS * scale; Wd, Hd = int(640 * s), int(520 * s)
    im = Image.new("RGBA", (Wd, Hd), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    P = lambda x, y: (x * s, y * s)
    fill_poly_grad(im, [P(150, 250), P(560, 250), P(600, 300), P(600, 360), P(150, 360)], (120, 200, 110), (36, 90, 40), 250 * s, 360 * s)
    fill_poly_grad(im, [P(300, 200), P(560, 200), P(560, 260), P(300, 260)], (130, 210, 120), (50, 110, 50), 200 * s, 260 * s)
    d.rectangle([*P(150, 60), *P(310, 250)], outline=(60, 130, 60, 255), width=int(20 * s))
    d.rectangle([*P(160, 70), *P(300, 240)], fill=(150, 200, 230, 60))
    d.rectangle([*P(450, 110), *P(475, 200)], fill=(50, 50, 56, 255))
    for (wx, wy, R) in ((230, 380, 130), (520, 420, 80)):
        cx, cy, r = wx * s, wy * s, R * s
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(24, 24, 28, 255))
        for k in range(16):
            a = ang + k * math.pi / 8
            d.line([(cx + r * .82 * math.cos(a), cy + r * .82 * math.sin(a)), (cx + r * math.cos(a), cy + r * math.sin(a))], fill=(50, 50, 58, 255), width=int(14 * s))
        d.ellipse([cx - r * .48, cy - r * .48, cx + r * .48, cy + r * .48], fill=(240, 196, 60, 255))
        d.ellipse([cx - r * .2, cy - r * .2, cx + r * .2, cy + r * .2], fill=(150, 110, 20, 255))
    im = im.resize((Wd // SS, Hd // SS), Image.LANCZOS)
    _cache[key] = im; return im

def gear_sprite(r, col=(200, 204, 216)):
    key = ("gear", r, col)
    if key in _cache: return _cache[key]
    R = r * SS; n = 2 * R + 20
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0)); c = n / 2
    pts = []
    for k in range(72):
        a = k * 2 * math.pi / 72; rr = R if (k // 3) % 2 == 0 else R * 0.82
        pts.append((c + rr * math.cos(a), c + rr * math.sin(a)))
    hi = tuple(min(255, v + 45) for v in col); lo = tuple(int(v * 0.5) for v in col)
    fill_poly_grad(im, pts, hi, lo, c - R, c + R)
    d = ImageDraw.Draw(im)
    d.ellipse([c - R * .6, c - R * .6, c + R * .6, c + R * .6], outline=lo + (255,), width=int(R * .06))
    d.ellipse([c - R * .3, c - R * .3, c + R * .3, c + R * .3], fill=(20, 21, 28, 255))
    im = im.resize((n // SS, n // SS), Image.LANCZOS)
    _cache[key] = im; return im

# ------------------------------------------------------------ backgrounds (static, per scene)
def bokeh_layer(seed, n, cols, rmin, rmax, blur):
    rnd = random.Random(seed)
    L = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(L)
    for _ in range(n):
        x, y, r = rnd.uniform(0, W), rnd.uniform(0, H * 0.75), rnd.uniform(rmin, rmax)
        c = rnd.choice(cols); d.ellipse([x - r, y - r, x + r, y + r], fill=c + (rnd.randint(30, 90),))
    return L.filter(ImageFilter.GaussianBlur(blur))

def stage_bg(seed, top=(12, 14, 22), bot=(32, 26, 30), spot=ORANGE, floor_y=1180):
    bg = vgrad(W, H, top, bot).convert("RGBA")
    bg.alpha_composite(bokeh_layer(seed, 26, [spot, (90, 120, 200), (255, 220, 160)], 18, 60, 14))
    add_glow(bg, glow(700, spot, 0.35), W / 2, floor_y - 300)
    fl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(fl).ellipse([W / 2 - 520, floor_y - 70, W / 2 + 520, floor_y + 90], fill=(255, 255, 255, 26))
    bg.alpha_composite(fl.filter(ImageFilter.GaussianBlur(20)))
    # spotlight cone
    cone = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(cone).polygon([(W / 2 - 90, 0), (W / 2 + 90, 0), (W / 2 + 560, floor_y + 40), (W / 2 - 560, floor_y + 40)], fill=spot + (22,))
    bg.alpha_composite(cone.filter(ImageFilter.GaussianBlur(40)))
    return bg

def hills_bg():
    bg = vgrad(W, H, (36, 30, 70), (255, 150, 80)).convert("RGBA")
    add_glow(bg, glow(380, (255, 210, 140), 0.9), W / 2, 1000)
    sun = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(sun).ellipse([W / 2 - 150, 850, W / 2 + 150, 1150], fill=(255, 226, 170, 255))
    bg.alpha_composite(sun)
    for k, (col, base, amp, blur) in enumerate((((120, 70, 90), 1100, 80, 3), ((80, 50, 70), 1250, 110, 1), ((44, 34, 50), 1420, 90, 0))):
        L = Image.new("RGBA", (W, H), (0, 0, 0, 0)); pts = [(0, H)]
        for x in range(0, W + 41, 40):
            pts.append((x, base - amp * (0.5 + 0.5 * math.sin(x / 170 + k * 2.1)) - 30 * math.sin(x / 61 + k)))
        pts.append((W, H)); ImageDraw.Draw(L).polygon(pts, fill=col + (255,))
        if blur: L = L.filter(ImageFilter.GaussianBlur(blur))
        bg.alpha_composite(L)
    # cypress trees
    d = ImageDraw.Draw(bg)
    for x, y, h in ((140, 1260, 170), (190, 1275, 120), (880, 1225, 190), (940, 1250, 130)):
        d.ellipse([x - 22, y - h, x + 22, y + 10], fill=(30, 24, 34, 255))
    return bg

# ------------------------------------------------------------ particles
def dust(img, t, seed=3, n=40, col=(255, 230, 190)):
    rnd = random.Random(seed)
    for _ in range(n):
        x0, y0, sp, r = rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(8, 30), rnd.uniform(2, 6)
        x = (x0 + sp * t) % W; y = (y0 - sp * 0.6 * t) % H
        a = int(60 + 60 * math.sin(t * 2 + x0))
        ImageDraw.Draw(img).ellipse([x - r, y - r, x + r, y + r], fill=col + (a,))

def sparks(img, t0, t, cx, cy, n=26, seed=5):
    if t < t0: return
    rnd = random.Random(seed); d = ImageDraw.Draw(img); dt = t - t0
    for _ in range(n):
        ang = rnd.uniform(-math.pi * 0.95, -math.pi * 0.05); sp = rnd.uniform(500, 1300)
        life = rnd.uniform(0.4, 0.9)
        if dt > life: continue
        x = cx + math.cos(ang) * sp * dt; y = cy + math.sin(ang) * sp * dt + 1400 * dt * dt
        vx, vy = math.cos(ang) * sp, math.sin(ang) * sp + 2800 * dt
        a = int(255 * (1 - dt / life))
        d.line([(x, y), (x - vx * 0.025, y - vy * 0.025)], fill=(255, 210, 120, a), width=5)

# ------------------------------------------------------------ scenes
class Ctx: pass

def scene_draw(sc, lt, dur, t, BG):
    v = sc["visual"]; img = BG[id(sc)].copy(); cx = W / 2
    flash = 0.0
    ff = scene_film(img, sc, v, lt, dur, t)
    if ff is not None:
        return img, ff
    f3 = scene_v3(img, sc, v, lt, dur, t)
    if f3 is not None:
        return img, f3
    if v == "faceoff":
        p1, p2 = eo(pr(lt, 0.0, 0.45)), eo(pr(lt, 0.15, 0.6))
        sh = soft_ellipse(380, 60); paste_c(img, sh, cx - 250 - 400 * (1 - p1), 1235); paste_c(img, sh, cx + 230 + 400 * (1 - p2), 1235)
        tr = tractor_sprite(t * 2, 0.62).transpose(Image.FLIP_LEFT_RIGHT)
        paste_c(img, tr, cx + 230 + 500 * (1 - p2), 1080)
        car = car_sprite((200, 24, 30), -t * 6, 0.55)
        paste_c(img, car, cx - 250 - 500 * (1 - p1), 1140)
        add_glow(img, glow(160, (255, 230, 170), 0.8), cx - 250 - 500 * (1 - p1) + 210, 1110)
        vs = bo(pr(lt, 0.45, 0.8))
        if vs > 0: ctext(img, cx, 860, "VS", F(BOLD, 170), ORANGE, cl(vs), scale=max(.05, 2.2 - 1.2 * vs), stroke=6)
        flash = 1 - pr(lt, 0.45, 0.75) if lt > 0.45 else 0
    elif v == "hills_year":
        s = eo(pr(lt, 0.1, 0.8))
        ctext(img, cx, 620, sc["year"], F(BOLD, 230), WHITE, s, scale=1.25 - 0.25 * s, stroke=0)
        ctext(img, cx, 790, sc.get("place", "ITALY"), F(BOLD, 70), (255, 230, 200), eo(pr(lt, 0.5, 1.0)))
        dust(img, t, 7, 30)
    elif v == "tractor_drive":
        x = cx - 650 + 760 * eo(pr(lt, 0, 2.0)) + 40 * lt
        for k in range(10):  # dust trail
            ph = (lt * 1.3 + k / 10) % 1; r = 10 + 46 * ph
            dx, dy = x - 250 - 300 * ph + 40 * math.sin(k * 2.3), 1345 - 90 * ph - 30 * math.cos(k * 1.7)
            ImageDraw.Draw(img).ellipse([dx - r, dy - r, dx + r, dy + r], fill=(210, 170, 130, int(55 * (1 - ph))))
        paste_c(img, soft_ellipse(430, 50, 150), x, 1395)
        paste_c(img, tractor_sprite(t * 3, 0.8), x, 1210 + 4 * math.sin(t * 14))
        for k in range(4):  # smoke
            ph = (lt * 0.8 + k / 4) % 1; r = 18 + 40 * ph
            sx, sy = x + 72 - 80 * ph, 1060 - 230 * ph
            ImageDraw.Draw(img).ellipse([sx - r, sy - r, sx + r, sy + r], fill=(90, 86, 92, int(150 * (1 - ph))))
    elif v == "coins":
        n = int(cl(lt / (dur * 0.7)) * 14) + 1
        for st, sx in enumerate((cx - 260, cx, cx + 260)):
            h = min(n + st * 2, 14)
            paste_c(img, soft_ellipse(230, 40, 150), sx, 1290)
            for k in range(h):
                y = 1260 - k * 34; d = ImageDraw.Draw(img)
                d.ellipse([sx - 110, y - 26, sx + 110, y + 26], fill=(170, 120, 20, 255))
                d.ellipse([sx - 110, y - 36, sx + 110, y + 16], fill=(255, 205, 70, 255))
                d.ellipse([sx - 80, y - 28, sx + 80, y + 8], outline=(200, 150, 30, 255), width=5)
        for k in range(8):
            ph = (lt * 1.5 + k / 8) % 1; a = int(255 * math.sin(math.pi * ph))
            px, py = cx - 380 + (k * 113) % 760, 700 + (k * 197) % 500
            add_glow(img, glow(40, (255, 240, 180), a / 255), px, py)
    elif v == "garage_cars":
        bc = sc.get("color", [200, 24, 30]); cols = [tuple(bc), tuple(min(255, int(c * 1.12)) for c in bc), tuple(int(c * 0.85) for c in bc)]
        for k in range(3):
            p = eo(pr(lt, 0.1 + k * 0.35, 0.7 + k * 0.35))
            if p <= 0: continue
            y = 720 + k * 260; x = cx + 900 * (1 - p)
            paste_c(img, soft_ellipse(560, 50, 140), x, y + 125)
            paste_c(img, car_sprite(cols[k], -(1 - p) * 30, 0.7), x, y)
            add_glow(img, glow(150, (255, 230, 170), 0.7 * p), x + 265, y - 25)
    elif v == "gear_break":
        crack_t = 0.9
        shake = 18 * math.sin(lt * 70) * (1 - pr(lt, crack_t, crack_t + 0.6)) if lt > crack_t else 0
        g = gear_sprite(300).rotate(-lt * (220 if lt < crack_t else 20), resample=Image.BICUBIC)
        paste_c(img, g, cx + shake, 950)
        if lt > crack_t:
            c = pr(lt, crack_t, crack_t + 0.25); d = ImageDraw.Draw(img)
            pts = [(cx - 250, 820), (cx - 90, 900), (cx - 150, 980), (cx + 30, 1000), (cx - 20, 1090), (cx + 230, 1150)]
            n = max(2, int(len(pts) * c)); d.line([(x + shake, y) for x, y in pts[:n]], fill=(255, 70, 50, 255), width=18, joint="curve")
            add_glow(img, glow(420, (255, 40, 30), 0.45 * (1 - pr(lt, crack_t, crack_t + 1.2))), cx, 950)
            sparks(img, crack_t, lt, cx - 40, 960)
            flash = 0.7 * (1 - pr(lt, crack_t, crack_t + 0.3))
    elif v == "gear_closeup":
        s = 1 + 0.5 * eio(pr(lt, 0, dur))
        g = gear_sprite(300).rotate(-lt * 15, resample=Image.BICUBIC)
        g = g.resize((int(g.width * s), int(g.height * s)), Image.BICUBIC)
        paste_c(img, g, cx, 950)
        add_glow(img, glow(300, (255, 240, 210), 0.35), cx, 950)
    elif v == "compare":
        for k, (lab, xx) in enumerate(((sc.get("left", "A"), cx - 240), (sc.get("right", "B"), cx + 240))):
            p = bo(pr(lt, 0.1 + k * 0.4, 0.5 + k * 0.4))
            if p <= 0: continue
            if sc.get("item") == "text":
                ImageDraw.Draw(img).rounded_rectangle([xx - 190 * p, 960 - 150 * p, xx + 190 * p, 960 + 150 * p], radius=30, fill=(28, 30, 40, 255), outline=ORANGE + (255,), width=6)
                ctext(img, xx, 960, lab, F(BOLD, 52), WHITE, cl(p), shadow=False); continue
            g = gear_sprite(150, (200, 204, 216) if k == 0 else (210, 196, 150)).rotate((lt * 60) * (1 if k else -1), resample=Image.BICUBIC)
            g = g.resize((max(1, int(g.width * p)), max(1, int(g.height * p))), Image.BICUBIC)
            paste_c(img, soft_ellipse(250, 40, 140), xx, 1150)
            paste_c(img, g, xx, 960)
            ctext(img, xx, 1215, lab, F(BOLD, 56), WHITE, cl(p))
        e = bo(pr(lt, 1.2, 1.5))
        if e > 0: ctext(img, cx, 950, "=", F(BOLD, 190), ORANGE, cl(e), scale=max(.05, e), stroke=5)
        flash = 0.5 * (1 - pr(lt, 1.2, 1.5)) if lt > 1.2 else 0
    elif v == "bubbles":
        d = ImageDraw.Draw(img)
        p = bo(pr(lt, 0.1, 0.45))
        if p > 0:
            bx, by, bw, bh = cx - 380, 760, 560 * p, 260 * p
            d.rounded_rectangle([bx, by, bx + bw, by + bh], radius=int(60 * p), fill=(245, 245, 250, 255))
            d.polygon([(bx + 80 * p, by + bh), (bx + 40 * p, by + bh + 70 * p), (bx + 170 * p, by + bh)], fill=(245, 245, 250, 255))
            if p > 0.8: ctext(img, bx + bw / 2, by + bh / 2, sc.get("left_text", "!!!"), F(BOLD, 44), (25, 25, 32), cl((p - .8) * 5), shadow=False)
        q = bo(pr(lt, 0.9, 1.25))
        if q > 0:
            bx, by, bw, bh = cx + 380 - 420 * q, 1080, 420 * q, 200 * q
            d.rounded_rectangle([bx, by, bx + bw, by + bh], radius=int(60 * q), fill=(255, 106, 36, 255))
            if q > 0.8: ctext(img, bx + bw / 2, by + bh / 2, sc.get("right_text", "..."), F(BOLD, 90), WHITE, 1, shadow=False)
    elif v == "quote":
        p = eo(pr(lt, 0.1, 0.5))
        ctext(img, cx, 640, "“", F(BOLD, 380), ORANGE, p, shadow=False)
        qs = pr(lt, 1.4, 1.7); qf = F(BOLD, 96); ql = wrap(sc["quote"], qf, 900)
        while len(ql) > 3 and qf.size > 60:
            qf = F(BOLD, qf.size - 8); ql = wrap(sc["quote"], qf, 900)
        lh = int(qf.size * 1.2)
        if qs > 0:
            for i, ln in enumerate(ql):
                ctext(img, cx, 900 + i * lh, ln, qf, WHITE, 1, scale=max(.05, 1.9 - 0.9 * eo(qs)), stroke=4)
            flash = 0.55 * (1 - qs)
        ctext(img, cx, 900 + len(ql) * lh + 30, "— " + sc["who"], F(MED, 42), GREY, eo(pr(lt, 1.8, 2.3)))
    elif v == "counter_reveal":
        c = eo(pr(lt, 0.1, 1.4)); val = int(round(sc["start"] + (sc["value"] - sc["start"]) * c))
        pop = bo(pr(lt, 1.4, 1.65)) if lt > 1.4 else 0
        num = sc.get("prefix", "") + (f"{val:,}" if val >= 10000 else str(val)) + sc.get("suffix", "")
        fs = 250 if len(num) <= 5 else 170
        ctext(img, cx, 860, num, F(BOLD, fs), ORANGE, 1, scale=1 + 0.12 * (1 - pop) * (lt > 1.4), stroke=4)
        ctext(img, cx, 1060, sc["label"], F(BOLD, 62), WHITE, eo(pr(lt, 1.4, 1.8)))
        if lt > 1.4: add_glow(img, glow(500, ORANGE, 0.35 * (1 - pr(lt, 1.4, 2.4))), cx, 860)
        flash = 0.5 * (1 - pr(lt, 1.4, 1.7)) if lt > 1.4 else 0
    elif v == "hero":
        p = eo(pr(lt, 0, 0.9)); x = cx + 900 * (1 - p)
        d = ImageDraw.Draw(img)
        for k in range(14):  # light streaks
            ph = (lt * 1.8 + k / 14) % 1; yy = 700 + (k * 137) % 700; xx = W + 200 - ph * (W + 600)
            d.line([(xx, yy), (xx + 260, yy)], fill=(255, 180, 120, int(120 * math.sin(math.pi * ph))), width=4)
        paste_c(img, soft_ellipse(760, 60, 160), x, 1265)
        if sc.get("old"): paste_c(img, oldcar_sprite(t * 4, 1.0), x, 1080 + 3 * math.sin(t * 14))
        else:
            paste_c(img, car_sprite(tuple(sc.get("color", [255, 120, 20])), -t * 10, 0.95), x, 1110 + 3 * math.sin(t * 22))
            add_glow(img, glow(240, (255, 235, 190), 0.9), x + 360, 1070)
    elif v == "loop":
        ctext(img, cx, 900, "...", F(BOLD, 200), ORANGE, eo(pr(lt, 0, 0.5)))
    if sc.get("big") and v not in ("faceoff", "compare") or (v == "compare" and sc.get("big")):
        b = bo(pr(lt, 0.25, 0.6))
        if b > 0:
            for i, ln in enumerate(wrap(sc["big"], F(BOLD, 96), 920)):
                ctext(img, cx, 470 + i * 110, ln, F(BOLD, 96), RED if v == "gear_break" else ORANGE, cl(b * 1.3), scale=max(.05, b), stroke=5)
    if v == "faceoff":
        b = bo(pr(lt, 0.05, 0.4))
        for i, ln in enumerate(wrap(sc["big"], F(BOLD, 110), 940)):
            ctext(img, cx, 480 + i * 125, ln, F(BOLD, 110), WHITE if i else ORANGE, cl(b * 1.3), scale=max(.05, b), stroke=6)
    return img, flash


# ------------------------------------------------------------ scene library (v3)
def city_bg():
    bg = vgrad(W, H, (10, 12, 26), (40, 30, 60)).convert("RGBA")
    rnd = random.Random(11); d = ImageDraw.Draw(bg)
    for _ in range(90):
        x, y = rnd.uniform(0, W), rnd.uniform(0, 900); r = rnd.uniform(1, 3)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, rnd.randint(80, 200)))
    add_glow(bg, glow(500, (255, 140, 60), 0.25), W / 2, 1300)
    for layer, (col, base, hmin, hmax) in enumerate((((40, 36, 70), 1250, 180, 420), ((24, 22, 40), 1380, 120, 330))):
        x = -20
        while x < W:
            w = rnd.uniform(70, 150); h = rnd.uniform(hmin, hmax)
            d.rectangle([x, base - h, x + w, H], fill=col + (255,))
            for wy in range(int(base - h + 20), int(base) - 10, 34):
                for wx in range(int(x + 12), int(x + w - 12), 26):
                    if rnd.random() < 0.35: d.rectangle([wx, wy, wx + 10, wy + 14], fill=(255, 200, 120, rnd.randint(90, 220)))
            x += w + rnd.uniform(4, 16)
    return bg

def night_bg():
    bg = vgrad(W, H, (4, 6, 18), (18, 22, 48)).convert("RGBA")
    rnd = random.Random(21); d = ImageDraw.Draw(bg)
    for _ in range(260):
        x, y = rnd.uniform(0, W), rnd.uniform(0, H); r = rnd.choice([1, 1, 1.5, 2, 2.5])
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, rnd.randint(60, 230)))
    add_glow(bg, glow(600, (90, 110, 220), 0.25), W / 2, 700)
    return bg

def star_sprite(r, col=(255, 255, 255)):
    im = Image.new("RGBA", (r * 8, r * 8), (0, 0, 0, 0)); c = r * 4
    add_glow(im, glow(r * 4, (150, 180, 255), 0.9), c, c)
    pts = []
    for k in range(10):
        a = -math.pi / 2 + k * math.pi / 5; rr = r * 1.6 if k % 2 == 0 else r * 0.6
        pts.append((c + rr * math.cos(a), c + rr * math.sin(a)))
    ImageDraw.Draw(im).polygon(pts, fill=col + (255,))
    return im

def paper(img, cx, cy, w, h, ang, title, lines, stamp_p, stamp):
    P = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(P)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=18, fill=(246, 240, 226, 255))
    for y in range(150, h - 60, 46): d.line([(50, y), (w - 50, y)], fill=(210, 200, 180, 255), width=3)
    f = F(BOLD, 58)
    while f.getlength(title) > w - 70 and f.size > 30: f = F(BOLD, f.size - 4)
    d.text(((w - f.getlength(title)) / 2, 50), title, font=f, fill=(40, 36, 44))
    for i, ln in enumerate(lines):
        f2 = F(MED, 44); d.text(((w - f2.getlength(ln)) / 2, 190 + i * 70), ln, font=f2, fill=(70, 64, 72))
    P = P.rotate(ang, expand=True, resample=Image.BICUBIC)
    paste_c(img, soft_ellipse(w - 80, 60, 140), cx, cy + h / 2 + 10)
    paste_c(img, P, cx, cy)
    if stamp and stamp_p > 0:
        s = max(0.05, 2.4 - 1.4 * eo(stamp_p))
        S = text_sprite(stamp, F(BOLD, 96), (220, 40, 40), 0, False)
        S2 = Image.new("RGBA", (S.width + 40, S.height + 10), (0, 0, 0, 0))
        ImageDraw.Draw(S2).rounded_rectangle([4, 4, S2.width - 5, S2.height - 5], radius=16, outline=(220, 40, 40, 255), width=10)
        S2.alpha_composite(S, (20, 0))
        S2 = S2.rotate(-12, expand=True, resample=Image.BICUBIC)
        S2 = S2.resize((max(1, int(S2.width * s)), max(1, int(S2.height * s))), Image.BICUBIC)
        paste_c(img, S2, cx + 40, cy + 80, cl(stamp_p * 3))

def scene_v3(img, sc, v, lt, dur, t):
    """returns flash amount, or None if visual unknown here"""
    cx = W / 2; d = ImageDraw.Draw(img); flash = 0.0
    if v == "slam":
        b = bo(pr(lt, 0.02, 0.35)); f = F(BOLD, 118)
        lines = wrap(sc["big"], f, 940)
        for i, ln in enumerate(lines):
            ctext(img, cx, 820 - (len(lines) - 1) * 70 + i * 140, ln, f, ORANGE if i == 0 else WHITE, cl(b * 1.4), scale=max(.05, 2.3 - 1.3 * b), stroke=6)
        for k in range(16):
            a = k * math.pi / 8 + lt * 0.4; r0 = 420 + 120 * eo(pr(lt, 0, 0.6))
            d.line([(cx + r0 * math.cos(a), 840 + r0 * math.sin(a)), (cx + (r0 + 160) * math.cos(a), 840 + (r0 + 160) * math.sin(a))], fill=ORANGE + (int(120 * (1 - pr(lt, 0.2, 1.4))),), width=6)
        flash = 0.8 * (1 - pr(lt, 0.15, 0.45)) if lt > 0.15 else 0
    elif v == "car_drive":
        col = tuple(sc.get("color", [200, 24, 30])); x = cx - 700 + 760 * eo(pr(lt, 0, 1.3)) + 30 * lt
        for k in range(8):
            ph = (lt * 1.6 + k / 8) % 1; yy = 1180 + k * 22 - 80
            d.line([(x - 420 - 300 * ph, yy), (x - 300 - 300 * ph, yy)], fill=(255, 255, 255, int(90 * (1 - ph))), width=4)
        paste_c(img, soft_ellipse(620, 50, 150), x, 1310)
        if sc.get("old"): paste_c(img, oldcar_sprite(t * 4, 0.9), x, 1130 + 3 * math.sin(t * 14))
        else:
            paste_c(img, car_sprite(col, -t * 12, 0.85), x, 1170 + 3 * math.sin(t * 22))
            add_glow(img, glow(200, (255, 235, 190), 0.8), x + 320, 1130)
    elif v == "propeller":
        hub = (cx, 900); ang = lt * 30
        add_glow(img, glow(420, (120, 160, 255), 0.35), *hub)
        blur = Image.new("RGBA", (W, H), (0, 0, 0, 0)); bd = ImageDraw.Draw(blur)
        bd.ellipse([hub[0] - 380, hub[1] - 380, hub[0] + 380, hub[1] + 380], fill=(200, 210, 230, 40))
        img.alpha_composite(blur.filter(ImageFilter.GaussianBlur(10)))
        for k in range(3):
            a = ang + k * 2 * math.pi / 3
            for j in range(4):  # motion trail
                aa = a - j * 0.12; al = 255 if j == 0 else 60 - j * 12
                tip = (hub[0] + 370 * math.cos(aa), hub[1] + 370 * math.sin(aa))
                side = (hub[0] + 60 * math.cos(aa + 0.5), hub[1] + 60 * math.sin(aa + 0.5))
                side2 = (hub[0] + 60 * math.cos(aa - 0.5), hub[1] + 60 * math.sin(aa - 0.5))
                d.polygon([side, tip, side2], fill=(70, 74, 88, al))
        d.ellipse([hub[0] - 70, hub[1] - 70, hub[0] + 70, hub[1] + 70], fill=(150, 156, 170, 255))
        d.ellipse([hub[0] - 30, hub[1] - 30, hub[0] + 30, hub[1] + 30], fill=(60, 64, 74, 255))
        if sc.get("big"):
            b = bo(pr(lt, 0.8, 1.1))
            if b > 0:
                S = text_sprite(sc["big"], F(BOLD, 200), RED, 6).rotate(-10, expand=True, resample=Image.BICUBIC)
                S = S.resize((max(1, int(S.width * max(.05, 2.2 - 1.2 * b))), max(1, int(S.height * max(.05, 2.2 - 1.2 * b)))), Image.BICUBIC)
                paste_c(img, S, cx, 900, cl(b * 1.5)); flash = 0.5 * (1 - pr(lt, 0.8, 1.1)) if lt > 0.8 else 0
    elif v == "flag":
        x0, y0, cw = 190, 620, 70
        for i in range(10):
            for j in range(7):
                p = eo(pr(lt, 0.05 * (i + j), 0.05 * (i + j) + 0.4))
                if p <= 0: continue
                wave = 18 * math.sin(lt * 4 + i * 0.6)
                col = (40, 120, 210) if (i + j) % 2 == 0 else (245, 248, 252)
                x = x0 + i * cw; y = y0 + j * cw + wave
                d.polygon([(x + 35 - 35 * p, y + 35 - 35 * p), (x + 35 + 35 * p, y + 35 - 35 * p - 4 * p), (x + 35 + 35 * p, y + 35 + 35 * p - 4 * p), (x + 35 - 35 * p, y + 35 + 35 * p)], fill=col + (255,))
        d.rectangle([150, 560, 166, 1320], fill=(120, 110, 100, 255))
        ctext(img, cx, 470, "BAVARIA", F(BOLD, 96), WHITE, eo(pr(lt, 0.6, 1.0)), stroke=4)
    elif v == "merge":
        labels = sc["labels"]; n = len(labels); join = sc.get("stage") == "join"
        pj = eio(pr(lt, 0.6, 1.6)) if join else 0
        for k, lab in enumerate(labels):
            a = -math.pi / 2 + k * 2 * math.pi / n + lt * 0.3 * (1 - pj)
            p = bo(pr(lt, 0.1 + k * 0.18, 0.5 + k * 0.18))
            if p <= 0: continue
            r = 330 * (1 - pj); x, y = cx + r * math.cos(a), 900 + r * math.sin(a)
            R = 120 * p * (1 - 0.4 * pj)
            d.ellipse([x - R, y - R, x + R, y + R], fill=(28, 30, 40, 255), outline=ORANGE + (255,), width=10)
            fs = 44 if len(lab) <= 5 else 34
            if (1 - pj) > 0.2: ctext(img, x, y, lab, F(BOLD, fs), WHITE, cl(p) * (1 - pj), shadow=False)
        if join and pj > 0.9:
            b = bo(pr(lt, 1.6, 1.95)); R = 230 * max(.05, b)
            add_glow(img, glow(420, ORANGE, 0.5 * (1 - pr(lt, 1.6, 2.6))), cx, 900)
            d.ellipse([cx - R, 900 - R, cx + R, 900 + R], fill=(255, 106, 36, 255))
            if b > 0.7: ctext(img, cx, 900, sc.get("into", ""), F(BOLD, 62), WHITE, 1, shadow=False)
            flash = 0.5 * (1 - pr(lt, 1.6, 1.9))
    elif v == "name_reveal":
        name = sc["name"]; f = F(BOLD, 96 if sc.get("small") or len(name) > 12 else 150)
        while f.getlength(name) > 980: f = F(BOLD, f.size - 6)
        n = int(cl(lt / 0.9) * len(name) + 0.999)
        shown = name[:n]
        ctext(img, cx, 880, shown, f, WHITE, 1, stroke=5)
        if n < len(name) and int(lt * 6) % 2 == 0:
            ctext(img, cx + f.getlength(shown) / 2 + 20, 880, "|", f, ORANGE, 1)
        u = eo(pr(lt, 0.9, 1.3)); wdt = f.getlength(name) * u
        d.rounded_rectangle([cx - wdt / 2, 880 + f.size * 0.62, cx + wdt / 2, 880 + f.size * 0.62 + 14], radius=7, fill=ORANGE + (255,))
        if u > 0: add_glow(img, glow(380, ORANGE, 0.3 * u), cx, 880)
    elif v == "letter":
        p = eo(pr(lt, 0, 0.6))
        paper(img, cx, 900 + 700 * (1 - p), 640, 560, 4 * (1 - p) - 3, sc["title"], sc.get("lines", []), pr(lt, 1.1, 1.35), sc.get("stamp"))
        if lt > 1.1: flash = 0.35 * (1 - pr(lt, 1.1, 1.35))
    elif v == "stamp":
        p = eo(pr(lt, 0, 0.5))
        d.rounded_rectangle([cx - 360, 640, cx + 360, 1160], radius=40, fill=(30, 32, 42, int(255 * p)), outline=(80, 84, 100, int(255 * p)), width=6)
        add_glow(img, glow(340, (255, 220, 170), 0.3 * p), cx, 900)
        b = bo(pr(lt, 0.5, 0.8))
        if b > 0:
            lines = wrap(sc["stamp"], F(BOLD, 84), 640)
            for i, ln in enumerate(lines):
                ctext(img, cx, 900 - (len(lines) - 1) * 50 + i * 100, ln, F(BOLD, 84), ORANGE, cl(b * 1.4), scale=max(.05, 1.8 - 0.8 * b), stroke=3)
            flash = 0.3 * (1 - pr(lt, 0.5, 0.8))
    elif v == "loom":
        top, bot = 700, 1150
        for k in range(14):  # warp threads
            x = 220 + k * 46
            d.line([(x, top), (x, bot)], fill=(240, 220, 180, 255), width=6)
        rows = int(lt * 7)
        for r in range(min(rows, 9)):
            y = bot - 20 - r * 48
            col = [(255, 106, 36), (240, 240, 245), (60, 120, 210)][r % 3]
            d.line([(210, y), (870, y)], fill=col + (255,), width=26)
        sx = 210 + (660 * ((lt * 1.4) % 1) if int(lt * 1.4) % 2 == 0 else 660 * (1 - (lt * 1.4) % 1))
        sy = bot - 20 - min(rows, 9) * 48
        d.rounded_rectangle([sx - 60, sy - 22, sx + 60, sy + 22], radius=20, fill=(150, 100, 50, 255))
        d.rectangle([180, top - 60, 900, top - 20], fill=(110, 80, 50, 255)); d.rectangle([180, bot + 20, 900, bot + 60], fill=(110, 80, 50, 255))
        for k in range(2):
            gx = 260 + k * 560; g = gear_sprite(70, (200, 170, 110)).rotate(lt * 200 * (1 if k else -1), resample=Image.BICUBIC)
            paste_c(img, g, gx, top - 130)
    elif v == "mill":
        pepper = sc.get("kind") == "pepper"; p = eo(pr(lt, 0, 0.6)); y0 = 900 + 400 * (1 - p)
        if pepper:
            body = [(cx - 90, y0 + 260), (cx - 110, y0 - 60), (cx - 70, y0 - 200), (cx + 70, y0 - 200), (cx + 110, y0 - 60), (cx + 90, y0 + 260)]
            fill_poly_grad(img, body, (170, 110, 60), (90, 50, 25), y0 - 200, y0 + 260)
            d.ellipse([cx - 40, y0 - 260, cx + 40, y0 - 190], fill=(200, 200, 210, 255))
        else:
            fill_poly_grad(img, [(cx - 160, y0 - 60), (cx + 160, y0 - 60), (cx + 160, y0 + 240), (cx - 160, y0 + 240)], (170, 110, 60), (90, 50, 25), y0 - 60, y0 + 240)
            d.polygon([(cx - 130, y0 - 60), (cx - 70, y0 - 160), (cx + 70, y0 - 160), (cx + 130, y0 - 60)], fill=(150, 154, 168, 255))
            a = lt * 5; d.line([(cx, y0 - 180), (cx + 150 * math.cos(a), y0 - 180 + 40 * math.sin(a))], fill=(120, 124, 138, 255), width=14)
            d.ellipse([cx + 150 * math.cos(a) - 22, y0 - 202 + 40 * math.sin(a), cx + 150 * math.cos(a) + 22, y0 - 158 + 40 * math.sin(a)], fill=(110, 70, 40, 255))
        paste_c(img, soft_ellipse(380, 50, 150), cx, y0 + 290)
        rnd = random.Random(3)
        for k in range(40):
            ph = (lt * 1.2 + k / 40) % 1; x = cx + rnd.uniform(-60, 60) + 30 * math.sin(k)
            y = y0 + 270 + ph * 200; r = rnd.uniform(3, 7)
            d.ellipse([x - r, y - r, x + r, y + r], fill=(60, 40, 30, int(220 * (1 - ph))) if pepper else (90, 55, 30, int(220 * (1 - ph))))
        ctext(img, cx, 470, "PEPPER MILL" if pepper else "COFFEE MILL", F(BOLD, 88), ORANGE, eo(pr(lt, 0.4, 0.8)), stroke=4)
    elif v == "flip":
        a, b = sc["a"], sc["b"]; f = F(BOLD, 190 if len(a) <= 4 else 130)
        n = max(len(a), len(b)); widths = [f.getlength("W") * 0.78] * n; total = sum(widths) + 14 * (n - 1)
        x = cx - total / 2
        for i in range(n):
            ca, cb = (a + " " * n)[i], (b + " " * n)[i]
            changing = ca != cb; tp = pr(lt, 0.9, 1.3) if changing else 0
            col = ORANGE if changing and tp > 0.5 else WHITE
            d.rounded_rectangle([x, 760, x + widths[i], 1040], radius=22, fill=(28, 30, 40, 255), outline=(ORANGE if changing else (70, 74, 90)) + (255,), width=6)
            ch = ca if tp < 0.5 else cb; sq = abs(math.cos(tp * math.pi))
            if sq > 0.05 and ch.strip():
                S = text_sprite(ch, f, col, 0, False); S = S.resize((S.width, max(1, int(S.height * sq))), Image.BICUBIC)
                paste_c(img, S, x + widths[i] / 2, 900 + 8)
            x += widths[i] + 14
        if lt > 1.3: add_glow(img, glow(450, ORANGE, 0.35 * (1 - pr(lt, 1.3, 2.3))), cx, 900)
        flash = 0.45 * (1 - pr(lt, 1.3, 1.55)) if lt > 1.3 else 0
    elif v == "route":
        A, B = (260, 1180), (820, 640); p = eio(pr(lt, 0.3, 2.4))
        pts = [(A[0] + (B[0] - A[0]) * s + 120 * math.sin(s * math.pi * 2), A[1] + (B[1] - A[1]) * s) for s in [i / 60 for i in range(61)]]
        d.line(pts, fill=(255, 255, 255, 60), width=10)
        k = int(p * 60)
        if k > 1: d.line(pts[:k + 1], fill=ORANGE + (255,), width=14, joint="curve")
        for (x, y), lab in ((A, sc["a"]), (B, sc["b"])):
            d.ellipse([x - 22, y - 22, x + 22, y + 22], fill=WHITE + (255,)); ctext(img, x, y + 70, lab, F(BOLD, 52), WHITE, 1, stroke=3)
        px, py = pts[k]; add_glow(img, glow(70, ORANGE, 0.9), px, py)
        km = int(sc["km"] * p); ctext(img, cx, 430, f"{km} KM", F(BOLD, 140), ORANGE, 1, stroke=5)
    elif v == "seatbelt":
        fill_poly_grad(img, [(cx - 170, 640), (cx + 150, 640), (cx + 170, 1100), (cx - 190, 1100)], (70, 74, 88), (30, 32, 40), 640, 1100)
        fill_poly_grad(img, [(cx - 230, 1080), (cx + 230, 1080), (cx + 250, 1230), (cx - 250, 1230)], (70, 74, 88), (30, 32, 40), 1080, 1230)
        p = eio(pr(lt, 0.2, 1.2)); P1, P2, P3 = (cx + 160, 650), (cx - 130, 1170), (cx + 220, 1170)
        def lerp(a_, b_, s): return (a_[0] + (b_[0] - a_[0]) * s, a_[1] + (b_[1] - a_[1]) * s)
        d.line([P1, lerp(P1, P2, min(1, p * 2))], fill=ORANGE + (255,), width=34)
        if p > 0.5: d.line([P2, lerp(P2, P3, (p - 0.5) * 2)], fill=ORANGE + (255,), width=34)
        for q in (P1, P2, P3): d.ellipse([q[0] - 26, q[1] - 26, q[0] + 26, q[1] + 26], fill=(220, 224, 234, 255))
        ctext(img, cx, 470, "3 POINTS", F(BOLD, 110), WHITE, eo(pr(lt, 0.5, 1.0)), stroke=4)
        if sc.get("click") and lt > 1.2:
            b = bo(pr(lt, 1.2, 1.45)); ctext(img, cx + 230, 1060, "CLICK!", F(BOLD, 110), ORANGE, cl(b), scale=max(.05, b), stroke=5)
            flash = 0.4 * (1 - pr(lt, 1.2, 1.4))
    elif v == "stars":
        pos = [(0, 0, 1.6), (-180, -120, 1.0), (150, -170, 1.0), (-60, -260, 0.9), (230, 40, 0.9), (-250, 90, 0.85)]
        hl = sc.get("highlight")
        for k, (dx, dy, s) in enumerate(pos):
            p = bo(pr(lt, 0.1 + k * 0.2, 0.5 + k * 0.2))
            if p <= 0: continue
            tw = 1 + 0.15 * math.sin(t * 5 + k)
            r = int(22 * s * tw * max(.05, p)) + 2
            paste_c(img, star_sprite(r, (255, 220, 160) if hl and k == 0 else (255, 255, 255)), cx + dx, 900 + dy)
            if hl and k > 0 and lt > 1.4: ctext(img, cx + dx, 900 + dy + 70, str(k), F(BOLD, 40), ORANGE, eo(pr(lt, 1.4, 1.8)))
        ctext(img, cx, 470, "PLEIADES", F(BOLD, 110), WHITE, eo(pr(lt, 0.8, 1.3)), stroke=4)
    else:
        return None
    return flash


# ------------------------------------------------------------ film mode: sets + timing helpers
FILM_TR, FILM_HOLD = 0.8, 0.7

def word_list(sc):
    """[(word, start_in_scene_seconds)] from real timestamps when available."""
    words = sc["text"].split()
    if sc.get("words") and len(sc["words"]) == len(words):
        return [(w, VLEAD + float(s)) for w, (_, s) in zip(words, sc["words"])]
    if sc.get("voice_len"):
        wts = [len(w) + 3 for w in words]; tot = sum(wts); acc = 0; out = []
        for w, x in zip(words, wts): out.append((w, VLEAD + sc["voice_len"] * acc / tot)); acc += x
        return out
    return [(w, LEAD + i * SPW) for i, w in enumerate(words)]

def word_time(sc, key, default):
    key = key.lower().strip(".,!?:;'\"")
    for w, s in word_list(sc):
        if w.lower().strip(".,!?:;'\"").startswith(key): return s
    return default

def person(d, x, y, s=1.0, body=(40, 60, 120), skin=(225, 180, 140), arm=0.0, hat=False):
    d.rounded_rectangle([x - 55 * s, y - 120 * s, x + 55 * s, y + 60 * s], radius=int(40 * s), fill=body + (255,))
    d.ellipse([x - 38 * s, y - 210 * s, x + 38 * s, y - 134 * s], fill=skin + (255,))
    if hat: d.rectangle([x - 46 * s, y - 214 * s, x + 46 * s, y - 196 * s], fill=(40, 34, 30, 255)); d.rectangle([x - 30 * s, y - 250 * s, x + 30 * s, y - 210 * s], fill=(40, 34, 30, 255))
    ax, ay = x + 50 * s, y - 90 * s
    d.line([(ax, ay), (ax + 70 * s * math.cos(arm), ay + 70 * s * math.sin(arm))], fill=body + (255,), width=int(26 * s))

def clutch_sprite(r, col=(190, 194, 206)):
    key = ("clutch", r, col)
    if key in _cache: return _cache[key]
    R = r * SS; n = 2 * R + 10; im = Image.new("RGBA", (n, n), (0, 0, 0, 0)); c = n / 2; d = ImageDraw.Draw(im)
    d.ellipse([c - R, c - R, c + R, c + R], fill=(70, 60, 54, 255))                    # friction ring
    d.ellipse([c - R * .78, c - R * .78, c + R * .78, c + R * .78], fill=col + (255,))  # plate
    for k in range(6):
        a = k * math.pi / 3; x, y = c + R * .5 * math.cos(a), c + R * .5 * math.sin(a)
        d.ellipse([x - R * .1, y - R * .1, x + R * .1, y + R * .1], fill=(60, 64, 74, 255))
    d.ellipse([c - R * .22, c - R * .22, c + R * .22, c + R * .22], fill=(30, 32, 40, 255))
    for k in range(18):
        a = k * math.pi / 9; d.line([(c + R * .2 * math.cos(a), c + R * .2 * math.sin(a)), (c + R * .3 * math.cos(a), c + R * .3 * math.sin(a))], fill=(30, 32, 40, 255), width=int(R * .03) + 1)
    im = im.resize((n // SS, n // SS), Image.LANCZOS); _cache[key] = im; return im

def building(img, cx, base, w, h, label, modern=False, lit=1.0):
    d = ImageDraw.Draw(img)
    top, bot = (210, 214, 224) if modern else (170, 120, 90), (120, 124, 136) if modern else (110, 70, 50)
    fill_poly_grad(img, [(cx - w / 2, base - h), (cx + w / 2, base - h), (cx + w / 2, base), (cx - w / 2, base)], top, bot, base - h, base)
    if modern:
        d.rectangle([cx - w / 2, base - h, cx + w / 2, base - h + 26], fill=ORANGE + (255,))
        for k in range(5):
            x = cx - w / 2 + 40 + k * (w - 80) / 5; d.rectangle([x, base - h + 70, x + (w - 80) / 5 - 20, base - 150], fill=(60, 90, 130, 255))
    else:
        for k in range(4):  # sawtooth roof
            x = cx - w / 2 + k * w / 4; d.polygon([(x, base - h), (x + w / 4, base - h), (x + w / 4, base - h - 70)], fill=(90, 60, 45, 255))
        for k in range(6):
            x = cx - w / 2 + 30 + k * (w - 60) / 6
            d.rectangle([x, base - h + 50, x + (w - 60) / 6 - 24, base - h + 140], fill=(255, 210, 130, int(220 * lit)))
    d.rectangle([cx - 110, base - 190, cx + 110, base], fill=(30, 28, 32, 255))               # door
    f = F(BOLD, 40)
    while f.getlength(label) > w - 60: f = F(BOLD, f.size - 2)
    sw = f.getlength(label) + 50
    d.rounded_rectangle([cx - sw / 2, base - h - (130 if not modern else 70), cx + sw / 2, base - h - (70 if not modern else 10)], radius=12, fill=(250, 246, 236, 255))
    d.text((cx - f.getlength(label) / 2, base - h - (124 if not modern else 64)), label, font=f, fill=(40, 36, 40))

_imgc = {}
_shade = None
def load_cover(path, scale=1.16):
    path_key = (path, scale)
    if path_key not in _imgc:
        im = Image.open(path).convert("RGB"); tw, th = int(W * scale), int(H * scale)
        r = max(tw / im.width, th / im.height); im = im.resize((int(im.width * r) + 1, int(im.height * r) + 1), Image.LANCZOS)
        x0, y0 = (im.width - tw) // 2, (im.height - th) // 2
        _imgc[path_key] = im.crop((x0, y0, x0 + tw, y0 + th)).convert("RGBA")
        if len(_imgc) > 30: _imgc.pop(next(iter(_imgc)))
    return _imgc[path_key]

def shade_layer():
    global _shade
    if _shade is None:
        a = np.zeros((H, W, 4), np.uint8); y = np.arange(H)[:, None]
        top = np.clip(1 - y / 700, 0, 1) * 170; bot = np.clip((y - 1200) / 720, 0, 1) * 200
        a[..., 3] = np.maximum(top, bot).astype(np.uint8).repeat(W, 1)
        _shade = Image.fromarray(a, "RGBA")
    return _shade

_depthc = {}
def load_depth(path, size):
    k = (path, size)
    if k not in _depthc:
        d = Image.open(path).convert("L").resize(size, Image.BILINEAR)
        _depthc[k] = (np.asarray(d, np.float32) / 255.0 - 0.5)
        if len(_depthc) > 12: _depthc.pop(next(iter(_depthc)))
    return _depthc[k]

_grid = {}
def parallax_frame(sh, p):
    """2.5D camera: zoom/pan with depth-dependent shift (near moves more)."""
    import cv2
    src = load_cover(sh["image"], 1.12); sw, sh_ = src.size
    mv = sh.get("move", "push"); e = eio(p)
    z = {"push": 1.0 + 0.09 * e, "pull": 1.09 - 0.09 * e}.get(mv, 1.04)
    tx = {"left": 1 - 2 * e, "right": 2 * e - 1}.get(mv, 0.0) * 40
    ty = 0.0
    arr = np.asarray(src)
    if sh.get("depth"):
        dep = load_depth(sh["depth"], (sw, sh_))
    else:
        dep = np.zeros((sh_, sw), np.float32)
    key = (sw, sh_)
    if key not in _grid:
        gx, gy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32)); _grid[key] = (gx, gy)
    gx, gy = _grid[key]
    cxs, cys = sw / 2, sh_ / 2
    mx = (gx - W / 2) / z + cxs; my = (gy - H / 2) / z + cys
    dz = (z - 1.0) * 1.6                                      # dolly: near layers grow faster
    ix = np.clip(mx, 0, sw - 1).astype(np.int32); iy = np.clip(my, 0, sh_ - 1).astype(np.int32)
    dd = dep[iy, ix]
    mx = mx - dd * (tx * 1.0) - dd * dz * (mx - cxs) * 0.35
    my = my - dd * dz * (my - cys) * 0.35
    out = cv2.remap(arr, mx, my, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return Image.fromarray(out, "RGBA")

class ClipReader:
    def __init__(self, path, dur):
        self.path, self.dur, self.proc, self.idx, self.last = path, dur, None, -1, None
    def frame(self, n):
        if self.proc is None:
            src_dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", self.path], capture_output=True, text=True).stdout or 5)
            speed = max(0.35, min(1.0, src_dur / max(0.5, self.dur)))
            vf = f"setpts=PTS/{speed},fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
            self.proc = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-i", self.path, "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgba", "-"], stdout=subprocess.PIPE)
        while self.idx < n:
            buf = self.proc.stdout.read(W * H * 4)
            if len(buf) < W * H * 4: break
            self.last = Image.frombuffer("RGBA", (W, H), buf, "raw", "RGBA", 0, 1).copy(); self.idx += 1
        return self.last

_clips = {}
def shot_frame(sh, ls, sd):
    if sh.get("clip"):
        try:
            r = _clips.get(sh["clip"])
            if r is None: r = _clips[sh["clip"]] = ClipReader(sh["clip"], sd)
            f = r.frame(int(max(0, ls) * FPS))
            if f is not None: return f
        except Exception as e:
            print("clip error, using still:", e); sh.pop("clip", None)
    return parallax_frame(sh, cl(ls / max(0.1, sd)))

def _impacts(sc, dur):
    """Moments that get a punch-in + shake: the big reveal word and stamp graphics."""
    ts = []
    if sc.get("big") or sc.get("quote"):
        try: ts.append(film_reveal_time(sc, dur))
        except Exception:
            try: ts.append(word_time(sc, sc.get("sync", ""), 0.3))
            except Exception: pass
    for fx in sc.get("fx", []):
        if fx.get("type") == "stamp":
            try: ts.append(_fx_t(sc, fx, dur))
            except Exception: pass
    return [t for t in ts if t is not None]

def shots_base(sc, lt, dur):
    shots = sc["shots"]; n = len(shots); seg = dur / n; XF = 0.14
    j = min(n - 1, int(max(0, lt) / seg)); ls = lt - j * seg
    base = shot_frame(shots[j], ls, seg + XF)
    if j + 1 < n and ls > seg - XF:
        nxt = shot_frame(shots[j + 1], ls - seg, seg + XF)
        base = Image.blend(base, nxt, eio(pr(ls, seg - XF, seg)))
    # punch-in + small shake on impact moments (picture only; text overlays stay steady)
    z, dx, dy = 1.0, 0.0, 0.0
    for t0 in _impacts(sc, dur):
        if lt >= t0:
            k = math.exp(-(lt - t0) / 0.22)
            z = max(z, 1 + 0.09 * k)
            dx += 14 * k * math.sin((lt - t0) * 70); dy += 10 * k * math.cos((lt - t0) * 55)
    if z > 1.002 or abs(dx) > 0.5:
        w2, h2 = base.size; cw, chh = w2 / z, h2 / z
        x0 = (w2 - cw) / 2 + dx; y0 = (h2 - chh) / 2 + dy
        base = base.crop((int(x0), int(y0), int(x0 + cw), int(y0 + chh))).resize((w2, h2), Image.BILINEAR)
    return base


# ---------- on-screen graphics (stamps, tags with arrows, counters, tallies, year HUD) ----------
def _fx_t(sc, fx, dur):
    a = fx.get("at")
    if a is None: return 0.3
    if isinstance(a, (int, float)): return float(a)
    return word_time(sc, a, 0.3)

def _pill(img, cx, cy, text, font, bg, fg, alpha=1.0, scale=1.0, rot=0.0, border=None, pad=(34, 18)):
    if alpha <= 0.01: return
    tw = font.getlength(text); bb = font.getbbox(text); th = bb[3] - bb[1]
    w, h = int(tw + pad[0] * 2 + 12), int(th + pad[1] * 2 + 12)
    L = Image.new("RGBA", (w + 40, h + 40), (0, 0, 0, 0)); d = ImageDraw.Draw(L)
    d.rounded_rectangle([24, 26, 20 + w, 24 + h], radius=min(h // 2, 30), fill=(0, 0, 0, 110))
    d.rounded_rectangle([20, 20, 20 + w - 4, 20 + h - 4], radius=min(h // 2, 30), fill=bg + (255,),
                        outline=(border + (255,)) if border else None, width=8 if border else 0)
    d.text((20 + (w - 4) / 2, 20 + (h - 4) / 2), text, font=font, fill=fg + (255,), anchor="mm")
    if abs(scale - 1) > 0.005: L = L.resize((max(1, int(L.width * scale)), max(1, int(L.height * scale))), Image.BICUBIC)
    if rot: L = L.rotate(rot, resample=Image.BICUBIC, expand=True)
    paste_c(img, L, cx, cy, alpha)

def _arrow(img, x0, y0, x1, y1, p, col=WHITE):
    if p <= 0: return
    d = ImageDraw.Draw(img); xe, ye = x0 + (x1 - x0) * p, y0 + (y1 - y0) * p
    d.line([(x0, y0), (xe, ye)], fill=(0, 0, 0, 120), width=16); d.line([(x0, y0), (xe, ye)], fill=col + (255,), width=10)
    if p > 0.9:
        ang = math.atan2(ye - y0, xe - x0); s = 34
        pts = [(xe, ye), (xe - s * math.cos(ang - 0.5), ye - s * math.sin(ang - 0.5)), (xe - s * math.cos(ang + 0.5), ye - s * math.sin(ang + 0.5))]
        d.polygon(pts, fill=col + (255,))

def draw_fx(img, sc, lt, dur):
    flash = 0.0
    for fx in sc.get("fx", []):
        ty = fx["type"]; t0 = _fx_t(sc, fx, dur); x, y = fx.get("x", W / 2), fx.get("y", 640)
        col = tuple(fx.get("color", ORANGE)); out = 1 - pr(lt, dur - 0.9, dur - 0.5)
        if ty == "stamp":
            b = pr(lt, t0, t0 + 0.22)
            if b <= 0: continue
            sc_ = 1.0 + 1.2 * (1 - eo(b))
            _pill(img, x, y, fx["text"], F(BOLD, fx.get("size", 84)), (250, 246, 238), col, cl(b * 2) * out, sc_, fx.get("rot", -6), border=col)
            if b < 1: flash = max(flash, 0.0)
            flash = max(flash, 0.35 * (1 - pr(lt, t0 + 0.2, t0 + 0.5)) * (b >= 1))
        elif ty == "tag":
            b = bo(pr(lt, t0, t0 + 0.35))
            if b <= 0: continue
            if fx.get("to"):
                tx, tyy = fx["to"]; _arrow(img, x, y, tx, tyy, eo(pr(lt, t0 + 0.15, t0 + 0.55)), WHITE)
            _pill(img, x, y, fx["text"], F(BOLD, fx.get("size", 66)), col, tuple(fx.get("fg", WHITE)), cl(b * 1.5) * out, max(.05, b))
        elif ty == "counter":
            p = eio(pr(lt, t0, t0 + fx.get("dur", 1.4)))
            if lt < t0: continue
            v = fx["from"] + (fx["to"] - fx["from"]) * p
            s = fx.get("prefix", "") + f"{int(round(v)):,}" + fx.get("suffix", "")
            _pill(img, x, y, s, F(BOLD, fx.get("size", 84)), (20, 22, 30), col, out * cl(pr(lt, t0, t0 + 0.2)), border=col)
            if fx.get("label"): ctext(img, x, y + 105, fx["label"], F(BOLD, 52), WHITE, out * cl(pr(lt, t0, t0 + 0.3)), stroke=4)
        elif ty == "tally":
            keys = [k.lower() for k in fx["words"]]
            hits = [s for w, s in word_list(sc) if any(w.lower().strip(".,!?").startswith(k) for k in keys)]
            n = sum(1 for s in hits if s <= lt)
            if n == 0: continue
            last = max(s for s in hits if s <= lt); b = bo(pr(lt, last, last + 0.3))
            _pill(img, x, y, f"{fx.get('label', '')}{n}{fx.get('suffix', '')}".strip(), F(BOLD, fx.get("size", 80)), col, WHITE, out, max(.4, b), rot=fx.get("rot", 0))
            flash = max(flash, 0.2 * (1 - pr(lt, last, last + 0.25)))
    return flash

def draw_hook(img, sc, lt):
    """Big hook title visible from the very first frame (scene 0), so scrollers see the twist immediately."""
    h = sc.get("hook")
    if not h: return
    a = 1 - pr(lt, 2.6, 3.1)
    if a <= 0.01: return
    f = F(BOLD, 96); lines = wrap(h.upper(), f, W - 140)
    y0 = 470 - (len(lines) - 1) * 56
    for i, ln in enumerate(lines):
        tw = f.getlength(ln); y = y0 + i * 112
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([W / 2 - tw / 2 - 28, y - 62, W / 2 + tw / 2 + 28, y + 50], radius=18,
                            fill=(ORANGE if i == len(lines) - 1 else (20, 22, 30)) + (int(235 * a),))
        ctext(img, W / 2, y - 6, ln, f, WHITE, a, stroke=0, shadow=False)

def draw_hud(img, sc, lt):
    """Running year counter in the top-left; rolls from the previous scene's value."""
    v1 = sc.get("_hud")
    if v1 is None: return
    v0 = sc.get("_hud_from", v1); p = eio(pr(lt, 0.15, 1.3)); v = int(round(v0 + (v1 - v0) * p))
    a = cl(pr(lt, 0, 0.3)) if sc.get("_hud_new") else 1.0
    _pill(img, 200, 250, str(v), F(BOLD, 62), (20, 22, 30), WHITE, a * 0.95, border=ORANGE if v0 != v1 and p < 1 else None, pad=(26, 10))

def prep_hud(story):
    cur = None
    for sc in story["scenes"]:
        h = sc.get("hud")
        if h is not None:
            sc["_hud_from"] = cur if cur is not None else h; sc["_hud_new"] = cur is None; cur = h
        if cur is not None: sc["_hud"] = cur
        if h is None and cur is not None: sc["_hud_from"] = cur

def scene_film(img, sc, v, lt, dur, t):
    cx = W / 2; d = ImageDraw.Draw(img); flash = 0.0; floor = 1300
    if v in ("image", "shots"):
        if v == "shots":
            img.paste(shots_base(sc, lt, dur), (0, 0))
        else:
            src = load_cover(sc["image"]); mv = int(hashlib.md5(sc["prompt"].encode()).hexdigest(), 16) % 4
            p = eio(pr(lt, 0, dur)); sw, sh = src.size; z = 1.0 + 0.10 * (p if mv % 2 == 0 else 1 - p)
            cw, ch = sw / z, sh / z; ex, ey = sw - cw, sh - ch
            fx = {0: 0.5, 1: 0.5, 2: p, 3: 1 - p}[mv]; fy = 0.5 + 0.15 * (p - 0.5) * (1 if mv < 2 else -1)
            x0, y0 = ex * fx, ey * min(1, max(0, fy))
            img.paste(src.transform((W, H), Image.EXTENT, (x0, y0, x0 + cw, y0 + ch), Image.BILINEAR), (0, 0))
        img.alpha_composite(shade_layer())
        dust(img, t, 5, 26, (255, 230, 200))
        st = word_time(sc, sc["sync"], 0.35) if sc.get("sync") else 0.35
        if sc.get("year"):
            e = eo(pr(lt, 0.2, 0.9))
            ctext(img, cx, 380, sc["year"], F(BOLD, 190), WHITE, e, scale=1.15 - 0.15 * e, stroke=5)
            if sc.get("place"): ctext(img, cx, 520, sc["place"], F(BOLD, 64), (255, 220, 190), eo(pr(lt, 0.6, 1.1)), stroke=4)
        if sc.get("big"):
            b = bo(pr(lt, st, st + 0.35))
            if b > 0:
                lines = wrap(sc["big"], F(BOLD, 104), 940)
                for i, ln in enumerate(lines):
                    ctext(img, cx, 400 + i * 118, ln, F(BOLD, 104), ORANGE if i == 0 else WHITE, cl(b * 1.4), scale=max(.05, 1.8 - 0.8 * b), stroke=6)
                if sc.get("sync"): flash = 0.45 * (1 - pr(lt, st, st + 0.3))
        if sc.get("quote"):
            b = bo(pr(lt, st, st + 0.35))
            if b > 0:
                f = F(BOLD, 58); tw = f.getlength(sc["quote"]) + 80; bw, bh = tw * b, 150 * b; bx, by = cx - bw / 2, 1180
                d.rounded_rectangle([bx, by - bh, bx + bw, by], radius=int(50 * b), fill=(250, 250, 252, 240))
                d.polygon([(cx + 60 * b, by - 2), (cx + 120 * b, by + 60 * b), (cx + 150 * b, by - 2)], fill=(250, 250, 252, 240))
                if b > 0.85: ctext(img, cx, by - bh / 2, sc["quote"], f, (25, 25, 32), 1, shadow=False)
                flash = 0.3 * (1 - pr(lt, st, st + 0.3))
        try:
            flash = max(flash, draw_fx(img, sc, lt, dur)); draw_hud(img, sc, lt); draw_hook(img, sc, lt)
        except Exception as ex:
            print("fx error:", ex)
    elif v == "factory":
        modern = sc.get("new", False); p = eo(pr(lt, 0, 0.8))
        ctext(img, cx, 430, sc["year"], F(BOLD, 200), WHITE if not modern else ORANGE, p, scale=1.15 - 0.15 * p, stroke=4)
        if not modern:
            for k in range(5):
                ph = (lt * 0.5 + k / 5) % 1; r = 30 + 70 * ph; x, y = cx + 300 + 50 * ph, floor - 520 - 300 * ph
                d.ellipse([x - r, y - r, x + r, y + r], fill=(120, 116, 124, int(150 * (1 - ph))))
            d.rectangle([cx + 270, floor - 560, cx + 330, floor - 380], fill=(80, 56, 44, 255))
        paste_c(img, soft_ellipse(820, 60, 150), cx, floor + 10)
        building(img, cx, floor, 760, 380, sc["label"], modern, 0.6 + 0.4 * math.sin(t * 2) ** 2)
        x = cx + 520 * eio(pr(lt, 1.2, 4.5)) - 10
        if modern:
            paste_c(img, car_sprite((255, 150, 20), -t * 8, 0.55), x, floor - 60)
            add_glow(img, glow(120, (255, 235, 190), 0.8), x + 200, floor - 85)
        else:
            paste_c(img, tractor_sprite(t * 2, 0.45), x, floor - 115)
    elif v == "showroom":
        add_glow(img, glow(520, (255, 230, 200), 0.35), cx, 900)
        d.ellipse([cx - 420, floor - 70, cx + 420, floor + 70], fill=(40, 42, 54, 255), outline=(120, 124, 140, 255), width=6)
        p = eo(pr(lt, 0.2, 1.4)); col = tuple(sc.get("color", [200, 24, 30]))
        car = car_sprite(col, 0.3, 0.9)
        if pr(lt, 1.8, 6) > 0:  # slow "turntable" squash
            sq = 1 - 0.08 * math.sin(lt * 1.2) ** 2; car = car.resize((int(car.width * sq), car.height), Image.BICUBIC)
        paste_c(img, car, cx, floor - 130 + 60 * (1 - p), p)
        for k in range(10):
            ph = (lt * 0.8 + k / 10) % 1; a = int(255 * math.sin(math.pi * ph))
            add_glow(img, glow(30, (255, 245, 210), a / 255), cx - 380 + (k * 97) % 760, floor - 330 + (k * 61) % 220)
        ctext(img, cx, 560, "FERRARI", F(BOLD, 140), (230, 40, 40), eo(pr(lt, 1.0, 1.6)), stroke=4)
    elif v == "repairs":
        col = (200, 24, 30); shake = 6 * math.sin(lt * 50) * (1 - pr(lt, 0.4, 1.2)) if lt > 0.4 else 0
        paste_c(img, soft_ellipse(600, 50, 150), cx, floor + 10)
        paste_c(img, car_sprite(col, 0, 0.85), cx + shake, floor - 130)
        for k in range(6):
            ph = (lt * 0.7 + k / 6) % 1; r = 30 + 60 * ph; x, y = cx + 160 + 40 * math.sin(k + ph * 3), floor - 260 - 260 * ph
            d.ellipse([x - r, y - r, x + r, y + r], fill=(110, 110, 120, int(170 * (1 - ph))))
        n = sum(1 for w, s in word_list(sc) if w.lower().startswith("again") and s <= lt)
        for k in range(n):
            b = bo(pr(lt, [s for w, s in word_list(sc) if w.lower().startswith("again")][k], [s for w, s in word_list(sc) if w.lower().startswith("again")][k] + 0.3))
            ctext(img, cx, 640 + k * 80, f"REPAIR #{k + 1}", F(BOLD, 56), WHITE, cl(b), scale=max(.05, b), stroke=3)
        if n: flash = 0.0
        ctext(img, cx, 470, sc.get("big", ""), F(BOLD, 110), RED, eo(pr(lt, 0.3, 0.7)), stroke=5)
    elif v == "workshop":
        lift = eio(pr(lt, 0.5, 2.0)) * 220
        d.rectangle([cx - 400, floor - 520, cx - 360, floor], fill=(90, 94, 110, 255)); d.rectangle([cx + 360, floor - 520, cx + 400, floor], fill=(90, 94, 110, 255))
        d.rectangle([cx - 380, floor - 40 - lift, cx + 380, floor - 10 - lift], fill=(255, 200, 40, 255))
        paste_c(img, car_sprite((200, 24, 30), 0, 0.75), cx, floor - 150 - lift)
        for k, (px, sg) in enumerate(((cx - 250, -1), (cx + 240, 1))):
            person(d, px, floor - 40, 1.0, (40, 70, 140), arm=-0.9 + 0.5 * math.sin(t * 6 + k * 2))
        for k in range(4):
            p = pr(lt, 2.2 + k * 0.4, 3.4 + k * 0.4)
            if p <= 0: continue
            g = gear_sprite(36 + 8 * k, (200, 204, 216)).rotate(lt * 90 * (1 if k % 2 else -1), resample=Image.BICUBIC)
            paste_c(img, g, cx - 150 + k * 100, floor - 200 - lift - 260 * eo(p) + 40 * k)
        ctext(img, cx, 470, "TAKE IT APART", F(BOLD, 100), ORANGE, eo(pr(lt, 0.4, 0.8)), stroke=4)
    elif v == "clutch_reveal":
        rv = word_time(sc, "same", dur * 0.5)
        for k, (lab, xx) in enumerate(((sc["left"], cx - 230), (sc["right"], cx + 230))):
            p = bo(pr(lt, 0.2 + k * 1.2, 0.6 + k * 1.2))
            if p <= 0: continue
            c = clutch_sprite(150).rotate(lt * 25 * (1 if k else -1), resample=Image.BICUBIC)
            c = c.resize((max(1, int(c.width * p)), max(1, int(c.height * p))), Image.BICUBIC)
            paste_c(img, soft_ellipse(260, 40, 140), xx, 1150); paste_c(img, c, xx, 930)
            ctext(img, xx, 1170, lab, F(BOLD, 50), WHITE, cl(p))
        e = bo(pr(lt, rv, rv + 0.35))
        if e > 0:
            ctext(img, cx, 930, "=", F(BOLD, 190), ORANGE, cl(e), scale=max(.05, e), stroke=5)
            add_glow(img, glow(500, ORANGE, 0.35 * (1 - pr(lt, rv, rv + 1.5))), cx, 930)
            ctext(img, cx, 470, sc.get("big", ""), F(BOLD, 104), ORANGE, cl(e), scale=max(.05, 2 - e), stroke=5)
            flash = 0.5 * (1 - pr(lt, rv, rv + 0.3))
    elif v == "office":
        d.rectangle([cx - 300, 560, cx + 300, 900], fill=(120, 150, 200, 255)); d.line([(cx, 560), (cx, 900)], fill=(60, 50, 50, 255), width=12); d.line([(cx - 300, 730), (cx + 300, 730)], fill=(60, 50, 50, 255), width=12)
        d.rectangle([cx - 310, 550, cx + 310, 910], outline=(60, 50, 50, 255), width=14)
        person(d, cx + 200, floor - 160, 1.1, (30, 30, 36), arm=0.6)                  # man behind desk
        fill_poly_grad(img, [(cx - 80, floor - 200), (cx + 420, floor - 200), (cx + 420, floor - 40), (cx - 80, floor - 40)], (120, 80, 50), (70, 44, 28), floor - 200, floor - 40)
        enter = eo(pr(lt, 0.3, 1.6))
        person(d, cx - 650 + 320 * enter, floor - 40, 1.1, (40, 90, 60), arm=-1.2 + 0.6 * math.sin(t * 7) * enter)
        qt = word_time(sc, "stick", dur * 0.6); b = bo(pr(lt, qt, qt + 0.35))
        if b > 0:
            bx, by, bw, bh = cx - 20, 990, 520 * b, 170 * b
            d.rounded_rectangle([bx, by - bh, bx + bw, by], radius=int(50 * b), fill=(250, 250, 252, 255))
            d.polygon([(bx + 380 * b, by), (bx + 420 * b, by + 60 * b), (bx + 450 * b, by)], fill=(250, 250, 252, 255))
            if b > 0.85: ctext(img, bx + bw / 2, by - bh / 2, sc["quote"], F(BOLD, 50), (25, 25, 32), 1, shadow=False)
            flash = 0.25 * (1 - pr(lt, qt, qt + 0.3))
        ctext(img, cx, 430, "MARANELLO", F(BOLD, 90), WHITE, eo(pr(lt, 0.2, 0.7)), stroke=4)
    else:
        return None
    return flash

def film_reveal_time(sc, dur):
    v = sc["visual"]
    if v in ("image", "shots"):
        if sc.get("sync"): return word_time(sc, sc["sync"], 0.35)
        return 0.35 if sc.get("big") and sc is not None and sc.get("year") is None and False else None
    if v == "clutch_reveal": return word_time(sc, "same", dur * 0.5)
    if v == "office": return word_time(sc, "stick", dur * 0.6)
    if v == "faceoff": return 0.45
    if v == "hero": return 0.3
    if v == "repairs": return 0.4
    return None

# ------------------------------------------------------------ camera, captions, finishing
def camera(img, mode, p):
    z = {"push": 1.0 + 0.10 * p, "pull": 1.10 - 0.10 * p}.get(mode, 1.07)
    px = {"panl": 40 - 80 * p, "panr": -40 + 80 * p}.get(mode, 0)
    w, h = W / z, H / z; x0 = (W - w) / 2 + px; y0 = (H - h) / 2
    return img.transform((W, H), Image.EXTENT, (x0, y0, x0 + w, y0 + h), Image.BILINEAR)

def whip(img, amt, direction):
    if amt <= 0.01: return img
    small = img.resize((max(8, int(W / (1 + 40 * amt))), H), Image.BILINEAR).resize((W, H), Image.BILINEAR)
    off = int(direction * amt * W * 0.6)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 255)); out.paste(small, (off, 0))
    return out

def word_starts(sc):
    words = sc["text"].split()
    if sc.get("voice_len"):
        wts = [len(w) + 3 for w in words]; tot = sum(wts); acc = 0; out = []
        for w_ in wts: out.append(VLEAD + sc["voice_len"] * acc / tot); acc += w_
        return out
    return [LEAD + i * SPW for i in range(len(words))]

def captions_film(img, sc, lt):
    wl = word_list(sc)
    if not wl or lt < wl[0][1] - 0.05: return
    i = max(k for k in range(len(wl)) if wl[k][1] <= lt + 0.05)
    if lt > wl[-1][1] + 1.2: return
    # phrase = up to 4 words, broken at punctuation
    ph, cur = [], []
    for k, (w, _) in enumerate(wl):
        cur.append(k)
        if len(cur) == 4 or w[-1] in ".,?!:": ph.append(cur); cur = []
    if cur: ph.append(cur)
    grp = next(g for g in ph if i in g); words = [wl[k][0] for k in grp]
    size = 66
    while size > 44 and F(BOLD, size).getlength(" ".join(words)) > 900: size -= 2
    f = F(BOLD, size); sp = f.getlength(" "); widths = [f.getlength(w) for w in words]
    x = W / 2 - (sum(widths) + sp * (len(words) - 1)) / 2; y = 1460; d = ImageDraw.Draw(img)
    for k, w in zip(grp, words):
        wd = widths[grp.index(k)]
        if k == i: d.rounded_rectangle([x - 12, y - 50, x + wd + 12, y + 50], radius=16, fill=ORANGE + (255,))
        ctext(img, x + wd / 2, y, w, f, WHITE if k <= i else (200, 204, 214), 1 if k <= i else 0.55, stroke=0 if k == i else 5)
        x += wd + sp

def captions(img, sc, lt):
    words = sc["text"].split(); st = word_starts(sc)
    if lt < st[0]: return
    i = max(k for k in range(len(words)) if st[k] <= lt); c0 = (i // 3) * 3; chunk = words[c0:c0 + 3]
    size = 70
    while size > 44 and F(BOLD, size).getlength(" ".join(chunk)) > 860: size -= 2
    f = F(BOLD, size); pop = bo(pr(lt - st[c0], 0, 0.14))
    sp = f.getlength(" "); widths = [f.getlength(w) for w in chunk]
    total = sum(widths) + sp * (len(chunk) - 1); x = W / 2 - total / 2; y = 1460
    d = ImageDraw.Draw(img)
    for k, w in enumerate(chunk):
        if c0 + k > i: break
        if c0 + k == i:
            d.rounded_rectangle([x - 14, y - 52, x + widths[k] + 14, y + 52], radius=18, fill=ORANGE + (255,))
        ctext(img, x + widths[k] / 2, y, w, f, WHITE, 1, scale=0.9 + 0.1 * pop, stroke=5 if c0 + k != i else 0)
        x += widths[k] + sp

def finishing():
    yy, xx = np.mgrid[0:H, 0:W]
    v = 1 - 0.55 * np.clip(((xx - W / 2) / (W * 0.75)) ** 2 + ((yy - H / 2) / (H * 0.7)) ** 2, 0, 1)
    rs = np.random.RandomState(9)
    grains = [np.kron(rs.randn(H // 4, W // 4), np.ones((4, 4)))[..., None] * 2.5 for _ in range(4)]
    return v[..., None].astype(np.float32), [g.astype(np.float32) for g in grains]

def frame(story, tl, total, t, BG, FIN):
    k = max(i for i, (s, _) in enumerate(tl) if s <= t); s0, dur = tl[k]; lt = t - s0
    sc = story["scenes"][k]
    if story.get("mode") == "film":
        img, flash = scene_draw(sc, lt, dur, t, BG)
        img = camera(img, "push", eio(pr(lt, 0, dur)) * 0.6)
        e = eio(pr(lt, dur - FILM_TR, dur)) if k < len(tl) - 1 else 0
        if e > 0:
            nsc = story["scenes"][k + 1]; nlt = lt - dur
            nimg, _ = scene_draw(nsc, nlt, tl[k + 1][1], t, BG)
            nimg = camera(nimg, "push", 0)
            if sc["visual"] in ("image", "shots") and nsc["visual"] in ("image", "shots"):
                img = Image.blend(img, nimg, e)
            else:
                comp = Image.new("RGBA", (W, H), (0, 0, 0, 255))
                comp.alpha_composite(img, (int(-W * e), 0)); comp.alpha_composite(nimg, (int(W * (1 - e)), 0))
                img = comp
        else:
            captions_film(img, sc, lt)
    else:
        img, flash = scene_draw(sc, lt, dur, t, BG)
        img = camera(img, sc.get("cam", "push"), eio(pr(lt, 0, dur)))
        win = 1 - pr(lt, 0, 0.16) if k > 0 else 0
        wout = pr(lt, dur - 0.1, dur) if k < len(tl) - 1 else 0
        img = whip(img, win, 1); img = whip(img, wout, -1)
        captions(img, sc, lt)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, int(W * t / total), 9], fill=ORANGE + (255,))
    lab = story["series"]; f = F(BOLD, 34); pw = f.getlength(lab) + 90
    d.rounded_rectangle([(W - pw) / 2, 200, (W + pw) / 2, 262], radius=31, fill=(14, 14, 20, 200), outline=ORANGE + (255,), width=3)
    d.ellipse([(W - pw) / 2 + 24, 222, (W - pw) / 2 + 42, 240], fill=ORANGE + (255,))
    d.text(((W - pw) / 2 + 58, 208), lab, font=f, fill=WHITE)
    vig, grains = FIN
    a = np.asarray(img.convert("RGB"), np.float32) * vig + grains[int(t * FPS / 3) % 4]
    if flash > 0: a = a + (255 - a) * flash * 0.8
    return np.clip(a, 0, 255).astype(np.uint8)

# ------------------------------------------------------------ audio
SR = 44100
def put(a, x, at):
    p = int(at * SR)
    if p >= len(a) or p < 0: return
    L = min(len(x), len(a) - p); a[p:p + L] += x[:L]

def audio(story, tl, total, path):
    n = int(total * SR); a = np.zeros(n); rs = np.random.RandomState(4)
    T = lambda d: np.arange(int(d * SR)) / SR
    tt = T(0.6); kick = np.sin(2 * np.pi * (45 + 100 * np.exp(-tt * 28)) * tt) * np.exp(-tt * 7)
    hat = rs.randn(int(.04 * SR)) * np.exp(-T(.04) * 110) * 0.18
    beat = 60 / 92
    film = story.get("mode") == "film"
    if film:
        # cinematic bed: slow overlapping chords (Am - F - C - G), no percussion
        chords = [(220.0, 261.6, 329.6), (174.6, 220.0, 261.6), (196.0, 261.6, 329.6), (196.0, 246.9, 293.7)]
        L = 4.0
        for c in range(int(total / L) + 2):
            x = T(L + 1.5); env = np.minimum(1, x / 1.2) * np.minimum(1, np.maximum(0, (L + 1.5 - x)) / 1.5)
            tone = 0
            for f in chords[c % 4]:
                tone = tone + np.sin(2 * np.pi * f * x) + 0.6 * np.sin(2 * np.pi * f * 1.003 * x) + 0.25 * np.sin(2 * np.pi * f * 2 * x)
            tone = tone + 0.8 * np.sin(2 * np.pi * chords[c % 4][0] / 2 * x)        # soft bass note
            trem = 0.85 + 0.15 * np.sin(2 * np.pi * 0.25 * x)
            put(a, tone * env * trem * 0.022, c * L)
    else:
        for b in range(int(total / beat * 2) + 1):
            if b % 2 == 0: put(a, kick * 0.6, b * beat / 2)
            else: put(a, hat, b * beat / 2)
    pad_notes = [(55, 65.4, 82.4), (49, 61.7, 73.4), (43.6, 55, 65.4), (49, 58.3, 73.4)]
    for bar in range(0 if film else int(total / (beat * 4)) + 1):
        x = T(beat * 4); env = np.minimum(1, x * 3) * np.minimum(1, (beat * 4 - x) * 3)
        tone = sum(np.sin(2 * np.pi * f * x) + 0.4 * np.sin(4 * np.pi * f * x) for f in pad_notes[bar % 4])
        put(a, tone * env * 0.05, bar * beat * 4)
    def whoosh(d=0.35, up=True):
        x = np.linspace(0, 1, int(d * SR)); w = rs.randn(len(x))
        k = 6 + 30 * (x if up else 1 - x); out = np.zeros_like(w); acc = 0
        for i in range(len(w)):  # one-pole lowpass with moving cutoff
            al = 1 / (1 + k[i] * 0.4); acc = acc + al * (w[i] - acc); out[i] = acc
        return out * np.sin(np.pi * x) ** 2 * 1.6
    def impact():
        x = T(1.2); return (np.sin(2 * np.pi * (35 + 80 * np.exp(-x * 10)) * x) * np.exp(-x * 3.5) + rs.randn(len(x)) * np.exp(-x * 20) * 0.35)
    def riser(d=1.4):
        x = T(d); f = 200 + 1600 * (x / d) ** 2
        return (np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.15 + rs.randn(len(x)) * 0.12) * (x / d) ** 2
    def tick():
        x = T(.03); return np.sin(2 * np.pi * 2400 * x) * np.exp(-x * 200) * 0.25
    def sparkle():
        out = np.zeros(int(1.2 * SR))
        for k in range(7):
            x = T(.25); tone = np.sin(2 * np.pi * (1800 + 300 * k) * x) * np.exp(-x * 18) * 0.12
            p = int(k * 0.12 * SR); out[p:p + len(tone)] += tone[:len(out) - p]
        return out
    W1 = whoosh()
    if story.get("mode") == "film":
        xb = T(2.5); boom = np.sin(2 * np.pi * (42 + 30 * np.exp(-xb * 6)) * xb) * np.minimum(1, xb * 40) * np.exp(-xb * 1.6) * 0.5
        for k, (s0, d0) in enumerate(tl):
            sc = story["scenes"][k]
            rt = film_reveal_time(sc, d0)
            if rt is not None and sc.get("big"): put(a, boom, s0 + rt)
        tl_iter = []
    else:
        tl_iter = tl
    for k, (s, d) in enumerate(tl_iter):
        sc = story["scenes"][k]; fx = sc.get("sfx")
        if k > 0: put(a, W1, s - 0.12)
        if fx == "impact": put(a, impact(), s + (0.45 if sc["visual"] == "faceoff" else 0.3))
        if fx == "impact_late": put(a, impact(), s + (1.4 if sc["visual"] == "quote" else 1.2))
        if fx == "crack": put(a, impact() * 1.1, s + 0.9); put(a, rs.randn(int(.25 * SR)) * np.exp(-T(.25) * 18) * 0.6, s + 0.9)
        if fx == "riser": put(a, riser(min(1.4, d)), s + d - min(1.4, d))
        if fx == "sparkle": put(a, sparkle(), s + 0.3)
        if fx == "counter":
            for j in range(14): put(a, tick(), s + 0.1 + 1.3 * (1 - (1 - j / 14) ** (1 / 3)))
            put(a, impact(), s + 1.4)
    vo = np.zeros(n); has_vo = False
    for k, (s0, d0) in enumerate(tl):
        vp = story["scenes"][k].get("voice")
        if vp and os.path.exists(vp):
            with wave.open(vp) as wf:
                sr = wf.getframerate(); x = np.frombuffer(wf.readframes(wf.getnframes()), np.int16).astype(np.float64) / 32768
                if wf.getnchannels() == 2: x = x.reshape(-1, 2).mean(1)
            if sr != SR: x = np.interp(np.arange(int(len(x) * SR / sr)) * sr / SR, np.arange(len(x)), x)
            put(vo, x * 1.0, s0 + VLEAD); has_vo = True
    if has_vo:
        env = np.convolve(np.abs(vo), np.ones(2205) / 2205, "same"); duck = 1 - 0.55 * np.clip(env * 12, 0, 1)
        a = a * 0.6 * duck + vo * 0.95
    a = np.tanh(a * 1.1) * 0.85
    fade = int(0.3 * SR); a[-fade:] *= np.linspace(1, 0.3, fade)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(SR); wf.writeframes((a * 32767).astype(np.int16).tobytes())

# ------------------------------------------------------------ main
def timeline(story):
    t, out = 0.0, []
    try: prep_hud(story)
    except Exception as ex: print("hud error:", ex)
    for sc in story["scenes"]:
        if story.get("mode") == "film":
            v_ = sc.get("voice_len") or len(sc["text"].split()) * 0.40
            d = VLEAD + v_ + FILM_HOLD + FILM_TR
        else:
            d = (sc["voice_len"] + VLEAD + VTAIL) if sc.get("voice_len") else max(1.8, len(sc["text"].split()) * SPW + 0.6)
        if sc.get("visual") in ("counter_reveal", "compare", "flip", "quote", "merge", "letter") and d < 2.6: d = 2.6
        out.append((t, d)); t += d
    return out, t

def backgrounds(story):
    BG = {}
    for k, sc in enumerate(story["scenes"]):
        v = sc["visual"]
        bgk = sc.get("bg")
        if v in ("image", "shots"): BG[id(sc)] = Image.new("RGBA", (W, H), (0, 0, 0, 255)); continue
        if v == "factory": BG[id(sc)] = city_bg() if sc.get("new") else hills_bg(); continue
        if v in ("showroom", "office"): BG[id(sc)] = stage_bg(k, (16, 12, 14), (44, 26, 22), (255, 200, 150), 1300); continue
        if v in ("repairs",): BG[id(sc)] = stage_bg(k, (20, 8, 10), (40, 16, 18), RED, 1300); continue
        if v in ("workshop", "clutch_reveal"): BG[id(sc)] = stage_bg(k, (14, 16, 22), (34, 36, 44), (200, 220, 255), 1300); continue
        if v == "stars": BG[id(sc)] = night_bg()
        elif bgk == "city" or v == "car_drive" and not sc.get("old"): BG[id(sc)] = city_bg()
        elif bgk == "night": BG[id(sc)] = night_bg()
        elif v in ("hills_year", "tractor_drive") or sc.get("old"): BG[id(sc)] = hills_bg()
        elif v in ("gear_break",): BG[id(sc)] = stage_bg(k, (20, 8, 10), (40, 16, 18), RED)
        elif v in ("coins",): BG[id(sc)] = stage_bg(k, (16, 14, 8), (40, 30, 12), GOLD, 1290)
        elif v in ("hero", "counter_reveal"): BG[id(sc)] = stage_bg(k, (14, 10, 8), (46, 22, 10), ORANGE, 1265)
        else: BG[id(sc)] = stage_bg(k)
    return BG

if __name__ == "__main__":
    story = json.load(open(sys.argv[1])); out = sys.argv[2]; os.makedirs(out, exist_ok=True)
    tl, total = timeline(story); BG = backgrounds(story); FIN = finishing()
    if "--stills" in sys.argv:
        ims = []
        for k, (s, d) in enumerate(tl):
            ims.append(Image.fromarray(frame(story, tl, total, s + min(d * 0.75, 2.4), BG, FIN)))
        sheet = Image.new("RGB", (W * 7, H * 2))
        for i, im in enumerate(ims[:14]): sheet.paste(im, ((i % 7) * W, (i // 7) * H))
        sheet.resize((W * 7 // 4, H * 2 // 4)).save(os.path.join(out, "sheet.jpg"), quality=85)
        print([round(x, 2) for _, x in tl], round(total, 1)); sys.exit()
    wav = os.path.join(out, story["id"] + ".wav"); audio(story, tl, total, wav)
    final = os.path.join(out, f"btb_{story['id']}.mp4"); tmp = final[:-4] + ".tmp.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "-", "-i", wav, "-vf", "eq=contrast=1.07:saturation=1.14", "-c:v", "libx264", "-crf", "21", "-maxrate", "6M", "-bufsize", "12M", "-preset", "veryfast", "-pix_fmt", "yuv420p",
           "-af", "loudnorm=I=-15:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "160k", "-ac", "2", "-ar", "44100", "-shortest", "-movflags", "+faststart", tmp]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for i in range(int(total * FPS)): p.stdin.write(frame(story, tl, total, i / FPS, BG, FIN).tobytes())
    p.stdin.close()
    if p.wait() == 0: os.replace(tmp, final); os.remove(wav); print("ok", final, round(total, 1))
