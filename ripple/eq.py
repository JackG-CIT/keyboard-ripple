"""Equalizer with a built-in drop mode, drawn on the keyboard's 17 columns.

Two drop styles, picked per key:
  v1  Classic: quiet sections dim the board; when the music jumps back up after a quieter stretch
      (a drop), the whole keyboard flashes and the bars stay at full brightness for a few seconds.
  v2  Beats + patterns: drops are easier to trigger and send a shockwave out from the middle, bass
      kicks light up patterns across the board (the pattern changes every 8 beats and on every drop),
      and build-ups get brighter and whiter as they climb.
  v3  Notes: the actual notes, one semitone per column, low on the left and high on the right. The
      17 columns show the octave and a half around the melody and move with it. The main note (the
      melody) is one tall, solid column of the slot's color; other notes are short markers, so two
      tall bars never compete. Notes flash at the top when struck. Drops and big hits flash like v2,
      with calmer thresholds.
Pure numpy so it can be tested with generated sound.
"""
import collections
import math

import numpy as np

import audio

ROWS, COLS = 6, 22
FIRST_COL, N_BANDS = 1, 17             # keyboard columns 1..17
FFT = 2048
SAMPLES = 4096                         # samples the app passes each frame: v3's note finder needs ~0.25 s
LOW_HZ, HIGH_HZ = 40.0, 5000.0
RANGE_DB = 30.0                        # how far below a band's recent peak still shows a bar
FALL = 14.0                            # rows per second a bar drops
PEAK_FALL = 3.0                        # rows per second a peak dot drops
# Chord hold (0..1 per slot): bars bloom into a new chord, hold steady, and the old chord fades out
# quickly when the next one comes in, instead of jittering with every wobble of the sound.
HOLD_FALL = 0.9                        # at full hold, bars fall this much slower (14 -> 1.4 rows/s)
HOLD_BLOOM = 0.12                      # seconds a new chord takes to bloom in, at full hold
CHORD_RISE = 2.0                       # rows of new sound across the bars, above their recent peaks = a new chord
CHORD_MEMORY = 1.5                     # rows per second those recent peaks fade (wobble stays under them)
CHORD_GAP = 0.25                       # seconds between chord changes
CHORD_SWAP = 0.35                      # seconds the old chord takes to fade after a change
TILT_DB = 2.0                          # per octave; music has more bass, this evens the bars out
SONG_FADE = 0.4                        # dB per second the song's usual loud level forgets
CALM_DIM = 0.45                        # brightness during quiet sections
STYLES = ("v1", "v2", "v3", "v4", "v5")
# quiet: this far below the usual level = a quiet part
# rise: a jump this big, back within `near` of the usual level, after a quiet part = a drop
# gap: seconds between drops; heard: seconds of sound needed first; glow: seconds of full brightness after
DROP = {"v1": dict(quiet=6.0, rise=7.0, near=3.0, gap=4.0, heard=3.0, glow=3.0),
        "v2": dict(quiet=4.0, rise=5.0, near=4.0, gap=2.5, heard=2.0, glow=4.0)}
DROP["v3"] = DROP["v4"] = DROP["v5"] = DROP["v2"]
# v2 and v3 share the hit/drop engine. stand/peak: extra dB a hit needs; beat: beat pattern brightness.
PROFILE = {"v2": dict(stand=0.0, peak=0.0, beat=1.0),
           "v3": dict(stand=4.0, peak=3.0, beat=0.0),
           "v4": dict(stand=0.0, peak=0.0, beat=0.0),        # v4: v3's notes with v2's flash timing
           "v5": dict(stand=0.0, peak=0.0, beat=0.0)}        # v5: v4 + beat-locked pulse, background bars
NOTE_STYLES = ("v3", "v4", "v5")                            # styles that draw notes instead of bars
FLASH_STYLES = ("v4", "v5")                                 # v4's flashes: moment memory, drum pulse
# v4 consistency: at each attack, a fingerprint of the moment (which note names sounded over the last
# FP_TIME seconds, in FP_SLICES steps). If it closely matches a moment heard earlier in the song, v4 makes
# the same flash decision as then (flash the same, or stay dark); only new moments are decided fresh.
FP_TIME = 0.3
FP_SLICES = 3
FP_SIM = 0.90                          # how alike two moments must be to count as the same
ONSET_DB = 3.0                         # an attack this sharp is a moment worth deciding
ONSET_GAP = 0.12                       # seconds between moments
MEM_MAX = 600                          # moments remembered per song
# v4 drum pulse: a faint flash on each drum hit, only while the drums are going in a loud part of the song.
# Snares and hats are noise bursts in the 2.5-5 kHz band; kicks only count in songs with drums (piano bass
# notes look like kicks too).
PULSE_AMT = 0.22                       # how far toward white a pulse goes (a full flash is ~0.75)
PULSE_DECAY = 0.07                     # seconds a pulse takes to fade
PULSE_GAP = 0.1                        # seconds between pulses
PULSE_MOOD = 0.45                      # drums must have been going (auto-mood level) for pulses
PERC_DB = 6.0                          # a high-band jump this big...
PERC_FLAT = 0.25                       # ...that is this noisy = a snare or hat
PERC_LOUD = 6.0                        # pulses only on hits within this of the loudest lately (snare, not hats)
DRUMS_RECENT = 2.0                     # kicks only pulse if a snare/hat was heard within this many seconds
# v5: the pulse follows the main drum line. The beat (tempo and where beats fall) is worked out from the
# recent kicks and loud snares; only hits on a beat pulse, at most one per beat, so fills and ghost notes
# don't. If no hit lands on the beat for GRID_LOST beats, it locks on again.
GRID_SPAN = 8.0                        # seconds of drum hits the beat is worked out from
GRID_MIN, GRID_MAX = 0.33, 0.75        # seconds per beat (180 .. 80 beats per minute)
GRID_TOL = 0.07                        # a hit within this of a beat is on it
GRID_LOST = 4
PULSE_MAX = 0.4                        # v5 pulse at 100% on its slider
# v5 pulse shapes (v2's), picked by what's happening so the same situation always looks the same:
# just after a drop -> burst from the middle; build-up -> rise from the bottom; a drum fill -> sweep across;
# normal groove -> full board every 4th beat, left/right halves in between.
SHAPE_DROP = 1.5                       # seconds after a drop that beats burst
SHAPE_BUILD = 0.35                     # build-up level (0..1) for rising beats
FILL_HITS = 2                          # this many off-beat drum hits within the last beat = a fill
SHAPE_GAIN = 0.5                       # shape brightness at full pulse strength (full board ~ v4's pulse)
DRUM_EXTRA = 4.0                       # while drums play, a big flash must stand out this much more than usual
                                       # (the pulse already marks ordinary drum hits)
