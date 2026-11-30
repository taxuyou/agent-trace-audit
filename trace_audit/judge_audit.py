"""Audit existing evaluator (LLM-as-a-Judge / regex grader) verdicts against raw evidence.

Distinguishes real agent failures from evaluator bugs such as grading citation IDs
instead of the final answer, or passing traces that contain structural rule defects.
"""

from __future__ import annotations

import re

from .rules import compact_text, normalize_text
from .schema import AuditResult, FactCheck, Finding, TraceRecord

_CITATION_ID_RE = re.compile(r"\[(?:REF|DOC|SRC|ID)-\d+\]", re.IGNORECASE)
_NUMBER_RE = re.compile(r"(?<!\w)(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(?!\w)")


def _strip_commas(text: str) -> str:
    return re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)


def _fact_matches(fact: str, text: str) -> tuple[bool, bool]:
    """Return (matched, exact_match) for one gold fact inside text."""
    if not fact.strip():
        return True, True
    if fact in text:
        return True, True

    # Normalized text match (handles case, punctuation, thousand commas)
    norm_fact = normalize_text(_strip_commas(fact))
    norm_text = normalize_text(_strip_commas(text))
    if norm_fact and norm_fact in norm_text:
        return True, False

    comp_fact = compact_text(_strip_commas(fact))
    comp_text = compact_text(_strip_commas(text))
    if len(comp_fact) >= 2 and comp_fact in comp_text:
        return True, False

    return False, False


