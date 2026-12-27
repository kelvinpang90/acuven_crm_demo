"""Client for the Billing Hub standard AI interface (docs/ai-standard-interface.md)."""

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

NOT_CONFIGURED = "not_configured"
OK = "ok"
ERROR = "error"
UNAVAILABLE = "unavailable"
BLOCKED = "blocked"
REQUEST_LIMIT_BYTES = 64 * 1024
MESSAGES_PATH = "/anthropic/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
REQUEST_ID_HEADER = "X-Acuven-Request-Id"
BLOCKED_CODE = "AI_SERVICE_BLOCKED"


@dataclass(frozen=True)
class AiApiResult:
    outcome: str
    output: dict[str, Any] | None = None
    request_id: str | None = None


def compact_json(value: Any) -> str:
    """Serialize exactly as the request and snapshot size limits require."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def is_ai_configured() -> bool:
    return all(
        (
            settings.ai_api_base_url,
            settings.ai_client_id,
            settings.ai_client_token,
            settings.ai_model,
        )
    )


def _log(
    feature: str, outcome: str, *, status: int | None = None, request_id: str | None = None
) -> None:
    # INFO is not emitted in production, and the audit row stores a blocked call as an error,
    # so the warning is the only trace of a suspended AI service.
    logger.log(
        logging.WARNING if outcome == BLOCKED else logging.INFO,
        "AI request feature=%s status=%s request_id=%s outcome=%s",
        feature,
        status,
        request_id,
        outcome,
    )


def _json_object(response: httpx.Response) -> dict[str, Any] | None:
    try:
        body = response.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


def _is_blocked(response: httpx.Response) -> bool:
    if response.status_code != 403:
        return False
    error = (_json_object(response) or {}).get("error")
    return isinstance(error, dict) and error.get("code") == BLOCKED_CODE


def _output(body: dict[str, Any] | None) -> dict[str, Any] | None:
    """The JSON object the model wrote, or None when the answer is unusable."""
    if body is None or body.get("stop_reason") != "end_turn":
        return None
    content = body.get("content")
    if not isinstance(content, list):
        return None
    text = "".join(
        block["text"]
        for block in content
        if isinstance(block, dict)
        and block.get("type") == "text"
        and isinstance(block.get("text"), str)
    )
    try:
        output = json.loads(text)
    except ValueError:
        return None
    return output if isinstance(output, dict) else None


async def send_message(
    *,
    feature: str,
    system: str,
    messages: list[dict[str, Any]],
    max_tokens: int,
    schema: dict[str, Any],
) -> AiApiResult:
    """Send one request without retrying and map its result to CRM outcomes."""
    if not is_ai_configured():
        _log(feature, NOT_CONFIGURED)
        return AiApiResult(NOT_CONFIGURED)

    payload = {
        "model": settings.ai_model,
        "system": system,
        "messages": messages,
        "max_tokens": max_tokens,
        "output_config": {"format": {"type": "json_schema", "schema": schema}, "effort": "low"},
    }
    content = compact_json(payload)
    if len(content.encode("utf-8")) > REQUEST_LIMIT_BYTES:
        _log(feature, ERROR)
        return AiApiResult(ERROR)

    headers = {
        "X-Acuven-Client-Id": settings.ai_client_id,
        "X-Api-Key": settings.ai_client_token,
        "X-Acuven-Feature": feature,
        "anthropic-version": ANTHROPIC_VERSION,
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=None) as client:
            response = await asyncio.wait_for(
                client.post(
                    f"{settings.ai_api_base_url.rstrip('/')}{MESSAGES_PATH}",
                    content=content.encode("utf-8"),
                    headers=headers,
                ),
                timeout=50.0,
            )
    except (asyncio.TimeoutError, httpx.TimeoutException, httpx.NetworkError, httpx.RequestError):
        _log(feature, UNAVAILABLE)
        return AiApiResult(UNAVAILABLE)

    status = response.status_code
    # Only the header is the Hub's id; the "id" in the body is Anthropic's own.
    request_id = response.headers.get(REQUEST_ID_HEADER)
    output = None
    if _is_blocked(response):
        outcome = BLOCKED
    elif status in {424, 429, 502, 503, 504}:
        outcome = UNAVAILABLE
    else:
        output = _output(_json_object(response)) if status == 200 else None
        outcome = ERROR if output is None else OK
    _log(feature, outcome, status=status, request_id=request_id)
    return AiApiResult(outcome, output=output, request_id=request_id)
