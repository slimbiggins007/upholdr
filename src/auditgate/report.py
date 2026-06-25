"""Operator-facing summaries and static HTML report rendering."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from html import escape

from auditgate.config import Policy
from auditgate.replay import replay
from auditgate.store import Store, VerifyResult


@dataclass(frozen=True)
class CategoryRow:
    category: str
    level: str
    clean_count: int
    routine_clean_count: int
    distinct_sessions: int
    overrides: int
    cooldown_remaining: int


@dataclass(frozen=True)
class DecisionRow:
    ts: str
    action_type: str
    tool: str
    target: str
    category: str
    policy_level: str
    verdict: str
    risk_band: str
    reason: str


@dataclass(frozen=True)
class OverrideRow:
    ts: str
    category: str
    kind: str
    operator: str
    reason: str


@dataclass(frozen=True)
class OperatorSnapshot:
    verify: VerifyResult
    evaluation_count: int
    category_count: int
    override_count: int
    verdict_counts: dict[str, int]
    categories: list[CategoryRow]
    decisions: list[DecisionRow]
    overrides: list[OverrideRow]


def build_snapshot(store: Store, policy: Policy) -> OperatorSnapshot:
    """Build one operator snapshot from the persisted ledger via replay."""
    events = store.replay_events()
    result = replay(events, policy)
    verify = store.verify()

    categories = [
        CategoryRow(
            category=category,
            level=stats.level.value,
            clean_count=stats.clean_count,
            routine_clean_count=stats.routine_clean_count,
            distinct_sessions=stats.distinct_sessions,
            overrides=stats.overrides,
            cooldown_remaining=stats.cooldown_remaining,
        )
        for category, stats in result.category_stats.items()
    ]
    categories.sort(key=lambda row: row.category)

    action_events = [
        event
        for event in events
        if event.get("event") != "override"
    ]
    decisions = [
        DecisionRow(
            ts=decision.ts,
            action_type=str(event.get("type", "")),
            tool=str(event.get("tool", "")),
            target=str(event.get("target", "")),
            category=decision.category,
            policy_level=decision.policy_level.value,
            verdict=decision.verdict.value,
            risk_band=decision.risk_band.value,
            reason=decision.reason,
        )
        for decision, event in zip(result.decisions, action_events, strict=True)
    ]

    overrides = [
        OverrideRow(
            ts=str(event.get("ts", "")),
            category=str(event.get("category", "")),
            kind=str(event.get("override_kind", "")),
            operator=str(event.get("operator", "")),
            reason=str(event.get("reason", "")),
        )
        for event in events
        if event.get("event") == "override"
    ]

    verdict_counts = Counter(decision.verdict for decision in decisions)
    return OperatorSnapshot(
        verify=verify,
        evaluation_count=len(decisions),
        category_count=len(categories),
        override_count=len(overrides),
        verdict_counts=dict(sorted(verdict_counts.items())),
        categories=categories,
        decisions=decisions,
        overrides=overrides,
    )


def status_payload(snapshot: OperatorSnapshot) -> dict[str, object]:
    return {
        "evaluations": snapshot.evaluation_count,
        "categories": snapshot.category_count,
        "overrides": snapshot.override_count,
        "verdicts": snapshot.verdict_counts,
        "verify": {
            "ok": snapshot.verify.ok,
            "checked": snapshot.verify.checked,
            "first_bad_seq": snapshot.verify.first_bad_seq,
            "reason": snapshot.verify.reason,
        },
    }


def categories_payload(snapshot: OperatorSnapshot) -> dict[str, object]:
    return {
        "categories": [
            {
                "category": row.category,
                "level": row.level,
                "clean_count": row.clean_count,
                "routine_clean_count": row.routine_clean_count,
                "distinct_sessions": row.distinct_sessions,
                "overrides": row.overrides,
                "cooldown_remaining": row.cooldown_remaining,
            }
            for row in snapshot.categories
        ]
    }


def render_html(snapshot: OperatorSnapshot) -> str:
    verify_status = "intact" if snapshot.verify.ok else "tampered"
    category_rows = "\n".join(_category_tr(row) for row in snapshot.categories)
    visible_decisions = snapshot.decisions[-50:]
    decision_rows = "\n".join(_decision_tr(row) for row in visible_decisions)
    decision_heading = (
        f"Recent Decisions (last {len(visible_decisions)} of "
        f"{snapshot.evaluation_count})"
    )
    override_rows = "\n".join(_override_tr(row) for row in snapshot.overrides)
    if not category_rows:
        category_rows = '<tr><td colspan="7">No categories yet.</td></tr>'
    if not decision_rows:
        decision_rows = '<tr><td colspan="9">No decisions yet.</td></tr>'
    if not override_rows:
        override_rows = '<tr><td colspan="5">No overrides yet.</td></tr>'

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>AuditGate Operator Report</title>
  <style>
    body {{
      color: #172026;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      line-height: 1.45;
      margin: 32px;
    }}
    h1, h2 {{ line-height: 1.15; margin: 0 0 12px; }}
    h2 {{ margin-top: 32px; }}
    .summary {{
      display: grid;
      gap: 12px;
      grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      margin: 20px 0 28px;
    }}
    .metric {{
      border: 1px solid #d8dee4;
      border-radius: 6px;
      padding: 12px;
    }}
    .label {{ color: #59636e; font-size: 12px; text-transform: uppercase; }}
    .value {{ font-size: 24px; font-weight: 650; margin-top: 4px; }}
    table {{ border-collapse: collapse; margin-top: 12px; width: 100%; }}
    th, td {{ border-bottom: 1px solid #d8dee4; padding: 8px; text-align: left; }}
    th {{ background: #f6f8fa; color: #36414c; font-size: 13px; }}
    code {{ background: #f6f8fa; border-radius: 4px; padding: 2px 4px; }}
  </style>
</head>
<body>
  <h1>AuditGate Operator Report</h1>
  <div class="summary">
    {_metric("Ledger", verify_status)}
    {_metric("Evaluations", snapshot.evaluation_count)}
    {_metric("Categories", snapshot.category_count)}
    {_metric("Overrides", snapshot.override_count)}
  </div>

  <h2>Verdict Distribution</h2>
  <p>{_h(snapshot.verdict_counts)}</p>

  <h2>Categories</h2>
  <table>
    <thead>
      <tr>
        <th>Category</th>
        <th>Level</th>
        <th>Clean</th>
        <th>Routine Clean</th>
        <th>Sessions</th>
        <th>Overrides</th>
        <th>Cooldown</th>
      </tr>
    </thead>
    <tbody>
      {category_rows}
    </tbody>
  </table>

  <h2>{_h(decision_heading)}</h2>
  <table>
    <thead>
      <tr>
        <th>Timestamp</th>
        <th>Type</th>
        <th>Tool</th>
        <th>Target</th>
        <th>Category</th>
        <th>Level</th>
        <th>Verdict</th>
        <th>Risk</th>
        <th>Reason</th>
      </tr>
    </thead>
    <tbody>
      {decision_rows}
    </tbody>
  </table>

  <h2>Overrides</h2>
  <table>
    <thead>
      <tr>
        <th>Timestamp</th>
        <th>Category</th>
        <th>Kind</th>
        <th>Operator</th>
        <th>Reason</th>
      </tr>
    </thead>
    <tbody>
      {override_rows}
    </tbody>
  </table>
</body>
</html>
"""


