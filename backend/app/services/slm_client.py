"""Shared SLM layer, part 1: one interface to the self-hosted small language model (Section 15).

Every SLM role (Evidence Summarizer in FYP-1; Legal Mapper and Report Generator in FYP-2) talks
to the model through SLMClient, never to Ollama directly. That keeps the runtime replaceable and
the settings in one place.

Runtime
  Ollama, serving Phi-4-mini (phi4-mini:3.8b-q4_K_M, about 3.1 GB in memory). The FYP-1 spike
  measured about 75 to 80 s per short summary on 2 CPU threads, so callers must run the SLM in a
  background job, one request at a time.

Settings (environment variables)
  FARDNAMA_SLM_URL       Ollama address                default http://127.0.0.1:11434
  FARDNAMA_SLM_MODEL     model tag                     default phi4-mini:3.8b-q4_K_M
  FARDNAMA_SLM_THREADS   CPU threads (2 OCPU on the Oracle Always Free VM)     default 2
  FARDNAMA_SLM_TIMEOUT   seconds before a request is abandoned                  default 300
  FARDNAMA_SLM_CTX       context window in tokens                               default 4096

Reproducibility
  temperature 0 and a fixed seed, so the same prompt gives the same text. The spike confirmed
  identical output across runs, which matters for evidence.

Errors
  SLMUnavailable  Ollama is not running, the model is not pulled, or the request timed out.
                  The caller can retry later; the API should answer 503.
  SLMError        Ollama answered, but not with a usable result.
  Prompts and outputs are never logged here: they contain evidence text.
"""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from typing import Optional, Protocol, Sequence

import httpx

ENV_URL = "FARDNAMA_SLM_URL"
ENV_MODEL = "FARDNAMA_SLM_MODEL"
ENV_THREADS = "FARDNAMA_SLM_THREADS"
ENV_TIMEOUT = "FARDNAMA_SLM_TIMEOUT"
ENV_CTX = "FARDNAMA_SLM_CTX"

DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "phi4-mini:3.8b-q4_K_M"
DEFAULT_THREADS = 2
DEFAULT_TIMEOUT = 300.0
DEFAULT_CTX = 4096
DEFAULT_MAX_TOKENS = 256
SEED = 0


class SLMUnavailable(RuntimeError):
    """The model cannot be reached right now (not running, not pulled, timed out)."""


class SLMError(RuntimeError):
    """The model answered, but the answer cannot be used."""


@dataclass(frozen=True)
class SLMResult:
    """Text plus the timing Ollama reports, in seconds."""

    text: str
    model: str
    prompt_tokens: int
    output_tokens: int
    load_seconds: float
    prompt_seconds: float
    output_seconds: float
    total_seconds: float
    done_reason: Optional[str]

    @property
    def output_tokens_per_second(self) -> Optional[float]:
        return round(self.output_tokens / self.output_seconds, 2) if self.output_seconds else None


class SLMClient(Protocol):
    """What every role needs from the model. Tests use a fake that follows this shape."""

    model: str

    def generate(self, prompt: str, *, system: Optional[str] = None,
                 max_tokens: int = DEFAULT_MAX_TOKENS,
                 stop: Optional[Sequence[str]] = None) -> SLMResult:
        ...


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    return int(value) if value else default


def _env_float(name: str, default: float) -> float:
    value = os.getenv(name)
    return float(value) if value else default


def _seconds(ns) -> float:
    return round((ns or 0) / 1e9, 3)


class OllamaClient:
    """SLMClient backed by Ollama's HTTP API (POST /api/generate, no streaming)."""

    def __init__(self, base_url: Optional[str] = None, model: Optional[str] = None,
                 threads: Optional[int] = None, timeout: Optional[float] = None,
                 num_ctx: Optional[int] = None, http: Optional[httpx.Client] = None):
        self.base_url = (base_url or os.getenv(ENV_URL) or DEFAULT_URL).rstrip("/")
        self.model = model or os.getenv(ENV_MODEL) or DEFAULT_MODEL
        self.threads = threads or _env_int(ENV_THREADS, DEFAULT_THREADS)
        self.timeout = timeout or _env_float(ENV_TIMEOUT, DEFAULT_TIMEOUT)
        self.num_ctx = num_ctx or _env_int(ENV_CTX, DEFAULT_CTX)
        self._http = http or httpx.Client(timeout=self.timeout)

    def _options(self, max_tokens: int, stop: Optional[Sequence[str]]) -> dict:
        options = {"temperature": 0, "seed": SEED, "num_thread": self.threads,
                   "num_ctx": self.num_ctx, "num_predict": max_tokens}
        if stop:
            options["stop"] = list(stop)
        return options

    def generate(self, prompt: str, *, system: Optional[str] = None,
                 max_tokens: int = DEFAULT_MAX_TOKENS,
                 stop: Optional[Sequence[str]] = None) -> SLMResult:
        body = {"model": self.model, "prompt": prompt, "stream": False,
                "options": self._options(max_tokens, stop)}
        if system:
            body["system"] = system
        try:
            resp = self._http.post(f"{self.base_url}/api/generate", json=body,
                                   timeout=self.timeout)
        except httpx.TimeoutException as exc:
            raise SLMUnavailable(f"SLM request timed out after {self.timeout:.0f}s") from exc
        except httpx.HTTPError as exc:
            raise SLMUnavailable(f"Cannot reach Ollama at {self.base_url}: "
                                 f"{type(exc).__name__}") from exc

        if resp.status_code == 404:
            raise SLMUnavailable(f"Model {self.model!r} is not available in Ollama. "
                                 f"Run: ollama pull {self.model}")
        if resp.status_code != 200:
            raise SLMError(f"Ollama returned HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise SLMError("Ollama returned a body that is not JSON") from exc
        if not isinstance(data, dict) or not isinstance(data.get("response"), str):
            raise SLMError("Ollama's answer has no 'response' text")

        return SLMResult(
            text=data["response"].strip(),
            model=str(data.get("model") or self.model),
            prompt_tokens=int(data.get("prompt_eval_count") or 0),
            output_tokens=int(data.get("eval_count") or 0),
            load_seconds=_seconds(data.get("load_duration")),
            prompt_seconds=_seconds(data.get("prompt_eval_duration")),
            output_seconds=_seconds(data.get("eval_duration")),
            total_seconds=_seconds(data.get("total_duration")),
            done_reason=data.get("done_reason"),
        )

    def health(self) -> dict:
        """Is Ollama reachable, and is the configured model pulled? Never raises."""
        try:
            resp = self._http.get(f"{self.base_url}/api/tags", timeout=10)
            names = [m.get("name") for m in resp.json().get("models", [])] \
                if resp.status_code == 200 else []
        except (httpx.HTTPError, ValueError):
            return {"reachable": False, "model": self.model, "model_available": False}
        return {"reachable": resp.status_code == 200, "model": self.model,
                "model_available": self.model in names}


_lock = threading.Lock()
_client: Optional[OllamaClient] = None


def get_slm_client() -> OllamaClient:
    """The application's client, created once from the environment settings."""
    global _client
    if _client is None:
        with _lock:
            if _client is None:
                _client = OllamaClient()
    return _client


def reset_slm_client() -> None:
    """Forget the cached client (tests, or after changing the settings)."""
    global _client
    with _lock:
        _client = None
