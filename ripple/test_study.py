"""Checks for study.py without the keyboard: python test_study.py
Every preset is checked for being dim and slow (no flashing), and a full Pomodoro cycle is run with
short test durations in simulated time."""
import json
import os
import sys
import tempfile

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import study  # noqa: E402

failures = 0


def check(name, ok, detail=""):
    global failures
    failures += not ok
    print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))


def lum(f):
    return f @ np.array([0.2126, 0.7152, 0.0722])


def flashes_per_second(series, fps, step=25.5):
    """Photosensitivity-style flash count: a swing of >= 10% of full brightness (25.5/255) one way and
    back the other. Returns the most flashes seen within any 1-second window."""
    turns = []
    direction, anchor = 0, series[0]
    for i, v in enumerate(series):
        if direction >= 0 and v <= anchor - step:
            turns.append(i); direction, anchor = -1, v
        elif direction <= 0 and v >= anchor + step:
            turns.append(i); direction, anchor = 1, v
        elif (direction > 0 and v > anchor) or (direction < 0 and v < anchor):
            anchor = v
    best = 0
    for a in range(len(turns)):
        n = sum(1 for b in turns[a:] if b - turns[a] < fps)              # turns within the next second
        best = max(best, n // 2)
    return best


def presets():
    with tempfile.TemporaryDirectory() as d:
        s = study.Study(d)
        fps = 30
        for name in s.cfg["ambient"]["presets"]:
            s.command(f"ambient {name}", now=0.0)
            frames = np.array([s.frame(i / fps) for i in range(120 * fps)])
            L = lum(frames)                                             # (frames, rows, cols)
            peak = float(frames.max())
            third = int(fps / 3)
            fast = float(np.abs(L[third:] - L[:-third]).max())          # biggest change within 1/3 s
            fl = max(flashes_per_second(L[:, r, c], fps) for r in range(6) for c in range(1, 18))
            check(f"preset {name}: dim, slow, no flashing", peak <= 110 and fast <= 25.5 and fl == 0,
                  f"brightest key {peak:.0f}/255, biggest change in 1/3 s {fast:.1f}, flashes/s {fl}")


def pomodoro_cycle():
    with tempfile.TemporaryDirectory() as d:
        cfg = study.load_config(os.path.join(d, "study.json"))
        cfg["pomodoro"].update(focus_minutes=0.5, short_break_minutes=1 / 6, long_break_minutes=0.25,
                               background="none")                 # dark under the timer, so lit keys are the timer's
        with open(os.path.join(d, "study.json"), "w") as f:
            json.dump(cfg, f)
        s = study.Study(d)
        t = 1000.0
        s.command("pomodoro start", now=t)
        phases, done = [], []
        bars = {}
        for i in range(int(200 / 0.1)):                                 # 200 s of simulated time
            now = t + i * 0.1
            s.poll(now)
            img = s.frame(now)
            if not phases or phases[-1][0] != s.timer.phase:
                phases.append((s.timer.phase, round(now - t, 1)))
            done.append(s.timer.done_today)
            bar = [lum(img[c]) for c in study.ROW_CELLS["number"]]
            bars[round(now - t, 1)] = sum(1 for v in bar if v > 5)
        seq = [p for p, _ in phases]
        check("cycle: focus, break x3, then a long break after 4 sessions",
              seq[:9] == ["focus", "break", "focus", "break", "focus", "break", "focus", "long_break", "focus"],
              f"{phases[:9]}")
        check("4 finished sessions counted", max(done) >= 4, f"done today {max(done)}")
        check("focus bar: all 10 lit at the start, fewer as time runs out",
              bars[1.0] == 10 and bars[16.0] in (4, 5, 6) and bars[29.0] <= 1,
              f"lit at 1 s {bars[1.0]}, 16 s {bars[16.0]}, 29 s {bars[29.0]}")
        b0 = phases[1][1]
        check("break bar refills (checked after the 4.5 s cue)", bars[round(b0 + 5, 1)] in (5, 6)
              and bars[round(b0 + 9.5, 1)] >= 9,
              f"lit 5 s into a 10 s break {bars[round(b0 + 5, 1)]}, 9.5 s in {bars[round(b0 + 9.5, 1)]}")
        # counter on the F-keys
        img = s.frame(t + 199.9)
        f_lit = sum(1 for c in study.F_KEYS if lum(img[c]) > 5)
        check("session counter: one F-key per finished Pomodoro", f_lit == min(12, s.timer.done_today),
              f"F-keys lit {f_lit}, done {s.timer.done_today}")


def controls():
    with tempfile.TemporaryDirectory() as d:
        s = study.Study(d)
        t = 0.0
        s.command("pomodoro start", now=t)
        s.poll(t + 60)
        s.command("pomodoro pause", now=t + 60)
        s.poll(t + 600)
        check("pause freezes the timer", abs(s.timer.remaining(t + 600, s.cfg) - (25 * 60 - 60)) < 0.5,
              f"remaining {s.timer.remaining(t + 600, s.cfg):.0f} s")
        s.command("pomodoro resume", now=t + 600)
        s.poll(t + 660)
        check("resume continues", abs(s.timer.remaining(t + 660, s.cfg) - (25 * 60 - 120)) < 0.5)
        s.command("pomodoro skip", now=t + 700)
        check("skip moves to the break without counting the session",
              s.timer.phase == "break" and s.timer.done_today == 0)
        s.command("ambient ocean", now=t + 700)
        s.command("pomodoro stop", now=t + 710)
        check("stopping the timer keeps the ambient effect", s.timer.phase is None and s.ambient == "ocean")
        s.command("stop", now=t + 720)
        check("stop turns everything off (Ripple's own lighting comes back)", not s.active())
        # warning: the last bar key breathes in the final minute
        s.command("pomodoro start", now=0.0)
        vals = [lum(s.frame(25 * 60 - 30 + k * 0.5)[study.ROW_CELLS["number"][0]]) for k in range(16)]
        check("1-minute warning: the last key breathes slowly", max(vals) - min(vals) > 2 and max(vals) > 0,
              f"its brightness ranges {min(vals):.1f}-{max(vals):.1f}")
        # the gentle cue is gentle
        s.command("stop", now=0.0)


def options():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "study.json")
        cfg = study.load_config(path)
        cfg["pomodoro"].update(progress_row="f_row", focus_mode=True, background="none")
        cfg["pomodoro"]["colors"]["focus"] = "not a color"
        cfg["auto_warm"].update(enabled=True, start="00:00", end="23:59", ramp_minutes=1)
        with open(path, "w") as f:
            json.dump(cfg, f)
        s = study.Study(d)
        check("a bad color falls back to the default", s.cfg["pomodoro"]["colors"]["focus"] == "#ff9a3c")
        s.timer.done_today = 3
        s.command("pomodoro start", now=0.0)
        img = s.frame(6.0)                                          # after the 4.5 s start cue
        check("bar on the F-row, counter moves to the number row",
              lum(img[study.F_KEYS[0]]) > 5 and sum(lum(img[c]) > 5 for c in study.ROW_CELLS["number"]) == 3)
        s.cfg["pomodoro"]["background"] = "late_night"
        img2 = s.frame(6.0)
        check("focus mode dims keys outside the typing area",
              lum(img2[(1, 16)]) < 0.5 * lum(img2[(1, 13)]),
              f"nav key {lum(img2[(1, 16)]):.1f} vs typing key {lum(img2[(1, 13)]):.1f}")
        w = study.warmth(s.cfg, 1e9)
        a = study.warm(np.full((6, 22, 3), 100.0), 1.0, s.cfg)
        check("auto warm: warmer (less blue) and dimmer", a[0, 0, 2] < a[0, 0, 0] < 100, f"warmth now {w:.2f}")
        cfg2 = dict(cfg, ambient={"presets": {"forest": {"type": "aurora", "colors": ["#0f8f40", "#2a6a30"],
                                                         "speed": 0.5, "brightness": 0.2}}})
        with open(path, "w") as f:
            json.dump(cfg2, f)
        s2 = study.Study(d)
        s2.command("ambient forest", now=0.0)
        check("your own preset in study.json works", s2.ambient == "forest" and s2.frame(1.0).max() > 0)


