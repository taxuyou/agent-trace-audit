"""Batch loading, auditing, and summary aggregation."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .judge_audit import audit_trace
from .rules import check_trace_rules
from .schema import AuditResult, ToolSpec, TraceRecord


@dataclass(frozen=True)
class AuditSummary:
    """Dataset-level counts across audited traces."""

    total: int
    verdict_counts: dict[str, int]
    rule_code_counts: dict[str, int]
    audit_code_counts: dict[str, int]
    judge_fail_total: int
    evaluator_error_count: int
    confirmed_fail_count: int
    missed_defect_count: int
    consistent_pass_count: int

    @property
    def false_fail_rate(self) -> float:
        return (self.evaluator_error_count / self.judge_fail_total) if self.judge_fail_total else 0.0


def load_tools(path: str | Path) -> dict[str, ToolSpec]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    items = raw if isinstance(raw, list) else raw.get("tools", [])
    specs = [ToolSpec.from_dict(item) for item in items]
    return {s.name: s for s in specs}


def load_test_prompts(path: str | Path | None) -> list[str]:
    if path is None:
        return []
    p = Path(path)
    if not p.exists():
        return []
    prompts: list[str] = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("{"):
            obj = json.loads(line)
            text = str(obj.get("prompt") or obj.get("question") or "").strip()
            if text:
                prompts.append(text)
        else:
            prompts.append(line)
    return prompts


def load_traces(path: str | Path) -> list[TraceRecord]:
    traces: list[TraceRecord] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        traces.append(TraceRecord.from_dict(json.loads(line)))
    return traces


def evaluate_trace(
    trace: TraceRecord,
    tools: dict[str, ToolSpec],
    *,
    test_prompts: list[str] | None = None,
    leakage_threshold: float = 0.80,
    strict_grounding: bool = False,
) -> AuditResult:
    rule_findings = check_trace_rules(
        trace,
        tools,
        test_prompts=test_prompts,
        leakage_threshold=leakage_threshold,
        strict_grounding=strict_grounding,
    )
    return audit_trace(trace, rule_findings)


def evaluate_batch(
    traces: list[TraceRecord],
    tools: dict[str, ToolSpec],
    *,
    test_prompts: list[str] | None = None,
    leakage_threshold: float = 0.80,
    strict_grounding: bool = False,
) -> tuple[list[AuditResult], AuditSummary]:
    results = [
        evaluate_trace(
            t,
            tools,
            test_prompts=test_prompts,
            leakage_threshold=leakage_threshold,
            strict_grounding=strict_grounding,
        )
        for t in traces
    ]
    verdict_counts = Counter(r.verdict for r in results)
    rule_codes = Counter(
        f.code for r in results for f in r.rule_findings if f.severity == "error"
    )
    audit_codes = Counter(
        f.code for r in results for f in r.audit_findings if f.severity == "error"
    )
    judge_fail_total = sum(1 for r in results if r.judge_verdict == "fail")
    summary = AuditSummary(
        total=len(results),
        verdict_counts=dict(verdict_counts),
        rule_code_counts=dict(rule_codes),
        audit_code_counts=dict(audit_codes),
        judge_fail_total=judge_fail_total,
        evaluator_error_count=verdict_counts.get("evaluator_error", 0),
        confirmed_fail_count=verdict_counts.get("confirmed_fail", 0),
        missed_defect_count=verdict_counts.get("missed_defect", 0),
        consistent_pass_count=verdict_counts.get("consistent_pass", 0),
    )
    return results, summary
