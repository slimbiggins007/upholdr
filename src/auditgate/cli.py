"""AuditGate CLI.

Implemented:
  auditgate evaluate   ingest a single action and append one decision row
  auditgate override   record operator feedback for a ledger decision
  auditgate replay     deterministic replay over an action log
  auditgate verify     validate the ledger hash chain
  auditgate status     M6  per-category ladder state
  auditgate categories M6  derived category levels
  auditgate report     M6  static HTML operator report
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any

import typer

from auditgate.action import Action
from auditgate.config import load_policy
from auditgate.governor import Governor
from auditgate.override import OverrideKind
from auditgate.packs.access_data import default_gates
from auditgate.replay import ReplayResult
from auditgate.replay import replay as run_replay
from auditgate.report import (
    OperatorSnapshot,
    build_snapshot,
    categories_payload,
    render_html,
    status_payload,
)
from auditgate.store import Store

app = typer.Typer(
    add_completion=False,
    help=(
        "AuditGate — govern risky agent tool calls. "
        "AuditGate governs tool calls; it never connects to SaaS systems."
    ),
)

# Repo-relative sample files, used as defaults when running from a checkout.
_REPO_ROOT = Path(__file__).resolve().parents[2]
_SAMPLE_ACTIONS = _REPO_ROOT / "examples" / "access_actions.jsonl"
_SAMPLE_POLICY = _REPO_ROOT / "examples" / "policies" / "access_data.policy.yaml"
_DEFAULT_DB = Path("auditgate.db")

# Fallback if the sample files are not on disk (e.g. installed as a wheel).
_BUILTIN_ACTION: dict[str, Any] = {
    "type": "read.revenue_summary",
    "tool": "google_sheets.read",
    "target": "Sheet:Q2 Revenue",
    "params": {"range": "A1:D50"},
    "session_id": "demo",
}


def _resolve_action(action_json: str | None, file: Path | None) -> dict[str, Any]:
    if action_json:
        return json.loads(action_json)
    src = file or (_SAMPLE_ACTIONS if _SAMPLE_ACTIONS.exists() else None)
    if src is not None:
        for line in Path(src).read_text().splitlines():
            line = line.strip()
            if line:
                return json.loads(line)  # first non-empty line; use `replay` for the full log.
    return dict(_BUILTIN_ACTION)


def _resolve_policy(policy: Path | None) -> Path | None:
    if policy:
        return policy
    return _SAMPLE_POLICY if _SAMPLE_POLICY.exists() else None


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line:
            raw = json.loads(line)
            if not isinstance(raw, dict):
                raise typer.BadParameter(f"expected JSON object per line in {path}")
            events.append(raw)
    return events


def _replay_payload(result: ReplayResult) -> dict[str, Any]:
    return {
        "decisions": [
            {
                "ts": d.ts,
                "category": d.category,
                "policy_level": d.policy_level.value,
                "verdict": d.verdict.value,
                "risk_band": d.risk_band.value,
                "reason": d.reason,
            }
            for d in result.decisions
        ],
        "final_levels": {cat: level.value for cat, level in result.final_levels.items()},
    }


def _snapshot_for(db: Path, policy: Path | None) -> OperatorSnapshot:
    store = Store(db)
    try:
        return build_snapshot(store, load_policy(_resolve_policy(policy)))
    finally:
        store.close()


@app.callback()
def _main() -> None:
    """AuditGate — govern risky agent tool calls (it never connects to SaaS systems)."""
    # Present so commands stay named subcommands.


@app.command()
def evaluate(
    action_json: Annotated[
        str | None, typer.Option("--action", help="Action as a JSON object (overrides --file).")
    ] = None,
    file: Annotated[
        Path | None, typer.Option("--file", help="JSONL file; first line is used (replay is M2).")
    ] = None,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="policy.yaml with the tool registry.")
    ] = None,
    db: Annotated[Path, typer.Option("--db", help="SQLite ledger path.")] = _DEFAULT_DB,
) -> None:
    """Ingest a single action, evaluate it, and append one decision row to the ledger."""
    raw = _resolve_action(action_json, file)
    gov = Governor(
        gates=default_gates(),
        store=Store(db),
        policy=load_policy(_resolve_policy(policy)),
    )
    decision = gov.evaluate(Action.from_dict(raw))
    gov.store.close()

    typer.echo(
        json.dumps(
            {
                "verdict": decision.verdict.value,
                "category": decision.category_key,
                "policy_level": decision.policy_level.value,
                "risk_band": decision.risk.band.value,
                "blocking_fail": decision.risk.blocking_fail,
                "data_incomplete": decision.risk.data_incomplete,
                "reason": decision.reason,
                "evaluation_id": decision.evaluation_id,
                "ledger": str(db),
            },
            indent=2,
        )
    )


@app.command()
def override(
    evaluation_id: Annotated[int, typer.Argument(help="Evaluation id to override.")],
    kind: Annotated[OverrideKind, typer.Option("--kind", help="approve, reject, or reverse.")],
    operator: Annotated[str, typer.Option("--operator", help="Operator recording feedback.")],
    reason: Annotated[str, typer.Option("--reason", help="Why this override was recorded.")],
    db: Annotated[Path, typer.Option("--db", help="SQLite ledger path.")] = _DEFAULT_DB,
) -> None:
    """Record operator feedback for a prior evaluation."""
    store = Store(db)
    override_id = store.append_override(evaluation_id, kind, operator, reason)
    store.close()
    typer.echo(
        json.dumps(
            {
                "override_id": override_id,
                "evaluation_id": evaluation_id,
                "kind": kind.value,
                "operator": operator,
                "reason": reason,
                "ledger": str(db),
            },
            indent=2,
        )
    )


@app.command()
def replay(
    file: Annotated[
        Path, typer.Argument(help="JSONL action log to replay deterministically.")
    ] = _SAMPLE_ACTIONS,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="policy.yaml with the tool registry.")
    ] = None,
    db: Annotated[
        Path | None,
        typer.Option("--db", help="Replay persisted evaluations + overrides from a SQLite ledger."),
    ] = None,
) -> None:
    """Replay an ordered JSONL log or persisted SQLite ledger."""
    if db is not None:
        store = Store(db)
        events = store.replay_events()
        store.close()
    else:
        events = _load_jsonl(file)
    result = run_replay(events, load_policy(_resolve_policy(policy)))
    typer.echo(json.dumps(_replay_payload(result), indent=2))


@app.command()
def verify(
    db: Annotated[Path, typer.Option("--db", help="SQLite ledger path.")] = _DEFAULT_DB,
) -> None:
    """Verify the SQLite ledger hash chain."""
    store = Store(db)
    result = store.verify()
    store.close()
    typer.echo(
        json.dumps(
            {
                "ok": result.ok,
                "checked": result.checked,
                "first_bad_seq": result.first_bad_seq,
                "reason": result.reason,
                "ledger": str(db),
            },
            indent=2,
        )
    )
    if not result.ok:
        raise typer.Exit(1)


@app.command()
def status(
    db: Annotated[Path, typer.Option("--db", help="SQLite ledger path.")] = _DEFAULT_DB,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="policy.yaml with ladder thresholds.")
    ] = None,
) -> None:
    """Summarize ledger health and replay-derived category counts."""
    snapshot = _snapshot_for(db, policy)
    typer.echo(json.dumps(status_payload(snapshot), indent=2))


@app.command()
def categories(
    db: Annotated[Path, typer.Option("--db", help="SQLite ledger path.")] = _DEFAULT_DB,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="policy.yaml with ladder thresholds.")
    ] = None,
) -> None:
    """Show replay-derived category ladder state."""
    snapshot = _snapshot_for(db, policy)
    typer.echo(json.dumps(categories_payload(snapshot), indent=2))


@app.command()
def report(
    out: Annotated[Path, typer.Option("--out", help="Static HTML report path.")],
    db: Annotated[Path, typer.Option("--db", help="SQLite ledger path.")] = _DEFAULT_DB,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="policy.yaml with ladder thresholds.")
    ] = None,
) -> None:
    """Write a static HTML operator report."""
    snapshot = _snapshot_for(db, policy)
    out.write_text(render_html(snapshot), encoding="utf-8")
    typer.echo(json.dumps({"out": str(out), **status_payload(snapshot)}, indent=2))


if __name__ == "__main__":
    app()
