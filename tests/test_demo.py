"""End-to-end tests against the synthetic demo dataset and CLI."""

from __future__ import annotations

from pathlib import Path

from trace_audit.auditor import evaluate_batch, load_test_prompts, load_tools, load_traces
from trace_audit.cli import main

ROOT = Path(__file__).resolve().parent.parent


def test_demo_dataset_expected_verdicts():
    tools = load_tools(ROOT / "demo/tools.json")
    traces = load_traces(ROOT / "demo/traces.jsonl")
    test_prompts = load_test_prompts(ROOT / "demo/test_prompts.jsonl")

    results, summary = evaluate_batch(traces, tools, test_prompts=test_prompts)
    by_id = {r.trace_id: r for r in results}

    assert summary.total == 12
    assert summary.consistent_pass_count == 3
    assert summary.evaluator_error_count == 3
    assert summary.confirmed_fail_count == 3
    assert summary.missed_defect_count == 3
    assert summary.judge_fail_total == 6
    assert summary.false_fail_rate == 0.5

    assert by_id["t01"].verdict == "consistent_pass"
    assert by_id["t02"].verdict == "consistent_pass"
    assert by_id["t03"].verdict == "consistent_pass"
    assert any(f.code == "normalized_arg_match" for f in by_id["t03"].rule_findings)

    assert by_id["t04"].verdict == "evaluator_error"
    assert any(f.code == "citation_id_only" for f in by_id["t04"].audit_findings)
    assert by_id["t05"].verdict == "evaluator_error"
    assert any(f.code == "citation_id_only" for f in by_id["t05"].audit_findings)
    assert by_id["t06"].verdict == "evaluator_error"
    assert any(f.code == "format_overstrict" for f in by_id["t06"].audit_findings)

    assert by_id["t07"].verdict == "confirmed_fail"
    assert by_id["t08"].verdict == "confirmed_fail"
    assert any(f.code == "ungrounded_arg" for f in by_id["t08"].rule_findings)

    assert by_id["t09"].verdict == "missed_defect"
    assert any(f.code == "dropped_tool_call" for f in by_id["t09"].rule_findings)
    assert by_id["t10"].verdict == "missed_defect"
    assert any(f.code == "schema_violation" for f in by_id["t10"].rule_findings)
    assert by_id["t11"].verdict == "missed_defect"
    assert any(f.code == "test_leakage" for f in by_id["t11"].rule_findings)

    assert by_id["t12"].verdict == "confirmed_fail"
    assert any(f.code == "unknown_tool" for f in by_id["t12"].rule_findings)


def test_cli_generates_markdown_report(tmp_path: Path, capsys):
    out_md = tmp_path / "report.md"
    code = main([
        "--traces", str(ROOT / "demo/traces.jsonl"),
        "--tools", str(ROOT / "demo/tools.json"),
        "--test-prompts", str(ROOT / "demo/test_prompts.jsonl"),
        "--out", str(out_md),
    ])
    assert code == 0
    stdout = capsys.readouterr().out
    assert "Audited 12 traces" in stdout
    assert "evaluator_error" in stdout
    assert out_md.exists()
    md = out_md.read_text(encoding="utf-8")
    assert "# Agent Trace Audit Report" in md
    assert "`citation_id_only`" in md
    assert "`dropped_tool_call`" in md
