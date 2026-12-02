#!/usr/bin/env python3
"""Jarvis v2 — desktop app.
  python app.py              real Windows window, no browser needed
  python app.py --no-hud     skip the web HUD server (phone access off)
  python app.py --smoke-test headless check, no window: runs the 6 demo
                             commands through the same Brain/Tools as the
                             app, then exits. For CI / no-display machines.

Same brain/tools/voice as main.py — this is only a new front-end.
CLI still works unchanged: python main.py --demo / --text

UI: CustomTkinter if installed (nicer, dark + cyan), else plain tkinter
with the same dark colours. Import is guarded — a missing
customtkinter never crashes the app, it just falls back.

Threading: all brain/voice work runs in one background worker thread.
The UI thread only polls a queue with after(). A slow Ollama reply
(30 s cold load) never freezes the window.
"""
import argparse
import queue
import sys
import threading
import time
import webbrowser
from pathlib import Path

# --- GUI toolkit: CustomTkinter first, plain tkinter as fallback ----------
try:
    import customtkinter as ctk
    USE_CTK = True
except ImportError:  # pragma: no cover - normal on a fresh install
    ctk = None
    USE_CTK = False

try:
    import tkinter as tk
    from tkinter import messagebox
    TK_AVAILABLE = True
except ImportError:  # pragma: no cover - headless / minimal Python
    tk = None
    messagebox = None
    TK_AVAILABLE = False

from jarvis import state as hud_state
from jarvis.brain import Brain
from jarvis.tools import ToolRunner
from jarvis.voice import Voice, VoiceError
from main import load_config

# Colours — same as the web HUD: dark bg, cyan accent.
BG = "#0b1220"
PANEL = "#111c2e"
TEXT = "#e6f1ff"
MUTED = "#7d8aa0"
CYAN = "#00e5ff"
GREEN = "#00ff88"
AMBER = "#ffbf00"
GREY = "#3a4a61"
RED = "#ff5c5c"

STATUS_COLOURS = {
    "Idle": GREY,
    "Listening": CYAN,
    "Thinking": AMBER,
    "Speaking": GREEN,
}