def audit_trace(
    trace: TraceRecord,
    rule_findings: list[Finding],
) -> AuditResult:
    """Combine deterministic rule findings with raw-evidence audit of the judge verdict."""
    rule_errors = [f for f in rule_findings if f.severity == "error"]
    rule_passed = len(rule_errors) == 0

    final = trace.final_answer
    tool_corpus = "\n".join(m.content for m in trace.messages if m.role == "tool")

    fact_checks: list[FactCheck] = []
    for fact in trace.gold_facts:
        matched, exact = _fact_matches(fact, final)
        in_tool, _ = _fact_matches(fact, tool_corpus) if tool_corpus else (False, False)
        fact_checks.append(
            FactCheck(
                fact=fact,
                matched=matched,
                exact_match=exact,
                found_in_tool=in_tool,
            )
        )

    answer_matches_gold: bool | None = (
        all(fc.matched for fc in fact_checks) if fact_checks else None
    )
    missing_facts = [fc.fact for fc in fact_checks if not fc.matched]
    normalized_only_facts = [fc.fact for fc in fact_checks if fc.matched and not fc.exact_match]

    audit_findings: list[Finding] = []
    judge = trace.judge

    # Unjudged mode: purely structural/grounding/gold check
    if judge is None:
        if not rule_passed:
            verdict = "rule_fail"
            msg = f"규칙 검사 결함 {len(rule_errors)}건 발견"
        elif answer_matches_gold is False:
            verdict = "rule_fail"
            msg = f"최종 답변에 정답 핵심 팩트 누락: {', '.join(missing_facts)}"
            audit_findings.append(
                Finding(
                    code="missing_gold_fact",
                    severity="error",
                    stage="judge_audit",
                    message=f"final answer missing gold facts: `{', '.join(missing_facts)}`",
                    detail={"missing_facts": missing_facts},
                )
            )
        else:
            verdict = "rule_pass"
            msg = "규칙 검사 통과 (평가기 판정 없음)"
        return AuditResult(
            trace_id=trace.id,
            verdict=verdict,
            message=msg,
            rule_passed=rule_passed,
            rule_findings=tuple(rule_findings),
            judge_verdict=None,
            judge_target=None,
            audit_findings=tuple(audit_findings),
            fact_checks=tuple(fact_checks),
            answer_matches_gold=answer_matches_gold,
        )

    # Judged mode: audit judge verdict against rules + raw evidence
    if judge.verdict == "fail":
        if not rule_passed:
            verdict = "confirmed_fail"
            msg = f"원문·규칙 대조 결과 실제 실패 확인 (규칙 결함 {len(rule_errors)}건)"
        elif answer_matches_gold is False:
            verdict = "confirmed_fail"
            msg = f"최종 답변이 정답 핵심 팩트와 불일치 (누락: {', '.join(missing_facts)})"
            audit_findings.append(
                Finding(
                    code="missing_gold_fact",
                    severity="error",
                    stage="judge_audit",
                    message=f"final answer missing gold facts: `{', '.join(missing_facts)}`",
                    detail={"missing_facts": missing_facts},
                )
            )
        elif answer_matches_gold is True:
            # Final answer satisfies all gold facts & passed all deterministic rules,
            # yet the judge flagged FAIL -> evaluator_error!
            verdict = "evaluator_error"
            if judge.target == "citation_id" or (
                judge.graded_text and _CITATION_ID_RE.search(judge.graded_text)
            ):
                msg = "평가기 오판: 최종 답변은 정답과 일치하지만 인용 ID만 채점함"
                audit_findings.append(
                    Finding(
                        code="citation_id_only",
                        severity="error",
                        stage="judge_audit",
                        message=(
                            f"evaluator graded `{judge.target}` (`{judge.graded_text or 'citation tag'}`) "
                            f"instead of `final_answer`, despite all {len(fact_checks)} gold facts matching"
                        ),
                        detail={
                            "judge_target": judge.target,
                            "graded_text": judge.graded_text,
                        },
                    )
                )
            elif judge.target == "raw_format" or normalized_only_facts:
                msg = "평가기 오판: 값은 일치하지만 표기·서식 차이만으로 실패 판정"
                audit_findings.append(
                    Finding(
                        code="format_overstrict",
                        severity="error",
                        stage="judge_audit",
                        message=(
                            f"evaluator rejected valid normalized values "
                            f"(`{', '.join(normalized_only_facts or trace.gold_facts)}`)"
                        ),
                        detail={"normalized_facts": normalized_only_facts},
                    )
                )
            else:
                msg = "평가기 오판: 규칙과 원문 정답 팩트 모두 통과했으나 실패로 판정"
                audit_findings.append(
                    Finding(
                        code="false_negative_judge",
                        severity="error",
                        stage="judge_audit",
                        message="final answer matches all gold facts and passes all rules, but judge returned fail",
                        detail={"judge_reason": judge.reason},
                    )
                )
        else:
            # No gold_facts provided, rules passed, judge failed -> cannot refute judge
            verdict = "confirmed_fail"
            msg = "규칙은 통과했으나 정답 팩트 기준이 없어 기존 실패 판정 유지"
    else:  # judge.verdict == "pass"
        if not rule_passed:
            verdict = "missed_defect"
            codes = ", ".join(sorted({f.code for f in rule_errors}))
            msg = f"평가기 누락: pass 판정됐으나 규칙 결함({codes}) 발견"
            audit_findings.append(
                Finding(
                    code="rule_defect_missed",
                    severity="error",
                    stage="judge_audit",
                    message=f"judge returned pass, but deterministic rules caught: `{codes}`",
                    detail={"missed_codes": sorted({f.code for f in rule_errors})},
                )
            )
        elif answer_matches_gold is False:
            verdict = "missed_defect"
            msg = f"평가기 누락: pass 판정됐으나 정답 팩트 누락({', '.join(missing_facts)})"
            audit_findings.append(
                Finding(
                    code="missing_gold_fact",
                    severity="error",
                    stage="judge_audit",
                    message=(
                        f"judge returned pass, but final answer misses gold facts: "
                        f"`{', '.join(missing_facts)}`"
                    ),
                    detail={"missing_facts": missing_facts},
                )
            )
        else:
            verdict = "consistent_pass"
            msg = "규칙 검사 및 원문 대조 모두 통과 (기존 pass 판정과 일치)"

    return AuditResult(
        trace_id=trace.id,
        verdict=verdict,
        message=msg,
        rule_passed=rule_passed,
        rule_findings=tuple(rule_findings),
        judge_verdict=judge.verdict,
        judge_target=judge.target,
        audit_findings=tuple(audit_findings),
        fact_checks=tuple(fact_checks),
        answer_matches_gold=answer_matches_gold,
    )
