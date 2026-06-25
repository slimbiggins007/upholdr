"""M8 contract (RED until govern() lands) — the live governance bridge for the proxy.

The MCP proxy governs each tool call through `Governor.govern(action)`: route the
incoming call at its category's DERIVED ladder level (so a proven routine call can
auto-execute) and persist it. `govern()` must agree with `auditgate replay` — one
source of truth — so a sequence governed one-by-one yields the same verdicts as
replaying that sequence in a batch.

These pin `govern()` at the engine level; the MCP SDK wiring is an optional
dependency and is not exercised here. Red today because `Governor.govern` does not
exist yet.
"""

from pathlib import Path

import yaml

from auditgate.action import Action
from auditgate.config import load_policy
from auditgate.governor import Governor
from auditgate.replay import replay
from auditgate.store import Store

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
}


def _write_policy(tmp_path: Path) -> Path:
    p = tmp_path / "policy.yaml"
    p.write_text(yaml.safe_dump({"tools": _SAFE_TOOL, "ladder": _TINY_LADDER}, sort_keys=False))
    return p


def _routine() -> dict:
    return {
        "type": "read.metrics",
        "tool": "safe.read",
        "target": "dataset:metrics",
        "params": {},
        "session_id": "s1",
    }


def _govern(gov: Governor, action: Action):
    return gov.govern(action)  # type: ignore[attr-defined]  # M8 deliverable


def test_govern_matches_replay(tmp_path: Path) -> None:
    policy = load_policy(_write_policy(tmp_path))
    seq = [_routine() for _ in range(6)] + [{**_routine(), "target": "dataset:other"}]

    batch_verdicts = [d.verdict.value for d in replay([dict(e) for e in seq], policy).decisions]

    gov = Governor.for_policy(store=Store(tmp_path / "live.db"), policy=policy)
    live_verdicts = []
    for raw in seq:
        decision = _govern(gov, Action.from_dict(dict(raw)))
        live_verdicts.append(decision.verdict.value)
    gov.store.close()

    assert live_verdicts == batch_verdicts, "govern() must agree with replay() verdict-for-verdict"


def test_govern_executes_proven_routine_then_holds_novel(tmp_path: Path) -> None:
    policy = load_policy(_write_policy(tmp_path))
    gov = Governor.for_policy(store=Store(tmp_path / "a.db"), policy=policy)

    verdicts = [_govern(gov, Action.from_dict(_routine())).verdict.value for _ in range(6)]
    assert verdicts[-1] == "executed_auto", "a proven, familiar routine call auto-executes"

    novel = _govern(gov, Action(type="read.metrics", tool="safe.read", target="dataset:novel"))
    assert novel.verdict.value != "executed_auto", (
        "a novel call in an auto category must not auto-execute (the proxy asks for approval)"
    )
    assert novel.risk.band.value == "elevated", (
        "govern() must persist the replay routing risk, including novelty"
    )
    latest = gov.store.latest()
    assert latest is not None
    assert latest["risk_band"] == "elevated"
    gov.store.close()


def test_govern_persists_each_call(tmp_path: Path) -> None:
    policy = load_policy(_write_policy(tmp_path))
    store = Store(tmp_path / "a.db")
    gov = Governor.for_policy(store=store, policy=policy)

    for _ in range(3):
        _govern(gov, Action.from_dict(_routine()))

    assert store.count() == 3, "each governed call is persisted to the ledger"
    store.close()
