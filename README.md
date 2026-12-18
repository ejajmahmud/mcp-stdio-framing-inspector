# MCP Stdio Framing Inspector ⚡

<p align="center">
  <img src="assets/architecture.svg" alt="MCP Stdio Framing Inspector Architecture" width="100%">
</p>

<p align="center">
  <a href="https://github.com/ejajmahmud/mcp-stdio-framing-inspector/releases"><img src="https://img.shields.io/github/v/release/ejajmahmud/mcp-stdio-framing-inspector?color=blue&label=version" alt="GitHub release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.9+-3776AB.svg?style=flat&logo=python&logoColor=white" alt="Python 3.9+"></a>
  <a href="https://github.com/ejajmahmud/mcp-stdio-framing-inspector/actions"><img src="https://img.shields.io/badge/tests-passing-brightgreen.svg" alt="Tests"></a>
</p>

**MCP Stdio Framing Inspector** is a production-ready developer tool and connector: Inspects and repairs newline-delimited JSON-RPC 2.0 streams over stdio for stray stdout logs, oversized frames, envelope errors, and unmatched IDs.

---

## 🚀 Problem Statement

MCP stdio servers communicate via strict newline-delimited JSON-RPC 2.0 frames on stdout; accidental print() logs, ANSI escape sequences, embedded CR characters, oversized payloads, or unmatched request/response IDs silently hang or crash MCP hosts.

---

## ⚡ Architecture Flow

```mermaid
flowchart LR
    Raw["Raw MCP Stdio Stream"] --> Split["Line & Byte Frame Scanner"]
    Split -->|Non-JSON / ANSI| Logs["Stray Stdout Log Bucket"]
    Split -->|JSON Line| Size["Max Frame Byte Gate"]
    Size --> Rpc["JSON-RPC 2.0 Envelope Check"]
    Rpc --> Corr["Request/Response ID Correlator"]
    Corr --> Out["StdioStreamReport + Repaired NDJSON"]
```

---

## 📊 Performance Benchmarks

| Metric | Raw json.loads() Loop | Blind Line Filter | MCP Stdio Framing Inspector | Improvement |
|---|---|---|---|---|
| Stdout Log Pollution | Crashes client transport | Drops silently | Isolates stray logs + repairs | **Zero transport crashes** |
| Envelope Compliance | Accepts malformed JSON | No schema check | Full JSON-RPC 2.0 XOR validation | **Catches protocol bugs** |
| ID Correlation | Unchecked | Unchecked | Tracks pending, dup & orphan IDs | **Detects hung RPCs** |

---

## 🛠️ Installation & Quickstart

```bash
pip install mcp_stdio_framing_inspector
```

### Python API

```python
from mcp_stdio_framing_inspector import inspect_stdio_stream

raw_stream = (
    "INFO: server starting on stdio\n"
    '{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n'
    '{"jsonrpc":"2.0","id":1,"result":{"tools":[]}}\n'
)
report = inspect_stdio_stream(raw_stream)
print(report.clean, len(report.valid_frames), report.stray_logs)
print(report.repaired_ndjson)
```

### CLI Usage

```bash
mcp-stdio-framing-inspector --help
```

---

## 📄 License

MIT License © 2026 Ejaj Mahmud
