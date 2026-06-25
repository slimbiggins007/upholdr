"""The Governor ties gates -> risk -> decision -> ledger.

M1 implements the minimal end-to-end loop only:

    Action -> GateResult(s) -> Decision -> SQLite row

Deliberately NOT here yet (reserved, load-bearing — owned by later milestones):

  * M2: the routing matrix (policy-level x risk_band), the auto-ceiling, and
        per-category promotion/demotion. M1 uses a trivial stub instead: every
        category starts at ``report_only``; a blocking gate failure or missing
        data escalates (fail closed). Nothing is ever auto in M1.
  * M2: deterministic replay over an ordered event log.
  * M4: hash-chain ledger sealing + ``verify``.
"""

from __future__ import annotations

from auditgate.action import Action
from auditgate.config import Policy
from auditgate.decision import Decision, PolicyLevel, Verdict
from auditgate.gate import Gate
from auditgate.risk import aggregate
from auditgate.store import Store


def category_key(action: Action) -> str:
    """Coarse grouping key for evidence accumulation.

    NOTE(M2): the band may be folded in here, but NEVER the full
    direction x surface x data_class product — that would make every category too
    sparse for any of them to ever earn promotion.
    """
    return f"{action.type}:{action.tool or '-'}"


class Governor:
    def __init__(
        self,
        gates: list[Gate],
        store: Store,
        policy: Policy | None = None,
    ) -> None:
        self.gates = gates
        self.store = store
        self.policy = policy or Policy()

    def evaluate(self, action: Action) -> Decision:
        """Run the gates, assess risk, decide, and append one ledger row."""
        results = [g.evaluate(action, self.policy) for g in self.gates]
        risk = aggregate(results)

        # --- M1 routing stub (replace with the real matrix in M2) ----------------
        if risk.blocking_fail or risk.data_incomplete:
            verdict = Verdict.ESCALATED
            reason = "fail-closed: " + "; ".join(
                r.reason for r in results if (not r.passed) or (not r.data_complete)
            )
        else:
            verdict = Verdict.REPORTED_ONLY
            reason = "new category defaults to report_only (M1 baseline)"
        # -------------------------------------------------------------------------

        decision = Decision(
            verdict=verdict,
            action=action,
            gate_results=results,
            risk=risk,
            category_key=category_key(action),
            policy_level=PolicyLevel.REPORT_ONLY,  # M1: every category starts here
            reason=reason,
        )
        decision.evaluation_id = self.store.append(decision)
        return decision

    # govern() (evaluate + execute when auto & safe) arrives with the routing
    # matrix in M2. In M1 nothing is ever auto, so there is nothing to execute.
