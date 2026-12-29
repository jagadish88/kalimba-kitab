#!/usr/bin/env python3
"""YouTube Short (1080x1920): what the underlines in a kalimba tab mean.

The same four notes, 1 2 3 4, are played with different lengths in a gentle progression:
no underline (1 beat each), one underlined note, two underlined notes in a row (they share
one beat), all four underlined, then double underlines (a quarter beat). The answer comes
right after the title ("Each underline halves the note's duration. Let's see."); under 30 s at 120 bpm. Under the numbers a
beat ruler shows each note as a block as long as it lasts, with a playhead; soft ticks mark
the beats. Styled like the channel banner (cream, rust, ochre; the wordmark cut from the banner; Outfit,
a free geometric sans close to the banner's lettering); underline geometry and kalimba voice
match kalimba_video.py.

    source ~/activate
    python scripts/shorts/underline_short.py -o data/intermediate_data/shorts/underline_short.mp4
"""
import argparse, json, os, subprocess, sys, tempfile, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
FONTS = os.path.join(ROOT, "scripts/ktab_to_video/fonts")

ap = argparse.ArgumentParser()
ap.add_argument("-o", "--out", default="underline_short.mp4")
ap.add_argument("--bpm", type=float, default=120)
ap.add_argument("--tick", type=float, default=-20, help="beat tick level vs kalimba, dB")
ap.add_argument("--only", type=int, default=None, help="render one step only (quick look)")
args = ap.parse_args()

W, H, FPS, SR = 1080, 1920, 30, 44100
BEAT = 60 / args.bpm
# brand palette, sampled from the YouTube banner (data/raw_data/image/brand/youtube_banner.png)
CREAM, RUST, SIENNA = (252, 248, 242), (140, 41, 2), (168, 92, 62)
OCHRE, ROSE, PALE_OCHRE = (216, 163, 76), (218, 185, 170), (233, 205, 159)
HILITE = (208, 143, 46)        # ochre, a shade deeper so a highlighted digit reads on cream
BODY = (110, 64, 44)           # body text: brown between rust and sienna
PENDING = (241, 228, 219)      # a note block not played yet
RULE = (230, 214, 203)
BRAND = os.path.join(ROOT, "data/raw_data/image/brand")

# (notes as (degree, underlines), heading, explanation). Same numbers, different lengths.
STEPS = [
    ([(1, 0), (2, 0), (3, 0), (4, 0)], "No underline", "Each note gets one beat."),
    ([(1, 0), (2, 0), (3, 1), (4, 0)], "One underline", "Half a beat:\nthe next note comes sooner."),
    ([(1, 0), (2, 1), (3, 1), (4, 0)], "Two in a row", "Two half beats\nshare one beat."),
    ([(1, 1), (2, 1), (3, 1), (4, 1)], "All underlined", "Twice as fast:\nfour notes in two beats."),
    ([(1, 0), (2, 1), (3, 2), (4, 2)], "Double underline", "A quarter beat:\ntwo of them make half a beat."),
    ([(1, 2), (2, 2), (3, 2), (4, 2)], "All double", "Four quarters\nfit in one beat."),
]
# the last slide, in the same format as the steps: 1, two halves, four quarters = 3 beats
SUMMARY = ([(1, 0), (1, 1), (1, 1), (1, 2), (1, 2), (1, 2), (1, 2)], "In short", "Each underline halves\nthe note\u2019s duration.")
END_HOLD = 1.2               # the summary stays on screen after its last note
PLAYS = 1                    # kept under 30 s: each step is played once
TITLE_T, ANSWER_T, GAP_T = 1.8, 2.6, 0.25   # title, answer, pause between steps (s)
READ_T = 0.7                 # time to read a step before its count-in
RULER_SPAN = 4               # beats on the ruler, the same in every step
LEAD = 1                     # ticks before the first note of each step (count-in)
SEMI = {1: 0, 2: 2, 3: 4, 4: 5, 5: 7, 6: 9, 7: 11}

def dur(u):
    return 0.5 ** u

# ---------------- timeline ----------------
# segments: ("title"/"answer", t0, t1) / ("step", t0, t1, k, first_note_time, length_in_beats)
segs, plucks, ticks = [], [], []
segs.append(("title", 0, TITLE_T))
segs.append(("answer", TITLE_T, TITLE_T + ANSWER_T))        # the answer straight away
t = TITLE_T + ANSWER_T
for k, (notes, _, _) in enumerate(STEPS + [SUMMARY]):         # k == len(STEPS): the summary
    if args.only is not None and k != args.only:
        continue
    beats = sum(dur(u) for _, u in notes)
    span = int(np.ceil(beats))                   # one pass, in whole beats
    t0 = t
    first = t0 + READ_T + LEAD * BEAT
    for b in range(LEAD):
        ticks.append(t0 + READ_T + b * BEAT)
    for p in range(PLAYS):
        s = first + p * span * BEAT
        x = s
        for deg, u in notes:
            plucks.append((x, deg))
            x += dur(u) * BEAT
        for b in range(span):
            ticks.append(s + b * BEAT)
    t1 = first + PLAYS * span * BEAT + (END_HOLD if k == len(STEPS) else GAP_T)
    segs.append(("step", t0, t1, k, first, span))
    t = t1
