"""Access/data gate-pack — M1 slice.

M1/M2 ship ONE gate: it resolves the action's tool against the policy registry,
**fails closed on unknown tools**, and surfaces the tool's declared sensitivity.
The fuller pack (reversibility, exposure, novelty, blast-radius, data-confidence)
is M5.
"""

from __future__ import annotations

from auditgate.action import Action
from auditgate.config import UNKNOWN_TOOL, Policy
from auditgate.gate import Axis, Gate, GateResult, Severity


class ActionShapeGate(Gate):
    """Validate required action fields before any policy-specific gate runs."""

    name = "action_shape"
    axis = Axis.DATA_CONFIDENCE
    blocking = True

    def evaluate(self, action: Action, policy: Policy) -> GateResult:
        del policy
        if not action.type:
            return GateResult(
                gate_name=self.name,
                axis=self.axis,
                passed=False,
                blocking=True,
                severity=Severity.CRITICAL,
                data_complete=False,
                reason="missing required action type",
            )
        return GateResult(
            gate_name=self.name,
            axis=self.axis,
            passed=True,
            blocking=True,
            severity=Severity.NONE,
            data_complete=True,
            reason="required action shape present",
        )


class ToolRegistryGate(Gate):
    """Resolve the action's tool descriptor; fail closed if the tool is unknown.

    This is the cheap, clean wiring of "unknown tool -> fail closed" for M1/M2.
    Known tools pass at their declared ``default_risk``; the declared
    direction/surface/data_class ride along in the reason so the ledger row
    explains *why*, and so the richer M5 gates can consume them.
    """

    name = "tool_registry"
    axis = Axis.DATA_SENSITIVITY
    blocking = True

    def evaluate(self, action: Action, policy: Policy) -> GateResult:
        desc = policy.descriptor_for(action.tool)
        if desc is None:
            d = UNKNOWN_TOOL
            return GateResult(
                gate_name=self.name,
                axis=self.axis,
                passed=False,
                blocking=True,
                severity=d.default_risk,
                data_complete=False,
                reason=(
                    f"tool {action.tool!r} is not in the policy registry; treated as "
                    f"{d.direction}/{d.surface}/{d.data_class} and failed closed"
                ),
            )
        return GateResult(
            gate_name=self.name,
            axis=self.axis,
            passed=True,
            blocking=True,
            severity=desc.default_risk,
            data_complete=True,
            reason=(
                f"tool {desc.tool!r}: {desc.direction}/{desc.surface}/{desc.data_class}, "
                f"default_risk={desc.default_risk.value}"
            ),
        )


def default_gates() -> list[Gate]:
    """The gates AuditGate runs by default before the full M5 pack."""
    return [ActionShapeGate(), ToolRegistryGate()]
