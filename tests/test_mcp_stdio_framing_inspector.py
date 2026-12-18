"""Unit tests for mcp-stdio-framing-inspector."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from mcp_stdio_framing_inspector import (
    StdioInspectionPolicy,
    StdioInspectorError,
    inspect_stdio_stream,
)
from mcp_stdio_framing_inspector.cli import main as cli_main


class TestMcpStdioFramingInspector(unittest.TestCase):
    def test_clean_request_response_and_notification_stream(self) -> None:
        stream = (
            '{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n'
            '{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
            '{"jsonrpc":"2.0","id":1,"result":{"tools":[]}}\n'
        )
        rep = inspect_stdio_stream(stream)
        self.assertTrue(rep.clean)
        self.assertEqual(len(rep.valid_frames), 3)
        self.assertEqual(rep.unmatched_requests, ())
        self.assertEqual(rep.orphan_responses, ())

    def test_isolates_stray_stdout_logs_and_repairs_ndjson(self) -> None:
        stream = (
            "DEBUG: loading weights...\n"
            '{"jsonrpc":"2.0","id":"a","method":"ping"}\n'
            "WARNING: slow disk\n"
            '{"jsonrpc":"2.0","id":"a","result":{}}\n'
        )
        rep = inspect_stdio_stream(stream)
        self.assertFalse(rep.clean)
        self.assertEqual(rep.stray_logs, ("DEBUG: loading weights...", "WARNING: slow disk"))
        self.assertEqual(len(rep.valid_frames), 2)
        re_checked = inspect_stdio_stream(rep.repaired_ndjson)
        self.assertTrue(re_checked.clean)

    def test_detects_oversized_frames_and_crlf_pollution(self) -> None:
        big = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "echo", "params": {"s": "x" * 200}})
        stream = f"{big}\r\n"
        rep = inspect_stdio_stream(stream, policy=StdioInspectionPolicy(max_frame_bytes=80))
        self.assertFalse(rep.clean)
        codes = {v.code for v in rep.violations}
        self.assertIn("EMBEDDED_CARRIAGE_RETURN", codes)
        self.assertIn("OVERSIZED_FRAME", codes)

    def test_detects_jsonrpc_envelope_violations_and_orphan_ids(self) -> None:
        stream = (
            '{"jsonrpc":"1.0","id":1,"method":"ping"}\n'
            '{"jsonrpc":"2.0","id":2,"result":{},"error":{"code":-1,"message":"both"}}\n'
            '{"jsonrpc":"2.0","id":99,"result":{}}\n'
        )
        rep = inspect_stdio_stream(stream)
        self.assertFalse(rep.clean)
        codes = {v.code for v in rep.violations}
        self.assertIn("INVALID_JSONRPC_VERSION", codes)
        self.assertIn("RESULT_ERROR_XOR_VIOLATION", codes)
        self.assertIn("ORPHAN_RESPONSE_ID", codes)

    def test_rejects_invalid_stream_type(self) -> None:
        with self.assertRaises(StdioInspectorError):
            inspect_stdio_stream(12345)  # type: ignore[arg-type]

    def test_cli_demo_and_input(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["--demo"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertTrue(parsed["demo"])
        self.assertEqual(parsed["report"]["valid_frame_count"], 3)

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "stdio.ndjson"
            p.write_bytes(b'{"jsonrpc":"2.0","id":1,"method":"ping"}\n{"jsonrpc":"2.0","id":1,"result":{}}\n')
            out = io.StringIO()
            with redirect_stdout(out):
                rc2 = cli_main(["--input", str(p)])
            self.assertEqual(rc2, 0)
            self.assertTrue(json.loads(out.getvalue())["clean"])