TOTAL = t

# ---------------- audio (kalimba voice from kalimba_video.py) ----------------
def kalimba_voice(deg, hi=0):
    L = int(3.5 * SR); tt = np.arange(L) / SR
    f = 261.63 * 2 ** ((SEMI[deg] + 12 * hi) / 12)
    r = f / 261.63
    tilt = min(1.0, (523.25 / f) ** 1.3)
    k1 = 3.3 * r ** 0.48 * max(1.0, (f / 523.25) ** 0.3)
    a = (0.85 * np.sin(2*np.pi*f*tt) + 0.15 * np.sin(2*np.pi*f*1.0012*tt + 0.9)) * np.exp(-tt*k1)
    ratio = 6.0 + 0.23 * min(1.0, np.log2(r) / 1.5)
    oct_ = [0.0, 0.583, 1.0, 1.417, 1.75, 2.0, 2.333]
    amp = np.interp(np.log2(r), oct_, [0.272, 0.945, 1.094, 0.430, 0.273, 0.203, 0.158])
    k2 = np.interp(np.log2(r), oct_, [4.6, 16.1, 21.5, 29.9, 29.9, 26.1, 36.1])
    a += amp * np.sin(2*np.pi*ratio*f*tt + 0.3) * np.exp(-tt*k2)
    a += 0.045 * np.sin(2*np.pi*2*f*tt) * np.exp(-tt*k1*1.3)
    a += 0.08 * np.sin(2*np.pi*300*tt) * np.exp(-tt*22)
    return 0.34 * tilt * a * np.minimum(1, tt / 0.0015)

def tick_sound():
    """a soft wooden tick"""
    tt = np.arange(int(0.08 * SR)) / SR
    rng = np.random.default_rng(3)
    n = np.convolve(rng.standard_normal(len(tt)), np.ones(6) / 6, mode="same")
    return (0.6 * np.sin(2*np.pi*1400*tt) + 0.4 * n) * np.exp(-tt * 70)

audio = np.zeros(int((TOTAL + 4) * SR))
voices, ring = {}, {}
for st, deg in plucks:
    i = int(st * SR)
    if deg in ring:                              # re-plucking a tine damps its old ring
        j0, tone0 = ring[deg]
        tail = tone0[i - j0:]
        k = min(int(0.03 * SR), len(tail))
        ramp = np.zeros(len(tail)); ramp[:k] = np.linspace(1, 0, k)
        audio[i:i + len(tail)] -= tail * (1 - ramp)
    tone = voices.setdefault(deg, kalimba_voice(deg))
    audio[i:i + len(tone)] += tone
    ring[deg] = (i, tone)
tk = tick_sound()
rms = lambda x: np.sqrt(np.mean(x[np.abs(x) > 1e-4] ** 2))
tk *= rms(audio) / rms(tk) * 10 ** (args.tick / 20)
tick_track = np.zeros_like(audio)
for st in ticks:
    i = int(st * SR); tick_track[i:i + len(tk)] += tk
audio += tick_track
audio = audio[:int(TOTAL * SR)]
irt = np.arange(int(1.2 * SR)) / SR                # light stereo reverb, as kalimba_video.py
nfft = 1 << (len(audio) + len(irt)).bit_length()
spec = np.fft.rfft(audio, nfft)
chans = []
for seed in (1, 2):
    tail = np.random.default_rng(seed).standard_normal(len(irt)) * np.exp(-irt * 5.0)
    tail[:int(0.012 * SR)] = 0
    tail *= 0.25 / np.sqrt(np.sum(tail ** 2)); tail[0] = 1
    chans.append(np.fft.irfft(spec * np.fft.rfft(tail, nfft), nfft)[:len(audio)])
