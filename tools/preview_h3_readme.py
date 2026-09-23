from __future__ import annotations

import json
import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "custom_nodes" / "ComfyUI-H3-Easy" / "web" / "app"
REFERENCE = ROOT / "docs" / "demo" / "reference.png"


class PreviewHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/h3_easy/api/session":
            self.send_json({"authenticated": True, "user": {"display_name": "Demo Creator", "role": "user"}, "csrf_token": "demo"})
            return
        if path == "/h3_easy/api/jobs":
            self.send_json({"jobs": [], "queue_remaining": 0, "optimization_remaining": 0})
            return
        if path == "/h3_easy/api/estimate":
            self.send_json({"estimated_run_ms": 180000, "estimated_wait_ms": 0, "queue_ahead": 0})
            return
        if path.startswith("/h3_easy/api/media"):
            self.send_file(REFERENCE)
            return
        if path == "/h3_easy/app":
            self.send_file(APP / "index.html")
            return
        prefix = "/extensions/ComfyUI-H3-Easy/app/"
        if path.startswith(prefix):
            target = APP / path.removeprefix(prefix)
            if target.resolve().is_relative_to(APP.resolve()) and target.is_file():
                self.send_file(target)
                return
        self.send_error(404)

    def do_POST(self) -> None:
        self.send_json({"error": "Read-only documentation preview"}, 403)

    def send_json(self, data: dict, status: int = 200) -> None:
        payload = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def send_file(self, path: Path) -> None:
        payload = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(path)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


if __name__ == "__main__":
    port = int(os.environ.get("H3_PREVIEW_PORT", "18765"))
    server = ThreadingHTTPServer(("127.0.0.1", port), PreviewHandler)
    print(f"Read-only demo at http://127.0.0.1:{port}/h3_easy/app", flush=True)
    server.serve_forever()
