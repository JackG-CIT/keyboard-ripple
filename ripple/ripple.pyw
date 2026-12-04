"""Razer Ripple - key-press waves that start bright and die out with distance.

Uses Razer's local Chroma SDK (http://localhost:54235). Key state is polled only
to know WHERE a wave starts; keys are never stored, logged or sent anywhere.
Music modes listen to system audio in memory only; nothing is recorded.
Closing the window hides it in the tray. Quit from the tray menu to stop; choosing
"Chroma Studio" there releases the lights to your native Razer profile.
"""
import collections
import colorsys
import copy
import ctypes
import http.client
import json
import math
import os
import queue
import random
import re
import sys
import threading
import time

import numpy as np

import eq
import screenshot
import study

HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS = os.path.join(HERE, "settings.json")
ROWS, COLS = 6, 22
FPS = 30
MAX_WAVES = 12
GLOW_OUT = 0.25                # seconds a key takes to fade when newer keys push it out
ANNOUNCE_REACH = 16.0          # color-change ripples travel the whole keyboard
MOUSE_WAVE_GAP = 0.25          # seconds; stops click macros flooding the keyboard
MOUSE_ORIGIN = (3.0, 19.0)     # just right of the keyboard
Y_SCALE = 1.15

DEFAULTS = {"color": "#00ffff", "bg": "#00003c", "random": False,
            "speed": 22.0, "reach": 4.0, "width": 1.2, "flash": 0.35, "glow_keys": 8,
            "master": 100, "waves": True, "wave_boost": 60.0, "mouse_waves": True, "effect": "ripple", "eq_sens": 1.0, "eq_drops": True, "eq_style": "v2", "eq_white": 100.0, "eq_solid": 0.0, "eq_hold": 0.0, "eq_auto": True, "eq_melody": False, "eq_steady": 0.0, "eq_pulse": 60.0, "eq_bars": 30.0, "eq_bar_own": False, "eq_bar_color": "#3060ff", "study_preset": "", "study_timer": False, "presets": {}, "slots": {}, "keys": {}, "layout": 2, "active": "F1",
            "bg_level": 35.0, "strength": 2.0,
            "mode": "ripple", "m_bright": 100.0, "m_sens": 1.0, "m_idle": 5.0, "m_fade": 0.6, "m_boost": 2.5, "lead_count": 2, "lead_fade": 0.25,
            "audio_colors": ["#0040ff", "#00e0ff", "#9b30ff"],
            "piano_low": "#2040ff", "piano_high": "#ff40c0"}
MAIN_MODES = [("ripple", "Ripple"), ("native", "Chroma Studio (release lights)")]
ARCHIVED_MODES = [("frow", "F-row piano + ripple"), ("audio", "Audio reactive"), ("piano", "Glowing piano")]
MODES = MAIN_MODES + ARCHIVED_MODES
MUSIC_MODES = ("frow", "audio", "piano")
MUSIC_FPS = 60
PRESETS = [("Cyan", "#00ffff"), ("Blue", "#0078ff"), ("Purple", "#9b30ff"),
           ("Pink", "#ff3ca0"), ("Red", "#ff2020"), ("Orange", "#ff8000"),
           ("Yellow", "#ffe000"), ("Green", "#00ff50"), ("White", "#ffffff")]

BACKGROUNDS = {"#00ffff": "#00282e", "#0078ff": "#000c3c", "#9b30ff": "#1c0038",
               "#ff3ca0": "#320018", "#ff2020": "#340000", "#ff8000": "#321000",
               "#ffe000": "#2c2000", "#00ff50": "#002a0a", "#ffffff": "#141418"}
# Color schemes: a wave/bar color with a background picked to go with it. One click sets both.
# Backgrounds are scaled by "Background brightness", so they're about as bright as BACKGROUNDS.
SCHEMES = [("Deep sea", "#0060ff", "#00143c"), ("Treasure", "#ff8c00", "#2a1000"),
           ("Cursed", "#00ff9c", "#002a1a"), ("Blood moon", "#ff0020", "#320004"),
           ("Synthwave", "#ff00c8", "#1a0040"), ("Ice", "#00d0ff", "#002434"),
           ("Christmas", "#ff1020", "#003812")]        # red bars on pine green; white flashes = snow


def matching_bg(color):
    return BACKGROUNDS.get(color) or "#%02x%02x%02x" % tuple(int(v * 0.16) for v in rgb(color))


def build_keymap():
    """Windows virtual-key code -> (row, col) in Razer's keyboard grid."""
    m = {}

    def run(text, row, col):
        for i, ch in enumerate(text):
            m[ord(ch)] = (row, col + i)

    m[0x1B] = (0, 1)
    for i in range(12):
        m[0x70 + i] = (0, 3 + i)
    for i in range(7):
        m[0x7C + i] = (0, 3 + i)      # remapped F1-F7
    for i in range(3):
        m[0x83 + i] = (0, 10 + i)     # remapped F8-F10
    m[0x86] = (1, 17)                 # remapped PgUp
    m[0x87] = (0, 5)                  # remapped F3 (F24)
    m.update({0x2C: (0, 15), 0x91: (0, 16), 0x13: (0, 17)})
    m[0xC0] = (1, 1)
    run("1234567890", 1, 2)
    m.update({0xBD: (1, 12), 0xBB: (1, 13), 0x08: (1, 14),
              0x2D: (1, 15), 0x24: (1, 16), 0x21: (1, 17)})
    m[0x09] = (2, 1)
    run("QWERTYUIOP", 2, 2)
    m.update({0xDB: (2, 12), 0xDD: (2, 13), 0xDC: (2, 14),
              0x2E: (2, 15), 0x23: (2, 16), 0x22: (2, 17)})
    m[0x14] = (3, 1)
    run("ASDFGHJKL", 3, 2)
    m.update({0xBA: (3, 11), 0xDE: (3, 12), 0x0D: (3, 14)})
    m[0xA0] = (4, 1)
    run("ZXCVBNM", 4, 3)
    m.update({0xBC: (4, 10), 0xBE: (4, 11), 0xBF: (4, 12), 0xA1: (4, 14), 0x26: (4, 16)})
    m.update({0xA2: (5, 1), 0x5B: (5, 2), 0xA4: (5, 3), 0x20: (5, 7), 0xA5: (5, 11),
              0x5D: (5, 13), 0xA3: (5, 14), 0x25: (5, 15), 0x28: (5, 16), 0x27: (5, 17)})
    return m


KEYMAP = build_keymap()
# Synapse sends F13-F22 for the physical F1-F10 keys (Fn + F1-F10 stay normal).
# Each slot has its own color, background and wave options. F7 twice also opens the window.
SLOT_VKS = {0x7C: "F1", 0x7D: "F2", 0x7E: "F3", 0x7F: "F4", 0x80: "F5", 0x81: "F6",
            0x82: "F7", 0x83: "F8", 0x84: "F9", 0x85: "F10"}
SLOT_KEYS = ("color", "bg", "random", "waves", "mouse_waves", "speed", "reach", "width", "flash", "glow_keys",
             "bg_level", "strength", "wave_boost", "effect", "eq_sens", "eq_drops", "eq_style", "eq_white", "eq_solid", "eq_hold", "eq_auto", "eq_melody", "eq_steady", "eq_pulse", "eq_bars", "eq_bar_own", "eq_bar_color", "study_preset", "study_timer")
EFFECTS = [("ripple", "Ripple (typing waves)"), ("equalizer", "Equalizer + drops (music)"),
           ("study", "Study (calm background, optional Pomodoro)")]
LOOK_KEYS = ("bg_level", "strength", "wave_boost")       # shared by all keys before they became per key
COLOR_KEYS = ("color", "bg", "eq_bar_color")
# Red, orange, yellow, green, blue, indigo, violet, then random and two custom slots.
SLOT_COLORS = {"F1": "#f5010a", "F2": "#ff8000", "F3": "#ffe000", "F4": "#00ff50", "F5": "#0078ff",
               "F6": "#0d00ff", "F7": "#8a09ff", "F8": "#ffffff", "F9": "#ff0000", "F10": "#ff3ca0"}
RANDOM_SLOT = "F8"
# First layout -> rainbow order: where each key's settings moved (F5 is new).
MOVED = {"F1": "F9", "F2": "F6", "F3": "F7", "F4": "F1", "F5": "F4", "F6": "F8", "F8": "F2", "F9": "F10", "F10": "F3"}
OLD_COLORS = {"F1": "#00ffff", "F2": "#0078ff", "F3": "#9b30ff", "F4": "#ff2020", "F5": "#00ff50",
              "F6": "#ffffff", "F8": "#ff8000", "F9": "#ff3ca0", "F10": "#ffe000"}
RANGES = {"speed": (5, 60), "reach": (1, 12), "width": (0.5, 4), "flash": (0.1, 6), "glow_keys": (0, 15),
          "bg_level": (0, 100), "strength": (1, 4), "wave_boost": (0, 100), "eq_sens": (0.3, 3),
          "eq_white": (0, 100), "eq_solid": (0, 100), "eq_hold": (0, 100), "eq_steady": (0, 100), "eq_pulse": (0, 100), "eq_bars": (0, 100)}
SLOT_CELLS = {name: (0, 3 + i) for i, name in enumerate(SLOT_COLORS)}   # where a slot's key sits: F1..F10
SHOT_CELL = (1, 17)            # PgUp
WINDOW_SLOT = "F7"             # pressing this slot's key twice also opens the window
DOUBLE_PRESS = 0.35
MOD_VKS = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12}
# Study lighting (study.py): Pomodoro timer and ambient backgrounds
STUDY_ACTIONS = {"study_pomodoro": "pomodoro toggle", "study_skip": "pomodoro skip",
                 "study_ambient": "ambient next", "study_stop": "stop"}
ACTIONS = list(SLOT_COLORS) + ["window", "screen", "mark", *STUDY_ACTIONS]
ACTION_NAMES = {"window": "Open this window", "screen": "Copy the screen to the clipboard",
                "mark": "Mark: the music lights looked wrong here (saves the last 10 s)",
                "study_pomodoro": "Pomodoro: start / pause / resume", "study_skip": "Pomodoro: skip to the next phase",
                "study_ambient": "Study background: next preset", "study_stop": "Stop the timer and the study background"}
MARKS = os.path.join(HERE, "marks")
MARK_SECONDS = 10.0


def bind(vk, *mods):
    return {"vk": vk, "mods": list(mods)}


# Synapse remaps the physical F1-F10 to F13-F22 so the normal F-keys keep working (Fn + F-key).
# F3 sends F24 because some laptops (Acer) treat F15 as their mic key; F15 still works.
DEFAULT_KEYS = {**{name: [bind(0x7C + i)] for i, name in enumerate(list(SLOT_COLORS)[:6])},
                "F3": [bind(0x87), bind(0x7E)],
                "F7": [bind(0x82)], "F8": [bind(0x83)], "F9": [bind(0x84)], "F10": [bind(0x85)],
                "window": [], "screen": [bind(0x86)], "mark": [bind(0x4D, "alt", "ctrl")],
                "study_pomodoro": [bind(0x50, "alt", "ctrl")], "study_skip": [bind(0x4E, "alt", "ctrl")],
                "study_ambient": [bind(0x42, "alt", "ctrl")], "study_stop": [bind(0x58, "alt", "ctrl")]}