# --- GUI-independent controller (testable with no display) -----------------
class JarvisController:
    """Owns Brain / Tools / Voice. Runs commands in a worker thread.

    The GUI talks to this through two queues only:
      cmd_queue: str ("text"), "DEMO", or "LISTEN" in, from the UI.
      ui_queue: dicts out, {"kind": "status"|"heard"|"reply"|"log"|"info",
                            "text": ...} — the UI polls these with after().
    hud_state is updated too, so the web HUD stays in sync with the app.
    """

    def __init__(self, cfg, hud_server=None):
        self.cfg = cfg
        self.hud_server = hud_server
        self.cmd_queue: queue.Queue = queue.Queue()
        self.ui_queue: queue.Queue = queue.Queue()
        ollama_cfg = cfg["ollama"]
        self.brain = Brain(
            base_url=ollama_cfg.get("base_url", "http://localhost:11434"),
            model=ollama_cfg.get("model", "qwen3:4b"),
            timeout=ollama_cfg.get("timeout_seconds", 30),
            openai_base_url=ollama_cfg.get("openai_base_url"))
        self.tools = ToolRunner(
            config=cfg,
            notes_file=cfg["paths"].get("notes_file", "data/notes.txt"),
            reminders_file=cfg["paths"].get("reminders_file", "data/reminders.txt"),
            apps=cfg.get("demo", {}).get("apps") or None)
        self.voice = Voice(
            piper_voice=cfg["voice"].get("piper_voice", ""),
            speak_rate=cfg["voice"].get("speak_rate", 1.0),
            pyttsx3_voice=cfg["voice"].get("pyttsx3_voice", ""),
            edge_voice=cfg["voice"].get("edge_voice", ""))
        self.ollama_ok = False
        self.busy = False
        self._stop = threading.Event()
        self._worker = None

    # -- lifecycle ------------------------------------------------------------
    def start(self):
        """Ping Ollama in the background, then start the worker thread."""
        self._worker = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker.start()
        threading.Thread(target=self._ping_once, daemon=True).start()

    def _ping_once(self):
        self.ollama_ok = self.brain.ping()
        hud_state.set_model(self.brain.model, self.ollama_ok)
        self._emit("info", "Ollama online, sir. Model: %s" % self.brain.model
                   if self.ollama_ok else
                   "Ollama is NOT reachable — local router mode. "
                   "Time / weather / apps / notes / volume still work.")

    def stop(self):
        self._stop.set()
        try:
            self.cmd_queue.put_nowait(None)
        except queue.Full:
            pass

    def _emit(self, kind, text):
        self.ui_queue.put({"kind": kind, "text": text})

    # -- one command in, one reply out (worker thread only) -------------------
    def handle_text(self, text):
        text = text.strip()
        if not text:
            return ""
        self.busy = True
        try:
            hud_state.set_status("Thinking", heard=text)
            hud_state.add_log("heard", text)
            self._emit("heard", text)
            self._emit("status", "Thinking")
            reply, _ = self.brain.respond(text, self.tools)
            hud_state.add_log("reply", reply)
            self._emit("reply", reply)
            hud_state.set_status("Speaking", heard=text, response=reply)
            self._emit("status", "Speaking")
            self.voice.speak(reply)
            hud_state.set_status("Idle", heard=text, response=reply)
            self._emit("status", "Idle")
            return reply
        finally:
            self.busy = False

    def run_demo(self):
        """The same 6 commands as demo.py, through this controller."""
        from demo import DEMO_COMMANDS
        self.busy = True
        results = []
        try:
            for cmd in DEMO_COMMANDS:
                if self._stop.is_set():
                    break
                results.append((cmd, self.handle_text(cmd)))
            self._emit("info", "Demo done, sir. 6 commands, all through the app.")
            return results
        finally:
            self.busy = False

    def do_listen(self):
        """One push-to-talk round. Falls back to text if there is no mic."""
        if not self.voice.stt_ok:
            self._emit("info", "No mic here, sir — type instead. "
                       "Check Settings > Privacy > Microphone on Windows.")
            return ""
        self._emit("status", "Listening")
        hud_state.set_status("Listening")
        try:
            heard = self.voice.listen(
                self.cfg["voice"].get("listen_seconds", 8))
        except VoiceError as e:
            self._emit("info", "[voice] %s" % e)
            hud_state.set_status("Idle")
            self._emit("status", "Idle")
            return ""
        if not heard:
            self._emit("info", "Heard nothing, sir.")
            hud_state.set_status("Idle")
            self._emit("status", "Idle")
            return ""
        return self.handle_text(heard)

    def clear_notes(self):
        notes = Path(self.cfg["paths"].get("notes_file", "data/notes.txt"))
        try:
            notes.write_text("", encoding="utf-8")
            self._emit("info", "Notes cleared, sir.")
        except OSError as e:
            self._emit("info", "Couldn't clear notes, sir: %s" % e)

    # -- worker loop ----------------------------------------------------------
    def _worker_loop(self):
        while not self._stop.is_set():
            # Commands typed in the web HUD land here too (phone access).
            if self.hud_server is not None:
                try:
                    from jarvis.hud_server import command_queue
                    while True:
                        self.handle_text(command_queue.get_nowait())
                except queue.Empty:
                    pass
            try:
                item = self.cmd_queue.get(timeout=0.2)
            except queue.Empty:
                continue
            if item is None:
                break
            if item == "DEMO":
                self.run_demo()
            elif item == "LISTEN":
                self.do_listen()
            elif isinstance(item, str) and item.strip():
                self.handle_text(item)


