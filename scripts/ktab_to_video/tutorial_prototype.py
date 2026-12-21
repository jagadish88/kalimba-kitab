#!/usr/bin/env python3
"""Prototype "figure out the melody by ear" tutorial video.

The tab's lines are taught one at a time, each on its own page (lyrics only at
first), in three steps:
  1. Listen  - the singer's line plays; each syllable turns bold as it is sung.
  2. Find the notes - one word per round, each round starting again from the
     line's first word: the singer up to the new word (a faint "?" under it), the
     kalimba plays the words already found (at --bpm), then the new word's notes
     are plucked and appear one by one, in a warm accent that settles to black.
     Neighbouring words with the same notes, and a two-note word next to a
     one-note word, are found together in one round.
  3. Play it - the kalimba plays the line at --bpm, the word being played bold,
     as in kalimba_video.py.
It ends on plain paper (the same paper as kalimba_video.py), ready to be joined
to the front of the song's tab video.

The kalimba sound is rendered by kalimba_video.py (each line, and one pluck per
distinct note), so it matches the song videos.  Syllable times come from
scripts/vocal_melody/align_lyrics.py (csv: word,start,end in the full recording;
its rows must start with the tab's syllables, in order).

    python scripts/ktab_to_video/tutorial_prototype.py stanza.ktab vocals.wav syllables.csv \
        --clip-start 33 --bpm 160 -o tutorial.mp4
"""
import argparse, csv, re, os, subprocess, sys, tempfile, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
import ktab

ap = argparse.ArgumentParser()
ap.add_argument("tab"); ap.add_argument("vocals"); ap.add_argument("syllables")
ap.add_argument("--clip-start", type=float, default=0.0, help="time of the vocals file's start in the recording")
ap.add_argument("--bpm", type=float, default=160)
ap.add_argument("--paper", default=os.path.join(ROOT, "data/raw_data/image/paper_texture_brown.png"))
ap.add_argument("--vocal-db", type=float, default=-1.0, help="voice level relative to the kalimba lines, by RMS (dB)")
ap.add_argument("--pairs", default="", help="comma-separated tutorial line numbers (1 = first) whose notes are found two words a round")
ap.add_argument("--whole", default="", help="comma-separated tutorial line numbers taught whole: the singer's line, "
                "then the kalimba plays it with its notes appearing (no word-by-word rounds)")
ap.add_argument("--retune", default="", help='kalimba_video.py --retune, e.g. "F:F#" (default: from the tab\'s @retune header)')
ap.add_argument("-o", "--out", default="tutorial.mp4")
args = ap.parse_args()

SR, FPS, W, H = 44100, 30, 1920, 1080
FADE = 0.3                                          # page cross-fade between lines

# each tab line on its own, so it can be rendered and timed alone
RETUNE = args.retune or ",".join(pair.strip() for pair in   # octave kept: E5:Eb5 must not flatten E4
                               (re.findall(r"^@retune:\s*(.*)$", open(args.tab, encoding="utf-8").read(), re.M) or [""])[0].split(",")
                               if pair.strip())
LINE_TEXT = [l for l in open(args.tab, encoding="utf-8").read().splitlines()
             if l.strip() and not l.lstrip().startswith("@")]
LINES = [ktab.parse(t + "\n") if hasattr(ktab, "parse") else None for t in LINE_TEXT]
LINES = [s.lines[0] for s in LINES]

rows = list(csv.DictReader(open(args.syllables, encoding="utf-8")))
SYLS, SYL_T, r = [], [], 0          # per line: [(word, syllable, Syllable)], [(start, end)] in the vocals file
for ln in LINES:
    syls = [(wi, si, s) for wi, wd in enumerate(ln.words) for si, s in enumerate(wd.syllables)]
    times = []
    for _, _, s in syls:
        if s.text.lower().strip("-") != rows[r]["word"].lower().strip(",.-"):
            sys.exit(f"syllable mismatch: tab {s.text!r} vs csv {rows[r]['word']!r}")
        times.append((float(rows[r]["start"]) - args.clip_start, float(rows[r]["end"]) - args.clip_start))
        r += 1
    SYLS.append(syls); SYL_T.append(times)

# ---------------- audio ----------------
tmp = tempfile.mkdtemp()

