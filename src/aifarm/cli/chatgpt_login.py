"""Browser sign-in on this machine. The loopback callback is 127.0.0.1 only."""

from __future__ import annotations

import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from aifarm.cli.config import config_dir
from aifarm.models.chatgpt import authorize_url, exchange_code, list_model_slugs, new_oauth_attempt, plan_granted

AGENT_NAME = "AI Farm"


def host_id() -> str:
    path = config_dir() / "chatgpt-host-id"
    if path.is_file():
        return path.read_text(encoding="utf-8").strip()
    value = "urn:uuid:" + str(uuid.uuid4())
    path.write_text(value + "\n", encoding="utf-8")
    path.chmod(0o600)
    return value


def sign_in(saved_client_id: str = "") -> dict:
    attempt = new_oauth_attempt()
    client_id = saved_client_id or "dynamic_agent_client"
    box: dict = {}
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(box, attempt["state"]))
    port = server.server_address[1]
    redirect = f"http://127.0.0.1:{port}/auth/callback"
    url = authorize_url(
        client_id=client_id,
        redirect_uri=redirect,
        host_id=host_id(),
        attempt=attempt,
        agent_name=AGENT_NAME,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print("Continue with ChatGPT")
    print("Open this URL if the browser does not:")
    print(url)
    webbrowser.open(url)
    deadline = time.time() + 300
    while time.time() < deadline and "query" not in box:
        time.sleep(0.2)
    server.shutdown()
    query = box.get("query") or {}
    if query.get("error"):
        raise RuntimeError("ChatGPT sign-in was denied. Plan usage stays off.")
    if query.get("state") != attempt["state"] or not query.get("code"):
        raise RuntimeError("ChatGPT sign-in did not return a matching code.")
    issued = query.get("client_id") or saved_client_id
    if client_id == "dynamic_agent_client" and not issued:
        raise RuntimeError("ChatGPT registration did not return a client id.")
    if saved_client_id and query.get("client_id") and query["client_id"] != saved_client_id:
        raise RuntimeError("ChatGPT returned a different client id. Sign-in was discarded.")
    token = exchange_code(client_id=issued, code=query["code"], verifier=attempt["verifier"], redirect_uri=redirect)
    scopes = str(token.get("scope") or "").split()
    bundle = {
        "access_token": token.get("access_token") or "",
        "refresh_token": token.get("refresh_token") or "",
        "client_id": issued,
        "expires_at": int(time.time()) + int(token.get("expires_in") or 3600),
        "id_token": token.get("id_token") or "",
        "scopes": scopes,
    }
    models = []
    if plan_granted(token) and bundle["access_token"]:
        try:
            models = list_model_slugs(bundle["access_token"])
        except Exception:
            models = []
    return {"chatgpt": bundle, "plan_usage": plan_granted(token), "models": models}


def _handler(box: dict, expected_state: str):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != "/auth/callback":
                self.send_response(404)
                self.end_headers()
                return
            query = {key: values[0] for key, values in parse_qs(parsed.query).items()}
            if query.get("state") != expected_state:
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b"state did not match")
                return
            box["query"] = query
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"AI Farm received the ChatGPT sign-in. You can close this tab.")

        def log_message(self, fmt: str, *args) -> None:
            return

    return Handler
