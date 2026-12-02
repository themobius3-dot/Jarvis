"""Shared HUD state. One dict, one lock. HUD server reads it, main writes it."""
import threading
import time

_lock = threading.Lock()
_state = {
    "status": "Idle",          # Idle | Listening | Thinking | Speaking
    "last_heard": "",
    "last_response": "Jarvis online. Say 'Hey Jarvis', press Enter, or type.",
    "mic_level": 0.0,
    "model": "qwen3:4b",
    "ollama_ok": False,
    "log": [],                 # newest last, max 50
}

def get_state():
    with _lock:
        return {"status": _state["status"], "last_heard": _state["last_heard"],
                "last_response": _state["last_response"], "mic_level": _state["mic_level"],
                "model": _state["model"], "ollama_ok": _state["ollama_ok"],
                "log": list(_state["log"])}

def set_status(status, heard=None, response=None, mic=0.0):
    with _lock:
        _state["status"] = status
        if heard is not None:
            _state["last_heard"] = heard
        if response is not None:
            _state["last_response"] = response
        _state["mic_level"] = mic

def set_model(name, ollama_ok):
    with _lock:
        _state["model"] = name
        _state["ollama_ok"] = ollama_ok

def add_log(kind, text):
    # kind: heard | tool | reply | system
    with _lock:
        _state["log"].append({"t": time.strftime("%H:%M:%S"), "kind": kind, "text": text})
        _state["log"] = _state["log"][-50:]
