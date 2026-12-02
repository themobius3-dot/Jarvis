"""Brain: Ollama client + local fallback router.
If Ollama is down, the demo still works — keyword router handles the
5 demo commands. That was the old project's failure mode: LLM down = dead.
"""
import json
import re

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None

from .tools import OLLAMA_TOOLS

SYSTEM_PROMPT = (
    "You are Jarvis, a dry British butler AI running locally on the user's PC. "
    "Keep answers short — one or two sentences for demos. "
    "Be witty, never rude. Use the tools when the user asks you to do something "
    "on the computer. Never claim you deleted, formatted, or shut anything down."
)

# Local router: (regex, tool, args builder). Runs when Ollama is unreachable.
_ROUTES = [
    (r"\bwhat(?:'s| is) the time\b|\btime is it\b", "get_time", lambda m: {}),
    (r"\bweather\b", "get_weather", lambda m: {}),
    (r"\b(system status|how(?:'s| is) the (?:pc|computer|system)|cpu|ram)\b",
     "system_status", lambda m: {}),
    (r"\bopen (youtube music|yt music|spotify|chrome|notepad|calculator|code|explorer)\b",
     "open_app", lambda m: {"app": m.group(1)}),
    (r"\bclose (spotify|chrome|notepad|calculator|code|explorer)\b",
     "close_app", lambda m: {"app": m.group(1)}),
    (r"\b(?:turn (?:it )?up|volume (?:to )?(\d+)|set volume (?:to )?(\d+))\b",
     "set_volume", lambda m: {"level": int(m.group(1) or m.group(2) or 70)}),
    (r"\b(play|pause)(?: the)? (?:music|song)?\b", "media_play_pause", lambda m: {}),
    (r"\bnext (?:track|song)\b", "media_next", lambda m: {}),
    (r"\btake a note[: ](.+)", "take_note", lambda m: {"text": m.group(1).strip()}),
    (r"\bread (?:my )?notes\b", "read_notes", lambda m: {}),
    (r"\bremind me to (.+)", "set_reminder",
     lambda m: {"text": m.group(1).strip(), "when": "later"}),
    (r"\btell me a joke\b", "tell_joke", lambda m: {}),
    (r"\blist files\b", "list_files", lambda m: {"path": "."}),
]


class Brain:
    def __init__(self, base_url="http://localhost:11434", model="qwen3:4b",
                 timeout=30, openai_base_url=None):
        self.base_url = (openai_base_url or base_url).rstrip("/")
        self.model = model
        self.timeout = timeout
        self.use_openai = bool(openai_base_url)
        self.ollama_ok = False

    # -- health --------------------------------------------------------------
    def ping(self):
        if requests is None:
            return False
        try:
            url = f"{self.base_url}/api/tags" if not self.use_openai else f"{self.base_url}/models"
            r = requests.get(url, timeout=3)
            self.ollama_ok = r.status_code == 200
        except Exception:
            self.ollama_ok = False
        return self.ollama_ok

    # -- main entry: returns (reply_text, tool_calls_made) -------------------
    def respond(self, user_text, tools):
        """Try Ollama first. On any failure, use the local router."""
        routed = self._route_local(user_text, tools)
        if routed is not None:
            return routed, True
        if requests is None:
            return ("Local mode, sir — requests isn't installed, so no Ollama. "
                    "Try: pip install -r requirements.txt", False)
        try:
            return self._respond_ollama(user_text, tools), True
        except Exception as e:
            # Never crash, never hang the demo. Say so, plainly.
            return (f"Ollama didn't answer, sir ({e}). I'm on the local router — "
                    "time, weather, open apps, notes, and volume still work.", False)

    def _route_local(self, text, tools):
        low = text.lower().strip()
        if low in ("yes", "yes do it", "confirm"):
            return tools.confirm_pending()
        if low in ("no", "cancel", "never mind"):
            return tools.cancel_pending()
        # Destructive intent never reaches the LLM — gate first, always.
        if any(p in low for p in ("delete", "format", "shutdown", "reboot",
                                   "erase everything", "remove everything")):
            return "Blocked, sir. I never delete, format, or shut anything down."
        # Combined demo line: "open youtube music and turn it up" — do both.
        open_m = re.search(r"\bopen (youtube music|yt music|spotify|chrome|notepad|calculator|code|explorer)\b", low)
        vol_m = re.search(r"\b(?:turn (?:it )?up|volume (?:to )?(\d+)|set volume (?:to )?(\d+))\b", low)
        if open_m and vol_m:
            level = int(vol_m.group(1) or vol_m.group(2) or 70)
            return (tools.call_tool("open_app", {"app": open_m.group(1)}) + " " +
                    tools.call_tool("set_volume", {"level": level}))
        for pattern, name, build in _ROUTES:
            m = re.search(pattern, low)
            if m:
                return tools.call_tool(name, build(m))
        return None

    def _respond_ollama(self, user_text, tools):
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_text},
            ],
            "tools": OLLAMA_TOOLS,
            "stream": False,
        }
        if self.use_openai:
            # OpenAI-compatible shape
            r = requests.post(f"{self.base_url}/chat/completions",
                              json=payload, timeout=self.timeout)
            r.raise_for_status()
            msg = r.json()["choices"][0]["message"]
            return self._finish_openai(msg, tools)
        r = requests.post(f"{self.base_url}/api/chat", json=payload, timeout=self.timeout)
        r.raise_for_status()
        msg = r.json().get("message", {})
        text = msg.get("content", "").strip()
        for call in msg.get("tool_calls", []) or []:
            fn = call.get("function", {})
            result = tools.call_tool(fn.get("name", ""),
                                     fn.get("arguments") or {})
            text += f"\n{result}" if text else result
        self.ollama_ok = True
        return text or "Done, sir."

    @staticmethod
    def _finish_openai(msg, tools):
        text = (msg.get("content") or "").strip()
        for call in msg.get("tool_calls", []) or []:
            fn = call.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            result = tools.call_tool(fn.get("name", ""), args)
            text += f"\n{result}" if text else result
        return text or "Done, sir."
