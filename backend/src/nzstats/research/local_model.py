"""A loopback-only JSON model client for workbook series identification and verification (Phase 4AS).

It reuses the summary providers' HTTP layer (`providers._HttpProvider`): bounded response size, fixed error classes,
no upstream text in errors. It is stricter about where the text goes. The endpoint must be plain HTTP on a literal
loopback IP address: a host name (even `localhost`) could resolve elsewhere, so none is accepted. The client never
reads proxy settings from the environment and never follows a redirect, and no credential is ever sent. Configuration
is separate from the summary provider (`NZSTATS_TABLE_LLM_*`), so turning one on never turns the other on.

Phase 4AU: `probe_runtime` says whether a runtime answers, serves the configured models and has room for a reply; a
prompt that cannot fit the context is refused before it is sent, because a server would silently drop its start (the
rules); and every call leaves a content-free `InferenceDiagnostic`.

The model receives a structural digest of a workbook and returns JSON. Nothing it returns is trusted: `xlsx_llm`
checks every field against the workbook.
"""

from __future__ import annotations

import ipaddress
import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit

import httpx

from nzstats.research.contract import LlmLimits, ProviderError
from nzstats.research.providers import LlmSettings, _count, _HttpProvider

_PREFIX = "NZSTATS_TABLE_LLM_"
_CHARS_PER_TOKEN = 3  # deliberately low (measured near 3.3 on workbook digests), so a prompt is never underestimated
_PROBE_TIMEOUT_SECONDS = 5.0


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
    thinking: bool = False  # a reasoning model spends its reply allowance before the JSON starts
    context_tokens: int | None = (
        None  # the server's context, once probed; None when it does not say
    )


@dataclass(frozen=True)
class InferenceDiagnostic:
    """One call, without its content: never a prompt, a response or a workbook word."""

    model: str
    outcome: str  # "ok" or the fixed provider error class
    seconds: float
    input_tokens: int | None
    output_tokens: int | None


RuntimeState = Literal["ready", "unavailable", "model_missing", "context_too_small"]


@dataclass(frozen=True)
class RuntimeStatus:
    state: RuntimeState
    context_tokens: int | None = None
    missing_models: tuple[str, ...] = ()  # roles ("identifier", "verifier"), not names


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
    thinking = (env.get(_PREFIX + "THINKING") or "off").strip()
    if structured not in ("json_schema", "none") or thinking not in ("on", "off"):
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
        thinking=thinking == "on",
    )


def _client(settings: LocalModelSettings) -> httpx.Client:
    return httpx.Client(timeout=settings.timeout_seconds, follow_redirects=False, trust_env=False)


def _get_json(client: httpx.Client, url: str) -> Any:
    """The decoded body of a 200 reply, else None. Never raises for anything a server can do."""
    try:
        response = client.get(url, timeout=_PROBE_TIMEOUT_SECONDS, follow_redirects=False)
        return response.json() if response.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None


def probe_runtime(
    settings: LocalModelSettings, *, client: httpx.Client | None = None
) -> RuntimeStatus:
    """Whether the configured runtime can be used now. Two small GETs to the loopback endpoint; no inference."""
    base = loopback_url(settings.base_url)
    client = client or _client(settings)
    listed = _get_json(client, f"{base}/models")
    rows = listed.get("data") if isinstance(listed, dict) else None
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        return RuntimeStatus("unavailable")
    served = {r.get("id") for r in rows}
    roles = (("identifier", settings.model), ("verifier", settings.verifier_model))
    missing = tuple(role for role, model in roles if model not in served)
    if missing:
        return RuntimeStatus("model_missing", None, missing)
    # llama.cpp states its context beside, not under, the OpenAI-compatible path. Other servers do not say.
    props = _get_json(client, f"{base.removesuffix('/v1')}/props")
    generation = props.get("default_generation_settings") if isinstance(props, dict) else None
    context = _count(generation.get("n_ctx")) if isinstance(generation, dict) else None
    if context is not None and context <= settings.max_output_tokens:
        return RuntimeStatus("context_too_small", context)
    return RuntimeStatus("ready", context)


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
        self.diagnostics: list[InferenceDiagnostic] = []

    def parameters(self) -> dict[str, str | int | float | bool]:
        return {"max_tokens": self._local.max_output_tokens, "temperature": 0, "seed": 0}

    def complete(self, system: str, user: str, schema: Mapping[str, Any]) -> str:
        started = time.monotonic()
        outcome, tokens = "ok", (None, None)
        try:
            text, tokens = self._complete(system, user, schema)
            return text
        except ProviderError as exc:
            outcome, tokens = exc.error_class, (exc.input_tokens, exc.output_tokens)
            raise
        finally:
            seconds = round(time.monotonic() - started, 2)
            self.diagnostics.append(InferenceDiagnostic(self.model, outcome, seconds, *tokens))

    def _complete(
        self, system: str, user: str, schema: Mapping[str, Any]
    ) -> tuple[str, tuple[int | None, int | None]]:
        size, room = len(system) + len(user), self._local.context_tokens
        fits = room is None or size / _CHARS_PER_TOKEN + self._local.max_output_tokens <= room
        if size > self._local.max_input_chars or not fits:
            raise ProviderError("input_too_large", retryable=False)
        body: dict[str, Any] = {
            "model": self.model, "max_tokens": self._local.max_output_tokens, "temperature": 0, "seed": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }  # fmt: skip
        if not self._local.thinking:
            body["chat_template_kwargs"] = {
                "enable_thinking": False
            }  # servers without it ignore it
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
            tokens = _count(usage.get("prompt_tokens")), _count(usage.get("completion_tokens"))
        except (KeyError, IndexError, TypeError, AttributeError):
            raise ProviderError("invalid_response", retryable=False) from None
        if finish == "length":
            raise ProviderError(
                "output_truncated", retryable=False, input_tokens=tokens[0], output_tokens=tokens[1]
            )
        return text, tokens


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