stereo = np.stack(chans, 1)
fe = len(audio); fs = fe - int(0.8 * SR)
stereo[fs:] *= np.linspace(1, 0, fe - fs)[:, None]
stereo = stereo / np.max(np.abs(stereo)) * 0.9
tmp = tempfile.mkdtemp()
raw = os.path.join(tmp, "raw.wav")
with wave.open(raw, "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((stereo * 32767).astype(np.int16).tobytes())
LN = "acompressor=threshold=-24dB:ratio=3:attack=5:release=250:makeup=2,equalizer=f=950:width_type=o:width=1.2:g=-4,loudnorm=I=-14:TP=-1.5:LRA=11"
meas = subprocess.run(["ffmpeg", "-hide_banner", "-i", raw, "-af", LN + ":print_format=json", "-f", "null", "-"],
                      capture_output=True, text=True).stderr
m = json.loads(meas[meas.rindex("{"):meas.rindex("}") + 1])
wav = os.path.join(tmp, "a.wav")
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-af",
                LN + f":measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
                     f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true",
                "-ar", str(SR), wav], check=True)

# ---------------- drawing ----------------
def font(size, weight="SemiBold"):
    f = ImageFont.truetype(os.path.join(FONTS, "Outfit[wght].ttf"), size)
    f.set_variation_by_name(weight)
    return f

F_NUM = font(210)
F_HEAD = font(86)
F_TXT = font(56, "Regular")
F_LAB = font(40, "Medium")
F_RUL = font(44, "Medium")
F_BLK = font(60)
F_TITLE = font(140)
F_SUB = font(58, "Regular")
F_ANS = font(104)
F_ANS_BIG = font(150, "Bold")
F_SMALL = font(40, "Regular")
WORDMARK = Image.open(os.path.join(BRAND, "wordmark.png"))

def wordmark(width, alpha=1.0):
    im = WORDMARK.resize((width, round(WORDMARK.height * width / WORDMARK.width)), Image.LANCZOS)
    if alpha < 1:
        im.putalpha(im.getchannel("A").point(lambda v: int(v * alpha)))
    return im

def make_background():
    """cream, with a faint wavy staff near the bottom, as on the banner"""
    img = Image.new("RGB", (W, H), CREAM)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    for k in range(5):                                    # wavy staff near the bottom
        pts = [(x, 1735 + k * 13 + 34 * np.sin(x / 210 + 0.6)) for x in range(-10, W + 20, 8)]
        fade = 90 - 12 * abs(k - 2)
        d.line(pts, fill=ROSE + (fade,), width=3)
    img.paste(lay, (0, 0), lay)
    return img
BG = make_background()

def centred_text(d, y, txt, f, fill, spacing=1.28):
    for i, line in enumerate(txt.split("\n")):
        d.text((W / 2, y + i * f.size * spacing), line, font=f, fill=fill, anchor="ms")

