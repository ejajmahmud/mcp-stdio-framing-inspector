"""CLI entrypoint for mcp-stdio-framing-inspector."""
import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from .core import StdioInspectionPolicy, StdioInspectorError, inspect_stdio_stream


DEMO_STREAM = (
    "[INFO] Booting MCP server...\n"
    '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}\n'
    '{"jsonrpc":"2.0","id":1,"result":{"protocolVersion":"2025-03-26"}}\n'
    '{"jsonrpc":"2.0","id":99,"result":{}}\n'
)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="mcp-stdio-framing-inspector", description="Inspect and repair MCP stdio NDJSON JSON-RPC 2.0 streams.")
    parser.add_argument("--demo", action="store_true", help="Run built-in MCP stdio stream inspection demo")
    parser.add_argument("--input", type=str, help="Path to captured stdio stream file")
    parser.add_argument("--max-bytes", type=int, default=1_048_576, help="Maximum allowed bytes per frame")
    args = parser.parse_args(argv)

    policy = StdioInspectionPolicy(max_frame_bytes=args.max_bytes)

    if args.demo:
        rep = inspect_stdio_stream(DEMO_STREAM, policy=policy)
        print(json.dumps({"demo": True, "report": rep.to_dict()}, indent=2))
        return 0

    if not args.input:
        parser.error("Provide --input <stdio.ndjson> or --demo")

    try:
        raw = Path(args.input).read_bytes()
        rep = inspect_stdio_stream(raw, policy=policy)
    except (OSError, StdioInspectorError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(rep.to_dict(), indent=2))
    return 0 if rep.clean else 1


if __name__ == "__main__":
    raise SystemExit(main())
