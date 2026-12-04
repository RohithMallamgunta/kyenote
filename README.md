# Kyenote

Dictate, edit by voice and listen, in any Windows app. Powered by [Sarvam AI](https://www.sarvam.ai).

Kyenote is a Windows 10/11 tray app. You bring your own Sarvam API key (BYOK). Kyenote talks to Sarvam directly from your PC — there are no Kyenote servers. Optional on-device models (Faster-Whisper for dictation, Piper for read-aloud) can be downloaded later and are used only when you're offline.

![Kyenote Home in light theme](docs/images/home.png)

![Kyenote Home in dark theme](docs/images/home-dark.png)

<p align="center">
  <img src="docs/images/tray-popup.png" alt="Tray popup with Quick toggles, Recent and Read Aloud" width="360" />
  &nbsp;
  <img src="docs/images/mouse-orb-four-options.png" alt="Mouse Orb with Dictate, Voice Edit, Smart Dictate and Read Aloud" width="360" />
</p>

## Install (Windows 10/11)

1. Download **Kyenote-Setup.exe** and double-click it. It installs for your user only, in
   `%LOCALAPPDATA%\Programs\Kyenote`. No admin prompt, no Python, nothing else to download.
2. Kyenote-Setup.exe isn't code-signed yet, so Windows SmartScreen may say
   **"Windows protected your PC"**. Click **More info**, then **Run anyway**.
3. Click **Install**. The last page has four boxes, all ticked: add to the Start menu, add a
   desktop shortcut, start Kyenote when you sign in to Windows, and run Kyenote now.
4. To uninstall: Windows Settings → Apps → Installed apps → Kyenote → Uninstall (or
   Kyenote's Settings → Uninstall). It removes the app, its shortcuts and the sign-in entry,
   then asks whether to also delete your data in `%LOCALAPPDATA%\Kyenote` and the saved
   Sarvam key (the default keeps them).

Silent install: `Kyenote-Setup.exe /VERYSILENT` (add `/NODESKTOP`, `/NOSTARTMENU` or
`/NOSTARTUP` to skip one). Silent uninstall keeps your data unless you add `/DELETEDATA`.

## Run it from source (Windows)

1. Clone this repository, or unzip a source release, to a short path, e.g. `C:\Kyenote`.
2. Double-click **setup.bat**. A setup window shows progress bars while it downloads a
   private Python 3.12.8 into a `.python` folder (no installer, no admin, ignores any
   broken system Python), creates `.venv` and installs `requirements.txt`. It ends with
   **Run Kyenote** or **Close**. `setup.bat /console` installs in the console instead
   (also used automatically if the window can't open). The log is `%TEMP%\kyenote-setup.log`.
3. Double-click **run.bat**. Kyenote appears in the tray and opens setup.
   - `run.bat debug` keeps a console open so you can see errors.
   - Log file: `%LOCALAPPDATA%\Kyenote\logs\kyenote.log`.
4. On **Connect Sarvam**, click **Get your key** (https://indus.sarvam.ai/key-management),
   create a key, paste it and press **Test key**. New accounts get ₹100 starter credit,
   then pay-as-you-go. The key is saved in Windows Credential Manager (service "Kyenote"),
   not in a file.
5. Click the tray icon (left or right) for the tray popup: **Open Kyenote**; **Quick toggles**
   (**Mouse Orb** on/off and **Pause shortcuts**, the same settings as the Home switches);
   **Recent**, your latest dictation, Voice Edit, Smart Dictate or clipboard text (click it or
   **Copy** to copy, or **View more in History**); **Read Aloud** with its model and voice;
   **Quit Kyenote**.
   Esc or a click elsewhere closes it. Double-click still opens the window.

## Uninstall old Kyenote

If you have an earlier copy that does not appear in Windows Settings → Installed apps,
you can just delete that folder. Or run the new **setup.bat** in the same folder, which
registers it so Windows can uninstall it later.

To uninstall a registered copy, right-click Kyenote in the Start menu and choose Uninstall,
double-click **uninstall.bat**, or use Settings → Uninstall. The uninstall window offers
the same choices as the command line (delete your data, delete the saved Sarvam key,
delete downloaded offline models), asks once more, then shows a progress bar.
`uninstall.bat /console` asks in the console instead; `/quiet` and `/app DELETE|KEEP`
still work for scripts.

## Shortcuts (all changeable in setup and in Settings → Shortcuts)

| Action | Default |
|---|---|
| Dictate (hold, release to paste) | **Ctrl + Win** |
| Voice Edit (hold, speak an instruction) | **Alt + Win** |
| Smart Dictate (hold, say what to write) | **Ctrl + Alt + Win** |
| Read Aloud chooser (1 read selected text, 2 read a screen area, 3 summarize and read selected text, 4 summarize and read a screen area; Esc or ✕ closes) | **Shift + Alt + Win** |
| Pause or resume shortcuts | **Alt + Shift + P** |
| Cancel / stop | **Esc** |

**New in this version:** the shortcuts above are the new defaults, and every existing install
is moved to them once on update (custom shortcuts from older versions are reset; change them
again in Settings if you like). The separate "Read selected text" and "Read a screen area"
shortcuts are gone: the Read Aloud chooser, the Mouse Orb and the tray menu offer all four
read options.

A chord matches only when exactly its keys are down, so the Office key (Ctrl+Shift+Alt+Win)
never triggers anything. A hold shortcut whose keys sit inside a longer one (Ctrl+Win inside
Ctrl+Alt+Win) waits ~120 ms before it starts, so the longer chord never also starts the shorter
action; Shift+Win chords wait the same way so the Copilot key (Win+Shift+F23) does not fire.

If you dictate with no text box selected (the desktop, a file list, a button), Kyenote puts the
text on the clipboard and says "Couldn't find a text box. Copied: press Ctrl+V" instead of
pasting into nowhere. When it can't tell (browsers, Electron apps, terminals), it pastes as usual.

## What it does

Light, Dark and System default themes are in Settings. System default (the default for new installs) follows Windows. The logo is ink on light, white on dark.

Silence skip (on by default) trims leading and trailing silence and never sends an all-silent take to Sarvam.

- **Dictation**: Sarvam Dictate (22 Indian languages + English) streaming over WebSocket, with partial text in the pill;
  falls back to a single clip (≤30 s) or a batch job for long takes. Script modes:
  native script, Roman (Hinglish/Tanglish) or mixed. Your Dictionary words are sent as
  vocabulary; Transformers (on the Dictionary page) expand the trigger word “Murmur” plus a command (snippets and Magic Words). Text is pasted into the focused field and your
  clipboard is restored. If pasting isn't possible (no field, elevated app, focus moved),
  the text stays on the clipboard and in Kyenote's Clipboard page for 24 hours.
- **Clean-up**: Dictate's clean preset (light / none in Settings); if Dictate returns a
  degraded result, sarvam-105b cleans it up.
- **Voice Edit**: select text (or not) and hold Alt+Win. Kyenote edits the selection, else
  your last dictation in the same field (10 min), else the whole field (≤4000 chars, not in
  documents). Small fixes become find/replace pairs; bigger asks become a rewrite.
  Password fields and admin windows are refused. Undo button for 8 s, or say "undo".
- **Read aloud**: Bulbul v4-flash (falls back to v3) in 11 languages (English + 10 Indian languages).
  Romanised Indian text is transliterated to native script first. "Summarise and read"
  uses sarvam-105b. Screen areas are read with Windows OCR by default; Sarvam Vision is
  optional (Settings) and used when Windows OCR is unavailable.
- **Mouse Orb**: a floating bar you can park on a screen edge, with Dictate, Voice Edit,
  Smart Dictate and Read Aloud. Drag onto the orb for hands-free listening; ✕ copies the
  text to the clipboard, ✓ inserts it.

## Privacy

- Audio and text go only to Sarvam's API (api.sarvam.ai) with your key.
- The API key is stored in Windows Credential Manager, not in Kyenote's settings files.
- History and recordings are kept for 24 hours by default (or always, if you press Save or turn on Always save) in
  `%LOCALAPPDATA%\Kyenote`. Clear it any time from History.
- Text Kyenote puts on the clipboard is marked so Windows clipboard history and cloud
  clipboard skip it.

## Costs (approximate, see Sarvam pricing)

A full end-to-end test of every feature (`scripts/live_check.py`) costs about ₹2.
Insights → Sarvam shows an estimate of what you've used, split by feature. Settings → Sarvam account has the key, Check balance and Buy credits (https://indus.sarvam.ai/billing). Sarvam has no balance API, so the balance itself is only on the dashboard.

## Feedback

Settings → Feedback opens a [Google Form](https://docs.google.com/forms/d/e/1FAIpQLSduQ9LNk3r2i0H4t2zi6JBiwRc_Z_ns8e3yr0zLRXfRJOFIrQ/viewform) in the browser, with the topic, the area and (if ticked) the app version and OS already filled in. It never includes keys, logs or dictations. If the browser can't be opened, a prefilled email to jpr7547@gmail.com is used instead.

`feedback_url` in settings.json or `KYENOTE_FEEDBACK_URL` can override the form URL.

## Developers

```
python -m pip install -r requirements-dev.txt
python -m pytest                          # mocked, no key needed
python scripts/smoke_ui.py                # offscreen UI walk-through (QT_QPA_PLATFORM=offscreen)
set SARVAM_API_KEY=...  &  python scripts/live_check.py   # real API, ~₹2
pyinstaller packaging/kyenote.spec --noconfirm && iscc packaging\kyenote.iss   # -> Kyenote-Setup.exe
# Linux: packaging/build_setup.sh builds both under wine (Windows Python 3.12 + Inno Setup 6)
```

The GitHub Actions workflow `.github/workflows/build-windows.yml` runs the tests and builds
`dist/Kyenote/Kyenote.exe` and `Kyenote-Setup.exe` (per-user install; the source zip is portable — unzip wherever you want). Unsigned, so SmartScreen shows "More info → Run anyway".

License: MIT. Fonts: Inter and Sora (SIL OFL, see assets/fonts).
