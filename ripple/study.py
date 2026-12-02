"""Study lighting for Ripple: a Pomodoro timer on the keyboard and slow, dim ambient backgrounds.

Ripple calls Study.poll() and Study.frame() every frame; everything here is plain numpy so it can be
tested without the keyboard. Settings live in study.json next to this file (reloaded when it changes).

Command line (talks to the running Ripple, and starts it if needed):
    python study.py pomodoro start|pause|resume|skip|stop [--focus MIN --short MIN --long MIN --every N]
    python study.py ambient NAME|next|off|list [--speed X --brightness X]
    python study.py stop            # stop the timer and the ambient effect
    python study.py status
"""
import colorsys
import datetime
import json
import math
import os
import random
import sys
import time

import numpy as np

ROWS, COLS = 6, 22
HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "study.json")
COMMANDS = os.path.join(HERE, "study_cmd.json")     # the command line writes here, Ripple reads it
STATUS = os.path.join(HERE, "study_status.json")    # Ripple writes the current state here
STATE = os.path.join(HERE, "study_state.json")      # today's finished Pomodoros

# keyboard cells (row, column) on the BlackWidow V4 TKL grid
ROW_CELLS = {
    "number": [(1, c) for c in range(2, 12)],                       # 1 .. 0
    "f_row": [(0, c) for c in range(3, 15)],                        # F1 .. F12
    "spacebar": [(5, c) for c in (1, 2, 3, 7, 11, 13, 14)],         # Ctrl Win Alt Space Alt Menu Ctrl
}
F_KEYS = ROW_CELLS["f_row"]
MAIN_AREA = [(r, c) for r in range(1, 6) for c in range(1, 15)]      # letters, numbers, modifiers

DEFAULTS = {
    "pomodoro": {
        "focus_minutes": 25, "short_break_minutes": 5, "long_break_minutes": 15,
        "sessions_before_long_break": 4,
        "auto_start_next": True,                 # start the next phase by itself
        "progress_row": "number",                # "number", "f_row" or "spacebar"
        "brightness": 0.3,
        "colors": {"focus": "#ff9a3c", "break": "#22d3a6", "long_break": "#4a8cff", "counter": "#ffd27a"},
        "focus_mode": False,                     # dim keys outside the main typing area while focusing
        "focus_mode_dim": 0.25,
        "warning": True,                         # the last bar key breathes slowly near the end of a focus session
        "warning_seconds": 60,
        "background": "late_night",              # ambient preset under the timer when none is running ("none" = dark)
    },
    "ambient": {
        "default": "ocean",                      # what `ambient` / the hotkey start with
        "presets": {
            "breathing":  {"type": "breathing", "colors": ["#7aa0ff"], "speed": 1.0, "brightness": 0.3},
            "ocean":      {"type": "wave", "colors": ["#002a8c", "#00a8a8"], "speed": 1.0, "brightness": 0.3},
            "fireplace":  {"type": "flicker", "colors": ["#ff6a10", "#ff2800"], "speed": 1.0, "brightness": 0.3},
            "aurora":     {"type": "aurora", "colors": ["#10ff80", "#8a30ff", "#2a60ff"], "speed": 1.0, "brightness": 0.3},
            "sunset":     {"type": "gradient", "colors": ["#ff6a14", "#7a1ec8"], "speed": 1.0, "brightness": 0.3},
            "starfield":  {"type": "stars", "colors": ["#03030c", "#d0d8ff"], "speed": 1.0, "brightness": 0.35},
            "rain":       {"type": "rain", "colors": ["#000814", "#3c78ff"], "speed": 1.0, "brightness": 0.35},
            "lofi":       {"type": "wave", "colors": ["#9a3cff", "#ff5ab4"], "speed": 0.8, "brightness": 0.3},
            "library":    {"type": "static", "colors": ["#ffbe78"], "speed": 1.0, "brightness": 0.2},
            "late_night": {"type": "static", "colors": ["#002a70", "#007090"], "speed": 1.0, "brightness": 0.25},
        },
    },
    "auto_warm": {                               # evenings: warmer colors, lower brightness
        "enabled": False, "start": "21:00", "end": "07:00", "ramp_minutes": 30,
        "strength": 0.6, "dim": 0.4,
    },
    "typing_effects_while_studying": False,      # Ripple's typing waves are fast, so they're off by default
}
CUE_SECONDS = 4.5                                # gentle cue when a phase changes: 3 soft pulses, 1.5 s each
FPS_HINT = 30


def rgb(h):
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], float)