# --- GUI ----------------------------------------------------------------------
class JarvisApp:
    """The window. UI thread only — never calls Brain/Voice directly."""

    def __init__(self, cfg, controller, hud_server=None):
        self.cfg = cfg
        self.controller = controller
        self.hud_server = hud_server
        self._log_seen = 0
        self._pulse = 0
        self._closed = False

        if USE_CTK:
            ctk.set_appearance_mode("dark")
            ctk.set_default_color_theme("dark-blue")
            self.root = ctk.CTk()
        else:
            self.root = tk.Tk()
        self.root.title("JARVIS")
        self.root.geometry("560x720")
        self.root.minsize(480, 620)
        if USE_CTK:
            self.root.configure(fg_color=BG)
        else:
            self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self._build()
        self.controller.start()
        self._poll()

    # -- widget helpers: same calls work for CTk and plain tkinter ----------
    def _label(self, parent, text, size=14, fg=TEXT, bold=False):
        if USE_CTK:
            w = ctk.CTkLabel(parent, text=text,
                             font=ctk.CTkFont(size=size, weight="bold" if bold else "normal"),
                             text_color=fg)
        else:
            import tkinter.font as tkfont
            w = tk.Label(parent, text=text, bg=BG, fg=fg,
                         font=tkfont.Font(size=size, weight="bold" if bold else "normal"))
        return w

    def _button(self, parent, text, command, fg=CYAN):
        if USE_CTK:
            return ctk.CTkButton(parent, text=text, command=command,
                                 fg_color=PANEL, text_color=fg,
                                 border_color=fg, border_width=1,
                                 hover_color="#1a2f45")
        return tk.Button(parent, text=text, command=command, bg=PANEL, fg=fg,
                         activebackground="#1a2f45", activeforeground=fg,
                         relief="solid", borderwidth=1, highlightbackground=fg)

    def _entry(self, parent):
        if USE_CTK:
            return ctk.CTkEntry(parent, fg_color=PANEL, text_color=TEXT,
                                border_color=CYAN, placeholder_text="Type a command…")
        return tk.Entry(parent, bg=PANEL, fg=TEXT, insertbackground=CYAN,
                        relief="solid", borderwidth=1)

    def _logbox(self, parent):
        if USE_CTK:
            box = ctk.CTkTextbox(parent, fg_color=PANEL, text_color=TEXT,
                                 border_color=GREY, wrap="word")
        else:
            box = tk.Text(parent, bg=PANEL, fg=TEXT, wrap="word",
                          relief="solid", borderwidth=1, state="disabled")
        return box

    def _log_append(self, line):
        # CTkTextbox and tk.Text both take insert + see; state differs.
        try:
            self.logbox.configure(state="normal")
        except Exception:
            pass
        try:
            self.logbox.insert("end", line + "\n")
            self.logbox.see("end")
        except Exception:
            pass
        try:
            self.logbox.configure(state="disabled")
        except Exception:
            pass

    # -- layout -----------------------------------------------------------------
    def _build(self):
        top = self._label(self.root, "J.A.R.V.I.S.", size=22, fg=CYAN, bold=True)
        top.pack(pady=(14, 0))
        sub = self._label(self.root, "Just A Rather Very Intelligent System  —  local, free",
                          size=11, fg=MUTED)
        sub.pack(pady=(0, 8))

        # Glowing core: a canvas circle, colour = status.
        if USE_CTK:
            self.canvas = tk.Canvas(self.root, width=150, height=150, bg=BG,
                                    highlightthickness=0)
        else:
            self.canvas = tk.Canvas(self.root, width=150, height=150, bg=BG,
                                    highlightthickness=0)
        self.canvas.pack(pady=6)
        self.core = self.canvas.create_oval(25, 25, 125, 125, fill=GREY,
                                            outline=CYAN, width=2)
        self.canvas.create_text(75, 75, text="J", fill=BG,
                                font=("Segoe UI", 36, "bold"))

        self.status_label = self._label(self.root, "Idle", size=16, fg=MUTED, bold=True)
        self.status_label.pack()
        self.heard_label = self._label(self.root, "Heard: —", size=12, fg=MUTED)
        self.heard_label.pack()
        self.reply_label = self._label(self.root, "Jarvis online. Type, talk, or run the demo.",
                                       size=12, fg=TEXT)
        self.reply_label.pack(pady=(2, 8))

        # Scrolling log.
        self._label(self.root, "Log", size=11, fg=MUTED).pack(anchor="w", padx=16)
        self.logbox = self._logbox(self.root)
        self.logbox.pack(fill="both", expand=True, padx=16, pady=(0, 8))

        # Entry + Send.
        entry_row = tk.Frame(self.root, bg=BG) if not USE_CTK else ctk.CTkFrame(self.root, fg_color=BG)
        entry_row.pack(fill="x", padx=16, pady=(0, 8))
        self.entry = self._entry(entry_row)
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.entry.bind("<Return>", lambda _e: self.send_text())
        self._button(entry_row, "Send", self.send_text).pack(side="left")

        # Buttons.
        btn_row = tk.Frame(self.root, bg=BG) if not USE_CTK else ctk.CTkFrame(self.root, fg_color=BG)
        btn_row.pack(fill="x", padx=16, pady=(0, 6))
        self.talk_btn = self._button(btn_row, "🎤  Push to Talk", self.push_to_talk)
        self.talk_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.demo_btn = self._button(btn_row, "▶  Demo", self.run_demo)
        self.demo_btn.pack(side="left", fill="x", expand=True, padx=(4, 0))

        btn_row2 = tk.Frame(self.root, bg=BG) if not USE_CTK else ctk.CTkFrame(self.root, fg_color=BG)
        btn_row2.pack(fill="x", padx=16, pady=(0, 10))
        self._button(btn_row2, "Clear Notes", self.clear_notes).pack(side="left", fill="x", expand=True, padx=(0, 4))
        self._button(btn_row2, "Open HUD", self.open_hud).pack(side="left", fill="x", expand=True, padx=(4, 0))

        # Footer: model + Ollama + voice, from config.toml.
        voice_name = (self.cfg["voice"].get("edge_voice")
                      or self.cfg["voice"].get("pyttsx3_voice") or "default")
        footer = self._label(
            self.root,
            "Model: %s  •  Voice: %s  •  Ollama: checking…" % (
                self.cfg["ollama"].get("model", "qwen3:4b"), voice_name),
            size=11, fg=MUTED)
        footer.pack(pady=(0, 12))
        self.footer_label = footer

    # -- actions (UI thread: only enqueue, never block) -------------------------
    def send_text(self):
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, "end")
        self._log_append("You: %s" % text)
        self.controller.cmd_queue.put(text)

    def push_to_talk(self):
        if not self.controller.voice.stt_ok:
            self._log_append("Jarvis: No mic here, sir — type instead.")
        self.controller.cmd_queue.put("LISTEN")

    def run_demo(self):
        self.controller.cmd_queue.put("DEMO")

    def clear_notes(self):
        self.controller.clear_notes()

    def open_hud(self):
        if self.hud_server is None:
            self._log_append("Jarvis: HUD is off — start with python app.py (no --no-hud).")
            return
        webbrowser.open("http://127.0.0.1:%d" % self.cfg["hud"].get("port", 8765))

    # -- polling: queue events + shared hud_state, every 100 ms -----------------
    def _poll(self):
        if self._closed:
            return
        # 1. Events from the worker thread.
        try:
            while True:
                ev = self.controller.ui_queue.get_nowait()
                kind, text = ev.get("kind", ""), ev.get("text", "")
                if kind == "status":
                    self._set_status(text)
                elif kind == "heard":
                    self.heard_label.configure(text="Heard: %s" % text)
                elif kind == "reply":
                    self.reply_label.configure(text="Jarvis: %s" % text)
                    self._log_append("Jarvis: %s" % text)
                else:  # info / log
                    self._log_append("Jarvis: %s" % text)
        except queue.Empty:
            pass
        # 2. Shared state (also covers demo.py, which writes hud_state direct).
        st = hud_state.get_state()
        self._set_status(st["status"])
        if st["last_heard"]:
            self.heard_label.configure(text="Heard: %s" % st["last_heard"])
        if st["last_response"]:
            self.reply_label.configure(text="Jarvis: %s" % st["last_response"])
        # 3. Log lines from hud_state, once each.
        log = st["log"]
        for item in log[self._log_seen:]:
            self._log_append("[%s] %s: %s" % (item["t"], item["kind"], item["text"]))
        self._log_seen = len(log)
        # 4. Footer: Ollama status, once the background ping lands.
        voice_name = (self.cfg["voice"].get("edge_voice")
                      or self.cfg["voice"].get("pyttsx3_voice") or "default")
        self.footer_label.configure(
            text="Model: %s  •  Voice: %s  •  Ollama: %s" % (
                self.cfg["ollama"].get("model", "qwen3:4b"), voice_name,
                "online" if self.controller.ollama_ok else "offline (local router)"))
        # 5. Pulse the core while Listening / Speaking.
        self._pulse = (self._pulse + 1) % 20
        if st["status"] in ("Listening", "Speaking"):
            r = 4 if self._pulse < 10 else 0
            self.canvas.coords(self.core, 25 - r, 25 - r, 125 + r, 125 + r)
        self.root.after(100, self._poll)

    def _set_status(self, status):
        colour = STATUS_COLOURS.get(status, GREY)
        try:
            self.status_label.configure(text=status, text_color=colour)
        except Exception:
            self.status_label.configure(text=status, fg=colour)
        try:
            self.canvas.itemconfig(self.core, fill=colour)
        except Exception:
            pass

    # -- close: stop worker + HUD, then exit. No hanging process. ---------------
    def on_close(self):
        if self._closed:
            return
        self._closed = True
        self.controller.stop()
        if self.hud_server is not None:
            # shutdown() blocks until serve_forever returns — do it off the
            # UI thread, then destroy the window a moment later.
            threading.Thread(target=self._shutdown_hud, daemon=True).start()
            self.root.after(400, self.root.destroy)
        else:
            self.root.destroy()

    def _shutdown_hud(self):
        try:
            self.hud_server.shutdown()
            self.hud_server.server_close()
        except Exception:
            pass

    def run(self):
        self.root.mainloop()


