"""Tests for the isolated Billing Hub AI client (docs/ai-standard-interface.md section 4)."""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.config import settings
from app.services import ai_api_client


def _configure(monkeypatch):
    monkeypatch.setattr(settings, "ai_api_base_url", "https://ai.invalid")
    monkeypatch.setattr(settings, "ai_client_id", "aic_test")
    monkeypatch.setattr(settings, "ai_client_token", "test-token")
    monkeypatch.setattr(settings, "ai_model", "test-model")


def _stub(monkeypatch, response_or_error):
    post = AsyncMock(
        side_effect=response_or_error if isinstance(response_or_error, BaseException) else None,
        return_value=None if isinstance(response_or_error, BaseException) else response_or_error,
    )
    client = MagicMock()
    client.return_value.__aenter__.return_value.post = post
    monkeypatch.setattr(ai_api_client.httpx, "AsyncClient", client)
    return post, client


def _response(status, payload=None, *, request_id="hub-1"):
    headers = {} if request_id is None else {"X-Acuven-Request-Id": request_id}
    return httpx.Response(status, json={} if payload is None else payload, headers=headers)


def _invalid_json_response(status=200):
    return httpx.Response(status, text="<html>not JSON</html>")


def _message(*blocks, stop_reason="end_turn"):
    """An Anthropic Messages answer; its own id must never be taken for the Hub's."""
    return {
        "id": "msg_anthropic",
        "type": "message",
        "role": "assistant",
        "content": list(blocks),
        "stop_reason": stop_reason,
    }


def _text(value):
    return {"type": "text", "text": value}


def _error(code):
    return {"type": "error", "error": {"type": "api_error", "code": code, "message": "x"}}


async def _send():
    return await ai_api_client.send_message(
        feature="crm.test",
        system="system instruction",
        messages=[{"role": "user", "content": "input body"}],
        max_tokens=12,
        schema={"type": "object"},
    )


@pytest.mark.asyncio
async def test_request_shape_headers_and_success_follow_acceptance_criteria(monkeypatch):
    """Guards the request shape, headers, 50-second limit, and successful-result criterion."""
    _configure(monkeypatch)
    post, client = _stub(
        monkeypatch,
        _response(200, _message(_text('{"answer":1}'))),
    )
    observed_timeouts = []

    async def track_total_timeout(awaitable, timeout):
        observed_timeouts.append(timeout)
        return await awaitable

    monkeypatch.setattr(ai_api_client.asyncio, "wait_for", track_total_timeout)

    result = await _send()

    assert result.outcome == ai_api_client.OK
    assert result.output == {"answer": 1}
    assert result.request_id == "hub-1"
    assert client.call_args.kwargs["timeout"] is None
    assert observed_timeouts == [50.0]
    assert post.call_args.args[0] == "https://ai.invalid/anthropic/v1/messages"
    assert post.call_args.kwargs["headers"] == {
        "X-Acuven-Client-Id": "aic_test",
        "X-Api-Key": "test-token",
        "X-Acuven-Feature": "crm.test",
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
    }
    assert json.loads(post.call_args.kwargs["content"]) == {
        "model": "test-model",
        "system": "system instruction",
        "messages": [{"role": "user", "content": "input body"}],
        "max_tokens": 12,
        "output_config": {
            "format": {"type": "json_schema", "schema": {"type": "object"}},
            "effort": "low",
        },
    }


@pytest.mark.asyncio
async def test_unconfigured_client_does_not_make_a_request(monkeypatch):
    """Guards the criterion that any empty configuration returns unconfigured without HTTP."""
    _configure(monkeypatch)
    monkeypatch.setattr(settings, "ai_model", "")
    post, _ = _stub(monkeypatch, _response(200))

    result = await _send()

    assert not ai_api_client.is_ai_configured()
    assert result.outcome == ai_api_client.NOT_CONFIGURED
    post.assert_not_awaited()


@pytest.mark.asyncio
async def test_request_over_64_kib_is_an_error_without_http(monkeypatch):
    """Guards the serialized 64 KiB request ceiling criterion."""
    _configure(monkeypatch)
    post, _ = _stub(monkeypatch, _response(200))

    result = await ai_api_client.send_message(
        feature="crm.test",
        system="x" * (ai_api_client.REQUEST_LIMIT_BYTES + 1),
        messages=[],
        max_tokens=1,
        schema={},
    )

    assert result.outcome == ai_api_client.ERROR
    post.assert_not_awaited()


