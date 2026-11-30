"""Small local web UI for auditing traces interactively (stdlib http.server)."""

from __future__ import annotations

import argparse
import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .auditor import evaluate_trace, load_test_prompts, load_tools, load_traces
from .schema import ToolSpec, TraceRecord

STATIC_DIR = Path(__file__).parent / "static"


def _trace_to_json_dict(raw: dict[str, Any]) -> dict[str, Any]:
    return raw


def make_handler(
    tools: dict[str, ToolSpec],
    raw_traces: list[dict[str, Any]],
    test_prompts: list[str],
):
    index_html = (STATIC_DIR / "index.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(index_html)))
                self.end_headers()
                self.wfile.write(index_html)
                return
            if path == "/api/traces":
                self._send_json(raw_traces)
                return
            if path == "/api/tools":
                self._send_json(
                    [
                        {
                            "name": t.name,
                            "description": t.description,
                            "parameters": {
                                k: {
                                    "type": v.type,
                                    "required": v.required,
                                    "enum": list(v.enum),
                                    "grounded": v.grounded,
                                }
                                for k, v in t.parameters.items()
                            },
                        }
                        for t in tools.values()
                    ]
                )
                return
            self._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:
            path = self.path.split("?", 1)[0]
            if path != "/api/audit":
                self._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                trace_obj = body.get("trace")
                if not isinstance(trace_obj, dict):
                    raise ValueError("`trace` object is required")
                strict_grounding = bool(body.get("strict_grounding", False))
                trace = TraceRecord.from_dict(trace_obj)
                result = evaluate_trace(
                    trace,
                    tools,
                    test_prompts=test_prompts,
                    strict_grounding=strict_grounding,
                )
                payload = result.to_dict()
                payload["user_prompt"] = trace.user_prompts[0] if trace.user_prompts else ""
                payload["final_answer"] = trace.final_answer
                payload["tool_calls"] = [
                    {"name": c.name, "arguments": c.arguments, "id": c.id}
                    for m in trace.messages
                    for c in m.tool_calls
                ]
                payload["tool_outputs"] = [
                    {"name": m.name or "", "tool_call_id": m.tool_call_id, "content": m.content}
                    for m in trace.messages
                    if m.role == "tool"
                ]
                payload["gold_answer"] = trace.gold_answer
                payload["judge"] = (
                    {
                        "verdict": trace.judge.verdict,
                        "target": trace.judge.target,
                        "graded_text": trace.judge.graded_text,
                        "reason": trace.judge.reason,
                    }
                    if trace.judge
                    else None
                )
                self._send_json(payload)
            except Exception as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)

    return Handler


def create_server(
    tools_path: str | Path,
    traces_path: str | Path,
    *,
    test_prompts_path: str | Path | None = None,
    host: str = "127.0.0.1",
    port: int = 8000,
) -> ThreadingHTTPServer:
    tools = load_tools(tools_path)
    raw_traces = [
        json.loads(line)
        for line in Path(traces_path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    # Validate all traces parse cleanly on startup
    _ = load_traces(traces_path)
    test_prompts = load_test_prompts(test_prompts_path)
    handler = make_handler(tools, raw_traces, test_prompts)
    return ThreadingHTTPServer((host, port), handler)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="trace_audit.web", description="Local web UI for agent-trace-audit")
    p.add_argument("--tools", default="demo/tools.json")
    p.add_argument("--traces", default="demo/traces.jsonl")
    p.add_argument("--test-prompts", default="demo/test_prompts.jsonl")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args(argv)
    server = create_server(
        args.tools,
        args.traces,
        test_prompts_path=args.test_prompts,
        host=args.host,
        port=args.port,
    )
    print(f"Serving agent-trace-audit at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