def is_color(v):
    return isinstance(v, str) and len(v) == 7 and v[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in v[1:])


# ---- config --------------------------------------------------------------------------------------
def merged(default, given):
    """`given` laid over `default`, keeping only values of the right kind."""
    if not isinstance(given, dict):
        return json.loads(json.dumps(default))
    out = {}
    for k, d in default.items():
        g = given.get(k)
        if isinstance(d, dict) and k != "presets":
            out[k] = merged(d, g)
        elif k == "presets":
            out[k] = {**d, **{n: p for n, p in (g or {}).items() if valid_preset(p)}} if isinstance(g, dict) else dict(d)
        elif isinstance(d, bool):
            out[k] = g if isinstance(g, bool) else d
        elif isinstance(d, (int, float)):
            out[k] = float(g) if isinstance(g, (int, float)) and not isinstance(g, bool) and g >= 0 else d
        elif isinstance(d, str) and k in ("focus", "break", "long_break", "counter"):
            out[k] = g if is_color(g) else d
        else:
            out[k] = g if isinstance(g, str) else d
    return out


def valid_preset(p):
    return (isinstance(p, dict) and p.get("type") in EFFECTS and isinstance(p.get("colors"), list)
            and p["colors"] and all(is_color(c) for c in p["colors"]))


def load_config(path=CONFIG):
    try:
        with open(path, encoding="utf-8") as f:
            given = json.load(f)
    except (OSError, ValueError):
        given = {}
    cfg = merged(DEFAULTS, given)
    if not os.path.exists(path):
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=2)
        except OSError:
            pass
    return cfg


# ---- ambient effects --------------------------------------------------------------------------------
# Each returns a (ROWS, COLS, 3) frame at full brightness; the preset's brightness scales it afterwards.
# Everything moves slowly: the fastest change anywhere is a sine of ~0.3 Hz.
X = np.arange(COLS, dtype=float)[None, :]
Y = np.arange(ROWS, dtype=float)[:, None]


def fx_breathing(st, t, dt, speed, cols):
    level = 0.15 + 0.85 * (0.5 - 0.5 * math.cos(2 * math.pi * t * speed / 7.0))     # one breath every 7 s
    return np.broadcast_to(cols[0] * level, (ROWS, COLS, 3)).copy()


def fx_wave(st, t, dt, speed, cols):
    v = 0.5 + 0.5 * np.sin(0.35 * X - 0.5 * speed * t + 0.7 * np.sin(0.5 * Y + 0.25 * speed * t))
    a, b = cols[0], cols[-1]
    return (a + (b - a) * v[..., None]) * (0.65 + 0.35 * v[..., None])


def fx_flicker(st, t, dt, speed, cols):
    if "phase" not in st:
        st["phase"] = np.random.default_rng(1).uniform(0, 2 * np.pi, (3, ROWS, COLS))
    p = st["phase"]
    n = (np.sin(0.7 * speed * t + p[0]) + np.sin(1.3 * speed * t + p[1]) + np.sin(2.1 * speed * t + p[2])) / 3
    glow = (0.75 + 0.25 * n) * (0.55 + 0.45 * Y / (ROWS - 1))                        # brighter at the bottom
    a, b = cols[0], cols[-1]
    return (a + (b - a) * (0.5 + 0.5 * n)[..., None]) * glow[..., None]


def fx_aurora(st, t, dt, speed, cols):
    fields = [np.sin(0.22 * X + 0.12 * speed * t + k * 2.1) + np.sin(0.9 * Y - 0.07 * speed * t + k * 1.3)
              for k in range(len(cols))]
    w = np.exp(1.6 * np.array(fields))
    w = w / w.sum(axis=0)
    out = sum(w[k][..., None] * cols[k] for k in range(len(cols)))
    return out * (0.7 + 0.3 * (0.5 + 0.5 * np.sin(0.3 * X - 0.1 * speed * t)))[..., None]


def fx_gradient(st, t, dt, speed, cols):
    f = np.clip((X - 1) / 16, 0, 1)[..., None]
    return np.broadcast_to(cols[0] + (cols[-1] - cols[0]) * f, (ROWS, COLS, 3)).copy()


def fx_static(st, t, dt, speed, cols):
    f = (Y / (ROWS - 1))[..., None]
    return np.broadcast_to(cols[0] + (cols[-1] - cols[0]) * f, (ROWS, COLS, 3)).copy()