@pytest.mark.asyncio
async def test_total_50_second_deadline_returns_temporary_unavailability(monkeypatch):
    """Guards the criterion that the whole HTTP call has a 50-second total deadline."""
    _configure(monkeypatch)
    _stub(monkeypatch, _response(200))
    observed_timeouts = []

    async def expire_total_deadline(awaitable, timeout):
        observed_timeouts.append(timeout)
        awaitable.close()
        raise asyncio.TimeoutError

    monkeypatch.setattr(ai_api_client.asyncio, "wait_for", expire_total_deadline)

    result = await _send()

    assert observed_timeouts == [50.0]
    assert result.outcome == ai_api_client.UNAVAILABLE


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("response_or_error", "outcome"),
    [
        (_response(200, _message(_text("{}"), stop_reason="refusal")), ai_api_client.ERROR),
        (_response(200, _message(_text("{}"), stop_reason="max_tokens")), ai_api_client.ERROR),
        (_response(200, _message(_text("not-json"))), ai_api_client.ERROR),
        (_response(200, _message(_text("[]"))), ai_api_client.ERROR),
        (_response(200, _message()), ai_api_client.ERROR),
        (_response(200, {"stop_reason": "end_turn", "content": "{}"}), ai_api_client.ERROR),
        # The retired interface's flat answer is not accepted any more.
        (_response(200, {"stop_reason": "end_turn", "text": "{}"}), ai_api_client.ERROR),
        (_invalid_json_response(), ai_api_client.ERROR),
        (_response(200, []), ai_api_client.ERROR),
        (_response(400), ai_api_client.ERROR),
        (_response(401), ai_api_client.ERROR),
        (_response(403, _error("AI_SERVICE_BLOCKED")), ai_api_client.BLOCKED),
        (_response(403, _error("OTHER")), ai_api_client.ERROR),
        (_response(403, {"error": "AI_SERVICE_BLOCKED"}), ai_api_client.ERROR),
        (_response(403, []), ai_api_client.ERROR),
        (_invalid_json_response(403), ai_api_client.ERROR),
        (_response(500, _error("AI_SERVICE_BLOCKED")), ai_api_client.ERROR),
        (_response(411), ai_api_client.ERROR),
        (_response(413), ai_api_client.ERROR),
        (_response(500), ai_api_client.ERROR),
        (_response(424), ai_api_client.UNAVAILABLE),
        (_response(429), ai_api_client.UNAVAILABLE),
        (_response(502), ai_api_client.UNAVAILABLE),
        (_response(503), ai_api_client.UNAVAILABLE),
        (_response(504), ai_api_client.UNAVAILABLE),
        (httpx.ConnectError("offline"), ai_api_client.UNAVAILABLE),
        (httpx.ReadTimeout("late"), ai_api_client.UNAVAILABLE),
        (asyncio.TimeoutError(), ai_api_client.UNAVAILABLE),
    ],
)
async def test_all_result_classification_branches_follow_acceptance_criteria(
    monkeypatch, response_or_error, outcome
):
    """Guards every specified error and temporary-unavailability result branch, never retried."""
    _configure(monkeypatch)
    post, _ = _stub(monkeypatch, response_or_error)

    result = await _send()

    assert (result.outcome, result.output) == (outcome, None)
    assert post.await_count == 1


@pytest.mark.asyncio
async def test_text_blocks_are_joined_unchanged_and_other_blocks_skipped(monkeypatch):
    """Guards section 4.3: a JSON string split across blocks survives the join."""
    _configure(monkeypatch)
    answer = _message(
        {"type": "thinking", "thinking": "hidden", "signature": "s"},
        _text('{"answer":"sp'),
        _text('lit"}'),
    )
    _stub(monkeypatch, _response(200, answer))

    result = await _send()

    assert (result.outcome, result.output) == (ai_api_client.OK, {"answer": "split"})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "payload", "request_id"),
    [
        (200, _message(_text("{}")), "hub-1"),
        (200, _message(_text("not-json")), "hub-1"),
        (403, _error("AI_SERVICE_BLOCKED"), "hub-1"),
        (503, _error("AI_USAGE_NOT_PERSISTED"), "hub-1"),
        (200, _message(_text("{}")), None),
        (424, {**_error("AI_GATEWAY_UNAVAILABLE"), "request_id": "body"}, None),
    ],
)
async def test_request_id_only_comes_from_the_response_header(
    monkeypatch, status, payload, request_id
):
    """Guards section 4.3: kept for failures too, and never read from a body."""
    _configure(monkeypatch)
    _stub(monkeypatch, _response(status, payload, request_id=request_id))

    assert (await _send()).request_id == request_id


@pytest.mark.asyncio
async def test_blocked_calls_are_logged_as_warnings(monkeypatch, caplog):
    """Guards section 3: INFO is not emitted in production and the audit cannot show it."""
    _configure(monkeypatch)
    _stub(monkeypatch, _response(403, _error("AI_SERVICE_BLOCKED")))
    caplog.set_level("WARNING", logger=ai_api_client.__name__)

    await _send()

    assert "outcome=blocked" in caplog.text and "request_id=hub-1" in caplog.text


@pytest.mark.asyncio
async def test_logs_exclude_request_and_model_bodies(monkeypatch, caplog):
    """Guards the criterion that client logs never contain bodies, snapshots, or model output."""
    _configure(monkeypatch)
    _stub(
        monkeypatch,
        _response(200, _message(_text('{"secret":"model-output"}'))),
    )
    caplog.set_level("INFO", logger=ai_api_client.__name__)

    await _send()

    log_text = caplog.text
    assert "input body" not in log_text
    assert "model-output" not in log_text
    assert "crm.test" in log_text and "request_id=hub-1" in log_text
