#!/usr/bin/env python3
"""Jarvis v2 — main entry.
  python main.py            voice loop + HUD (falls back to text if no mic)
  python main.py --text     text-only demo, no mic needed
  python main.py --demo     scripted 6-command demo, no talking needed
  python main.py --no-hud   skip the HUD server
"""
import argparse
import sys
from pathlib import Path

# tomllib is 3.11+. If someone is on 3.10, config just uses defaults.
try:
    import tomllib
except ImportError:
    tomllib = None

from jarvis import state as hud_state
from jarvis.brain import Brain
from jarvis.tools import ToolRunner
from jarvis.voice import Voice, VoiceError


def load_config(path="config.toml"):
    defaults = {
        "ollama": {"base_url": "http://localhost:11434", "model": "qwen3:4b",
                   "timeout_seconds": 30, "openai_base_url": None},
        "voice": {"piper_voice": "", "speak_rate": 1.0, "listen_seconds": 8},
        "wake": {"word": "hey jarvis", "double_clap": True},
        "hud": {"enabled": True, "port": 8765, "host": "127.0.0.1"},
        "demo": {"apps": {}},
        "paths": {"notes_file": "data/notes.txt", "reminders_file": "data/reminders.txt"},
    }
    p = Path(path)
    if tomllib is None or not p.exists():
        return defaults
    try:
        data = tomllib.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"[config] Couldn't read {path} ({e}) — using defaults.")
        return defaults
    for section, values in data.items():
        if isinstance(values, dict) and section in defaults:
            defaults[section].update(values)
        else:
            defaults[section] = values
    return defaults


def handle(text, brain, tools, voice):
    """One command in, one reply out. Updates HUD + log. Shared by all modes."""
    text = text.strip()
    if not text:
        return ""
    hud_state.set_status("Thinking", heard=text)
    hud_state.add_log("heard", text)
    reply, _ = brain.respond(text, tools)
    hud_state.add_log("reply", reply)
    hud_state.set_status("Speaking", heard=text, response=reply)
    voice.speak(reply)
    hud_state.set_status("Idle", heard=text, response=reply)
    return reply


def text_loop(brain, tools, voice):
    print("Text mode. Type a command, 'quit' to exit.")
    print("Try: what time is it? / open spotify / take a note: buy thermal paste")
    while True:
        try:
            text = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye, sir.")
            break
        if text.lower() in ("quit", "exit", "goodbye"):
            voice.speak("Goodbye, sir.")
            break
        handle(text, brain, tools, voice)


def voice_loop(brain, tools, voice, cfg):
    from jarvis.wake import wait_for_wake
    print("Voice mode. Say 'Hey Jarvis', clap twice, or press Enter to talk.")
    print("If the mic fails, run: python main.py --text")
    while True:
        try:
            hud_state.set_status("Idle")
            result = wait_for_wake(cfg["wake"].get("word", "hey jarvis"))
            if result == "timeout":
                continue
            hud_state.set_status("Listening")
            print("[listening... speak now]")
            try:
                heard = voice.listen(cfg["voice"].get("listen_seconds", 8))
            except VoiceError as e:
                print(f"[voice] {e}")
                print("Falling back to text mode.")
                text_loop(brain, tools, voice)
                return
            if not heard:
                print("[heard nothing]")
                continue
            print(f"You: {heard}")
            handle(heard, brain, tools, voice)
        except KeyboardInterrupt:
            print("\nGoodbye, sir.")
            break


def main(argv=None):
    parser = argparse.ArgumentParser(description="Jarvis v2 — local voice assistant")
    parser.add_argument("--text", action="store_true", help="text-only, no mic")
    parser.add_argument("--demo", action="store_true", help="scripted 6-command demo")
    parser.add_argument("--no-hud", action="store_true", help="skip HUD server")
    parser.add_argument("--config", default="config.toml")
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    ollama_cfg = cfg["ollama"]

    brain = Brain(base_url=ollama_cfg.get("base_url", "http://localhost:11434"),
                  model=ollama_cfg.get("model", "qwen3:4b"),
                  timeout=ollama_cfg.get("timeout_seconds", 30),
                  openai_base_url=ollama_cfg.get("openai_base_url"))
    tools = ToolRunner(config=cfg,
                       notes_file=cfg["paths"].get("notes_file", "data/notes.txt"),
                       reminders_file=cfg["paths"].get("reminders_file", "data/reminders.txt"),
                       apps=cfg.get("demo", {}).get("apps") or None)
    voice = Voice(piper_voice=cfg["voice"].get("piper_voice", ""),
                  speak_rate=cfg["voice"].get("speak_rate", 1.0),
                  pyttsx3_voice=cfg["voice"].get("pyttsx3_voice", ""),
                  edge_voice=cfg["voice"].get("edge_voice", ""))

    # HUD first, so people can watch even during setup.
    if cfg["hud"].get("enabled", True) and not args.no_hud:
        try:
            from jarvis.hud_server import start, command_queue
            server = start(cfg["hud"].get("host", "127.0.0.1"),
                           cfg["hud"].get("port", 8765))
            print(f"HUD: http://{cfg['hud'].get('host', '127.0.0.1')}"
                  f":{cfg['hud'].get('port', 8765)}")
        except OSError as e:
            print(f"[hud] Couldn't start HUD ({e}) — continuing without it.")
            command_queue = None
    else:
        command_queue = None

    ok = brain.ping()
    hud_state.set_model(brain.model, ok)
    if ok:
        print(f"Ollama online, sir. Model: {brain.model}")
    else:
        print("Ollama is NOT reachable at "
              f"{brain.base_url} — local router mode. "
              "Start it with: ollama serve  (then: ollama pull qwen3:4b)")
        print("Time / weather / apps / notes / volume still work in this mode.")
    if not voice.available:
        print("[voice] No mic detected here — text mode will work, voice won't.")

    if args.demo:
        from demo import run_demo
        print("Running scripted demo — 6 commands, no talking needed.")
        for heard, reply in run_demo(brain, tools, voice, hud_state):
            print(f"  > {heard}\n  Jarvis: {reply}\n")
        return 0

    if args.text or not voice.available:
        # Drain any HUD-typed commands first, then REPL.
        text_loop(brain, tools, voice)
    else:
        voice_loop(brain, tools, voice, cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
