"""Build Grok remote-MCP tool configs that point at a Hindsight memory bank.

The Grok Responses API accepts a tools entry of ``type: mcp``. xAI opens
the MCP session itself, so this module only constructs the request object.

Auth and URL notes, verified against the public xAI docs and OpenAPI schema
(see the integration README):

- ``authorization`` is documented as "a token that will be set in the
  Authorization header". The official cookbook states that the value reaches
  the MCP server as ``Authorization: Bearer <token>``, so this helper sends
  the **bare** Hindsight API key, not a string that already starts with
  ``Bearer ``.
- ``server_url`` is a required string. Neither the guide nor the OpenAPI
  schema says whether a trailing slash is required. Hindsight documents the
  single-bank endpoint as ``/mcp/{bank_id}/`` (trailing slash). This helper
  emits that form. Pass ``server_url=`` to override.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from ._client import resolve_api_key, resolve_api_url
from .config import AuthorizationStyle, get_config
from .errors import HindsightError

DEFAULT_SERVER_LABEL = "hindsight"
DEFAULT_ALLOWED_TOOLS: tuple[str, ...] = ("retain", "recall", "reflect")
DEFAULT_SERVER_DESCRIPTION = (
    "Hindsight long-term memory for one bank. Use retain to store facts, "
    "recall to search memories, and reflect to synthesize an answer from memory."
)

# Tools that mutate or destroy memory. Never included in the default allowlist.
DESTRUCTIVE_MCP_TOOLS: frozenset[str] = frozenset(
    {
        "delete_bank",
        "clear_memories",
        "invalidate_memory",
        "delete_document",
        "delete_mental_model",
        "clear_mental_model",
        "delete_directive",
        "delete_page_node",
        "delete_knowledge_bank",
        "delete_knowledge_document",
    }
)


def normalize_authorization_token(api_key: str) -> str:
    """Return the bare token that belongs in the MCP ``authorization`` field.

    Strips a leading ``Bearer `` prefix if the caller already included one, so
    the value is not double-prefixed when xAI writes the header.
    """
    token = api_key.strip()
    if token.lower() == "bearer" or token.lower().startswith("bearer "):
        token = token[6:].strip()
    if not token:
        raise HindsightError("Hindsight API key is empty.")
    return token


def mcp_server_url(
    bank_id: str,
    *,
    hindsight_api_url: str | None = None,
    trailing_slash: bool = True,
) -> str:
    """Return the single-bank Hindsight MCP URL for ``bank_id``.

    Args:
        bank_id: Memory bank to pin. Required so the model cannot reach other banks.
        hindsight_api_url: Hindsight API base URL.
        trailing_slash: When True (default), emit Hindsight's documented
            ``/mcp/{bank_id}/`` form. When False, omit the final slash.

    Returns:
        Absolute MCP server URL.
    """
    bank = _validate_bank_id(bank_id)
    base = resolve_api_url(hindsight_api_url).rstrip("/")
    path = f"{base}/mcp/{quote(bank, safe=':@-._~')}"
    if trailing_slash:
        return path + "/"
    return path


def build_mcp_tool(
    *,
    bank_id: str,
    api_key: str | None = None,
    hindsight_api_url: str | None = None,
    server_url: str | None = None,
    server_label: str = DEFAULT_SERVER_LABEL,
    server_description: str | None = DEFAULT_SERVER_DESCRIPTION,
    allowed_tools: list[str] | tuple[str, ...] | None = None,
    authorization_style: AuthorizationStyle | None = None,
    trailing_slash: bool = True,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Build one Grok Responses API remote-MCP tool object.

    The returned dict is ready to drop into the ``tools`` array of
    ``POST /v1/responses``. By default it:

    - scopes the connection to ``/mcp/{bank_id}/``
    - restricts ``allowed_tools`` to ``retain``, ``recall``, and ``reflect``
    - puts the bare Hindsight API key in ``authorization``

    Args:
        bank_id: Memory bank to pin.
        api_key: Hindsight API key. Falls back to config / ``HINDSIGHT_API_KEY``.
        hindsight_api_url: Hindsight API base URL.
        server_url: Optional full MCP URL. When set, ``bank_id`` is still
            required (for call-site clarity) but the URL is used as given.
        server_label: Label used for tool-call prefixing.
        server_description: Optional server description for the model.
        allowed_tools: Tool names to expose. Defaults to retain/recall/reflect.
            An empty list is rejected because xAI treats empty as "allow all".
        authorization_style: ``token`` (default) or ``headers``.
        trailing_slash: Passed through to :func:`mcp_server_url`.
        extra_headers: Additional headers merged into ``headers``.

    Returns:
        A dict matching the Grok MCP tool schema.

    Raises:
        HindsightError: If ``bank_id`` is invalid, ``allowed_tools`` is empty,
            or a Hindsight API key cannot be resolved.
    """
    _validate_bank_id(bank_id)
    if not server_label or not server_label.strip():
        raise HindsightError("server_label is required.")

    tools = list(DEFAULT_ALLOWED_TOOLS if allowed_tools is None else allowed_tools)
    if not tools:
        raise HindsightError(
            "allowed_tools must list at least one tool. An empty list lets Grok use every tool the MCP server exposes."
        )

    key = resolve_api_key(api_key)
    if not key:
        raise HindsightError(
            "No Hindsight API key configured. Pass api_key=, call configure(), or set HINDSIGHT_API_KEY."
        )
    token = normalize_authorization_token(key)

    config = get_config()
    style: AuthorizationStyle = authorization_style or (config.authorization_style if config else "token")

    url = (
        server_url
        if server_url is not None
        else mcp_server_url(bank_id, hindsight_api_url=hindsight_api_url, trailing_slash=trailing_slash)
    )
    if not url or not str(url).strip():
        raise HindsightError("server_url is required.")

    tool: dict[str, Any] = {
        "type": "mcp",
        "server_url": url,
        "server_label": server_label.strip(),
        "allowed_tools": tools,
    }
    if server_description:
        tool["server_description"] = server_description

    headers: dict[str, str] = dict(extra_headers) if extra_headers else {}
    if style == "headers":
        headers["Authorization"] = f"Bearer {token}"
        tool["headers"] = headers
    else:
        tool["authorization"] = token
        if headers:
            tool["headers"] = headers

    return tool


def _validate_bank_id(bank_id: str) -> str:
    if bank_id is None:
        raise HindsightError("bank_id is required so the MCP connection is scoped to one bank.")
    bank = str(bank_id).strip()
    if not bank:
        raise HindsightError("bank_id is required so the MCP connection is scoped to one bank.")
    if "/" in bank or bank in {".", ".."}:
        raise HindsightError("bank_id must not contain '/' or path-relative segments.")
    return bank
