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
from auditgate.gate import Gate, GateResult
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
