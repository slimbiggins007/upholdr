"""SQLite audit store — M1/M3.

Append-only *by convention*. The tamper-evident hash chain (``prev_hash`` /
``record_hash``), the immutability triggers, and the ``verify`` command are M4 —
deliberately not here, so the ledger-sealing design stays owned by that milestone.
Until then, treat the ledger as non-authoritative.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from auditgate.decision import Decision
from auditgate.override import OverrideKind, parse_override_kind

_SCHEMA = """
CREATE TABLE IF NOT EXISTS evaluations (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ts              TEXT    NOT NULL,
    session_id      TEXT    NOT NULL,
    action_type     TEXT    NOT NULL,
    tool            TEXT,
    target          TEXT,
    params_json     TEXT    NOT NULL,
    category_key    TEXT    NOT NULL,
    policy_level    TEXT    NOT NULL,
    risk_band       TEXT    NOT NULL,
    blocking_fail   INTEGER NOT NULL,
    data_incomplete INTEGER NOT NULL,
    verdict         TEXT    NOT NULL,
    reason          TEXT    NOT NULL
    -- M4: prev_hash TEXT, record_hash TEXT  (hash chain + immutability triggers)
);

CREATE TABLE IF NOT EXISTS gate_results (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    evaluation_id INTEGER NOT NULL REFERENCES evaluations(id),
    gate_name     TEXT    NOT NULL,
    axis          TEXT    NOT NULL,
    passed        INTEGER NOT NULL,
    blocking      INTEGER NOT NULL,
    severity      TEXT    NOT NULL,
    data_complete INTEGER NOT NULL,
    reason        TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS overrides (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ts            TEXT    NOT NULL,
    evaluation_id INTEGER NOT NULL REFERENCES evaluations(id),
    kind          TEXT    NOT NULL,
    operator      TEXT    NOT NULL,
    reason        TEXT    NOT NULL
);
"""


def _utcnow_iso() -> str:
    # Single-shot ledger appends stamp wall-clock. Deterministic replay does not
    # use Store; it takes timestamps from event records so replay reproduces state
    # exactly.
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, db_path: str | Path = "auditgate.db") -> None:
        self.db_path = str(db_path)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def append(self, decision: Decision) -> int:
        """Persist one decision (+ its gate results) and return the evaluation id."""
        a = decision.action
        risk = decision.risk
        cur = self._conn.execute(
            """
            INSERT INTO evaluations (
                ts, session_id, action_type, tool, target, params_json,
                category_key, policy_level, risk_band, blocking_fail,
                data_incomplete, verdict, reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                _utcnow_iso(),
                a.session_id,
                a.type,
                a.tool,
                a.target,
                json.dumps(dict(a.params), sort_keys=True),
                decision.category_key,
                decision.policy_level.value,
                risk.band.value,
                int(risk.blocking_fail),
                int(risk.data_incomplete),
                decision.verdict.value,
                decision.reason,
            ),
        )
        eval_id = int(cur.lastrowid or 0)
        for r in decision.gate_results:
            self._conn.execute(
                """
                INSERT INTO gate_results (
                    evaluation_id, gate_name, axis, passed, blocking,
                    severity, data_complete, reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    eval_id,
                    r.gate_name,
                    r.axis.value,
                    int(r.passed),
                    int(r.blocking),
                    r.severity.value,
                    int(r.data_complete),
                    r.reason,
                ),
            )
        self._conn.commit()
        return eval_id

    def count(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) FROM evaluations").fetchone()
        return int(row[0])

    def latest(self) -> sqlite3.Row | None:
        return self._conn.execute(
            "SELECT * FROM evaluations ORDER BY id DESC LIMIT 1"
        ).fetchone()

    def append_override(
        self,
        evaluation_id: int,
        kind: str | OverrideKind,
        operator: str,
        reason: str,
    ) -> int:
        """Persist one operator override and return its id."""
        parsed_kind = parse_override_kind(kind)
        row = self._conn.execute(
            "SELECT id FROM evaluations WHERE id = ?",
            (evaluation_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"evaluation_id {evaluation_id} does not exist")
        cur = self._conn.execute(
            """
            INSERT INTO overrides (ts, evaluation_id, kind, operator, reason)
            VALUES (?, ?, ?, ?, ?)
            """,
            (_utcnow_iso(), evaluation_id, parsed_kind.value, operator, reason),
        )
        self._conn.commit()
        return int(cur.lastrowid or 0)

    def latest_override(self) -> sqlite3.Row | None:
        return self._conn.execute(
            "SELECT * FROM overrides ORDER BY id DESC LIMIT 1"
        ).fetchone()

    def close(self) -> None:
        self._conn.close()
