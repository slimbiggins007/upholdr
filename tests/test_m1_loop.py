"""M1 acceptance: Action -> Gate(s) -> Decision -> SQLite ledger row."""

from pathlib import Path

from auditgate.action import Action
from auditgate.config import load_policy
from auditgate.decision import Verdict
from auditgate.governor import Governor
from auditgate.packs.access_data import default_gates
from auditgate.store import Store

REPO = Path(__file__).resolve().parents[1]
POLICY = REPO / "examples" / "policies" / "access_data.policy.yaml"


def _governor(tmp_path: Path) -> tuple[Governor, Store]:
    store = Store(tmp_path / "test.db")
    return Governor(default_gates(), store, load_policy(POLICY)), store


def test_known_action_produces_decision_and_row(tmp_path: Path) -> None:
    gov, store = _governor(tmp_path)
    action = Action(type="read.revenue_summary", target="Sheet:Q2", tool="google_sheets.read")

    decision = gov.evaluate(action)

    # Action -> Decision
    assert decision.verdict is Verdict.REPORTED_ONLY  # new category, gates green
    assert decision.evaluation_id is not None
    gate_names = {r.gate_name for r in decision.gate_results}
    assert {"action_shape", "tool_registry"}.issubset(gate_names)

    # Decision -> DB row
    assert store.count() == 1
    row = store.latest()
    assert row is not None
    assert row["verdict"] == "reported_only"
    assert row["tool"] == "google_sheets.read"
    assert row["action_type"] == "read.revenue_summary"
    store.close()


def test_unknown_tool_fails_closed(tmp_path: Path) -> None:
    gov, store = _governor(tmp_path)

    decision = gov.evaluate(Action(type="send.mystery", target="?", tool="not.registered"))

    assert decision.verdict is Verdict.ESCALATED  # fail closed
    assert decision.risk.data_incomplete is True
    row = store.latest()
    assert row is not None
    assert row["verdict"] == "escalated"
    store.close()