def _category_tr(row: CategoryRow) -> str:
    return (
        "<tr>"
        f"<td><code>{_h(row.category)}</code></td>"
        f"<td>{_h(row.level)}</td>"
        f"<td>{row.clean_count}</td>"
        f"<td>{row.routine_clean_count}</td>"
        f"<td>{row.distinct_sessions}</td>"
        f"<td>{row.overrides}</td>"
        f"<td>{row.cooldown_remaining}</td>"
        "</tr>"
    )


def _decision_tr(row: DecisionRow) -> str:
    return (
        "<tr>"
        f"<td>{_h(row.ts)}</td>"
        f"<td>{_h(row.action_type)}</td>"
        f"<td>{_h(row.tool)}</td>"
        f"<td>{_h(row.target)}</td>"
        f"<td><code>{_h(row.category)}</code></td>"
        f"<td>{_h(row.policy_level)}</td>"
        f"<td>{_h(row.verdict)}</td>"
        f"<td>{_h(row.risk_band)}</td>"
        f"<td>{_h(row.reason)}</td>"
        "</tr>"
    )


def _override_tr(row: OverrideRow) -> str:
    return (
        "<tr>"
        f"<td>{_h(row.ts)}</td>"
        f"<td><code>{_h(row.category)}</code></td>"
        f"<td>{_h(row.kind)}</td>"
        f"<td>{_h(row.operator)}</td>"
        f"<td>{_h(row.reason)}</td>"
        "</tr>"
    )


def _metric(label: str, value: object) -> str:
    return (
        '<div class="metric">'
        f'<div class="label">{_h(label)}</div>'
        f'<div class="value">{_h(value)}</div>'
        "</div>"
    )


def _h(value: object) -> str:
    return escape(str(value), quote=True)
