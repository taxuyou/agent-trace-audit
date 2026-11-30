"""Console summary and Markdown report generation."""

from __future__ import annotations

from .auditor import AuditSummary
from .schema import AuditResult, TraceRecord

VERDICT_ORDER = (
    "consistent_pass",
    "confirmed_fail",
    "evaluator_error",
    "missed_defect",
    "rule_pass",
    "rule_fail",
)

RULE_CODE_ORDER = (
    "dropped_tool_call",
    "ungrounded_arg",
    "schema_violation",
    "unknown_tool",
    "test_leakage",
    "incomplete_trace",
)

AUDIT_CODE_ORDER = (
    "citation_id_only",
    "format_overstrict",
    "false_negative_judge",
    "rule_defect_missed",
    "missing_gold_fact",
)


def format_console(results: list[AuditResult], summary: AuditSummary) -> str:
    lines = [f"Audited {summary.total} traces", ""]
    if summary.judge_fail_total:
        pct = summary.false_fail_rate * 100
        lines.append(
            f"  Judge fail audited      {summary.judge_fail_total}/{summary.total}"
        )
        lines.append(
            f"  Confirmed real fail     {summary.confirmed_fail_count}/{summary.judge_fail_total}"
        )
        lines.append(
            f"  Evaluator error (false) {summary.evaluator_error_count}/{summary.judge_fail_total}   ({pct:.1f}%)"
        )
        lines.append(
            f"  Missed defect (on pass) {summary.missed_defect_count}"
        )
        lines.append("")

    lines.append("Verdicts")
    for v in VERDICT_ORDER:
        count = summary.verdict_counts.get(v, 0)
        if count or v in ("consistent_pass", "confirmed_fail", "evaluator_error", "missed_defect"):
            lines.append(f"  {v:<18s} {count}")

    lines.append("")
    lines.append("Rule defect codes")
    for code in RULE_CODE_ORDER:
        lines.append(f"  {code:<18s} {summary.rule_code_counts.get(code, 0)}")

    lines.append("")
    lines.append("Evaluator audit codes")
    for code in AUDIT_CODE_ORDER:
        lines.append(f"  {code:<20s} {summary.audit_code_counts.get(code, 0)}")

    lines.append("")
    lines.append("Per trace")
    for r in results:
        codes = [f.code for f in r.all_findings if f.severity == "error"]
        tail = f"  {', '.join(codes)}" if codes else ""
        lines.append(f"  {r.trace_id:<5s} {r.verdict:<16s}{tail}")

    return "\n".join(lines)


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def format_markdown(
    traces: list[TraceRecord],
    results: list[AuditResult],
    summary: AuditSummary,
) -> str:
    by_id = {t.id: t for t in traces}
    lines = [
        "# Agent Trace Audit Report",
        "",
        f"- Total traces: **{summary.total}**",
        f"- Consistent pass: **{summary.consistent_pass_count}**",
        f"- Confirmed fail: **{summary.confirmed_fail_count}**",
        f"- Evaluator error (false fail): **{summary.evaluator_error_count}** / {summary.judge_fail_total} judge fails ({summary.false_fail_rate * 100:.1f}%)",
        f"- Missed defect (rule/fact defect on judge pass): **{summary.missed_defect_count}**",
        "",
        "## Per-Trace Summary",
        "",
        "| ID | Prompt | Judge | Audit Verdict | Defect Codes | Reason |",
        "|---|---|---|---|---|---|",
    ]

    for r in results:
        tr = by_id.get(r.trace_id)
        prompt = tr.user_prompts[0] if tr and tr.user_prompts else ""
        if len(prompt) > 48:
            prompt = prompt[:47] + "…"
        judge_col = f"`{r.judge_verdict}` ({r.judge_target})" if r.judge_verdict else "-"
        err_codes = [f.code for f in r.all_findings if f.severity == "error"]
        code_col = ", ".join(f"`{c}`" for c in err_codes)
        lines.append(
            f"| {r.trace_id} | {_md_escape(prompt)} | {judge_col} | `{r.verdict}` | {code_col} | {_md_escape(r.message)} |"
        )

    flagged = [r for r in results if any(f.severity == "error" for f in r.all_findings)]
    if flagged:
        lines.extend(["", "## Detailed Findings", ""])
        for r in flagged:
            lines.append(f"### {r.trace_id} — `{r.verdict}`")
            lines.append("")
            for f in r.all_findings:
                prefix = f"[turn {f.turn_index}] " if f.turn_index is not None else ""
                lines.append(f"- `{f.code}` ({f.stage}, {f.severity}): {prefix}{f.message}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"
