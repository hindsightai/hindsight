"""Shared Hindsight client resolution logic."""

from __future__ import annotations

import os
from typing import Any

from hindsight_client import Hindsight

from ._version import __version__
from .config import DEFAULT_HINDSIGHT_API_URL, HINDSIGHT_API_KEY_ENV, get_config

_USER_AGENT = f"hindsight-grok/{__version__}"


def resolve_client(
    client: Hindsight | None,
    hindsight_api_url: str | None,
    api_key: str | None,
) -> Hindsight:
    """Resolve a Hindsight client from explicit args or global config.

    Falls back to the default API URL and the ``HINDSIGHT_API_KEY`` env var
    when neither an explicit argument nor a prior ``configure()`` call supplied
    them. The API key is optional at construction time — a missing key only
    fails when a call is actually made.
    """
    if client is not None:
        return client

    config = get_config()
    url = hindsight_api_url or (config.hindsight_api_url if config else DEFAULT_HINDSIGHT_API_URL)
    key = api_key or (config.api_key if config else None) or os.environ.get(HINDSIGHT_API_KEY_ENV)

    kwargs: dict[str, Any] = {"base_url": url, "timeout": 30.0, "user_agent": _USER_AGENT}
    if key:
        kwargs["api_key"] = key
    return Hindsight(**kwargs)


def resolve_api_key(api_key: str | None) -> str | None:
    """Resolve a Hindsight API key from an explicit value, config, or env."""
    if api_key:
        return api_key
    config = get_config()
    if config and config.api_key:
        return config.api_key
    return os.environ.get(HINDSIGHT_API_KEY_ENV)


def resolve_api_url(hindsight_api_url: str | None) -> str:
    """Resolve the Hindsight API URL from an explicit value, config, or default."""
    if hindsight_api_url:
        return hindsight_api_url
    config = get_config()
    if config:
        return config.hindsight_api_url
    return DEFAULT_HINDSIGHT_API_URL
