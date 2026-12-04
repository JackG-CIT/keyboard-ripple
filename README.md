# keyboard-ripple

**Ripple** is a lighting app for Razer keyboards: every key you press sends a wave of light across the
keyboard, and you get 10 color slots you can switch between with a key press.

Made for the BlackWidow V4 Low-profile TKL. Other Razer keyboards with per-key lighting should work too.
**Not made by or affiliated with Razer**; it uses Razer's public Chroma SDK, which Synapse already runs.

![Ripple's window](docs/window.png)

Looking for the music equalizer or the Spotify volume-roller controls? They're optional and live in
**[EXTRAS.md](EXTRAS.md)**.

---

## Contents
1. [What it does](#what-it-does)
2. [Setup](#setup)
3. [Using Ripple](#using-ripple)
4. [Keybinds](#keybinds)
5. [Study lighting](#study-lighting)
6. [Troubleshooting](#troubleshooting)

---

## What it does
- **Waves:** each key press sends a ripple across the keyboard, brightest where you pressed.
- **Keys stay lit:** pressed keys glow for a while after, with a limit on how many glow at once.
- **10 slots:** red, orange, yellow, green, blue, indigo, violet, random, and two custom. Each one keeps
  its own colors and wave settings, and you switch between them with a keybind.
- **Hide typing:** one click turns off everything that reacts to your keys, so nobody can read a
  password off your keyboard.
- **Overall brightness** for everything at once.

---

## Setup
About 5 minutes.

### 1. Razer Synapse
1. Install [Razer Synapse](https://www.razer.com/synapse-4) if you don't have it, and make sure it
   sees your keyboard.
2. In Synapse, open the **Chroma** section and turn on **Chroma Apps** (sometimes called *Connect*).
   Ripple can't control the lights without it.

### 2. Python
1. Install **Python 3.10 or newer** from [python.org](https://www.python.org/downloads/).
   On the first install screen, **tick "Add python.exe to PATH"**.
2. Download this repo: the green **Code** button > **Download ZIP**, then unzip it somewhere you'll keep it,
   such as `Documents\keyboard-ripple`.
3. Open PowerShell in that folder (in File Explorer, click the address bar, type `powershell`, press Enter) and run:
   ```
   pip install -r ripple/requirements.txt
   ```

### 3. First run
Double-click **`ripple/ripple.pyw`**. Ripple's window opens, a tray icon appears near the clock, and
your keys should start making waves. If not, see [Troubleshooting](#troubleshooting).

### 4. Start with Windows (optional)
In the same PowerShell window:
```
powershell -ExecutionPolicy Bypass -File ripple/start-with-windows.ps1
```
Ripple will then start hidden in the tray when you sign in. Add `-Remove` to the end to undo it.

---

## Using Ripple

### The window
| Part | What it's for |
|---|---|
| **Top bar** | Status, **Overall brightness** (all slots), and **Hide typing** |
| **Keys** (left) | Your 10 slots. Click one to use it and edit it. **EQ** / **Study** show which keys use those. |
| **Editor** (right) | Settings for the selected slot only, all on one page in three columns |
| **Bottom** | **Keybinds…**, **Archived music modes…**, and **Give lights to Chroma Studio** |

Closing the window hides it in the tray. To open it again, double-click the tray icon, or press the
**F7** slot's keybind twice quickly. To quit, right-click the tray icon > **Quit**.

### Editing a slot
Pick a slot on the left. Its settings fill the rest of the window in three columns: **look**,
**typing** and **equalizer**. Every change applies at once and is saved automatically.

**Look** (left column)
- **Color schemes:** one click sets a wave color and a background that go together: Deep sea, Treasure,
  Cursed, Blood moon, Synthwave, Ice and Christmas.
- **Wave color:** click a color dot, **Custom color…**, or the big circle at the top. **Random color on
  every press** gives each key press its own color.
- **Background:** the color of keys you're not pressing. **Match wave color** picks a dim version of the wave color.
- **Background brightness:** lower makes the waves stand out more.
- **Wave strength:** how bright waves stay as they travel.
- **Wave boost:** makes the front of each wave whiter, which helps dark colors like blue.

**Waves when you type** (middle column)
- **Send waves:** turn off to have only the pressed key light up.
- **Mouse clicks send a wave too:** a wave comes from the side of the keyboard when you click.
- **Speed:** how fast waves travel. Slower waves are easier to see.
- **Reach:** how far they go before fading out.
- **Thickness:** how wide the wave front is.

**Keys that stay lit** (middle column)
- **Stay lit for:** how long a pressed key keeps glowing.
- **Most keys lit at once:** older keys fade out when newer ones go past this. 0 turns it off.

**Equalizer** (right column): optional music bars. See [EXTRAS.md](EXTRAS.md#equalizer).

### Organizing slots
- **Move to [F#] > Swap** trades every setting between the current slot and another one. Use it to put
  your favorite look on an easier key.
- **Copy options to all** copies this slot's wave, lit-key and brightness settings to every slot.
  Each slot keeps its own colors.
- **Reset key** puts this slot back to its defaults.

### Saved setups
Under the key tools: **Save this key as…** stores everything about the selected key (colors, effect, every option) under a name. Pick one from the list and **Load into this key** to put it on whichever key you have selected. Keep as many as you like and only put them on keys when you want them.

### Hide typing
Tick **Hide typing** in the top bar, or use **Hide typing on/off** in the tray menu. Everything that
reacts to keys stops, and **Esc** glows white so you know it's on. Untick it when you're done. It always
starts off when Ripple starts.

### Chroma Studio
**Give lights to Chroma Studio** hands the keyboard back to your normal Synapse lighting until you
click **Take the lights back** or switch slots.

---

## Keybinds
Click **Keybinds…** at the bottom of the window.

![Keybinds window](docs/keybinds.png)

| Button | Does |
|---|---|
| **Change** | Click it, then press the key or combo you want, like `Ctrl+Alt+1`. Esc cancels. |
| **Add** | Adds another key for the same action, keeping the existing one. |
| **Clear** | Removes all keys from that action. |
| **Reset to defaults** | Puts every keybind back. |

- **One key, one action:** if you bind a key that's already used, it moves to the new action.
- **Modifiers must match exactly:** `Ctrl+1` won't fire while Shift is also held, and plain `1` won't fire it.
- **Avoid typing keys:** a bound key does its action instead of a wave, so pick keys you don't type
  with, or add Ctrl/Alt.
- **Opening the window:** pressing the **F7** slot's key twice quickly opens it, or give **Open this
  window** its own key.

### Easy option: Ctrl+Alt + number
If you don't want to touch Synapse, bind each slot to **Ctrl+Alt+1** through **Ctrl+Alt+0**. It works
on any keyboard, including ones without F-keys.

### Using your F1–F10 keys
The defaults expect **F13–F22**. Most keyboards don't have those keys, which is the point: you remap
your F-keys in Synapse to send them, and Fn + F-key still gives you normal F1–F10.

In Synapse, open your keyboard > **Customize**, select the **Standard** layer, then for each key:
click it > **Keyboard Function** > **Function** > pick the key below > **Save**.

| Your key | Send | Your key | Send |
|---|---|---|---|
| F1 | F13 | F6 | F18 |
| F2 | F14 | F7 | F19 |
| F3 | F15 | F8 | F20 |
| F4 | F16 | F9 | F21 |
| F5 | F17 | F10 | F22 |

On some laptops (Acer, for example), **F15 toggles the laptop's microphone**. If F3 does that, have it
send **F24** instead. Ripple already listens for both.

You can mix: remap some keys in Synapse and set others in the Keybinds window.

---

## Study lighting
A **Pomodoro timer** on the keyboard and **slow, dim backgrounds** for studying. It's part of Ripple, so there's
nothing extra to install: if Ripple runs, this runs. While it's on, Ripple's typing effects pause (nothing fast or
flashing) and it uses very little CPU (about 6% of one core on my PC).

### Starting it
**Easiest:** click **Study…** at the bottom of Ripple's window. It has the timer buttons (Start/Pause/Resume, Skip, Stop timer) with a live countdown, every timer setting, the background picker with its speed and brightness, and the evening auto-warm times. Changes save to `study.json`.

**On an F-key:** pick a key, click **Study** at the top right (next to Ripple / Equalizer), and choose its **Background** in the **Study key** section. Pressing that key shows the study lighting; tick **Start the Pomodoro when this key is chosen** to start the timer too. Switching to another key pauses the timer and brings your normal lighting back; switching back resumes it. Use **Move to › Swap** to put it on whichever F-key you like.

Or from the command line, in the `ripple` folder (in PowerShell, put `.\` in front, e.g. `.\pomodoro start`):

| Command | Does |
|---|---|
| `pomodoro start` / `pause` / `resume` / `skip` / `stop` | the timer. `skip` jumps to the next phase (a skipped focus session isn't counted) |
| `ambient ocean` (or any preset), `ambient next`, `ambient off`, `ambient list` | the background |
| `stop` | timer and background off: your normal Ripple lighting comes back |

If Ripple isn't running, these start it. Try settings without editing the config:
`pomodoro start --focus 50 --short 10 --long 20 --every 4` (minutes) or `ambient rain --speed 0.6 --brightness 0.2`.
`py -3 study.py status` shows where the timer is; the Ripple window's status line shows it too.

**Hotkeys** (change them in **Keybinds…**): **Ctrl+Alt+P** start/pause/resume, **Ctrl+Alt+N** skip,
**Ctrl+Alt+B** next background, **Ctrl+Alt+X** stop.

### What the timer shows
- **Focus:** the number row (`1`–`0`) starts lit in a soft warm color and goes out key by key. In the last minute the
  last lit key slowly breathes.
- **Break:** a gentle cue (three slow, soft swells, no flashing), then the bar refills in calm teal as the break goes
  on. Every 4th break is a **long break** in blue.
- **Counter:** one F-key lights for each Pomodoro finished today (F1–F12; it resets at midnight).
- **Paused:** the bar stays on, dimmer.
- The rest of the keyboard keeps the background effect (the timer's default background is `late_night`).

### The backgrounds
`breathing`, `ocean`, `fireplace`, `aurora`, `sunset`, `starfield`, `rain`, `lofi`, `library`, `late_night`.
All are slow and dim; each has its own speed and brightness.

### Settings: `ripple/study.json`
Edit and save; Ripple picks up the change within a second. Delete the file to get the defaults back.

| Setting | Default | |
|---|---|---|
| `pomodoro.focus_minutes` / `short_break_minutes` / `long_break_minutes` | 25 / 5 / 15 | |
| `pomodoro.sessions_before_long_break` | 4 | |
| `pomodoro.auto_start_next` | true | false = wait for `start` before each phase |
| `pomodoro.progress_row` | `"number"` | or `"f_row"` / `"spacebar"` (see below) |
| `pomodoro.brightness` | 0.3 | 0–1 |
| `pomodoro.colors` | focus `#ff9a3c`, break `#22d3a6`, long break `#4a8cff`, counter `#ffd27a` | |
| `pomodoro.focus_mode` / `focus_mode_dim` | false / 0.25 | dims keys outside the typing area while focusing |
| `pomodoro.warning` / `warning_seconds` | true / 60 | the breathing last key |
| `pomodoro.background` | `"late_night"` | background under the timer when none is running; `"none"` = your normal lighting |
| `ambient.default` | `"ocean"` | what `ambient` and Ctrl+Alt+B start with |
| `ambient.presets.<name>.speed` / `brightness` | 1.0 / ~0.3 | per preset |
| `auto_warm.enabled` | false | evenings: shifts everything warmer and dimmer |
| `auto_warm.start` / `end` / `ramp_minutes` | `"21:00"` / `"07:00"` / 30 | fades in after start, out after end |
| `auto_warm.strength` / `dim` | 0.6 / 0.4 | how much warmer / dimmer at full |
| `typing_effects_while_studying` | false | true = keep the typing waves on |

**Progress row notes:** with `"f_row"`, the counter moves to the number row (the F-keys can't be both). The spacebar row
only has 7 keys (Ctrl, Win, Alt, Space, Alt, Menu, Ctrl), so the bar steps through those.

### Adding your own background
Add an entry under `ambient.presets`, reusing one of the effect types with your own colors:
```json
"forest": {"type": "aurora", "colors": ["#0f8f40", "#2a6a30", "#1a4a50"], "speed": 0.6, "brightness": 0.25}
```
Types: `breathing` (1 color), `wave` (2: rolls across), `flicker` (2: fireplace), `aurora` (2–4), `gradient` (2: left to
right), `static` (1, or 2 for a top-to-bottom fade), `stars` (2: background, star), `rain` (2: background, drop).
Then `ambient forest`. To make a brand-new kind of effect, add a function in `study.py` and list it in `EFFECTS`.

### Good to know
- It shows when **Ripple has the lights**. If you've given them to Chroma Studio, take them back first.
- Ripple's **Overall brightness** still applies on top.
- `python test_study.py` checks every preset for flashing and runs a full Pomodoro cycle in a few seconds.

## Troubleshooting

**No lights change at all**
- Is Synapse running, with **Chroma Apps** turned on?
- Does the footer say **Ripple has the lights**? If it says Chroma Studio, click **Take the lights back**.
- Other Chroma apps or games can take over the lights. Close them and switch slots.

**Keyboard lights frozen, but the mouse still reacts**
Razer's service stopped sending lights to the keyboard. Unplug the keyboard (or its wireless dongle),
wait 10 seconds, and plug it back in. This mostly happens when Ripple is killed instead of quit, so to
restart Ripple, run this from the `ripple` folder and then start it again:
```
pythonw ripple.pyw --quit
```

**My keybinds don't do anything**
- Check them in **Keybinds…**. If you remapped in Synapse, make sure you saved on the profile you're using.
- While an app running as administrator is in front, Windows hides your keys from normal apps.

**The window won't show**
It's in the tray (the **^** near the clock). Double-click the Ripple icon, or run `ripple.pyw` again,
which shows the window that's already running.

**Settings**
They're saved in `ripple/settings.json`. Delete it to start fresh.

---

Personal project, shared as is, with no warranty. I've only tested it on my own PC.