# v4 big flashes are judged against the whole song too, not just the last 30 s: after a long quiet stretch,
# getting louder while still chill doesn't count. The song's loud level: its 90th percentile over SONG_SPAN.
SONG_SPAN = 180.0
SECTION_DB = 6.0                       # pulses need the music within this of the song's loud level
BIG_NEAR = 4.0                         # big flashes and drops need an attack within this of it
# v3 notes: audio.Analyzer finds the notes C2..B6. 17 of them are shown, one per column: a window around
# where the melody has been over the last few seconds (it moves when that shifts by WINDOW_MOVE
# semitones). A note outside the window is drawn an octave in, so it stays on screen with its name.
WINDOW_SPAN = 5.0                      # seconds of melody the window centres on
WINDOW_MOVE = 4                        # semitones the centre must shift before the window moves
OTHER_ROWS = 3                         # notes that aren't the main one are at most this tall
MAIN_ROWS = 5                          # the main note is at least this tall: always 2+ rows above the rest
NOTE_FADE = 1.6                        # strength per second a note fades after it's struck
NOTE_STRIKE = 0.15                     # seconds the strike flash lasts
LEAD_FADE = 3.0                        # per second the melody marker fades
NOTE_CONFIRM = 0.045                   # seconds a weak note must be heard before it lights (half of
                                       # all detections are one-frame blips, and they're weak)
NOTE_STRONG = 0.6                      # notes at least this strong light at once
NEW_MAIN = 0.25                        # seconds a freshly struck strong note counts as the main note
# v3 steadiness (0..1, a slider): how long the main note keeps the tall bar before another can take it,
# and how long a side note must sound before it shows. 0 catches runs of 12 notes/s; 1 is calm.
HOLD_MIN, HOLD_MAX = 0.05, 0.30        # seconds the tall bar is held, at steadiness 0 and 1
SIDE_MIN, SIDE_MAX = 0.0, 0.15         # seconds a side note must sound before it shows
DEFAULT_STEADY = 0.0
STEP_DOWN = 2                          # while the main note rings, a new note below it only takes over if it's
                                       # a step away (a descending run) - harmony notes under the melody can't
V3_LOCAL = True                        # notes judged against their own register (see audio.detect): a soft
                                       # right-hand melody isn't lost under loud left-hand chords
V3_Q = 18.0                            # note finder sharpness for v3: a bit shorter listening window than the
                                       # archived modes' 24, so fast notes come through; still tells semitones apart
# v3 auto mood: drums and cymbals are noise in the 2.5-5 kHz band; piano and voices are clean tones there.
# Measured: soft piano 0.00-0.03, The Nights 0.16-0.19, a loud dramatic opening 0.2-0.3, EDM ~0.58.
# Calm songs (mood 0) get no flashes and notes that linger; energetic songs (mood 1) get everything.
MOOD_CALM, MOOD_ENERGETIC = 0.06, 0.16  # high-band noisiness for mood 0 and mood 1
MOOD_GATE_DB = -40.0                   # ignore frames whose high band is this quiet (just hiss)
MOOD_TIME = 6.0                        # seconds the mood takes to change
CALM_FADE = 0.45                       # notes fade this much slower in calm songs
# v3 familiarity: a note struck over and over (an accompaniment pattern) sinks into the background, so
# the notes that aren't repeating (usually the melody) stand out. Strikes are counted over FAM_TIME.
FAM_TIME = 6.0                         # seconds a strike is remembered for (fades out)
FAM_FREE = 3.0                         # this many recent strikes before a note starts to sink
FAM_SINK = 0.25                        # how fast it sinks per extra strike
FAM_BG = 6.0                           # this many: background; it only gets the tall bar if nothing else can
FAM_BELOW = 3                          # ...and only if it's this many semitones below where the melody has
                                       # been: an accompaniment repeats under the melody. Notes in the melody's
                                       # own range never sink (a fast melody repeats its notes too, and the
                                       # repeated notes at the start of Pirates are the tune)
REF_TIME = 1.0                         # v3: seconds to adapt to a quieter passage (the note finder alone
                                       # takes ~4 s, so quiet notes after a loud part didn't show)
LEAP = 0.3                             # v3: the main note stays in its voice: a leap of an octave costs
                                       # this much strength, so only a clearly stronger note wins it
# v3 melody picker (see _path_pick). Scores are in note-strength units (0..1).
PICKER = "rules"                       # "path" = the scoring picker, "rules" = the older stacked rules
PICK_LAG = 2                           # frames of look-ahead (~33 ms at 60 fps)
PICK_K = 6                             # candidates per frame: the strongest notes
PICK_MIN = 0.25                        # weaker notes aren't candidates
FRESH_T = 0.12                         # seconds a note counts as just struck
W_FRESH = 0.25                         # bonus: just struck
W_TOP = 0.2                            # bonus: the highest strong note (melodies are on top)
W_BG = 0.4                             # penalty: a background repeat (see familiarity)
W_NONE = 0.3                           # score of showing nothing (beats only weak notes)
W_SWITCH = 0.3                         # cost of moving the tall bar at all
W_LEAP = 0.6                           # extra cost per octave of leap beyond a step
W_EDGE = 0.15                          # cost of the tall bar appearing or disappearing
W_DEPTH = 0.6                          # penalty per octave below the right hand's range (the highest notes
                                       # struck strongly in the last TOP_T seconds): keeps the melody off the
                                       # left hand on piano
TOP_T = 0.8
DEPTH_FREE = 12                        # no penalty within this many semitones of the top (the melody's own range)
HAND_GAP = 99                          # rules picker: notes this far below the right hand's range (the highest
                                       # notes struck strongly in the last TOP_T s) are the left hand; they only
                                       # get the tall bar if nothing in the right hand can
TOP_STRONG = 0.6                       # only notes struck at least this strongly set the right hand's range
VOICE_RANGE = 12                       # v3: while the main note rings, a new note more than this far BELOW it
                                       # can't take over (melodies are on top; the bass is what steals it)
VOICE_TIME = 0.8                       # v3: ...but only for this long after it was struck (not a held drone)
MAIN_KEEP = 0.1                        # v3: the main note keeps the tall bar while above this, until a new
                                       # note is struck
REATTACK = 0.2                         # a note jumping this much while still sounding = struck again
NOTE_MAX = 5                           # at most this many notes lit at once: the strongest

