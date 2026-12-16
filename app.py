from __future__ import annotations

import json
import os
import tempfile
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from urllib.error import URLError

from workflow import available_models, record_decision, run_workflow, state_as_dict

DB = Path(os.environ.get("DESKFLOW_DB", Path(tempfile.gettempdir()) / "deskflow-decisions.sqlite3"))

class Handler(BaseHTTPRequestHandler):
    def reply(self, status: int, value: dict | str, content_type: str = "application/json") -> None:
        body = value.encode() if isinstance(value, str) else json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            self.reply(200, (Path(__file__).parent / "index.html").read_text(encoding="utf-8"), "text/html")
        elif path == "/api/models":
            try:
                self.reply(200, {"models": available_models()})
            except RuntimeError as exc:
                self.reply(503, {"error": str(exc)})
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        try:
            origin = self.headers.get("Origin")
            if origin and urlparse(origin).netloc != self.headers.get("Host"):
                self.reply(403, {"error": "Requests must come from this app."})
                return
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Expected a JSON request.")
            if int(self.headers.get("Content-Length", "0")) > 10000:
                raise ValueError("Request is too large.")
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object.")
            if urlparse(self.path).path == "/api/run":
                text = data.get("request", "")
                model = data.get("model", "")
                if not isinstance(text, str) or len(text) > 4000:
                    raise ValueError("Enter a request of up to 4,000 characters.")
                if data.get("ollama") and (not isinstance(model, str) or not model):
                    raise ValueError("Select an installed Ollama model.")
                state = run_workflow(text, bool(data.get("ollama", False)), model)
                state_id = uuid.uuid4().hex
                self.server.states[state_id] = state
                result = state_as_dict(state)
                result["id"] = state_id
                self.reply(200, result)
            elif urlparse(self.path).path == "/api/decision":
                state = self.server.states.get(str(data.get("id", "")))
                if state is None:
                    self.reply(404, {"error": "Workflow expired; run it again before recording a decision."})
                    return
                decision = str(data.get("decision", ""))
                record_decision(DB, state, decision)
                self.reply(200, {"decision": decision})
            else:
                self.send_error(404)
        except (ValueError, json.JSONDecodeError) as exc:
            self.reply(400, {"error": str(exc)})
        except (URLError, TimeoutError, KeyError) as exc:
            self.reply(502, {"error": f"Local workflow failed: {exc}"})
        except RuntimeError as exc:
            self.reply(502, {"error": str(exc)})

    def log_message(self, fmt: str, *args: object) -> None:
        print("%s - %s" % (self.address_string(), fmt % args))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8002"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.states = {}
    print(f"Deskflow Agent listening at http://127.0.0.1:{port}")
    server.serve_forever()