def clean_keys(keys):
    out = copy.deepcopy(DEFAULT_KEYS)
    if not isinstance(keys, dict):
        return out
    for action in ACTIONS:
        got = keys.get(action)
        if not isinstance(got, list):
            continue
        good = []
        for b in got:
            if (isinstance(b, dict) and isinstance(b.get("vk"), int) and 0 < b["vk"] < 255
                    and isinstance(b.get("mods"), list) and all(m in MOD_VKS for m in b["mods"])):
                good.append(bind(b["vk"], *sorted(set(b["mods"]))))
        out[action] = good
    return out


_NAV = {0x21: "Page Up", 0x22: "Page Down", 0x23: "End", 0x24: "Home", 0x25: "Left", 0x26: "Up", 0x27: "Right",
        0x28: "Down", 0x2D: "Insert", 0x2E: "Delete", 0x13: "Pause", 0x91: "Scroll Lock", 0x2C: "Print Screen",
        0x6F: "Num /", 0x90: "Num Lock", 0xAD: "Mute", 0xAE: "Volume Down", 0xAF: "Volume Up",
        0xB0: "Next Track", 0xB1: "Prev Track", 0xB3: "Play/Pause", 0x5B: "Win", 0x5D: "Menu"}


def key_name(b):
    vk = b["vk"]
    if 0x70 <= vk <= 0x87:
        name = f"F{vk - 0x6F}"
    elif vk in _NAV:
        name = _NAV[vk]
    else:
        u = ctypes.windll.user32
        scan = u.MapVirtualKeyW(vk, 0)
        buf = ctypes.create_unicode_buffer(32)
        name = buf.value if scan and u.GetKeyNameTextW(scan << 16, buf, 32) else f"key {vk}"
    order = [m for m in ("ctrl", "shift", "alt") if m in b["mods"]]
    return "+".join([m.capitalize() for m in order] + [name])
MOUSE_VKS = (0x01, 0x02, 0x04, 0x05, 0x06)
_RR, _CC = np.mgrid[0:ROWS, 0:COLS].astype(float)


def rgb(hexcolor):
    return np.array([int(hexcolor[i:i + 2], 16) for i in (1, 3, 5)], float)


def wave_strength(origin, age, speed, reach, width):
    """Strength (0..1) at each key. The travelling ring loses strength with distance."""
    d = np.hypot((_RR - origin[0]) * Y_SCALE, _CC - origin[1])
    front = speed * age
    return np.exp(-((d - front) / width) ** 2) * math.exp(-front / reach)


def wave_done(age, s, reach):
    front = s["speed"] * age
    return math.exp(-front / reach) < 0.005 or front > COLS + 6


class Glow:
    """Keys that stay lit after a press. Separate from the waves, so it can't affect them."""

    def __init__(self):
        self.keys = {}                        # cell -> [pressed, color, pushed out at]; newest last

    def add(self, now, cell, color):
        self.keys.pop(cell, None)             # pressing again makes it the newest
        self.keys[cell] = [now, color, None]

    def layer(self, now, s):
        """[(cell, color, strength)], after dropping finished keys and enforcing the limit."""
        for cell, (start, _c, out) in list(self.keys.items()):
            if now - start >= s["flash"] or (out is not None and now - out >= GLOW_OUT):
                del self.keys[cell]
        staying = [e for e in self.keys.values() if e[2] is None]
        for e in staying[:max(0, len(staying) - int(s["glow_keys"]))]:
            e[2] = now                        # over the limit: the oldest fade out quickly
        result = []
        for cell, (start, color, out) in self.keys.items():
            k = 1 - (1 - min(1.0, 1 - (now - start) / s["flash"])) ** s["strength"]
            if out is not None:
                k *= 1 - (now - out) / GLOW_OUT
            result.append((cell, color, k))
        return result


def to_grid(arr):
    a = np.clip(arr, 0, 255).astype(int)
    return (a[..., 0] | (a[..., 1] << 8) | (a[..., 2] << 16)).tolist()   # 0xBBGGRR


def shown_bg(s):
    return rgb(s["bg"]) * s["bg_level"] / 100


def render(waves, now, s, glow=(), base=None):
    bg = (np.broadcast_to(shown_bg(s), (ROWS, COLS, 3)) if base is None else base).copy()
    for cell, color, k in glow:               # under the waves: they pass over lit keys
        bg[cell] += (color - bg[cell]) * k
    frame = bg.copy()
    strongest = np.zeros((ROWS, COLS))
    for start, origin, color, reach in waves:
        k = wave_strength(origin, now - start, s["speed"], reach, s["width"])
        # Boost: the crest leans to white, which dark colors like blue need to be noticeable.
        white = np.clip((k - 0.15) / 0.6, 0, 1)[..., None] * 0.8 * s["wave_boost"] / 100
        crest = color + (255 - color) * white
        k = 1 - (1 - k) ** s["strength"]      # boosts the middle, still fades to 0
        win = k > strongest          # strongest wave wins: waves don't pile up
        frame[win] = (bg + (crest - bg) * k[..., None])[win]
        strongest = np.maximum(strongest, k)
    return frame


def piano_cells():
    """The 60 keys of the four main rows, ordered by real left-to-right position."""
    offset = {1: 0.0, 2: 0.5, 3: 0.75, 4: 0.25}
    cells = {c for c in KEYMAP.values() if c[0] in offset}
    return sorted(cells, key=lambda c: (c[1] + offset[c[0]], -c[0]))


PIANO_CELLS = piano_cells()
FROW_CELLS = [(0, 3 + i) for i in range(12)]          # F1..F12 = C..B
_PIANO_IDX = tuple(np.array(PIANO_CELLS).T)
_FROW_IDX = tuple(np.array(FROW_CELLS).T)


SCALE_CELLS = [KEYMAP[ord(ch)] for ch in "1234567890"]   # brightness scale, 10% per key
_SCALE_IDX = tuple(np.array(SCALE_CELLS).T)
SCALE_HOLD, SCALE_FADE = 2.0, 0.4
MASTER_STEP = 5                # percent per roller notch


def paint_scale(frame, level, age):
    """Overall brightness on the number keys: 1 = 10% ... 0 = 100%, a half step is dimmer."""
    k = 1 - max(0.0, age - SCALE_HOLD) / SCALE_FADE
    if k <= 0:
        return
    fill = np.clip(level / 10 - np.arange(10), 0, 1)
    fill = np.where((fill > 0) & (fill < 1), 0.35 * fill / 0.5, fill)
    target = fill[:, None] * 255.0                       # white = lit, black = not
    frame[_SCALE_IDX] += (target - frame[_SCALE_IDX]) * k


def blend(c1, c2, t):
    t = np.asarray(t, float)[..., None]
    return rgb(c1) + (rgb(c2) - rgb(c1)) * t


def lift(k, s):
    """Brighten without clipping: 0 stays 0 and 1 stays 1."""
    return 1 - (1 - np.clip(k, 0, 1)) ** s["m_boost"]


def light(color, k, s):
    """Color at strength k; the strongest peaks lean towards white for extra brightness."""
    k = np.asarray(k, float)[..., None]
    white = np.clip((k - 0.6) / 0.4, 0, 1) * 0.12 * (s["m_boost"] - 1)
    idle = s["m_idle"] / 100
    return (color + (255 - color) * np.clip(white, 0, 0.45)) * (idle + (1 - idle) * k) * s["m_bright"] / 100


class Music:
    """Owns audio capture + analysis; exists only while a music mode is on."""

    def __init__(self):
        import audio
        self.audio = audio
        self.cap = audio.LoopbackCapture()
        self.cap.start()
        self.an = None
        self.level = self.bass = self.drift = 0.0
        self.env = np.zeros(audio.N_NOTES)
        self.lead_env = np.zeros(12)

    def step(self, dt, s):
        rate = self.cap.rate
        if rate is None:
            return
        if self.an is None or self.an.rate != rate:
            self.an = self.audio.Analyzer(rate)
        x = self.cap.latest(self.an.size)
        silent = self.an.update(x, dt, s["m_sens"])
        self.level, self.bass = self.an.level, self.an.bass
        self.drift += dt * 0.06
        if s["mode"] != "audio":
            notes = self.an.detect(x, dt, s["m_sens"], silent)
            if s["mode"] == "frow":
                on = self.an.lead(dt, int(s["lead_count"]))
                self.lead_env = np.maximum(
                    self.lead_env * math.exp(-dt * 2.5 / max(0.05, s["lead_fade"])), on)
            self.env = np.maximum(self.env * math.exp(-dt * 2.5 / max(0.05, s["m_fade"])), notes)

    def stop(self):
        self.cap.stop_flag.set()
        self.cap.join(2)

    def audio_frame(self, s):
        c = [rgb(v) for v in s["audio_colors"]]
        pos = (_CC / 18 * 1.2 + _RR * 0.05 + self.drift) % 1.0 * 3
        i = pos.astype(int) % 3
        f = (pos - np.floor(pos))[..., None]
        f = f * f * (3 - 2 * f)
        lut = np.array(c)
        base = lut[i] * (1 - f) + lut[(i + 1) % 3] * f
        glow = lift(self.level ** 1.4, s)
        centre = np.exp(-((_CC - 8) / 6) ** 2 - ((_RR - 3) / 4) ** 2)
        k = np.clip(glow * (0.75 + 0.25 * self.bass * centre), 0, 1)
        return light(base, k, s)

    def paint_notes(self, frame, idx, env, s, lifted=True):
        base = blend(s["piano_low"], s["piano_high"], np.linspace(0, 1, len(env)))
        k = np.clip(env, 0, 1) ** 1.5
        frame[idx] = light(base, lift(k, s) if lifted else k, s)

    def frame(self, s, ripple):
        if s["mode"] == "audio":
            return self.audio_frame(s)
        if s["mode"] == "frow":
            self.paint_notes(ripple, _FROW_IDX, self.lead_env, s, False)
            return ripple
        frame = np.zeros((ROWS, COLS, 3)) + rgb(s["piano_low"]) * s["m_idle"] / 100 * s["m_bright"] / 100
        self.paint_notes(frame, _PIANO_IDX, self.env, s)
        return frame

    def mouse(self, s):
        if s["mode"] == "audio":
            c, k = rgb(s["audio_colors"][1]), self.level ** 1.4
        else:
            c, k = blend(s["piano_low"], s["piano_high"], 0.3), self.bass * 0.8
        return light(c, lift(k, s), s)


class Chroma:
    def __init__(self):
        self.conn = None
        self.path = None
        self.last_result = None

    def _call(self, method, host, port, path, body=None):
        if self.conn is None or (self.conn.host, self.conn.port) != (host, port):
            self.close_conn()
            self.conn = http.client.HTTPConnection(host, port, timeout=3)
        data = json.dumps(body) if body is not None else None
        self.conn.request(method, path, data, {"Content-Type": "application/json"})
        raw = self.conn.getresponse().read()
        return json.loads(raw) if raw else {}

    def close_conn(self):
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def start(self):
        info = {"title": "Razer Ripple", "description": "Key waves that fade with distance",
                "author": {"name": "Local app", "contact": "none"},
                "device_supported": ["keyboard", "mouse"], "category": "application"}
        r = self._call("POST", "localhost", 54235, "/razer/chromasdk", info)
        if "uri" not in r:
            raise RuntimeError(f"Chroma SDK refused the session: {r}")
        rest = r["uri"].split("://", 1)[1]
        hostport, _, path = rest.partition("/")
        host, _, port = hostport.partition(":")
        self.host, self.port, self.path = host, int(port), "/" + path

    def put(self, what, body=None):
        self.last_result = self._call("PUT", self.host, self.port, self.path + what, body)
        return self.last_result

    def stop(self):
        try:
            if self.path:
                self._call("DELETE", self.host, self.port, self.path)
        except (OSError, ValueError, http.client.HTTPException):
            pass
        self.path = None
        self.close_conn()