# v2 beats: a kick is the bass jumping this far above its recent average
BEAT_WIN = 512                         # short window so kicks are sharp
BEAT_HZ = (40.0, 160.0)
BEAT_DB = 5.0
BEAT_MIN_GAP = 0.24                    # seconds; faster than ~250 bpm is not a kick
# v2 hits and drops. Everything is measured against this song's own recent history, not one loudest
# moment, so a quiet song, a loud song and the 2nd chorus all behave the same way.
HIT_WIN = 512                          # samples for "how loud is it right now" (~45 ms)
HISTORY = 30.0                         # seconds of song the loud level comes from
LOUD_PCT = 90                          # the song's loud level: louder than 90% of the last 30 s
CONTEXT = 4.0                          # seconds of "what it has sounded like just now"
HIT_ATTACK = 6.0                       # dB jump within ATTACK_WIN: a new sound, not a held one getting louder
ATTACK_WIN = 0.175                     # seconds
KICK_JUMP_WIN = 0.025                  # seconds; a kick is the bass rising over this long
HIT_NEAR = 2.0                         # within this of the loud level
HIT_STAND = 5.0                        # this far above the last few seconds
HIT_PEAK = 1.0                         # ...or this far ABOVE the loud level: a new high always counts
HIT_GAP = 0.4                          # seconds between hits
HIT_WARMUP = 4.0                       # seconds of a song heard before hits start
SONG_GAP = 1.0                         # this much silence = probably a new song: forget the old one's loudness
DROP_QUIET = 8.0                       # the last few seconds were this far under the loud level = a quiet part
DROP_NEAR = -1.0                       # a drop has to actually get loud, not just louder
PATTERNS = ("pulse", "sweep", "halves", "burst", "rise")
PATTERN_BEATS = 8                      # beats before the pattern changes
BEAT_LIFE = 0.45                       # seconds a beat's light lasts
COL_X = np.arange(COLS, dtype=float) - FIRST_COL          # 0..16 across the used columns
USED = (COL_X >= 0) & (COL_X < N_BANDS)
MID_X = (N_BANDS - 1) / 2
UP = (ROWS - 1 - np.arange(ROWS, dtype=float))[:, None]   # rows above the bottom


def beat_mask(kind, age, n):
    """(ROWS, COLS) light, 0..1, for beat number n of a pattern, `age` seconds after the kick."""
    x = np.broadcast_to(COL_X[None, :], (ROWS, COLS))
    fade = math.exp(-age / 0.14)
    if kind == "pulse":                    # the whole board
        m = np.full((ROWS, COLS), 0.8 * fade)
    elif kind == "sweep":                  # a bar of light runs across, alternating direction
        p = age * 70.0
        p = p if n % 2 == 0 else N_BANDS - 1 - p
        m = np.exp(-((x - p) / 1.6) ** 2) * math.exp(-age / 0.3)
    elif kind == "halves":                 # left, right, left, right
        side = (x < MID_X) if n % 2 == 0 else (x > MID_X)
        m = side * fade
    elif kind == "burst":                  # a ring out from the middle
        r = age * 45.0
        m = np.exp(-((np.abs(x - MID_X) - r) / 1.5) ** 2) * math.exp(-age / 0.3)
    else:                                  # "rise": a line climbing from the bottom row
        h = age * 18.0
        m = np.broadcast_to(np.exp(-((UP - h) / 0.8) ** 2) * math.exp(-age / 0.35), (ROWS, COLS))
    return np.where(USED[None, :], m, 0.0)


def shock_mask(age):
    """A drop's shockwave: an oval ring out from the middle of the keyboard."""
    x = COL_X[None, :]
    y = (np.arange(ROWS, dtype=float) - (ROWS - 1) / 2)[:, None] * 2.2
    d = np.sqrt((x - MID_X) ** 2 + y ** 2)
    m = np.exp(-((d - age * 30.0) / 2.0) ** 2) * math.exp(-age / 0.6)
    return np.where(USED[None, :], m, 0.0)


