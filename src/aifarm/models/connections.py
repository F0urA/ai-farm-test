"""Saved API keys and subscription sign-ins.

The public file lists connections. Secrets live in a separate 0600 file and
are not returned by the API. At most 32 connections. A fixed provider keeps
its catalog base URL, so a saved key cannot be pointed at another host.
"""

from __future__ import annotations

import json
import re
import stat
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

import httpx

from aifarm.config import Settings
from aifarm.models.profiles import ModelProfiles
from aifarm.models.providers import PROVIDERS, public_providers

_LOCK = threading.Lock()
_MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+@:/-]{0,255}$")
_MAX = 32
_PENDING_TTL = 600
_SERVER_SIGN_IN = {"grok", "openrouter", "poe"}
_FLEXIBLE_BASE = {"custom", "ollama"}


class ConnectError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


class ConnectionBook:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.root = Path(settings.data_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.public_path = self.root / "connections.json"
        self.secret_path = self.root / "connection-secrets.json"

    def view(self) -> dict:
        with _LOCK:
            self._prune()
            return {"providers": public_providers(), "connections": self._public_rows()}

    def save(self, body: dict) -> dict:
        provider = str(body.get("provider") or "").strip()
        spec = PROVIDERS.get(provider)
        if spec is None:
            raise ConnectError(422, "Unknown provider.")
        model = str(body.get("model") or "").strip()
        if not _MODEL.match(model):
            raise ConnectError(422, "Invalid model ID.")
        base_url = _base_url(spec, str(body.get("base_url") or ""))
        fallback = str(body.get("fallback_model") or "").strip()
        if fallback and not _MODEL.match(fallback):
            raise ConnectError(422, "Invalid model ID.")
        secret = _secret_from_body(spec, body)
        with _LOCK:
            public = self._public()
            rows = list(public.get("connections") or [])
            if len(rows) >= _MAX:
                raise ConnectError(409, "Remove an unused connection first.")
            connection_id = "c_" + uuid.uuid4().hex[:16]
            row = {
                "id": connection_id,
                "provider": spec.id,
                "model": model,
                "base_url": base_url,
                "fallback_model": fallback,
                "auth": spec.auth,
            }
            rows.append(row)
            public["connections"] = rows
            if body.get("use_for_dialogue"):
                public["selected"] = connection_id
            self._write_public(public)
            secrets = self._secrets()
            secrets[connection_id] = secret
            self._write_secrets(secrets)
        if body.get("use_for_dialogue"):
            self._select_dialogue(connection_id, spec, model, base_url, fallback, secret)
        return self._one(connection_id)

    def remove(self, connection_id: str) -> dict:
        with _LOCK:
            public = self._public()
            rows = [row for row in public.get("connections") or [] if row.get("id") != connection_id]
            if len(rows) == len(public.get("connections") or []):
                raise ConnectError(404, "Unknown connection.")
            selected = public.get("selected") == connection_id
            public["connections"] = rows
            if selected:
                public["selected"] = ""
            self._write_public(public)
            secrets = self._secrets()
            secrets.pop(connection_id, None)
            self._write_secrets(secrets)
        if selected:
            ModelProfiles(self.settings).clear_dialogue()
        return {"removed": True}

    def use(self, connection_id: str) -> dict:
        with _LOCK:
            row = self._row(connection_id)
            secret = self._secrets().get(connection_id) if row else None
            if row is None or not isinstance(secret, dict):
                raise ConnectError(404, "Unknown connection.")
            public = self._public()
            public["selected"] = connection_id
            self._write_public(public)
            spec = PROVIDERS.get(str(row.get("provider") or ""))
            model = str(row.get("model") or "")
            base_url = str(row.get("base_url") or "")
            fallback = str(row.get("fallback_model") or "")
            secret = dict(secret)
        if spec is None:
            raise ConnectError(422, "Unknown provider.")
        self._select_dialogue(connection_id, spec, model, base_url, fallback, secret)
        return self._one(connection_id)

    def replace_oauth(self, connection_id: str, bundle: dict) -> None:
        with _LOCK:
            secrets = self._secrets()
            row = secrets.get(connection_id)
            if not isinstance(row, dict) or not isinstance(row.get("oauth"), dict):
                return
            row["oauth"].update(bundle)
            if bundle.get("expires_at"):
                row["expires_at"] = int(bundle["expires_at"])
            secrets[connection_id] = row
            self._write_secrets(secrets)

    def sign_in(self, body: dict, http: httpx.Client | None = None) -> dict:
        provider = str(body.get("provider") or "").strip()
        spec = PROVIDERS.get(provider)
        action = str(body.get("action") or "").strip()
        if spec is None or spec.sign_in not in _SERVER_SIGN_IN:
            raise ConnectError(409, "Browser sign-in is unavailable for this provider.")
        if action == "start":
            return self._start(spec, body, http)
        if action == "poll":
            return self._poll(spec, str(body.get("attempt_id") or ""), http)
        if action == "exchange":
            return self._exchange(spec, body, http)
        if action == "finish":
            return self._finish(spec, body)
        if action == "cancel":
            self._drop_pending(str(body.get("attempt_id") or ""))
            return {"cancelled": True}
        raise ConnectError(400, "Unknown sign-in action.")

    def list_models(self, connection_id: str, http: httpx.Client | None = None) -> dict:
        with _LOCK:
            row = self._row(connection_id)
            secret = self._secrets().get(connection_id) if row else None
        if row is None or not isinstance(secret, dict):
            raise ConnectError(404, "Unknown connection.")
        key = _bearer(secret)
        if not key:
            raise ConnectError(409, "Reconnect this provider.")
        base = str(row.get("base_url") or "")
        if not base.startswith("http://") and not base.startswith("https://"):
            raise ConnectError(409, "This provider has no model list endpoint.")
        own = http is None
        client = http or httpx.Client(timeout=30)
        try:
            response = client.get(base.rstrip("/") + "/models", headers={"Authorization": f"Bearer {key}"})
        finally:
            if own:
                client.close()
        if response.status_code != 200:
            raise ConnectError(502, f"Model list failed ({response.status_code})")
        body = response.json()
        names = []
        for item in (body.get("data") or body.get("models") or [])[:256]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("id") or item.get("slug") or "")
            if name:
                names.append(name)
        return {"models": names}

    def _start(self, spec, body: dict, http: httpx.Client | None) -> dict:
        from aifarm.models.account_oauth import new_state, openrouter_url, pkce_pair, poe_client_id, poe_url, require_loopback
        from aifarm.models.grok import request_device_code

        with _LOCK:
            self._prune()
            pending = self._secrets().get("pending")
            if isinstance(pending, dict) and len(pending) >= 8:
                raise ConnectError(429, "Too many sign-in requests.")
        attempt_id = "a_" + uuid.uuid4().hex[:16]
        if spec.sign_in == "grok":
            issued = request_device_code(http=http)
            record = {
                "provider": spec.id,
                "deadline": int(time.time()) + min(int(issued["expires_in"]), _PENDING_TTL),
                "interval": int(issued["interval"]),
                "device_code": issued["device_code"],
                "client_id": issued["client_id"],
                "busy": False,
            }
            public = {
                "attempt_id": attempt_id,
                "provider": spec.id,
                "verification_uri": issued["verification_uri_complete"] or issued["verification_uri"],
                "user_code": issued["user_code"],
                "interval": issued["interval"],
                "expires_in": issued["expires_in"],
            }
        else:
            redirect = require_loopback(str(body.get("redirect_uri") or ""))
            verifier, challenge = pkce_pair()
            state = new_state()
            if spec.sign_in == "openrouter":
                url = openrouter_url(redirect_uri=redirect, challenge=challenge, state=state)
                client_id = ""
            else:
                client_id = poe_client_id()
                url = poe_url(redirect_uri=redirect, challenge=challenge, state=state, client_id=client_id)
            record = {
                "provider": spec.id,
                "deadline": int(time.time()) + _PENDING_TTL,
                "verifier": verifier,
                "state": state,
                "redirect_uri": redirect,
                "client_id": client_id,
                "busy": False,
            }
            public = {"attempt_id": attempt_id, "provider": spec.id, "authorization_url": url, "state": state}
        self._put_pending(attempt_id, record)
        return public

    def _poll(self, spec, attempt_id: str, http: httpx.Client | None) -> dict:
        from aifarm.models.grok import poll_device_code

        if spec.sign_in != "grok":
            raise ConnectError(400, "This sign-in does not poll.")
        record = self._claim_pending(attempt_id, spec.id)
        try:
            result = poll_device_code(device_code=record["device_code"], client=record["client_id"], http=http)
        except Exception:
            self._release_pending(attempt_id)
            raise
        status = result["status"]
        if status == "authorized":
            record["tokens"] = result["tokens"]
            record["busy"] = False
            self._put_pending(attempt_id, record)
            return {"status": "authorized", "attempt_id": attempt_id}
        if status == "slow_down":
            record["interval"] = int(record.get("interval") or 5) + 5
        record["busy"] = False
        if status in {"denied", "expired"}:
            self._drop_pending(attempt_id)
            raise ConnectError(409, "Grok sign-in was denied." if status == "denied" else "Grok sign-in expired.")
        self._put_pending(attempt_id, record)
        return {"status": "pending", "attempt_id": attempt_id, "interval": int(record.get("interval") or 5)}

    def _exchange(self, spec, body: dict, http: httpx.Client | None) -> dict:
        from aifarm.models.account_oauth import exchange_openrouter, exchange_poe

        if spec.sign_in == "grok":
            raise ConnectError(400, "Grok sign-in uses poll.")
        attempt_id = str(body.get("attempt_id") or "")
        record = self._claim_pending(attempt_id, spec.id)
        if str(body.get("state") or "") != record.get("state"):
            self._drop_pending(attempt_id)
            raise ConnectError(400, "Sign-in state did not match.")
        code = str(body.get("code") or "")
        if not code or len(code) > 2048:
            self._drop_pending(attempt_id)
            raise ConnectError(400, "Sign-in code was rejected.")
        try:
            if spec.sign_in == "openrouter":
                key = exchange_openrouter(code=code, verifier=record["verifier"], http=http)
                expires_at = 0
            else:
                issued = exchange_poe(
                    code=code,
                    verifier=record["verifier"],
                    redirect_uri=record["redirect_uri"],
                    client_id=record.get("client_id") or "",
                    http=http,
                )
                key = issued["api_key"]
                expires_at = int(time.time()) + int(issued["expires_in"]) if issued.get("expires_in") else 0
        except Exception:
            self._drop_pending(attempt_id)
            raise
        record.pop("verifier", None)
        record["busy"] = False
        record["api_key"] = key
        record["expires_at"] = expires_at
        self._put_pending(attempt_id, record)
        return {"status": "authorized", "attempt_id": attempt_id}

    def _finish(self, spec, body: dict) -> dict:
        model = str(body.get("model") or "").strip()
        if not _MODEL.match(model):
            raise ConnectError(422, "Invalid model ID.")
        attempt_id = str(body.get("attempt_id") or "")
        with _LOCK:
            secrets = self._secrets()
            pending = secrets.get("pending") if isinstance(secrets.get("pending"), dict) else {}
            record = pending.get(attempt_id)
            if not isinstance(record, dict) or record.get("provider") != spec.id or int(record.get("deadline") or 0) < int(time.time()):
                raise ConnectError(400, "Sign-in expired. Start again.")
            pending.pop(attempt_id, None)
            secrets["pending"] = pending
            self._write_secrets(secrets)
        model = str(body.get("model") or "").strip()
        if spec.sign_in == "grok":
            tokens = record.get("tokens") if isinstance(record.get("tokens"), dict) else {}
            from aifarm.models.grok import PLAN_SCOPE

            if PLAN_SCOPE not in (tokens.get("scopes") or []):
                raise ConnectError(409, "Grok subscription access was not granted. Sign in again.")
            payload = {
                "provider": spec.id,
                "model": model,
                "grok": tokens,
                "use_for_dialogue": bool(body.get("use_for_dialogue")),
            }
        else:
            payload = {
                "provider": spec.id,
                "model": model,
                "api_key": str(record.get("api_key") or ""),
                "expires_at": int(record.get("expires_at") or 0),
                "use_for_dialogue": bool(body.get("use_for_dialogue")),
            }
        try:
            return self.save(payload)
        except Exception:
            self._put_pending(attempt_id, record)
            raise

    def _select_dialogue(self, connection_id: str, spec, model: str, base_url: str, fallback: str, secret: dict) -> None:
        payload = {
            "provider": spec.id,
            "model": model,
            "base_url": base_url,
            "fallback_model": fallback,
            "connection_id": connection_id,
        }
        if secret.get("oauth"):
            payload[spec.sign_in] = secret["oauth"]
        elif secret.get("api_key"):
            payload["api_key"] = secret["api_key"]
        ModelProfiles(self.settings).save_dialogue(payload)

    def _public_rows(self) -> list[dict]:
        public = self._public()
        secrets = self._secrets()
        selected = public.get("selected") or ""
        rows = []
        now = int(time.time())
        for row in public.get("connections") or []:
            secret = secrets.get(row.get("id"))
            expires = int(secret.get("expires_at") or 0) if isinstance(secret, dict) else 0
            ready = bool(row.get("model")) and bool(_bearer(secret)) and (expires == 0 or expires > now)
            rows.append(
                {
                    "id": row.get("id"),
                    "provider": row.get("provider"),
                    "model": row.get("model") or "",
                    "base_url": row.get("base_url") or "",
                    "fallback_model": row.get("fallback_model") or "",
                    "auth": row.get("auth") or "",
                    "ready": ready,
                    "selected": row.get("id") == selected,
                    "expires_at": expires,
                }
            )
        return rows

    def _one(self, connection_id: str) -> dict:
        for row in self._public_rows():
            if row["id"] == connection_id:
                return row
        raise ConnectError(404, "Unknown connection.")

    def _row(self, connection_id: str) -> dict | None:
        for row in self._public().get("connections") or []:
            if row.get("id") == connection_id:
                return row
        return None

    def _claim_pending(self, attempt_id: str, provider: str) -> dict:
        with _LOCK:
            self._prune()
            secrets = self._secrets()
            pending = secrets.get("pending") if isinstance(secrets.get("pending"), dict) else {}
            record = pending.get(attempt_id)
            if not isinstance(record, dict) or record.get("provider") != provider:
                raise ConnectError(400, "Sign-in expired. Start again.")
            if record.get("busy"):
                raise ConnectError(409, "Sign-in is already in progress.")
            record["busy"] = True
            pending[attempt_id] = record
            secrets["pending"] = pending
            self._write_secrets(secrets)
            return dict(record)

    def _release_pending(self, attempt_id: str) -> None:
        with _LOCK:
            secrets = self._secrets()
            pending = secrets.get("pending") if isinstance(secrets.get("pending"), dict) else {}
            record = pending.get(attempt_id)
            if isinstance(record, dict):
                record["busy"] = False
                pending[attempt_id] = record
                secrets["pending"] = pending
                self._write_secrets(secrets)

    def _put_pending(self, attempt_id: str, record: dict) -> None:
        with _LOCK:
            secrets = self._secrets()
            pending = secrets.get("pending") if isinstance(secrets.get("pending"), dict) else {}
            pending[attempt_id] = record
            secrets["pending"] = pending
            self._write_secrets(secrets)

    def _drop_pending(self, attempt_id: str) -> None:
        with _LOCK:
            secrets = self._secrets()
            pending = secrets.get("pending") if isinstance(secrets.get("pending"), dict) else {}
            pending.pop(attempt_id, None)
            secrets["pending"] = pending
            self._write_secrets(secrets)

    def _prune(self) -> None:
        secrets = self._secrets()
        pending = secrets.get("pending") if isinstance(secrets.get("pending"), dict) else {}
        now = int(time.time())
        kept = {key: value for key, value in pending.items() if isinstance(value, dict) and int(value.get("deadline") or 0) >= now}
        if kept != pending:
            secrets["pending"] = kept
            self._write_secrets(secrets)

    def _public(self) -> dict:
        if not self.public_path.is_file():
            return {"connections": [], "selected": ""}
        data = json.loads(self.public_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"connections": [], "selected": ""}

    def _secrets(self) -> dict:
        if not self.secret_path.is_file():
            return {}
        data = json.loads(self.secret_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}

    def _write_public(self, data: dict) -> None:
        self.public_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        self.public_path.chmod(stat.S_IRUSR | stat.S_IWUSR)

    def _write_secrets(self, data: dict) -> None:
        self.secret_path.write_text(json.dumps(data) + "\n", encoding="utf-8")
        self.secret_path.chmod(stat.S_IRUSR | stat.S_IWUSR)


