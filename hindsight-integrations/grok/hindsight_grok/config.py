"""Global configuration for the Hindsight-Grok integration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

DEFAULT_HINDSIGHT_API_URL = "https://api.hindsight.ai"
DEFAULT_GROK_API_BASE = "https://api.grok.com/v1"
DEFAULT_GROK_MODEL = "grok-4.7"
HINDSIGHT_API_KEY_ENV = "HINDSIGHT_API_KEY"
XAI_API_KEY_ENV = "XAI_API_KEY"

DEFAULT_BUDGET: Literal["low", "mid", "high"] = "mid"
DEFAULT_MAX_TOKENS = 4096
DEFAULT_RECALL_TAGS_MATCH: Literal["any", "all", "any_strict", "all_strict"] = "any"

Budget = Literal["low", "mid", "high"]
TagsMatch = Literal["any", "all", "any_strict", "all_strict"]
AuthorizationStyle = Literal["token", "headers"]


@dataclass
class HindsightGrokConfig:
    """Connection and default settings for the Grok API integration.

    Attributes:
        hindsight_api_url: URL of the Hindsight API server.
        api_key: API key for Hindsight authentication.
        xai_api_key: API key for the Grok (xAI) Responses API.
        grok_api_base: Base URL of the Grok API (no trailing slash).
        model: Default Grok model name.
        budget: Default recall/reflect budget level (low/mid/high).
        max_tokens: Default maximum tokens for recall results.
        tags: Default tags applied when storing memories.
        recall_tags: Default tags to filter when searching memories.
        recall_tags_match: Tag matching mode (any/all/any_strict/all_strict).
        authorization_style: How the MCP helper sends the Hindsight key.
            ``token`` puts the bare key in the MCP tool's ``authorization``
            field. ``headers`` sets ``Authorization: Bearer <key>`` instead.
    """

    hindsight_api_url: str = DEFAULT_HINDSIGHT_API_URL
    api_key: str | None = None
    xai_api_key: str | None = None
    grok_api_base: str = DEFAULT_GROK_API_BASE
    model: str = DEFAULT_GROK_MODEL
    budget: Budget = DEFAULT_BUDGET
    max_tokens: int = DEFAULT_MAX_TOKENS
    tags: list[str] | None = None
    recall_tags: list[str] | None = None
    recall_tags_match: TagsMatch = DEFAULT_RECALL_TAGS_MATCH
    authorization_style: AuthorizationStyle = "token"


_global_config: HindsightGrokConfig | None = None


def configure(
    hindsight_api_url: str | None = None,
    api_key: str | None = None,
    xai_api_key: str | None = None,
    grok_api_base: str | None = None,
    model: str = DEFAULT_GROK_MODEL,
    budget: Budget = DEFAULT_BUDGET,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    tags: list[str] | None = None,
    recall_tags: list[str] | None = None,
    recall_tags_match: TagsMatch = DEFAULT_RECALL_TAGS_MATCH,
    authorization_style: AuthorizationStyle = "token",
) -> HindsightGrokConfig:
    """Configure Hindsight and Grok connection defaults.

    Args:
        hindsight_api_url: Hindsight API URL (default: production).
        api_key: Hindsight API key. Falls back to ``HINDSIGHT_API_KEY``.
        xai_api_key: Grok API key. Falls back to ``XAI_API_KEY``.
        grok_api_base: Grok API base URL (default: ``https://api.grok.com/v1``).
        model: Default Grok model.
        budget: Default recall/reflect budget (low/mid/high).
        max_tokens: Default max tokens for recall.
        tags: Default tags for retain operations.
        recall_tags: Default tags to filter recall/search.
        recall_tags_match: Tag matching mode.
        authorization_style: ``token`` or ``headers`` for remote MCP auth.

    Returns:
        The configured HindsightGrokConfig.
    """
    global _global_config

    resolved_url = hindsight_api_url or DEFAULT_HINDSIGHT_API_URL
    resolved_key = api_key or os.environ.get(HINDSIGHT_API_KEY_ENV)
    resolved_xai = xai_api_key or os.environ.get(XAI_API_KEY_ENV)
    resolved_base = (grok_api_base or DEFAULT_GROK_API_BASE).rstrip("/")

    _global_config = HindsightGrokConfig(
        hindsight_api_url=resolved_url,
        api_key=resolved_key,
        xai_api_key=resolved_xai,
        grok_api_base=resolved_base,
        model=model,
        budget=budget,
        max_tokens=max_tokens,
        tags=tags,
        recall_tags=recall_tags,
        recall_tags_match=recall_tags_match,
        authorization_style=authorization_style,
    )

    return _global_config


def get_config() -> HindsightGrokConfig | None:
    """Get the current global configuration."""
    return _global_config


def reset_config() -> None:
    """Reset global configuration to None."""
    global _global_config
    _global_config = None