class Equalizer:
    def __init__(self):
        self.level = np.zeros(N_BANDS)
        self.recent_peak = np.zeros(N_BANDS)   # each bar's recent peak, slowly fading, to spot new chords
        self.chord_t = -99.0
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
        self.style = "v1"
        # v2
        self.kick_avg = None                   # its recent average
        self.beat_t = -99.0
        self.beat_n = 0
        self.beats = collections.deque()       # (time, pattern, n, strength)
        self.pattern = 0
        self.buildup = 0.0                     # 0..1 while a quiet part climbs back up
        self.hist_t, self.hist_v = collections.deque(), collections.deque()    # loudness over HISTORY, no silence
        self.short = collections.deque()                                # (time, loudness) over ATTACK_WIN
        self.kicks = collections.deque()                                # (time, bass dB) over KICK_JUMP_WIN
        self.hit_t = -99.0
        self.hit_amt = 0.0
        self.silent_for = 0.0
        # v3 notes
        self.an = None
        self.note_lvl = np.zeros(audio.N_NOTES)
        self.note_strike = np.zeros(audio.N_NOTES)
        self.note_seen = np.zeros(audio.N_NOTES)
        self.struck_t = np.full(audio.N_NOTES, -99.0)
        self.lead_lvl = np.zeros(12)
        self.main = -1                         # the main note (index into the notes), -1 = none
        self.main_t = -99.0                    # when it became the main note
        self.pick_buf = collections.deque()  # look-ahead frames for _path_pick
        self.chroma = collections.deque()      # (time, note-name profile) over FP_TIME, for v4 fingerprints
        self.mem_fp, self.mem_amt, self.mem_t = [], [], []    # v4: remembered moments and their flash
        self.onset_t = -99.0
        self.forced_amt = None
        self.ev_matched, self.ev_amt = False, 0.0  # the current attack's decision
        self.hi_hist = collections.deque()     # v4 drum pulse: recent high-band loudness
        self.perc_t = self.kick_t = self.pulse_t = self.drums_t = -99.0
        self.perc_peak, self.perc_seen = -200.0, 0.0
        self.pulse = 0.0
        self.song_v = collections.deque()      # (time, loudness) every 0.25 s over SONG_SPAN
        self.drum_hits = collections.deque()   # v5: recent drum hit times
        self.beat_len = self.beat_at = None    # v5: seconds per beat, and the time of a beat
        self.grid_found_t = -99.0
        self.next_beat = None                  # v5: when the next beat is due
        self.beat_ok_t = -99.0                 # v5: last time a real hit landed on the beat
        self.pulse_strength = 0.6
        self.shapes = collections.deque()      # v5: (time, shape, beat number, strength) of recent pulses
        self.shape_n = 0
        self.song_loud = None
        self.low = 24                          # the leftmost note shown (24 = C4)
        self.recent_main = collections.deque()  # (time, main note) over WINDOW_SPAN
        self.mood = 0.5                        # 0 = calm, 1 = energetic (v3 auto mood)
        self.fam = np.zeros(audio.N_NOTES)     # recent strikes per note (familiarity)
        self.prev_found = np.zeros(audio.N_NOTES)
        self.strike_lvl = np.zeros(audio.N_NOTES)  # how strong each note was when last struck
        self.sink = np.ones(audio.N_NOTES)     # 1 = normal, smaller = sunk into the background
        self.background = np.zeros(audio.N_NOTES, bool)
        self.auto = True
        self.melody_only = False
        self.steady = DEFAULT_STEADY
        self.note_on = np.zeros(audio.N_NOTES)  # how long each note has been lit

    def _bands(self, rate):
        f = np.fft.rfftfreq(FFT, 1 / rate)
        hi = min(HIGH_HZ, rate * 0.45)
        cuts = np.geomspace(LOW_HZ, hi, N_BANDS + 1)
        idx = np.searchsorted(f, cuts)
        lo, up = idx[:-1], np.maximum(idx[1:], idx[:-1] + 1)       # at least one bin per band
        mid = np.sqrt(cuts[:-1] * cuts[1:])
        self.tilt = TILT_DB * np.log2(mid / LOW_HZ)
        fb = np.fft.rfftfreq(BEAT_WIN, 1 / rate)
        a = max(1, int(np.searchsorted(fb, BEAT_HZ[0])))
        self.kick_bins = (a, max(int(np.searchsorted(fb, BEAT_HZ[1])), a + 1))
        return lo, up

    def step(self, x, rate, dt, sens=1.0, style="v1", hold=0.0, auto=True, melody=False, steady=None,
             pulse=0.6):
        """x: the latest samples (mono float). Returns True on the frame a drop is detected."""
        self.t += dt
        self.style = style if style in DROP else "v1"
        self.auto = auto
        self.melody_only = melody              # v3: just the main melody note, no side notes or flashes
        self.steady = DEFAULT_STEADY if steady is None else steady
        self.pulse_strength = pulse                # v5 drum pulse strength 0..1
        if rate != self.rate:
            self.rate, self.edges = rate, self._bands(rate)
        if self.style in NOTE_STYLES:
            self._notes(np.asarray(x, float), rate, dt)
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
        prof = PROFILE.get(self.style)
        if hold <= 0:
            self.level = np.maximum(target, self.level - dt * FALL)
        else:
            new = float(np.maximum(0.0, target - self.recent_peak).sum())
            self.chord_new = new
            if new >= CHORD_RISE and self.t - self.chord_t > CHORD_GAP:
                self.chord_t = self.t
            swapping = self.t - self.chord_t < CHORD_SWAP
            fall = FALL if swapping else FALL * (1 - HOLD_FALL * hold)     # old chord clears out fast
            up = target > self.level
            bloom = min(1.0, dt / (0.01 + HOLD_BLOOM * hold))
            self.level = np.where(up, self.level + (target - self.level) * bloom,
                                  np.maximum(target, self.level - dt * fall))
        self.recent_peak = np.maximum(target, self.recent_peak - dt * CHORD_MEMORY)
        self.peak = np.maximum(self.level, self.peak - dt * PEAK_FALL)
        self.bass = float(np.clip(self.level[:3].mean() / ROWS, 0, 1))

        if prof:
            return self._v2(x, dt, silent)
        self.beats.clear()
        self.buildup = 0.0

        # v1 drop mode. Silence (a pause, the gap between songs) is left out entirely.
        p = DROP["v1"]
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
            dropped = (self.song - self.fast < p["near"] and self.fast - low > p["rise"]
                       and self.song - low > p["quiet"] and self.heard > p["heard"]
                       and self.t - self.drop_t > p["gap"])
            calm = float(np.clip((self.song - self.fast - 3.0) / 8.0, 0, 1))   # 1 = well into a quiet part
        if dropped:
            self.drop_t, self.flash = self.t, 1.0
        self.flash *= math.exp(-dt / 0.3)
        after = float(np.clip(1 - (self.t - self.drop_t) / p["glow"], 0, 1))
        self.energy = max(after, 1 - calm)
        return dropped

    def _v2(self, x, dt, silent):
        """Hits: a sudden sound that is among the loudest of the song AND stands out from the last few
        seconds; the flash is as strong as it stands out. A hit right after a quiet part is a drop."""
        p = DROP["v2"]
        now = 10 * math.log10(float(np.mean(x[-HIT_WIN:] ** 2)) + 1e-12)
        hit = dropped = False
        calm = 0.0
        if silent:
            self.heard = 0.0                   # a pause starts over: resuming is not a hit
            self.fast = None
            self.short.clear()
            self.kicks.clear()
            self.kick_avg = None
            self.silent_for += dt
            if self.silent_for >= SONG_GAP:    # gap between songs: the next one sets its own loud level
                self.hist_t.clear()
                self.hist_v.clear()
                self.mem_fp, self.mem_amt, self.mem_t = [], [], []    # and its own moments to remember
                self.song_v.clear()
                self.song_loud = None
                self.drum_hits.clear()
                self.beat_len = self.beat_at = self.next_beat = None
        else:
            self.silent_for = 0.0
            self.heard += dt
            self.fast = now if self.fast is None else self.fast + (now - self.fast) * min(1.0, dt / 0.25)
            self.hist_t.append(self.t)
            self.hist_v.append(now)
            if self.fast is not None and (not self.song_v or self.t - self.song_v[-1][0] >= 0.25):
                self.song_v.append((self.t, self.fast))
                while self.t - self.song_v[0][0] > SONG_SPAN:
                    self.song_v.popleft()
                if len(self.song_v) >= 12:
                    self.song_loud = float(np.percentile([v for _t, v in self.song_v], 90))
            while self.hist_t and self.t - self.hist_t[0] > HISTORY:
                self.hist_t.popleft()
                self.hist_v.popleft()
            self.short.append((self.t, now))
            while self.t - self.short[0][0] > ATTACK_WIN:
                self.short.popleft()
        if not silent and len(self.hist_v) > 3.0 / dt:
            v = np.fromiter(self.hist_v, float, len(self.hist_v))
            t = np.fromiter(self.hist_t, float, len(self.hist_t))
            loud = float(np.percentile(v, LOUD_PCT))
            ctx = v[(t >= self.t - CONTEXT) & (t < self.t - 0.2)]
            ctx_mid = float(np.median(ctx)) if len(ctx) > 0.5 / dt else loud
            attack = now - min((v for _t, v in list(self.short)[:-1]), default=now)
            stand = now - ctx_mid
            prof = PROFILE[self.style]
            need = HIT_STAND + prof["stand"]
            big = (now >= loud - HIT_NEAR and stand >= need) or now >= loud + HIT_PEAK + prof["peak"]
            hit = (attack >= HIT_ATTACK and big and self.heard > p["heard"]
                   and self.t - self.hist_t[0] > HIT_WARMUP and self.t - self.hit_t > HIT_GAP)
            # one drop per quiet part: the quiet stretch has to come after the last drop
            dropped = (hit and loud - ctx_mid >= DROP_QUIET and now >= loud + DROP_NEAR
                       and self.t - self.drop_t > max(p["gap"], CONTEXT))
            self.forced_amt = None
            new_event = attack >= ONSET_DB and self.t - self.onset_t >= ONSET_GAP
            if self.style in FLASH_STYLES and self.heard > p["heard"] and (hit or new_event):
                # one attack = one event: the memory decides once, when it starts, and that decision also
                # covers v2's rule firing a frame or two later as the attack peaks
                fp = self._fingerprint()
                if fp is not None:
                    if new_event:
                        self.onset_t = self.t
                    amt = 0.0
                    if hit:
                        amt = 1.0 if dropped else float(np.clip(
                            0.35 + max(0.0, stand - need) / 10 + (now - loud + HIT_NEAR) / 8, 0.3, 0.9))
                    amt = self._recall(fp, amt, dropped, same_event=not new_event)
                    hit = amt > 0 and self.t - self.hit_t > HIT_GAP
                    self.forced_amt = amt if hit else None
            if self.style in FLASH_STYLES and self.song_loud is not None and now < self.song_loud - BIG_NEAR:
                hit = dropped = False                         # louder than lately, but still a chill part
            if (self.style in FLASH_STYLES and hit and not dropped and self.t - self.drums_t < DRUMS_RECENT
                    and stand < need + DRUM_EXTRA and now < loud + HIT_PEAK + DRUM_EXTRA):
                hit = False                                   # an ordinary drum hit: the pulse covers it
            calm = float(np.clip((loud - self.fast - 4.0) / 8.0, 0, 1))      # 1 = well into a quiet part
            # build-up: a quiet part climbing back towards the loud level
            floor = float(np.percentile(ctx, 10)) if len(ctx) > 0.5 / dt else loud
            rise = float(np.clip((self.fast - floor) / max(1.0, loud - floor), 0, 1))
            target = rise * min(1.0, calm * 3) if calm > 0.05 else 0.0
            self.buildup += (target - self.buildup) * min(1.0, dt / 0.4)
        else:
            self.buildup *= math.exp(-dt / 0.4)
        if hit:
            self.hit_t = self.t
            self.hit_amt = self.forced_amt if self.forced_amt is not None else (1.0 if dropped else float(np.clip(
                0.35 + max(0.0, stand - need) / 10 + (now - loud + HIT_NEAR) / 8, 0.3, 0.9)))
            self.flash = max(self.flash, self.hit_amt)
        if dropped:
            self.drop_t = self.t
            self.pattern = (self.pattern + 1) % len(PATTERNS)       # every drop starts a fresh pattern
            self.beat_n = 0
        self.flash *= math.exp(-dt / 0.25)
        after = float(np.clip(1 - (self.t - self.drop_t) / p["glow"], 0, 1))
        self.energy = max(after, 1 - calm, self.buildup * 0.9)

        # kicks / bass notes
        if not silent:
            w = x[-BEAT_WIN:]
            spec = np.abs(np.fft.rfft(w * np.hanning(BEAT_WIN))) ** 2
            a, b = self.kick_bins
            k = 10 * math.log10(float(spec[a:b].sum()) + 1e-12)
            if self.kick_avg is None:
                self.kick_avg = k
            # compare with the newest reading at least KICK_JUMP_WIN old (same at any frame rate)
            while len(self.kicks) > 1 and self.t - self.kicks[1][0] >= KICK_JUMP_WIN - 1e-3:
                self.kicks.popleft()
            jump = k - (self.kicks[0][1] if self.kicks else k)
            is_beat = (k - self.kick_avg > BEAT_DB and jump > 1.0 and self.t - self.beat_t > BEAT_MIN_GAP
                       and self.heard > 1.0 and calm < 0.5)
            self.kick_avg += (k - self.kick_avg) * min(1.0, dt / 1.2)
            self.kicks.append((self.t, k))
            if is_beat:
                self.kick_t = self.t
                if self.beat_n and self.beat_n % PATTERN_BEATS == 0:
                    self.pattern = (self.pattern + 1) % len(PATTERNS)
                strength = (0.45 + 0.45 * after) * PROFILE[self.style]["beat"]   # harder right after a drop
                self.beats.append((self.t, PATTERNS[self.pattern], self.beat_n, strength))
                self.beat_t = self.t
                self.beat_n += 1
        while self.beats and self.t - self.beats[0][0] > BEAT_LIFE:
            self.beats.popleft()
        if self.style in FLASH_STYLES:
            drums_on = self.t - self.drums_t < DRUMS_RECENT       # a real snare/hat lately, not just bass notes
            drum = (self.perc_t == self.t or (self.kick_t == self.t and drums_on)) and drums_on
            loud_part = (self.song_loud is not None and self.fast is not None
                         and self.fast >= self.song_loud - SECTION_DB)
            if self.style == "v5":
                on = drum and self._on_beat(self.t)           # every hit feeds the beat
                if on:
                    self.beat_ok_t = self.t
                    self.next_beat = self.beat_at + self.beat_len
                # once the beat is known, pulse ON it (like a metronome locked to the drummer), as long as
                # real hits keep confirming it - steadier than waiting for each hit, and no reaction delay
                due = (self.beat_len is not None and self.next_beat is not None and self.t >= self.next_beat - dt / 2
                       and self.t - self.beat_ok_t <= GRID_LOST * self.beat_len)
                if due:
                    self.next_beat += self.beat_len
                drum = on or due
                amt = PULSE_MAX * self.pulse_strength
            else:
                amt = PULSE_AMT
            building = self.style == "v5" and self.buildup >= SHAPE_BUILD   # v5 also pulses through build-ups
            if drum and (loud_part or building) and amt > 0 and self.t - self.pulse_t >= PULSE_GAP:
                self.pulse_t = self.t
                if self.style == "v5":                        # a shaped pulse
                    self.shapes.append((self.t, self._shape(), self.shape_n, amt / PULSE_MAX))
                    self.shape_n += 1
                else:
                    self.pulse = amt
        self.pulse *= math.exp(-dt / PULSE_DECAY)
        while self.shapes and self.t - self.shapes[0][0] > BEAT_LIFE:
            self.shapes.popleft()
        return dropped

    def _notes(self, x, rate, dt):
        """v3: which notes are sounding, with a strike flash when one starts and a fade as it rings."""
        if self.an is None or self.an.rate != rate:
            self.an = audio.Analyzer(rate, V3_Q)
        need = self.an.size
        if len(x) < need:
            x = np.concatenate([np.zeros(need - len(x)), x])
        x = x[-need:]
        silent = self.an.update(x, dt)
        if not silent:
            self._mood(x, rate, dt)
        self.an.note_ref *= math.exp(-dt / REF_TIME)          # follow quiet passages quickly
        found = self.an.detect(x, dt, 1.0, silent, local=V3_LOCAL)
        self.note_seen = np.where(found > 0, self.note_seen + dt, 0.0)
        found = np.where((self.note_seen >= NOTE_CONFIRM - 1e-6) | (found >= NOTE_STRONG), found, 0.0)
        lead = np.zeros(12) if silent else self.an.lead(dt, 1)        # the one main melody note
        struck = (found > 0) & ((self.note_lvl < 0.25) | (found - self.prev_found >= REATTACK))
        self.prev_found = found
        self.struck_t = np.where(struck, self.t, self.struck_t)
        self.fam = self.fam * math.exp(-dt / FAM_TIME) + struck
        self.strike_lvl = np.where(struck, found, self.strike_lvl)
        # where the melody has been: recent main notes, leaving out ones that are themselves repeated a lot
        # (so the tall bar landing on the accompaniment doesn't drag the melody's range down with it)
        mains = [m for _t, m in self.recent_main]
        fresh_mains = [m for m in mains if self.fam[m] < FAM_BG] or mains
        floor = int(np.percentile(fresh_mains, 20)) - FAM_BELOW if fresh_mains else -1
        repeated = np.where(np.arange(audio.N_NOTES) < floor, self.fam, 0.0)   # only under the melody
        self.sink = 1.0 / (1.0 + FAM_SINK * np.maximum(0.0, repeated - FAM_FREE))
        self.background = repeated >= FAM_BG
        self.note_strike = np.where(struck, 1.0, self.note_strike * math.exp(-dt / NOTE_STRIKE))
        fade = NOTE_FADE * (CALM_FADE + (1 - CALM_FADE) * self.mood) if self.auto else NOTE_FADE
        self.note_lvl = np.maximum(found, self.note_lvl - dt * fade)
        self.note_on = np.where(self.note_lvl > 0.02, self.note_on + dt, 0.0)
        if self.an.mag is not None:                           # note names sounding now, for fingerprints
            c = self.an.mag[:audio.N_NOTES].reshape(-1, 12).sum(axis=0)
            self.chroma.append((self.t, c / max(float(c.sum()), 1e-9)))
        while self.chroma and self.t - self.chroma[0][0] > FP_TIME:
            self.chroma.popleft()
        self.lead_lvl = np.maximum(lead, self.lead_lvl - dt * LEAD_FADE)
        # the main note: a strong note that was just struck (the highest, if several: melodies are
        # usually on top) shows at once; then the melody tracker's note, which takes ~50 ms to be sure
        # and picks the octave; with no clear melody, the strongest note above the bass
        main = self._path_pick() if PICKER == "path" else self._rule_pick(silent)
        if main != self.main:
            self.main_t = self.t
        self.main = main
        if main >= 0:
            self.recent_main.append((self.t, main))
        while self.recent_main and self.t - self.recent_main[0][0] > WINDOW_SPAN:
            self.recent_main.popleft()
        if self.recent_main:
            mid = int(np.median([m for _t, m in self.recent_main]))
            want = int(np.clip(mid - N_BANDS // 2, 0, audio.N_NOTES - N_BANDS))
            if abs(want - self.low) >= WINDOW_MOVE:
                self.low = want

    def _path_pick(self):
        """The main note, chosen as the best-looking path through the notes over a short look-ahead.
        Each frame, the strongest notes are candidates (plus 'nothing'). A note scores for being strong,
        just struck, and the top voice; background repeats score less. Moving the tall bar costs a little
        (against flicker) and more for big leaps (against octave jumps). The picker decides the note
        PICK_LAG frames back, once it has seen what comes next, so one-frame blips don't win."""
        lvl = self.note_lvl
        cands = [int(i) for i in np.argsort(-lvl)[:PICK_K] if lvl[i] >= PICK_MIN and i >= 12]
        hand = np.nonzero((self.t - self.struck_t < TOP_T) & (self.strike_lvl >= TOP_STRONG))[0]
        right = int(hand.max()) if len(hand) else -1          # top of the right hand's range lately
        strong = [i for i in cands if lvl[i] >= 0.5]
        top = max(strong) if strong else -1
        frame = {-1: W_NONE}
        for i in cands:
            score = float(lvl[i])
            if self.t - self.struck_t[i] < FRESH_T:
                score += W_FRESH
            if i == top:
                score += W_TOP
            if self.background[i]:
                score -= W_BG
            if right >= 0:
                score -= W_DEPTH * max(0, right - i - DEPTH_FREE) / 12   # well below: the left hand
            frame[i] = score
        self.pick_buf.append(frame)
        if len(self.pick_buf) <= PICK_LAG:
            return self.main
        if self.main >= 0 and self.t - self.main_t < HOLD_MIN and lvl[self.main] > 0.3:
            self.pick_buf.popleft()                           # a new main note shows for at least HOLD_MIN
            return self.main
        # best path through the buffered frames, starting from the note already on the tall bar
        prev, back = {self.main: 0.0}, []
        for fr in self.pick_buf:
            cur, bp = {}, {}
            for c, e in fr.items():
                best, arg = max((sc - self._move(p, c), p) for p, sc in prev.items())
                cur[c], bp[c] = best + e, arg
            back.append(bp)
            prev = cur
        state = max(prev, key=prev.get)
        for bp in reversed(back[1:]):
            state = bp[state]
        self.pick_buf.popleft()
        return state

    @staticmethod
    def _move(a, b):
        """What moving the tall bar from note a to note b costs (-1 = nothing)."""
        if a == b:
            return 0.0
        if a < 0 or b < 0:
            return W_EDGE
        return W_SWITCH + W_LEAP * max(0, abs(a - b) - 2) / 12

    def _rule_pick(self, silent):
        """The old stacked rules, kept so the scorecard can compare (PICKER = \"rules\")."""
        lvl, main = self.note_lvl, -1
        fresh = np.nonzero((self.t - self.struck_t < NEW_MAIN) & (lvl >= NOTE_STRONG))[0]
        fresh = fresh[fresh >= 12]
        held = np.nonzero(self.an.held & (lvl > 0.3))[0] if not silent else np.zeros(0, int)
        # background notes (repeated a lot) only get the tall bar if no other note can have it.
        # Between notes the main note keeps it until a new note is struck: otherwise a held bass or
        # drone takes it in every gap and the tall bar bounces between the melody and the bass.
        hand = np.nonzero((self.t - self.struck_t < TOP_T) & (self.strike_lvl >= TOP_STRONG))[0]
        right_hand = (np.arange(audio.N_NOTES) > hand.max() - HAND_GAP) if len(hand) else np.ones(audio.N_NOTES, bool)
        old = self.main
        ringing = (old >= 0 and lvl[old] > MAIN_KEEP and self.t - self.struck_t[old] < VOICE_TIME
                   and right_hand[old])                      # a left-hand main note isn't protected
        if ringing:                            # melodies are on top: notes below can't steal a ringing one,
            below = VOICE_RANGE if lvl[old] < 0.5 else STEP_DOWN       # except a step down, or once it fades
            fresh = fresh[fresh >= old - below]
        keep = ringing and not len(fresh)
        for allowed in (() if keep else (~self.background & right_hand, right_hand, ~self.background,
                                         np.ones(audio.N_NOTES, bool))):
            f, h = fresh[allowed[fresh]], held[allowed[held]]
            strong = np.nonzero(allowed & (lvl > 0.5))[0]
            strong = strong[strong >= 12]
            if len(f):
                newest = f[self.struck_t[f] >= self.struck_t[f].max() - 0.03]
                main = self._pick(newest, top=0.1)            # several struck at once: the top voice
            elif len(h):
                main = self._pick(h)
            elif len(strong):
                main = self._pick(strong)
            if main >= 0:
                break
        if keep:
            main = old
        struck_now = main in fresh and lvl[main] >= lvl[old] + 0.1 and lvl[old] < 0.8 if old >= 0 else True
        hold_for = HOLD_MIN + (HOLD_MAX - HOLD_MIN) * self.steady
        if (main != old and old >= 0 and lvl[old] > 0.4 and self.t - self.main_t < hold_for
                and not (struck_now and self.t - self.main_t >= HOLD_MIN)):
            main = old                         # one tall bar at a time, and it doesn't flicker
        return main

    def _pick(self, cands, top=0.0):
        """The candidate that best continues the melody: strong, and near the last main note."""
        lvl, prev = self.note_lvl, self.main
        score = lvl[cands] + top * (cands == cands.max())
        if prev >= 0:
            score = score - LEAP * np.minimum(np.abs(cands - prev), 24) / 12
        return int(cands[np.argmax(score)])

    def _mood(self, x, rate, dt):
        """Calm (0) to energetic (1), from how noisy the 2.5-5 kHz band is, over several seconds."""
        w = x[-512:] * np.hanning(512)
        sp = np.abs(np.fft.rfft(w)) ** 2 + 1e-12
        hi = sp[int(2500 * 512 / rate):]
        hi_db = 10 * math.log10(float(hi.sum()))
        if 10 * math.log10(hi.sum() / sp.sum()) < MOOD_GATE_DB:
            self.hi_hist.clear()
            return                                            # near-silent up there: only hiss, no info
        noisy = float(np.exp(np.mean(np.log(hi))) / np.mean(hi))
        rise = hi_db - min((v for _t, v in self.hi_hist), default=hi_db)
        self.perc_peak = max(hi_db, self.perc_peak - 3.0 * (self.t - self.perc_seen))
        self.perc_seen = self.t
        if rise >= PERC_DB and noisy >= PERC_FLAT:
            self.drums_t = self.t                             # some drum (snare or hat) is playing
            if hi_db >= self.perc_peak - PERC_LOUD:
                self.perc_t = self.t                          # one of the louder ones: a snare
        self.hi_hist.append((self.t, hi_db))
        while self.hi_hist and self.t - self.hi_hist[0][0] > 0.06:
            self.hi_hist.popleft()
        target = float(np.clip((noisy - MOOD_CALM) / (MOOD_ENERGETIC - MOOD_CALM), 0, 1))
        self.mood += (target - self.mood) * min(1.0, dt / MOOD_TIME)

    def _shape(self):
        """v5: which of v2's shapes this beat gets, from what the music is doing right now."""
        if self.t - self.drop_t < SHAPE_DROP:
            return "burst"                                    # just dropped: rings out from the middle
        if self.buildup >= SHAPE_BUILD:
            return "rise"                                     # building up: climbs from the bottom
        if self.beat_len and self.beat_at is not None:
            offbeat = [h for h in self.drum_hits
                       if abs(((h - self.beat_at) / self.beat_len + 0.5) % 1 - 0.5) * self.beat_len > GRID_TOL]
            now = sum(1 for h in offbeat if 0 < self.t - h <= self.beat_len * 1.01)
            usual = len(offbeat) * self.beat_len / GRID_SPAN  # off-beat hits per beat, lately
            if now >= FILL_HITS and now >= 2 * usual + 1:
                return "sweep"                                # a fill: much busier than this song usually is
        return "pulse" if self.shape_n % 4 == 0 else "halves" # groove: full board every 4th beat, halves between

    def _on_beat(self, t):
        """v5: note a drum hit at time t; True if it lands on the beat (and the beat hasn't pulsed yet)."""
        self.drum_hits.append(t)
        while t - self.drum_hits[0] > GRID_SPAN:
            self.drum_hits.popleft()
        if t - self.grid_found_t >= 0.5 and len(self.drum_hits) >= 6:
            self.grid_found_t = t
            self._find_beat()
        if self.beat_len is None:
            return False
        if self.beat_at is None or t - self.beat_at > GRID_LOST * self.beat_len:
            self.beat_at = t                                  # (re)lock onto this hit
            return True
        k = round((t - self.beat_at) / self.beat_len)
        if k < 1:
            return False                                      # this beat already pulsed
        if abs(t - (self.beat_at + k * self.beat_len)) <= GRID_TOL:
            self.beat_at = t                                  # on the beat: follow it
            return True
        return False                                          # a fill, ghost note or off-beat hit

    def _find_beat(self):
        """The beat that best explains the recent drum hits: the time between beats (counting hits 1-4
        beats apart, so it doesn't lock onto half or double the tempo) and where the beats fall."""
        hits = np.array(self.drum_hits)
        gaps = (hits[None, :] - hits[:, None]).ravel()
        gaps = gaps[(gaps > 0.2) & (gaps < 4 * GRID_MAX + 0.1)]
        if len(gaps) < 4:
            return
        lens = np.arange(GRID_MIN, GRID_MAX, 0.005)
        score = sum(np.exp(-((gaps[None, :] - m * lens[:, None]) / 0.02) ** 2).sum(axis=1) / m for m in (1, 2, 3, 4))
        self.beat_len = float(lens[int(np.argmax(score))])
        # where beats fall: the hit that the most other hits line up with
        off = ((hits[None, :] - hits[:, None]) / self.beat_len)
        fit = (np.abs(off - np.round(off)) * self.beat_len <= GRID_TOL).sum(axis=1)
        best = hits[fit >= fit.max()].max()                    # the latest of the best-fitting hits
        if self.beat_at is None or abs(((self.beat_at - best) / self.beat_len) % 1 - 0.5) < 0.5 - GRID_TOL / self.beat_len:
            self.beat_at = float(best)                        # re-align when the phase has drifted

    def _fingerprint(self):
        """Which note names sounded over the last FP_TIME s, in FP_SLICES steps, as a unit vector."""
        if len(self.chroma) < 6:
            return None
        t0 = self.t - FP_TIME
        parts = []
        for k in range(FP_SLICES):
            a, b = t0 + k * FP_TIME / FP_SLICES, t0 + (k + 1) * FP_TIME / FP_SLICES
            cs = [c for t, c in self.chroma if a <= t < b + 1e-9]
            parts.append(np.mean(cs, axis=0) if cs else np.zeros(12))
        v = np.concatenate(parts)
        v = v - v.mean()
        n = float(np.linalg.norm(v))
        return v / n if n > 1e-9 else None

    def _recall(self, fp, amt, dropped, same_event=False):
        """v4: if this moment matches one heard earlier, make the same flash decision as then (a drop
        always flashes); otherwise remember this one with its decision. Later frames of the same attack
        keep the decision made when it started (a new moment's entry is updated if it turns into a hit)."""
        if same_event:
            if self.ev_matched:
                return amt if dropped else self.ev_amt
            if amt > self.ev_amt and self.mem_amt:
                self.mem_amt[-1] = self.ev_amt = amt
            return amt
        if self.mem_fp:
            sims = np.array(self.mem_fp) @ fp
            best = int(np.argmax(sims))
            if sims[best] >= FP_SIM and self.t - self.mem_t[best] > 0.25:
                self.ev_matched, self.ev_amt = True, self.mem_amt[best]
                return amt if dropped else self.ev_amt
        self.ev_matched, self.ev_amt = False, amt
        self.mem_fp.append(fp)
        self.mem_amt.append(amt)
        self.mem_t.append(self.t)
        if len(self.mem_fp) > MEM_MAX:
            del self.mem_fp[0], self.mem_amt[0], self.mem_t[0]
        return amt

    def flash_scale(self):
        """How much flashes and shockwaves show: less in calm songs (v3 with auto mood), none in
        melody-only."""
        if self.style in FLASH_STYLES:         # v4/v5 are about flashes: melody-only keeps them
            return self.mood if self.auto else 1.0
        if self.style != "v3":
            return 1.0
        if self.melody_only:
            return 0.0
        return self.mood if self.auto else 1.0

    def column(self, i):
        """The column note i is drawn in: its own, or an octave in if it's outside the window."""
        while i < self.low:
            i += 12
        while i >= self.low + N_BANDS:
            i -= 12
        return FIRST_COL + i - self.low

    def _draw_notes(self, out, color, hi):
        """One solid column per note, never blended into the background. Only the main note is tall."""
        shown = self.note_lvl.copy()
        if (shown > 0.02).sum() > NOTE_MAX:
            shown[np.argsort(-shown)[NOTE_MAX:]] = 0.0
        if self.main >= 0:
            shown[self.main] = self.note_lvl[self.main]       # the main note always shows
        cols = {}                                             # column -> (height, strike, is main)
        for i in np.nonzero(shown > 0.02)[0]:
            main = i == self.main
            if self.melody_only and not main:
                continue
            if not main and self.note_on[i] < SIDE_MIN + (SIDE_MAX - SIDE_MIN) * self.steady:
                continue                                      # side notes that only blip don't show
            tall = min(1.0, max(0.15, (shown[i] - 0.25) / 0.6)) * ROWS     # notes come in at ~0.6..0.9
            tall = max(tall, MAIN_ROWS) if main else min(tall * OTHER_ROWS / ROWS, OTHER_ROWS) * self.sink[i]
            c = self.column(int(i))
            if c not in cols or main or (not cols[c][2] and tall > cols[c][0]):
                cols[c] = (tall, self.note_strike[i], main)
        for c, (tall, strike, main) in cols.items():
            n = min(ROWS, int(math.ceil(tall - 0.15)))
            tone = color if main else color * 0.85            # solid, top to bottom
            for b in range(n):                                # b = rows above the bottom
                out[ROWS - 1 - b, c] = tone

    def beat_light(self):
        """How bright the latest beat still is, 0..1 (v2)."""
        if self.style not in PROFILE or not self.beats:
            return 0.0
        t0, _k, _n, strength = self.beats[-1]
        return strength * math.exp(-(self.t - t0) / 0.15)

    @staticmethod
    def colors(color, white, solid):
        """The bar color (more saturated with `solid`) and the highlight used wherever white used to be:
        pure white at white=1, the bar color itself at white=0."""
        color = np.asarray(color, float)
        top = max(1.0, float(color.max()))
        color = color * (1 + (255 / top - 1) * solid)                 # solid: full-strength version of the color
        return color, color + (255 - color) * white

    def frame(self, bg, color, drops=True, white=1.0, solid=0.0, bars=0.0, bar_color=None):
        """bg: (ROWS, COLS, 3) background; color: rgb bar color. Returns a new frame.
        white 0..1: how white flashes, bar tops, peaks and beats get (1 = white, 0 = the bar color).
        solid 0..1: stronger bars: fully saturated, hard tops, less dimming in quiet parts."""
        color, hi = self.colors(color, white, solid)
        out = np.array(bg, float, copy=True)
        v2 = drops and self.style in PROFILE                 # v2 and v3 effects
        floor = CALM_DIM + (1 - CALM_DIM) * 0.6 * solid               # how dim quiet parts get
        light = (floor + (1 - floor) * self.energy) if drops else 1.0
        cols = np.arange(N_BANDS) + FIRST_COL
        fade = (0.55 + (0.35 * self.buildup if v2 else 0.0)) * (1 - 0.7 * solid)   # bar tops fade to the highlight
        notes = self.style in NOTE_STYLES                   # drawn last, on top of any flash
        for b in range(0 if notes else ROWS):                  # b = rows above the bottom
            row = ROWS - 1 - b
            k = np.clip(self.level - b, 0, 1)
            if solid:
                k = np.clip((k - 0.5) * (1 + 6 * solid) + 0.5, 0, 1)   # hard edge instead of a soft top
            tone = color + (hi - color) * (b / (ROWS - 1)) * fade
            out[row, cols] += (tone * light - out[row, cols]) * k[:, None]
        top = np.clip(np.ceil(self.peak) - 1, 0, ROWS - 1).astype(int)
        show = (self.peak > self.level + 0.3) & (not notes)
        for i in np.nonzero(show)[0]:
            out[ROWS - 1 - top[i], cols[i]] = hi * 0.85 * light        # falling peak dot
        if v2:
            age = self.t - self.drop_t
            if age < 1.2:
                out += (hi - out) * (shock_mask(age) * self.flash_scale())[..., None]
            if self.beats:
                tint = color + (hi - color) * 0.6                      # beats are a paler version of the color
                m = np.zeros((ROWS, COLS))
                for t0, kind, n, strength in self.beats:
                    m = np.maximum(m, beat_mask(kind, self.t - t0, n) * strength)
                out = np.maximum(out, out + (tint - out) * np.clip(m, 0, 1)[..., None])
        if notes and bars > 0:                                # v5: the frequency bars, dim, under the notes
            bc = np.asarray(color if bar_color is None else bar_color, float)
            for b in range(ROWS):
                k = np.clip(self.level - b, 0, 1)[:, None] * bars
                out[ROWS - 1 - b, cols] += (bc - out[ROWS - 1 - b, cols]) * k
        if drops and self.pulse > 0.01:
            out += (hi - out) * self.pulse                    # v4 drum pulse
        if drops and self.shapes:                             # v5 shaped pulses
            m = np.zeros((ROWS, COLS))
            for t0, kind, n, strength in self.shapes:
                m = np.maximum(m, beat_mask(kind, self.t - t0, n) * strength * SHAPE_GAIN)
            out += (hi - out) * np.clip(m, 0, 1)[..., None]
        if drops and self.flash > 0.01:
            out += (hi - out) * self.flash * (0.75 if v2 else 0.85) * self.flash_scale()
        if notes:
            self._draw_notes(out, color, hi)
        return np.clip(out, 0, 255)

    def mouse(self, color, drops=True, white=1.0, solid=0.0):
        color, hi = self.colors(color, white, solid)
        floor = CALM_DIM + (1 - CALM_DIM) * 0.6 * solid
        light = (floor + (1 - floor) * self.energy) if drops else 1.0
        c = color * (0.15 + 0.85 * self.bass) * light
        if drops:
            beat = self.beat_light() * 0.7 if self.style in PROFILE else 0.0
            c = c + (hi - c) * max(self.flash * 0.85 * self.flash_scale(), beat)
        return c
