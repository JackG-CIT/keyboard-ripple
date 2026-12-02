# keyboard-ripple

Two small Windows apps for a Razer keyboard. They were made for the **BlackWidow V4 Low-profile TKL**,
and other Razer keyboards with per-key lighting should mostly work too.

**Not made by or affiliated with Razer.** It uses Razer's public Chroma SDK, which Synapse already runs.

| App | What it does | Needs |
|---|---|---|
| [`ripple/`](ripple) | Lighting: waves out from every key you press, keys that stay lit, 10 color slots on F1–F10, a music equalizer with drop flashes | Razer Synapse with Chroma, Python 3 |
| [`rollerseek/`](rollerseek) | The volume roller does more: skip in Spotify, change only Spotify's volume, change Ripple's brightness, hide typing | A keyboard with a volume roller, Windows 10/11 |

You can use either one on its own.

---

## Ripple (lighting)

### Features
- **Waves:** each key press sends a ripple across the keyboard. Speed, reach, thickness and brightness are adjustable.
- **Keys stay lit:** pressed keys glow for a while, with a limit on how many glow at once.
- **10 slots on F1–F10:** red, orange, yellow, green, blue, indigo, violet, random, and two custom. Each key has its own colors and settings, and you can swap them around.
- **Equalizer:** 17 music bars, bass on the left. Drop mode dims quiet parts and flashes the keyboard when the music drops. It reacts to all sound on the PC.
- **Hide typing:** turns off everything that reacts to keys, so nobody can read a password off your keyboard.
- **Overall brightness** for all keys, with a 1–0 scale shown on the number row.

### Setup
1. In **Razer Synapse**, open the Chroma section and make sure **Chroma Apps** (Connect) is turned on.
2. Install Python 3.10 or newer from [python.org](https://www.python.org/downloads/), then run:
   ```
   pip install -r ripple/requirements.txt
   ```
3. Double-click `ripple/ripple.pyw`. A window and a tray icon appear.

### The F-key slots (optional)
Ripple listens for **F13–F22** so your normal F1–F10 keep working. In Synapse, on your keyboard's
**Standard** layer, set each key to **Keyboard Function > Function**:

| Key | Send | Key | Send |
|---|---|---|---|
| F1 | F13 | F6 | F18 |
| F2 | F14 | F7 | F19 (twice opens the window) |
| F3 | F24 (or F15) | F8 | F20 |
| F4 | F16 | F9 | F21 |
| F5 | F17 | F10 | F22 |

Fn + F1–F10 still sends the normal F-keys.

- **Why F3 sends F24:** some laptops (Acer, for one) treat F15 as their mic-mute key. If yours doesn't, F15 works too.
- **Without remapping:** you can still click a key in Ripple's window to use it.
- **PgUp:** mapping it to F23 copies the current screen to the clipboard.

### Start with Windows
In PowerShell, from the `ripple` folder:
```powershell
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\Ripple.lnk")
$s.TargetPath = (Get-Command pythonw).Source; $s.Arguments = "`"$PWD\ripple.pyw`" --minimized"; $s.Save()
```

### Tips
- **F7 twice** opens the window. Closing it hides it in the tray; use **Quit** from the tray icon to stop it.
- To restart Ripple, run `pythonw ripple.pyw --quit`, then start it again. Don't end it in Task Manager: Razer's service can stop sending lights to the keyboard if Ripple is killed. If that happens (mouse lights still react, keyboard frozen), unplug and replug the keyboard or its dongle.
- Settings are saved in `ripple/settings.json`.

---

## RollerSeek (volume roller)

| Roller | Does |
|---|---|
| Turn | System volume, as normal |
| **Left Ctrl** + turn | Skip 5 seconds back or forward in Spotify |
| **Left Shift** + turn | Spotify's own volume (shows a small popup) |
| **Left Ctrl + Left Shift** + turn | Ripple's overall brightness |
| **Left Ctrl + Left Shift** + press | Ripple's Hide typing on/off |

The modifier keys and step sizes can be changed in its tray icon's Settings.

### Setup
Nothing to install. It builds with the C# compiler that comes with Windows. In PowerShell:
```powershell
cd rollerseek
powershell -ExecutionPolicy Bypass -File install.ps1
& "$env:LOCALAPPDATA\Programs\RollerSeek\RollerSeek.exe"
```
It installs to `%LOCALAPPDATA%\Programs\RollerSeek` and starts with Windows. Remove it with
`install.ps1 -Uninstall`. Details are in [`rollerseek/README.md`](rollerseek/README.md).

### Things to know
- **Games with anti-cheat (Valorant/Vanguard and others):** RollerSeek uses a standard Windows keyboard hook. It doesn't touch the game or send fake key presses, but it's an unsigned program, and no anti-cheat vendor has approved it. Use it at your own risk, or untick **Enabled** in its tray menu before playing.
- **Antivirus:** some may flag a new, unsigned program that watches the keyboard. It only acts on the volume keys; check the source if you're unsure.
- **Windows running as admin:** while an administrator window is in front, Windows hides keys from normal programs, so the roller just changes volume.

---

## No warranty
Personal project, shared as is. I've tested it only on my own PC.