def fx_stars(st, t, dt, speed, cols):
    stars = st.setdefault("stars", [])
    rng = st.setdefault("rng", random.Random(2))
    if len(stars) < 7 and rng.random() < dt * speed / 1.2:                # about one new star every 1.2 s
        stars.append((rng.randrange(1, ROWS), rng.randrange(1, 18), t, rng.uniform(4, 7) / speed))
    st["stars"] = stars = [s for s in stars if t - s[2] < s[3]]
    out = np.broadcast_to(cols[0], (ROWS, COLS, 3)).copy()
    for r, c, t0, life in stars:
        k = math.sin(math.pi * (t - t0) / life) ** 2 * 0.9                 # fades in and out over 4-7 s
        out[r, c] += (cols[-1] - out[r, c]) * k
    return out


def fx_rain(st, t, dt, speed, cols):
    drops = st.setdefault("drops", [])
    rng = st.setdefault("rng", random.Random(3))
    if rng.random() < dt * speed / 0.7:                                   # about one new drop every 0.7 s
        drops.append([rng.randrange(1, 18), -1.0, rng.uniform(0.5, 0.8)])
    for d in drops:
        d[1] += d[2] * speed * dt                                         # well under a row per second
    st["drops"] = drops = [d for d in drops if d[1] < ROWS + 1.5]
    out = np.broadcast_to(cols[0], (ROWS, COLS, 3)).copy()
    for c, y, _v in drops:
        for r in range(ROWS):
            d = abs(r - y)
            k = 0.5 * (0.5 + 0.5 * math.cos(math.pi * d / 1.6)) if d < 1.6 else 0.0   # a soft, wide drop
            out[r, c] += (cols[-1] - out[r, c]) * k
    return out


EFFECTS = {"breathing": fx_breathing, "wave": fx_wave, "flicker": fx_flicker, "aurora": fx_aurora,
           "gradient": fx_gradient, "static": fx_static, "stars": fx_stars, "rain": fx_rain}


# ---- evening warmth --------------------------------------------------------------------------------
def minutes(hhmm):
    h, m = (int(v) for v in hhmm.split(":"))
    return h * 60 + m


def warmth(cfg, now):
    """0..1: how far into 'evening' it is, ramping in after `start` and out after `end`."""
    w = cfg["auto_warm"]
    if not w["enabled"]:
        return 0.0
    try:
        start, end = minutes(w["start"]), minutes(w["end"])
    except (ValueError, AttributeError):
        return 0.0
    lt = time.localtime(now)
    m = lt.tm_hour * 60 + lt.tm_min + lt.tm_sec / 60
    ramp = max(1.0, w["ramp_minutes"])
    since_start, since_end = (m - start) % 1440, (m - end) % 1440
    if since_start <= (end - start) % 1440:                               # inside the evening window
        return min(1.0, since_start / ramp)
    return max(0.0, 1 - since_end / ramp)                                 # just after it ends: ramp back out


def warm(frame, w, cfg):
    if w <= 0:
        return frame
    a = cfg["auto_warm"]
    tint = frame * np.array([1.0, 0.72, 0.4])                             # less blue/green = warmer
    return (frame + (tint - frame) * w * a["strength"]) * (1 - a["dim"] * w)


