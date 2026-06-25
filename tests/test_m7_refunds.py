"""M7 contract — refunds prove the engine is domain-agnostic.

The refunds recipe uses the same replay ladder and novelty machinery as
access/data, but selects a refunds gate-pack from policy (`pack: refunds`) so
refund amount is visible to governance.
"""

from pathlib import Path

from auditgate.action import Action
from auditgate.config import load_policy
from auditgate.governor import Governor
from auditgate.replay import replay
from auditgate.store import Store

REPO = Path(__file__).resolve().parents[1]
POLICY = REPO / "examples" / "refunds" / "policy.yaml"
ACTIONS = REPO / "examples" / "refunds" / "actions.jsonl"


def _load_actions() -> list[dict]:
    import json

    return [json.loads(line) for line in ACTIONS.read_text().splitlines() if line.strip()]


def test_small_familiar_refund_earns_auto() -> None:
    policy = load_policy(POLICY)
    events = _load_actions()[:6]
    small_repeat_after_auto = {
        **events[-1],
        "params": {"order_id": "1006-B", "amount": 19},
    }
    result = replay([*events, small_repeat_after_auto], policy)
    decisions = result.decisions

    assert decisions[6].category == "approve.refund:payments.approve_refund"
    assert decisions[6].policy_level.value == "auto"
    assert decisions[6].verdict.value == "executed_auto"
    assert result.final_levels["approve.refund:payments.approve_refund"].value == "auto"


def test_large_refund_escalates_even_after_category_is_auto() -> None:
    policy = load_policy(POLICY)
    result = replay(_load_actions(), policy)
    large_refund = result.decisions[6]

    assert large_refund.policy_level.value == "auto"
    assert large_refund.verdict.value == "escalated"
    assert large_refund.risk_band.value == "high"


def test_new_customer_refund_is_surfaced_by_novelty() -> None:
    policy = load_policy(POLICY)
    result = replay(_load_actions(), policy)
    new_customer = result.decisions[7]

    assert new_customer.policy_level.value == "auto"
    assert new_customer.verdict.value == "suggested"
    assert new_customer.risk_band.value == "elevated"


def test_governor_uses_policy_declared_refunds_pack(tmp_path: Path) -> None:
    policy = load_policy(POLICY)
    store = Store(tmp_path / "auditgate.db")
    gov = Governor.for_policy(store=store, policy=policy)

    decision = gov.evaluate(
        Action(
            type="approve.refund",
            tool="payments.approve_refund",
            target="customer:42",
            params={"order_id": "9999", "amount": 9500},
        )
    )

    assert decision.verdict.value == "escalated"
    assert decision.risk.band.value == "high"
    store.close()
