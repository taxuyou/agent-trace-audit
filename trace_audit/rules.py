"""Deterministic rule checks for tool-calling agent execution traces.

Separates structural checks (tool schema, dropped tool calls, argument grounding,
test-split leakage) from semantic LLM-as-a-Judge scoring so formatting or
serialization defects are caught deterministically.
"""

from __future__ import annotations

import re
from typing import Any

from .schema import Finding, ParamSpec, ToolSpec, TraceRecord

# Structured identifiers that strongly indicate external tool lookup data
# (e.g. ORD-4021, SKU-209, TRK-88210, RET-105).
_STRUCTURED_ID_RE = re.compile(r"(?<![A-Z0-9])[A-Z]{2,5}-\d{3,8}(?![A-Z0-9])")
_NON_WORD_RE = re.compile(r"[^\w가-힣]+")
_COMPACT_RE = re.compile(r"[\s\-_.,:/]+")


def normalize_text(text: str) -> str:
    """Lowercase and collapse punctuation/whitespace for robust matching."""
    return _NON_WORD_RE.sub(" ", text.lower()).strip()


def compact_text(text: str) -> str:
    """Lowercase and strip separators so `ORD-4021` matches `ord 4021` or `ord4021`."""
    return _COMPACT_RE.sub("", text.lower())


def _type_matches(value: Any, expected: str) -> bool:
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    return True


def _is_grounded(value: Any, prior_context: str, *, strict_case: bool = False) -> tuple[bool, bool]:
    """Check whether an argument value is grounded in prior user/tool text.

    Returns (grounded, exact_string_match).
    """
    if isinstance(value, bool) or value is None:
        return True, True
    if isinstance(value, (list, dict)):
        if not value:
            return True, True
        items = value if isinstance(value, list) else list(value.values())
        checks = [_is_grounded(v, prior_context, strict_case=strict_case) for v in items]
        return all(g for g, _ in checks), all(e for _, e in checks)

    raw = str(value).strip()
    if not raw:
        return True, True

    exact = raw in prior_context
    if exact:
        return True, True
    if strict_case:
        return False, False

    if raw.lower() in prior_context.lower():
        return True, False

    c_val = compact_text(raw)
    if len(c_val) >= 3 and c_val in compact_text(prior_context):
        return True, False

    return False, False


def _token_jaccard(a: str, b: str) -> float:
    ta = set(normalize_text(a).split())
    tb = set(normalize_text(b).split())
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _char_trigrams(text: str) -> set[str]:
    cleaned = _COMPACT_RE.sub("", text.lower())
    if len(cleaned) < 3:
        return {cleaned} if cleaned else set()
    return {cleaned[i : i + 3] for i in range(len(cleaned) - 2)}


def _trigram_jaccard(a: str, b: str) -> float:
    ga = _char_trigrams(a)
    gb = _char_trigrams(b)
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga | gb)