def read_wav(path):
    out = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(out, np.float32).reshape(-1, 2).astype(np.float64)

def kalimba(ktab_text, name):
    """kalimba_video.py's sound for a bit of tab (its first note at KAL_INTRO s)."""
    k = os.path.join(tmp, name + ".ktab"); open(k, "w").write(ktab_text)
    mp4 = os.path.join(tmp, name + ".wav")   # sound only: no video frames drawn
    subprocess.run([sys.executable, os.path.join(HERE, "kalimba_video.py"), k, args.paper, "-o", mp4,
                    "--bpm", str(args.bpm)] + (["--retune", RETUNE] if RETUNE else []), check=True, capture_output=True)
    return read_wav(mp4)

KAL_INTRO = 1.5
NOTE_KEYS = list(dict.fromkeys((n.degree, n.octave) for ln in LINES for wd in ln.words
                               for s in wd.syllables for n in s.notes))
def mark(o): return "'" * o if o > 0 else "," * -o
JOBS = [(t + "\n", f"line{i}") for i, t in enumerate(LINE_TEXT)] + \
       [(f"(a: {d}{mark(o)}---)\n", f"n{d}_{o}") for d, o in NOTE_KEYS]
from concurrent.futures import ThreadPoolExecutor   # each call is a separate process: run them side by side
with ThreadPoolExecutor(os.cpu_count() or 4) as pool:
    SOUNDS = list(pool.map(lambda j: kalimba(*j), JOBS))
LINE_AUDIO = [a[int(KAL_INTRO * SR):] for a in SOUNDS[:len(LINE_TEXT)]]
LINE_TL = [ktab.timeline(ktab.parse(t + "\n"), args.bpm, start=0.0) for t in LINE_TEXT]
PLUCK = {k: a[int(KAL_INTRO * SR):int((KAL_INTRO + 3.0) * SR)] for k, a in zip(NOTE_KEYS, SOUNDS[len(LINE_TEXT):])}

def fades(a, fin=0.02, fout=0.08):
    a = a.copy(); i, o = int(fin * SR), int(fout * SR)
    if i: a[:i] *= np.linspace(0, 1, i)[:, None]
    a[-o:] *= np.linspace(1, 0, o)[:, None]
    return a

VOX = read_wav(args.vocals)
def vocal(t0, t1):
    return fades(VOX[int(t0 * SR):int(t1 * SR)], 0.03, 0.10)
def rms(a):
    a = a[np.abs(a).max(1) > 1e-3]
    return np.sqrt(np.mean(a ** 2)) if len(a) else 1.0
VGAIN = rms(np.concatenate(LINE_AUDIO)) / rms(vocal(SYL_T[0][0][0], SYL_T[-1][-1][1])) * 10 ** (args.vocal_db / 20)

# ---------------- the script ----------------
track = np.zeros((int(600 * SR), 2))
def put(a, t, g=1.0):
    i = int(t * SR); track[i:i + len(a)] += a[:len(track) - i] * g

events = []          # (t0, t1, state): what the page shows from t0 until t1 (later events win)
seen = []            # (line, word, syllable, event index, time it appeared)
def show(t0, t1, li, **st):
    events.append((t0, t1, dict(st, line=li, seen=[x[1:] for x in seen if x[0] == li])))

def sing(t, li, last_syl, cap, **extra):
    """the singer from the line's start to the end of syllable last_syl; returns the new time."""
    T = SYL_T[li]; v0, v1 = max(0.0, T[0][0] - 0.08), T[last_syl][1]  # a clip may start right at the voice
    put(vocal(v0, v1), t, VGAIN)
    show(t, t + T[0][0] - v0, li, caption=cap, **extra)
    for k in range(last_syl + 1):
        nxt = T[k + 1][0] if k < last_syl else v1
        show(t + T[k][0] - v0, t + nxt - v0, li, caption=cap, bold_syl=k, **extra)
    return t + v1 - v0

def word_notes(wd):
    return [(n.degree, n.octave, n.beats) for s in wd.syllables for n in s.notes]

PAIRS = {int(x) for x in args.pairs.split(",") if x.strip()}
WHOLE = {int(x) for x in args.whole.split(",") if x.strip()}

