"""AuditGate CLI — M1.

Implemented:
  auditgate evaluate   ingest a single action and append one decision row

Reserved (see docs/ROADMAP.md):
  auditgate replay     M2  deterministic replay over an action log
  auditgate status     M2  per-category ladder state
  auditgate verify     M4  validate the hash chain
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
from auditgate.packs.access_data import default_gates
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
                return json.loads(line)  # first non-empty line (full replay is M2)
    return dict(_BUILTIN_ACTION)


def _resolve_policy(policy: Path | None) -> Path | None:
    if policy:
        return policy
    return _SAMPLE_POLICY if _SAMPLE_POLICY.exists() else None


@app.callback()
def _main() -> None:
    """AuditGate — govern risky agent tool calls (it never connects to SaaS systems)."""
    # Present so the single M1 command stays a named subcommand; M2+ adds more.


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


if __name__ == "__main__":
    app()
