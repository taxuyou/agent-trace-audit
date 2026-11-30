# Agent Trace Audit Report

- Total traces: **12**
- Consistent pass: **3**
- Confirmed fail: **3**
- Evaluator error (false fail): **3** / 6 judge fails (50.0%)
- Missed defect (rule/fact defect on judge pass): **3**

## Per-Trace Summary

| ID | Prompt | Judge | Audit Verdict | Defect Codes | Reason |
|---|---|---|---|---|---|
| t01 | 주문 ORD-1024 상태를 조회해 주세요. | `pass` (final_answer) | `consistent_pass` |  | 규칙 검사 및 원문 대조 모두 통과 (기존 pass 판정과 일치) |
| t02 | 주문 ORD-2055가 출고됐는지 확인해 주세요. | `pass` (final_answer) | `consistent_pass` |  | 규칙 검사 및 원문 대조 모두 통과 (기존 pass 판정과 일치) |
| t03 | 서울 창고에 sku-209 재고가 몇 개 있나요? | `pass` (final_answer) | `consistent_pass` |  | 규칙 검사 및 원문 대조 모두 통과 (기존 pass 판정과 일치) |
| t04 | 주문 ORD-4021의 배송 상태를 알려 주세요. | `fail` (citation_id) | `evaluator_error` | `citation_id_only` | 평가기 오판: 최종 답변은 정답과 일치하지만 인용 ID만 채점함 |
| t05 | 부산 창고의 SKU-312 재고 수량을 확인해 주세요. | `fail` (citation_id) | `evaluator_error` | `citation_id_only` | 평가기 오판: 최종 답변은 정답과 일치하지만 인용 ID만 채점함 |
| t06 | 주문 ORD-5510 결제 금액이 얼마인가요? | `fail` (raw_format) | `evaluator_error` | `format_overstrict` | 평가기 오판: 값은 일치하지만 표기·서식 차이만으로 실패 판정 |
| t07 | 서울 창고 SKU-415 재고가 몇 개 남았나요? | `fail` (final_answer) | `confirmed_fail` | `missing_gold_fact` | 최종 답변이 정답 핵심 팩트와 불일치 (누락: 8개) |
| t08 | 주문 ORD-3011 내역을 확인해 주세요. | `fail` (final_answer) | `confirmed_fail` | `ungrounded_arg` | 원문·규칙 대조 결과 실제 실패 확인 (규칙 결함 1건) |
| t09 | SKU-209 재고가 서울 창고에 몇 개 있는지 확인해 주세요. | `pass` (final_answer) | `missed_defect` | `dropped_tool_call`, `rule_defect_missed` | 평가기 누락: pass 판정됐으나 규칙 결함(dropped_tool_call) 발견 |
| t10 | 주문 ORD-4088 상품이 파손되어 반품 접수해 주세요. | `pass` (final_answer) | `missed_defect` | `schema_violation`, `rule_defect_missed` | 평가기 누락: pass 판정됐으나 규칙 결함(schema_violation) 발견 |
| t11 | 주문 ORD-7701의 반품 접수를 파손 사유로 진행해 주세요. | `pass` (final_answer) | `missed_defect` | `test_leakage`, `rule_defect_missed` | 평가기 누락: pass 판정됐으나 규칙 결함(test_leakage) 발견 |
| t12 | 주문 ORD-5100 배송을 취소해 주세요. | `fail` (final_answer) | `confirmed_fail` | `unknown_tool` | 원문·규칙 대조 결과 실제 실패 확인 (규칙 결함 1건) |

## Detailed Findings

### t04 — `evaluator_error`

- `citation_id_only` (judge_audit, error): evaluator graded `citation_id` (`[REF-09]`) instead of `final_answer`, despite all 3 gold facts matching

### t05 — `evaluator_error`

- `citation_id_only` (judge_audit, error): evaluator graded `citation_id` (`[DOC-14]`) instead of `final_answer`, despite all 2 gold facts matching

### t06 — `evaluator_error`

- `format_overstrict` (judge_audit, error): evaluator rejected valid normalized values (`42000`)

### t07 — `confirmed_fail`

- `missing_gold_fact` (judge_audit, error): final answer missing gold facts: `8개`

### t08 — `confirmed_fail`

- `ungrounded_arg` (rule, error): [turn 1] tool `lookup_order` argument `order_id=ORD-9999` is not grounded in user prompt or prior tool output

### t09 — `missed_defect`

- `dropped_tool_call` (rule, error): [turn 1] tool output for `check_inventory` appeared with no preceding `assistant.tool_calls` (tool call dropped during export/conversion)
- `rule_defect_missed` (judge_audit, error): judge returned pass, but deterministic rules caught: `dropped_tool_call`

### t10 — `missed_defect`

- `schema_violation` (rule, error): [turn 1] tool `create_return` argument `reason` value `broken` not in allowed values ['damaged', 'wrong_item', 'change_of_mind']
- `rule_defect_missed` (judge_audit, error): judge returned pass, but deterministic rules caught: `schema_violation`

### t11 — `missed_defect`

- `test_leakage` (rule, error): [turn 0] user prompt exactly matches held-out test prompt: `주문 ORD-7701의 반품 접수를 파손 사유로 진행해 주세요.`
- `rule_defect_missed` (judge_audit, error): judge returned pass, but deterministic rules caught: `test_leakage`

### t12 — `confirmed_fail`

- `unknown_tool` (rule, error): [turn 1] unknown tool `cancel_shipment` is not registered in tool schema
