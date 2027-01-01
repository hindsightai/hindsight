# hindsight-grok

Persistent memory for the [Grok (xAI) API](https://docs.grok.com) via Hindsight.

Two routes:

1. **Remote MCP (zero-code on the Grok side)** — `build_mcp_tool()` returns a
   Responses API `type: mcp` tool. xAI connects to Hindsight Cloud, scoped
   to one bank, with `allowed_tools` limited to `retain`, `recall`, and
   `reflect` so delete tools are not exposed.
2. **Function calling** — `function_tool_definitions()` plus
   `dispatch_tool_call()` / `function_call_outputs()` so your process decides
   when memory is read or written, using the Hindsight Python client.

This package is for the Grok **API**. For Grok Bot / Cursor, see
[hindsight-integrations/grok-bot](../grok-bot).

## Installation

```bash
pip install hindsight-grok
```

`hindsight-grok` pulls in `hindsight-client`. The example talks to Grok with
the standard library; no xAI SDK is required.

## Quick Start — remote MCP

> **Recommended: [Hindsight Cloud](https://ui.hindsight.ai)** — free tier, no self-hosting required.

```python
import os
from hindsight_grok import build_mcp_tool, build_responses_request, create_response

tool = build_mcp_tool(
    bank_id="user-123",
    api_key=os.environ["HINDSIGHT_API_KEY"],  # or set HINDSIGHT_API_KEY
)

response = create_response(
    build_responses_request(
        input="What do you remember about my UI preferences?",
        tools=[tool],
    ),
    api_key=os.environ["XAI_API_KEY"],
)
print(response)
```

The helper emits:

```json
{
  "type": "mcp",
  "server_url": "https://api.hindsight.ai/mcp/user-123/",
  "server_label": "hindsight",
  "server_description": "Hindsight long-term memory for one bank. ...",
  "allowed_tools": ["retain", "recall", "reflect"],
  "authorization": "<HINDSIGHT_API_KEY>"
}
```

### Request shape (verified against xAI docs)

Checked against [Remote MCP tools](https://docs.grok.com/developers/tools/remote-mcp),
the [OpenAPI schema](https://docs.grok.com/openapi.json) (`ModelTool` MCP variant),
and the [Database over MCP cookbook](https://docs.grok.com/cookbook/examples/database-over-mcp):

| Field | What this package sends | Source |
| --- | --- | --- |
| `type` | `"mcp"` | OpenAPI required |
| `server_url` | `https://api.hindsight.ai/mcp/{bank_id}/` | OpenAPI required string. Hindsight documents the trailing slash on single-bank endpoints. xAI docs do **not** say whether a trailing slash is required. |
| `server_label` | `"hindsight"` | OpenAPI required |
| `allowed_tools` | `["retain", "recall", "reflect"]` | REST / JS name. Empty means allow all, so the helper refuses an empty list. The xAI native SDK uses `allowed_tool_names` instead. |
| `authorization` | bare Hindsight API key | Guide: "a token that will be set in the Authorization header". Cookbook: the value reaches the server as `Authorization: Bearer <token>`. Do **not** pass `"Bearer <key>"` here. |

If a server rejects the `authorization` field, rebuild with
`authorization_style="headers"` so the helper sends
`headers: {"Authorization": "Bearer <key>"}` and omits `authorization`.

`require_approval` and `connector_id` appear on the OpenAPI schema; the Remote
MCP guide says they are not currently supported. This helper does not send them.

## Quick Start — function calling

```python
import os
from hindsight_client import Hindsight
from hindsight_grok import (
    build_responses_request,
    create_response,
    extract_output_text,
    function_call_outputs,
    function_tool_definitions,
)

bank_id = "user-123"
client = Hindsight(base_url="https://api.hindsight.ai", api_key=os.environ["HINDSIGHT_API_KEY"])
tools = function_tool_definitions()

response = create_response(build_responses_request(input="Remember that I prefer dark mode", tools=tools))

# Your code decides whether to run the calls (skip writes, log them, require a human, ...).
outputs = function_call_outputs(response.get("output") or [], bank_id=bank_id, client=client)
if outputs:
    response = create_response(
        build_responses_request(
            input=outputs,
            tools=tools,
            previous_response_id=response.get("id"),
        )
    )

print(extract_output_text(response))
```

Tools:

- **`hindsight_retain`** — store information
- **`hindsight_recall`** — search memory
- **`hindsight_reflect`** — synthesize an answer from memory

Pass `include_retain=False` to expose a read-only tool set.

## Example script

```bash
export HINDSIGHT_API_KEY=hsk_...
export XAI_API_KEY=xai-...

python examples/memory_agent.py --mode mcp --bank-id user-123
python examples/memory_agent.py --mode functions --bank-id user-123
python examples/memory_agent.py --mode functions --read-only --prompt "What do you remember?"
```

Without both keys the script prints the JSON request and exits.

## Self-hosting

```python
tool = build_mcp_tool(
    bank_id="user-123",
    api_key="...",
    hindsight_api_url="https://hindsight.example.com",
)
```

Grok's remote MCP client connects from xAI's side, so the MCP URL must be
public HTTPS. A laptop `localhost` URL will not work for the remote MCP route.
Function calling can use a private Hindsight URL because your process makes
those calls.

## Configuration reference

### `build_mcp_tool()`

| Parameter | Default | Description |
|---|---|---|
| `bank_id` | *required* | Bank pinned in `/mcp/{bank_id}/` |
| `api_key` | `HINDSIGHT_API_KEY` | Hindsight API key |
| `hindsight_api_url` | `https://api.hindsight.ai` | API base URL |
| `server_url` | derived | Override the MCP URL (used as given) |
| `allowed_tools` | retain, recall, reflect | Tool allowlist; empty is rejected |
| `authorization_style` | `"token"` | `"token"` or `"headers"` |
| `trailing_slash` | `True` | Emit Hindsight's documented `/mcp/{bank_id}/` form |

### `configure()`

| Parameter | Default | Description |
|---|---|---|
| `hindsight_api_url` | Hindsight Cloud | Hindsight API URL |
| `api_key` | `HINDSIGHT_API_KEY` env | Hindsight API key |
| `xai_api_key` | `XAI_API_KEY` env | Grok API key |
| `grok_api_base` | `https://api.grok.com/v1` | Grok API base |
| `model` | `grok-4.7` | Default model (the name used in current xAI examples) |
| `authorization_style` | `"token"` | Remote MCP auth style |

## Tests

```bash
uv sync
uv run pytest tests -v -m "not requires_real_llm"
```

Unit tests mock the Hindsight client and the Grok HTTP opener. They do not
use the network.

Live checks (`-m requires_real_llm`) run only when both `XAI_API_KEY` and
`HINDSIGHT_API_KEY` are set.

## Requirements

- Python >= 3.10
- hindsight-client >= 0.4.0
- A Hindsight API key and a Grok (`XAI_API_KEY`) API key
