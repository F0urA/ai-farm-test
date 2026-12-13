"""HTTP client. The CLI never opens the farm database."""

from __future__ import annotations

import httpx


class ApiError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


class FarmClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout: float = 30.0,
        verify: bool = True,
        transport: httpx.BaseTransport | None = None,
        http: object | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self._owned = http is None
        self._http = http or httpx.Client(
            base_url=self.base_url,
            timeout=timeout,
            verify=verify,
            transport=transport,
        )

    def close(self) -> None:
        if self._owned:
            self._http.close()

    def request(self, method: str, path: str, json: object | None = None, *, auth: bool = True) -> object:
        headers = {"Authorization": f"Bearer {self.token}"} if auth else {}
        try:
            response = self._http.request(method, path, json=json, headers=headers)
        except httpx.HTTPError as exc:
            raise ApiError(0, f"backend unreachable ({exc.__class__.__name__})") from None
        if response.status_code >= 400:
            detail = response.text
            try:
                body = response.json()
                if isinstance(body, dict) and "detail" in body:
                    detail = str(body["detail"])
            except Exception:
                pass
            raise ApiError(response.status_code, detail)
        if not response.content:
            return None
        return response.json()

    def health(self) -> dict:
        body = self.request("GET", "/health", auth=False)
        return body if isinstance(body, dict) else {}

    def control(self) -> dict:
        body = self.request("GET", "/api/v1/control")
        return body if isinstance(body, dict) else {}

    def agents(self) -> list[dict]:
        body = self.request("GET", "/api/v1/agents")
        return list(body) if isinstance(body, list) else []

    def tasks(self) -> list[dict]:
        body = self.request("GET", "/api/v1/tasks")
        return list(body) if isinstance(body, list) else []

    def task(self, task_id: str) -> dict:
        body = self.request("GET", f"/api/v1/tasks/{task_id}")
        return body if isinstance(body, dict) else {}

    def profiles(self) -> list[dict]:
        body = self.request("GET", "/api/v1/profiles")
        return list(body) if isinstance(body, list) else []

    def usage(self) -> dict:
        body = self.request("GET", "/api/v1/usage")
        return body if isinstance(body, dict) else {}

    def services(self) -> list[dict]:
        body = self.request("GET", "/api/v1/services")
        return list(body) if isinstance(body, list) else []

    def audit(self) -> list[dict]:
        body = self.request("GET", "/api/v1/audit")
        return list(body) if isinstance(body, list) else []

    def approvals(self) -> list[dict]:
        body = self.request("GET", "/api/v1/approvals")
        return list(body) if isinstance(body, list) else []

    def command(self, agent_id: str, command: str) -> dict:
        body = self.request("POST", f"/api/v1/agents/{agent_id}/commands", {"command": command})
        return body if isinstance(body, dict) else {}

    def create_agent(self, payload: dict) -> dict:
        body = self.request("POST", "/api/v1/agents", payload)
        return body if isinstance(body, dict) else {}

    def clone_agent(self, agent_id: str, name: str) -> dict:
        body = self.request("POST", f"/api/v1/agents/{agent_id}/clone", {"name": name})
        return body if isinstance(body, dict) else {}

    def delete_agent(self, agent_id: str) -> dict:
        body = self.request("DELETE", f"/api/v1/agents/{agent_id}")
        return body if isinstance(body, dict) else {}

    def patch_agent(self, agent_id: str, payload: dict) -> dict:
        body = self.request("PATCH", f"/api/v1/agents/{agent_id}", payload)
        return body if isinstance(body, dict) else {}

    def cancel_task(self, task_id: str) -> dict:
        body = self.request("POST", f"/api/v1/tasks/{task_id}/cancel")
        return body if isinstance(body, dict) else {}

    def preview_profile(self, name: str) -> dict:
        body = self.request("GET", f"/api/v1/profiles/{name}/preview")
        return body if isinstance(body, dict) else {}

    def apply_profile(self, name: str) -> dict:
        body = self.request("POST", f"/api/v1/profiles/{name}/apply")
        return body if isinstance(body, dict) else {}

    def kill(self) -> dict:
        body = self.request("POST", "/api/v1/control/kill")
        return body if isinstance(body, dict) else {}

    def resume_farm(self) -> dict:
        body = self.request("POST", "/api/v1/control/resume")
        return body if isinstance(body, dict) else {}

    def models(self) -> dict:
        body = self.request("GET", "/api/v1/models")
        return body if isinstance(body, dict) else {}

    def save_dialogue(self, payload: dict) -> dict:
        body = self.request("PUT", "/api/v1/models/dialogue", payload)
        return body if isinstance(body, dict) else {}

    def check_model(self, payload: dict) -> dict:
        body = self.request("POST", "/api/v1/models/check", payload)
        return body if isinstance(body, dict) else {}

    def connections(self) -> dict:
        body = self.request("GET", "/api/v1/connections")
        return body if isinstance(body, dict) else {}

    def save_connection(self, payload: dict) -> dict:
        body = self.request("POST", "/api/v1/connections", payload)
        return body if isinstance(body, dict) else {}

    def delete_connection(self, connection_id: str) -> dict:
        body = self.request("DELETE", f"/api/v1/connections/{connection_id}")
        return body if isinstance(body, dict) else {}

    def connection_sign_in(self, payload: dict) -> dict:
        body = self.request("POST", "/api/v1/connections/sign-in", payload)
        return body if isinstance(body, dict) else {}

    def lead(self, messages: list[dict], model: str | None = None) -> dict:
        body = self.request("POST", "/api/v1/lead", {"messages": messages, "model": model})
        return body if isinstance(body, dict) else {}

    def consult(self, messages: list[dict], model: str | None) -> dict:
        body = self.request("POST", "/api/v1/consult", {"messages": messages, "model": model, "stream": False})
        return body if isinstance(body, dict) else {}

    def consult_events(self, messages: list[dict], model: str | None):
        """Yield SSE objects. A non-stream JSON body becomes one done event."""

        import json

        payload = {"messages": messages, "model": model, "stream": True}
        headers = {"Authorization": f"Bearer {self.token}"}
        if not self._owned:
            response = self._http.request("POST", "/api/v1/consult", json=payload, headers=headers)
            if response.status_code >= 400:
                detail = _detail(response)
                raise ApiError(response.status_code, detail)
            ctype = response.headers.get("content-type", "")
            text = response.text
            if "text/event-stream" not in ctype:
                data = json.loads(text)
                yield {"done": True, **data}
                return
            for event in _parse_sse(text):
                yield event
            return
        try:
            with self._http.stream("POST", "/api/v1/consult", json=payload, headers=headers) as response:
                if response.status_code >= 400:
                    response.read()
                    raise ApiError(response.status_code, _detail(response))
                ctype = response.headers.get("content-type", "")
                if "text/event-stream" not in ctype:
                    raw = response.read()
                    data = json.loads(raw.decode())
                    yield {"done": True, **data}
                    return
                for line in response.iter_lines():
                    if isinstance(line, bytes):
                        line = line.decode()
                    if not line or not line.startswith("data:"):
                        continue
                    yield json.loads(line.split(":", 1)[1].strip())
        except httpx.HTTPError as exc:
            raise ApiError(0, f"backend unreachable ({exc.__class__.__name__})") from None


def _detail(response) -> str:
    try:
        body = response.json()
        if isinstance(body, dict) and "detail" in body:
            return str(body["detail"])
    except Exception:
        pass
    return getattr(response, "text", "") or "request failed"


def _parse_sse(text: str):
    import json

    for line in text.splitlines():
        if line.startswith("data:"):
            yield json.loads(line.split(":", 1)[1].strip())