def draw_note(d, x, base, deg, u, f, ink, S):
    """digit with its underlines, geometry as kalimba_video.py (S = font size)"""
    dw = f.getlength("0")
    d.text((x + dw / 2, base), str(deg), font=f, fill=ink, anchor="ms")   # centred over its underline
    ul_w = max(2, int(S * 0.045)); step = ul_w + max(3, int(S * 0.075))
    y = base + 0.16 * S
    for lvl in range(u):
        yb = y + lvl * step
        d.rounded_rectangle([x - 0.03 * S, yb, x + dw + 0.03 * S, yb + ul_w], radius=ul_w // 2, fill=ink)

def ease(a):
    a = min(1, max(0, a)); return a * a * (3 - 2 * a)

def fade_in(img, now, t0, dt=0.45):
    a = ease((now - t0) / dt)
    return img if a >= 1 else Image.blend(BG, img, a)

def logo(img):
    """small wordmark in the bottom-right corner"""
    wm = wordmark(170, 0.9)
    img.paste(wm, (W - wm.width - 48, H - wm.height - 52), wm)

def progress(d, k):
    """six dots, the current step in ochre"""
    n, gap = len(STEPS), 34
    x0 = W / 2 - (n - 1) * gap / 2
    for i in range(n):
        r = 9 if i == k else 6
        col = OCHRE if i == k else (RUST if i < k else ROSE)
        d.ellipse([x0 + i * gap - r, 170 - r, x0 + i * gap + r, 170 + r], fill=col)

def title_card(now):
    img = BG.copy(); d = ImageDraw.Draw(img)
    centred_text(d, 560, "What do the\nunderlines\nmean in\nKalimba tabs?", F_TITLE, RUST, 1.12)
    centred_text(d, 1190, "Same notes, different lengths", F_SUB, SIENNA)
    S = 150; f = font(S); dw = f.getlength("0")
    x0 = W / 2 - (4 * dw + 3 * 70) / 2
    for i, (deg, u) in enumerate([(1, 0), (2, 1), (3, 2), (4, 2)]):
        draw_note(d, x0 + i * (dw + 70), 1500, deg, u, f, [RUST, SIENNA, OCHRE, OCHRE][i], S)
    logo(img)
    return img

def answer_card(now):
    t0 = segs[1][1]
    img = BG.copy(); logo(img); d = ImageDraw.Draw(img)
    d.text((W / 2, 700), "Each underline", font=F_ANS, fill=RUST, anchor="ms")
    d.text((W / 2, 880), "halves", font=F_ANS_BIG, fill=HILITE, anchor="ms")   # the key word, big
    d.text((W / 2, 1020), "the note\u2019s duration.", font=F_ANS, fill=RUST, anchor="ms")
    a = ease((now - (t0 + 0.9)) / 0.4)                     # "Let's see." comes in a moment later
    if a > 0:
        col = tuple(int(c0 + (c1 - c0) * a) for c0, c1 in zip(CREAM, SIENNA))
        d.text((W / 2, 1330), "Let\u2019s see.", font=F_SUB, fill=col, anchor="ms")
    return fade_in(img, now, t0)

RX0, RX1, RY = 110, W - 110, 1330          # beat ruler
def step_frame(seg, now):
    _, t0, t1, k, first, span = seg
    notes, head, text = (STEPS + [SUMMARY])[k]
    img = BG.copy(); logo(img); d = ImageDraw.Draw(img)
    if k < len(STEPS):
        progress(d, k)
    d.text((W / 2, 340), head, font=F_HEAD, fill=RUST, anchor="ms")
    centred_text(d, 460, text, F_TXT, BODY)
    pos = (now - first) / BEAT
    p = int(pos // span) if pos >= 0 else -1
    inpass = pos - p * span if 0 <= p < PLAYS else None
    after = pos >= PLAYS * span                   # played through: every block stays filled
    starts = np.cumsum([0] + [dur(u) for _, u in notes])
    active = None
    if inpass is not None:
        for i in range(len(notes)):
            if starts[i] <= inpass < (starts[i + 1] if i + 1 < len(notes) else span):
                active = i
    # the tab line, centred; shorter notes sit closer together, as in a tab
    S, gk = 210, 1.0                          # to fit (the summary has 7 notes): close the gaps, then shrink
    while True:
        f = font(S) if S != 210 else F_NUM
        dw = f.getlength("0")
        gaps = [gk * g * S / 210 for g in (110 if u == 0 else 70 if u == 1 else 50 for _, u in notes)]
        width = len(notes) * dw + sum(gaps[:-1])
        if width <= W - 120 or S <= 110:
            break
        if gk > 0.8:
            gk -= 0.05
        else:
            S -= 5
    x, base = (W - width) / 2, 990
    for i, (deg, u) in enumerate(notes):
        draw_note(d, x, base, deg, u, f, HILITE if i == active else RUST, S)
        x += dw + gaps[i]
    # beat ruler: numbered beats, a block as long as each note, a playhead
    bw = (RX1 - RX0) / RULER_SPAN
    for b in range(RULER_SPAN + 1):
        X = RX0 + b * bw
        d.line([X, RY - 14, X, RY + 124], fill=RULE, width=3)
        if b < RULER_SPAN:
            on = inpass is not None and int(inpass) == b
            d.text((X + bw / 2, RY - 34), str(b + 1), font=F_RUL, fill=RUST if on else ROSE, anchor="ms")
    for i, (deg, u) in enumerate(notes):
        a, b = RX0 + starts[i] * bw + 5, RX0 + starts[i + 1] * bw - 5
        done = after or (inpass is not None and inpass >= starts[i])
        fill = OCHRE if i == active else (RUST if done else PENDING)
        d.rounded_rectangle([a, RY + 10, b, RY + 100], radius=18, fill=fill)
        tf = F_BLK if b - a > 60 else F_LAB
        d.text(((a + b) / 2, RY + 55), str(deg), font=tf, fill=CREAM if (done or i == active) else SIENNA, anchor="mm")
    if inpass is not None:
        X = RX0 + inpass * bw
        d.line([X, RY - 6, X, RY + 116], fill=SIENNA, width=4)
    d.text((W / 2, RY + 172), "beats", font=F_SMALL, fill=ROSE, anchor="ms")
    return fade_in(img, now, t0)

frames = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", wav,
                           "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-b:a", "256k", "-shortest", args.out], stdin=subprocess.PIPE)
TITLE = title_card(0)
for fi in range(int(TOTAL * FPS)):
    now = fi / FPS
    seg = next((s for s in segs if s[1] <= now < s[2]), segs[-1])
    if seg[0] == "title":
        img = TITLE
        if now > seg[2] - 0.4:                       # fade the title out into the first step
            img = Image.blend(TITLE, BG, ease((now - (seg[2] - 0.4)) / 0.4))
    elif seg[0] == "answer":
        img = answer_card(now)
    elif seg[0] == "step":
        img = step_frame(seg, now)
    frames.stdin.write(img.tobytes())
frames.stdin.close()
if frames.wait():
    sys.exit("ffmpeg failed")
print(f"wrote {args.out}  ({TOTAL:.1f} s)")