def _base_url(spec, requested: str) -> str:
    if spec.id in _FLEXIBLE_BASE:
        url = (requested or spec.default_base_url).strip()
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username:
            raise ConnectError(422, "Base URL was rejected.")
        return url.rstrip("/")
    pinned = (spec.default_base_url or "").rstrip("/")
    cleaned = requested.strip().rstrip("/")
    # Anthropic uses LiteLLM's native client. A saved key must not carry a base URL.
    if spec.wire == "anthropic":
        if cleaned:
            raise ConnectError(422, "Base URL is fixed for this provider.")
        return ""
    if cleaned and cleaned != pinned:
        raise ConnectError(422, "Base URL is fixed for this provider.")
    if not pinned:
        raise ConnectError(422, "Base URL is required.")
    return pinned


def _secret_from_body(spec, body: dict) -> dict:
    if spec.sign_in == "chatgpt":
        bundle = body.get("chatgpt") if isinstance(body.get("chatgpt"), dict) else None
        if not bundle or "chatgpt.tokens.use.direct" not in (bundle.get("scopes") or []):
            raise ConnectError(409, "ChatGPT plan usage was not granted.")
        return {"oauth": _oauth(bundle), "expires_at": int(bundle.get("expires_at") or 0)}
    if spec.sign_in == "grok":
        bundle = body.get("grok") if isinstance(body.get("grok"), dict) else None
        if not bundle or "grok-cli:access" not in (bundle.get("scopes") or []):
            raise ConnectError(409, "Grok subscription access was not granted.")
        return {"oauth": _oauth(bundle), "expires_at": int(bundle.get("expires_at") or 0)}
    key = str(body.get("api_key") or "")
    if spec.key_required and not _key_ok(key):
        raise ConnectError(422, "Invalid provider key.")
    if key and not _key_ok(key):
        raise ConnectError(422, "Invalid provider key.")
    return {"api_key": key, "expires_at": int(body.get("expires_at") or 0)}


def _oauth(bundle: dict) -> dict:
    oauth = {
        "access_token": str(bundle.get("access_token") or ""),
        "refresh_token": str(bundle.get("refresh_token") or ""),
        "client_id": str(bundle.get("client_id") or ""),
        "expires_at": int(bundle.get("expires_at") or 0),
        "scopes": [str(item) for item in (bundle.get("scopes") or [])],
    }
    if bundle.get("id_token"):
        oauth["id_token"] = str(bundle["id_token"])
    return oauth


def _bearer(secret) -> str:
    if not isinstance(secret, dict):
        return ""
    if secret.get("api_key"):
        return str(secret["api_key"])
    oauth = secret.get("oauth")
    if isinstance(oauth, dict):
        return str(oauth.get("access_token") or "")
    return ""


def _key_ok(key: str) -> bool:
    return 0 < len(key) <= 4096 and all(33 <= ord(char) <= 126 for char in key)
