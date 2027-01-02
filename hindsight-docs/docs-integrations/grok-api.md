---
sidebar_position: 43
title: "Grok API Memory with Hindsight | Integration Guide"
description: "Add long-term memory to apps on the Grok (xAI) API. Connect Hindsight as a remote MCP server scoped to one bank, or call retain, recall, and reflect yourself with function calling."
---

# Grok API

Persistent memory for applications that call the [Grok (xAI) API](https://docs.grok.com). Two routes:

1. **Remote MCP** — add one `type: mcp` tool. xAI connects to Hindsight and runs the tools. No tool loop in your code.
2. **Function calling** — you define `hindsight_retain` / `hindsight_recall` / `hindsight_reflect`, run them with the Hindsight Python client, and send the results back. Use this when you need to decide when memory is read or written.

This page is for the Grok **API**. For Grok Bot and Cursor, see [Grok Bot](./grok-bot).

## Features

- **Remote MCP** — Grok talks to Hindsight Cloud at a single-bank URL
- **Allowlisted tools** — `allowed_tools` is `retain`, `recall`, and `reflect`, so delete tools stay hidden
- **Function calling** — full control over dispatch, including a read-only tool set
- **Thin Python helper** — `hindsight-grok` builds the request objects and dispatches function calls

## Before you start

- A Grok API key (`XAI_API_KEY`)
- A Hindsight API key. [Sign up free](https://ui.hindsight.ai) for Hindsight Cloud
- A memory bank id, for example `user-123`

:::tip Recommended: Hindsight Cloud
Remote MCP needs a public HTTPS MCP URL. Hindsight Cloud already serves
`https://api.hindsight.ai/mcp/{bank_id}/`.
:::

## Route 1 — remote MCP

The Grok Responses API (`POST https://api.grok.com/v1/responses`) accepts a remote MCP tool.
xAI opens the MCP session, lists tools, and calls them. See
[Remote MCP tools](https://docs.grok.com/developers/tools/remote-mcp).

Scope the connection to **one bank** and **restrict the tools**:

```bash
curl https://api.grok.com/v1/responses \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $XAI_API_KEY" \
  -d '{
    "model": "grok-4.7",
    "input": "What do you remember about my UI preferences?",
    "tools": [
      {
        "type": "mcp",
        "server_url": "https://api.hindsight.ai/mcp/user-123/",
        "server_label": "hindsight",
        "server_description": "Hindsight long-term memory for one bank. Use retain to store facts, recall to search memories, and reflect to synthesize an answer from memory.",
        "allowed_tools": ["retain", "recall", "reflect"],
        "authorization": "'"$HINDSIGHT_API_KEY"'"
      }
    ]
  }'
```

```python
import os
import requests

response = requests.post(
    "https://api.grok.com/v1/responses",
    headers={
        "Authorization": f"Bearer {os.environ['XAI_API_KEY']}",
        "Content-Type": "application/json",
    },
    json={
        "model": "grok-4.7",
        "input": "What do you remember about my UI preferences?",
        "tools": [
            {
                "type": "mcp",
                "server_url": "https://api.hindsight.ai/mcp/user-123/",
                "server_label": "hindsight",
                "allowed_tools": ["retain", "recall", "reflect"],
                "authorization": os.environ["HINDSIGHT_API_KEY"],
            }
        ],
    },
    timeout=120,
)
response.raise_for_status()
print(response.json())
```

### Why these fields

| Choice | Reason |
| --- | --- |
| `server_url` = `https://api.hindsight.ai/mcp/{bank_id}/` | Single-bank mode. Tools do not take a `bank_id`, and the connection cannot reach other banks. See the [MCP Server reference](/developer/mcp-server). |
| `allowed_tools` = `retain`, `recall`, `reflect` | Without `allowed_tools`, Grok receives **every** tool the server lists, including `delete_bank`, `clear_memories`, `delete_document`, and the other delete tools. |
| `authorization` = the bare Hindsight API key | See [Authorization](#authorization) below. |

Do not point this route at `https://api.hindsight.ai/mcp/` (all banks) unless you also keep a tight `allowed_tools` list. The single-bank URL is the default because it drops bank-management tools from the server's own list as well.

`require_approval` and `connector_id` are OpenAI Responses fields. The xAI Remote MCP guide says they are not currently supported. Do not send them.

### Authorization

The Remote MCP guide describes `authorization` as "a token that will be set in the Authorization header on requests to the MCP server." The official [Database over MCP cookbook](https://docs.grok.com/cookbook/examples/database-over-mcp) is more specific: `authorization` reaches the server as `Authorization: Bearer <token>`.

Pass the **bare** Hindsight API key:

```json
"authorization": "hsk_..."
```

Do not pass `"Bearer hsk_..."`. That would ask xAI to send `Authorization: Bearer Bearer hsk_...` if the cookbook behaviour is what the API implements.

The OpenAPI schema lists `authorization` as a nullable string and does not describe the Bearer prefix. If a live call is rejected, send the header yourself and omit `authorization`:

```json
"headers": { "Authorization": "Bearer hsk_..." }
```

Hindsight Cloud expects `Authorization: Bearer <key>` (or OAuth). Unauthenticated MCP requests return `401` with `WWW-Authenticate: Bearer`.

### Trailing slash on `server_url`

xAI's Remote MCP guide and OpenAPI schema require `server_url` and do not mention a trailing slash. Official examples use URLs such as `https://mcp.deepwiki.com/mcp` with no trailing slash.

Hindsight documents the single-bank endpoint as `/mcp/{bank_id}/` **with** a trailing slash. This integration uses that documented form.

A live probe of Hindsight Cloud on 2027-01-01, without credentials, returned the same `401 Authentication failed` for both `/mcp/default` and `/mcp/default/` (and for `/mcp` vs `/mcp/`). That shows the HTTP router currently accepts both spellings. It does **not** prove that Grok's MCP client treats them the same after authentication. If a connection fails, retry with the other spelling, or set `server_url` explicitly.

### Python helper

```bash
pip install hindsight-grok
```

```python
import os
from hindsight_grok import build_mcp_tool, build_responses_request, create_response

tool = build_mcp_tool(
    bank_id="user-123",
    api_key=os.environ["HINDSIGHT_API_KEY"],
)
response = create_response(
    build_responses_request(
        input="Remember that I prefer dark mode, then confirm.",
        tools=[tool],
    )
)
print(response)
```

`build_mcp_tool()` always sets `allowed_tools`. An empty list is rejected, because xAI treats empty as allow-all.

## Route 2 — function calling

Use this route when your application should approve writes, hide retain, log every call, or talk to a Hindsight URL that Grok cannot reach.

Grok function tools on the Responses API use the flat shape
`{"type": "function", "name": ..., "parameters": ...}`. See
[Function calling](https://docs.grok.com/developers/tools/function-calling).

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
client = Hindsight(
    base_url="https://api.hindsight.ai",
    api_key=os.environ["HINDSIGHT_API_KEY"],
)
tools = function_tool_definitions()  # retain, recall, reflect

response = create_response(
    build_responses_request(
        input="Remember that I prefer dark mode",
        tools=tools,
    )
)

# Dispatch only if your policy allows it. Pass include_retain=False for read-only.
outputs = function_call_outputs(
    response.get("output") or [],
    bank_id=bank_id,
    client=client,
)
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

The three tools:

- **`hindsight_retain`** — store information to long-term memory
- **`hindsight_recall`** — search long-term memory
- **`hindsight_reflect`** — synthesize a reasoned answer from memories

`function_call_outputs()` ignores non-function items, refuses unknown names, and returns handler errors as JSON tool output so the model can recover.

## Example script

From `hindsight-integrations/grok`:

```bash
export HINDSIGHT_API_KEY=hsk_...
export XAI_API_KEY=...

python examples/memory_agent.py --mode mcp --bank-id user-123
python examples/memory_agent.py --mode functions --bank-id user-123 --read-only
```

If either key is missing, the script prints the request JSON and exits without calling the network.

## Self-hosted Hindsight

Function calling works with any Hindsight URL your process can reach, including `http://localhost:8888`.

Remote MCP does **not**: xAI connects from its own network, so the MCP URL must be public HTTPS. Put a TLS terminator in front of the instance, keep API-key auth on, and pass that public `/mcp/{bank_id}/` URL as `server_url`.

## Which route to use

| Need | Route |
| --- | --- |
| Fastest setup, no tool loop | Remote MCP |
| One bank, no delete tools | Remote MCP with the allowlist on this page |
| Approve or skip writes | Function calling |
| Private Hindsight URL | Function calling |
| Custom retain tags, budgets, or logging | Function calling |

## Requirements

- Python >= 3.10 for the helper
- `hindsight-client` >= 0.4.0
- A Grok API key and a Hindsight API key
