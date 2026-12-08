# agent-trace-audit

Tool-calling AI Agent의 실행 궤적(trace)을 스키마·근거·누출 규칙으로 검사하고, 기존 평가기(LLM-as-a-Judge 등)의 판정을 원문과 대조해 평가기 오판과 누락 결함을 가려내는 도구입니다.

English: deterministic audit for tool-calling agent traces and judge verdicts — separates schema/grounding/leakage checks from LLM judge noise and flags evaluator defects such as citation-ID-only grading or dropped tool calls.

```text
$ python -m trace_audit --traces demo/traces.jsonl --tools demo/tools.json --test-prompts demo/test_prompts.jsonl
Audited 12 traces

  Judge fail audited      6/12
  Confirmed real fail     3/6
  Evaluator error (false) 3/6   (50.0%)
  Missed defect (on pass) 3

Verdicts
  consistent_pass    3
  confirmed_fail     3
  evaluator_error    3
  missed_defect      3
...
  t04   evaluator_error   citation_id_only
  t09   missed_defect     dropped_tool_call, rule_defect_missed
```

## 예: 답변은 맞는데 `fail`, 도구가 빠졌는데 `pass`

Agent 평가와 SFT 데이터 구축에서 자주 마주치는 두 가지 오차입니다.

1. **평가기 오판 (`t04`, `evaluator_error`)**: 모델이 `get_shipment_status(order_id="ORD-4021")`를 호출해 `"주문 ORD-4021은 2026-10-14에 배송 완료되었습니다."`라고 정확히 답했지만, 평가기가 최종 답변 대신 인용 ID(`[REF-09]`) 존재 여부만 채점해 `fail`을 냈습니다.
2. **평가기 누락 (`t09`, `missed_defect`)**: 최종 답변만 보면 `"서울 창고의 SKU-209 재고는 12개입니다."`로 정확해 `pass` 판정을 받았지만, 변환·직렬화 과정에서 `assistant.tool_calls`가 통째로 빠진 깨진 궤적입니다.

| ID | Judge | Audit Verdict | Defect Codes | Reason |
|---|---|---|---|---|
| t04 | `fail` (citation_id) | `evaluator_error` | `citation_id_only` | 최종 답변은 정답과 일치하지만 인용 ID만 채점함 |
| t09 | `pass` (final_answer) | `missed_defect` | `dropped_tool_call`, `rule_defect_missed` | `tool` 응답 앞에 `assistant.tool_calls` 누락 |

## 빠른 시작

외부 런타임 의존성 없이 Python 3.10+ 표준 라이브러리만으로 동작합니다.

```bash
pip install -e .
python -m trace_audit \
  --traces demo/traces.jsonl \
  --tools demo/tools.json \
  --test-prompts demo/test_prompts.jsonl \
  --out report.md
```

전체 리포트 예시: [demo/sample_report.md](demo/sample_report.md)

데모 12건은 정상 3건, 평가기 오판 3건, 실제 실패 3건, 평가기 누락 결함 3건을 의도적으로 섞어 만든 가상 주문·재고 데이터입니다. 실제 서비스나 벤치마크 수치가 아닙니다.

## 웹 화면으로 보기

```bash
python -m trace_audit.web \
  --tools demo/tools.json \
  --traces demo/traces.jsonl \
  --test-prompts demo/test_prompts.jsonl   # http://127.0.0.1:8000
```

데모 궤적을 고르거나 `judge_target`·`messages JSON`을 직접 고친 뒤 `원문 기준으로 감사`를 누르면, 같은 감사기가 낸 판정·결함 코드와 실행 궤적 원문·정답 팩트 대조 결과가 나란히 표시됩니다.

## 규칙 검사와 평가기 감사를 나누는 이유

LLM-as-a-Judge에게 형식·근거·누출까지 한꺼번에 맡기면 두 가지 문제가 생깁니다.

- **구조 결함을 놓칩니다**: 최종 답변 문장이 자연스러우면 `tool_calls` 누락(`dropped_tool_call`), 스키마 enum 위반(`schema_violation`), 테스트 셋 중복(`test_leakage`)을 그대로 `pass` 처리합니다.
- **표기 차이·평가 대상 오류로 오판합니다**: 인용 ID 누락(`citation_id_only`)이나 `42,000원` vs `42000` 같은 표기 차이(`format_overstrict`), `sku-209` vs `SKU-209` 같은 대소문자 차이만으로 유효한 실행을 `fail` 처리합니다.

