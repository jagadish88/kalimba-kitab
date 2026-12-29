#!/usr/bin/env python3
"""Thumbnail (1080x1920) for the underline Short: a kalimba seen from above, tines at the top, a tab line
on a paper card below it, the one question, and a thick arrow pointing at the underline.
Brand look as underline_short.py (cream, rust, ochre; Outfit; small wordmark bottom-right).

    source ~/activate
    python scripts/shorts/underline_thumbnail.py -o data/intermediate_data/shorts/underline_thumbnail.png
"""
import argparse, math, os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
FONTS = os.path.join(ROOT, "scripts/ktab_to_video/fonts")
BRAND = os.path.join(ROOT, "data/raw_data/image/brand")

ap = argparse.ArgumentParser()
ap.add_argument("-o", "--out", default="underline_thumbnail.png")
args = ap.parse_args()

K = 2                                   # drawn at twice the size, then reduced: smooth edges
W, H = 1080 * K, 1920 * K
CREAM, RUST, SIENNA, OCHRE, ROSE = (252, 248, 242), (140, 41, 2), (168, 92, 62), (216, 163, 76), (218, 185, 170)
ARROW = (222, 78, 18)                   # a hot orange: the one loud thing on the page
WOOD_LIGHT, WOOD_DARK = (205, 140, 82), (150, 88, 44)

def font(size, weight="SemiBold"):
    f = ImageFont.truetype(os.path.join(FONTS, "Outfit[wght].ttf"), int(size * K))
    f.set_variation_by_name(weight)
    return f

def P(*v):                              # design units (1080 wide) -> canvas
    return tuple(x * K for x in v)

img = Image.new("RGB", (W, H), CREAM)

# ---------------- background: the banner's faint wavy staff near the bottom ----------------
lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
for k in range(5):
    pts = [P(x, 1760 + k * 13 + 34 * math.sin(x / 210 + 0.6)) for x in range(-10, 1100, 8)]
    d.line(pts, fill=ROSE + (90 - 12 * abs(k - 2),), width=3 * K)
img.paste(lay, (0, 0), lay)

# ---------------- the kalimba: a line drawing, hanging from the top edge as on the book cover ----------------
def shadow(box, r, off=14, blur=22, alpha=90):
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle(P(box[0] + off * .3, box[1] + off, box[2] + off * .3, box[3] + off),
                                         radius=r * K, fill=(70, 35, 10, alpha))
    img.paste(sh.filter(ImageFilter.GaussianBlur(blur * K)), (0, 0), sh.filter(ImageFilter.GaussianBlur(blur * K)))

# 17 tines in the C kalimba's order, octave dots over the digit; the 1 tines (C) in the second colour
LAYOUT = [(2, 2), (7, 1), (5, 1), (3, 1), (1, 1), (6, 0), (4, 0), (2, 0), (1, 0),
          (3, 0), (5, 0), (7, 0), (2, 1), (4, 1), (6, 1), (1, 2), (3, 2)]
