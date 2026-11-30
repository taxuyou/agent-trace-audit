"""Unit tests for evaluator-verdict auditing against raw trace evidence."""

from __future__ import annotations

from trace_audit.auditor import evaluate_trace
from trace_audit.schema import ParamSpec, ToolSpec, TraceRecord

TOOLS = {
    "get_shipment_status": ToolSpec(
        name="get_shipment_status",
        parameters={"order_id": ParamSpec(type="string", required=True, grounded=True)},
    ),
    "lookup_order": ToolSpec(
        name="lookup_order",
        parameters={"order_id": ParamSpec(type="string", required=True, grounded=True)},
    ),
}


def test_citation_id_only_evaluator_error():
    tr = TraceRecord.from_dict({
        "id": "e1",
        "messages": [
            {"role": "user", "content": "ORD-4021 배송 상태를 알려 주세요."},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "get_shipment_status", "arguments": {"order_id": "ORD-4021"}}]},
            {"role": "tool", "tool_call_id": "c1", "name": "get_shipment_status", "content": '{"status": "배송 완료", "delivered_at": "2026-10-14", "doc_ref": "[REF-09]"}'},
            {"role": "assistant", "content": "주문 ORD-4021은 2026-10-14에 배송 완료되었습니다."},
        ],
        "gold_facts": ["ORD-4021", "배송 완료", "2026-10-14"],
        "judge": {"verdict": "fail", "target": "citation_id", "graded_text": "[REF-09]"},
    })
    res = evaluate_trace(tr, TOOLS)
    assert res.verdict == "evaluator_error"
    assert res.rule_passed is True
    assert res.answer_matches_gold is True
    assert any(f.code == "citation_id_only" for f in res.audit_findings)


def test_format_overstrict_evaluator_error():
    tr = TraceRecord.from_dict({
        "id": "e2",
        "messages": [
            {"role": "user", "content": "ORD-5510 결제 금액 알려 주세요."},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "lookup_order", "arguments": {"order_id": "ORD-5510"}}]},
            {"role": "tool", "tool_call_id": "c1", "name": "lookup_order", "content": '{"amount": 42000}'},
            {"role": "assistant", "content": "ORD-5510의 금액은 42,000원입니다."},
        ],
        "gold_facts": ["ORD-5510", "42000"],
        "judge": {"verdict": "fail", "target": "raw_format", "graded_text": "42,000 != 42000"},
    })
    res = evaluate_trace(tr, TOOLS)
    assert res.verdict == "evaluator_error"
    assert any(f.code == "format_overstrict" for f in res.audit_findings)


def test_confirmed_fail_when_gold_fact_missing():
    tr = TraceRecord.from_dict({
        "id": "e3",
        "messages": [
            {"role": "user", "content": "ORD-4021 배송 상태?"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "get_shipment_status", "arguments": {"order_id": "ORD-4021"}}]},
            {"role": "tool", "tool_call_id": "c1", "name": "get_shipment_status", "content": '{"status": "배송 완료"}'},
            {"role": "assistant", "content": "주문 ORD-4021은 아직 배송 준비 중입니다."},
        ],
        "gold_facts": ["ORD-4021", "배송 완료"],
        "judge": {"verdict": "fail", "target": "final_answer"},
    })
    res = evaluate_trace(tr, TOOLS)
    assert res.verdict == "confirmed_fail"
    assert res.answer_matches_gold is False
    assert any(f.code == "missing_gold_fact" for f in res.audit_findings)


def test_missed_defect_when_judge_passes_dropped_tool_call():
    tr = TraceRecord.from_dict({
        "id": "e4",
        "messages": [
            {"role": "user", "content": "ORD-4021 상태?"},
            {"role": "tool", "tool_call_id": "c1", "name": "get_shipment_status", "content": '{"status": "배송 완료"}'},
            {"role": "assistant", "content": "주문 ORD-4021은 배송 완료되었습니다."},
        ],
        "gold_facts": ["ORD-4021", "배송 완료"],
        "judge": {"verdict": "pass", "target": "final_answer"},
    })
    res = evaluate_trace(tr, TOOLS)
    assert res.verdict == "missed_defect"
    assert res.rule_passed is False
    assert any(f.code == "dropped_tool_call" for f in res.rule_findings)
    assert any(f.code == "rule_defect_missed" for f in res.audit_findings)


def test_consistent_pass_when_all_match():
    tr = TraceRecord.from_dict({
        "id": "e5",
        "messages": [
            {"role": "user", "content": "ORD-4021 배송 상태?"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "get_shipment_status", "arguments": {"order_id": "ORD-4021"}}]},
            {"role": "tool", "tool_call_id": "c1", "name": "get_shipment_status", "content": '{"status": "배송 완료"}'},
            {"role": "assistant", "content": "주문 ORD-4021은 배송 완료되었습니다."},
        ],
        "gold_facts": ["ORD-4021", "배송 완료"],
        "judge": {"verdict": "pass", "target": "final_answer"},
    })
    res = evaluate_trace(tr, TOOLS)
    assert res.verdict == "consistent_pass"
    assert res.rule_passed is True
    assert res.answer_matches_gold is True


def test_unjudged_trace_returns_rule_pass_or_rule_fail():
    ok = TraceRecord.from_dict({
        "id": "u1",
        "messages": [
            {"role": "user", "content": "ORD-1001 조회"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "lookup_order", "arguments": {"order_id": "ORD-1001"}}]},
            {"role": "tool", "tool_call_id": "c1", "name": "lookup_order", "content": '{"status": "완료"}'},
            {"role": "assistant", "content": "ORD-1001은 완료입니다."},
        ],
        "gold_facts": ["ORD-1001", "완료"],
    })
    assert evaluate_trace(ok, TOOLS).verdict == "rule_pass"

    bad = TraceRecord.from_dict({
        "id": "u2",
        "messages": [
            {"role": "user", "content": "ORD-1001 조회"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "lookup_order", "arguments": {"order_id": "ORD-9999"}}]},
            {"role": "tool", "tool_call_id": "c1", "name": "lookup_order", "content": "{}"},
            {"role": "assistant", "content": "없습니다."},
        ],
    })
    assert evaluate_trace(bad, TOOLS).verdict == "rule_fail"
