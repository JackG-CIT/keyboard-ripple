# Extras

Optional add-ons I set up for my own keyboard: music lighting, Spotify controls on the volume roller,
and a screenshot key. You don't need any of them for the main lighting in the [README](README.md).

1. [Equalizer](#equalizer) (in Ripple)
2. [Archived music modes](#archived-music-modes) (in Ripple)
3. [Screenshot key](#screenshot-key) (in Ripple)
4. [RollerSeek: Spotify controls on the volume roller](#rollerseek-spotify-controls-on-the-volume-roller) (separate app)

---

## Equalizer
Music bars across the keyboard: 17 columns, **bass on the left and treble on the right**, rising from
the bottom row in the slot's color, with a peak dot that falls back down.

**Drop mode** (on by default) dims the keyboard during quiet parts of a song and flashes it on the big
moments. Pausing and resuming never counts. There are two styles, picked per slot:

| Style | What flashes |
|---|---|
| **v2 Beats + patterns** (default) | Big hits flash, as strongly as they stand out from the rest of the song. A loud entrance after a quiet part is a **drop**: a full flash and a shockwave out from the middle. Bass notes and kicks light up patterns that change every 8 beats, and build-ups get brighter as they climb. |
| **v3 Notes** | The actual notes, **one per column, low on the left and high on the right**, covering the octave and a half around the melody (the view follows the melody; a note outside it shows an octave in). The **main note** (the melody) is one tall, solid column of the slot's color; other notes are short columns of 1 to 3 rows, always at least 2 rows below it. Notes stay solid through flashes and drops. |
| **v4 Notes + flash** | v3's notes, a faint **drum pulse** on each kick and snare while the drums are going in a loud part, and big white flashes saved for real big moments. Big flashes are judged against how loud the whole song gets, so getting louder after a quiet stretch doesn't flash if it's still a chill part. It remembers each moment of the song: when one comes back, it flashes the same way as last time. Notes are always drawn on top. |
| **v5 Beat + bars** | v4, but the drum pulse follows the **main beat**: it works out the tempo and where the beats fall, then pulses once per beat (fills, ghost notes and off-beat hits don't add pulses). The pulse takes v2's shapes, picked by what's happening: a **burst** from the middle just after a drop, a **rise** from the bottom during a build-up, a **sweep** across on a drum fill, and in the groove the **full board** every 4th beat with **left/right halves** between. **Drum pulse** sets its strength; v1/v2's frequency bars sit dimly **under the notes** (**Background bars** slider, optional **3rd color**). |
| **v1 Classic** | One big white flash when the music comes back in loud after a quieter stretch. Works for EDM; it tends to misfire on piano and other music with lots of natural loud/quiet swings. |

v2 and v3 compare each moment with the last 30 seconds of the song, so quiet songs, loud songs and a
second chorus all behave the same. They need about 4 seconds of a song before hit flashes start, and a
second of silence (the gap between songs) makes them start fresh for the next song.

**To use it:** pick a slot in Ripple, then click **Equalizer** at the top right of the editor. That
slot's keybind now turns the equalizer on, and the other slots stay normal. Settings are in the
right-hand column:
- **Sensitivity:** raise it if the bars are too short.
- **Chord hold:** steadier bars (v1 and v2). Each chord blooms in and holds, then clears when the next
  one comes in, instead of the bars jumping with every wobble.
- **Drop mode:** turn off for steady bars with no dimming or flashes.
- **Drop style:** v1 to v5, see above.
- **Repeated notes sink** (v3): a note struck over and over underneath a changing melody, like a repeating accompaniment, shrinks into the background and can't take the tall bar, so the melody stands out. When the repeated notes are the top line (like the start of Pirates), they are the tune and stay up. It recovers a few seconds after it stops repeating.
- **Melody only** (v3): just the main melody note as one tall column. No side notes, flashes or shockwave; the background stays.
- **Steadiness** (v3): higher is calmer, lower catches fast notes. 0% is usually best: the melody note already can't be stolen by harmony notes underneath it.
- **Auto mood** (v3, on by default): listens for drums and cymbals. Calm songs without them, like solo piano, get no flashes and notes that linger like a held piano note; songs with a beat get flashes and drops as normal. It changes over about 6 seconds, so a quiet bar in a loud song doesn't switch it.
- **Whites:** how white flashes, bar tops, peak dots and beats get. Lower it and they use the slot's
  color instead, which keeps colors vivid.
- **Bar color strength:** solid, fully saturated bars with hard tops and less dimming in quiet parts.
- **Max contrast:** one click for a black background, full-strength bars and full-white flashes.

For the most contrast, use red or blue on a black background (the Blood moon, Christmas or Deep sea
schemes with **Max contrast**): those colors use a single LED each, so they're the deepest the keyboard
can show.

Good to know:
- It listens to **everything your PC plays**, including games, Discord and videos, not just music.
  Nothing is recorded or saved.
- Typing still sends waves on top, if that slot has waves on.
- It reacts within about 10 to 20 ms of the sound, plus the time Synapse takes to update the keyboard.
- Songs with heavy bass light up the left side more, and bright songs the right side.

### Marking spots that look wrong
Press **Ctrl+Alt+M** while music is playing when the lights look wrong. Ripple saves the last 10 seconds of audio, plus what the equalizer showed, into `ripple/marks/`, and the **M** key flashes white (red if nothing was playing). Send me those files to tune against. Nothing is saved unless you press it. Change the key in **Keybinds…**.

## Archived music modes
Older, experimental modes, under **Archived music modes…** at the bottom of the window:

| Mode | What it does |
|---|---|
| F-row piano + ripple | The F-row lights up as one octave of a piano (F1 = C … F12 = B), following the melody |
| Audio reactive | The whole keyboard glows with loudness, in three colors |
| Glowing piano | Low notes on the left, high notes on the right, with chords |

Pick one in that window. Clicking or pressing any slot goes back to normal.

## Screenshot key
**Copy the screen to the clipboard** copies the monitor you're on, ready to paste. Its default key is
**F23**, so remap a spare key (I use **PgUp**) to F23 in Synapse, or set any key in **Keybinds…**.
PgUp flashes white when it works, red if it fails.

---

## RollerSeek: Spotify controls on the volume roller
A separate little app for keyboards with a **volume roller**. The roller works as normal, and holding a
modifier gives it extra jobs:

| Hold | Turn the roller | Press the roller |
|---|---|---|
| nothing | System volume | Mute |
| **Left Ctrl** | Skip 5 seconds back or forward in Spotify | Mute |
| **Left Shift** | Spotify's own volume, with a small popup | Mute |
| **Left Ctrl + Left Shift** | Ripple's overall brightness | Ripple's Hide typing on/off |

### Setup
Nothing to install: it builds with the C# compiler that comes with Windows. In PowerShell, from this repo's folder:
```
cd extras/rollerseek
powershell -ExecutionPolicy Bypass -File install.ps1
& "$env:LOCALAPPDATA\Programs\RollerSeek\RollerSeek.exe"
```
It installs to `%LOCALAPPDATA%\Programs\RollerSeek` and starts with Windows. To remove it:
```
powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall
```

### Changing its controls
Right-click its tray icon > **Settings**:
- **Seek key** and **Seconds per notch:** the skip modifier and how far each notch skips.
- **Spotify volume key**, **Volume % per notch**, and **Show Spotify volume popup**.
- **Start with Windows**.

Choose from Left/Right Ctrl, Shift or Alt. Holding both chosen keys controls Ripple. **Enabled** in the
tray menu turns it off completely.

To check Spotify's level, hover over or click its tray icon.

### Things to know
- **Spotify's own volume** means its level in the Windows volume mixer, not the slider inside Spotify.
  Keep that slider at 100%. Levels are remembered per speaker or headset.
- **Games with anti-cheat (Valorant/Vanguard and others):** RollerSeek uses a standard Windows keyboard
  hook. It doesn't touch games or send fake key presses, but it's unsigned, and no anti-cheat vendor has
  approved it. Use it at your own risk, or turn off **Enabled** before playing.
- **Antivirus** may flag a new unsigned program that watches the keyboard. It only acts on the volume
  keys; read the source in `extras/rollerseek/src` if you're unsure.
- **Admin windows:** while an app running as administrator is in front, the roller only changes volume.

More technical details: [extras/rollerseek/README.md](extras/rollerseek/README.md).
