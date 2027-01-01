"""Hindsight-Grok: remote MCP config and function-calling memory tools.

Two routes:

- Remote MCP — :func:`build_mcp_tool` returns a Grok ``type: mcp`` tool scoped
  to one bank and restricted to retain/recall/reflect.
- Function calling — :func:`function_tool_definitions` plus
  :func:`dispatch_tool_call` / :func:`function_call_outputs` so the application
  decides when memory is read or written.

Basic usage::

    from hindsight_grok import build_mcp_tool, function_tool_definitions

    mcp_tool = build_mcp_tool(bank_id="user-123", api_key="hsk_...")
    function_tools = function_tool_definitions()
"""

from ._version import __version__
from .config import (
    HindsightGrokConfig,
    configure,
    get_config,
    reset_config,
)
from .errors import HindsightError
from .mcp import (
    DEFAULT_ALLOWED_TOOLS,
    DEFAULT_SERVER_LABEL,
    DESTRUCTIVE_MCP_TOOLS,
    build_mcp_tool,
    mcp_server_url,
    normalize_authorization_token,
)
from .responses import build_responses_request, create_response, responses_url
from .tools import (
    FUNCTION_TOOL_NAMES,
    RECALL_TOOL_NAME,
    REFLECT_TOOL_NAME,
    RETAIN_TOOL_NAME,
    dispatch_tool_call,
    extract_output_text,
    function_call_outputs,
    function_tool_definitions,
)

__all__ = [
    "DEFAULT_ALLOWED_TOOLS",
    "DEFAULT_SERVER_LABEL",
    "DESTRUCTIVE_MCP_TOOLS",
    "FUNCTION_TOOL_NAMES",
    "RECALL_TOOL_NAME",
    "REFLECT_TOOL_NAME",
    "RETAIN_TOOL_NAME",
    "HindsightError",
    "HindsightGrokConfig",
    "__version__",
    "build_mcp_tool",
    "build_responses_request",
    "configure",
    "create_response",
    "dispatch_tool_call",
    "extract_output_text",
    "function_call_outputs",
    "function_tool_definitions",
    "get_config",
    "mcp_server_url",
    "normalize_authorization_token",
    "reset_config",
    "responses_url",
]
