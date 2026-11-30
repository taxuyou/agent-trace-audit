"""Data models for tool specifications, agent execution traces, and audit results."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ParamSpec:
    """Expected type and constraints for a single tool parameter."""

    type: str  # "string", "integer", "number", "boolean", "array", "object"
    required: bool = False
    enum: tuple[Any, ...] = ()
    grounded: bool = True  # whether value must appear in prior user/tool context


@dataclass(frozen=True)
class ToolSpec:
    """Tool schema registered in the agent's execution environment."""

    name: str
    description: str = ""
    parameters: dict[str, ParamSpec] = field(default_factory=dict)
    allow_extra: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ToolSpec:
        raw_params = data.get("parameters", {})
        params: dict[str, ParamSpec] = {}
        for pname, pspec in raw_params.items():
            params[pname] = ParamSpec(
                type=str(pspec.get("type", "string")),
                required=bool(pspec.get("required", False)),
                enum=tuple(pspec.get("enum", ())),
                grounded=bool(pspec.get("grounded", True)),
            )
        return cls(
            name=str(data["name"]),
            description=str(data.get("description", "")),
            parameters=params,
            allow_extra=bool(data.get("allow_extra", False)),
        )


@dataclass(frozen=True)
class ToolCall:
    """A single tool invocation emitted by the assistant."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Message:
    """One turn in an agent conversation trace."""

    role: str  # "user", "assistant", "tool", "system"
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None
    name: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Message:
        raw_calls = data.get("tool_calls") or []
        calls = tuple(
            ToolCall(
                id=str(c.get("id", "")),
                name=str(c.get("name", "")),
                arguments=dict(c.get("arguments") or {}),
            )
            for c in raw_calls
            if isinstance(c, dict)
        )
        return cls(
            role=str(data.get("role", "")),
            content=str(data.get("content") or ""),
            tool_calls=calls,
            tool_call_id=(
                str(data["tool_call_id"]) if data.get("tool_call_id") is not None else None
            ),
            name=str(data["name"]) if data.get("name") is not None else None,
        )


@dataclass(frozen=True)
class JudgeRecord:
    """Existing evaluator judgment attached to a trace for audit."""

    verdict: str  # "pass" or "fail"
    target: str = "final_answer"  # e.g. "final_answer", "citation_id", "raw_format"
    graded_text: str = ""
    reason: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> JudgeRecord | None:
        if not data:
            return None
        verdict = str(data.get("verdict", "")).strip().lower()
        if verdict not in {"pass", "fail"}:
            return None
        return cls(
            verdict=verdict,
            target=str(data.get("target", "final_answer")),
            graded_text=str(data.get("graded_text", "")),
            reason=str(data.get("reason", "")),
        )


@dataclass(frozen=True)
class TraceRecord:
    """One agent execution trace with optional gold facts and judge output."""

    id: str
    messages: tuple[Message, ...]
    gold_facts: tuple[str, ...] = ()
    gold_answer: str = ""
    judge: JudgeRecord | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TraceRecord:
        msgs = tuple(Message.from_dict(m) for m in (data.get("messages") or []))
        facts = tuple(str(f) for f in (data.get("gold_facts") or ()))
        return cls(
            id=str(data.get("id", "unknown")),
            messages=msgs,
            gold_facts=facts,
            gold_answer=str(data.get("gold_answer", "")),
            judge=JudgeRecord.from_dict(data.get("judge")),
            metadata=dict(data.get("metadata") or {}),
        )

    @property
    def user_prompts(self) -> list[str]:
        return [m.content for m in self.messages if m.role == "user" and m.content.strip()]

    @property
    def final_answer(self) -> str:
        for m in reversed(self.messages):
            if m.role == "assistant" and not m.tool_calls and m.content.strip():
                return m.content.strip()
        return ""


@dataclass(frozen=True)
class Finding:
    """A single deterministic rule or evaluator-audit finding."""

    code: str
    severity: str  # "error" or "info"
    stage: str  # "rule" or "judge_audit"
    message: str
    turn_index: int | None = None
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "code": self.code,
            "severity": self.severity,
            "stage": self.stage,
            "message": self.message,
        }
        if self.turn_index is not None:
            out["turn_index"] = self.turn_index
        if self.detail:
            out["detail"] = self.detail
        return out


@dataclass(frozen=True)
class FactCheck:
    """Result of matching one gold fact against the final answer."""

    fact: str
    matched: bool
    exact_match: bool
    found_in_tool: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "fact": self.fact,
            "matched": self.matched,
            "exact_match": self.exact_match,
            "found_in_tool": self.found_in_tool,
        }


@dataclass(frozen=True)
class AuditResult:
    """Complete audit result for a single trace."""

    trace_id: str
    verdict: str  # consistent_pass | confirmed_fail | evaluator_error | missed_defect | rule_pass | rule_fail
    message: str
    rule_passed: bool
    rule_findings: tuple[Finding, ...]
    judge_verdict: str | None
    judge_target: str | None
    audit_findings: tuple[Finding, ...]
    fact_checks: tuple[FactCheck, ...]
    answer_matches_gold: bool | None

    @property
    def all_findings(self) -> tuple[Finding, ...]:
        return self.rule_findings + self.audit_findings

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "verdict": self.verdict,
            "message": self.message,
            "rule_passed": self.rule_passed,
            "rule_findings": [f.to_dict() for f in self.rule_findings],
            "judge_verdict": self.judge_verdict,
            "judge_target": self.judge_target,
            "audit_findings": [f.to_dict() for f in self.audit_findings],
            "fact_checks": [fc.to_dict() for fc in self.fact_checks],
            "answer_matches_gold": self.answer_matches_gold,
        }
