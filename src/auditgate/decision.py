from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from auditgate.action import Action
from auditgate.gate import GateResult
from auditgate.risk import RiskAssessment


class Verdict(str, Enum):
    EXECUTED_AUTO = "executed_auto"  # M2+: auto-run a proven, routine action
    SUGGESTED = "suggested"          # M2+: surfaced to a human for approval
    REPORTED_ONLY = "reported_only"  # logged, never executed (ladder floor)
    ESCALATED = "escalated"          # fail-closed: needs a human
    DENIED = "denied"                # M2+: hard block


class PolicyLevel(str, Enum):
    REPORT_ONLY = "report_only"
    SUGGEST = "suggest"  # M2+
    AUTO = "auto"        # M2+


@dataclass
class Decision:
    """The engine's output for one evaluation, and the shape persisted to the ledger."""

    verdict: Verdict
    action: Action
    gate_results: list[GateResult]
    risk: RiskAssessment
    category_key: str
    policy_level: PolicyLevel
    reason: str
    evaluation_id: int | None = None