def rounds(ln, li=None):
    """Words found together in one round: neighbours with the same notes (chalo chalo),
    and a two-note word next to a one-note word (deke lawo); on a --pairs line, two words a round."""
    if li is not None and li + 1 in PAIRS:
        return [list(range(i, min(i + 2, len(ln.words)))) for i in range(0, len(ln.words), 2)]
    groups = []
    for wi, wd in enumerate(ln.words):
        if groups:
            prev = groups[-1]
            same = all(word_notes(ln.words[p]) == word_notes(wd) for p in prev)
            pair = len(prev) == 1 and sorted([len(word_notes(ln.words[prev[0]])), len(word_notes(wd))]) == [1, 2]
            if same or pair:
                prev.append(wi); continue
        groups.append([wi])
    return groups

t = 0.0
for li, ln in enumerate(LINES):
    if li:
        t += FADE
    show(t, t + 1.0, li, caption="Listen")
    t += 1.0
    t = sing(t, li, len(SYLS[li]) - 1, "Listen")
    show(t, t + 1.0, li, caption="Listen"); t += 1.0
    if li + 1 in WHOLE:                  # a whole line at once: the kalimba plays it, its notes appearing as they sound
        tl = LINE_TL[li]
        show(t, t + 1.0, li, caption="The notes"); t += 1.0
        put(LINE_AUDIO[li], t)
        for w in tl.words:
            for si, sy in enumerate(ln.words[w.word].syllables):
                for ei, ev in enumerate(sy.events):
                    if isinstance(ev, ktab.Note):
                        seen.append((li, w.word, si, ei, t + w.start))
            show(t + w.start, t + w.end, li, caption="The notes", bold_word=w.word)
        show(t + tl.end, t + tl.end + 2.0, li, caption="The notes")
        t += tl.end + 2.0
        continue
    CAP = "Find the notes"
    show(t, t + 1.0, li, caption=CAP); t += 1.0
    for grp in rounds(ln, li):
        g0 = grp[0]
        last = max(k for k, (w, _, _) in enumerate(SYLS[li]) if w == grp[-1])
        t = sing(t, li, last, CAP, ask=g0)
        show(t, t + 0.6, li, caption=CAP, ask=g0); t += 0.6
        if g0:                                           # the words already found, at tempo
            tl = LINE_TL[li]; k_end = tl.words[g0].start
            put(fades(LINE_AUDIO[li][:int((k_end + 0.05) * SR)], 0.0, 0.05), t)
            for w in tl.words[:g0]:
                show(t + w.start, t + tl.words[w.word + 1].start, li, caption=CAP, bold_word=w.word, ask=g0)
            t += k_end
        evs = [(wi, si, ei, ev) for wi in grp for si, s in enumerate(ln.words[wi].syllables)
               for ei, ev in enumerate(s.events) if isinstance(ev, ktab.Note)]
        for j, (wi, si, ei, n) in enumerate(evs):
            put(fades(PLUCK[(n.degree, n.octave)][:int(1.1 * SR)], 0.0, 0.3), t)
            seen.append((li, wi, si, ei, t))
            step = 0.5 if j + 1 < len(evs) else 1.2
            show(t, t + step, li, caption=CAP, bold_word=wi)
            t += step
    show(t, t + 1.0, li, caption="Play it"); t += 1.0
    tl = LINE_TL[li]
    put(LINE_AUDIO[li], t)
    for w in tl.words:
        show(t + w.start, t + w.end, li, caption="Play it", bold_word=w.word)
    show(t + tl.end, t + tl.end + 2.0, li, caption="Play it")
    t += tl.end + 2.0

# end on plain paper, so the tutorial runs straight into the tab video
t += 0.6
TOTAL = t + 0.4
show(t, TOTAL, len(LINES) - 1, blank=True)

track = track[:int((TOTAL + 0.5) * SR)]
fo = int(1.0 * SR); track[-fo:] *= np.linspace(1, 0, fo)[:, None]
raw, wav = os.path.join(tmp, "raw.wav"), os.path.join(tmp, "tutorial.wav")
with wave.open(raw, "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((np.clip(track / np.abs(track).max() * 0.9, -1, 1) * 32767).astype(np.int16).tobytes())
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
                "-ar", str(SR), wav], check=True)

