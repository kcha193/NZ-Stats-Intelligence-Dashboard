"""A loopback-only JSON model client for workbook series identification and verification (Phase 4AS).

It reuses the summary providers' HTTP layer (`providers._HttpProvider`): bounded response size, fixed error classes,
no upstream text in errors. It is stricter about where the text goes. The endpoint must be plain HTTP on a literal
loopback IP address: a host name (even `localhost`) could resolve elsewhere, so none is accepted. The client never
reads proxy settings from the environment and never follows a redirect, and no credential is ever sent. Configuration
is separate from the summary provider (`NZSTATS_TABLE_LLM_*`), so turning one on never turns the other on.

The model receives a structural digest of a workbook and returns JSON. Nothing it returns is trusted: `xlsx_llm`
checks every field against the workbook.
"""

from __future__ import annotations

import ipaddress
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx

from nzstats.research.contract import LlmLimits, ProviderError
from nzstats.research.providers import LlmSettings, _count, _HttpProvider

_PREFIX = "NZSTATS_TABLE_LLM_"


class LocalModelError(ValueError):
    """Configuration refused; `code` is a fixed word."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class LocalModelSettings:
    base_url: str
    model: str
    verifier_model: str
    timeout_seconds: float = 600.0
    max_output_tokens: int = 8_000
    max_input_chars: int = 120_000
    structured: bool = True  # send the JSON Schema as `response_format` (llama.cpp, LM Studio and Ollama accept it)


class JsonModel(Protocol):
    model: str
    hosted: bool

    def complete(self, system: str, user: str, schema: Mapping[str, Any]) -> str: ...


def loopback_url(url: str) -> str:
    """The URL without a trailing slash when it is http on a literal loopback IP; else LocalModelError."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
        parts.port  # noqa: B018 - validates the port
    except ValueError:
        raise LocalModelError("endpoint_invalid") from None
    if not host:
        raise LocalModelError("endpoint_invalid")
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = False  # a name, never resolved here
    if not loopback:
        raise LocalModelError("endpoint_not_loopback")
    if parts.scheme != "http":
        raise LocalModelError("endpoint_scheme")
    if parts.username or parts.password:
        raise LocalModelError("endpoint_credentials")
    if parts.query or parts.fragment:
        raise LocalModelError("endpoint_query")
    return url.rstrip("/")


def _model_id(value: str | None) -> str:
    value = (value or "").strip()
    if not value or len(value) > 200 or any(c.isspace() for c in value):
        raise LocalModelError("model_invalid")
    return value


