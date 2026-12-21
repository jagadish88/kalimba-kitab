#!/usr/bin/env python3
"""Vocal "find the melody by ear" tutorial, put in front of a song's tab video.

    intro slide (singer credited)  ->  tutorial of the first lines  ->  the tab video

Two steps, both from the repository root:

1. scan - register and download the recording, isolate the voice, and print what is
   sung when, so you can choose the time range of the lines to teach:

    python scripts/vocal_melody/make_tutorial.py rs000077 https://www.youtube.com/watch?v=... \\
        --singer "Indrani Sen" --scan 0:00-1:30

2. build - with that range:

    python scripts/vocal_melody/make_tutorial.py rs000077 https://www.youtube.com/watch?v=... \\
        --singer "Indrani Sen" --range 0:21-0:52

What it does:
  - sources: adds the recording to sources/sources.csv (next free src id; title from
    YouTube), data/raw_data/source_provenance.csv and data/raw_data/video/video_catalog.csv
    (type vocal_melody), unless its url is already there; downloads the audio to
    data/raw_data/audio/<song>_<src>.m4a (git-ignored).
  - voice: cuts --range, isolates the vocals with Demucs htdemucs_ft. The voice is not
    pitch-corrected, but if the singer's Sa differs from the tab's, --shift moves her voice
    by whole semitones (it says so and stops if the offset is not given).
  - lines: the tab's first stanza (repeat signs dropped); a line of more than --max-notes
    notes and hold dashes is split at its most balanced word break, so the font stays
    large. Or give --lines FILE.
  - timing: aligns the lines' syllables to the voice (align_lyrics.py).
  - video: tutorial_prototype.py, the slide (make_slide.py, tempo / scale / year from the
    tab's <version>_youtube.txt, the singer as --credit; the link goes in the YouTube text), the tab video
    (<version>.mp4) joined after the tutorial with a 0.4 s fade, add_intro.py; and
    <version>_tutorial_youtube.txt: the tab's YouTube text with the vocal source link and
    the chapters moved past the tutorial.
Everything goes to data/intermediate_data/vocal_melody/<song>/; the result is
<version>_tutorial_with_intro.mp4.
"""
import argparse, csv, datetime, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
import ktab

PY = sys.executable
VIDEO = os.path.join(ROOT, "scripts", "ktab_to_video")
PAPER = os.path.join(ROOT, "data/raw_data/image/paper_texture_brown.png")


def run(cmd, **kw):
    print("  $", " ".join(str(c) for c in cmd)[:200], flush=True)
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def secs(t):
    """'1:05.5' or '65.5' -> 65.5"""
    p = [float(x) for x in t.split(":")]
    return p[-1] + (p[-2] * 60 if len(p) > 1 else 0) + (p[-3] * 3600 if len(p) > 2 else 0)


def rel(p):
    return os.path.relpath(p, ROOT)


