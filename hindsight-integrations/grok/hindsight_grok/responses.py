"""Build and send Grok Responses API requests.

HTTP is isolated here so unit tests can inject a fake opener and never touch
the network.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from .config import DEFAULT_GROK_API_BASE, DEFAULT_GROK_MODEL, XAI_API_KEY_ENV, get_config
from .errors import HindsightError

UrlOpen = Callable[..., Any]


def responses_url(grok_api_base: str | None = None) -> str:
    """Return the ``POST /v1/responses`` URL."""
    config = get_config()
    base = grok_api_base or (config.grok_api_base if config else DEFAULT_GROK_API_BASE)
    return base.rstrip("/") + "/responses"


def build_responses_request(
    *,
    input: str | list[dict[str, Any]],
    tools: list[dict[str, Any]],
    model: str | None = None,
    previous_response_id: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a JSON body for ``POST /v1/responses``."""
    config = get_config()
    payload: dict[str, Any] = {
        "model": model or (config.model if config else DEFAULT_GROK_MODEL),
        "input": input,
        "tools": tools,
    }
    if previous_response_id:
        payload["previous_response_id"] = previous_response_id
    if extra:
        payload.update(extra)
    return payload


def create_response(
    payload: dict[str, Any],
    *,
    api_key: str | None = None,
    grok_api_base: str | None = None,
    timeout: float = 120.0,
    urlopen: UrlOpen | None = None,
) -> dict[str, Any]:
    """POST ``payload`` to the Grok Responses API and return the parsed JSON.

    Args:
        payload: Request body from :func:`build_responses_request`.
        api_key: Grok API key. Falls back to config / ``XAI_API_KEY``.
        grok_api_base: API base URL.
        timeout: Socket timeout in seconds.
        urlopen: Optional ``urllib.request.urlopen`` stand-in for tests.

    Returns:
        Parsed JSON object.

    Raises:
        HindsightError: On missing key, HTTP error, or invalid JSON.
    """
    config = get_config()
    key = api_key or (config.xai_api_key if config else None) or os.environ.get(XAI_API_KEY_ENV)
    if not key:
        raise HindsightError("No Grok API key configured. Pass api_key=, call configure(), or set XAI_API_KEY.")

    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        responses_url(grok_api_base),
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        },
    )
    opener = urlopen or urllib.request.urlopen
    try:
        with opener(request, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace") if e.fp else str(e)
        raise HindsightError(f"Grok API HTTP {e.code}: {detail}") from e
    except urllib.error.URLError as e:
        raise HindsightError(f"Grok API request failed: {e}") from e

    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise HindsightError(f"Grok API returned invalid JSON: {e}") from e
    if not isinstance(parsed, dict):
        raise HindsightError("Grok API returned a non-object JSON payload.")
    return parsed
