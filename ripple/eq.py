"""Equalizer with a built-in drop mode, drawn on the keyboard's 17 columns.

Quiet sections dim the board; when the music jumps back up after a quieter stretch (a drop),
the whole keyboard flashes and the bars stay at full brightness for a few seconds.
Pure numpy so it can be tested with generated sound.
"""
import collections
import math

import numpy as np

ROWS, COLS = 6, 22
FIRST_COL, N_BANDS = 1, 17             # keyboard columns 1..17
FFT = 2048
LOW_HZ, HIGH_HZ = 40.0, 5000.0
RANGE_DB = 30.0                        # how far below a band's recent peak still shows a bar
FALL = 14.0                            # rows per second a bar drops
PEAK_FALL = 3.0                        # rows per second a peak dot drops
TILT_DB = 2.0                          # per octave; music has more bass, this evens the bars out
SONG_FADE = 0.4                        # dB per second the song's usual loud level forgets
QUIET_DB = 6.0                         # this far below the usual level = a quiet part
DROP_RISE_DB = 7.0                     # a jump this big, back near the usual level, after a quiet part = a drop
DROP_GAP = 4.0                         # seconds between drops
DROP_GLOW = 3.0                        # seconds of full brightness after a drop
CALM_DIM = 0.45                        # brightness during quiet sections


class Equalizer:
    def __init__(self):
        self.level = np.zeros(N_BANDS)
        self.peak = np.zeros(N_BANDS)
        self.ref = -80.0                       # loudest band recently, after the tilt
        self.fast = None                       # loudness over the last fraction of a second
        self.song = None                       # the song's usual loud level
        self.recent = collections.deque()      # (time, fast) over the last few seconds, silence left out
        self.heard = 0.0                       # seconds of sound since the last silence
        self.t = 0.0
        self.drop_t = -99.0
        self.flash = 0.0
        self.energy = 0.0                      # 0 = quiet section, 1 = loud / just dropped
        self.bass = 0.0
        self.rate = None
        self.edges = None

    def _bands(self, rate):
        f = np.fft.rfftfreq(FFT, 1 / rate)
        hi = min(HIGH_HZ, rate * 0.45)
        cuts = np.geomspace(LOW_HZ, hi, N_BANDS + 1)
        idx = np.searchsorted(f, cuts)
        lo, up = idx[:-1], np.maximum(idx[1:], idx[:-1] + 1)       # at least one bin per band
        mid = np.sqrt(cuts[:-1] * cuts[1:])
        self.tilt = TILT_DB * np.log2(mid / LOW_HZ)
        return lo, up

    def step(self, x, rate, dt, sens=1.0):
        """x: the latest samples (mono float). Returns True on the frame a drop is detected."""
        self.t += dt
        if rate != self.rate:
            self.rate, self.edges = rate, self._bands(rate)
        x = np.asarray(x[-FFT:], float)
        if len(x) < FFT:
            x = np.concatenate([np.zeros(FFT - len(x)), x])
        spec = np.abs(np.fft.rfft(x * np.hanning(FFT))) ** 2
        lo, up = self.edges
        band = np.array([spec[a:b].sum() for a, b in zip(lo, up)])
        db = 10 * np.log10(band + 1e-12)
        rms_db = 10 * math.log10(float(np.mean(x * x)) + 1e-12)
        silent = rms_db < -65

        # every band against the same reference: the loudest band lately, which slowly forgets
        db = db + self.tilt
        self.ref = max(float(db.max()), self.ref - dt * 2.0)
        span = RANGE_DB / max(0.2, sens)
        target = np.where(silent, 0.0, np.clip((db - (self.ref - span)) / span, 0, 1) * ROWS)
        self.level = np.maximum(target, self.level - dt * FALL)
        self.peak = np.maximum(self.level, self.peak - dt * PEAK_FALL)
        self.bass = float(np.clip(self.level[:3].mean() / ROWS, 0, 1))

        # drop mode. Silence (a pause, the gap between songs) is left out entirely.
        dropped, calm = False, 0.0
        if silent:
            self.heard = 0.0                   # a pause starts over: resuming is not a drop
            self.recent.clear()
            self.fast = None
        else:
            self.heard += dt
            self.fast = rms_db if self.fast is None else self.fast + (rms_db - self.fast) * min(1.0, dt / 0.15)
            self.song = self.fast if self.song is None else max(self.fast, self.song - dt * SONG_FADE)
            if self.heard > 0.6:               # the first moments of sound are still ramping up
                self.recent.append((self.t, self.fast))
            while self.recent and self.t - self.recent[0][0] > 3.0:
                self.recent.popleft()
            low = min((f for _t, f in self.recent), default=self.fast)
            dropped = (self.song - self.fast < 3.0 and self.fast - low > DROP_RISE_DB
                       and self.song - low > QUIET_DB and self.heard > 3.0 and self.t - self.drop_t > DROP_GAP)
            calm = float(np.clip((self.song - self.fast - 3.0) / 8.0, 0, 1))   # 1 = well into a quiet part
        if dropped:
            self.drop_t, self.flash = self.t, 1.0
        self.flash *= math.exp(-dt / 0.3)
        after = float(np.clip(1 - (self.t - self.drop_t) / DROP_GLOW, 0, 1))
        self.energy = max(after, 1 - calm)
        return dropped

    def frame(self, bg, color, drops=True):
        """bg: (ROWS, COLS, 3) background; color: rgb bar color. Returns a new frame."""
        out = np.array(bg, float, copy=True)
        light = (CALM_DIM + (1 - CALM_DIM) * self.energy) if drops else 1.0
        cols = np.arange(N_BANDS) + FIRST_COL
        for b in range(ROWS):                  # b = rows above the bottom
            row = ROWS - 1 - b
            k = np.clip(self.level - b, 0, 1)[:, None]
            tone = color + (255 - color) * (b / (ROWS - 1)) * 0.55     # whiter towards the top
            out[row, cols] += (tone * light - out[row, cols]) * k
        top = np.clip(np.ceil(self.peak) - 1, 0, ROWS - 1).astype(int)
        show = self.peak > self.level + 0.3
        for i in np.nonzero(show)[0]:
            out[ROWS - 1 - top[i], cols[i]] = 255 * 0.85 * light       # falling peak dot
        if drops and self.flash > 0.01:
            out += (255 - out) * self.flash * 0.85
        return out

    def mouse(self, color, drops=True):
        light = (CALM_DIM + (1 - CALM_DIM) * self.energy) if drops else 1.0
        c = color * (0.15 + 0.85 * self.bass) * light
        if drops:
            c = c + (255 - c) * self.flash * 0.85
        return c
