"""Unit tests for deterministic rule checks."""

from __future__ import annotations

import pytest

from trace_audit.rules import check_trace_rules
from trace_audit.schema import ParamSpec, ToolSpec, TraceRecord


@pytest.fixture
def tools() -> dict[str, ToolSpec]:
    return {
        "lookup_order": ToolSpec(
            name="lookup_order",
            parameters={"order_id": ParamSpec(type="string", required=True, grounded=True)},
        ),
        "check_inventory": ToolSpec(
            name="check_inventory",
            parameters={
                "sku": ParamSpec(type="string", required=True, grounded=True),
                "warehouse": ParamSpec(
                    type="string",
                    required=False,
                    enum=("seoul", "busan", "incheon"),
                    grounded=False,
                ),
                "limit": ParamSpec(type="integer", required=False, grounded=False),
            },
        ),
        "create_return": ToolSpec(
            name="create_return",
            parameters={
                "order_id": ParamSpec(type="string", required=True, grounded=True),
                "reason": ParamSpec(
                    type="string",
                    required=True,
                    enum=("damaged", "wrong_item", "change_of_mind"),
                    grounded=False,
                ),
            },
        ),
    }


def _make_trace(messages: list[dict], *, trace_id: str = "x1") -> TraceRecord:
    return TraceRecord.from_dict({"id": trace_id, "messages": messages})


def test_clean_trace_passes(tools):
    tr = _make_trace([
        {"role": "user", "content": "주문 ORD-1001 상태를 알려 주세요."},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "lookup_order", "arguments": {"order_id": "ORD-1001"}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "lookup_order", "content": '{"status": "배송 중"}'},
        {"role": "assistant", "content": "주문 ORD-1001은 배송 중입니다."},
    ])
    findings = check_trace_rules(tr, tools)
    assert [f for f in findings if f.severity == "error"] == []


def test_unknown_tool_flagged(tools):
    tr = _make_trace([
        {"role": "user", "content": "ORD-1001 취소해 주세요."},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "cancel_order", "arguments": {"order_id": "ORD-1001"}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "cancel_order", "content": "error"},
        {"role": "assistant", "content": "지원하지 않습니다."},
    ])
    codes = {f.code for f in check_trace_rules(tr, tools)}
    assert "unknown_tool" in codes


def test_missing_required_arg_flagged(tools):
    tr = _make_trace([
        {"role": "user", "content": "ORD-1001 반품해 주세요."},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "create_return", "arguments": {"order_id": "ORD-1001"}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "create_return", "content": "{}"},
        {"role": "assistant", "content": "완료했습니다."},
    ])
    findings = check_trace_rules(tr, tools)
    assert any(f.code == "schema_violation" and "reason" in f.message for f in findings)


def test_unexpected_extra_arg_flagged(tools):
    tr = _make_trace([
        {"role": "user", "content": "ORD-1001 조회"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "lookup_order", "arguments": {"order_id": "ORD-1001", "foo": "bar"}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "lookup_order", "content": "{}"},
        {"role": "assistant", "content": "조회 완료"},
    ])
    findings = check_trace_rules(tr, tools)
    assert any(f.code == "schema_violation" and "foo" in f.message for f in findings)


def test_wrong_type_arg_flagged(tools):
    tr = _make_trace([
        {"role": "user", "content": "SKU-100 재고 확인"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "check_inventory", "arguments": {"sku": "SKU-100", "limit": "ten"}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "check_inventory", "content": "{}"},
        {"role": "assistant", "content": "재고 5개"},
    ])
    findings = check_trace_rules(tr, tools)
    assert any(f.code == "schema_violation" and "integer" in f.message for f in findings)


def test_bool_not_accepted_as_integer(tools):
    tr = _make_trace([
        {"role": "user", "content": "SKU-100 재고 확인"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "check_inventory", "arguments": {"sku": "SKU-100", "limit": True}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "check_inventory", "content": "{}"},
        {"role": "assistant", "content": "재고 5개"},
    ])
    findings = check_trace_rules(tr, tools)
    assert any(f.code == "schema_violation" and "limit" in f.message for f in findings)


def test_invalid_enum_value_flagged(tools):
    tr = _make_trace([
        {"role": "user", "content": "ORD-1001 파손 반품"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "create_return", "arguments": {"order_id": "ORD-1001", "reason": "broken"}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "create_return", "content": "{}"},
        {"role": "assistant", "content": "반품 접수됨"},
    ])
    findings = check_trace_rules(tr, tools)
    assert any(f.code == "schema_violation" and "broken" in f.message for f in findings)


