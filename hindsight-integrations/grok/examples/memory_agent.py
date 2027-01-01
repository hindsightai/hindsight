#!/usr/bin/env python3
"""Runnable Grok + Hindsight example.

Two modes:

- ``mcp`` — zero-code remote MCP. Grok talks to Hindsight itself.
- ``functions`` — function calling. This script dispatches retain/recall/reflect.

Without ``XAI_API_KEY`` the script prints the request it would send and exits 0
(dry run). A live call also needs ``HINDSIGHT_API_KEY``.

Examples::

    python examples/memory_agent.py --mode mcp --dry-run
    python examples/memory_agent.py --mode functions --prompt "Remember that I prefer tea"
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Allow running from a source checkout without installing the package.
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from hindsight_grok import (
    HindsightError,
    build_mcp_tool,
    build_responses_request,
    create_response,
    extract_output_text,
    function_call_outputs,
    function_tool_definitions,
)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Grok + Hindsight memory example")
    parser.add_argument("--mode", choices=("mcp", "functions"), default="mcp")
    parser.add_argument("--bank-id", default=os.getenv("HINDSIGHT_BANK_ID", "grok-demo"))
    parser.add_argument(
        "--prompt",
        default="Remember that I prefer dark mode, then confirm what you stored.",
    )
    parser.add_argument("--model", default=os.getenv("GROK_MODEL", "grok-4.7"))
    parser.add_argument("--dry-run", action="store_true", help="Print the request and exit")
    parser.add_argument(
        "--read-only",
        action="store_true",
        help="Function-calling mode: omit the retain tool so the model cannot write memory",
    )
    parser.add_argument("--max-turns", type=int, default=6)
    return parser.parse_args()


def _print_request(payload: dict) -> None:
    redacted = json.loads(json.dumps(payload))
    for tool in redacted.get("tools") or []:
        if "authorization" in tool:
            tool["authorization"] = "<HINDSIGHT_API_KEY>"
        headers = tool.get("headers")
        if isinstance(headers, dict) and "Authorization" in headers:
            headers["Authorization"] = "Bearer <HINDSIGHT_API_KEY>"
    print(json.dumps(redacted, indent=2))


def run_mcp(args: argparse.Namespace, *, live: bool) -> int:
    api_key = os.getenv("HINDSIGHT_API_KEY") or ("dry-run-key" if not live else None)
    tool = build_mcp_tool(
        bank_id=args.bank_id,
        api_key=api_key,
        hindsight_api_url=os.getenv("HINDSIGHT_API_URL"),
    )
    payload = build_responses_request(input=args.prompt, tools=[tool], model=args.model)
    if not live:
        print("Dry run: remote MCP request that would be POSTed to https://api.grok.com/v1/responses")
        _print_request(payload)
        return 0
    response = create_response(payload)
    print(extract_output_text(response) or json.dumps(response, indent=2))
    return 0


def run_functions(args: argparse.Namespace, *, live: bool) -> int:
    tools = function_tool_definitions(include_retain=not args.read_only)
    payload = build_responses_request(input=args.prompt, tools=tools, model=args.model)
    if not live:
        print("Dry run: function-calling request that would be POSTed to https://api.grok.com/v1/responses")
        _print_request(payload)
        return 0

    from hindsight_client import Hindsight

    client = Hindsight(
        base_url=os.getenv("HINDSIGHT_API_URL", "https://api.hindsight.ai"),
        api_key=os.environ["HINDSIGHT_API_KEY"],
    )
    response = create_response(payload)
    for _ in range(args.max_turns):
        outputs = function_call_outputs(
            response.get("output") or [],
            bank_id=args.bank_id,
            client=client,
        )
        if not outputs:
            print(extract_output_text(response) or json.dumps(response, indent=2))
            return 0
        response = create_response(
            build_responses_request(
                input=outputs,
                tools=tools,
                model=args.model,
                previous_response_id=response.get("id"),
            )
        )
    print(extract_output_text(response) or json.dumps(response, indent=2))
    return 0


def main() -> int:
    args = _parse_args()
    live = bool(os.getenv("XAI_API_KEY") and os.getenv("HINDSIGHT_API_KEY")) and not args.dry_run
    if not live and not args.dry_run:
        missing = [name for name in ("XAI_API_KEY", "HINDSIGHT_API_KEY") if not os.getenv(name)]
        print(
            "Live run skipped; missing "
            + ", ".join(missing)
            + ". Printing the request instead. Pass --dry-run to silence this note.",
            file=sys.stderr,
        )
    try:
        if args.mode == "mcp":
            return run_mcp(args, live=live)
        return run_functions(args, live=live)
    except HindsightError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
