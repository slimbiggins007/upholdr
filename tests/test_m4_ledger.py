"""M4 contract — the tamper-evident ledger.

Pins the observable M4 behavior:

  * an intact ledger verifies clean,
  * the ledger tables are append-only (UPDATE/DELETE are rejected),
  * a SHA-256 hash chain detects an in-place edit or a deletion even when an
    attacker drops the append-only triggers first,
  * the chain also covers child gate-result rows and catches tail truncation via
    the shared append counter.

Internal layout — the column names for the chain (`prev_hash`/`record_hash`), the
monotonic append-sequence, and the trigger names — is the implementer's choice.
These tests pin *behavior*, not schema, so they stay implementation-agnostic.

These tests pin the sealed-ledger behavior and protect the chain construction
from regression.
"""

import sqlite3
from pathlib import Path

import pytest

from auditgate.action import Action
from auditgate.config import load_policy
from auditgate.governor import Governor
from auditgate.packs.access_data import default_gates
from auditgate.store import Store

REPO = Path(__file__).resolve().parents[1]
POLICY = REPO / "examples" / "policies" / "access_data.policy.yaml"


def _seed(store: Store) -> None:
    """Persist a few evaluations plus an override so there is a chain to verify."""
    gov = Governor(default_gates(), store, load_policy(POLICY))
    ids = []
    for i in range(3):
        decision = gov.evaluate(
            Action(type="read.revenue_summary", target=f"row:{i}", tool="google_sheets.read")
        )
        ids.append(decision.evaluation_id)
    gov.override(ids[-1], kind="reject", operator="alice@example.com", reason="bad read")


def _verify_ok(store: Store) -> bool:
    result = store.verify()
    if isinstance(result, bool):
        return result
    return bool(result.ok)


def _bypass_triggers_and(db_path: Path, *statements: str) -> None:
    """Simulate an attacker with raw file access: drop append-only triggers, then mutate."""
    conn = sqlite3.connect(str(db_path))
    try:
        triggers = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'trigger'"
        ).fetchall()
        for (name,) in triggers:
            conn.execute(f"DROP TRIGGER {name}")
        for stmt in statements:
            conn.execute(stmt)
        conn.commit()
    finally:
        conn.close()


def test_intact_ledger_verifies(tmp_path: Path) -> None:
    store = Store(tmp_path / "auditgate.db")
    _seed(store)
    assert _verify_ok(store) is True
    store.close()


def test_ledger_is_append_only(tmp_path: Path) -> None:
    db = tmp_path / "auditgate.db"
    store = Store(db)
    _seed(store)
    store.close()

    for stmt in (
        "UPDATE evaluations SET reason = 'tampered' WHERE id = 1",
        "DELETE FROM evaluations WHERE id = 1",
    ):
        conn = sqlite3.connect(str(db))
        with pytest.raises(sqlite3.Error):
            conn.execute(stmt)
            conn.commit()
        conn.close()


def test_hash_chain_detects_in_place_edit(tmp_path: Path) -> None:
    db = tmp_path / "auditgate.db"
    store = Store(db)
    _seed(store)
    store.close()

    _bypass_triggers_and(db, "UPDATE evaluations SET reason = 'tampered' WHERE id = 1")

    assert _verify_ok(Store(db)) is False


def test_hash_chain_detects_gate_result_edit(tmp_path: Path) -> None:
    db = tmp_path / "auditgate.db"
    store = Store(db)
    _seed(store)
    store.close()

    _bypass_triggers_and(db, "UPDATE gate_results SET reason = 'tampered' WHERE id = 1")

    assert _verify_ok(Store(db)) is False


def test_hash_chain_detects_deletion(tmp_path: Path) -> None:
    db = tmp_path / "auditgate.db"
    store = Store(db)
    _seed(store)
    store.close()

    _bypass_triggers_and(
        db, "DELETE FROM evaluations WHERE id = (SELECT MAX(id) FROM evaluations)"
    )

    assert _verify_ok(Store(db)) is False


def test_hash_chain_detects_tail_truncation(tmp_path: Path) -> None:
    db = tmp_path / "auditgate.db"
    store = Store(db)
    _seed(store)
    store.close()

    _bypass_triggers_and(
        db,
        "DELETE FROM overrides WHERE id = (SELECT MAX(id) FROM overrides)",
    )

    assert _verify_ok(Store(db)) is False