# --- entry ----------------------------------------------------------------------
def build_controller(cfg, no_hud=False):
    """Start the web HUD (unless --no-hud) and return (controller, server)."""
    hud_server = None
    if cfg["hud"].get("enabled", True) and not no_hud:
        try:
            from jarvis.hud_server import start
            hud_server = start(cfg["hud"].get("host", "127.0.0.1"),
                               cfg["hud"].get("port", 8765))
            print("HUD: http://%s:%d" % (cfg["hud"].get("host", "127.0.0.1"),
                                        cfg["hud"].get("port", 8765)))
        except OSError as e:
            print("[hud] Couldn't start HUD (%s) — continuing without it." % e)
    return JarvisController(cfg, hud_server=hud_server), hud_server


def smoke_test(cfg):
    """Headless check: no window, no mic, no display needed.

    Runs the 6 demo commands through the same controller the app uses,
    with the real Brain/Tools/Voice (voice falls back to print-only here).
    Returns 0 on success, 1 if any command produced no reply.
    """
    controller, _ = build_controller(cfg, no_hud=True)
    print("Smoke test: Ollama ping + 6 demo commands, no window.")
    ok = controller.brain.ping()
    print("Ollama: %s (model %s)" % ("online" if ok else "offline — local router",
                                     controller.brain.model))
    print("Mic: %s" % ("yes" if controller.voice.available else "no (expected here)"))
    results = controller.run_demo()
    for heard, reply in results:
        print("  > %s\n  Jarvis: %s\n" % (heard, reply))
    bad = [h for h, r in results if not r]
    print("Smoke test: %d/%d commands replied." % (len(results) - len(bad), len(results)))
    return 0 if results and not bad else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description="Jarvis v2 — desktop app (free)")
    parser.add_argument("--no-hud", action="store_true",
                        help="skip the web HUD server")
    parser.add_argument("--config", default="config.toml")
    parser.add_argument("--smoke-test", action="store_true",
                        help="headless check, no window: run the 6 demo commands")
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    if args.smoke_test:
        return smoke_test(cfg)

    if not TK_AVAILABLE:
        print("No tkinter here, sir — this Python has no GUI. "
              "On Windows, tkinter ships with Python; try python app.py there.")
        return 1
    if USE_CTK:
        print("Desktop app: CustomTkinter UI.")
    else:
        print("Desktop app: CustomTkinter not found — plain tkinter fallback. "
              "For the nicer UI: pip install customtkinter")

    controller, hud_server = build_controller(cfg, no_hud=args.no_hud)
    app = JarvisApp(cfg, controller, hud_server=hud_server)
    try:
        app.run()
    finally:
        controller.stop()
        if hud_server is not None:
            try:
                hud_server.shutdown()
                hud_server.server_close()
            except Exception:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
