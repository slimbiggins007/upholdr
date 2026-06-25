"""M3 contract — operator overrides, cooldown demotion, and fail-closed hardening."""

from pathlib import Path

import yaml

from auditgate.action import Action
from auditgate.config import load_policy
from auditgate.decision import Verdict
from auditgate.governor import Governor
from auditgate.packs.access_data import default_gates
from auditgate.replay import replay
from auditgate.store import Store

REPO = Path(__file__).resolve().parents[1]
POLICY = REPO / "examples" / "policies" / "access_data.policy.yaml"


def _write_policy(tmp_path: Path, tools: dict, ladder: dict) -> Path:
    p = tmp_path / "policy.yaml"
    p.write_text(yaml.safe_dump({"tools": tools, "ladder": ladder}, sort_keys=False))
    return p


_SAFE_TOOL = {
    "safe.read": {
        "direction": "read",
        "surface": "internal",
        "data_class": "internal_metrics",
        "default_risk": "low",
    }
}

_TINY_LADDER = {
    "promote_to_suggest_after": 2,
    "promote_to_auto_after": 4,
    "min_distinct_sessions": 1,
    "demote_on_override": True,
    "demotion_cooldown_clean_after": 2,
}


def _clean_event() -> dict:
    return {
        "type": "read.metrics",
        "tool": "safe.read",
        "target": "dataset:metrics",
        "params": {"n": 1},
        "session_id": "s1",
    }


def test_governor_override_persists_operator_feedback(tmp_path: Path) -> None:
    store = Store(tmp_path / "auditgate.db")
    gov = Governor(default_gates(), store, load_policy(POLICY))
    decision = gov.evaluate(
        Action(type="read.revenue_summary", target="Sheet:Q2", tool="google_sheets.read")
    )

    override_id = gov.override(
        decision.evaluation_id,
        kind="reject",
        operator="alice@example.com",
        reason="wrong data range",
    )

    row = store.latest_override()
    assert override_id > 0
    assert row is not None
    assert row["evaluation_id"] == decision.evaluation_id
    assert row["kind"] == "reject"
    assert row["operator"] == "alice@example.com"
    assert row["reason"] == "wrong data range"
    store.close()


def test_persisted_override_feeds_replay_ladder(tmp_path: Path) -> None:
    policy = load_policy(_write_policy(tmp_path, _SAFE_TOOL, _TINY_LADDER))
    store = Store(tmp_path / "auditgate.db")
    gov = Governor(default_gates(), store, policy)
    category = "read.metrics:safe.read"

    last_decision_id = None
    for _ in range(4):
        decision = gov.evaluate(Action.from_dict(_clean_event()))
        last_decision_id = decision.evaluation_id
    assert replay(store.replay_events(), policy).final_levels[category].value == "auto"

    gov.override(
        last_decision_id,
        kind="reject",
        operator="alice@example.com",
        reason="bad automated read",
    )

    events = store.replay_events()
    assert [e.get("event", "action") for e in events] == [
        "action",
        "action",
        "action",
        "action",
        "override",
    ]
    result = replay(events, policy)

    assert result.final_levels[category].value == "report_only", (
        "persisted operator overrides must feed the same derived ladder used by replay"
    )
    store.close()


def test_demoting_override_uses_cooldown_not_permanent_lock(tmp_path: Path) -> None:
    policy = load_policy(_write_policy(tmp_path, _SAFE_TOOL, _TINY_LADDER))
    category = "read.metrics:safe.read"

    events = [_clean_event() for _ in range(4)]
    events += [{**_clean_event(), "override": "reject"}]
    events += [_clean_event() for _ in range(2)]

    result = replay(events, policy)

    assert result.final_levels[category].value == "suggest", (
        "after a demoting override, two clean observations should satisfy cooldown "
        "and re-earn suggest; the category must not be permanently locked"
    )


def test_demoting_override_does_not_snap_back_to_auto(tmp_path: Path) -> None:
    policy = load_policy(_write_policy(tmp_path, _SAFE_TOOL, _TINY_LADDER))
    category = "read.metrics:safe.read"

    events = [_clean_event() for _ in range(4)]
    events += [{**_clean_event(), "override": "reject"}]
    events += [_clean_event() for _ in range(2)]

    result = replay(events, policy)

    assert result.final_levels[category].value != "auto"


def test_malformed_action_fails_closed_even_with_registered_tool(tmp_path: Path) -> None:
    policy = load_policy(_write_policy(tmp_path, _SAFE_TOOL, _TINY_LADDER))
    events = [{"tool": "safe.read", "target": "dataset:metrics", "session_id": "s1"}]

    result = replay(events, policy)
    decision = result.decisions[0]

    assert decision.verdict is Verdict.ESCALATED
    assert decision.category == "<missing>:safe.read"
    assert "missing required action type" in decision.reason
