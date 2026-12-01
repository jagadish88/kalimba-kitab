#!/usr/bin/env python3
"""Word-level forced alignment of romanized lyrics to an isolated vocal track.

Uses the MMS wav2vec2 CTC aligner (MahmoudAshraf/mms-300m-1130-forced-aligner,
romanized character vocabulary) and a plain CTC Viterbi, so torchaudio is not
needed.  CTC emissions are spiky: a word's character spikes mark its onset well
but stop early on a held vowel, so each word's end is extended through the
following voiced frames (vocal RMS above --silence-db below the clip peak) until
the next word starts.

    python scripts/vocal_melody/align_lyrics.py vocals.wav lyrics.txt out.csv [--offset 33]

lyrics.txt: the sung words in order, whitespace/newline separated (punctuation
and hyphens are ignored for alignment but kept in the output).
out.csv: word,start,end in seconds (plus --offset, e.g. the clip's start in the
full recording).
"""
import argparse, csv, re
import numpy as np, torch, librosa
from transformers import AutoModelForCTC, AutoTokenizer

MODEL = "MahmoudAshraf/mms-300m-1130-forced-aligner"


def viterbi(lp, tokens, blank=0):
    """Return the frame of each token in the best CTC path (first frame, last frame)."""
    T, S = lp.shape[0], 2 * len(tokens) + 1
    ext = [blank if s % 2 == 0 else tokens[s // 2] for s in range(S)]
    NEG = -1e30
    dp = np.full((T, S), NEG); bp = np.zeros((T, S), dtype=np.int8)
    lpn = lp.numpy()
    dp[0, 0] = lpn[0, ext[0]]; dp[0, 1] = lpn[0, ext[1]]
    for t in range(1, T):
        for s in range(S):
            cands = [dp[t - 1, s]]
            if s >= 1: cands.append(dp[t - 1, s - 1])
            if s >= 2 and ext[s] != blank and ext[s] != ext[s - 2]: cands.append(dp[t - 1, s - 2])
            k = int(np.argmax(cands)); dp[t, s] = cands[k] + lpn[t, ext[s]]; bp[t, s] = k
    s = S - 1 if dp[-1, S - 1] >= dp[-1, S - 2] else S - 2
    path = [0] * T
    for t in range(T - 1, -1, -1):
        path[t] = s; s -= int(bp[t, s])
    spans = {}
    for t, s in enumerate(path):
        if s % 2: spans.setdefault(s // 2, [t, t])[1] = t
    return [spans[i] for i in range(len(tokens))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("vocals"); ap.add_argument("lyrics"); ap.add_argument("out")
    ap.add_argument("--offset", type=float, default=0.0)
    ap.add_argument("--silence-db", type=float, default=30.0)
    ap.add_argument("--dip-window", type=float, default=0.3,
                    help="how far back (s) to look for the loudness dip before each word (default 0.3)")
    ap.add_argument("--dip-penalty", type=float, default=10.0,
                    help="dB per second a dip must be deeper for each second further from the aligner's onset "
                         "(default 10: a dip 0.3 s back must be 3 dB deeper)")
    a = ap.parse_args()

    words = open(a.lyrics, encoding="utf-8").read().split()
    tok = AutoTokenizer.from_pretrained(MODEL); model = AutoModelForCTC.from_pretrained(MODEL).eval()
    vocab = tok.get_vocab()
    y, sr = librosa.load(a.vocals, sr=16000, mono=True)
    with torch.no_grad():
        lp = model(torch.tensor(y)[None]).logits[0].log_softmax(-1)
    fdur = len(y) / sr / lp.shape[0]

    tokens, owner = [], []
    for wi, w in enumerate(words):
        for ch in re.sub(r"[^a-z']", "", w.lower()):
            tokens.append(vocab[ch]); owner.append(wi)
    spans = viterbi(lp, tokens, blank=vocab["<blank>"])

    starts = {}; ends = {}
    for (f0, f1), wi in zip(spans, owner):
        starts.setdefault(wi, f0); ends[wi] = f1 + 1

    # voiced mask per CTC frame from vocal RMS
    hop = int(round(fdur * sr))
    rms = librosa.feature.rms(y=y, frame_length=2 * hop, hop_length=hop, center=True)[0]
    db = 20 * np.log10(rms + 1e-9); voiced = db > db.max() - a.silence_db

    # CTC marks a word's onset a little late (a vowel onset or a legato change of note
    # is heard before its spike), so move each start back to the loudness dip just
    # before it; cutting audio at a word's end then leaves no part of the next word.
    sm = np.convolve(db, np.ones(3) / 3, mode="same")
    back, fwd = int(round(a.dip_window / fdur)), int(round(0.03 / fdur))
    for wi in range(1, len(words)):
        s = starts[wi]
        lo = max(starts[wi - 1] + 1, s - back)
        hi = min(len(sm) - 1, s + fwd)
        if hi > lo:
            dist = np.abs(np.arange(lo, hi + 1) - s) * fdur
            starts[wi] = lo + int(np.argmin(sm[lo:hi + 1] + a.dip_penalty * dist))

    rows = []
    for wi, w in enumerate(words):
        s, e = starts[wi], min(ends[wi], starts.get(wi + 1, lp.shape[0]))
        limit = starts.get(wi + 1, lp.shape[0])
        while e < limit and e < len(voiced) and voiced[e]: e += 1
        rows.append((w, round(a.offset + s * fdur, 3), round(a.offset + e * fdur, 3)))
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f); wr.writerow(["word", "start", "end"]); wr.writerows(rows)
    for r in rows: print(f"{r[1]:7.2f} {r[2]:7.2f}  {r[0]}")


if __name__ == "__main__":
    main()