# ---------------- sources ----------------
def register(song, url):
    """The recording's source id and local audio path; adds the rows the README asks for."""
    vid = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", url).group(1)
    url = f"https://www.youtube.com/watch?v={vid}"
    src_csv = os.path.join(ROOT, "sources/sources.csv")
    rows = list(csv.DictReader(open(src_csv, encoding="utf-8")))
    hit = next((r for r in rows if vid in r["url"]), None)
    if hit:
        src = hit["source_id"]
    else:
        src = "src%06d" % (max(int(r["source_id"][3:]) for r in rows) + 1)
    audio = f"data/raw_data/audio/{song}_{src}.m4a"
    if hit and hit["local_path"] and hit["local_path"] != audio:
        audio = hit["local_path"]
    if not hit:
        title = subprocess.run(["yt-dlp", "--no-update", "--print", "%(title)s", url], capture_output=True,
                               text=True, check=True).stdout.strip()
        with open(src_csv, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([src, title, url, audio, datetime.date.today().isoformat()])
        print(f"sources.csv: {src} {title}")
    elif not hit["local_path"]:                           # listed before, never downloaded
        rows_all = list(csv.reader(open(src_csv, encoding="utf-8")))
        for r in rows_all:
            if r and r[0] == src:
                r[3] = audio
        csv.writer(open(src_csv, "w", newline="", encoding="utf-8")).writerows(rows_all)
    prov = os.path.join(ROOT, "data/raw_data/source_provenance.csv")
    if not any(r["local_path"] == audio for r in csv.DictReader(open(prov, encoding="utf-8"))):
        with open(prov, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([audio, src])
    vcat = os.path.join(ROOT, "data/raw_data/video/video_catalog.csv")
    vrows = list(csv.reader(open(vcat, encoding="utf-8")))
    if not any(r[:2] == [song, src] for r in vrows):
        with open(vcat, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([song, src, audio, "vocal_melody"])
    else:                                                  # fill in the local path if it was empty
        for r in vrows:
            if r[:2] == [song, src] and not r[2]:
                r[2] = audio
        csv.writer(open(vcat, "w", newline="", encoding="utf-8")).writerows(vrows)
    if not os.path.exists(os.path.join(ROOT, audio)):
        run(["yt-dlp", "--no-update", "-f", "bestaudio", "-x", "--audio-format", "m4a",
             "-o", os.path.join(ROOT, audio[:-4]) + ".%(ext)s", url])
    return src, os.path.join(ROOT, audio), url


def separate(audio, t0, t1, out_dir, name):
    """Cut [t0, t1] and isolate the voice; returns the vocals path."""
    os.makedirs(out_dir, exist_ok=True)
    clip = os.path.join(out_dir, name + ".wav")
    vocals = os.path.join(out_dir, "demucs/htdemucs_ft", name, "vocals.wav")
    if not os.path.exists(vocals):
        run(["ffmpeg", "-loglevel", "error", "-y", "-ss", t0, "-to", t1, "-i", audio, "-ac", "2", "-ar", "44100", clip])
        run([PY, "-m", "demucs", "-n", "htdemucs_ft", "--two-stems", "vocals", "-o",
             os.path.join(out_dir, "demucs"), clip], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return vocals


def scan(vocals, t0):
    """Print what the aligner model hears, in 2-second pieces, with times in the recording."""
    import torch, librosa
    from transformers import AutoModelForCTC, AutoTokenizer
    M = "MahmoudAshraf/mms-300m-1130-forced-aligner"
    tok = AutoTokenizer.from_pretrained(M); model = AutoModelForCTC.from_pretrained(M).eval()
    inv = {v: k for k, v in tok.get_vocab().items()}
    y, _ = librosa.load(vocals, sr=16000, mono=True)
    with torch.no_grad():
        ids = model(torch.tensor(y)[None]).logits[0].argmax(-1).tolist()
    fdur = len(y) / 16000 / len(ids)
    rms = librosa.feature.rms(y=y, frame_length=640, hop_length=320)[0]
    out, prev = {}, None
    for i, t in enumerate(ids):
        ch = inv[t]
        if t != prev and ch not in ("<blank>", "<pad>", "</s>", "<unk>"):
            out.setdefault(int(i * fdur // 2), []).append(ch)
        prev = t
    for k in range(int(len(ids) * fdur // 2) + 1):
        seg = rms[int(k * 2 / 0.02):int((k + 1) * 2 / 0.02)]
        level = "#" * int(min(10, (seg.mean() if len(seg) else 0) * 60))
        m, s = divmod(t0 + 2 * k, 60)
        print(f"  {int(m)}:{s:05.2f}  {level:10}  {''.join(out.get(k, []))}")


# ---------------- the song ----------------
def song_files(song, version):
    d = os.path.join(ROOT, "data/intermediate_data/ktab", song)
    if not version:
        vs = sorted((f[:-5] for f in os.listdir(d) if re.fullmatch(r"v\d+\.ktab", f)), key=lambda v: int(v[1:]))
        version = vs[-1]
    video = os.path.join(d, version + ".mp4")
    if not os.path.exists(video):  # only a taal render, e.g. v2_dadra.mp4
        taal = sorted(f for f in os.listdir(d)
                      if re.fullmatch(re.escape(version) + r"_[a-z]+\.mp4", f) and "intro" not in f)
        if taal:
            video = os.path.join(d, taal[0])
    return version, os.path.join(d, version + ".ktab"), video, \
        os.path.join(d, version + "_youtube.txt")


def suspicious_alignment(syl_csv, longest=4.0, gap=3.0):
    """Warn when the aligner stretches a syllable or leaves a long gap: usually the singer repeats
    a line inside --range, so every tutorial round would replay it; cut the repeat out of the range."""
    rows = list(csv.DictReader(open(syl_csv, encoding="utf-8")))
    for i, r in enumerate(rows):
        a, b = float(r["start"]), float(r["end"])
        nxt = float(rows[i + 1]["start"]) if i + 1 < len(rows) else b
        if b - a > longest or nxt - b > gap:
            print(f"WARNING: '{r['word']}' at {a:.1f}-{b:.1f} s (next at {nxt:.1f} s): a repeated line in --range? "
                  f"Check the range before using this tutorial.")


def retune_args(tab):
    """kalimba_video.py --retune from the tab's @retune header, octaves kept (E5:Eb5 must not flatten E4), so the tutorial sounds like the tab."""
    m = re.search(r"^@retune:\s*(.*)$", open(tab, encoding="utf-8").read(), re.M)
    pairs = [p.strip() for p in m.group(1).split(",") if p.strip()] if m else []
    return ["--retune", ",".join(pairs)] if pairs else []


def width(word_text):
    """Columns a word takes in the video: its notes and hold dashes."""
    syl = ktab.parse(word_text + "\n").lines[0].words
    return sum(len([e for e in s.events]) + sum(getattr(e, "dashes", 0) for e in s.events)
               for w in syl for s in w.syllables)


def tutorial_lines(tab, max_notes):
    """The tab's first stanza as text lines, repeat signs dropped; a line of more than
    max_notes notes and dashes is split at the word break that halves it best."""
    text = [l for l in open(tab, encoding="utf-8").read().splitlines() if not l.lstrip().startswith("@")]
    stanza, started = [], False
    for l in text:
        if l.strip():
            stanza.append(l); started = True
        elif started:
            break
    out = []
    for l in stanza:
        l = re.sub(r"\s*:\|\|?\s*$", "", l).replace(" | ", " ").strip()
        words = re.findall(r"(?:\([^)]*\))+", l)
        ws = [width(w) for w in words]
        if sum(ws) > max_notes and len(words) > 1:
            h = min(range(1, len(words)), key=lambda k: abs(sum(ws[:k]) - sum(ws[k:])))
            out += [" ".join(words[:h]), " ".join(words[h:])]
        else:
            out.append(" ".join(words))
    return out


def syllables(lines):
    s = ktab.parse("\n".join(lines) + "\n")
    return [syl.text for ln in s.lines for wd in ln.words for syl in wd.syllables]


def card_facts(youtube_txt):
    t = open(youtube_txt, encoding="utf-8").read()
    bpm = re.search(r"Tempo:\s*([\d.]+)\s*BPM", t).group(1)
    scale = re.search(r"Scale:\s*(.+)", t).group(1).strip()
    year = (re.search(r"Rabindranath Tagore \((\d{4})\)", t) or re.search(r"\((\d{4})\)", t)).group(1)
    taal = re.search(r"Taal:\s*(\w+)", t)
    return bpm, scale, year, taal.group(1) if taal else None


def mmss(t):
    t = round(t)
    return f"{int(t // 60)}:{int(t % 60):02d}"


def youtube_text(yt, out, singer, url, shift, tab_start):
    """The tab's YouTube text for the video with the tutorial: a line on the tutorial at the top, chapters moved
    by shift, and the vocal credit and copyright note at the end, just before the tags (the link is in the
    description, not on the slide)."""
    t = open(yt, encoding="utf-8").read()
    t = re.sub(r"(DESCRIPTION\n.*?\n)", lambda m: m.group(1) +
               "\nIt starts with a short tutorial: we listen to the first lines sung and find the notes by ear.\n",
               t, count=1, flags=re.S)
    chap = []
    for l in t.splitlines():
        m = re.fullmatch(r"(\d+):(\d\d) (.+)", l)
        if m:
            old = int(m.group(1)) * 60 + int(m.group(2))
            chap.append(f"{mmss(tab_start if old == 0 else old + shift)} {m.group(3)}")
    t = re.sub(r"(?m)^\d+:\d\d .+\n?", "", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    credit = (f"🎤 Vocals in the tutorial: {singer} {url}\n"
              "The vocal clip is used for educational purposes only. If you are the copyright owner "
              "and would like it removed, please let me know and I will do so.")
    t = re.sub(r"\n\n(#)", lambda m: "\n\n" + "\n".join(["0:00 Tutorial: finding the notes by ear"] + chap) +
               "\n\n" + credit + "\n\n#", t, count=1)
    open(out, "w", encoding="utf-8").write(t)


def fix_short_syllables(csv_path, short=0.1, give=0.3):
    """The aligner sometimes gives a syllable ~0.02 s (porbe -> be); a round ending on it then cuts the
    word off. Such a syllable takes time from the next one: half their span, at most `give` s."""
    rows = list(csv.DictReader(open(csv_path, encoding="utf-8")))
    fixed = 0
    for i, r in enumerate(rows):
        a, b = float(r["start"]), float(r["end"])
        if b - a < short and i + 1 < len(rows) and abs(float(rows[i + 1]["start"]) - b) < 0.05:
            e = float(rows[i + 1]["end"])
            m = a + min((e - a) / 2, give)
            r["end"] = f"{m:.3f}"; rows[i + 1]["start"] = f"{m:.3f}"; fixed += 1
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["word", "start", "end"]); w.writeheader(); w.writerows(rows)
    return fixed


def gate_threshold(vocals, csv_path, clip_start, cap=0.03):
    """Expander threshold below the singer's softest syllable (half its RMS), so soft words are not
    pulled down with the reverb; capped at the old fixed 0.03 for loud recordings."""
    import numpy as np, librosa
    y, sr = librosa.load(vocals, sr=None, mono=True)
    levels = []
    for r in csv.DictReader(open(csv_path, encoding="utf-8")):
        a, b = float(r["start"]) - clip_start, float(r["end"]) - clip_start
        if b - a >= 0.15:                      # very short syllables are mostly consonant
            seg = y[int(a * sr):int(b * sr)]
            levels.append(float(np.sqrt(np.mean(seg ** 2))))
    return min(cap, 0.5 * min(levels)) if levels else cap


def key_offset(vocals, lines, csv_path, clip_start):
    """Semitones from the tab's pitch to the singer's (mod 12, nearest), from held syllables."""
    import numpy as np, librosa
    s = ktab.parse("\n".join(lines) + "\n")
    notes = [syl.notes for ln in s.lines for wd in ln.words for syl in wd.syllables]
    rows = list(csv.DictReader(open(csv_path, encoding="utf-8")))
    y, sr = librosa.load(vocals, sr=16000, mono=True)
    f0, v, _ = librosa.pyin(y, fmin=70, fmax=1000, sr=sr, frame_length=1024, hop_length=160)
    m = librosa.hz_to_midi(f0)
    diffs = []
    for ns, r in zip(notes, rows):
        if len(ns) != 1:
            continue
        a, b = (float(r["start"]) - clip_start) * 100, (float(r["end"]) - clip_start) * 100
        seg = m[int(a):int(b)][v[int(a):int(b)]]
        if len(seg) >= 8:
            tab_midi = 60 + ns[0].semitones() if callable(getattr(ns[0], "semitones", None)) else None
            if tab_midi is None:
                tab_midi = 60 + {1: 0, 2: 2, 3: 4, 4: 5, 5: 7, 6: 9, 7: 11}[ns[0].degree] + 12 * ns[0].octave
            diffs.append(np.median(seg) - tab_midi)
    d = np.array(diffs)
    off = (np.median(d) + 6) % 12 - 6
    return off, len(d)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("song"); ap.add_argument("url")
    ap.add_argument("--singer", required=True)
    ap.add_argument("--scan", metavar="A-B", help="print what is sung in this range (e.g. 0:00-1:30) and stop")
    ap.add_argument("--range", metavar="A-B", help="the time range of the tutorial lines, sung once; or comma-separated pieces joined in order (e.g. 0:00.8-0:11.4,0:29.1-0:39), to skip repeats")
    ap.add_argument("--version", help="the tab version (default: the latest vN.ktab)")
    ap.add_argument("--lines", help="a .ktab file of the tutorial lines (default: the first stanza, split)")
    ap.add_argument("--max-notes", type=int, default=10,
                    help="split a line with more notes and hold dashes than this (default 10)")
    ap.add_argument("--shift", type=float, help="move her voice by this many semitones to the tab's key")
    ap.add_argument("--vocal-db", type=float, default=-6.0, help="voice level under the kalimba, by RMS (default -6)")
    ap.add_argument("--whole", default="", help="tutorial line numbers taught whole (singer, then the line's notes), e.g. 4,5")
    ap.add_argument("--pairs", default="", help="tutorial line numbers (1 = first) found two words a round, e.g. 3")
    ap.add_argument("--card-width", type=int, help="make_slide.py --card-width (a narrower notation box)")
    ap.add_argument("--dry", type=float, default=3.0,
                    help="expander ratio that cuts the recording's reverb tails between syllables (1 = off)")
    a = ap.parse_args()

    out_dir = os.path.join(ROOT, "data/intermediate_data/vocal_melody", a.song)
    os.makedirs(out_dir, exist_ok=True)
    src, audio, url = register(a.song, a.url)

    if a.scan:
        t0, t1 = a.scan.split("-")
        name = f"{src}_scan_{t0.replace(':', '')}-{t1.replace(':', '')}"
        scan(separate(audio, t0, t1, out_dir, name), secs(t0))
        return
    if not a.range:
        sys.exit("give --range A-B (find it with --scan)")
    pieces = [p.strip().split("-") for p in a.range.split(",")]
    stamp = lambda t: t.replace(':', '')
    if len(pieces) == 1:
        t0, t1 = pieces[0]
        name = f"{src}_{stamp(t0)}-{stamp(t1)}"
        vocals = separate(audio, t0, t1, out_dir, name)
        clip_start = secs(t0)
    else:  # e.g. each line's first rendition: isolate the whole span, then join the pieces
        t0, t1 = pieces[0][0], pieces[-1][1]
        span = separate(audio, t0, t1, out_dir, f"{src}_{stamp(t0)}-{stamp(t1)}")
        name = f"{src}_" + "+".join(f"{stamp(p)}-{stamp(q)}" for p, q in pieces)
        vocals = os.path.join(out_dir, name + ".wav")
        trims = "".join(f"[0:a]atrim={secs(p) - secs(t0):.3f}:{secs(q) - secs(t0):.3f},asetpts=PTS-STARTPTS[p{i}];"
                        for i, (p, q) in enumerate(pieces))
        run(["ffmpeg", "-loglevel", "error", "-y", "-i", span, "-filter_complex",
             trims + "".join(f"[p{i}]" for i in range(len(pieces))) + f"concat=n={len(pieces)}:v=0:a=1[a]",
             "-map", "[a]", vocals])
        clip_start = 0.0  # syllable times are in the joined clip, not the recording

    version, tab, tab_video, yt = song_files(a.song, a.version)
    lines_file = a.lines or os.path.join(out_dir, "tutorial_lines.ktab")
    if not a.lines:
        lines = tutorial_lines(tab, a.max_notes)
        open(lines_file, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    lines = [l for l in open(lines_file, encoding="utf-8").read().splitlines() if l.strip()]
    print("tutorial lines:\n  " + "\n  ".join(lines))

    syl_txt = os.path.join(out_dir, name + "_syllables.txt")
    syl_csv = os.path.join(out_dir, name + "_syllables.csv")
    open(syl_txt, "w", encoding="utf-8").write(" ".join(syllables(lines)) + "\n")
    run([PY, os.path.join(HERE, "align_lyrics.py"), vocals, syl_txt, syl_csv, "--offset", clip_start],
        stderr=subprocess.DEVNULL)
    suspicious_alignment(syl_csv)
    n_fix = fix_short_syllables(syl_csv)
    if n_fix:
        print(f"lengthened {n_fix} too-short syllable(s) from the aligner")

    off, n = key_offset(vocals, lines, syl_csv, clip_start)
    print(f"singer vs tab: {off:+.2f} semitones (from {n} held syllables, octaves ignored)")
    if a.shift is None and abs(off) > 0.5:
        sys.exit(f"her key differs from the tab's by about {round(off):+d} semitones; "
                 f"run again with --shift {-round(off)} to move her voice to the tab's key")
    if a.shift:
        shifted = vocals[:-4] + f"_shift{a.shift:+g}.wav"
        run(["ffmpeg", "-loglevel", "error", "-y", "-i", vocals, "-af",
             f"rubberband=pitch={2 ** (a.shift / 12):.6f}:formant=preserved", shifted])
        vocals = shifted
    # mellow: soften the highs; dry: a gentle expander pulls the room reverb down between syllables
    soft = vocals[:-4] + "_soft.wav"
    af = "highshelf=f=4000:g=-4,lowpass=f=9000"
    if a.dry > 1:
        thr = gate_threshold(vocals, syl_csv, clip_start)
        print(f"expander threshold {thr:.4f} (half the softest syllable's RMS, at most 0.03)")
        af += f",agate=threshold={thr:.4f}:ratio={a.dry:g}:range=0.1:attack=5:release=80"
    run(["ffmpeg", "-loglevel", "error", "-y", "-i", vocals, "-af", af, soft])
    vocals = soft

    bpm, scale, year, taal = card_facts(yt)
    tut = os.path.join(out_dir, f"{version}_tutorial_only.mp4")
    run([PY, os.path.join(VIDEO, "tutorial_prototype.py"), lines_file, vocals, syl_csv,
         "--clip-start", clip_start, "--bpm", bpm, "--vocal-db", str(a.vocal_db), "--pairs", a.pairs, "--whole", a.whole, "-o", tut] + retune_args(tab))

    slide = os.path.join(out_dir, f"{version}_tutorial_slide.png")
    cmd = [PY, os.path.join(VIDEO, "make_slide.py"), "--tab", tab, "--year", year, "--bpm", bpm, "--scale", scale,
           "--credit", f"Vocals in the tutorial: {a.singer}", "-o", slide]
    if taal:
        cmd += ["--taal", taal.lower()]
    if a.card_width:
        cmd += ["--card-width", str(a.card_width)]
    run(cmd)

    joined = os.path.join(out_dir, f"{version}_tutorial.mp4")
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", tut],
                               capture_output=True, text=True, check=True).stdout)
    run(["ffmpeg", "-loglevel", "error", "-y", "-i", tut, "-i", tab_video, "-filter_complex",
         f"[0:v][1:v]xfade=transition=fade:duration=0.4:offset={dur - 0.4:.3f}[v];[0:a][1:a]acrossfade=d=0.4[a]",
         "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-tune", "stillimage",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", joined])
    final = os.path.join(out_dir, f"{version}_tutorial_with_intro.mp4")
    run([PY, os.path.join(VIDEO, "add_intro.py"), slide, PAPER, joined, "-o", final],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    intro = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                  final], capture_output=True, text=True, check=True).stdout) - \
        float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                              joined], capture_output=True, text=True, check=True).stdout)
    yt_out = os.path.join(out_dir, f"{version}_tutorial_youtube.txt")
    youtube_text(yt, yt_out, a.singer, url, dur - 0.4, dur - 0.4 + intro)
    print(f"wrote {rel(yt_out)}")
    print(f"\nwrote {rel(final)}  (tutorial {dur:.0f} s; the tab video starts at "
          f"{int((dur + 2.1) // 60)}:{(dur + 2.1) % 60:04.1f})")


if __name__ == "__main__":
    main()
