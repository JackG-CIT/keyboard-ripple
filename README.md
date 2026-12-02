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
5. [Troubleshooting](#troubleshooting)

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
| **Keys** (left) | Your 10 slots. Click one to use it and edit it. **EQ** means it's set to the equalizer. |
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
