"""HTTP API and UI smoke tests for trace_audit.web."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from trace_audit.web import create_server

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def server_url():
    srv = create_server(
        ROOT / "demo/tools.json",
        ROOT / "demo/traces.jsonl",
        test_prompts_path=ROOT / "demo/test_prompts.jsonl",
        host="127.0.0.1",
        port=0,
    )
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=2)


def test_index_serves_html(server_url: str):
    with urllib.request.urlopen(server_url + "/") as resp:
        assert resp.status == 200
        html = resp.read().decode("utf-8")
        assert "agent-trace-audit" in html
        assert "#ffffff" in html


def test_get_traces_and_tools(server_url: str):
    with urllib.request.urlopen(server_url + "/api/traces") as resp:
        traces = json.loads(resp.read().decode("utf-8"))
        assert len(traces) == 12
        assert traces[3]["id"] == "t04"

    with urllib.request.urlopen(server_url + "/api/tools") as resp:
        tools = json.loads(resp.read().decode("utf-8"))
        assert {t["name"] for t in tools} == {
            "lookup_order",
            "get_shipment_status",
            "check_inventory",
            "create_return",
        }


def test_post_audit_evaluator_error_then_fixed_target(server_url: str):
    with urllib.request.urlopen(server_url + "/api/traces") as resp:
        t04 = next(t for t in json.loads(resp.read().decode("utf-8")) if t["id"] == "t04")

    def post(payload: dict) -> dict:
        req = urllib.request.Request(
            server_url + "/api/audit",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode("utf-8"))

    before = post({"trace": t04})
    assert before["verdict"] == "evaluator_error"
    assert any(f["code"] == "citation_id_only" for f in before["audit_findings"])

    fixed = dict(t04)
    fixed["judge"] = {"verdict": "pass", "target": "final_answer"}
    after = post({"trace": fixed})
    assert after["verdict"] == "consistent_pass"


def test_post_audit_bad_payload_returns_400(server_url: str):
    req = urllib.request.Request(
        server_url + "/api/audit",
        data=b'{"trace": "not-an-object"}',
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(req)
    assert exc.value.code == 400
