# Jarvis v2 — local, demo-first

A fresh rebuild of my old Jarvis. Same idea — Python + Ollama, runs on my PC,
no cloud — but this one is built to *show* people: voice + text + a scripted
demo that works even if the mic or Ollama dies.

No API keys needed by default. Speech, voice, and the model all run locally.

## What it does

- **Voice:** "Hey Jarvis" / double-clap to wake, or press Enter (push-to-talk).
  Edge TTS en-GB-ThomasNeural (monotone, free, needs internet) speaks back,
  MCI playback on Windows; pyttsx3 (Zira) is the fallback. If the mic fails,
  `--text` mode or the desktop app's text box.
- **Brain:** Ollama, default `qwen3:4b`. If Ollama is down, a local keyword
  router still handles time, weather, apps, notes, volume, and status.
- **Tools (LLM can call them):** open/close app, volume, media play/next,
  time, weather (wttr.in, no key), notes, reminders, list/search files,
  open folder, system status, screenshot, joke.
- **Permission gate — code, not just prompt:**
  - `FREE` — open app, volume, media, time, weather, notes
  - `ASK` — close app, move file, run a script (needs a "yes, do it")
  - `NEVER` — delete, format, shutdown, raw shell. Blocked always.
- **HUD:** dark cyan glowing core at `http://127.0.0.1:8765` — shows
  Listening / Thinking / Speaking / Idle, last heard, last reply, mic level,
  and a tool-call log. You can also type commands in the HUD.

## Setup — Windows 11 (my Nitro 17, RTX 4060, 64 GB RAM)

```powershell
# 1. Python 3.11+ — check: python --version
#    https://python.org — tick "Add python to PATH" on install

# 2. Ollama — https://ollama.com/download/windows
ollama pull qwen3:4b
ollama serve          # leave this running in its own window

# 3. This project
cd jarvis-demo
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# 4. Voice — Edge TTS (free, monotone Thomas). Needs internet.
#    pip install edge-tts  (in the .venv)
#    Voice is set in config.toml: edge_voice = "en-GB-ThomasNeural"
#    No voice at all? Check: python -m edge_tts --voice en-GB-ThomasNeural
#    --text "Hello sir" --write-media test.mp3  — then play test.mp3.
#    If that file is silent/empty, Edge TTS is blocked; Jarvis falls back
#    to pyttsx3 (Zira), then print-only. That's normal, not a crash.
#    Do NOT install piper-tts on Python 3.14 — no wheel, pip fails.

# 5. Run it — CLI or desktop app (both work, same brain)
python main.py            # voice + HUD
python main.py --text     # text only, no mic needed
python main.py --demo     # scripted 6-command demo, no talking
python app.py             # desktop app window — no browser needed
python app.py --smoke-test  # headless check, no window
```

Open the HUD in a browser: http://127.0.0.1:8765

Want a smarter brain? In `config.toml` change `model` to `qwen3:8b` or
`llama3.1:8b` — the 4060 (8 GB VRAM) handles 8b, 4b is faster for demos.
Or point `openai_base_url` at LM Studio for an OpenAI-compatible endpoint.

## Desktop app — free, no Patreon, no browser needed

Same Jarvis, real Windows window. No subscription, no API key.

```powershell
# In the project folder, with the .venv activated (see Setup step 3):
# .venv is in the OUTER folder: Documents\jarvis-demo\.venv
# project is in the INNER folder: Documents\jarvis-demo\jarvis-demo
cd Documents\jarvis-demo\jarvis-demo
..\.venv\Scripts\activate
pip install customtkinter edge-tts
python app.py
```

What you get:
- Dark window, cyan glowing core — colour is the status: cyan = Listening,
  amber = Thinking, green = Speaking, grey = Idle.
- Last heard + last reply, scrolling log of everything it did.
- Text entry + Send (Enter works too), big 🎤 Push to Talk button —
  click it, speak, it listens for 8 seconds. No mic? Type instead.
