"""agent-trace-audit: deterministic rule checks and judge-verdict auditing for tool-calling traces."""

from .auditor import AuditSummary, evaluate_batch, evaluate_trace, load_test_prompts, load_tools, load_traces
from .judge_audit import audit_trace
from .rules import check_trace_rules
from .schema import AuditResult, FactCheck, Finding, JudgeRecord, Message, ParamSpec, ToolCall, ToolSpec, TraceRecord

__all__ = [
    "AuditResult",
    "AuditSummary",
    "FactCheck",
    "Finding",
    "JudgeRecord",
    "Message",
    "ParamSpec",
    "ToolCall",
    "ToolSpec",
    "TraceRecord",
    "audit_trace",
    "check_trace_rules",
    "evaluate_batch",
    "evaluate_trace",
    "load_test_prompts",
    "load_tools",
    "load_traces",
]
