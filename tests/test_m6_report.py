"""M6 contract (RED until the operator surface lands) — status / categories / report.

Pins BEHAVIOR: the new CLI commands exist, exit 0, and surface the ledger's
DERIVED ladder state (the same state `auditgate replay` produces — single source of
truth); `report` writes a static HTML file containing the categories and their
levels. Layout and wording are the implementer's choice — these assert the data is
present, not how it looks.

Red today because `status` / `categories` / `report` are not registered commands
yet, so invoking them exits non-zero.
"""

from pathlib import Path

import yaml
from typer.testing import CliRunner

from auditgate.action import Action
from auditgate.cli import app
from auditgate.config import load_policy
from auditgate.governor import Governor
from auditgate.packs.access_data import default_gates
from auditgate.store import Store

runner = CliRunner()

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


def _policy(tmp_path: Path) -> Path:
    p = tmp_path / "policy.yaml"
    p.write_text(yaml.safe_dump({"tools": _SAFE_TOOL, "ladder": _TINY_LADDER}, sort_keys=False))
    return p


def _seed(db: Path, policy_path: Path, n: int) -> None:
    store = Store(db)
    gov = Governor(default_gates(), store, load_policy(policy_path))
    for _ in range(n):
        gov.evaluate(Action(type="read.metrics", tool="safe.read", target="dataset:metrics"))
    store.close()


def test_status_summarizes_ledger(tmp_path: Path) -> None:
    db = tmp_path / "auditgate.db"
    pol = _policy(tmp_path)
    _seed(db, pol, n=5)

    result = runner.invoke(app, ["status", "--db", str(db), "--policy", str(pol)])

    assert result.exit_code == 0, result.stdout
    assert "5" in result.stdout, "status should report the 5 recorded evaluations"


def test_categories_shows_derived_level(tmp_path: Path) -> None:
    db = tmp_path / "auditgate.db"
    pol = _policy(tmp_path)
    _seed(db, pol, n=8)  # drives read.metrics:safe.read to auto

    result = runner.invoke(app, ["categories", "--db", str(db), "--policy", str(pol)])

    assert result.exit_code == 0, result.stdout
    assert "read.metrics:safe.read" in result.stdout
    assert "auto" in result.stdout, "categories should show the derived ladder level"


def test_report_writes_static_html_with_derived_state(tmp_path: Path) -> None:
    db = tmp_path / "auditgate.db"
    pol = _policy(tmp_path)
    _seed(db, pol, n=8)
    out = tmp_path / "report.html"

    result = runner.invoke(
        app, ["report", "--db", str(db), "--policy", str(pol), "--out", str(out)]
    )

    assert result.exit_code == 0, result.stdout
    assert out.exists(), "report should write the --out file"
    html = out.read_text().lower()
    assert "<html" in html, "report should be an HTML document"
    assert "read.metrics:safe.read" in html, "report should list the category"
    assert "auto" in html, "report should show the derived level"
    assert "last 8 of 8" in html, "report should disclose recent-decision truncation"


def test_report_escapes_rendered_ledger_strings(tmp_path: Path) -> None:
    db = tmp_path / "auditgate.db"
    pol = _policy(tmp_path)
    store = Store(db)
    gov = Governor(default_gates(), store, load_policy(pol))
    decision = gov.evaluate(
        Action(
            type="read.metrics",
            tool="safe.read",
            target="<script>alert(1)</script>",
        )
    )
    gov.override(
        decision.evaluation_id,
        kind="reject",
        operator="alice<script>",
        reason="<b>bad range</b>",
    )
    store.close()
    out = tmp_path / "report.html"

    result = runner.invoke(
        app, ["report", "--db", str(db), "--policy", str(pol), "--out", str(out)]
    )

    assert result.exit_code == 0, result.stdout
    html = out.read_text()
    assert "<script>alert(1)</script>" not in html
    assert "<b>bad range</b>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "&lt;b&gt;bad range&lt;/b&gt;" in html