# ---- Pomodoro --------------------------------------------------------------------------------------
class Pomodoro:
    def __init__(self):
        self.phase = None                        # None, "focus", "break", "long_break"
        self.started = 0.0
        self.paused_at = None
        self.paused_total = 0.0
        self.cycle = 0                           # focus sessions finished since the last long break
        self.done_today = 0
        self.day = datetime.date.today().isoformat()
        self.cue_at = -99.0                      # when the last phase change happened (for the gentle cue)
        self.override = {}                       # minutes set from the command line for this run

    def length(self, cfg):
        p = {**cfg["pomodoro"], **self.override}
        mins = {"focus": p["focus_minutes"], "break": p["short_break_minutes"],
                "long_break": p["long_break_minutes"]}[self.phase]
        return max(1.0, mins * 60)

    def elapsed(self, now):
        end = self.paused_at if self.paused_at is not None else now
        return max(0.0, end - self.started - self.paused_total)

    def begin(self, phase, now):
        self.phase, self.started, self.paused_at, self.paused_total, self.cue_at = phase, now, None, 0.0, now

    def start(self, now):
        if self.phase is None:
            self.begin("focus", now)
        elif self.paused_at is not None:
            self.resume(now)

    def pause(self, now):
        if self.phase and self.paused_at is None:
            self.paused_at = now

    def resume(self, now):
        if self.paused_at is not None:
            self.paused_total += now - self.paused_at
            self.paused_at = None

    def toggle(self, now):
        if self.phase is None or self.paused_at is not None:
            self.start(now)
        else:
            self.pause(now)

    def stop(self):
        self.phase, self.paused_at = None, None

    def advance(self, now, cfg, finished=True):
        """Move to the next phase. A focus session only counts when it ran to the end (not skipped)."""
        if self.phase == "focus":
            if finished:
                self.done_today += 1
            self.cycle += 1
            every = int({**cfg["pomodoro"], **self.override}["sessions_before_long_break"]) or 4
            nxt = "long_break" if self.cycle % every == 0 else "break"
        else:
            nxt = "focus"
            if self.phase == "long_break":
                self.cycle = 0
        self.begin(nxt, now)
        if not cfg["pomodoro"]["auto_start_next"]:
            self.paused_at = now                 # wait at the start of the next phase for `start`

    def tick(self, now, cfg):
        today = datetime.date.fromtimestamp(now).isoformat()
        if today != self.day:
            self.day, self.done_today = today, 0
        if self.phase and self.paused_at is None and self.elapsed(now) >= self.length(cfg):
            self.advance(now, cfg)
            return True
        return False

    def remaining(self, now, cfg):
        return max(0.0, self.length(cfg) - self.elapsed(now)) if self.phase else 0.0

    def draw(self, frame, now, cfg):
        """The bar, the session counter, focus-mode dimming and the gentle cue, on top of `frame`."""
        p = cfg["pomodoro"]
        bright = p["brightness"]
        colors = p["colors"]
        row = p["progress_row"] if p["progress_row"] in ROW_CELLS else "number"
        bar = ROW_CELLS[row]
        counter = ROW_CELLS["number"] if row == "f_row" else F_KEYS     # the F-row can't be both
        phase_col = rgb(colors[self.phase]) * bright
        n = len(bar)
        frac = self.elapsed(now) / self.length(cfg)
        if p["focus_mode"] and self.phase == "focus":
            keep = set(bar) | set(counter[:self.done_today])
            mask = np.full((ROWS, COLS), p["focus_mode_dim"])
            for cell in MAIN_AREA:
                mask[cell] = 1.0
            for cell in keep:
                mask[cell] = 1.0
            frame = frame * mask[..., None]
        for cell in bar:                                                  # the bar row shows only the timer
            frame[cell] = 0
        if self.phase == "focus":
            left = (1 - frac) * n                                         # keys turn off one by one
            for i, cell in enumerate(bar):
                k = float(np.clip(left - i, 0, 1))
                if p["warning"] and self.remaining(now, cfg) <= p["warning_seconds"] and i == math.ceil(left) - 1:
                    k *= 0.35 + 0.65 * (0.5 + 0.5 * math.cos(2 * math.pi * now / 4.0))   # slow 4 s breath
                frame[cell] = phase_col * k
        else:
            filled = frac * n                                             # the bar refills during a break
            for i, cell in enumerate(bar):
                frame[cell] = phase_col * float(np.clip(filled - i, 0, 1))
        if self.paused_at is not None:
            for cell in bar:
                frame[cell] = frame[cell] * 0.5                           # paused: steady and dimmer
        count_col = rgb(colors["counter"]) * bright * 0.6
        for cell in counter[:self.done_today]:
            frame[cell] = count_col
        age = now - self.cue_at
        if 0 <= age < CUE_SECONDS:                                        # gentle cue: 3 soft swells, no flashing
            k = 0.35 * math.sin(math.pi * age / 1.5) ** 2
            frame = frame + (phase_col - frame) * k
        return frame


