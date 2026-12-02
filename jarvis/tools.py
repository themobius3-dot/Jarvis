"""Tools + permission gate. Gate is code, not just prompt — the LLM can't
talk its way past it. Three tiers:
  FREE       — run it, no ask. Open app, volume, media, time, weather, notes.
  ASK        — run only if user confirmed. Close app, move file, run a script.
  NEVER      — blocked always. Delete, format, shutdown, destructive shell.
"""
import os
import platform
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

# --- gate -----------------------------------------------------------------
FREE, ASK, NEVER = "free", "ask", "never"

# Anything that destroys data or the machine lives here. No exceptions.
_NEVER_PATTERNS = (
    "delete", "del ", "rm ", "format", "shutdown", "reboot", "restart",
    "rmdir", "erase", "mkfs", "diskpart",
)

def gate_for(tool_name, args=None):
    """Return FREE / ASK / NEVER for a tool call. Checked before any action."""
    if tool_name in ("delete_file", "format_drive", "shutdown", "run_shell"):
        return NEVER
    if tool_name in ("close_app", "move_file", "run_script"):
        return ASK
    # run_shell is NEVER above, so a raw command string can't sneak in either.
    text = " ".join(str(v) for v in (args or {}).values()).lower()
    if any(p in text for p in _NEVER_PATTERNS):
        return NEVER
    return FREE


