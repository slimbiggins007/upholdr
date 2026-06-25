"""Refunds gate-pack.

Refunds prove AuditGate's engine is not access/data-specific. The pack keeps the
shared shape, target, and tool-registry checks, then scores refund-specific
amount risk.
"""

from __future__ import annotations

from auditgate.action import Action
from auditgate.config import Policy
from auditgate.gate import Axis, Gate, GateResult, Severity
from auditgate.packs.access_data import (
    ActionShapeGate,
    DataConfidenceGate,
    ToolRegistryGate,
)


class RefundActionGate(Gate):
    """Keep the refunds pack scoped to refund approvals."""

    name = "refund_action"
    axis = Axis.REVERSIBILITY

    def evaluate(self, action: Action, policy: Policy) -> GateResult:
        del policy
        action_type = action.type.strip().lower()
        if action_type == "approve.refund":
            return GateResult(
                gate_name=self.name,
                axis=self.axis,
                passed=True,
                severity=Severity.NONE,
                reason="refund approval action",
            )
        return GateResult(
            gate_name=self.name,
            axis=self.axis,
            passed=True,
            severity=Severity.MED,
            reason=f"unexpected refunds action type {action.type!r}",
        )


class AmountGate(Gate):
    """Score refund amount risk."""

    name = "refund_amount"
    axis = Axis.BLAST_RADIUS
    blocking = True

    def evaluate(self, action: Action, policy: Policy) -> GateResult:
        del policy
        amount = _amount(action)
        if amount is None:
            return GateResult(
                gate_name=self.name,
                axis=self.axis,
                passed=False,
                blocking=True,
                severity=Severity.CRITICAL,
                data_complete=False,
                reason="missing or invalid refund amount",
            )
        if amount >= 1000:
            return GateResult(
                gate_name=self.name,
                axis=self.axis,
                passed=True,
                blocking=True,
                severity=Severity.HIGH,
                reason=f"large refund amount ({amount:g})",
            )
        if amount >= 100:
            return GateResult(
                gate_name=self.name,
                axis=self.axis,
                passed=True,
                blocking=True,
                severity=Severity.MED,
                reason=f"moderate refund amount ({amount:g})",
            )
        return GateResult(
            gate_name=self.name,
            axis=self.axis,
            passed=True,
            blocking=True,
            severity=Severity.NONE,
            reason=f"small refund amount ({amount:g})",
        )


def default_gates() -> list[Gate]:
    return [
        ActionShapeGate(),
        DataConfidenceGate(),
        ToolRegistryGate(),
        RefundActionGate(),
        AmountGate(),
    ]


def _amount(action: Action) -> float | None:
    raw = action.params.get("amount")
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        amount = float(raw)
    except (TypeError, ValueError):
        return None
    if amount < 0:
        return None
    return amount