# ---- the controller Ripple talks to -------------------------------------------------------------------
class Study:
    def __init__(self, folder=HERE):
        self.paths = {k: os.path.join(folder, os.path.basename(v)) for k, v in
                      (("config", CONFIG), ("commands", COMMANDS), ("status", STATUS), ("state", STATE))}
        self.cfg = load_config(self.paths["config"])
        self.cfg_mtime = self._mtime("config")
        self.cmd_mtime = self._mtime("commands")
        self.last_cmd = None
        self.ambient = None                      # preset name, or None
        self.ambient_over = {}                   # speed / brightness set from the command line
        self.fx_state = {}
        self.timer = Pomodoro()
        self.on_key = False                      # a key set to Study is the active one
        self.key_preset = ""                     # that key's background ("" = the default)
        self.key_paused = False                  # the timer was paused because you switched away from it
        self.status_t = 0.0
        self.last_t = None
        self._load_state()

    def _mtime(self, key):
        try:
            return os.path.getmtime(self.paths[key])
        except OSError:
            return None

    def _load_state(self):
        try:
            with open(self.paths["state"], encoding="utf-8") as f:
                st = json.load(f)
            if st.get("day") == self.timer.day:
                self.timer.done_today = int(st.get("done_today", 0))
        except (OSError, ValueError, TypeError):
            pass

    def _save_state(self):
        try:
            with open(self.paths["state"], "w", encoding="utf-8") as f:
                json.dump({"day": self.timer.day, "done_today": self.timer.done_today}, f)
        except OSError:
            pass

    def active(self):
        return (self.ambient is not None or self.on_key
                or (self.timer.phase is not None and not self.key_paused))

    def study_key(self, on, preset="", start_timer=False, now=None):
        """Ripple calls this every frame: is the active key a Study key? Switching to one shows its background
        (and starts the timer if it's set to); switching away pauses the timer, and switching back resumes it."""
        now = time.time() if now is None else now
        self.key_preset = preset if on else ""
        if on == self.on_key:
            return
        self.on_key = on
        t = self.timer
        if on:
            if self.key_paused:
                self.key_paused = False
                t.resume(now)
            elif start_timer and t.phase is None:
                t.start(now)
        elif t.phase is not None and t.paused_at is None:
            t.pause(now)
            self.key_paused = True

    def keep_typing_effects(self):
        return self.cfg["typing_effects_while_studying"]

    def poll(self, now):
        """Pick up config edits and commands from the command line; advance the timer."""
        m = self._mtime("config")
        if m != self.cfg_mtime:
            self.cfg_mtime, self.cfg = m, load_config(self.paths["config"])
        m = self._mtime("commands")
        if m is not None and m != self.cmd_mtime:
            self.cmd_mtime = m
            try:
                with open(self.paths["commands"], encoding="utf-8") as f:
                    c = json.load(f)
                if c.get("id") != self.last_cmd:
                    self.last_cmd = c.get("id")
                    self.command(c.get("cmd", ""), c.get("args", {}), now)
            except (OSError, ValueError, AttributeError):
                pass
        before = self.timer.done_today
        self.timer.tick(now, self.cfg)
        if self.timer.done_today != before:
            self._save_state()
        if now - self.status_t >= 1.0:
            self.status_t = now
            self._write_status(now)

    def command(self, cmd, args=None, now=None):
        """'pomodoro start|pause|resume|toggle|skip|stop', 'ambient NAME|next|off', 'stop'."""
        now = time.time() if now is None else now
        args = args or {}
        words = cmd.split()
        presets = self.cfg["ambient"]["presets"]
        if words[:1] == ["pomodoro"] and len(words) > 1:
            what = words[1]
            if what == "start":
                self.timer.override = {k: float(v) for k, v in args.items()
                                       if k in ("focus_minutes", "short_break_minutes", "long_break_minutes",
                                                "sessions_before_long_break") and isinstance(v, (int, float))}
                if self.timer.phase is not None and self.timer.paused_at is None:
                    return
                self.timer.start(now)
            elif what in ("pause", "resume", "toggle"):
                getattr(self.timer, what)(now)
                self.key_paused = False                         # you took control of the timer
            elif what == "skip" and self.timer.phase:
                self.timer.advance(now, self.cfg, finished=False)
            elif what == "stop":
                self.timer.stop()
                self.key_paused = False
        elif words[:1] == ["ambient"] and len(words) > 1:
            what = words[1]
            if what == "off":
                self.ambient = None
            elif what == "next":
                names = list(presets)
                self.ambient = names[(names.index(self.ambient) + 1) % len(names)] if self.ambient in names \
                    else self.cfg["ambient"]["default"]
                self.ambient_over = {}
            elif what in presets:
                self.ambient = what
                self.ambient_over = {k: float(v) for k, v in args.items()
                                     if k in ("speed", "brightness") and isinstance(v, (int, float))}
            self.fx_state = {}
        elif words[:1] == ["stop"]:
            self.timer.stop()
            self.ambient = None
            self.key_paused = False
        self._write_status(now)

    def frame(self, now, base=None):
        """The keyboard frame while studying. `base` is Ripple's normal lighting (used under the timer when
        no ambient effect is chosen and the Pomodoro background is 'none')."""
        dt = 0.0 if self.last_t is None else min(0.2, now - self.last_t)
        self.last_t = now
        presets = self.cfg["ambient"]["presets"]
        key_bg = (self.key_preset if self.key_preset in presets else self.cfg["ambient"]["default"]) if self.on_key else None
        name = self.ambient or key_bg or (self.cfg["pomodoro"]["background"] if self.timer.phase else None)
        if name in presets:
            p = {**presets[name], **(self.ambient_over if name == self.ambient else {})}
            cols = [rgb(c) for c in p["colors"]]
            img = EFFECTS[p["type"]](self.fx_state.setdefault(name, {}), now, dt, max(0.05, p["speed"]), cols)
            img = img * p["brightness"]
        elif base is not None:
            img = np.array(base, float)
        else:
            img = np.zeros((ROWS, COLS, 3))
        if self.timer.phase:
            img = self.timer.draw(img, now, self.cfg)
        return np.clip(warm(img, warmth(self.cfg, now), self.cfg), 0, 255)

    def status(self, now=None):
        now = time.time() if now is None else now
        t = self.timer
        return {"ambient": self.ambient, "phase": t.phase, "paused": t.paused_at is not None,
                "remaining_s": round(t.remaining(now, self.cfg)), "done_today": t.done_today,
                "cycle": t.cycle}

    def status_text(self, now=None):
        st = self.status(now)
        parts = []
        if st["phase"]:
            m, s = divmod(st["remaining_s"], 60)
            name = {"focus": "Focus", "break": "Break", "long_break": "Long break"}[st["phase"]]
            parts.append(f"{name} {m}:{s:02d}" + (" (paused)" if st["paused"] else "") + f", {st['done_today']} today")
        if st["ambient"]:
            parts.append(f"ambient: {st['ambient']}")
        return "Studying: " + " | ".join(parts) if parts else ""

    def _write_status(self, now):
        try:
            with open(self.paths["status"], "w", encoding="utf-8") as f:
                json.dump({**self.status(now), "time": now}, f)
        except OSError:
            pass


