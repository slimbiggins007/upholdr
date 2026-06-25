"""Access/data gate-pack.

AuditGate governs declared tool calls; it never connects to SaaS systems. The
stateless gates in this pack score one action from its shape, declared tool
descriptor, and parameters. Stateful novelty is derived in ``auditgate.replay``.
"""

from __future__ import annotations

import re

from auditgate.action import Action
from auditgate.config import UNKNOWN_TOOL, Policy
from auditgate.gate import Axis, Gate, GateResult, Severity

_IRREVERSIBLE_WORDS = {
    "delete",
    "destroy",
    "deprovision",
    "disable",
    "purge",
    "remove",
    "revoke",
    "terminate",
}

_ADMIN_ROLES = {"admin", "administrator", "owner", "root", "superuser"}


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


class DataConfidenceGate(Gate):
    """Fail closed when the action is too incomplete to assess."""

    name = "data_confidence"
    axis = Axis.DATA_CONFIDENCE
    blocking = True

    def evaluate(self, action: Action, policy: Policy) -> GateResult:
        del policy
        if not str(action.target).strip():
            return GateResult(
                gate_name=self.name,
                axis=self.axis,
                passed=False,
                blocking=True,
                severity=Severity.CRITICAL,
                data_complete=False,
                reason="missing required action target",
            )
        return GateResult(
            gate_name=self.name,
            axis=self.axis,
            passed=True,
            blocking=True,
            severity=Severity.NONE,
            data_complete=True,
            reason="required action target present",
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


class ReversibilityGate(Gate):
    """Score irreversible action verbs as high risk."""

    name = "reversibility"
    axis = Axis.REVERSIBILITY

    def evaluate(self, action: Action, policy: Policy) -> GateResult:
        del policy
        verbs = _action_type_tokens(action)
        irreversible = sorted(verbs & _IRREVERSIBLE_WORDS)
        if irreversible:
            return GateResult(
                gate_name=self.name,
                axis=self.axis,
                passed=True,
                severity=Severity.HIGH,
                reason=f"action token {irreversible[0]!r} is irreversible",
            )
        token_summary = "/".join(sorted(verbs)) or "<missing>"
        return GateResult(
            gate_name=self.name,
            axis=self.axis,
            passed=True,
            severity=Severity.NONE,
            reason=f"action tokens {token_summary!r} are reversible or read-only",
        )


class ExposureGate(Gate):
    """Score actions that cross external surfaces."""

    name = "exposure"
    axis = Axis.EXPOSURE

    def evaluate(self, action: Action, policy: Policy) -> GateResult:
        desc = policy.descriptor_for(action.tool)
        if desc is None:
            return GateResult(
                gate_name=self.name,
                axis=self.axis,
                passed=True,
                severity=Severity.NONE,
                reason="unknown tool exposure handled by tool_registry",
            )
        direction = desc.direction.strip().lower()
        surface = desc.surface.strip().lower()
        if surface == "external" and direction == "write":
            return GateResult(
                gate_name=self.name,
                axis=self.axis,
                passed=True,
                severity=Severity.HIGH,
                reason="write to external surface",
            )
        if surface == "external":
            return GateResult(
                gate_name=self.name,
                axis=self.axis,
                passed=True,
                severity=Severity.MED,
                reason="external surface",
            )
        return GateResult(
            gate_name=self.name,
            axis=self.axis,
            passed=True,
            severity=Severity.NONE,
            reason="internal surface",
        )


class BlastRadiusGate(Gate):
    """Score broad scopes, privileged roles, and large affected counts."""

    name = "blast_radius"
    axis = Axis.BLAST_RADIUS

    def evaluate(self, action: Action, policy: Policy) -> GateResult:
        del policy
        params = dict(action.params)
        if _has_wildcard(params.get("scope")) or _has_wildcard(params.get("scopes")):
            return GateResult(
                gate_name=self.name,
                axis=self.axis,
                passed=True,
                severity=Severity.HIGH,
                reason="wildcard scope",
            )
        if _has_admin_role(params.get("role")) or _has_admin_role(params.get("roles")):
            return GateResult(
                gate_name=self.name,
                axis=self.axis,
                passed=True,
                severity=Severity.HIGH,
                reason="admin or owner role",
            )
        affected_count = _affected_count(params)
        if affected_count >= 1000:
            return GateResult(
                gate_name=self.name,
                axis=self.axis,
                passed=True,
                severity=Severity.HIGH,
                reason=f"large affected count ({affected_count})",
            )
        if affected_count >= 100:
            return GateResult(
                gate_name=self.name,
                axis=self.axis,
                passed=True,
                severity=Severity.MED,
                reason=f"moderate affected count ({affected_count})",
            )
        return GateResult(
            gate_name=self.name,
            axis=self.axis,
            passed=True,
            severity=Severity.NONE,
            reason="bounded blast radius",
        )


def default_gates() -> list[Gate]:
    """The access/data gates AuditGate runs by default."""
    return [
        ActionShapeGate(),
        DataConfidenceGate(),
        ToolRegistryGate(),
        ReversibilityGate(),
        ExposureGate(),
        BlastRadiusGate(),
    ]


def _action_type_tokens(action: Action) -> set[str]:
    return {
        token
        for token in re.split(r"[^a-zA-Z0-9]+", action.type.lower())
        if token
    }


def _has_wildcard(value: object) -> bool:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped == "*" or stripped.endswith("/*")
    if isinstance(value, list | tuple | set):
        return any(_has_wildcard(item) for item in value)
    return False


def _has_admin_role(value: object) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in _ADMIN_ROLES
    if isinstance(value, list | tuple | set):
        return any(_has_admin_role(item) for item in value)
    return False


def _affected_count(params: dict[str, object]) -> int:
    for key in ("affected_count", "count", "records", "rows", "users"):
        value = params.get(key)
        if value is None or isinstance(value, bool):
            continue
        if not isinstance(value, int | float | str):
            continue
        try:
            return int(value)
        except (TypeError, ValueError):
            continue
    return 0