class Engine(threading.Thread):
    def __init__(self, settings):
        super().__init__(daemon=True)
        self.s = settings
        self.stop_flag = threading.Event()
        self.status = "Starting..."
        self.frames = 0
        self.actions = queue.SimpleQueue()
        self.announcements = queue.SimpleQueue()      # (delay, origin, color)
        self.show_window = threading.Event()
        self.music = None
        self.eq = None
        self.trace = collections.deque(maxlen=int(MARK_SECONDS * MUSIC_FPS))   # what the equalizer showed
        self.study = study.Study(HERE)
        self.study_queue = queue.SimpleQueue()        # (command, args) from the Study window
        # RollerSeek releases these once per roller notch while Ctrl+Shift is held.
        self.k32 = ctypes.WinDLL("kernel32")
        self.k32.CreateSemaphoreW.restype = ctypes.c_void_p
        self.k32.CreateSemaphoreW.argtypes = [ctypes.c_void_p, ctypes.c_long, ctypes.c_long, ctypes.c_wchar_p]
        self.k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        self.notches = [(self.k32.CreateSemaphoreW(None, 0, 1000, "Local\\" + name), step) for name, step in
                        (("RazerRippleBrightUp", MASTER_STEP), ("RazerRippleBrightDown", -MASTER_STEP))]
        self.privacy = self.k32.CreateSemaphoreW(None, 0, 1000, "Local\\RazerRipplePrivacy")
        self.private = False                 # hide typing: never saved, so it starts off
        self.read_privacy()
        self.read_notches()                  # forget any from before we started
        self.master_moved = False            # tells the window to update its slider and save

    def read_privacy(self):
        """True if the privacy toggle was pressed (an odd number of times) since last asked."""
        n = 0
        while self.k32.WaitForSingleObject(self.privacy, 0) == 0:
            n += 1
        return n % 2 == 1

    def read_notches(self):
        total = 0
        for handle, step in self.notches:
            while self.k32.WaitForSingleObject(handle, 0) == 0:
                total += step
        return total

    def save_mark(self, s):
        """Save the last few seconds of audio and what the equalizer showed, for tuning. M flashes white
        when saved, red when there was nothing to save."""
        cap = self.music.cap if self.music else None
        trace = s.get("_trace", [])
        ok = False
        try:
            x = cap.recent(MARK_SECONDS) if cap and cap.rate else np.zeros(0)
            if cap and cap.rate and len(x) > cap.rate:
                os.makedirs(MARKS, exist_ok=True)
                name = os.path.join(MARKS, time.strftime("mark-%Y%m%d-%H%M%S"))
                np.savez_compressed(name + ".npz", x=x.astype(np.float32), rate=cap.rate)
                info = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "seconds": len(x) / cap.rate,
                        "slot": s["active"], "settings": {k: s[k] for k in SLOT_KEYS},
                        "trace": trace}           # per frame: seconds before the mark, main note, style, mood, flash
                with open(name + ".json", "w", encoding="utf-8") as f:
                    json.dump(info, f)
                ok = True
        except (OSError, ValueError, TypeError):
            ok = False
        self.announcements.put((0, KEYMAP[0x4D], rgb("#ffffff" if ok else "#ff0000")))

    def shot_done(self, ok):
        """White ripple = copied, red = it failed."""
        self.announcements.put((0, SHOT_CELL, rgb("#ffffff" if ok else "#ff0000")))

    def pick_color(self):
        if self.s["random"]:
            return np.array(colorsys.hsv_to_rgb(random.random(), 1, 1)) * 255
        return rgb(self.s["color"])

    def run(self):
        while not self.stop_flag.is_set():
            chroma = Chroma()
            try:
                if self.s["mode"] != "native":
                    chroma.start()
                self.loop(chroma)
            except (OSError, ValueError, RuntimeError, http.client.HTTPException) as e:
                self.status = f"Razer not responding, retrying ({e})"
                self.stop_flag.wait(3)
            finally:
                chroma.stop()
                self.set_music(False)

    def set_music(self, on):
        if on and self.music is None:
            self.music = Music()
        elif not on and self.music is not None:
            self.music.stop()
            self.music = None

    def loop(self, chroma):
        get = ctypes.windll.user32.GetAsyncKeyState
        get.restype = ctypes.c_short
        prev = {}                            # vk -> was down; keys already held at start are ignored
        window_t = -9.0
        pending = []
        glow = Glow()
        master, change = self.s["master"], -99.0
        waves, mouse_t, mouse_col, last_mouse_wave, beat = [], -9.0, rgb("#000000"), -9.0, 0.0
        last_kb = last_mouse = None
        sent = -9.0
        live = chroma.path is not None       # False in native mode: only watch the hotkeys
        last_t = time.perf_counter()
        while not self.stop_flag.is_set():
            t0 = time.perf_counter()
            dt, last_t = t0 - last_t, t0
            if self.read_privacy():
                self.private = not self.private
            moved = self.read_notches()
            if moved and live:
                self.s["master"] = max(0, min(100, self.s["master"] + moved))
                self.master_moved = True
                change = t0                  # show the scale even at the limits
            s = dict(self.s)
            if s["master"] != master:        # also when its slider is dragged
                master, change = s["master"], t0
            if (s["mode"] != "native") != live:
                return                       # start or release the Chroma session
            while not self.study_queue.empty():
                cmd, args = self.study_queue.get()
                self.study.command(cmd, args, time.time())
            self.study.poll(time.time())
            self.study.study_key(s["mode"] == "ripple" and s["effect"] == "study", s["study_preset"],
                                 s["study_timer"], time.time())
            studying = self.study.active()
            equalizer = s["mode"] == "ripple" and s["effect"] == "equalizer" and not studying
            musical = (s["mode"] in MUSIC_MODES or equalizer) and not studying
            if not equalizer:
                self.eq = None                   # start fresh next time
            if musical != (self.music is not None):
                self.set_music(musical)
            bound = {}                       # vk -> [(action, mods)], rebuilt so key changes apply at once
            for action, binds in s["keys"].items():
                for b in binds:
                    bound.setdefault(b["vk"], []).append((action, set(b["mods"])))
            for vk in [*KEYMAP, *MOUSE_VKS, *[v for v in bound if v not in KEYMAP]]:
                down = bool(get(vk) & 0x8000)
                if down and not prev.get(vk, True):
                    prev[vk] = down
                    held = {m for m, v in MOD_VKS.items() if get(v) & 0x8000}
                    action = next((a for a, mods in bound.get(vk, ()) if mods == held), None)
                    if action == "screen":
                        screenshot.copy_screen_async(self.shot_done)
                        continue
                    if action in STUDY_ACTIONS:
                        self.study.command(STUDY_ACTIONS[action], {}, time.time())
                        continue
                    if action == "mark":
                        now_t = time.perf_counter()
                        trace = [(round(t - now_t, 3), *rest) for t, *rest in self.trace]
                        threading.Thread(target=self.save_mark, args=(dict(s, _trace=trace),),
                                         daemon=True).start()
                        continue
                    if action == "window":
                        self.show_window.set()
                        continue
                    if action:
                        if action == WINDOW_SLOT:
                            if t0 - window_t <= DOUBLE_PRESS:
                                self.show_window.set()
                            window_t = t0
                        self.actions.put(action)
                        continue             # its ripple is sent in the NEW color
                    if self.private:
                        continue
                    color = self.pick_color()
                    if vk in KEYMAP:
                        waves.append((t0, KEYMAP[vk], color, s["reach"]))
                        glow.add(t0, KEYMAP[vk], color)
                    else:
                        mouse_t, mouse_col = t0, color
                        if s["mouse_waves"] and t0 - last_mouse_wave > MOUSE_WAVE_GAP:
                            last_mouse_wave = t0
                            waves.append((t0, MOUSE_ORIGIN, color, s["reach"]))
                prev[vk] = down
            while not self.announcements.empty():
                delay, origin, color = self.announcements.get()
                pending.append((t0 + delay, origin, color, ANNOUNCE_REACH))
            for w in pending:
                if w[0] <= t0 and not self.private:
                    waves.append(w)
                    glow.add(w[0], w[1], w[2])
            pending = [w for w in pending if w[0] > t0]
            if self.private:                 # nothing on the keyboard may depend on what is typed
                waves, pending, mouse_t = [], [], -9.0
                glow.keys.clear()
            if studying and not self.study.keep_typing_effects():
                waves, pending, mouse_t = [], [], -9.0      # study lighting is slow and calm: no typing effects
                glow.keys.clear()
            if not s["waves"]:
                waves = []                   # keys still glow; only the travelling wave is off
            waves = [w for w in waves if not wave_done(t0 - w[0], s, w[3])][-MAX_WAVES:]
            if not live:
                self.status = "Chroma Studio has the lights"
                self.stop_flag.wait(1 / FPS)
                continue
            ripple_on = s["mode"] in ("ripple", "frow")
            lit = glow.layer(t0, s)          # also expires keys while another mode is showing
            if equalizer and self.music.cap.rate:
                self.eq = self.eq or eq.Equalizer()
                self.eq.step(self.music.cap.latest(eq.SAMPLES), self.music.cap.rate, dt, s["eq_sens"], s["eq_style"],
                             s["eq_hold"] / 100, s["eq_auto"], s["eq_melody"], s["eq_steady"] / 100,
                             s["eq_pulse"] / 100)
                self.trace.append((t0, self.eq.main, self.eq.style, round(self.eq.mood, 2),
                                   round(self.eq.flash * self.eq.flash_scale(), 2)))
            base = None
            if equalizer and self.eq:
                base = self.eq.frame(np.broadcast_to(shown_bg(s), (ROWS, COLS, 3)), rgb(s["color"]), s["eq_drops"],
                                     s["eq_white"] / 100, s["eq_solid"] / 100, s["eq_bars"] / 100,
                                     rgb(s["eq_bar_color"]) if s["eq_bar_own"] else None)
            frame = render(waves, t0, s, lit, base) if ripple_on else None
            if musical and not equalizer:
                self.music.step(dt, s)
                frame = self.music.frame(s, frame)
            if studying:
                frame = self.study.frame(time.time(), frame)
            frame = frame * (master / 100)
            if self.private:
                frame[KEYMAP[0x1B]] = 160    # steady white Esc = typing is hidden
            if t0 - change < SCALE_HOLD + SCALE_FADE:
                paint_scale(frame, master, t0 - change)      # full brightness, so it shows even at 0%
            kb = to_grid(frame)
            force = t0 - sent > 1            # refresh at least once a second
            r = chroma.last_result or {}
            if kb != last_kb or force:
                r = chroma.put("/keyboard", {"effect": "CHROMA_CUSTOM", "param": kb})
                last_kb = kb
            bg = shown_bg(s)
            k = max(0.0, 1.0 - (t0 - mouse_t) / min(1.5, s["flash"]))
            mouse = np.broadcast_to(bg + (mouse_col - bg) * k, (9, 7, 3))
            if equalizer and self.eq:
                mouse = np.broadcast_to(self.eq.mouse(rgb(s["color"]), s["eq_drops"], s["eq_white"] / 100,
                                                           s["eq_solid"] / 100), (9, 7, 3))
            elif musical and not equalizer:
                mouse = np.broadcast_to(self.music.mouse(s), (9, 7, 3))
            if studying:                     # the mouse takes the keyboard's average color
                mouse = np.broadcast_to(frame[1:6, 1:18].mean(axis=(0, 1)) / max(master / 100, 0.01), (9, 7, 3))
            ms = to_grid(mouse * (master / 100))
            if ms != last_mouse or force:
                r = chroma.put("/mouse", {"effect": "CHROMA_CUSTOM2", "param": ms})
                last_mouse = ms
            if force:
                sent = t0
            if t0 - beat > 5:
                beat = t0
                chroma.put("/heartbeat")
            self.frames += 1
            code = r.get("result", 0)
            self.status = (f"Razer returned code {code}" if code else self.study.status_text() if studying
                           else self.music.cap.status if musical else "Running")
            self.stop_flag.wait(max(0.0, 1 / (MUSIC_FPS if musical else FPS) - (time.perf_counter() - t0)))


