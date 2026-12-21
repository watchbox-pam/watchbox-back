import json

import httpx
import pytest

from utils.llm_client import LlmClient, LlmError

SCHEMA = {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"]}


def make_client(handler, enabled=True):
    return LlmClient("http://llm.test/v1", "modele-test", api_key="cle", enabled=enabled,
                     transport=httpx.MockTransport(handler))


def ok(content: str):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_sends_schema_and_returns_parsed_json():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("Authorization")
        seen["body"] = json.loads(request.content)
        return ok('{"a": 1}')

    client = make_client(handler)
    assert client.chat_json("sys", "user", SCHEMA) == {"a": 1}
    assert seen["url"] == "http://llm.test/v1/chat/completions"
    assert seen["auth"] == "Bearer cle"
    assert seen["body"]["model"] == "modele-test"
    assert seen["body"]["temperature"] == 0
    assert seen["body"]["response_format"]["json_schema"]["schema"] == SCHEMA
    assert client.last_duration_ms is not None


def test_retries_once_on_invalid_json():
    calls = []

    def handler(request):
        calls.append(1)
        return ok("pas du json") if len(calls) == 1 else ok('{"a": 2}')

    assert make_client(handler).chat_json("s", "u", SCHEMA) == {"a": 2}
    assert len(calls) == 2


def test_raises_after_two_failures():
    def handler(request):
        return httpx.Response(500)

    with pytest.raises(LlmError):
        make_client(handler).chat_json("s", "u", SCHEMA)


def test_disabled_client_never_calls_the_llm():
    def handler(request):  # pragma: no cover - ne doit pas être appelé
        raise AssertionError("appel inattendu")

    with pytest.raises(LlmError):
        make_client(handler, enabled=False).chat_json("s", "u", SCHEMA)


def test_from_env(monkeypatch):
    monkeypatch.setenv("LLM_ENABLED", "true")
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:11434/v1/")
    monkeypatch.setenv("LLM_MODEL", "ministral-3:3b")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    client = LlmClient.from_env()
    assert client.enabled and client.base_url == "http://localhost:11434/v1"
    assert client.model == "ministral-3:3b" and client.api_key is None