# ---- command line ------------------------------------------------------------------------------------
def ripple_running():
    if os.name != "nt":
        return False
    import ctypes
    k = ctypes.WinDLL("kernel32")
    k.OpenMutexW.restype = ctypes.c_void_p
    h = k.OpenMutexW(0x00100000, False, "RazerRippleSingleInstance")     # SYNCHRONIZE
    if h:
        k.CloseHandle(ctypes.c_void_p(h))
        return True
    return False


def send(cmd, args):
    if not ripple_running():
        exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        import subprocess
        subprocess.Popen([exe if os.path.exists(exe) else sys.executable,
                          os.path.join(HERE, "ripple.pyw"), "--minimized"], cwd=HERE)
        for _ in range(50):                      # wait up to 5 s for it to start
            time.sleep(0.1)
            if ripple_running():
                break
        time.sleep(0.5)
    tmp = COMMANDS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"cmd": cmd, "args": args, "id": time.time()}, f)
    os.replace(tmp, COMMANDS)


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    flags = {"--focus": "focus_minutes", "--short": "short_break_minutes", "--long": "long_break_minutes",
             "--every": "sessions_before_long_break", "--speed": "speed", "--brightness": "brightness"}
    words, args, i = [], {}, 0
    while i < len(argv):
        if argv[i] in flags and i + 1 < len(argv):
            try:
                args[flags[argv[i]]] = float(argv[i + 1])
            except ValueError:
                print(f"{argv[i]} needs a number")
                return 2
            i += 2
        else:
            words.append(argv[i].lower())
            i += 1
    cfg = load_config()
    if words == ["ambient", "list"]:
        print("Presets:", ", ".join(cfg["ambient"]["presets"]))
        return 0
    if words == ["status"]:
        try:
            with open(STATUS, encoding="utf-8") as f:
                print(json.dumps(json.load(f), indent=2))
        except (OSError, ValueError):
            print("No status yet (is Ripple running?)")
        return 0
    if words[:1] == ["ambient"] and len(words) == 1:
        words.append(cfg["ambient"]["default"])
    ok = (words[:1] == ["pomodoro"] and len(words) == 2 and words[1] in
          ("start", "pause", "resume", "toggle", "skip", "stop")) or words == ["stop"] or \
         (words[:1] == ["ambient"] and len(words) == 2 and (words[1] in ("next", "off") or words[1] in cfg["ambient"]["presets"]))
    if not ok:
        print(f"Unknown command: {' '.join(words)}\n")
        print(__doc__)
        return 2
    send(" ".join(words), args)
    print("Sent:", " ".join(words), args or "")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
