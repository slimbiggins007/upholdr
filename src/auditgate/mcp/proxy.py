"""Thin MCP proxy helpers.

AuditGate governs MCP tool calls; it does not implement or connect to the tools.
The optional SDK layer can adapt these helpers to a real MCP server. The core
module stays SDK-free so ``auditgate`` does not require MCP at install time.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from auditgate.action import Action
from auditgate.decision import Decision, Verdict
from auditgate.governor import Governor

ToolForwarder = Callable[[str, Mapping[str, Any]], object]


@dataclass(frozen=True)
class ProxyResponse:
    status: str
    verdict: str
    category: str
    reason: str
    evaluation_id: int | None
    result: object | None = None


def action_from_tool_call(
    name: str,
    arguments: Mapping[str, Any] | None = None,
    *,
    action_type: str | None = None,
    target_key: str = "target",
    session_id: str = "mcp",
) -> Action:
    """Map an MCP ``tools/call`` request to an AuditGate ``Action``."""
    params = dict(arguments or {})
    raw_target = params.get(target_key, name)
    target = str(raw_target)
    return Action(
        type=action_type or str(params.pop("action_type", name)),
        tool=name,
        target=target,
        params=params,
        session_id=session_id,
    )


def response_for_decision(
    decision: Decision,
    *,
    result: object | None = None,
) -> ProxyResponse:
    if decision.verdict is Verdict.EXECUTED_AUTO:
        return ProxyResponse(
            status="forwarded",
            verdict=decision.verdict.value,
            category=decision.category_key,
            reason=decision.reason,
            evaluation_id=decision.evaluation_id,
            result=result,
        )
    if decision.verdict in {Verdict.SUGGESTED, Verdict.ESCALATED}:
        return ProxyResponse(
            status="approval_required",
            verdict=decision.verdict.value,
            category=decision.category_key,
            reason=decision.reason,
            evaluation_id=decision.evaluation_id,
        )
    if decision.verdict is Verdict.REPORTED_ONLY:
        return ProxyResponse(
            status="logged",
            verdict=decision.verdict.value,
            category=decision.category_key,
            reason=decision.reason,
            evaluation_id=decision.evaluation_id,
        )
    return ProxyResponse(
        status="denied",
        verdict=decision.verdict.value,
        category=decision.category_key,
        reason=decision.reason,
        evaluation_id=decision.evaluation_id,
    )


class GovernedToolProxy:
    """SDK-free proxy core: govern, then forward only if auto-approved."""

    def __init__(self, governor: Governor, forwarder: ToolForwarder) -> None:
        self.governor = governor
        self.forwarder = forwarder

    def call_tool(
        self,
        name: str,
        arguments: Mapping[str, Any] | None = None,
        *,
        action_type: str | None = None,
        target_key: str = "target",
        session_id: str = "mcp",
    ) -> ProxyResponse:
        action = action_from_tool_call(
            name,
            arguments,
            action_type=action_type,
            target_key=target_key,
            session_id=session_id,
        )
        decision = self.governor.govern(action)
        result = None
        if decision.verdict is Verdict.EXECUTED_AUTO:
            result = self.forwarder(name, dict(arguments or {}))
        return response_for_decision(decision, result=result)
