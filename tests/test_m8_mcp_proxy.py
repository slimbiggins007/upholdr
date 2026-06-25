"""M8 MCP-proxy core contract.

These tests avoid the optional MCP SDK and pin the pure behavior underneath it:
map tool calls to Actions, govern them, and only forward when the verdict is
`executed_auto`.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from auditgate.config import load_policy
from auditgate.governor import Governor
from auditgate.mcp.proxy import GovernedToolProxy, action_from_tool_call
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


def _policy(tmp_path: Path) -> Path:
    p = tmp_path / "policy.yaml"
    p.write_text(yaml.safe_dump({"tools": _SAFE_TOOL, "ladder": _TINY_LADDER}, sort_keys=False))
    return p


def test_action_from_tool_call_preserves_target_and_params() -> None:
    action = action_from_tool_call(
        "safe.read",
        {"target": "dataset:metrics", "limit": 10},
        action_type="read.metrics",
        session_id="session-1",
    )

    assert action.type == "read.metrics"
    assert action.tool == "safe.read"
    assert action.target == "dataset:metrics"
    assert action.params == {"target": "dataset:metrics", "limit": 10}
    assert action.session_id == "session-1"


def test_proxy_does_not_forward_before_auto(tmp_path: Path) -> None:
    policy = load_policy(_policy(tmp_path))
    gov = Governor.for_policy(store=Store(tmp_path / "auditgate.db"), policy=policy)
    forwarded: list[tuple[str, dict[str, Any]]] = []

    def forwarder(name: str, args: Mapping[str, Any]) -> dict[str, bool]:
        forwarded.append((name, dict(args)))
        return {"ok": True}

    proxy = GovernedToolProxy(gov, forwarder)
    response = proxy.call_tool(
        "safe.read",
        {"target": "dataset:metrics"},
        action_type="read.metrics",
    )

    assert response.status == "logged"
    assert forwarded == []
    gov.store.close()


def test_proxy_forwards_after_auto_but_holds_novel(tmp_path: Path) -> None:
    policy = load_policy(_policy(tmp_path))
    gov = Governor.for_policy(store=Store(tmp_path / "auditgate.db"), policy=policy)
    forwarded: list[tuple[str, dict[str, Any]]] = []

    def forwarder(name: str, args: Mapping[str, Any]) -> dict[str, bool]:
        forwarded.append((name, dict(args)))
        return {"ok": True}

    proxy = GovernedToolProxy(gov, forwarder)

    for _ in range(6):
        familiar = proxy.call_tool(
            "safe.read",
            {"target": "dataset:metrics"},
            action_type="read.metrics",
        )
    novel = proxy.call_tool(
        "safe.read",
        {"target": "dataset:novel"},
        action_type="read.metrics",
    )

    assert familiar.status == "forwarded"
    assert familiar.result == {"ok": True}
    assert novel.status == "approval_required"
    assert len(forwarded) == 2
    gov.store.close()