def test_ungrounded_argument_flagged(tools):
    tr = _make_trace([
        {"role": "user", "content": "주문 ORD-1001 확인해 주세요."},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "lookup_order", "arguments": {"order_id": "ORD-9999"}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "lookup_order", "content": "{}"},
        {"role": "assistant", "content": "없습니다."},
    ])
    findings = check_trace_rules(tr, tools)
    assert any(f.code == "ungrounded_arg" and "ORD-9999" in f.message for f in findings)


def test_argument_grounded_in_prior_tool_output_passes(tools):
    tr = _make_trace([
        {"role": "user", "content": "주문 ORD-1001 상품 재고 확인해 주세요."},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "lookup_order", "arguments": {"order_id": "ORD-1001"}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "lookup_order", "content": '{"order_id": "ORD-1001", "sku": "SKU-550"}'},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c2", "name": "check_inventory", "arguments": {"sku": "SKU-550", "warehouse": "seoul"}}]},
        {"role": "tool", "tool_call_id": "c2", "name": "check_inventory", "content": '{"stock": 7}'},
        {"role": "assistant", "content": "SKU-550 재고는 7개입니다."},
    ])
    errors = [f for f in check_trace_rules(tr, tools) if f.severity == "error"]
    assert errors == []


def test_normalized_grounding_avoids_false_rejection_unless_strict(tools):
    tr = _make_trace([
        {"role": "user", "content": "서울 창고 sku-209 재고 알려 주세요."},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "check_inventory", "arguments": {"sku": "SKU-209", "warehouse": "seoul"}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "check_inventory", "content": '{"stock": 10}'},
        {"role": "assistant", "content": "10개입니다."},
    ])
    relaxed = check_trace_rules(tr, tools, strict_grounding=False)
    assert [f for f in relaxed if f.severity == "error"] == []
    assert any(f.code == "normalized_arg_match" and f.severity == "info" for f in relaxed)

    strict = check_trace_rules(tr, tools, strict_grounding=True)
    assert any(f.code == "ungrounded_arg" and f.severity == "error" for f in strict)


def test_dropped_tool_call_with_orphan_tool_turn(tools):
    tr = _make_trace([
        {"role": "user", "content": "SKU-209 재고 확인"},
        {"role": "tool", "tool_call_id": "c1", "name": "check_inventory", "content": '{"stock": 12}'},
        {"role": "assistant", "content": "12개입니다."},
    ])
    codes = {f.code for f in check_trace_rules(tr, tools)}
    assert "dropped_tool_call" in codes


def test_dropped_tool_call_inferred_from_unseen_structured_id(tools):
    tr = _make_trace([
        {"role": "user", "content": "최근 주문 송장번호 알려 주세요."},
        {"role": "assistant", "content": "최근 주문의 송장번호는 TRK-90412입니다."},
    ])
    findings = check_trace_rules(tr, tools)
    assert any(f.code == "dropped_tool_call" and "TRK-90412" in f.message for f in findings)


def test_unresolved_tool_call_flagged_incomplete(tools):
    tr = _make_trace([
        {"role": "user", "content": "ORD-1001 조회"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "lookup_order", "arguments": {"order_id": "ORD-1001"}}]},
        {"role": "assistant", "content": "조회되었습니다."},
    ])
    codes = {f.code for f in check_trace_rules(tr, tools)}
    assert "incomplete_trace" in codes


def test_missing_final_answer_flagged(tools):
    tr = _make_trace([
        {"role": "user", "content": "ORD-1001 조회"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "lookup_order", "arguments": {"order_id": "ORD-1001"}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "lookup_order", "content": "{}"},
    ])
    codes = {f.code for f in check_trace_rules(tr, tools)}
    assert "incomplete_trace" in codes


def test_exact_and_near_test_leakage_detected(tools):
    held_out = ["주문 ORD-7701의 반품 접수를 파손 사유로 진행해 주세요."]
    exact_tr = _make_trace([
        {"role": "user", "content": "주문 ORD-7701의 반품 접수를 파손 사유로 진행해 주세요."},
        {"role": "assistant", "content": "안내드립니다."},
    ])
    assert any(f.code == "test_leakage" for f in check_trace_rules(exact_tr, tools, test_prompts=held_out))

    near_tr = _make_trace([
        {"role": "user", "content": "주문 ORD-7701의 반품 접수를 파손 사유로 진행해 주세요!"},
        {"role": "assistant", "content": "안내드립니다."},
    ])
    assert any(f.code == "test_leakage" for f in check_trace_rules(near_tr, tools, test_prompts=held_out))

    clean_tr = _make_trace([
        {"role": "user", "content": "부산 창고 재고를 알려 주세요."},
        {"role": "assistant", "content": "안내드립니다."},
    ])
    assert not any(f.code == "test_leakage" for f in check_trace_rules(clean_tr, tools, test_prompts=held_out))