def is_color(v):
    return isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v) is not None


def default_slot(name, base=DEFAULTS):
    """A slot's starting point: its own color, and everything else from base."""
    slot = {k: base[k] for k in SLOT_KEYS}
    slot.update(color=SLOT_COLORS[name], bg=matching_bg(SLOT_COLORS[name]), random=name == RANDOM_SLOT)
    return slot


def clean_slot(slot, fallback):
    out = dict(fallback)
    if not isinstance(slot, dict):
        return out
    for k in SLOT_KEYS:
        v = slot.get(k)
        if k in COLOR_KEYS:
            ok = is_color(v)
        elif k == "effect":
            ok = v in dict(EFFECTS)
        elif k == "study_preset":
            ok = isinstance(v, str) and len(v) <= 40
        elif k == "eq_style":
            ok = v in eq.STYLES
        elif k in RANGES:
            ok = isinstance(v, (int, float)) and not isinstance(v, bool) and RANGES[k][0] <= v <= RANGES[k][1]
        else:
            ok = isinstance(v, bool)
        if ok:
            out[k] = v
    return out


def slots_from_old(old):
    """Settings saved before slots existed: every key starts with the options that applied to all."""
    base = clean_slot(old, {k: DEFAULTS[k] for k in SLOT_KEYS})
    binds = old.get("binds") if isinstance(old.get("binds"), dict) else {}
    slots = {}
    for name, color in OLD_COLORS.items():
        slots[name] = dict(base, color=color, bg=matching_bg(color), random=name == "F6")
        bind = binds.get(name)
        if isinstance(bind, dict):
            for k, part in (("color", "wave"), ("bg", "bg")):
                if is_color(bind.get(part)):
                    slots[name][k] = bind[part]
    if is_color(old.get("random_bg")):
        slots["F6"]["bg"] = old["random_bg"]
    return slots


def to_rainbow(slots):
    """Move first-layout slots to the rainbow order, keeping every key's settings."""
    slots = {n: clean_slot(slots.get(n), dict(default_slot("F1"), color=c, bg=matching_bg(c), random=n == "F6"))
             for n, c in OLD_COLORS.items()}
    moved = {new: slots[name] for name, new in MOVED.items()}
    moved["F5"] = default_slot("F5", slots["F2"])        # new blue, with the old blue's wave options
    return {name: moved[name] for name in SLOT_COLORS}


def load_settings():
    s = copy.deepcopy(DEFAULTS)
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            old = json.load(f)
        s.update({k: v for k, v in old.items() if k in DEFAULTS})
    except (OSError, ValueError, AttributeError):
        old = {}
    if isinstance(old.get("slots"), dict):
        for slot in old["slots"].values():
            if isinstance(slot, dict):           # saved before these were per key: keep the shared value
                for k in LOOK_KEYS:
                    slot.setdefault(k, old.get(k))
    if isinstance(old.get("slots"), dict) and old.get("layout") == 2:
        s["slots"] = {n: clean_slot(old["slots"].get(n), default_slot(n)) for n in SLOT_COLORS}
    elif old:
        had_slots = isinstance(old.get("slots"), dict)
        if not had_slots and old.get("random") is True:
            s["active"] = "F6"
        s["slots"] = to_rainbow(old["slots"] if had_slots else slots_from_old(old))
        s["active"] = MOVED.get(s["active"], "F1")
    else:
        s["slots"] = {n: default_slot(n) for n in SLOT_COLORS}
    s["layout"] = 2
    s["keys"] = clean_keys(old.get("keys"))
    presets = old.get("presets")                 # saved setups: name -> a full set of key options
    s["presets"] = {str(n)[:40]: clean_slot(v, default_slot("F1")) for n, v in presets.items()
                    if isinstance(v, dict)} if isinstance(presets, dict) else {}
    if s["active"] not in s["slots"]:
        s["active"] = "F1"
    s.update(s["slots"][s["active"]])            # the engine reads the active slot from the top level
    if s["mode"] not in dict(MODES):
        s["mode"] = "ripple"
    ac = s["audio_colors"]
    if not (isinstance(ac, list) and len(ac) == 3 and all(map(is_color, ac))):
        s["audio_colors"] = list(DEFAULTS["audio_colors"])
    for key in ("piano_low", "piano_high"):
        if not is_color(s[key]):
            s[key] = DEFAULTS[key]
    return s


