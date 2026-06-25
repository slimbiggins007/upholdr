"""The Governor ties gates -> risk -> decision -> ledger.

M1 implements the minimal end-to-end persistence loop:

    Action -> GateResult(s) -> Decision -> SQLite row

M2 adds the shared routing matrix used by both single-shot evaluation and replay.
Per-category promotion state is derived in :mod:`auditgate.replay`; there is no
categories table in M2.

Ledger sealing and verification live in :mod:`auditgate.store`.
"""

from __future__ import annotations

from auditgate.action import Action
from auditgate.config import Policy
from auditgate.decision import Decision, PolicyLevel, Verdict
from auditgate.gate import Axis, Gate, GateResult, Severity
from auditgate.override import OverrideKind
from auditgate.packs import default_gates_for_policy
from auditgate.risk import RiskAssessment, RiskBand, aggregate
from auditgate.store import Store


def category_key(action: Action) -> str:
    """Coarse grouping key for evidence accumulation.

    NOTE(M2): the band may be folded in here, but NEVER the full
    direction x surface x data_class product — that would make every category too
    sparse for any of them to ever earn promotion.
    """
    return f"{action.type or '<missing>'}:{action.tool or '-'}"


def _fail_closed_reason(results: list[GateResult]) -> str:
    reasons = [
        r.reason for r in results if (not r.passed) or (not r.data_complete)
    ]
    return "fail-closed: " + "; ".join(reasons or ["risk data incomplete"])


def route(
    policy_level: PolicyLevel,
    risk: RiskAssessment,
    gate_results: list[GateResult],
) -> tuple[Verdict, str]:
    """Route one already-scored action through the M2 matrix.

    Fail-closed conditions always win. ``AUTO`` only executes routine actions;
    elevated risk is surfaced to a human and high risk escalates. This is the
    "auto ceiling" that prevents a promoted category from silently swallowing a
    novel, missing-data, or high-risk instance.
    """
    if risk.blocking_fail or risk.data_incomplete:
        return Verdict.ESCALATED, _fail_closed_reason(gate_results)
    if risk.band is RiskBand.HIGH:
        return Verdict.ESCALATED, "high-risk action requires human review"
    if policy_level is PolicyLevel.REPORT_ONLY:
        return Verdict.REPORTED_ONLY, "category is at report_only"
    if policy_level is PolicyLevel.SUGGEST:
        return Verdict.SUGGESTED, "category is at suggest"
    if risk.band is RiskBand.ROUTINE:
        return Verdict.EXECUTED_AUTO, "routine action in auto category"
    return Verdict.SUGGESTED, "elevated risk is capped at suggest even in auto"


class Governor:
    def __init__(
        self,
        gates: list[Gate] | None,
        store: Store,
        policy: Policy | None = None,
    ) -> None:
        self.store = store
        self.policy = policy or Policy()
        self.gates = gates if gates is not None else default_gates_for_policy(self.policy)

    @classmethod
    def for_policy(
        cls,
        store: Store,
        policy: Policy | None = None,
    ) -> Governor:
        """Construct a governor using the policy-declared gate-pack."""
        resolved_policy = policy or Policy()
        return cls(None, store, resolved_policy)

    def evaluate(self, action: Action) -> Decision:
        """Run the gates, assess risk, decide, and append one ledger row."""
        results = [g.evaluate(action, self.policy) for g in self.gates]
        risk = aggregate(results)

        # Single-shot evaluation has no derived category history, so it routes at
        # the ladder floor. ``replay`` is where M2 promotes categories over time.
        level = PolicyLevel.REPORT_ONLY
        verdict, reason = route(level, risk, results)

        decision = Decision(
            verdict=verdict,
            action=action,
            gate_results=results,
            risk=risk,
            category_key=category_key(action),
            policy_level=level,
            reason=reason,
        )
        decision.evaluation_id = self.store.append(decision)
        return decision

    # govern() (evaluate + execute when auto & safe) arrives with the executor
    # surface. M2 can emit ``executed_auto`` during replay, but single-shot
    # evaluation still does not call tools.
    def govern(self, action: Action) -> Decision:
        """Govern a live call at its replay-derived category level.

        This is the executor-facing bridge used by M8/MCP. It routes the incoming
        action through the same replay path used by ``auditgate replay`` by
        appending the action to the persisted event stream in memory, taking the
        final replay decision, then persisting an equivalent ledger row.
        """
        from auditgate.replay import replay

        event = _event_for(action)
        replayed = replay([*self.store.replay_events(), event], self.policy)
        replay_decision = replayed.decisions[-1]
        gate_results = [g.evaluate(action, self.policy) for g in self.gates]
        risk = aggregate(gate_results)
        if replay_decision.risk_band is not risk.band:
            gate_results.append(_replay_routing_result(replay_decision.risk_band))
            risk = aggregate(gate_results)
        decision = Decision(
            verdict=replay_decision.verdict,
            action=action,
            gate_results=gate_results,
            risk=risk,
            category_key=replay_decision.category,
            policy_level=replay_decision.policy_level,
            reason=replay_decision.reason,
        )
        decision.evaluation_id = self.store.append(decision)
        return decision

    def override(
        self,
        evaluation_id: int | None,
        *,
        kind: str | OverrideKind,
        operator: str,
        reason: str,
    ) -> int:
        """Record operator feedback for a prior evaluation."""
        if evaluation_id is None:
            raise ValueError("cannot override a decision that has not been persisted")
        return self.store.append_override(evaluation_id, kind, operator, reason)


def _event_for(action: Action) -> dict[str, object]:
    return {
        "type": action.type,
        "tool": action.tool,
        "target": action.target,
        "params": dict(action.params),
        "session_id": action.session_id,
    }


def _replay_routing_result(risk_band: RiskBand) -> GateResult:
    """Receipt for deterministic replay-only routing signals.

    In M8 this is the evidence-layer novelty signal: stateless gates may score a
    call as routine, but replay can still elevate the current routing decision
    when the action fingerprint is first seen in an otherwise auto category.
    """
    if risk_band is RiskBand.HIGH:
        severity = Severity.HIGH
    elif risk_band is RiskBand.ELEVATED:
        severity = Severity.MED
    else:
        severity = Severity.NONE
    return GateResult(
        gate_name="replay_routing",
        axis=Axis.NOVELTY,
        passed=True,
        severity=severity,
        reason="replay-derived routing risk",
    )