def check_trace_rules(
    trace: TraceRecord,
    tools: dict[str, ToolSpec],
    *,
    test_prompts: list[str] | None = None,
    leakage_threshold: float = 0.80,
    strict_grounding: bool = False,
) -> list[Finding]:
    """Run all deterministic structural and grounding rules on a trace."""
    findings: list[Finding] = []
    if not trace.messages:
        return [
            Finding(
                code="incomplete_trace",
                severity="error",
                stage="rule",
                message="trace has no messages",
            )
        ]

    # 1. Test-split leakage check on user turns
    if test_prompts:
        for idx, msg in enumerate(trace.messages):
            if msg.role != "user" or not msg.content.strip():
                continue
            norm_u = normalize_text(msg.content)
            for tp in test_prompts:
                norm_t = normalize_text(tp)
                if not norm_t:
                    continue
                if norm_u == norm_t:
                    findings.append(
                        Finding(
                            code="test_leakage",
                            severity="error",
                            stage="rule",
                            turn_index=idx,
                            message=f"user prompt exactly matches held-out test prompt: `{tp}`",
                            detail={"similarity": 1.0, "matched_prompt": tp},
                        )
                    )
                    break
                sim = max(_token_jaccard(msg.content, tp), _trigram_jaccard(msg.content, tp))
                if sim >= leakage_threshold:
                    findings.append(
                        Finding(
                            code="test_leakage",
                            severity="error",
                            stage="rule",
                            turn_index=idx,
                            message=(
                                f"user prompt overlaps held-out test prompt "
                                f"(similarity {sim:.2f}): `{tp}`"
                            ),
                            detail={"similarity": round(sim, 3), "matched_prompt": tp},
                        )
                    )
                    break

    # 2. Walk turns: validate tool calls, tool responses, dropped calls, grounding
    prior_context_parts: list[str] = []
    pending_call_ids: dict[str, tuple[int, str]] = {}
    seen_call_ids: set[str] = set()
    total_tool_calls = 0
    total_tool_results = 0

    for idx, msg in enumerate(trace.messages):
        if msg.role == "user":
            prior_context_parts.append(msg.content)
            continue

        if msg.role == "assistant":
            if msg.tool_calls:
                prior_context = "\n".join(prior_context_parts)
                for call in msg.tool_calls:
                    total_tool_calls += 1
                    if not call.id:
                        findings.append(
                            Finding(
                                code="schema_violation",
                                severity="error",
                                stage="rule",
                                turn_index=idx,
                                message=f"tool call `{call.name}` is missing a `tool_call.id`",
                            )
                        )
                    else:
                        pending_call_ids[call.id] = (idx, call.name)
                        seen_call_ids.add(call.id)

                    spec = tools.get(call.name)
                    if spec is None:
                        findings.append(
                            Finding(
                                code="unknown_tool",
                                severity="error",
                                stage="rule",
                                turn_index=idx,
                                message=f"unknown tool `{call.name}` is not registered in tool schema",
                                detail={"tool": call.name},
                            )
                        )
                        continue

                    _validate_call_arguments(
                        call.name,
                        call.arguments,
                        spec,
                        prior_context,
                        idx,
                        findings,
                        strict_grounding=strict_grounding,
                    )
            continue

        if msg.role == "tool":
            total_tool_results += 1
            prior_context_parts.append(msg.content)
            if total_tool_calls == 0:
                findings.append(
                    Finding(
                        code="dropped_tool_call",
                        severity="error",
                        stage="rule",
                        turn_index=idx,
                        message=(
                            f"tool output for `{msg.name or 'unknown'}` appeared with no preceding "
                            f"`assistant.tool_calls` (tool call dropped during export/conversion)"
                        ),
                        detail={"tool_name": msg.name, "tool_call_id": msg.tool_call_id},
                    )
                )
            elif msg.tool_call_id and msg.tool_call_id in pending_call_ids:
                del pending_call_ids[msg.tool_call_id]
            elif msg.tool_call_id and msg.tool_call_id not in seen_call_ids:
                findings.append(
                    Finding(
                        code="dropped_tool_call",
                        severity="error",
                        stage="rule",
                        turn_index=idx,
                        message=(
                            f"tool output references missing call id `{msg.tool_call_id}` "
                            f"(matching `tool_calls` entry not found)"
                        ),
                        detail={"tool_call_id": msg.tool_call_id},
                    )
                )

    # 3. Unresolved tool calls (called a tool but no tool response was recorded)
    for call_id, (call_turn, tool_name) in pending_call_ids.items():
        findings.append(
            Finding(
                code="incomplete_trace",
                severity="error",
                stage="rule",
                turn_index=call_turn,
                message=f"tool call `{tool_name}` (`{call_id}`) has no matching `tool` output turn",
                detail={"tool": tool_name, "tool_call_id": call_id},
            )
        )

    # 4. Final assistant answer presence & ungrounded structured IDs when no tool ran
    final = trace.final_answer
    if not final:
        findings.append(
            Finding(
                code="incomplete_trace",
                severity="error",
                stage="rule",
                message="trace ends without a final assistant answer",
            )
        )
    elif total_tool_calls == 0 and total_tool_results == 0:
        user_text = "\n".join(trace.user_prompts)
        user_ids = set(_STRUCTURED_ID_RE.findall(user_text.upper()))
        answer_ids = set(_STRUCTURED_ID_RE.findall(final.upper()))
        unseen_ids = sorted(answer_ids - user_ids)
        if unseen_ids:
            findings.append(
                Finding(
                    code="dropped_tool_call",
                    severity="error",
                    stage="rule",
                    message=(
                        f"final answer cites structured record IDs `{', '.join(unseen_ids)}` "
                        f"absent from user prompt, with zero tool calls recorded"
                    ),
                    detail={"unseen_ids": unseen_ids},
                )
            )

    return findings


