"""Core inspector and repair engine for MCP stdio NDJSON JSON-RPC 2.0 streams."""
import json
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple, Union


ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


class StdioInspectorError(ValueError):
    """Raised when stream input type is invalid."""


@dataclass(frozen=True)
class StdioInspectionPolicy:
    """Inspection limits and repair options for MCP stdio streams."""

    max_frame_bytes: int = 1_048_576
    allow_stray_stdout_repair: bool = True
    require_response_match: bool = True
    flag_unclosed_requests: bool = False


@dataclass(frozen=True)
class FrameViolation:
    """Single framing, envelope, or correlation violation on a stdio line."""

    line_number: int
    code: str
    severity: str
    message: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "line_number": self.line_number,
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
        }


@dataclass(frozen=True)
class StdioStreamReport:
    """Inspection report and repaired NDJSON output for an MCP stdio stream."""

    clean: bool
    total_lines: int
    valid_frames: Tuple[Dict[str, Any], ...]
    stray_logs: Tuple[str, ...]
    unmatched_requests: Tuple[Union[int, str], ...]
    orphan_responses: Tuple[Union[int, str], ...]
    violations: Tuple[FrameViolation, ...]
    repaired_ndjson: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "clean": self.clean,
            "total_lines": self.total_lines,
            "valid_frame_count": len(self.valid_frames),
            "valid_frames": list(self.valid_frames),
            "stray_logs": list(self.stray_logs),
            "unmatched_requests": list(self.unmatched_requests),
            "orphan_responses": list(self.orphan_responses),
            "violations": [v.to_dict() for v in self.violations],
            "repaired_ndjson": self.repaired_ndjson,
        }


def _is_valid_id(val: Any) -> bool:
    return isinstance(val, (str, int)) and not isinstance(val, bool)


def _validate_jsonrpc_envelope(obj: Any, line_no: int) -> Tuple[Optional[str], Optional[FrameViolation]]:
    if not isinstance(obj, dict):
        return None, FrameViolation(line_no, "NON_OBJECT_JSON_FRAME", "high", "JSON-RPC frame must be a JSON object.")
    if obj.get("jsonrpc") != "2.0":
        return None, FrameViolation(line_no, "INVALID_JSONRPC_VERSION", "high", f"Expected jsonrpc='2.0', got {obj.get('jsonrpc')!r}.")

    has_method = "method" in obj
    has_id = "id" in obj
    has_result = "result" in obj
    has_error = "error" in obj

    if has_method:
        if not isinstance(obj.get("method"), str) or not obj["method"].strip():
            return None, FrameViolation(line_no, "INVALID_METHOD", "high", "'method' must be a non-empty string.")
        if has_result or has_error:
            return None, FrameViolation(line_no, "REQUEST_HAS_RESULT_OR_ERROR", "high", "Request/notification cannot include result or error.")
        if has_id:
            if not _is_valid_id(obj["id"]):
                return None, FrameViolation(line_no, "INVALID_REQUEST_ID", "high", "Request 'id' must be a string or integer.")
            return "request", None
        return "notification", None

    # Response
    if not has_id or (obj["id"] is not None and not _is_valid_id(obj["id"])):
        return None, FrameViolation(line_no, "INVALID_RESPONSE_ID", "high", "Response missing valid 'id'.")
    if has_result == has_error:
        return None, FrameViolation(line_no, "RESULT_ERROR_XOR_VIOLATION", "high", "Response must contain exactly one of 'result' or 'error'.")
    if has_error:
        err = obj["error"]
        if not isinstance(err, dict) or not isinstance(err.get("code"), int) or isinstance(err.get("code"), bool) or not isinstance(err.get("message"), str):
            return None, FrameViolation(line_no, "INVALID_ERROR_OBJECT", "high", "JSON-RPC error requires integer 'code' and string 'message'.")
    return "response", None


def inspect_stdio_stream(
    stream: Union[str, bytes],
    policy: Optional[StdioInspectionPolicy] = None,
) -> StdioStreamReport:
    """Inspect and repair an NDJSON JSON-RPC 2.0 stdio stream."""
    pol = policy or StdioInspectionPolicy()
    if isinstance(stream, bytes):
        text = stream.decode("utf-8", errors="replace")
    elif isinstance(stream, str):
        text = stream
    else:
        raise StdioInspectorError("Stream must be str or bytes.")

    raw_lines = text.split("\n")
    if raw_lines and raw_lines[-1] == "":
        raw_lines = raw_lines[:-1]

    valid_frames: List[Dict[str, Any]] = []
    stray_logs: List[str] = []
    violations: List[FrameViolation] = []
    pending_ids: Dict[Union[int, str], int] = {}
    orphan_responses: List[Union[int, str]] = []

    for idx, raw_line in enumerate(raw_lines, start=1):
        if "\r" in raw_line:
            violations.append(FrameViolation(idx, "EMBEDDED_CARRIAGE_RETURN", "medium", "Line contains raw '\\r' violating strict NDJSON framing."))
        line = raw_line.rstrip("\r")
        if not line.strip():
            continue

        byte_len = len(line.encode("utf-8"))
        if byte_len > pol.max_frame_bytes:
            violations.append(FrameViolation(idx, "OVERSIZED_FRAME", "critical", f"Frame size {byte_len}B exceeds {pol.max_frame_bytes}B."))
            continue

        cleaned_ansi = ANSI_RE.sub("", line).strip()
        try:
            obj = json.loads(cleaned_ansi)
        except json.JSONDecodeError:
            stray_logs.append(cleaned_ansi)
            violations.append(FrameViolation(
                idx,
                "STRAY_STDOUT_LOG_POLLUTION",
                "high" if not pol.allow_stray_stdout_repair else "medium",
                f"Non-JSON stdout line detected: {cleaned_ansi[:60]!r}",
            ))
            continue

        if cleaned_ansi != line.strip():
            violations.append(FrameViolation(idx, "ANSI_ESCAPE_POLLUTION", "medium", "ANSI escape sequence found in JSON frame."))

        kind, env_err = _validate_jsonrpc_envelope(obj, idx)
        if env_err is not None:
            violations.append(env_err)
            continue

        if kind == "request":
            rid = obj["id"]
            if rid in pending_ids:
                violations.append(FrameViolation(idx, "DUPLICATE_PENDING_REQUEST_ID", "high", f"Request id {rid!r} already pending."))
            pending_ids[rid] = idx
        elif kind == "response":
            rid = obj["id"]
            if rid is not None:
                if rid in pending_ids:
                    del pending_ids[rid]
                else:
                    orphan_responses.append(rid)
                    if pol.require_response_match:
                        violations.append(FrameViolation(idx, "ORPHAN_RESPONSE_ID", "high", f"Response id {rid!r} has no matching pending request."))

        valid_frames.append(obj)

    unmatched = tuple(pending_ids.keys())
    if pol.flag_unclosed_requests:
        for rid, lno in pending_ids.items():
            violations.append(FrameViolation(lno, "UNMATCHED_PENDING_REQUEST", "medium", f"Request id {rid!r} had no response in stream."))

    repaired = "\n".join(json.dumps(f, separators=(",", ":"), ensure_ascii=False) for f in valid_frames)
    if repaired:
        repaired += "\n"

    clean = len(violations) == 0
    return StdioStreamReport(
        clean=clean,
        total_lines=len(raw_lines),
        valid_frames=tuple(valid_frames),
        stray_logs=tuple(stray_logs),
        unmatched_requests=unmatched,
        orphan_responses=tuple(orphan_responses),
        violations=tuple(violations),
        repaired_ndjson=repaired,
    )
