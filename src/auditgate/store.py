"""SQLite audit store with M4 tamper-evident sealing.

The ledger is append-only by SQLite trigger and sealed with a SHA-256 hash chain
across evaluations and overrides in one monotonic sequence.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from auditgate.decision import Decision
from auditgate.override import OverrideKind, parse_override_kind

_SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger_seq (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    next_seq INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS evaluations (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    seq             INTEGER UNIQUE,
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
    reason          TEXT    NOT NULL,
    prev_hash       TEXT,
    record_hash     TEXT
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
    seq           INTEGER UNIQUE,
    ts            TEXT    NOT NULL,
    evaluation_id INTEGER NOT NULL REFERENCES evaluations(id),
    kind          TEXT    NOT NULL,
    operator      TEXT    NOT NULL,
    reason        TEXT    NOT NULL,
    prev_hash     TEXT,
    record_hash   TEXT
);

DROP TRIGGER IF EXISTS evaluations_no_update;
DROP TRIGGER IF EXISTS evaluations_no_delete;
DROP TRIGGER IF EXISTS gate_results_no_update;
DROP TRIGGER IF EXISTS gate_results_no_delete;
DROP TRIGGER IF EXISTS overrides_no_update;
DROP TRIGGER IF EXISTS overrides_no_delete;

CREATE TRIGGER IF NOT EXISTS evaluations_no_update
BEFORE UPDATE ON evaluations
WHEN OLD.record_hash IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'auditgate ledger is append-only');
END;

CREATE TRIGGER IF NOT EXISTS evaluations_no_delete
BEFORE DELETE ON evaluations
BEGIN
    SELECT RAISE(ABORT, 'auditgate ledger is append-only');
END;

CREATE TRIGGER IF NOT EXISTS gate_results_no_update
BEFORE UPDATE ON gate_results
BEGIN
    SELECT RAISE(ABORT, 'auditgate ledger is append-only');
END;

CREATE TRIGGER IF NOT EXISTS gate_results_no_delete
BEFORE DELETE ON gate_results
BEGIN
    SELECT RAISE(ABORT, 'auditgate ledger is append-only');
END;

CREATE TRIGGER IF NOT EXISTS overrides_no_update
BEFORE UPDATE ON overrides
WHEN OLD.record_hash IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'auditgate ledger is append-only');
END;

CREATE TRIGGER IF NOT EXISTS overrides_no_delete
BEFORE DELETE ON overrides
BEGIN
    SELECT RAISE(ABORT, 'auditgate ledger is append-only');
END;
"""


