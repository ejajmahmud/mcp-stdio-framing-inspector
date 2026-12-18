"""MCP Stdio Framing Inspector: validates and repairs newline-delimited JSON-RPC 2.0 stdio streams."""
from .core import (
    FrameViolation,
    StdioInspectionPolicy,
    StdioInspectorError,
    StdioStreamReport,
    inspect_stdio_stream,
)

__version__ = "0.1.0"
__all__ = [
    "FrameViolation",
    "StdioInspectionPolicy",
    "StdioInspectorError",
    "StdioStreamReport",
    "inspect_stdio_stream",
]
