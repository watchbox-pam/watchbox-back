"""Client minimal pour un LLM exposant l'API « compatible OpenAI ».

Fonctionne avec Ollama en local (LLM_BASE_URL=http://localhost:11434/v1),
et avec tout hébergeur du même format (vLLM, API Mistral, Hugging Face...) :
changer de modèle ou d'hébergeur = changer les variables d'environnement, pas le code.
"""
import json
import os
import time
from typing import Any, Dict, Optional

import httpx


class LlmError(Exception):
    """Le LLM est désactivé, injoignable ou a renvoyé une réponse inexploitable."""


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


class LlmClient:
    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: Optional[str] = None,
        timeout: float = 30.0,
        enabled: bool = True,
        transport: Optional[httpx.BaseTransport] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self.enabled = enabled
        self._transport = transport  # injecté par les tests (httpx.MockTransport)
        self.last_duration_ms: Optional[int] = None

    @classmethod
    def from_env(cls) -> "LlmClient":
        return cls(
            base_url=os.getenv("LLM_BASE_URL", "http://localhost:11434/v1"),
            model=os.getenv("LLM_MODEL", "ministral-3:3b"),
            api_key=os.getenv("LLM_API_KEY") or None,
            timeout=float(os.getenv("LLM_TIMEOUT_SECONDS", "30")),
            enabled=_env_bool("LLM_ENABLED", False),
        )

    def chat_json(
        self,
        system: str,
        user: str,
        schema: Dict[str, Any],
        schema_name: str = "result",
        max_tokens: int = 200,
    ) -> Dict[str, Any]:
        """Envoie un échange et impose une réponse JSON conforme à `schema`.

        Une seule nouvelle tentative en cas de JSON invalide ou d'erreur réseau.
        """
        if not self.enabled:
            raise LlmError("LLM désactivé (LLM_ENABLED)")

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
            "max_tokens": max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": schema, "strict": True},
            },
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        last_error: Optional[Exception] = None
        for _ in range(2):
            started = time.perf_counter()
            try:
                with httpx.Client(timeout=self.timeout, transport=self._transport) as client:
                    response = client.post(f"{self.base_url}/chat/completions", json=payload, headers=headers)
                    response.raise_for_status()
                content = response.json()["choices"][0]["message"]["content"]
                result = json.loads(content)
                if not isinstance(result, dict):
                    raise ValueError("la réponse n'est pas un objet JSON")
                self.last_duration_ms = int((time.perf_counter() - started) * 1000)
                return result
            except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as error:
                last_error = error
        raise LlmError(f"Réponse du LLM inexploitable : {last_error}") from last_error
