#!/usr/bin/env python3
"""Gentle pitch correction ("autotune") of an isolated solo vocal.

Each held note is moved to the nearest scale note, but ornaments are kept:
  - the note centre is the pitch smoothed over --hold seconds, so vibrato and
    small wobbles ride along unchanged;
  - the correction (in cents) is itself smoothed over --speed seconds, so it
    glides in like a slow retune speed instead of snapping;
  - where the pitch is moving fast (a meend / glide between notes) the
    correction fades out, so glides are not turned into steps.
Resynthesis is Praat's PSOLA (praat-parselmouth), which keeps the voice natural.

    python scripts/vocal_melody/tune_vocals.py vocals.wav vocals_tuned.wav --sa C4 [--scale major]
"""
import argparse
import numpy as np, librosa, soundfile as sf
import parselmouth
from parselmouth.praat import call
from scipy.ndimage import median_filter, uniform_filter1d

SCALES = {"major": [0, 2, 4, 5, 7, 9, 11], "minor": [0, 2, 3, 5, 7, 8, 10],
          "dorian": [0, 2, 3, 5, 7, 9, 10], "phrygian": [0, 1, 3, 5, 7, 8, 10],
          "mixolydian": [0, 2, 4, 5, 7, 9, 10], "lydian": [0, 2, 4, 6, 7, 9, 11],
          "chromatic": list(range(12))}

ap = argparse.ArgumentParser()
ap.add_argument("vocals"); ap.add_argument("out")
ap.add_argument("--sa", default="C4", help="Sa / tonic, e.g. C4")
ap.add_argument("--scale", default="major", help="|".join(SCALES) + " or semitones like 0,2,4,5,7,9,11")
ap.add_argument("--strength", type=float, default=1.0, help="1 = fully onto the note, 0.5 = halfway")
ap.add_argument("--hold", type=float, default=0.15, help="note-centre smoothing, seconds (default 0.15)")
ap.add_argument("--speed", type=float, default=0.08, help="retune smoothing, seconds (default 0.08)")
ap.add_argument("--glide", type=float, default=12.0,
                help="pitch slope (semitones/s) at which correction is fully off (default 12)")
a = ap.parse_args()

step = 0.01
sa = librosa.note_to_midi(a.sa)
scale = SCALES.get(a.scale) or [int(x) for x in a.scale.split(",")]

y, sr = librosa.load(a.vocals, sr=None, mono=True)
snd = parselmouth.Sound(y.astype(np.float64), sampling_frequency=sr)
pitch = snd.to_pitch_ac(time_step=step, pitch_floor=75, pitch_ceiling=900)
times = pitch.xs(); f0 = pitch.selected_array["frequency"]
voiced = f0 > 0
midi = np.where(voiced, librosa.hz_to_midi(np.where(voiced, f0, 1.0)), np.nan)

# note centre: median over --hold, voiced frames only (fill gaps so the filter sees no NaN)
filled = np.interp(np.arange(len(midi)), np.flatnonzero(voiced), midi[voiced])
centre = median_filter(filled, size=max(1, int(round(a.hold / step))) | 1, mode="nearest")
# nearest scale note
cands = np.array([sa + 12 * o + s for o in range(-3, 4) for s in scale])
target = cands[np.abs(centre[:, None] - cands[None, :]).argmin(1)]
corr = (target - centre) * a.strength
# fade the correction out on fast glides
slope = np.abs(np.gradient(centre, step))            # of the note centre, so vibrato does not count
corr *= np.clip(1 - slope / a.glide, 0, 1)
corr = uniform_filter1d(corr, max(1, int(round(a.speed / step))), mode="nearest")

manip = call(snd, "To Manipulation", step, 75, 900)
tier = call("Create PitchTier", "tuned", snd.xmin, snd.xmax)
for t, hz, c, v in zip(times, f0, corr, voiced):
    if v:
        call(tier, "Add point", t, hz * 2 ** (c / 12))
call([tier, manip], "Replace pitch tier")
out = call(manip, "Get resynthesis (overlap-add)")
sf.write(a.out, np.stack([out.values[0]] * 2, 1), sr)

v = voiced & ~np.isnan(midi)
before = np.abs(midi[v] - cands[np.abs(midi[v][:, None] - cands[None, :]).argmin(1)])
print(f"voiced {v.mean():.0%}; mean |correction| {np.abs(corr[v]).mean() * 100:.0f} cents, "
      f"max {np.abs(corr[v]).max() * 100:.0f} cents; mean distance from a scale note before {before.mean() * 100:.0f} cents")