이 도구는 결정적으로 확인할 수 있는 구조·근거·누출 검사를 코드로 먼저 실행하고, 그 결과와 정답 팩트를 기존 평가기 판정과 대조해 4가지 상태로 분류합니다.

## 판정 분류

| Audit Verdict | 의미 |
|---|---|
| `consistent_pass` | 규칙 검사·정답 팩트 모두 통과, 기존 `pass` 판정과 일치 |
| `confirmed_fail` | 기존 `fail` 판정이 원문·규칙 대조에서도 실제 실패로 확인됨 |
| `evaluator_error` | 규칙과 정답 팩트를 모두 만족하지만 평가기가 `fail`로 오판함 |
| `missed_defect` | 평가기가 `pass`로 통과시켰지만 규칙 결함 또는 정답 팩트 누락이 존재함 |
| `rule_pass` / `rule_fail` | 평가기 판정이 없는 궤적에 대한 순수 규칙·팩트 검사 결과 |

## 결함 코드

| 단계 | 코드 | 검사 내용 |
|---|---|---|
| `rule` | `dropped_tool_call` | `tool` 응답 앞에 `assistant.tool_calls` 없음, `tool_call_id` 불일치, 도구 호출 없이 미등장 구조화 ID 인용 |
| `rule` | `ungrounded_arg` | 근거가 필요한 도구 인자가 사용자 발화나 이전 도구 응답에 없음 (기본: 대소문자·구분자 정규화 허용, `--strict-grounding`으로 엄격 비교 가능) |
| `rule` | `schema_violation` | 필수 인자 누락, 미정의 인자 전달, 타입 불일치, 허용 enum 위반 |
| `rule` | `unknown_tool` | tool registry에 등록되지 않은 도구 호출 |
| `rule` | `test_leakage` | 사용자 질의가 held-out test 프롬프트와 완전 일치하거나 유사도 임계값(기본 0.80) 이상 중복 |
| `rule` | `incomplete_trace` | 도구 호출 뒤 `tool` 응답 누락 또는 최종 assistant 답변 누락 |
| `judge_audit` | `citation_id_only` | 최종 답변은 정답 팩트와 일치하지만 평가기가 인용 ID만 채점해 `fail` 판정 |
| `judge_audit` | `format_overstrict` | 정규화 시 값은 일치하지만 천 단위 쉼표·표기 차이만으로 `fail` 판정 |
| `judge_audit` | `rule_defect_missed` | 평가기가 `pass` 판정한 궤적에서 결정적 규칙 결함 발견 |
| `judge_audit` | `missing_gold_fact` | 최종 답변에 정답 핵심 팩트 누락 |

## 한계

- **의미 추론은 하지 않습니다.** `gold_facts` 문자열·정규화 대조 기반이므로, 동의어·문맥적 모순·부정문 반전("배송 완료" vs "배송 완료되지 않음") 같은 의미 판정은 별도 LLM 평가나 사람 검토가 필요합니다.
- **인자 근거 검사는 문자열·정규화 포함 여부 기준입니다.** `"내일"`을 `"2026-10-15"`로 변환하는 날짜 계산처럼 파생 값이 정상인 파라미터는 도구 스키마에서 `"grounded": false`로 지정해야 오거부를 피할 수 있습니다.
- **누출 검사는 토큰·문자 3-gram Jaccard 기준입니다.** 어휘를 완전히 바꾼 의역(paraphrase)은 잡지 못합니다.

## 구조

```text
trace_audit/
  schema.py       도구 스키마, 궤적, 결함, 감사 결과 데이터 모델
  rules.py        결정적 규칙 검사 (스키마, 도구 호출 누락, 인자 근거, 테스트 누출)
  judge_audit.py  기존 평가기 판정 원문 대조 감사 (evaluator_error / missed_defect)
  auditor.py      JSONL 로드, 배치 감사, 집계
  report.py       콘솔 요약, Markdown 리포트
  cli.py          python -m trace_audit
  web.py          python -m trace_audit.web (http.server + static/index.html 한 장)
demo/
  tools.json          가상 주문·배송·재고·반품 도구 4종
  test_prompts.jsonl  누출 검사용 held-out 질의 3건
  traces.jsonl        정상·평가기 오판·실제 실패·평가기 누락 12건
  sample_report.md    데모 전체 리포트 예시
scripts/demo/         로컬 웹 화면 녹화 스크립트 (Playwright + Pillow)
tests/                규칙 검사, 평가기 감사, 데모 E2E, 웹 API 테스트
```

## 테스트

```bash
pip install -e ".[test]"
python -m pytest -q
```

## 라이선스

[MIT](LICENSE) © 2026 Taeksu Kim