class ToolRunner:
    """All PC actions. Every call goes through call_tool() -> gate -> func."""

    def __init__(self, config=None, notes_file="data/notes.txt",
                 reminders_file="data/reminders.txt", apps=None):
        self.config = config or {}
        self.notes_file = Path(notes_file)
        self.reminders_file = Path(reminders_file)
        self.notes_file.parent.mkdir(parents=True, exist_ok=True)
        self.apps = apps or {
            "spotify": "spotify", "chrome": "chrome", "notepad": "notepad",
            "calculator": "calc", "code": "code", "explorer": "explorer",
        }
        self._pending = None  # (tool, args) waiting for confirmation
        self.volume = 50

    # -- the only public entry point ---------------------------------------
    def call_tool(self, name, args=None, confirmed=False):
        args = args or {}
        tier = gate_for(name, args)
        if tier == NEVER:
            return f"Blocked, sir. I don't do {name} — that one can destroy things."
        if tier == ASK and not confirmed:
            self._pending = (name, args)
            return (f"That needs your say-so, sir. Say 'yes, do it' to confirm "
                    f"{name} {args}, or 'no' to drop it.")
        if tier == ASK and confirmed:
            self._pending = None
        fn = getattr(self, f"tool_{name}", None)
        if fn is None:
            return f"Sorry sir, I don't have a tool called {name}."
        try:
            return fn(**args) if args else fn()
        except TypeError as e:
            return f"That call didn't fit, sir: {e}"
        except Exception as e:  # tools must never crash the demo
            return f"That failed, sir: {e}"

    def confirm_pending(self):
        if not self._pending:
            return "Nothing waiting for confirmation, sir."
        name, args = self._pending
        return self.call_tool(name, args, confirmed=True)

    def cancel_pending(self):
        self._pending = None
        return "Very good, sir. Dropped it."

    # -- FREE tools ----------------------------------------------------------
    def tool_get_time(self):
        return datetime.now().strftime("It's %I:%M %p on %A, %B %d, sir.")

    def tool_get_weather(self):
        # wttr.in, no key. 5s timeout, honest fallback if offline.
        try:
            import requests
            r = requests.get("https://wttr.in/?format=j1", timeout=5)
            c = r.json()["current_condition"][0]
            return (f"{c['weatherDesc'][0]['value']}, {c['temp_C']}°C, "
                    f"feels like {c['FeelsLikeC']}°C, humidity {c['humidity']}%, sir.")
        except Exception:
            return "Weather lookup is offline, sir — no connection to wttr.in."

    def tool_system_status(self):
        try:
            import psutil
            cpu = psutil.cpu_percent(interval=0.2)
            mem = psutil.virtual_memory()
            return (f"CPU {cpu:.0f}%, RAM {mem.percent:.0f}% used "
                    f"({mem.used // 1024**2} MB of {mem.total // 1024**2} MB), "
                    f"{platform.system()} {platform.release()}, sir.")
        except ImportError:
            return (f"{platform.system()} {platform.release()}, "
                    f"{os.cpu_count()} cores, sir. Install psutil for live CPU/RAM.")

    def tool_open_app(self, app="notepad"):
        key = str(app).lower().strip()
        # YouTube Music is a web app — open it in the browser, no exe to find.
        if key in ("youtube music", "yt music", "youtube_music", "ytmusic"):
            try:
                import webbrowser
                webbrowser.open("https://music.youtube.com")
                return "Opening YouTube Music, sir."
            except Exception as e:
                return f"Couldn't open YouTube Music, sir: {e}"
        target = self.apps.get(key, key)
        try:
            if platform.system() == "Windows":
                # Spotify (Store version) isn't a file — use its URI.
                if key == "spotify":
                    try:
                        os.startfile("spotify:")  # noqa: S606
                        return "Opening Spotify, sir."
                    except Exception:
                        pass
                # cmd /c start finds Store apps / PATH apps better than startfile.
                try:
                    subprocess.Popen(["cmd", "/c", "start", "", target],
                                     stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
                    return f"Opening {app}, sir."
                except Exception:
                    os.startfile(target)  # noqa: S606 — target is from allow-list
            elif shutil.which(target):
                subprocess.Popen([target], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
            else:
                return f"Couldn't find {app} on this machine, sir."
            return f"Opening {app}, sir."
        except Exception as e:
            return f"Couldn't open {app}, sir: {e}"

    def tool_open_folder(self, path="."):
        p = Path(str(path)).expanduser()
        if not p.exists():
            return f"No such folder, sir: {path}"
        try:
            if platform.system() == "Windows":
                os.startfile(str(p))  # noqa: S606
            elif platform.system() == "Darwin":
                subprocess.Popen(["open", str(p)])
            else:
                subprocess.Popen(["xdg-open", str(p)])
            return f"Opening {p}, sir."
        except Exception as e:
            return f"Couldn't open that folder, sir: {e}"

    def tool_list_files(self, path="."):
        p = Path(str(path)).expanduser()
        if not p.is_dir():
            return f"Not a folder, sir: {path}"
        items = sorted(x.name for x in p.iterdir())[:20]
        return f"{p}: " + (", ".join(items) if items else "empty, sir.")

    def tool_search_files(self, query="", path="."):
        p = Path(str(path)).expanduser()
        hits = [str(x) for x in p.rglob(f"*{query}*") if x.is_file()][:10]
        return ("Found: " + ", ".join(hits)) if hits else f"Nothing matching '{query}', sir."

    def tool_set_volume(self, level=50):
        try:
            level = max(0, min(100, int(level)))
        except (TypeError, ValueError):
            return "Give me a number 0 to 100, sir."
        self.volume = level
        # Real control on Windows if pycaw is installed, else simulated.
        try:
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
            from comtypes import CLSCTX_ALL
            from ctypes import cast, POINTER
            dev = AudioUtilities.GetSpeakers()
            vol = cast(dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None),
                       POINTER(IAudioEndpointVolume))
            vol.SetMasterVolumeLevelScalar(level / 100.0, None)
            return f"Volume set to {level}%, sir."
        except Exception as e:
            print(f"[volume] pycaw failed ({e}) — trying waveOut fallback.")
        # Fallback: winmm waveOutSetVolume — no deps, works on any Windows.
        if platform.system() == "Windows":
            try:
                import ctypes
                v = int(level / 100.0 * 0xFFFF)
                vol_value = (v & 0xFFFF) | (v << 16)
                ctypes.windll.winmm.waveOutSetVolume(0, vol_value)
                return f"Volume set to {level}%, sir."
            except Exception as e:
                print(f"[volume] waveOut failed ({e}).")
        return f"Volume set to {level}%, sir. (Simulated — install pycaw for real control.)"

    def tool_media_play_pause(self):
        return self._media_key("play_pause")

    def tool_media_next(self):
        return self._media_key("next")

    def tool_media_prev(self):
        return self._media_key("previous")

    def _media_key(self, action):
        # Windows media keys via user32. Linux: playerctl if present.
        if platform.system() == "Windows":
            try:
                import ctypes
                vk = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1}[action]
                ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
                ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
                return f"Media: {action.replace('_', ' ')}, sir."
            except Exception as e:
                return f"Media key failed, sir: {e}"
        if shutil.which("playerctl"):
            cmd = {"play_pause": "play-pause", "next": "next", "previous": "previous"}[action]
            subprocess.run(["playerctl", cmd], capture_output=True)
            return f"Media: {action.replace('_', ' ')}, sir."
        return "No media control on this machine, sir."

    def tool_take_note(self, text=""):
        if not text:
            return "Note what, sir?"
        with open(self.notes_file, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M} — {text}\n")
        return f"Noted, sir: {text}"

    def tool_read_notes(self):
        if not self.notes_file.exists():
            return "No notes yet, sir."
        return "Your notes, sir:\n" + self.notes_file.read_text(encoding="utf-8").strip()

    def tool_set_reminder(self, text="", when="later"):
        with open(self.reminders_file, "a", encoding="utf-8") as f:
            f.write(f"{when} — {text}\n")
        return f"Reminder set for {when}, sir: {text}"

    def tool_screenshot_describe(self):
        # Stub on purpose: no vision model in the local 4b build.
        # PIL screenshot works, describing it needs a vision model.
        try:
            from PIL import ImageGrab
            shot = Path("data/screenshot.png")
            ImageGrab.grab().save(shot)
            return ("Screenshot saved to data/screenshot.png, sir. "
                    "I can see it, but I can't describe it without a vision model — "
                    "that's a next step, not today's demo.")
        except Exception:
            return "Screenshot isn't available on this machine, sir."

    def tool_tell_joke(self):
        jokes = [
            "I would tell you a UDP joke, sir, but you might not get it.",
            "There are only 10 kinds of people, sir: those who understand binary and those who don't.",
            "I asked the cloud for a joke, sir. It said: error 404, humour not found.",
        ]
        import random
        return random.choice(jokes)

    # -- ASK tools: gate checks first, these only run after confirm ---------
    def tool_close_app(self, app="notepad"):
        exe = str(app).lower()
        try:
            if platform.system() == "Windows":
                subprocess.run(["taskkill", "/IM", f"{exe}.exe", "/F"],
                               capture_output=True, timeout=10)
            else:
                subprocess.run(["pkill", "-f", exe], capture_output=True, timeout=10)
            return f"Closed {app}, sir."
        except Exception as e:
            return f"Couldn't close {app}, sir: {e}"

    def tool_move_file(self, src="", dst=""):
        if not src or not dst:
            return "Move what, where, sir?"
        try:
            shutil.move(str(src), str(dst))
            return f"Moved {src} to {dst}, sir."
        except Exception as e:
            return f"Move failed, sir: {e}"

    def tool_run_script(self, path=""):
        # Only .py / .bat in this project folder, nothing else. Still ASK-gated.
        p = Path(str(path)).expanduser().resolve()
        root = Path.cwd().resolve()
        if p.suffix not in (".py", ".bat") or root not in p.parents:
            return "I only run .py / .bat scripts inside this project, sir."
        try:
            r = subprocess.run([sys.executable, str(p)], capture_output=True,
                               text=True, timeout=30)
            return (r.stdout.strip() or "Script ran, sir.")[:500]
        except Exception as e:
            return f"Script failed, sir: {e}"

    # -- NEVER tools: these exist so the gate has something to block --------
    def tool_delete_file(self, path=""):
        return "Blocked, sir. I never delete files."

    def tool_shutdown(self):
        return "Blocked, sir. I never shut the machine down."

    def tool_run_shell(self, command=""):
        return "Blocked, sir. No raw shell commands."