PALE_OCHRE = (246, 228, 196)
LAYOUT = LAYOUT[4:13]                    # nine tines from the middle: fewer, bigger
N, TW, X0, X1 = 9, 72, 90, 990
pitch = (X1 - X0 - TW) / (N - 1)
LINE = 5                                   # stroke width of the drawing
BAR = (30, 30, 1050, 104)                  # the top bar the tines hang from
BRIDGE_Y = 168                             # the thin bridge they pass over
f_tine = font(52, "Bold")
d = ImageDraw.Draw(img)
for i, (deg, oct_) in enumerate(LAYOUT):
    x = X0 + i * pitch
    tip = 600 - abs(i - 4) * 40            # V: the middle tine longest
    ink, fill = ((200, 132, 36), PALE_OCHRE) if deg == 1 else (RUST, (255, 253, 249))
    d.rounded_rectangle(P(x, 60, x + TW, tip), radius=TW * K // 2, fill=fill, outline=ink, width=LINE * K)
    d.line(P(x + TW * .3, BRIDGE_Y + 30, x + TW * .3, tip - 130), fill=ink + (0,) if False else
           tuple(int(c + (255 - c) * .55) for c in ink), width=2 * K)                 # a thin highlight
    ny = tip - 44
    d.text(P(x + TW / 2, ny), str(deg), font=f_tine, fill=ink, anchor="ms")
    for o in range(oct_):
        cy = ny - 56 - o * 15
        d.ellipse(P(x + TW / 2 - 6, cy - 6, x + TW / 2 + 6, cy + 6), fill=ink)
# the bridge and the top bar, drawn over the tines
d.rounded_rectangle(P(22, BRIDGE_Y - 9, 1058, BRIDGE_Y + 9), radius=9 * K, fill=CREAM, outline=RUST, width=LINE * K)
d.rounded_rectangle(P(*BAR), radius=22 * K, fill=CREAM, outline=RUST, width=LINE * K)
for sx in (70, 1010):                                                              # its two screws
    d.ellipse(P(sx - 15, 67 - 15, sx + 15, 67 + 15), outline=RUST, width=4 * K)
    d.line(P(sx - 9, 67 + 6, sx + 9, 67 - 6), fill=RUST, width=4 * K)

# ---------------- the tab line on a paper card ----------------
CX0, CY0, CX1, CY1 = 110, 810, 970, 1120
shadow((CX0, CY0, CX1, CY1), 26, off=10, blur=14, alpha=70)
d = ImageDraw.Draw(img)
d.rounded_rectangle(P(CX0, CY0, CX1, CY1), radius=26 * K, fill=(255, 253, 249), outline=(232, 214, 200), width=2 * K)
S = 210
f_num = font(S)
dw = f_num.getlength("0") / K
notes = [(1, 0), (2, 0), (3, 1), (4, 0)]
gap = 64
x0 = 540 - (4 * dw + 3 * gap) / 2
base = 1010
target = None
for i, (deg, u) in enumerate(notes):
    x = x0 + i * (dw + gap)
    d.text(P(x + dw / 2, base), str(deg), font=f_num, fill=RUST, anchor="ms")
    if u:
        ul = max(2, S * .045) * 1.6                     # a little bolder than in the videos: it must read small
        y = base + .16 * S
        d.rounded_rectangle(P(x - .03 * S, y, x + dw + .03 * S, y + ul), radius=ul / 2 * K, fill=RUST)
        target = (x + dw + .03 * S, y + ul / 2)          # the underline's right end

# ---------------- the question ----------------
f_q = font(118, "Bold")
d.text(P(540, 1370), "What does this", font=f_q, fill=RUST, anchor="ms")
d.text(P(540, 1515), "underline mean?", font=f_q, fill=RUST, anchor="ms")

# ---------------- what it is about: KALIMBA TABS, spaced capitals between two rules ----------------
f_k = font(62, "Bold")
txt = "KALIMBA  TABS"
tw = sum(f_k.getlength(c) + 10 * K for c in txt) / K - 10
x = 540 - tw / 2; ky = 728                 # between the tines and the card: a heading for the tab line
for c in txt:
    d.text(P(x, ky), c, font=f_k, fill=(200, 132, 36), anchor="ls"); x += f_k.getlength(c) / K + 10
for x0_, x1_ in ((150, 540 - tw / 2 - 30), (540 + tw / 2 + 30, 930)):
    d.line(P(x0_, ky - 22, x1_, ky - 22), fill=(200, 132, 36), width=4 * K)

# ---------------- the arrow: from beside the question up to the underline ----------------
def bezier(p0, p1, p2, p3, n=80):
    t = np.linspace(0, 1, n)[:, None]
    return ((1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3)
tx, ty = target
p0 = np.array([990, 1270.])                 # starts at the right, between card and question
p3 = np.array([tx + 14, ty + 16])           # ends just past the underline's end, below-right of it
p1 = np.array([1060, 1160.]); p2 = np.array([tx + 170, ty + 110])
pts = bezier(p0, p1, p2, p3, 400)
head = 92
# stop the shaft short of the tip so the head carries the point
dirv = pts[-1] - pts[-6]; dirv /= np.linalg.norm(dirv)
tip = pts[-1]
shaft = [p for p in pts if np.dot(p - tip, dirv) < -head * .6]
lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); dl = ImageDraw.Draw(lay)
for col, wdt in (((255, 253, 249, 255), 54), (ARROW + (255,), 36)):       # a cream halo, then the arrow
    rr = wdt / 2
    for p in shaft:                                                         # the shaft: round stamps, smooth
        dl.ellipse(P(p[0] - rr, p[1] - rr, p[0] + rr, p[1] + rr), fill=col)
    nrm = np.array([-dirv[1], dirv[0]])
    grow = (wdt - 36) / 2
    a = tip + dirv * grow
    b = tip - dirv * (head + grow) + nrm * (head * .62 + grow)
    c = tip - dirv * (head + grow) - nrm * (head * .62 + grow)
    dl.polygon([P(*a), P(*b), P(*c)], fill=col)
img.paste(lay, (0, 0), lay)

# ---------------- the wordmark, small, bottom-right ----------------
wm = Image.open(os.path.join(BRAND, "wordmark.png"))
ww = 170 * K
wm = wm.resize((ww, round(wm.height * ww / wm.width)), Image.LANCZOS)
wm.putalpha(wm.getchannel("A").point(lambda v: int(v * .9)))
img.paste(wm, (W - wm.width - 48 * K, H - wm.height - 52 * K), wm)

img = img.resize((1080, 1920), Image.LANCZOS)
img.save(args.out, optimize=True)
print("wrote", args.out, os.path.getsize(args.out) // 1024, "KB")