- ▶ Demo button — runs the same 6-command demo as `main.py --demo`.
- Clear Notes, Open HUD (opens the web HUD in a browser if you want
  phone access later — see below).
- Footer shows the model, the voice, and Ollama online/offline.
- Closing the window stops the HUD server and exits cleanly.
- Brain/voice work runs in a background thread — a slow Ollama reply
  never freezes the window.

No CustomTkinter? `app.py` falls back to plain tkinter (ships with
Python on Windows) with the same dark colours — it just looks plainer.

Phone access later (optional): the app still starts the web HUD at
`http://127.0.0.1:8765` unless you run `python app.py --no-hud`.
On the same Wi-Fi, open `http://<laptop-IP>:8765` on your phone.
From anywhere needs Tailscale (free) — not set up yet, ask first.

### Build a single Jarvis.exe (Windows only, optional)

```powershell
pip install pyinstaller
pyinstaller Jarvis.spec
# Output: dist\Jarvis.exe — double-click it, no PowerShell needed.
# Ollama still needs to be running (the Ollama app in the tray).
# Keep config.toml next to the .exe to change model/voice.
# Do NOT build this in the Linux VM — PyInstaller output is Windows-only.
```

`Jarvis.spec` is in the project root. It bundles `app.py`, `demo.py`,
`config.toml`, and the whole `jarvis/` package, windowed (`console=False`).
No tray icon yet — minimising goes to the taskbar, closing exits cleanly.

## Files

```
main.py                 entry: --text / --demo / --no-hud
app.py                  desktop app window (CustomTkinter, tkinter fallback)
Jarvis.spec             PyInstaller spec — build dist\Jarvis.exe on Windows
demo.py                 scripted 6-command demo
config.toml             your settings (config.example.toml is the template)
requirements.txt
jarvis/
  brain.py              Ollama client + local fallback router
  voice.py              faster-whisper STT + Edge TTS / pyttsx3 TTS
  tools.py              all PC actions + permission gate + Ollama tool defs
  wake.py               double-clap / wake-word (Enter fallback)
  state.py              shared HUD state
  hud_server.py         stdlib HTTP server for the HUD
  hud/index.html        the glowing-core HUD
data/                   notes.txt + reminders.txt land here
```

## Troubleshooting — the stuff that broke v1

| Symptom | Fix |
|---|---|
| `Ollama is NOT reachable` | `ollama serve` isn't running. Start it, then `ollama pull qwen3:4b`. Check http://localhost:11434 in a browser. |
| Jarvis answers but does nothing | That's the local router — Ollama is down. See above. Time/weather/apps still work. |
| Mic hears nothing | Windows Settings → Privacy → Microphone → allow Python. Then `python main.py --text` to prove the rest works. |
| No voice / silent | No Edge TTS voice set in `config.toml` → falls back to pyttsx3, then print-only. That's normal, not a crash. If Edge TTS is set and silent, it was the old PowerShell MediaPlayer playback — fixed to MCI in voice.py, re-download the project. |
| Desktop app shows plain tkinter, not CustomTkinter | `pip install customtkinter` in the .venv, then run `python app.py` again. Plain tkinter is the fallback, not an error. |
| Desktop app won't open / no display | On Windows tkinter ships with Python. If you see "no display", you're on a headless machine — use `python app.py --smoke-test` instead, it runs the demo with no window. |
| `faster-whisper` install fails | `pip install faster-whisper` needs a C++ toolchain on some setups. Text mode works without it. |
| HUD won't open | Port 8765 in use? Change `port` in `config.toml`, or run `--no-hud`. |
| "Blocked, sir" | That's the gate working. Delete/format/shutdown/raw shell are NEVER allowed by design. |

## Safety note

Don't give any always-on assistant full admin access, and don't install
"Jarvis" from Instagram DM links — clone from GitHub, read the gate in
`jarvis/tools.py` first. This project never deletes, formats, or shuts down.