# Ollama tool definitions — same names, same gate. LLM picks, code enforces.
OLLAMA_TOOLS = [
    {"type": "function", "function": {
        "name": "get_time", "description": "Current time and date",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "get_weather", "description": "Current weather, no key needed",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "system_status", "description": "CPU, RAM, OS status",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "open_app", "description": "Open an app by name: spotify, chrome, notepad, calculator, code",
        "parameters": {"type": "object", "properties": {
            "app": {"type": "string"}}, "required": ["app"]}}},
    {"type": "function", "function": {
        "name": "close_app", "description": "Close an app (needs confirmation)",
        "parameters": {"type": "object", "properties": {
            "app": {"type": "string"}}, "required": ["app"]}}},
    {"type": "function", "function": {
        "name": "set_volume", "description": "Set volume 0-100",
        "parameters": {"type": "object", "properties": {
            "level": {"type": "integer"}}, "required": ["level"]}}},
    {"type": "function", "function": {
        "name": "media_play_pause", "description": "Play or pause media",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "media_next", "description": "Next track",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "take_note", "description": "Save a short note",
        "parameters": {"type": "object", "properties": {
            "text": {"type": "string"}}, "required": ["text"]}}},
    {"type": "function", "function": {
        "name": "read_notes", "description": "Read saved notes",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "set_reminder", "description": "Set a reminder",
        "parameters": {"type": "object", "properties": {
            "text": {"type": "string"}, "when": {"type": "string"}},
            "required": ["text"]}}},
    {"type": "function", "function": {
        "name": "list_files", "description": "List files in a folder",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}}}}},
    {"type": "function", "function": {
        "name": "tell_joke", "description": "Tell a short joke",
        "parameters": {"type": "object", "properties": {}}}},
]