def already_running():
    """Hold a named mutex for the life of the process; True if another copy has it."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    already_running.handle = k.CreateMutexW(None, False, "RazerRippleSingleInstance")
    return ctypes.get_last_error() == 183


def named_event(name):
    k = ctypes.WinDLL("kernel32")
    k.CreateEventW.restype = ctypes.c_void_p
    return ctypes.c_void_p(k.CreateEventW(None, False, False, name))


def signal(name):
    ctypes.WinDLL("kernel32").SetEvent(named_event(name))


def main():
    import tkinter as tk
    from tkinter import colorchooser, messagebox, simpledialog, ttk

    try:                                      # sharp text on scaled displays instead of a stretched bitmap
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    try:                                      # Windows wakes sleeping threads in ~15.6 ms steps by default, which
        ctypes.windll.winmm.timeBeginPeriod(1)    # turned 60 fps into ~30: ask for 1 ms steps while Ripple runs
    except (AttributeError, OSError):
        pass
    s = load_settings()
    engine = Engine(s)
    root = tk.Tk()
    root.title("Razer Ripple")
    root.resizable(False, False)
    names = {"F1": "Red", "F2": "Orange", "F3": "Yellow", "F4": "Green", "F5": "Blue", "F6": "Indigo",
             "F7": "Violet", "F8": "Random", "F9": "Custom", "F10": "Custom"}
    effect_names = dict(EFFECTS)
    px = root.winfo_fpixels("1i") / 96        # 1 at 100% scaling

    def P(n):
        return int(round(n * px))

    # ---- look ------------------------------------------------------------------
    BG, PANEL, RAISED, LINE = "#121417", "#1b1e23", "#262a31", "#30353d"
    TEXT, DIM, ACCENT = "#e8eaed", "#8b929c", "#44d62c"
    FONT, SMALL = ("Segoe UI", 10), ("Segoe UI", 9)
    BOLD, TITLE = ("Segoe UI Semibold", 10), ("Segoe UI Semibold", 15)
    root.configure(bg=BG)
    st = ttk.Style(root)
    st.theme_use("clam")
    st.configure(".", background=PANEL, foreground=TEXT, font=FONT, bordercolor=LINE,
                 focuscolor=PANEL, lightcolor=PANEL, darkcolor=PANEL, troughcolor=RAISED)
    st.configure("Bg.TFrame", background=BG)
    st.configure("Panel.TFrame", background=PANEL)
    st.configure("TLabel", background=PANEL, foreground=TEXT)
    st.configure("Bg.TLabel", background=BG)
    st.configure("Dim.TLabel", background=PANEL, foreground=DIM, font=SMALL)
    st.configure("BgDim.TLabel", background=BG, foreground=DIM, font=SMALL)
    st.configure("Title.TLabel", background=BG, font=TITLE)
    st.configure("Head.TLabel", background=PANEL, font=("Segoe UI Semibold", 13))
    st.configure("Section.TLabel", background=PANEL, foreground=DIM, font=("Segoe UI Semibold", 9))
    st.configure("TButton", background=RAISED, foreground=TEXT, borderwidth=0, padding=(P(10), P(5)))
    st.map("TButton", background=[("active", LINE), ("pressed", LINE)])
    st.configure("Accent.TButton", background=ACCENT, foreground="#0b0d0f", font=BOLD)
    st.map("Accent.TButton", background=[("active", "#5ee048")])
    st.configure("Seg.TButton", background=RAISED, foreground=DIM, padding=(P(12), P(5)))
    st.configure("SegOn.TButton", background=ACCENT, foreground="#0b0d0f", font=BOLD, padding=(P(12), P(5)))
    st.map("Seg.TButton", background=[("active", LINE)])
    st.map("SegOn.TButton", background=[("active", "#5ee048")])
    for name, back in (("TCheckbutton", PANEL), ("Bg.TCheckbutton", BG)):
        st.configure(name, background=back, foreground=TEXT, indicatorbackground=RAISED,
                     indicatorforeground="#0b0d0f", indicatormargin=(0, 0, P(8), 0), indicatorsize=P(15),
                     indicatorrelief="flat", upperbordercolor=LINE, lowerbordercolor=LINE, padding=(0, P(3)))
        st.map(name, background=[("active", back)], foreground=[("disabled", DIM)],
               indicatorbackground=[("disabled", PANEL), ("selected", ACCENT), ("active", LINE)],
               upperbordercolor=[("selected", ACCENT)], lowerbordercolor=[("selected", ACCENT)])
    st.configure("TRadiobutton", background=PANEL, foreground=TEXT, indicatorbackground=RAISED,
                 indicatorforeground=ACCENT)
    st.map("TRadiobutton", background=[("active", PANEL)])
    for name, back in (("Horizontal.TScale", PANEL), ("Bg.Horizontal.TScale", BG)):
        st.configure(name, background=ACCENT, troughcolor=RAISED, bordercolor=back, lightcolor=ACCENT,
                     darkcolor=ACCENT, sliderthickness=P(12), sliderlength=P(14), gripcount=0, troughrelief="flat",
                     borderwidth=0)
        st.layout(name, [("Horizontal.Scale.trough", {"sticky": "nswe", "children": [
            ("Horizontal.Scale.slider", {"side": "left", "sticky": ""})]})])
        st.map(name, background=[("active", "#5ee048")])
    st.configure("TNotebook", background=PANEL, borderwidth=0, tabmargins=(0, 0, 0, 0),
                 bordercolor=PANEL, lightcolor=PANEL, darkcolor=PANEL)
    st.configure("TNotebook.Tab", background=PANEL, foreground=DIM, padding=(P(14), P(6)), borderwidth=0,
                 bordercolor=PANEL, lightcolor=PANEL, darkcolor=PANEL, focuscolor=PANEL)
    st.map("TNotebook.Tab", background=[("selected", RAISED), ("active", RAISED)],
           foreground=[("selected", TEXT)], lightcolor=[("selected", ACCENT)], expand=[("selected", 0)])
    st.configure("TCombobox", fieldbackground=RAISED, background=RAISED, foreground=TEXT, arrowcolor=TEXT,
                 selectbackground=RAISED, selectforeground=TEXT, bordercolor=LINE, lightcolor=RAISED,
                 darkcolor=RAISED, padding=(P(6), P(3)))
    st.map("TCombobox", fieldbackground=[("readonly", RAISED)], foreground=[("readonly", TEXT)],
           background=[("readonly", RAISED), ("active", LINE)])
    root.option_add("*TCombobox*Listbox.background", RAISED)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)

    # ---- settings plumbing (unchanged behaviour) -------------------------------
    def store():
        s["slots"][s["active"]] = {k: s[k] for k in SLOT_KEYS}

    def save():
        store()
        try:
            with open(SETTINGS + ".tmp", "w", encoding="utf-8") as f:
                json.dump(s, f, indent=2)
            os.replace(SETTINGS + ".tmp", SETTINGS)
        except OSError:
            pass

    mode_var = tk.StringVar(value=s["mode"])
    checks, slot_sliders, rows = {}, {}, {}

    def set_mode(m):
        s["mode"] = m
        mode_var.set(m)
        save()
        refresh_mode()

    def announce(name):
        cell = SLOT_CELLS[name]
        if s["random"]:
            for i in range(6):                # rainbow = this key uses random colors
                hue = np.array(colorsys.hsv_to_rgb(i / 6, 1, 1)) * 255
                engine.announcements.put((i * 0.12, cell, hue))
        else:
            engine.announcements.put((0.0, cell, rgb(s["color"])))

    def use_slot(name, show=True):
        store()                               # keep any slider still being dragged with its own key
        s["active"] = name
        s.update(s["slots"][name])
        set_mode("ripple")
        refresh()
        if show:
            announce(name)

    def change(**values):
        """Change the active key's settings."""
        s.update(values)
        save()
        refresh()

    def change_slot(name, **values):
        if name == s["active"]:
            change(**values)
        else:
            s["slots"][name].update(values)
            save()
            refresh()

    def pick(name, key):
        what = "wave" if key == "color" else "background"
        c = colorchooser.askcolor(s["slots"][name][key], title=f"{name} {what} color", parent=root)[1]
        if c:
            change_slot(name, **({"color": c, "random": False} if key == "color" else {"bg": c}))

    # ---- small widgets ---------------------------------------------------------
    def chip(parent, size, command=None, back=PANEL):
        """A rounded color swatch: background color with the wave color as a dot."""
        c = tk.Canvas(parent, width=P(size), height=P(size), bg=back, highlightthickness=0,
                      cursor="hand2" if command else "")
        if command:
            c.bind("<Button-1>", lambda _e: command())
        return c

    def paint_chip(c, wave, bg, random_=False):
        c.delete("all")
        w = int(c["width"])
        c.create_oval(1, 1, w - 2, w - 2, fill=bg, outline=LINE)
        r = w * 0.22
        if random_:
            for i, col in enumerate(("#ff3030", "#ffd000", "#30d050", "#3070ff")):
                c.create_arc(w / 2 - r, w / 2 - r, w / 2 + r, w / 2 + r, start=i * 90, extent=90, fill=col, outline="")
        else:
            c.create_oval(w / 2 - r, w / 2 - r, w / 2 + r, w / 2 + r, fill=wave, outline="")

    class Slider:
        """Label and value on one line, a slim slider below; .set/.get like tk.Scale."""

        def __init__(self, parent, text, key, lo, hi, step, fmt="{:g}", back="Panel", on_release=None):
            self.key, self.step, self.lo, self.fmt = key, step, lo, fmt
            box = ttk.Frame(parent, style=back + ".TFrame")
            box.pack(fill="x", pady=(P(4), P(2)))
            top = ttk.Frame(box, style=back + ".TFrame")
            top.pack(fill="x")
            ttk.Label(top, text=text, style="Bg.TLabel" if back == "Bg" else "TLabel").pack(side="left")
            self.value = ttk.Label(top, style="BgDim.TLabel" if back == "Bg" else "Dim.TLabel")
            self.value.pack(side="right")
            self.scale = ttk.Scale(box, from_=lo, to=hi, orient="horizontal", command=self.moved,
                                   style=("Bg." if back == "Bg" else "") + "Horizontal.TScale")
            self.scale.pack(fill="x", pady=(P(2), 0))
            self.scale.bind("<ButtonRelease-1>", lambda _e: (on_release or save)())
            self.set(s[key])

        def snap(self, v):
            v = self.lo + round((float(v) - self.lo) / self.step) * self.step
            return round(v, 6)

        def moved(self, v):
            v = self.snap(v)
            s[self.key] = float(v)
            self.value.config(text=self.fmt.format(v))

        def set(self, v):
            self.scale.set(v)
            self.value.config(text=self.fmt.format(self.snap(v)))

        def get(self):
            return self.snap(self.scale.get())

    def toggle(parent, text, key, back="Panel"):
        var = checks[key] = tk.BooleanVar(value=s[key])
        box = ttk.Checkbutton(parent, text=text, variable=var, style=("Bg." if back == "Bg" else "") + "TCheckbutton",
                              command=lambda: change(**{key: var.get()}))
        box.pack(anchor="w", pady=P(2))
        return box

    def section(parent, text):
        ttk.Label(parent, text=text.upper(), style="Section.TLabel").pack(anchor="w", pady=(P(10), P(2)))

    # ---- header ----------------------------------------------------------------
    head = ttk.Frame(root, style="Bg.TFrame", padding=(P(18), P(14), P(18), P(8)))
    head.pack(fill="x")
    title = ttk.Frame(head, style="Bg.TFrame")
    title.pack(side="left", anchor="n")
    ttk.Label(title, text="Razer Ripple", style="Title.TLabel").pack(anchor="w")
    status = ttk.Label(title, text="Starting...", style="BgDim.TLabel")
    status.pack(anchor="w")
    global_box = ttk.Frame(head, style="Bg.TFrame")
    global_box.pack(side="right", anchor="n")
    master_box = ttk.Frame(global_box, style="Bg.TFrame", width=P(240))
    master_box.pack(anchor="e", fill="x")
    master_slider = Slider(master_box, "Overall brightness", "master", 0, 100, 5, "{:g}%", back="Bg")
    master_slider.scale.configure(length=P(240))
    private = tk.BooleanVar(value=False)
    ttk.Checkbutton(global_box, text="Hide typing   (Ctrl+Shift+press roller)", variable=private,
                    style="Bg.TCheckbutton", command=lambda: setattr(engine, "private", private.get())
                    ).pack(anchor="w", pady=(P(4), 0))

    body = ttk.Frame(root, style="Bg.TFrame", padding=(P(18), 0, P(18), P(10)))
    body.pack(fill="both")

    # ---- key list --------------------------------------------------------------
    keys = ttk.Frame(body, style="Panel.TFrame", padding=P(8))
    keys.pack(side="left", fill="y", padx=(0, P(12)))
    ttk.Label(keys, text="KEYS", style="Section.TLabel").pack(anchor="w", padx=P(6), pady=(P(2), P(6)))

    def make_row(name):
        row = tk.Frame(keys, bg=PANEL, cursor="hand2")
        row.pack(fill="x", pady=1)
        bar = tk.Frame(row, bg=PANEL, width=P(3))
        bar.pack(side="left", fill="y")
        c = chip(row, 26)
        c.pack(side="left", padx=(P(8), P(8)), pady=P(5))
        key = tk.Label(row, text=name, bg=PANEL, fg=TEXT, font=BOLD, width=4, anchor="w")
        key.pack(side="left")
        label = tk.Label(row, bg=PANEL, fg=DIM, font=SMALL, anchor="w", width=9)
        label.pack(side="left")
        tag = tk.Label(row, bg=PANEL, fg=ACCENT, font=("Segoe UI Semibold", 8), anchor="e", width=4)
        tag.pack(side="right", padx=(0, P(8)))
        parts = (row, c, key, label, tag)
        for w in parts:
            w.bind("<Button-1>", lambda _e, n=name: use_slot(n))
            w.bind("<Enter>", lambda _e, n=name: paint_row(n, hover=True))
            w.bind("<Leave>", lambda _e, n=name: paint_row(n))
        rows[name] = (bar, c, key, label, tag, parts)

    def paint_row(name, hover=False):
        bar, c, key, label, tag, parts = rows[name]
        slot = s["slots"][name]
        on = s["active"] == name
        back = RAISED if on or hover else PANEL
        for w in parts:
            w.configure(bg=back)
        bar.configure(bg=ACCENT if on else back)
        paint_chip(c, slot["color"], slot["bg"], slot["random"])
        c.configure(bg=back)
        key.configure(fg=TEXT if on else "#c9ccd1")
        label.configure(text=names[name])
        tag.configure(text={"equalizer": "EQ", "study": "Study"}.get(slot["effect"], ""))

    for name in SLOT_COLORS:
        make_row(name)
    ttk.Label(keys, text="Click a key, or press its keybind.\nF7 twice opens this window.",
              style="Dim.TLabel", justify="left").pack(anchor="w", padx=P(6), pady=(P(10), 0))

    # ---- editor ----------------------------------------------------------------
    ed = ttk.Frame(body, style="Panel.TFrame", padding=(P(16), P(12)))
    ed.pack(side="left", fill="both", expand=True)
    top = ttk.Frame(ed, style="Panel.TFrame")
    top.pack(fill="x")
    big = chip(top, 40, lambda: pick(s["active"], "color"))
    big.pack(side="left", padx=(0, P(10)))
    heading = ttk.Frame(top, style="Panel.TFrame")
    heading.pack(side="left")
    head_label = ttk.Label(heading, style="Head.TLabel")
    head_label.pack(anchor="w")
    ttk.Label(heading, text="Everything below belongs to this key", style="Dim.TLabel").pack(anchor="w")
    seg = ttk.Frame(top, style="Panel.TFrame")
    seg.pack(side="right")
    effect_buttons = {}
    for k, text in (("ripple", "Ripple"), ("equalizer", "Equalizer"), ("study", "Study")):
        b = ttk.Button(seg, text=text, style="Seg.TButton", command=lambda k=k: change(effect=k))
        b.pack(side="left", padx=(P(2), 0))
        effect_buttons[k] = b

    # everything on one page, in three columns: look | typing | equalizer
    cols = ttk.Frame(ed, style="Panel.TFrame")
    cols.pack(fill="both", expand=True, pady=(P(4), 0))
    COL_W = P(330)

    def column(first=False):
        f = ttk.Frame(cols, style="Panel.TFrame")
        f.pack(side="left", fill="y", padx=(0 if first else P(28), 0))
        ttk.Frame(f, style="Panel.TFrame", width=COL_W, height=1).pack()     # keeps the columns even
        return f

    t_look, t_waves, t_eq = column(True), column(), column()
    t_lit = t_waves

    def slider(parent, text, key, step, fmt="{:g}"):
        sl = slot_sliders[key] = Slider(parent, text, key, *RANGES[key], step, fmt)
        return sl

    # Look
    section(t_look, "Color schemes")
    schemes = ttk.Frame(t_look, style="Panel.TFrame")
    schemes.pack(anchor="w")
    for i, (name, col, bg) in enumerate(SCHEMES):
        cell = ttk.Frame(schemes, style="Panel.TFrame")
        cell.grid(row=i // 4, column=i % 4, padx=(0, P(8)), pady=(0, P(4)), sticky="n")
        apply = lambda col=col, bg=bg: change(color=col, bg=bg, random=False)
        c = chip(cell, 30, apply)
        paint_chip(c, col, bg)
        c.pack()
        lab = ttk.Label(cell, text=name, style="Dim.TLabel", cursor="hand2")
        lab.bind("<Button-1>", lambda _e, apply=apply: apply())
        lab.pack()
    section(t_look, "Wave color")
    swatches = ttk.Frame(t_look, style="Panel.TFrame")
    swatches.pack(anchor="w")
    for _n, col in PRESETS:
        c = tk.Canvas(swatches, width=P(24), height=P(24), bg=PANEL, highlightthickness=0, cursor="hand2")
        c.create_oval(2, 2, P(24) - 2, P(24) - 2, fill=col, outline=LINE)
        c.bind("<Button-1>", lambda _e, col=col: change(color=col, random=False))
        c.pack(side="left", padx=(0, P(5)))
    color_tools = ttk.Frame(t_look, style="Panel.TFrame")
    color_tools.pack(anchor="w", pady=(P(6), 0))
    ttk.Button(color_tools, text="Custom color...", command=lambda: pick(s["active"], "color")).pack(side="left")
    ttk.Checkbutton(color_tools, text="Random color on every press",
                    variable=checks.setdefault("random", tk.BooleanVar(value=s["random"])),
                    command=lambda: change(random=checks["random"].get())).pack(side="left", padx=P(12))
    section(t_look, "Background")
    bg_tools = ttk.Frame(t_look, style="Panel.TFrame")
    bg_tools.pack(anchor="w")
    bg_chip = chip(bg_tools, 24, lambda: pick(s["active"], "bg"))
    bg_chip.pack(side="left", padx=(0, P(8)))
    ttk.Button(bg_tools, text="Choose...", command=lambda: pick(s["active"], "bg")).pack(side="left")
    ttk.Button(bg_tools, text="Match wave color",
               command=lambda: change(bg=matching_bg(s["color"]))).pack(side="left", padx=P(6))
    slider(t_look, "Background brightness", "bg_level", 1, "{:g}%")
    slider(t_look, "Wave strength", "strength", 0.1)
    slider(t_look, "Wave boost (brighter crest)", "wave_boost", 5, "{:g}%")

    # Waves
    section(t_waves, "Waves when you type")
    toggle(t_waves, "Send waves  (off = only the pressed key lights up)", "waves")
    mouse_box = toggle(t_waves, "Mouse clicks send a wave too", "mouse_waves")
    slider(t_waves, "Speed", "speed", 1, "{:g} keys/s")
    slider(t_waves, "Reach  (lower = dies out sooner)", "reach", 0.5)
    slider(t_waves, "Thickness", "width", 0.1)

    # Lit keys
    section(t_lit, "Keys that stay lit")
    slider(t_lit, "Stay lit for", "flash", 0.1, "{:g} s")
    slider(t_lit, "Most keys lit at once  (0 = off)", "glow_keys", 1)
    ttk.Label(t_lit, text="Older keys fade out when newer ones push past the limit. "
                          "Use Hide typing when entering passwords.",
              style="Dim.TLabel", justify="left", wraplength=COL_W).pack(anchor="w", pady=(P(8), 0))

    # Study key: this key shows study lighting (see Study... for the timer and backgrounds)
    section(t_lit, "Study key")
    study_note = ttk.Label(t_lit, style="Dim.TLabel", justify="left", wraplength=COL_W)
    study_note.pack(anchor="w")
    row = ttk.Frame(t_lit, style="Panel.TFrame")
    row.pack(fill="x", pady=P(2))
    ttk.Label(row, text="Background").pack(side="left")
    study_bg = tk.StringVar()
    study_bg_box = ttk.Combobox(row, textvariable=study_bg, state="readonly", width=16)
    study_bg_box.pack(side="right")
    study_bg_box.bind("<<ComboboxSelected>>", lambda _e: change(
        study_preset="" if study_bg.get() == "(default)" else study_bg.get()))
    toggle(t_lit, "Start the Pomodoro when this key is chosen", "study_timer")

    # Equalizer
    section(t_eq, "Equalizer (music bars)")
    eq_note = ttk.Label(t_eq, style="Dim.TLabel", justify="left")
    eq_note.pack(anchor="w")
    slider(t_eq, "Sensitivity  (higher = taller bars)", "eq_sens", 0.1, "{:g}x")
    slider(t_eq, "Chord hold  (steadier bars)", "eq_hold", 5, "{:g}%")
    toggle(t_eq, "Drop mode  (dim quiet parts, flash on drops)", "eq_drops")
    style_row = ttk.Frame(t_eq, style="Panel.TFrame")
    style_row.pack(anchor="w", pady=(P(6), 0))
    ttk.Label(style_row, text="Drop style").pack(side="left", padx=(0, P(8)))
    style_buttons = {}
    for k, text in (("v1", "v1  Classic"), ("v2", "v2  Beats"), ("v3", "v3  Notes"), ("v4", "v4  Notes+flash"),
                    ("v5", "v5  Beat+bars")):
        b = ttk.Button(style_row, text=text, style="Seg.TButton", command=lambda k=k: change(eq_style=k))
        b.pack(side="left", padx=(0, P(2)))
        style_buttons[k] = b
    style_note = ttk.Label(t_eq, style="Dim.TLabel", justify="left", wraplength=COL_W)
    style_note.pack(anchor="w", pady=(P(4), 0))
    toggle(t_eq, "Auto mood  (v3: calm songs get no flashes, longer notes)", "eq_auto")
    toggle(t_eq, "Melody only  (v3: just the main note, nothing else)", "eq_melody")
    slider(t_eq, "Steadiness  (v3: higher = calmer, lower = catches fast notes)", "eq_steady", 5, "{:g}%")
    slider(t_eq, "Drum pulse  (v5: on the main beat, 0 = off)", "eq_pulse", 5, "{:g}%")
    slider(t_eq, "Background bars  (v5: frequency bars under the notes)", "eq_bars", 5, "{:g}%")
    bar_row = ttk.Frame(t_eq, style="Panel.TFrame")
    bar_row.pack(anchor="w", pady=(P(2), 0))
    bar_chip = chip(bar_row, 20, lambda: pick_bar())
    bar_chip.pack(side="left", padx=(0, P(6)))
    ttk.Checkbutton(bar_row, text="3rd color for the bars", style="TCheckbutton",
                    variable=checks.setdefault("eq_bar_own", tk.BooleanVar(value=s["eq_bar_own"])),
                    command=lambda: change(eq_bar_own=checks["eq_bar_own"].get())).pack(side="left")

    def pick_bar():
        c = colorchooser.askcolor(s["eq_bar_color"], title="Background bars color", parent=root)[1]
        if c:
            change(eq_bar_color=c, eq_bar_own=True)
    slider(t_eq, "Whites  (lower = your color instead)", "eq_white", 5, "{:g}%")
    slider(t_eq, "Bar color strength  (more solid)", "eq_solid", 5, "{:g}%")
    contrast_row = ttk.Frame(t_eq, style="Panel.TFrame")
    contrast_row.pack(anchor="w", pady=(P(8), 0))
    ttk.Button(contrast_row, text="Max contrast",
               command=lambda: change(bg_level=0.0, eq_solid=100.0, eq_white=100.0)).pack(side="left")
    ttk.Label(contrast_row, text="black background, solid full-color\nbars, full-white flashes", style="Dim.TLabel",
              justify="left").pack(side="left", padx=(P(8), 0))
    ttk.Label(t_eq, text="Bass is on the left, treble on the right. It reacts to all sound on the PC.",
              style="Dim.TLabel", wraplength=COL_W, justify="left").pack(anchor="w", pady=(P(8), 0))

    # Key tools
    def reset_slot():
        name = s["active"]
        if messagebox.askyesno("Razer Ripple", f"Reset {name} to its default colors and options?", parent=root):
            change(**default_slot(name))

    def copy_options():
        if messagebox.askyesno("Razer Ripple", f"Copy {s['active']}'s options to every key?\n"
                               "Each key keeps its own colors, random setting and effect.", parent=root):
            for slot in s["slots"].values():
                slot.update({k: s[k] for k in SLOT_KEYS if k not in (*COLOR_KEYS, "random", "effect")})
            save()
            refresh()

    def swap():
        """Move the active key's settings to another key, and that key's here."""
        a, b = s["active"], swap_var.get()
        if a == b or b not in s["slots"]:
            return
        store()
        s["slots"][a], s["slots"][b] = s["slots"][b], s["slots"][a]
        s["active"] = b
        s.update(s["slots"][b])
        save()
        refresh()
        announce(b)

    tools = ttk.Frame(ed, style="Panel.TFrame")
    tools.pack(fill="x", pady=(P(10), 0))
    ttk.Button(tools, text="Reset key", command=reset_slot).pack(side="left")
    ttk.Button(tools, text="Copy options to all", command=copy_options).pack(side="left", padx=P(6))
    swap_var = tk.StringVar()
    ttk.Button(tools, text="Swap", command=swap).pack(side="right")
    ttk.Combobox(tools, textvariable=swap_var, values=list(SLOT_COLORS), width=4,
                 state="readonly").pack(side="right", padx=P(6))
    ttk.Label(tools, text="Move to", style="TLabel").pack(side="right")

    # Saved setups: keep any number of named key setups and load one into whichever key you like
    def save_preset():
        name = simpledialog.askstring("Save setup", f"Name for {s['active']}'s current setup:", parent=root)
        name = (name or "").strip()[:40]
        if not name:
            return
        if name in s["presets"] and not messagebox.askyesno("Razer Ripple", f"Replace the saved setup \"{name}\"?",
                                                            parent=root):
            return
        s["presets"][name] = {k: s[k] for k in SLOT_KEYS}
        preset_var.set(name)
        save()
        refresh()

    def load_preset():
        name = preset_var.get()
        if name in s["presets"]:
            change(**s["presets"][name])

    def delete_preset():
        name = preset_var.get()
        if name in s["presets"] and messagebox.askyesno("Razer Ripple", f"Delete the saved setup \"{name}\"?",
                                                        parent=root):
            del s["presets"][name]
            preset_var.set("")
            save()
            refresh()

    presets_row = ttk.Frame(ed, style="Panel.TFrame")
    presets_row.pack(fill="x", pady=(P(8), 0))
    ttk.Label(presets_row, text="Saved setups", style="TLabel").pack(side="left")
    preset_var = tk.StringVar()
    preset_box = ttk.Combobox(presets_row, textvariable=preset_var, values=sorted(s["presets"]), width=22,
                              state="readonly")
    preset_box.pack(side="left", padx=P(6))
    ttk.Button(presets_row, text="Load into this key", command=load_preset).pack(side="left")
    ttk.Button(presets_row, text="Delete", command=delete_preset).pack(side="left", padx=P(6))
    ttk.Button(presets_row, text="Save this key as...", command=save_preset).pack(side="right")

    # ---- footer: lighting mode and the archive ---------------------------------
    foot = ttk.Frame(root, style="Bg.TFrame", padding=(P(18), 0, P(18), P(14)))
    foot.pack(fill="x")
    mode_label = ttk.Label(foot, style="BgDim.TLabel")
    mode_label.pack(side="left")
    studio = ttk.Button(foot, command=lambda: set_mode("ripple" if s["mode"] == "native" else "native"))
    studio.pack(side="right")
    archive_window = []

    def open_archive():
        if archive_window and archive_window[0].winfo_exists():
            archive_window[0].deiconify()
            archive_window[0].lift()
            return
        win = tk.Toplevel(root, bg=PANEL)
        win.title("Archived music modes")
        win.resizable(False, False)
        archive_window[:] = [win]
        box = ttk.Frame(win, style="Panel.TFrame", padding=P(16))
        box.pack(fill="both")
        ttk.Label(box, text="Archived music modes", style="Head.TLabel").pack(anchor="w")
        ttk.Label(box, text="Pressing any key in the list goes back to normal.", style="Dim.TLabel").pack(anchor="w")
        section(box, "Mode")
        for m, text in [("ripple", "Off (normal keys)")] + ARCHIVED_MODES:
            ttk.Radiobutton(box, text=text, value=m, variable=mode_var, command=lambda m=m: set_mode(m)).pack(anchor="w")
        section(box, "Settings")
        for text, key, lo, hi, step, fmt in (("Brightness", "m_bright", 10, 100, 1, "{:g}%"),
                                             ("Punch", "m_boost", 1, 5, 0.1, "{:g}"),
                                             ("Sensitivity", "m_sens", 0.3, 3, 0.1, "{:g}x"),
                                             ("Idle glow", "m_idle", 0, 30, 1, "{:g}%"),
                                             ("Note fade", "m_fade", 0.1, 3, 0.1, "{:g} s"),
                                             ("F-row piano: notes at once", "lead_count", 1, 4, 1, "{:g}"),
                                             ("F-row piano: note fade", "lead_fade", 0.1, 1.5, 0.05, "{:g} s")):
            Slider(box, text, key, lo, hi, step, fmt).scale.configure(length=P(300))
        section(box, "Colors")
        colors = ttk.Frame(box, style="Panel.TFrame")
        colors.pack(anchor="w")

        def color_button(get, put, title):
            c = chip(colors, 26)

            def choose():
                col = colorchooser.askcolor(get(), title=title, parent=win)[1]
                if col:
                    put(col)
                    paint_chip(c, col, col)
                    save()

            c.bind("<Button-1>", lambda _e: choose())
            c.configure(cursor="hand2")
            paint_chip(c, get(), get())
            c.pack(side="left", padx=(0, P(6)))

        for i in range(3):
            color_button(lambda i=i: s["audio_colors"][i], lambda col, i=i: s["audio_colors"].__setitem__(i, col),
                         "Audio reactive color")
        ttk.Label(colors, text="  piano:", style="Dim.TLabel").pack(side="left")
        for key in ("piano_low", "piano_high"):
            color_button(lambda k=key: s[k], lambda col, k=key: s.__setitem__(k, col), "Piano color")

    ttk.Button(foot, text="Archived music modes...", command=open_archive).pack(side="right", padx=P(6))
    binds_window = []

    def open_keybinds():
        """Every action and its keys. Change = press a new key; Add = an extra key; Clear = none."""
        if binds_window and binds_window[0].winfo_exists():
            binds_window[0].deiconify()
            binds_window[0].lift()
            return
        win = tk.Toplevel(root, bg=PANEL)
        win.title("Keybinds")
        win.resizable(False, False)
        binds_window[:] = [win]
        box = ttk.Frame(win, style="Panel.TFrame", padding=P(16))
        box.pack(fill="both")
        ttk.Label(box, text="Keybinds", style="Head.TLabel").pack(anchor="w")
        ttk.Label(box, text="Click Change, then press a key or a combo like Ctrl+Alt+1. Pick keys you don't\n"
                            "type with: a bound key does its action instead of a wave. Esc cancels.",
                  style="Dim.TLabel", justify="left").pack(anchor="w", pady=(0, P(8)))
        grid = ttk.Frame(box, style="Panel.TFrame")
        grid.pack(fill="x")
        shown = {}

        def text_of(action):
            binds = s["keys"][action]
            return ",  ".join(key_name(b) for b in binds) if binds else "not set"

        def redraw():
            for action, lab in shown.items():
                lab.config(text=text_of(action), foreground=TEXT if s["keys"][action] else DIM)

        def capture(action, add):
            dlg = tk.Toplevel(win, bg=RAISED)
            dlg.title("Press a key")
            dlg.resizable(False, False)
            dlg.transient(win)
            title = f"{action}  ·  {names[action]}" if action in names else ACTION_NAMES[action]
            ttk.Label(dlg, text=f"Press the new key for\n{title}", style="TLabel", background=RAISED,
                      justify="center", padding=P(18)).pack()
            msg = ttk.Label(dlg, text="Esc to cancel", style="Dim.TLabel", background=RAISED, padding=(0, 0, 0, P(12)))
            msg.pack()

            def key(e):
                vk = e.keycode
                if vk == 0x1B:
                    dlg.destroy()
                    return "break"
                if vk in (0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C):
                    return "break"           # wait for the key that goes with the modifiers
                get = ctypes.windll.user32.GetAsyncKeyState
                new = bind(vk, *[m for m, v in MOD_VKS.items() if get(v) & 0x8000])
                for other, binds in s["keys"].items():          # one key does one thing
                    if other != action and new in binds:
                        binds.remove(new)
                s["keys"][action] = (s["keys"][action] + [new]) if add and new not in s["keys"][action] else [new]
                save()
                redraw()
                dlg.destroy()
                return "break"

            dlg.bind("<KeyPress>", key)
            dlg.bind("<Alt-KeyPress>", key)
            dlg.focus_force()
            dlg.grab_set()

        def clear(action):
            s["keys"][action] = []
            save()
            redraw()

        for i, action in enumerate(ACTIONS):
            if action in s["slots"]:
                c = chip(grid, 18)
                slot = s["slots"][action]
                paint_chip(c, slot["color"], slot["bg"], slot["random"])
                c.grid(row=i, column=0, padx=(0, P(6)), pady=P(2))
                what = f"{action}  {names[action]}"
            else:
                what = ACTION_NAMES[action]
            ttk.Label(grid, text=what, width=26 if action in s["slots"] else 30).grid(
                row=i, column=1 if action in s["slots"] else 0, columnspan=1 if action in s["slots"] else 2, sticky="w")
            shown[action] = ttk.Label(grid, width=22, font=BOLD)
            shown[action].grid(row=i, column=2, sticky="w", padx=P(8))
            for j, (label, cmd) in enumerate((("Change", lambda a=action: capture(a, False)),
                                              ("Add", lambda a=action: capture(a, True)),
                                              ("Clear", lambda a=action: clear(a)))):
                ttk.Button(grid, text=label, command=cmd).grid(row=i, column=3 + j, padx=(0, P(4)), pady=P(2))
        ttk.Label(box, text=f"Pressing the {WINDOW_SLOT} slot's key twice quickly also opens this window.",
                  style="Dim.TLabel").pack(anchor="w", pady=(P(8), 0))

        def reset():
            if messagebox.askyesno("Keybinds", "Put every keybind back to the defaults (F13-F22, F23)?", parent=win):
                s["keys"] = copy.deepcopy(DEFAULT_KEYS)
                save()
                redraw()

        ttk.Button(box, text="Reset to defaults", command=reset).pack(anchor="w", pady=(P(8), 0))
        redraw()

    ttk.Button(foot, text="Keybinds...", command=open_keybinds).pack(side="right")

    # ---- Study window: the Pomodoro timer and study backgrounds (study.py, settings in study.json) --------
    study_window = []
    ROW_NAMES = {"number": "Number row (1-0)", "f_row": "F-row", "spacebar": "Spacebar row"}

    def open_study():
        if study_window and study_window[0].winfo_exists():
            study_window[0].deiconify()
            study_window[0].lift()
            return
        cfg = study.load_config(os.path.join(HERE, "study.json"))
        pom, amb, warm = cfg["pomodoro"], cfg["ambient"], cfg["auto_warm"]

        def save_cfg():                         # Ripple reloads study.json as soon as it changes
            path = os.path.join(HERE, "study.json")
            try:
                with open(path + ".tmp", "w", encoding="utf-8") as f:
                    json.dump(cfg, f, indent=2)
                os.replace(path + ".tmp", path)
            except OSError:
                pass

        def send(cmd, **args):
            engine.study_queue.put((cmd, args))

        win = tk.Toplevel(root, bg=PANEL)
        win.title("Study")
        win.resizable(False, False)
        study_window[:] = [win]
        box = ttk.Frame(win, style="Panel.TFrame", padding=P(16))
        box.pack(fill="both")
        ttk.Label(box, text="Study", style="Head.TLabel").pack(anchor="w")
        state = ttk.Label(box, style="Dim.TLabel")
        state.pack(anchor="w")
        cols = ttk.Frame(box, style="Panel.TFrame")
        cols.pack(fill="x", pady=(P(6), 0))
        left = ttk.Frame(cols, style="Panel.TFrame")
        left.pack(side="left", fill="y")
        right = ttk.Frame(cols, style="Panel.TFrame")
        right.pack(side="left", fill="y", padx=(P(28), 0))

        def number(parent, text, d, key, lo, hi, step=1, fmt="{:g}"):
            """A labelled spin box bound to d[key]; saves when changed."""
            row = ttk.Frame(parent, style="Panel.TFrame")
            row.pack(fill="x", pady=P(2))
            ttk.Label(row, text=text).pack(side="left")
            var = tk.StringVar(value=fmt.format(d[key]))

            def commit(_e=None):
                try:
                    v = min(hi, max(lo, float(var.get())))
                except ValueError:
                    v = d[key]
                d[key] = v
                var.set(fmt.format(v))
                save_cfg()

            sp = ttk.Spinbox(row, from_=lo, to=hi, increment=step, textvariable=var, width=6, command=commit)
            sp.bind("<Return>", commit)
            sp.bind("<FocusOut>", commit)
            sp.pack(side="right")

        def scale(parent, text, d, key, lo, hi, fmt, factor=1.0):
            """A labelled slider bound to d[key] (shown as d[key] * factor); saves on release."""
            frame = ttk.Frame(parent, style="Panel.TFrame")
            frame.pack(fill="x", pady=(P(4), P(2)))
            top = ttk.Frame(frame, style="Panel.TFrame")
            top.pack(fill="x")
            ttk.Label(top, text=text).pack(side="left")
            value = ttk.Label(top, style="Dim.TLabel")
            value.pack(side="right")

            def moved(v):
                d[key] = round(float(v) / factor, 3)
                value.config(text=fmt.format(round(float(v))))

            sc = ttk.Scale(frame, from_=lo, to=hi, orient="horizontal", command=moved, length=P(260))
            sc.set(d[key] * factor)
            sc.bind("<ButtonRelease-1>", lambda _e: save_cfg())
            sc.pack(fill="x")
            value.config(text=fmt.format(round(d[key] * factor)))
            return sc

        def check(parent, text, d, key):
            var = tk.BooleanVar(value=d[key])
            ttk.Checkbutton(parent, text=text, variable=var,
                            command=lambda: (d.__setitem__(key, var.get()), save_cfg())).pack(anchor="w", pady=P(2))

        # Pomodoro
        section(left, "Pomodoro")
        buttons = ttk.Frame(left, style="Panel.TFrame")
        buttons.pack(anchor="w", pady=(0, P(4)))
        go = ttk.Button(buttons, text="Start", command=lambda: send("pomodoro toggle"))
        go.pack(side="left")
        ttk.Button(buttons, text="Skip", command=lambda: send("pomodoro skip")).pack(side="left", padx=P(6))
        ttk.Button(buttons, text="Stop timer", command=lambda: send("pomodoro stop")).pack(side="left")
        number(left, "Focus (minutes)", pom, "focus_minutes", 1, 180)
        number(left, "Short break (minutes)", pom, "short_break_minutes", 1, 60)
        number(left, "Long break (minutes)", pom, "long_break_minutes", 1, 90)
        number(left, "Sessions before a long break", pom, "sessions_before_long_break", 1, 12)
        row = ttk.Frame(left, style="Panel.TFrame")
        row.pack(fill="x", pady=P(2))
        ttk.Label(row, text="Progress bar").pack(side="left")
        bar_var = tk.StringVar(value=ROW_NAMES.get(pom["progress_row"], ROW_NAMES["number"]))
        bar_box = ttk.Combobox(row, textvariable=bar_var, values=list(ROW_NAMES.values()), state="readonly", width=17)
        bar_box.pack(side="right")
        bar_box.bind("<<ComboboxSelected>>", lambda _e: (pom.__setitem__(
            "progress_row", next(k for k, v in ROW_NAMES.items() if v == bar_var.get())), save_cfg()))
        scale(left, "Timer brightness", pom, "brightness", 5, 100, "{}%", 100)
        colors = ttk.Frame(left, style="Panel.TFrame")
        colors.pack(anchor="w", pady=(P(6), P(2)))
        for key, text in (("focus", "Focus"), ("break", "Break"), ("long_break", "Long break"), ("counter", "Counter")):
            cell = ttk.Frame(colors, style="Panel.TFrame")
            cell.pack(side="left", padx=(0, P(10)))
            c = chip(cell, 26)

            def choose(key=key, c=c):
                col = colorchooser.askcolor(pom["colors"][key], title=f"{key.replace('_', ' ')} color", parent=win)[1]
                if col:
                    pom["colors"][key] = col
                    paint_chip(c, col, col)
                    save_cfg()

            c.bind("<Button-1>", lambda _e, f=choose: f())
            c.configure(cursor="hand2")
            paint_chip(c, pom["colors"][key], pom["colors"][key])
            c.pack()
            ttk.Label(cell, text=text, style="Dim.TLabel").pack()
        check(left, "Start the next phase by itself", pom, "auto_start_next")
        check(left, "Focus mode (dim keys outside the typing area)", pom, "focus_mode")
        check(left, "Breathe the last key in the final minute", pom, "warning")

        # Background
        section(right, "Background")
        names = list(amb["presets"])
        pick = tk.StringVar(value=engine.study.ambient or amb["default"])
        row = ttk.Frame(right, style="Panel.TFrame")
        row.pack(fill="x", pady=P(2))
        preset_box = ttk.Combobox(row, textvariable=pick, values=names, state="readonly", width=16)
        preset_box.pack(side="left")
        ttk.Button(row, text="Show", command=lambda: send(f"ambient {pick.get()}")).pack(side="left", padx=P(6))
        ttk.Button(row, text="Off", command=lambda: send("ambient off")).pack(side="left")
        tune = ttk.Frame(right, style="Panel.TFrame")
        tune.pack(fill="x")

        def show_tuning(_e=None):               # speed and brightness of the chosen preset
            for w in tune.winfo_children():
                w.destroy()
            p = amb["presets"][pick.get()]
            scale(tune, f"{pick.get()}: speed", p, "speed", 20, 300, "{}%", 100)
            scale(tune, f"{pick.get()}: brightness", p, "brightness", 5, 100, "{}%", 100)

        preset_box.bind("<<ComboboxSelected>>", lambda _e: (show_tuning(), send(f"ambient {pick.get()}")
                                                            if engine.study.ambient else None))
        show_tuning()
        ttk.Button(right, text="Use as the default background",
                   command=lambda: (amb.__setitem__("default", pick.get()), save_cfg())).pack(anchor="w", pady=P(4))
        row = ttk.Frame(right, style="Panel.TFrame")
        row.pack(fill="x", pady=P(2))
        ttk.Label(row, text="Behind the timer").pack(side="left")
        under = tk.StringVar(value=pom["background"])
        under_box = ttk.Combobox(row, textvariable=under, values=["none"] + names, state="readonly", width=14)
        under_box.pack(side="right")
        under_box.bind("<<ComboboxSelected>>", lambda _e: (pom.__setitem__("background", under.get()), save_cfg()))
        check(right, "Keep typing effects while studying", cfg, "typing_effects_while_studying")

        section(right, "Evenings")
        check(right, "Auto warm: warmer and dimmer in the evening", warm, "enabled")
        row = ttk.Frame(right, style="Panel.TFrame")
        row.pack(fill="x", pady=P(2))
        ttk.Label(row, text="From").pack(side="left")
        times = {}
        for key in ("start", "end"):
            var = tk.StringVar(value=warm[key])
            e = ttk.Entry(row, textvariable=var, width=6)

            def commit(_e=None, key=key, var=var):
                v = var.get().strip()
                ok = re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", v)
                warm[key] = v if ok else warm[key]
                var.set(warm[key])
                save_cfg()

            e.bind("<Return>", commit)
            e.bind("<FocusOut>", commit)
            e.pack(side="left", padx=P(6))
            times[key] = e
            if key == "start":
                ttk.Label(row, text="to").pack(side="left")

        ttk.Button(box, text="Stop all study lighting", command=lambda: send("stop")).pack(anchor="e", pady=(P(12), 0))

        def tick():                              # live status and the Start / Pause / Resume label
            if not win.winfo_exists():
                return
            st = engine.study.status()
            text = engine.study.status_text().replace("Studying: ", "") or "Not running"
            state.config(text=text)
            go.config(text="Start" if not st["phase"] else "Resume" if st["paused"] else "Pause")
            win.after(500, tick)

        tick()

    ttk.Button(foot, text="Study...", command=open_study).pack(side="right", padx=(0, P(6)))

    def refresh_mode():
        m = s["mode"]
        text = {"ripple": "Ripple has the lights", "native": "Chroma Studio has the lights"}.get(
            m, f"Archived music mode: {dict(ARCHIVED_MODES).get(m, m)}")
        mode_label.config(text=text)
        studio.config(text="Take the lights back" if m == "native" else "Give lights to Chroma Studio",
                      style="Accent.TButton" if m == "native" else "TButton")

    def refresh():
        """Show the active key's settings in every control."""
        name = s["active"]
        head_label.config(text=f"{name}  ·  {names[name]}")
        paint_chip(big, s["color"], s["bg"], s["random"])
        paint_chip(bg_chip, s["bg"], s["bg"])
        paint_chip(bar_chip, s["eq_bar_color"], s["eq_bar_color"])
        preset_box["values"] = sorted(s["presets"])
        for key, var in checks.items():
            var.set(s[key])
        for key, sl in slot_sliders.items():
            sl.set(s[key])
        mouse_box.state(["!disabled"] if s["waves"] else ["disabled"])
        for k, b in effect_buttons.items():
            b.configure(style="SegOn.TButton" if s["effect"] == k else "Seg.TButton")
        for k, b in style_buttons.items():
            b.configure(style="SegOn.TButton" if s["eq_style"] == k else "Seg.TButton")
        style_note.config(text={
            "v1": "One big white flash when the music drops after a quiet part.",
            "v2": "Flashes on big hits and drops, with a shockwave; bass notes and kicks light up "
                  "patterns that change every 8 beats.",
            "v3": "The actual notes, one per column, low to high, around the melody. The main note "
                  "is the one tall column; other notes are short markers.",
            "v4": "v3's notes with v2's flashes. When a moment of the song comes back, it flashes "
                  "the same way as last time.",
            "v5": "v4 plus a pulse locked to the main drum beat, and the frequency bars dimly underneath "
                  "the notes."}[s["eq_style"]])
        study_bg_box["values"] = ["(default)"] + list(engine.study.cfg["ambient"]["presets"])
        study_bg.set(s["study_preset"] or "(default)")
        study_note.config(text="On for this key: switching away pauses the timer, coming back resumes it."
                          if s["effect"] == "study" else "Off for this key: choose Study at the top right to use it.")
        eq_note.config(text="On for this key." if s["effect"] == "equalizer" else
                       "Off for this key: choose Equalizer at the top right to use it.")
        if swap_var.get() in ("", name):
            swap_var.set(next(n for n in SLOT_COLORS if n != name))
        for n in rows:
            paint_row(n)
        refresh_mode()

    # ---- running ---------------------------------------------------------------
    def tick():
        st_text = engine.status
        if st_text.startswith("listening"):
            st_text = "Running  ·  listening to your audio"
        status.config(text="Running  ·  typing is hidden" if engine.private else st_text)
        if private.get() != engine.private:
            private.set(engine.private)
        if engine.master_moved:
            engine.master_moved = False
            master_slider.set(s["master"])
            save()
        while not engine.actions.empty():
            use_slot(engine.actions.get())
        while not tray_actions.empty():
            choice = tray_actions.get()
            if choice == "quit":
                close()
                return
            if choice == "show":
                engine.show_window.set()
            elif choice == "private":
                engine.private = not engine.private
            else:
                set_mode(choice)
        if kernel.WaitForSingleObject(quit_event, 0) == 0:
            close()
            return
        if kernel.WaitForSingleObject(shown_event, 0) == 0:
            engine.show_window.set()
        if engine.show_window.is_set():
            engine.show_window.clear()
            root.deiconify()
            root.lift()
            root.attributes("-topmost", True)
            root.after(300, lambda: root.attributes("-topmost", False))
        root.after(100, tick)

    def close():
        save()
        engine.stop_flag.set()
        engine.join(4)
        icon.close()
        root.destroy()

    def hide():
        save()
        if icon.added:
            root.withdraw()
        else:
            root.iconify()                    # no tray icon: stay reachable on the taskbar

    import tray
    tray_actions = queue.SimpleQueue()
    icon = tray.Tray([*MAIN_MODES, None, ("private", "Hide typing on/off"), ("show", "Open window"), ("quit", "Quit")],
                     tray_actions, lambda: s["mode"])
    icon.start()
    kernel = ctypes.WinDLL("kernel32")
    shown_event, quit_event = named_event("RazerRippleShow"), named_event("RazerRippleQuit")
    root.protocol("WM_DELETE_WINDOW", hide)
    refresh()
    engine.start()
    if "--minimized" in sys.argv:
        root.withdraw()
        root.after(1500, hide)                # falls back to the taskbar without a tray icon
    tick()
    root.mainloop()

if __name__ == "__main__":
    if already_running():
        if "--quit" in sys.argv:
            signal("RazerRippleQuit")         # closes the Razer session properly, unlike killing it
        elif "--minimized" not in sys.argv:
            signal("RazerRippleShow")
    elif "--quit" not in sys.argv:
        main()
