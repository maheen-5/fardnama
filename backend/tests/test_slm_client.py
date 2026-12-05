"""Tests for the SLM client (app/services/slm_client.py).

Ollama is faked with httpx.MockTransport, so no model is needed."""
import json

import httpx
import pytest

from app.services.slm_client import (
    DEFAULT_MODEL, OllamaClient, SLMError, SLMUnavailable, get_slm_client, reset_slm_client,
)

OK_BODY = {
    "model": DEFAULT_MODEL, "response": "  SUMMARY: two screenshots were uploaded.  ",
    "done_reason": "stop", "prompt_eval_count": 322, "eval_count": 113,
    "load_duration": 12_364_371_800, "prompt_eval_duration": 28_882_255_000,
    "eval_duration": 39_469_722_000, "total_duration": 80_759_948_800,
}


def client_with(handler, **kwargs):
    return OllamaClient(http=httpx.Client(transport=httpx.MockTransport(handler)), **kwargs)


def test_generate_sends_reproducible_settings_and_parses_timing():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=OK_BODY)

    result = client_with(handler, threads=2).generate("prompt text", system="be factual",
                                                      max_tokens=200)
    body = seen["body"]
    assert seen["url"].endswith("/api/generate")
    assert body["model"] == DEFAULT_MODEL and body["stream"] is False
    assert body["system"] == "be factual" and body["prompt"] == "prompt text"
    assert body["options"]["temperature"] == 0 and body["options"]["seed"] == 0
    assert body["options"]["num_thread"] == 2 and body["options"]["num_predict"] == 200
    assert result.text == "SUMMARY: two screenshots were uploaded."
    assert (result.prompt_tokens, result.output_tokens) == (322, 113)
    assert result.total_seconds == pytest.approx(80.76, abs=0.01)
    assert result.output_tokens_per_second == pytest.approx(2.86, abs=0.01)


def test_settings_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("FARDNAMA_SLM_URL", "http://vm.example:9999/")
    monkeypatch.setenv("FARDNAMA_SLM_MODEL", "other-model")
    monkeypatch.setenv("FARDNAMA_SLM_THREADS", "4")
    monkeypatch.setenv("FARDNAMA_SLM_TIMEOUT", "60")
    c = OllamaClient(http=httpx.Client())
    assert (c.base_url, c.model, c.threads, c.timeout) == (
        "http://vm.example:9999", "other-model", 4, 60.0)


def test_stop_sequences_are_passed():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=OK_BODY)

    client_with(handler).generate("p", stop=["\n\n"])
    assert seen["body"]["options"]["stop"] == ["\n\n"]


@pytest.mark.parametrize("exc", [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")])
def test_unreachable_or_slow_ollama_is_unavailable(exc):
    def handler(request):
        raise exc
    with pytest.raises(SLMUnavailable):
        client_with(handler).generate("p")


def test_missing_model_says_how_to_fix_it():
    with pytest.raises(SLMUnavailable, match="ollama pull"):
        client_with(lambda r: httpx.Response(404, json={"error": "not found"})).generate("p")


@pytest.mark.parametrize("response", [
    httpx.Response(500, json={"error": "boom"}),
    httpx.Response(200, content=b"not json"),
    httpx.Response(200, json={"done": True}),
])
def test_unusable_answers_raise_slm_error(response):
    with pytest.raises(SLMError):
        client_with(lambda r: response).generate("p")


def test_health_reports_whether_the_model_is_pulled():
    tags = {"models": [{"name": DEFAULT_MODEL}, {"name": "llama3:8b"}]}
    assert client_with(lambda r: httpx.Response(200, json=tags)).health() == {
        "reachable": True, "model": DEFAULT_MODEL, "model_available": True}
    assert client_with(lambda r: httpx.Response(200, json={"models": []})).health()[
        "model_available"] is False


def test_health_never_raises_when_ollama_is_down():
    def handler(request):
        raise httpx.ConnectError("refused")
    assert client_with(handler).health()["reachable"] is False


def test_get_slm_client_is_cached(monkeypatch):
    reset_slm_client()
    try:
        assert get_slm_client() is get_slm_client()
    finally:
        reset_slm_client()
