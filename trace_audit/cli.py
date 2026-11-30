"""Command-line entry point for agent-trace-audit."""

from __future__ import annotations

import argparse
from pathlib import Path

from .auditor import evaluate_batch, load_test_prompts, load_tools, load_traces
from .report import format_console, format_markdown


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="trace_audit",
        description="Audit tool-calling AI agent traces and evaluator verdicts.",
    )
    p.add_argument("--traces", required=True, help="Path to traces JSONL file")
    p.add_argument("--tools", required=True, help="Path to tool registry JSON file")
    p.add_argument("--test-prompts", default=None, help="Optional held-out test prompts JSONL/txt")
    p.add_argument("--leakage-threshold", type=float, default=0.80, help="Similarity cutoff for test leakage")
    p.add_argument("--strict-grounding", action="store_true", help="Require exact case/separator match for grounding")
    p.add_argument("--out", default=None, help="Optional Markdown report output path")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    tools = load_tools(args.tools)
    traces = load_traces(args.traces)
    test_prompts = load_test_prompts(args.test_prompts)
    results, summary = evaluate_batch(
        traces,
        tools,
        test_prompts=test_prompts,
        leakage_threshold=args.leakage_threshold,
        strict_grounding=args.strict_grounding,
    )
    print(format_console(results, summary))
    if args.out:
        out_path = Path(args.out)
        out_path.write_text(format_markdown(traces, results, summary), encoding="utf-8")
        print(f"\nMarkdown report written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
