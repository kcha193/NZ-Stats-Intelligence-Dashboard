"""Phase 4AS: the loopback-only JSON model client used for workbook series identification and verification."""

from __future__ import annotations

import json

import httpx
import pytest

from nzstats.research.contract import ProviderError
from nzstats.research.local_model import (
    FakeJsonModel,
    LocalJsonModel,
    LocalModelError,
    LocalModelSettings,
    build_models,
    load_local_model_settings,
)

ENV = {
    "NZSTATS_TABLE_LLM_BASE_URL": "http://127.0.0.1:1234/v1",
    "NZSTATS_TABLE_LLM_MODEL": "model-a",
}
SCHEMA = {"type": "object"}


def test_nothing_configured_means_no_model():
    assert load_local_model_settings({}) is None


def test_the_verifier_defaults_to_the_identifier_model():
    s = load_local_model_settings(ENV)
    assert (s.base_url, s.model, s.verifier_model, s.structured) == (
        "http://127.0.0.1:1234/v1",
        "model-a",
        "model-a",
        True,
    )
    s = load_local_model_settings({**ENV, "NZSTATS_TABLE_LLM_VERIFIER_MODEL": "model-b"})
    assert s.verifier_model == "model-b"


@pytest.mark.parametrize(
    "url", ["http://127.0.0.1:1234/v1", "http://[::1]:8080/v1", "http://127.0.0.2:1/v1"]
)
def test_literal_loopback_addresses_are_accepted(url):
    assert load_local_model_settings({**ENV, "NZSTATS_TABLE_LLM_BASE_URL": url}).base_url == url


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("http://localhost:1234/v1", "endpoint_not_loopback"),  # a name can resolve anywhere
        ("http://192.168.1.5:1234/v1", "endpoint_not_loopback"),
        ("http://0.0.0.0:1234/v1", "endpoint_not_loopback"),
        ("https://api.example.com/v1", "endpoint_not_loopback"),
        ("https://127.0.0.1:1234/v1", "endpoint_scheme"),
        ("http://user:pw@127.0.0.1:1234/v1", "endpoint_credentials"),
        ("http://127.0.0.1:1234/v1?x=1", "endpoint_query"),
        ("http://127.0.0.1:99999/v1", "endpoint_invalid"),
        ("not a url", "endpoint_invalid"),
    ],
)
def test_anything_but_a_literal_loopback_http_url_is_refused(url, code):
    with pytest.raises(LocalModelError) as exc:
        load_local_model_settings({**ENV, "NZSTATS_TABLE_LLM_BASE_URL": url})
    assert exc.value.code == code


@pytest.mark.parametrize(
    "extra",
    [
        {"NZSTATS_TABLE_LLM_MODEL": ""},
        {"NZSTATS_TABLE_LLM_MODEL": "two words"},
        {"NZSTATS_TABLE_LLM_TIMEOUT_SECONDS": "0"},
        {"NZSTATS_TABLE_LLM_MAX_OUTPUT_TOKENS": "1.5"},
        {"NZSTATS_TABLE_LLM_STRUCTURED": "maybe"},
        {
            "NZSTATS_TABLE_LLM_API_KEY": "secret"
        },  # a local server needs no credential; never send one
    ],
)
def test_bad_settings_fail_closed(extra):
    with pytest.raises(LocalModelError):
        load_local_model_settings({**ENV, **extra})


def test_half_a_configuration_is_an_error_not_off():
    with pytest.raises(LocalModelError):
        load_local_model_settings({"NZSTATS_TABLE_LLM_MODEL": "model-a"})


def reply(content="{}", finish="stop", status=200):
    def handler(request: httpx.Request) -> httpx.Response:
        handler.seen.append(request)
        body = {
            "choices": [{"message": {"content": content}, "finish_reason": finish}],
            "model": "model-a",
        }
        return httpx.Response(status, json=body)

    handler.seen = []
    return handler


def model(handler, **kw) -> LocalJsonModel:
    settings = LocalModelSettings(
        base_url="http://127.0.0.1:1234/v1", model="model-a", verifier_model="model-a", **kw
    )
    return LocalJsonModel(
        settings, "model-a", client=httpx.Client(transport=httpx.MockTransport(handler))
    )


def test_a_completion_is_deterministic_and_schema_constrained():
    handler = reply('{"ok": true}')
    assert model(handler).complete("system", "user", SCHEMA) == '{"ok": true}'
    (request,) = handler.seen
    assert str(request.url) == "http://127.0.0.1:1234/v1/chat/completions"
    body = json.loads(request.content)
    assert body["temperature"] == 0 and body["seed"] == 0 and body["model"] == "model-a"
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["schema"] == SCHEMA
    assert "authorization" not in request.headers


def test_structured_output_can_be_switched_off_for_servers_without_it():
    handler = reply()
    model(handler, structured=False).complete("s", "u", SCHEMA)
    assert "response_format" not in json.loads(handler.seen[0].content)


def test_oversized_input_is_refused_before_any_request():
    handler = reply()
    with pytest.raises(ProviderError) as exc:
        model(handler, max_input_chars=1_000).complete("s" * 600, "u" * 600, SCHEMA)
    assert exc.value.error_class == "input_too_large" and handler.seen == []


@pytest.mark.parametrize(
    ("finish", "status", "code"),
    [
        ("length", 200, "output_truncated"),
        ("stop", 302, "http_error"),
        ("stop", 500, "server_error"),
    ],
)
def test_failures_have_fixed_codes(finish, status, code):
    with pytest.raises(ProviderError) as exc:
        model(reply(finish=finish, status=status)).complete("s", "u", SCHEMA)
    assert exc.value.error_class == code


def test_an_undecodable_response_is_a_fixed_provider_error_not_a_crash():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.DecodingError("broken gzip stream", request=request)

    with pytest.raises(ProviderError) as exc:
        model(handler).complete("s", "u", SCHEMA)
    assert exc.value.error_class == "invalid_response"


def test_the_real_client_ignores_proxies_and_never_follows_redirects():
    identifier, verifier = build_models(load_local_model_settings(ENV))
    for m in (identifier, verifier):
        assert m.hosted is False
        assert m._client.follow_redirects is False
        assert m._client._trust_env is False


def test_the_fake_returns_scripted_responses_in_order_and_records_calls():
    fake = FakeJsonModel(["a", "b"], model="fake-x")
    assert (fake.complete("s", "u", SCHEMA), fake.complete("s", "u2", SCHEMA)) == ("a", "b")
    assert [c[1] for c in fake.calls] == ["u", "u2"] and fake.hosted is False