GENESIS_HASH = "0" * 64


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    checked: int
    first_bad_seq: int | None = None
    reason: str = ""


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
        self._conn.execute(
            "INSERT OR IGNORE INTO ledger_seq (id, next_seq) VALUES (1, 1)"
        )
        self._conn.commit()

    def append(self, decision: Decision) -> int:
        """Persist one decision (+ its gate results) and return the evaluation id."""
        a = decision.action
        risk = decision.risk
        seq = self._next_seq()
        prev_hash = self._latest_hash()
        params_json = json.dumps(dict(a.params), sort_keys=True)
        ts = _utcnow_iso()
        cur = self._conn.execute(
            """
            INSERT INTO evaluations (
                seq, ts, session_id, action_type, tool, target, params_json,
                category_key, policy_level, risk_band, blocking_fail,
                data_incomplete, verdict, reason, prev_hash, record_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                seq,
                ts,
                a.session_id,
                a.type,
                a.tool,
                a.target,
                params_json,
                decision.category_key,
                decision.policy_level.value,
                risk.band.value,
                int(risk.blocking_fail),
                int(risk.data_incomplete),
                decision.verdict.value,
                decision.reason,
                prev_hash,
                None,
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
        record_hash = self._hash_record(
            "evaluation",
            {
                "id": eval_id,
                "seq": seq,
                "ts": ts,
                "session_id": a.session_id,
                "action_type": a.type,
                "tool": a.tool,
                "target": a.target,
                "params_json": params_json,
                "category_key": decision.category_key,
                "policy_level": decision.policy_level.value,
                "risk_band": risk.band.value,
                "blocking_fail": int(risk.blocking_fail),
                "data_incomplete": int(risk.data_incomplete),
                "verdict": decision.verdict.value,
                "reason": decision.reason,
                "gate_results": self._gate_results_for(eval_id),
            },
            prev_hash,
        )
        self._conn.execute(
            "UPDATE evaluations SET record_hash = ? WHERE id = ?",
            (record_hash, eval_id),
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
        seq = self._next_seq()
        prev_hash = self._latest_hash()
        ts = _utcnow_iso()
        cur = self._conn.execute(
            """
            INSERT INTO overrides (
                seq, ts, evaluation_id, kind, operator, reason, prev_hash, record_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                seq,
                ts,
                evaluation_id,
                parsed_kind.value,
                operator,
                reason,
                prev_hash,
                None,
            ),
        )
        override_id = int(cur.lastrowid or 0)
        record_hash = self._hash_record(
            "override",
            {
                "id": override_id,
                "seq": seq,
                "ts": ts,
                "evaluation_id": evaluation_id,
                "kind": parsed_kind.value,
                "operator": operator,
                "reason": reason,
            },
            prev_hash,
        )
        self._conn.execute(
            "UPDATE overrides SET record_hash = ? WHERE id = ?",
            (record_hash, override_id),
        )
        self._conn.commit()
        return override_id

    def latest_override(self) -> sqlite3.Row | None:
        return self._conn.execute(
            "SELECT * FROM overrides ORDER BY id DESC LIMIT 1"
        ).fetchone()

    def replay_events(self) -> list[dict[str, object]]:
        """Export persisted evaluations + overrides as a deterministic replay log.

        M3/M4 keep ``replay`` pure: it consumes event dictionaries and does not
        read SQLite directly. This method is the bridge from the persisted ledger
        to that pure replay input. The sequence is deterministic: events are
        ordered by the shared monotonic ledger sequence.
        """
        rows = self._conn.execute(
            """
            SELECT
                'action' AS event_kind,
                e.seq AS seq,
                e.ts AS ts,
                e.id AS event_id,
                e.action_type AS action_type,
                e.tool AS tool,
                e.target AS target,
                e.params_json AS params_json,
                e.session_id AS session_id,
                e.category_key AS category_key,
                NULL AS override_kind,
                NULL AS operator,
                NULL AS override_reason
            FROM evaluations e
            UNION ALL
            SELECT
                'override' AS event_kind,
                o.seq AS seq,
                o.ts AS ts,
                o.id AS event_id,
                e.action_type AS action_type,
                e.tool AS tool,
                e.target AS target,
                e.params_json AS params_json,
                e.session_id AS session_id,
                e.category_key AS category_key,
                o.kind AS override_kind,
                o.operator AS operator,
                o.reason AS override_reason
            FROM overrides o
            JOIN evaluations e ON e.id = o.evaluation_id
            ORDER BY seq
            """
        ).fetchall()

        events: list[dict[str, object]] = []
        for row in rows:
            if row["event_kind"] == "override":
                events.append(
                    {
                        "event": "override",
                        "seq": row["seq"],
                        "ts": row["ts"],
                        "category": row["category_key"],
                        "override_kind": row["override_kind"],
                        "operator": row["operator"],
                        "reason": row["override_reason"],
                    }
                )
                continue
            params = json.loads(str(row["params_json"]))
            events.append(
                {
                    "seq": row["seq"],
                    "ts": row["ts"],
                    "type": row["action_type"],
                    "tool": row["tool"],
                    "target": row["target"],
                    "params": params,
                    "session_id": row["session_id"],
                }
            )
        return events

    def verify(self) -> VerifyResult:
        """Recompute the hash chain from genesis and report whether it is intact."""
        prev_hash = GENESIS_HASH
        checked = 0
        for row in self._chain_rows():
            checked += 1
            if row["seq"] != checked:
                return VerifyResult(
                    ok=False,
                    checked=checked - 1,
                    first_bad_seq=int(row["seq"]),
                    reason=f"expected seq {checked}, found {row['seq']}",
                )
            if row["prev_hash"] != prev_hash:
                return VerifyResult(
                    ok=False,
                    checked=checked - 1,
                    first_bad_seq=int(row["seq"]),
                    reason="prev_hash mismatch",
                )
            expected = self._expected_hash_for_chain_row(row, prev_hash)
            if row["record_hash"] != expected:
                return VerifyResult(
                    ok=False,
                    checked=checked - 1,
                    first_bad_seq=int(row["seq"]),
                    reason="record_hash mismatch",
                )
            prev_hash = expected

        next_seq_row = self._conn.execute(
            "SELECT next_seq FROM ledger_seq WHERE id = 1"
        ).fetchone()
        expected_next = checked + 1
        actual_next = int(next_seq_row["next_seq"]) if next_seq_row is not None else 0
        if actual_next != expected_next:
            return VerifyResult(
                ok=False,
                checked=checked,
                first_bad_seq=expected_next,
                reason=f"next_seq mismatch: expected {expected_next}, found {actual_next}",
            )
        return VerifyResult(ok=True, checked=checked)

    def _next_seq(self) -> int:
        row = self._conn.execute(
            "SELECT next_seq FROM ledger_seq WHERE id = 1"
        ).fetchone()
        if row is None:
            self._conn.execute(
                "INSERT INTO ledger_seq (id, next_seq) VALUES (1, 1)"
            )
            seq = 1
        else:
            seq = int(row["next_seq"])
        self._conn.execute(
            "UPDATE ledger_seq SET next_seq = ? WHERE id = 1",
            (seq + 1,),
        )
        return seq

    def _latest_hash(self) -> str:
        row = self._conn.execute(
            """
            SELECT record_hash FROM (
                SELECT seq, record_hash FROM evaluations WHERE record_hash IS NOT NULL
                UNION ALL
                SELECT seq, record_hash FROM overrides WHERE record_hash IS NOT NULL
            )
            ORDER BY seq DESC
            LIMIT 1
            """
        ).fetchone()
        if row is None:
            return GENESIS_HASH
        return str(row["record_hash"])

    def _chain_rows(self) -> list[sqlite3.Row]:
        return self._conn.execute(
            """
            SELECT * FROM (
                SELECT
                    'evaluation' AS record_type,
                    e.id AS id,
                    e.seq AS seq,
                    e.ts AS ts,
                    e.session_id AS session_id,
                    e.action_type AS action_type,
                    e.tool AS tool,
                    e.target AS target,
                    e.params_json AS params_json,
                    e.category_key AS category_key,
                    e.policy_level AS policy_level,
                    e.risk_band AS risk_band,
                    e.blocking_fail AS blocking_fail,
                    e.data_incomplete AS data_incomplete,
                    e.verdict AS verdict,
                    e.reason AS reason,
                    e.prev_hash AS prev_hash,
                    e.record_hash AS record_hash,
                    NULL AS evaluation_id,
                    NULL AS kind,
                    NULL AS operator
                FROM evaluations e
                UNION ALL
                SELECT
                    'override' AS record_type,
                    o.id AS id,
                    o.seq AS seq,
                    o.ts AS ts,
                    NULL AS session_id,
                    NULL AS action_type,
                    NULL AS tool,
                    NULL AS target,
                    NULL AS params_json,
                    NULL AS category_key,
                    NULL AS policy_level,
                    NULL AS risk_band,
                    NULL AS blocking_fail,
                    NULL AS data_incomplete,
                    NULL AS verdict,
                    o.reason AS reason,
                    o.prev_hash AS prev_hash,
                    o.record_hash AS record_hash,
                    o.evaluation_id AS evaluation_id,
                    o.kind AS kind,
                    o.operator AS operator
                FROM overrides o
            )
            ORDER BY seq
            """
        ).fetchall()

    def _expected_hash_for_chain_row(self, row: sqlite3.Row, prev_hash: str) -> str:
        if row["record_type"] == "evaluation":
            return self._hash_record(
                "evaluation",
                {
                    "id": row["id"],
                    "seq": row["seq"],
                    "ts": row["ts"],
                    "session_id": row["session_id"],
                    "action_type": row["action_type"],
                    "tool": row["tool"],
                    "target": row["target"],
                    "params_json": row["params_json"],
                    "category_key": row["category_key"],
                    "policy_level": row["policy_level"],
                    "risk_band": row["risk_band"],
                    "blocking_fail": row["blocking_fail"],
                    "data_incomplete": row["data_incomplete"],
                    "verdict": row["verdict"],
                    "reason": row["reason"],
                    "gate_results": self._gate_results_for(int(row["id"])),
                },
                prev_hash,
            )
        return self._hash_record(
            "override",
            {
                "id": row["id"],
                "seq": row["seq"],
                "ts": row["ts"],
                "evaluation_id": row["evaluation_id"],
                "kind": row["kind"],
                "operator": row["operator"],
                "reason": row["reason"],
            },
            prev_hash,
        )

    def _gate_results_for(self, evaluation_id: int) -> list[dict[str, object]]:
        rows = self._conn.execute(
            """
            SELECT
                gate_name, axis, passed, blocking, severity, data_complete, reason
            FROM gate_results
            WHERE evaluation_id = ?
            ORDER BY id
            """,
            (evaluation_id,),
        ).fetchall()
        return [
            {
                "gate_name": r["gate_name"],
                "axis": r["axis"],
                "passed": r["passed"],
                "blocking": r["blocking"],
                "severity": r["severity"],
                "data_complete": r["data_complete"],
                "reason": r["reason"],
            }
            for r in rows
        ]

    def _hash_record(
        self,
        record_type: str,
        payload: dict[str, Any],
        prev_hash: str,
    ) -> str:
        canonical = {
            "record_type": record_type,
            "payload": payload,
            "prev_hash": prev_hash,
        }
        encoded = json.dumps(
            canonical,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def close(self) -> None:
        self._conn.close()