def study_key():
    with tempfile.TemporaryDirectory() as d:
        s = study.Study(d)
        s.study_key(True, "rain", False, now=0.0)
        img_rain = s.frame(1.0)
        check("a Study key shows study lighting with its background", s.active() and s.timer.phase is None
              and img_rain[..., 2].mean() > img_rain[..., 0].mean())
        s.study_key(False, now=2.0)
        check("switching to another key turns it off", not s.active())
        s.study_key(True, "not a preset", True, now=10.0)
        check("an unknown background falls back to the default, and the timer starts",
              s.active() and s.timer.phase == "focus" and s.frame(11.0).max() > 0)
        s.study_key(False, now=70.0)
        check("switching away pauses the timer and shows your normal lighting",
              s.timer.paused_at is not None and not s.active())
        s.study_key(True, "", True, now=500.0)
        left = s.timer.remaining(560.0, s.cfg)
        check("switching back resumes where it left off", s.timer.paused_at is None and abs(left - (25 * 60 - 120)) < 0.5,
              f"{left:.0f} s left")
        s.command("pomodoro pause", now=600.0)
        s.study_key(False, now=610.0)
        s.study_key(True, "", True, now=620.0)
        check("a timer you paused yourself stays paused", s.timer.paused_at is not None)


if __name__ == "__main__":
    study_key()
    presets()
    pomodoro_cycle()
    controls()
    options()
    print("failures:", failures)
    sys.exit(1 if failures else 0)