# ---------------- drawing (same look as kalimba_video.py) ----------------
NUM_INK = (34, 34, 36); LYR_INK = (92, 84, 80); LYR_ACT = (20, 18, 18); RULE = (190, 186, 184)
NEW_INK = (168, 72, 40)          # a note just found
CAP_INK = (120, 110, 104)

def make_paper():
    src = Image.open(args.paper).convert("RGB")
    sc = max(W / src.width, H / src.height)
    big = src.resize((round(src.width * sc), round(src.height * sc)), Image.LANCZOS)
    l, t_ = (big.width - W) // 2, (big.height - H) // 2
    arr = np.asarray(big.crop((l, t_, l + W, t_ + H))).astype(np.float32)
    g = np.random.default_rng(7).normal(0, 2.2, (H, W, 1))
    return Image.fromarray(np.clip(arr + g, 0, 255).astype(np.uint8))
PAPER = make_paper()
PAPER_RGB = tuple(int(c) for c in np.asarray(PAPER).reshape(-1, 3).mean(0))

FD = os.path.join(HERE, "fonts")
def font(name, size): return ImageFont.truetype(os.path.join(FD, name), size)
def fonts(S):
    return dict(num=font("texgyreheros-bold.otf", S), lyr=font("texgyrepagella-italic.otf", int(S * 0.78)),
                lyrb=font("texgyrepagella-bolditalic.otf", int(S * 0.78)), cap=font("texgyrepagella-italic.otf", 64))

def layout(ln, S, F):
    pitch, pair, dash_w, word_gap, pad = 0.95 * S, 0.70 * S, 0.78 * S, 0.85 * S, 0.16 * S
    x, out = 0.0, []
    for wd in ln.words:
        items, cx = [], x + pad
        for si, s in enumerate(wd.syllables):
            for ei, ev in enumerate(s.events):
                if isinstance(ev, ktab.Hold):
                    for _ in range(ev.dashes):
                        items.append(("dash", cx, (si, ei))); cx += dash_w
                    continue
                items.append(("num", cx, (ev, si, ei)))
                cx += pair if ei + 1 < len(s.events) else pitch
                if ev.dotted:
                    cx += 0.16 * S
                for _ in range(ev.dashes):
                    items.append(("dash", cx, (si, ei))); cx += dash_w
        notes_end = cx - (pitch - F["num"].getlength("0")) + pad
        end = max(notes_end, x + F["lyrb"].getlength(wd.text) + pad * 0.5)
        out.append(dict(x0=x, x1=end, items=items, wd=wd))
        x = end + word_gap
    return out, x - word_gap

# one font size for every page: the widest line fits 80% of the frame (at most 150)
S = 150
while max(layout(ln, S, fonts(S))[1] for ln in LINES) > W * 0.80:
    S -= 2
F = fonts(S)
LAYOUT = [layout(ln, S, F) for ln in LINES]
LEFT = (W - max(w for _, w in LAYOUT)) / 2            # one left edge on every page
lyr_h, num_h = S * 0.78, S * 0.72
Y = (H - (lyr_h + 0.66 * S + num_h + 0.30 * S)) / 2 + 40
Y_RULE = Y + lyr_h + 0.30 * S; Y_NUM = Y_RULE + 0.36 * S; Y_UL = Y_NUM + num_h + 0.16 * S
DIGIT_W = F["num"].getlength("0")
UL_W = max(2, int(S * 0.045))

def mix(c1, c2, a):
    return tuple(int(round(x + (y - x) * a)) for x, y in zip(c1, c2))

