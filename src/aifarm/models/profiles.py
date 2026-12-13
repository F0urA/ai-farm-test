"""Dialogue provider settings on the server. Secrets stay out of the JSON the API returns."""

from __future__ import annotations

import json
import stat
from datetime import datetime, timezone
from pathlib import Path

from aifarm.config import Settings
from aifarm.models.providers import PROVIDERS


class ModelProfiles:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.root = Path(settings.data_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.public_path = self.root / "models.json"
        self.secret_path = self.root / "model-secrets.json"

    def view(self) -> dict:
        public = self._public()
        secrets = self._secrets()
        dialogue = dict(public.get("dialogue") or self._from_env())
        key = secrets.get("dialogue") or self.settings.llm_api_key
        oauth = secrets.get("chatgpt") if isinstance(secrets.get("chatgpt"), dict) else {}
        grok = secrets.get("grok") if isinstance(secrets.get("grok"), dict) else {}
        if dialogue.get("provider") == "chatgpt":
            dialogue["key_set"] = bool(oauth.get("access_token")) and "chatgpt.tokens.use.direct" in (oauth.get("scopes") or [])
            dialogue["plan_usage"] = dialogue["key_set"]
        elif dialogue.get("provider") == "grok":
            dialogue["key_set"] = bool(grok.get("access_token")) and "grok-cli:access" in (grok.get("scopes") or [])
            dialogue["plan_usage"] = dialogue["key_set"]
        else:
            dialogue["key_set"] = bool(key)
        dialogue.pop("api_key", None)
        return {
            "providers": _provider_rows(),
            "dialogue": dialogue,
            "last_check": public.get("last_check"),
            "agents_unchanged_note": "Saving the dialogue model does not change agent models.",
        }

    def dialogue_call(self) -> dict | None:
        public = self._public()
        dialogue = dict(public.get("dialogue") or self._from_env())
        provider = str(dialogue.get("provider") or "")
        model = str(dialogue.get("model") or "")
        if not provider or not model:
            return None
        secrets = self._secrets()
        key = str(secrets.get("dialogue") or "") if not isinstance(secrets.get("dialogue"), dict) else ""
        if not key:
            key = self.settings.llm_api_key or ""
        spec = PROVIDERS.get(provider)
        if spec is None:
            return None
        oauth = secrets.get("chatgpt") if isinstance(secrets.get("chatgpt"), dict) else {}
        connection_id = str(dialogue.get("connection_id") or "")
        if spec.wire == "chatgpt":
            if "chatgpt.tokens.use.direct" not in (oauth.get("scopes") or []):
                return None
            return {
                "provider": provider,
                "model": model,
                "base_url": "https://api.openai.com/v1",
                "api_key": "",
                "fallback_model": "",
                "oauth": oauth,
                "connection_id": connection_id,
            }
        if spec.sign_in == "grok":
            grok = secrets.get("grok") if isinstance(secrets.get("grok"), dict) else {}
            if "grok-cli:access" not in (grok.get("scopes") or []) or not grok.get("access_token"):
                return None
            return {
                "provider": provider,
                "model": model,
                "base_url": str(dialogue.get("base_url") or spec.default_base_url),
                "api_key": str(grok.get("access_token") or ""),
                "fallback_model": str(dialogue.get("fallback_model") or ""),
                "oauth": grok,
                "connection_id": connection_id,
            }
        if spec.key_required and not key:
            return None
        return {
            "provider": provider,
            "model": model,
            "base_url": str(dialogue.get("base_url") or spec.default_base_url),
            "api_key": key,
            "fallback_model": str(dialogue.get("fallback_model") or ""),
        }

    def save_dialogue(self, body: dict) -> dict:
        provider = str(body.get("provider") or "").strip()
        if provider not in PROVIDERS:
            raise ValueError(f"unknown provider {provider}")
        spec = PROVIDERS[provider]
        model = str(body.get("model") or "").strip()
        if not model:
            raise ValueError("model name is empty")
        base_url = str(body.get("base_url") or spec.default_base_url).strip()
        if spec.wire == "openai" and not base_url:
            raise ValueError("base URL is required")
        fallback = str(body.get("fallback_model") or "").strip()
        public = self._public()
        dialogue = {
            "provider": provider,
            "base_url": base_url or spec.default_base_url,
            "model": model,
            "fallback_model": fallback,
        }
        if body.get("connection_id"):
            dialogue["connection_id"] = str(body["connection_id"])
        public["dialogue"] = dialogue
        self._write_public(public)
        secrets = self._secrets()
        if spec.wire == "chatgpt":
            bundle = body.get("chatgpt") if isinstance(body.get("chatgpt"), dict) else None
            if bundle:
                secrets["chatgpt"] = {
                    "access_token": str(bundle.get("access_token") or ""),
                    "refresh_token": str(bundle.get("refresh_token") or ""),
                    "client_id": str(bundle.get("client_id") or ""),
                    "expires_at": int(bundle.get("expires_at") or 0),
                    "id_token": str(bundle.get("id_token") or ""),
                    "scopes": list(bundle.get("scopes") or []),
                }
                self._write_secrets(secrets)
        elif spec.sign_in == "grok":
            bundle = body.get("grok") if isinstance(body.get("grok"), dict) else None
            if bundle:
                secrets["grok"] = {
                    "access_token": str(bundle.get("access_token") or ""),
                    "refresh_token": str(bundle.get("refresh_token") or ""),
                    "client_id": str(bundle.get("client_id") or ""),
                    "expires_at": int(bundle.get("expires_at") or 0),
                    "scopes": list(bundle.get("scopes") or []),
                }
                self._write_secrets(secrets)
        elif body.get("api_key"):
            secrets["dialogue"] = str(body["api_key"])
            self._write_secrets(secrets)
        return self.view()["dialogue"]

    def replace_chatgpt(self, bundle: dict) -> None:
        self.replace_oauth("chatgpt", bundle)

    def replace_oauth(self, provider: str, bundle: dict) -> None:
        if provider not in {"chatgpt", "grok"}:
            raise ValueError(f"unknown oauth provider {provider}")
        secrets = self._secrets()
        current = secrets.get(provider) if isinstance(secrets.get(provider), dict) else {}
        current.update(bundle)
        secrets[provider] = current
        self._write_secrets(secrets)

    def clear_dialogue(self) -> None:
        public = self._public()
        provider = str((public.get("dialogue") or {}).get("provider") or "")
        public["dialogue"] = {"provider": "", "base_url": "", "model": "", "fallback_model": "", "connection_id": ""}
        self._write_public(public)
        secrets = self._secrets()
        secrets.pop("dialogue", None)
        if provider in {"chatgpt", "grok"}:
            secrets.pop(provider, None)
        self._write_secrets(secrets)

    def remember_check(self, *, ok: bool, detail: str) -> None:
        public = self._public()
        public["last_check"] = {
            "ok": ok,
            "detail": detail[:300],
            "at": datetime.now(timezone.utc).isoformat(),
        }
        self._write_public(public)

    def _from_env(self) -> dict:
        if not self.settings.llm_base_url or not self.settings.llm_model:
            return {"provider": "", "base_url": "", "model": "", "fallback_model": ""}
        return {
            "provider": "custom",
            "base_url": self.settings.llm_base_url,
            "model": self.settings.llm_model,
            "fallback_model": self.settings.llm_fallback_model,
        }

    def _public(self) -> dict:
        if not self.public_path.is_file():
            return {}
        data = json.loads(self.public_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}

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


def _provider_rows() -> list[dict]:
    from aifarm.models.providers import public_providers

    return public_providers()