def _bounded(
    env: Mapping[str, str], name: str, default: float, low: float, high: float, whole: bool
) -> float:
    raw = env.get(_PREFIX + name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError:
        raise LocalModelError("setting_invalid") from None
    if not math.isfinite(value) or not low <= value <= high or (whole and value != int(value)):
        raise LocalModelError("setting_invalid")
    return value


def load_local_model_settings(env: Mapping[str, str]) -> LocalModelSettings | None:
    """None when no local model is configured; the settings when fully and validly configured; else LocalModelError."""
    base, model = env.get(_PREFIX + "BASE_URL"), env.get(_PREFIX + "MODEL")
    if not base and model is None:
        return None
    if env.get(_PREFIX + "API_KEY"):
        raise LocalModelError("credential_not_allowed")
    if not base:
        raise LocalModelError("endpoint_invalid")
    structured = (env.get(_PREFIX + "STRUCTURED") or "json_schema").strip()
    if structured not in ("json_schema", "none"):
        raise LocalModelError("setting_invalid")
    first = _model_id(model)
    return LocalModelSettings(
        base_url=loopback_url(base),
        model=first,
        verifier_model=_model_id(env.get(_PREFIX + "VERIFIER_MODEL") or first),
        timeout_seconds=_bounded(env, "TIMEOUT_SECONDS", 600, 1, 3_600, False),
        max_output_tokens=int(_bounded(env, "MAX_OUTPUT_TOKENS", 8_000, 256, 64_000, True)),
        max_input_chars=int(_bounded(env, "MAX_INPUT_CHARS", 120_000, 1_000, 1_000_000, True)),
        structured=structured == "json_schema",
    )


def _client(settings: LocalModelSettings) -> httpx.Client:
    return httpx.Client(timeout=settings.timeout_seconds, follow_redirects=False, trust_env=False)


class LocalJsonModel(_HttpProvider):
    """One model id at the loopback endpoint. `complete` returns the message text; it is parsed by the caller."""

    name = "local_json"
    hosted = False

    def __init__(
        self, settings: LocalModelSettings, model: str, *, client: httpx.Client | None = None
    ) -> None:
        loopback_url(settings.base_url)  # re-checked: settings may be built without the loader
        http = LlmSettings(
            provider="openai_compatible", model=model, base_url=settings.base_url,
            limits=LlmLimits(max_input_chars=settings.max_input_chars, max_output_tokens=settings.max_output_tokens,
                             timeout_seconds=settings.timeout_seconds, max_retries=0),
        )  # fmt: skip
        super().__init__(http, client or _client(settings))
        self._local = settings

    def parameters(self) -> dict[str, str | int | float | bool]:
        return {"max_tokens": self._local.max_output_tokens, "temperature": 0, "seed": 0}

    def complete(self, system: str, user: str, schema: Mapping[str, Any]) -> str:
        if len(system) + len(user) > self._local.max_input_chars:
            raise ProviderError("input_too_large", retryable=False)
        body: dict[str, Any] = {
            "model": self.model, "max_tokens": self._local.max_output_tokens, "temperature": 0, "seed": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }  # fmt: skip
        if self._local.structured:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "result", "strict": True, "schema": dict(schema)},
            }
        try:
            data = self._post(
                f"{self._local.base_url}/chat/completions",
                {"content-type": "application/json"},
                body,
            )
        except (
            httpx.HTTPError
        ):  # e.g. a body that cannot be decoded; transport errors are mapped by _post
            raise ProviderError("invalid_response", retryable=False) from None
        try:
            choice = data["choices"][0]
            text, finish = choice["message"]["content"], choice.get("finish_reason")
            usage = data.get("usage") or {}
            if not isinstance(text, str):
                raise TypeError
        except (KeyError, IndexError, TypeError, AttributeError):
            raise ProviderError("invalid_response", retryable=False) from None
        if finish == "length":
            raise ProviderError(
                "output_truncated", retryable=False,
                input_tokens=_count(usage.get("prompt_tokens")), output_tokens=_count(usage.get("completion_tokens")),
            )  # fmt: skip
        return text


def build_models(
    settings: LocalModelSettings, *, client: httpx.Client | None = None
) -> tuple[LocalJsonModel, LocalJsonModel]:
    """(identifier, verifier): two clients, possibly the same model id, with no shared conversation."""
    return (
        LocalJsonModel(settings, settings.model, client=client),
        LocalJsonModel(settings, settings.verifier_model, client=client),
    )


class FakeJsonModel:
    """Scripted responses for tests and the synthetic golden set. Never selectable by configuration."""

    def __init__(
        self,
        responses: Sequence[str | ProviderError] | Callable[[str, str], str],
        *,
        model: str = "fake-json-1",
        hosted: bool = False,
    ) -> None:
        self.model, self.hosted = model, hosted
        self._responses = responses if callable(responses) else list(responses)
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str, schema: Mapping[str, Any]) -> str:
        self.calls.append((system, user))
        if callable(self._responses):
            return self._responses(system, user)
        if not self._responses:  # a script that has run out is a model that no longer answers
            raise ProviderError("timeout", retryable=True)
        item = self._responses.pop(0)
        if isinstance(item, ProviderError):
            raise item
        return item
