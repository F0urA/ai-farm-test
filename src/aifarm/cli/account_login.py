"""Loopback callback for account sign-in. 127.0.0.1 only. The code is not printed."""

from __future__ import annotations

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


class Loopback:
    def __init__(self) -> None:
        self.box: dict = {}
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(self.box))
        port = self.server.server_address[1]
        self.redirect = f"http://127.0.0.1:{port}/auth/callback"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def wait(self, state: str, timeout: int = 300) -> str:
        deadline = time.time() + timeout
        while time.time() < deadline and "query" not in self.box:
            time.sleep(0.2)
        query = self.box.get("query") or {}
        if query.get("error"):
            raise RuntimeError("Sign-in was denied.")
        if query.get("state") != state or not query.get("code"):
            raise RuntimeError("Sign-in did not return a matching code.")
        return str(query["code"])

    def close(self) -> None:
        self.server.shutdown()


def _handler(box: dict):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != "/auth/callback":
                self.send_response(404)
                self.end_headers()
                return
            box["query"] = {key: values[0] for key, values in parse_qs(parsed.query).items()}
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"AI Farm received the sign-in. You can close this tab.")

        def log_message(self, fmt: str, *args) -> None:
            return

    return Handler
