"""HUD server — stdlib only, no FastAPI needed.
Serves jarvis/hud/index.html on localhost and /api/state as JSON.
POST /api/command with {"text": "..."} queues a command for main.py.
"""
import json
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import state as hud_state

HUD_DIR = Path(__file__).parent / "hud"
command_queue: queue.Queue = queue.Queue()


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep console clean
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, (HUD_DIR / "index.html").read_bytes(), "text/html")
        elif self.path == "/api/state":
            self._send(200, json.dumps(hud_state.get_state()))
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        if self.path != "/api/command":
            self._send(404, json.dumps({"error": "not found"}))
            return
        length = int(self.headers.get("Content-Length", 0) or 0)
        try:
            text = json.loads(self.rfile.read(length) or b"{}").get("text", "")
        except json.JSONDecodeError:
            text = ""
        if text.strip():
            command_queue.put(text.strip())
            self._send(200, json.dumps({"ok": True}))
        else:
            self._send(400, json.dumps({"error": "empty text"}))


def start(host="127.0.0.1", port=8765):
    server = ThreadingHTTPServer((host, port), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server