def _validate_call_arguments(
    tool_name: str,
    arguments: dict[str, Any],
    spec: ToolSpec,
    prior_context: str,
    turn_index: int,
    findings: list[Finding],
    *,
    strict_grounding: bool,
) -> None:
    # Required params
    for pname, pspec in spec.parameters.items():
        if pspec.required and (pname not in arguments or arguments[pname] is None or arguments[pname] == ""):
            findings.append(
                Finding(
                    code="schema_violation",
                    severity="error",
                    stage="rule",
                    turn_index=turn_index,
                    message=f"tool `{tool_name}` missing required argument `{pname}`",
                    detail={"tool": tool_name, "param": pname},
                )
            )

    # Extra unknown params
    if not spec.allow_extra:
        for arg_name in arguments:
            if arg_name not in spec.parameters:
                findings.append(
                    Finding(
                        code="schema_violation",
                        severity="error",
                        stage="rule",
                        turn_index=turn_index,
                        message=f"tool `{tool_name}` received unexpected argument `{arg_name}`",
                        detail={"tool": tool_name, "param": arg_name},
                    )
                )

    # Type, enum, and grounding checks
    for arg_name, value in arguments.items():
        pspec: ParamSpec | None = spec.parameters.get(arg_name)
        if pspec is None:
            continue
        if value is None:
            continue

        if not _type_matches(value, pspec.type):
            findings.append(
                Finding(
                    code="schema_violation",
                    severity="error",
                    stage="rule",
                    turn_index=turn_index,
                    message=(
                        f"tool `{tool_name}` argument `{arg_name}` expected `{pspec.type}`, "
                        f"got `{type(value).__name__}` (`{value}`)"
                    ),
                    detail={"tool": tool_name, "param": arg_name, "value": value},
                )
            )
            continue

        if pspec.enum and value not in pspec.enum:
            findings.append(
                Finding(
                    code="schema_violation",
                    severity="error",
                    stage="rule",
                    turn_index=turn_index,
                    message=(
                        f"tool `{tool_name}` argument `{arg_name}` value `{value}` "
                        f"not in allowed values {list(pspec.enum)}"
                    ),
                    detail={"tool": tool_name, "param": arg_name, "value": value},
                )
            )
            continue

        if pspec.grounded:
            grounded, exact = _is_grounded(value, prior_context, strict_case=strict_grounding)
            if not grounded:
                findings.append(
                    Finding(
                        code="ungrounded_arg",
                        severity="error",
                        stage="rule",
                        turn_index=turn_index,
                        message=(
                            f"tool `{tool_name}` argument `{arg_name}={value}` "
                            f"is not grounded in user prompt or prior tool output"
                        ),
                        detail={"tool": tool_name, "param": arg_name, "value": value},
                    )
                )
            elif not exact:
                findings.append(
                    Finding(
                        code="normalized_arg_match",
                        severity="info",
                        stage="rule",
                        turn_index=turn_index,
                        message=(
                            f"tool `{tool_name}` argument `{arg_name}={value}` grounded via "
                            f"case/separator normalization (strict string match would false-reject)"
                        ),
                        detail={"tool": tool_name, "param": arg_name, "value": value},
                    )
                )