def render(now, st):
    img = PAPER.copy(); d = ImageDraw.Draw(img)
    if st.get("blank"):
        return img
    if st.get("caption"):
        d.text((W / 2, Y - 170), st["caption"], font=F["cap"], fill=CAP_INK, anchor="ms")
    words, _ = LAYOUT[st["line"]]
    seen_t = {(wi, si, ei): t0 for wi, si, ei, t0 in st["seen"]}
    syl_k = 0
    for wi, wl in enumerate(words):
        ox = LEFT + wl["x0"]
        x = ox
        for si, s in enumerate(wl["wd"].syllables):
            on = st.get("bold_syl") == syl_k or st.get("bold_word") == wi
            f = F["lyrb"] if on else F["lyr"]
            txt = s.text + ("·" if si + 1 < len(wl["wd"].syllables) else "")
            d.text((x, Y + lyr_h), txt, font=f, fill=LYR_ACT if on else LYR_INK, anchor="ls")
            x += f.getlength(txt)
            syl_k += 1
        d.line([ox, Y_RULE, LEFT + wl["x1"], Y_RULE], fill=RULE, width=max(1, int(S * 0.018)))
        if st.get("ask") == wi and not any(a == wi for a, _, _ in seen_t):   # the word we are listening for
            d.text((LEFT + wl["items"][0][1], Y_NUM + num_h), "?", font=F["num"],
                   fill=mix(PAPER_RGB, NUM_INK, 0.28), anchor="ls")
        beams = {}
        for kind, xx, p in wl["items"]:
            X = LEFT + xx
            si, ei = (p[1], p[2]) if kind == "num" else p
            t0 = seen_t.get((wi, si, ei))                    # a dash shows with its note
            if t0 is None:
                continue
            age = now - t0
            ink = mix(PAPER_RGB, mix(NEW_INK, NUM_INK, min(1.0, max(0.0, (age - 0.5) / 0.8))), min(1.0, age / 0.12))
            if kind == "dash":
                d.line([X + DIGIT_W * 0.15, Y_NUM + num_h * 0.55, X + DIGIT_W * 0.85, Y_NUM + num_h * 0.55],
                       fill=ink, width=max(2, int(S * 0.04)))
                continue
            n = p[0]
            d.text((X, Y_NUM + num_h), str(n.degree), font=F["num"], fill=ink, anchor="ls")
            r = S * 0.045
            for k in range(n.octave):
                cx, cy = X + DIGIT_W / 2, Y_NUM - (0.15 + 0.13 * k) * S
                d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=ink)
            for k in range(-n.octave):
                cx, cy = X + DIGIT_W / 2, Y_UL + n.slashes * (UL_W + 8) + (0.10 + 0.13 * k) * S
                d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=ink)
            if n.dotted:
                dx = X + DIGIT_W + 0.10 * S
                d.ellipse([dx - r, Y_NUM + num_h - 2 * r, dx + r, Y_NUM + num_h], fill=ink)
            if n.slashes:
                beams.setdefault(si, []).append((X, ink))
        for run in beams.values():                       # one underline across the visible eighths
            xs = [X for X, _ in run]
            d.rectangle([min(xs) - 0.04 * S, Y_UL, max(xs) + DIGIT_W + 0.04 * S, Y_UL + UL_W], fill=run[-1][1])
    return img

def state_at(now):
    cur = None
    for t0, t1, st in events:
        if t0 <= now < t1:
            cur = st
    return cur

ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                       "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", wav,
                       "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-crf", "16", "-pix_fmt", "yuv420p",
                       "-c:a", "aac", "-b:a", "256k", "-shortest", args.out], stdin=subprocess.PIPE)
SETTLED = 1.31   # s after which a new note's ink stops changing (render(): fade-in 0.12 s, colour shift 0.5-1.3 s)
prev, last_key, last_bytes = None, None, None
for fi in range(int(TOTAL * FPS)):
    now = fi / FPS
    st = state_at(now)
    if st is not None:   # a still page: reuse the last frame instead of drawing it again
        key = (id(st), tuple(round(now - t0, 4) for *_, t0 in st.get("seen", ()) if now - t0 < SETTLED))
        if key == last_key and not key[1]:
            ff.stdin.write(last_bytes); continue
    if st is None:                                   # the cross-fade gap between two lines
        a = 0.0
        for t0, t1, s in events:
            if t0 > now:
                a = max(0.0, 1 - (t0 - now) / FADE); nxt = s; break
        img = Image.blend(render(now, prev), render(now, dict(nxt, caption=None)), a * a * (3 - 2 * a))
    else:
        img = render(now, st); prev = st
    last_bytes = img.tobytes()
    last_key = key if st is not None else None
    ff.stdin.write(last_bytes)
ff.stdin.close()
if ff.wait():
    sys.exit("ffmpeg failed")
print(f"wrote {args.out}  ({TOTAL:.1f}s, font {S})")
