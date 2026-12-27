"""Phase 4AU: is a local model runtime there, does it serve the configured models, and will the prompt fit?"""

from __future__ import annotations

import json

import httpx
import pytest

from nzstats.research.contract import ProviderError
from nzstats.research.local_model import LocalJsonModel, LocalModelSettings, probe_runtime

SETTINGS = LocalModelSettings(
    base_url="http://127.0.0.1:1234/v1", model="model-a", verifier_model="model-b"
)
SCHEMA = {"type": "object"}


def client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def runtime(models=("model-a", "model-b"), n_ctx=32768, props=200):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": m} for m in models]})
        if request.url.path == "/props":
            return httpx.Response(props, json={"default_generation_settings": {"n_ctx": n_ctx}})
        return httpx.Response(404)

    return client(handler)


def test_a_ready_runtime_reports_its_models_and_context():
    r = probe_runtime(SETTINGS, client=runtime())
    assert (r.state, r.context_tokens, r.missing_models) == ("ready", 32768, ())


def test_a_runtime_that_is_not_running_is_unavailable_not_an_exception():
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    r = probe_runtime(SETTINGS, client=client(refuse))
    assert (r.state, r.context_tokens) == ("unavailable", None)


def test_a_model_the_runtime_does_not_serve_is_named_by_role_only():
    r = probe_runtime(SETTINGS, client=runtime(models=("model-a",)))
    assert (r.state, r.missing_models) == ("model_missing", ("verifier",))


def test_a_context_smaller_than_the_reply_allowance_is_refused():
    r = probe_runtime(SETTINGS, client=runtime(n_ctx=4096))
    assert r.state == "context_too_small"


def test_a_server_that_does_not_state_its_context_is_still_usable():
    r = probe_runtime(SETTINGS, client=runtime(props=404))
    assert (r.state, r.context_tokens) == ("ready", None)


@pytest.mark.parametrize("body", [[], {"data": "x"}, {"data": [1]}, {}])
def test_an_unexpected_model_list_is_unavailable(body):
    r = probe_runtime(SETTINGS, client=client(lambda q: httpx.Response(200, json=body)))
    assert r.state == "unavailable"


def answer(usage=None, finish="stop", timings=None):
    def handler(request: httpx.Request) -> httpx.Response:
        handler.body = json.loads(request.content)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "{}"}, "finish_reason": finish}],
            "usage": usage or {"prompt_tokens": 900, "completion_tokens": 40},
        })  # fmt: skip

    return handler


def test_every_call_leaves_a_content_free_diagnostic():
    m = LocalJsonModel(SETTINGS, "model-a", client=client(answer()))
    m.complete("system text", "user text", SCHEMA)
    (d,) = m.diagnostics
    assert (d.model, d.outcome, d.input_tokens, d.output_tokens) == ("model-a", "ok", 900, 40)
    assert d.seconds >= 0 and "text" not in repr(d)


def test_a_failed_call_is_recorded_with_its_fixed_code():
    m = LocalJsonModel(SETTINGS, "model-a", client=client(answer(finish="length")))
    with pytest.raises(ProviderError):
        m.complete("s", "u", SCHEMA)
    assert m.diagnostics[0].outcome == "output_truncated"
    assert m.diagnostics[0].output_tokens == 40


def test_reasoning_is_off_unless_configured():
    """A reasoning model spends its reply allowance thinking before the JSON starts."""
    handler = answer()
    LocalJsonModel(SETTINGS, "model-a", client=client(handler)).complete("s", "u", SCHEMA)
    assert handler.body["chat_template_kwargs"] == {"enable_thinking": False}


def test_a_prompt_that_cannot_fit_the_context_is_refused_before_it_is_sent():
    """A server would cut the start of the prompt (the rules) or fail late; neither is acceptable."""
    sent = []
    small = LocalModelSettings(
        base_url="http://127.0.0.1:1234/v1", model="a", verifier_model="a",
        max_output_tokens=1_000, context_tokens=2_000,
    )  # fmt: skip
    m = LocalJsonModel(small, "a", client=client(lambda q: sent.append(q)))
    with pytest.raises(ProviderError) as exc:
        m.complete("s" * 2_000, "u" * 2_000, SCHEMA)
    assert exc.value.error_class == "input_too_large" and sent == []
