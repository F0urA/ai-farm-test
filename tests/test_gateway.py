"""The scripted model is not a provider. This file talks HTTP like a real one."""

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from aifarm.models.gateway import LiteLLMGateway


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        json.loads(self.rfile.read(length) or b"{}")
        body = json.dumps(
            {
                "id": "fake",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "pong"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4},
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


def test_litellm_gateway_against_a_local_openai_compatible_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        gateway = LiteLLMGateway(f"http://127.0.0.1:{port}/v1", "test-key")
        result = gateway.complete(
            model="lab-model",
            messages=[{"role": "user", "content": "ping"}],
            max_tokens=16,
            timeout=20,
        )
    finally:
        server.shutdown()
    assert result.text == "pong"
    assert result.model == "lab-model"
    assert result.prompt_tokens == 3
    assert result.completion_tokens == 1


@pytest.mark.skipif(not os.environ.get("LLM_BASE_URL"), reason="LLM_BASE_URL is not set; live provider was not called")
def test_live_provider_when_configured():
    gateway = LiteLLMGateway(os.environ["LLM_BASE_URL"], os.environ.get("LLM_API_KEY", ""))
    result = gateway.complete(
        model=os.environ["LLM_MODEL"],
        messages=[{"role": "user", "content": "Reply with the single word pong."}],
        max_tokens=16,
        timeout=60,
    )
    assert result.text
