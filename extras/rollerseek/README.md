# RollerSeek

Hold Left Ctrl and turn the keyboard's volume roller to seek Spotify by 5 seconds per notch.
Hold Left Shift and turn it to change only Spotify's volume (2% per notch, separate for each output).
Hold both to change Ripple's lighting brightness (5% per notch), if Ripple is running;
press the roller instead to toggle Ripple's "Hide typing".
A popup shows the new Spotify level; hover over or click the tray icon to check it at any time.
Otherwise, the roller changes volume as usual, and a blue popup shows the new Windows volume
and output device (turn this off in Settings).
Settings → "Popups show on" picks the screen for both popups; by default they follow the mouse.

    powershell -ExecutionPolicy Bypass -File install.ps1              # build, install, start with Windows
    powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall   # remove everything

The installer does not start the program; run `%LOCALAPPDATA%\Programs\RollerSeek\RollerSeek.exe`
or sign in again. Nothing else needs installing: it builds with the C# compiler included in Windows.

Right-click the tray icon to enable/disable, change settings, open diagnostics, or exit.
Disabling removes the keyboard hook completely. Settings are in `%APPDATA%\RollerSeek\settings.ini`.

## How it works

| File | Job |
| --- | --- |
| `src/Hook.cs` | Low-level keyboard hook on its own thread. Swallows volume keys only while a modifier is down. |
| `src/SeekEngine.cs` | Turns notches into clamped, accumulated seek targets. |
| `src/SpotifyPlayer.cs` | Reads and seeks Spotify through Windows media controls. |
| `src/SpotifyVolume.cs` | Changes Spotify's level in the Windows volume mixer (not the slider inside Spotify). |
| `src/App.cs`, `src/Forms.cs` | Tray icon, settings and diagnostics. |

- Spotify reports a new position about 0.2 s after a seek, so the engine tracks its own target.
- Seeks stop 1 second before the end, because seeking to the exact end would skip the track.
- The app sends no keystrokes, opens no other process, and does not use Razer software or lighting.
- Do not register raw keyboard input in this process: Windows then stops calling its keyboard hook.

## Tests

    powershell -ExecutionPolicy Bypass -File build.ps1 -Test
    bin\Tests.exe            # logic tests
    bin\Tests.exe --live     # also seeks the real Spotify (must be paused; position is restored)
    tests\hooktest.ps1       # sends real key events; close games first
