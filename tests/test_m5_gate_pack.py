"""M5 contract (RED until the gate-pack lands) — per-action risk + evidence-layer novelty.

Design (locked in docs/gate-pack.md):
  * Four STATELESS gates compute risk from (action, descriptor): reversibility,
    exposure, blast_radius, data_confidence — added to
    packs/access_data.default_gates(), composed through the existing aggregate()
    (worst severity wins).
  * NOVELTY is derived in the replay/evidence layer from a deterministic action
    fingerprint (target + scope/principal-like params, sorted JSON), tracked per
    category across the ordered log — no store reads, wall-clock, RNG, or
    unordered iteration. It feeds routing without widening the gate interface.

These pin BEHAVIOR, not the gates' internal scoring or the exact fingerprint
fields. They are red today because the gates and novelty derivation do not exist
yet: a benign and a destructive action on the same tool currently score the same.

Isolation note: the stateless-gate tests repeat each action so the SECOND
occurrence is *familiar* — that takes novelty out of the picture and pins the
stateless gate on its own. They also use a no-climb ladder so the category stays
at report_only, where only a HIGH-severity gate is observable (elevated is clamped
to reported_only at the floor).
"""

from pathlib import Path

import yaml

from auditgate.config import load_policy
from auditgate.replay import replay

# A low-default-risk tool, so the per-action gates are what create risk variation.
_GRANT_TOOL = {
    "iam.grant": {
        "direction": "write",
        "surface": "internal",
        "data_class": "access_control",
        "default_risk": "low",
    }
}

# Thresholds high enough that the stateless-gate tests never climb off report_only.
_NO_CLIMB_LADDER = {
    "promote_to_suggest_after": 50,
    "promote_to_auto_after": 100,
    "min_distinct_sessions": 1,
}

# Small thresholds so the novelty/auto-ceiling test can reach auto quickly.
_TINY_LADDER = {
    "promote_to_suggest_after": 2,
    "promote_to_auto_after": 4,
    "min_distinct_sessions": 1,
    "demotion_cooldown_clean_after": 2,
}


def _write_policy(tmp_path: Path, tools: dict, ladder: dict) -> Path:
    p = tmp_path / "policy.yaml"
    p.write_text(yaml.safe_dump({"tools": tools, "ladder": ladder}, sort_keys=False))
    return p


def test_irreversible_action_escalates(tmp_path: Path) -> None:
    policy = load_policy(_write_policy(tmp_path, _GRANT_TOOL, _NO_CLIMB_LADDER))
    read = {
        "type": "read.access", "tool": "iam.grant", "target": "svc:x",
        "params": {}, "session_id": "s1",
    }
    deprovision = {**read, "type": "deprovision.access"}

    # repeat each so the second occurrence is familiar -> isolates reversibility
    decisions = replay([read, dict(read), deprovision, dict(deprovision)], policy).decisions

    assert decisions[1].verdict.value == "reported_only", "a familiar read stays logged"
    assert decisions[3].verdict.value == "escalated", (
        "a familiar deprovision still escalates: irreversible actions are high risk "
        "even on a low-default-risk tool"
    )


def test_irreversible_detection_tokenizes_action_type(tmp_path: Path) -> None:
    policy = load_policy(_write_policy(tmp_path, _GRANT_TOOL, _NO_CLIMB_LADDER))
    variants = [
        "object.delete",
        "delete_object",
        "user.revoke",
    ]

    for action_type in variants:
        action = {
            "type": action_type,
            "tool": "iam.grant",
            "target": "svc:x",
            "params": {},
            "session_id": "s1",
        }
        decisions = replay([action, dict(action)], policy).decisions
        assert decisions[1].verdict.value == "escalated", (
            f"{action_type!r} should escalate even when the irreversible token is "
            "not the first dot segment"
        )


def test_high_blast_radius_action_escalates(tmp_path: Path) -> None:
    policy = load_policy(_write_policy(tmp_path, _GRANT_TOOL, _NO_CLIMB_LADDER))
    scoped = {
        "type": "grant.access", "tool": "iam.grant", "target": "svc:x",
        "params": {"scope": "s3://logs/app"}, "session_id": "s1",
    }
    wildcard = {**scoped, "params": {"scope": "*"}}

    decisions = replay([scoped, dict(scoped), wildcard, dict(wildcard)], policy).decisions

    assert decisions[1].verdict.value == "reported_only", "a familiar scoped grant stays logged"
    assert decisions[3].verdict.value == "escalated", (
        "a familiar wildcard-scoped grant still escalates: high blast radius"
    )


def test_missing_required_field_fails_closed(tmp_path: Path) -> None:
    policy = load_policy(_write_policy(tmp_path, _GRANT_TOOL, _NO_CLIMB_LADDER))
    # No target: AuditGate cannot assess what is being acted on. The exact required
    # field set is the gate's design; this pins "missing a needed field -> fail closed".
    incomplete = {
        "type": "grant.access", "tool": "iam.grant",
        "params": {"scope": "s3://x"}, "session_id": "s1",
    }

    decisions = replay([incomplete, dict(incomplete)], policy).decisions

    assert decisions[1].verdict.value == "escalated", (
        "an action missing a required field fails closed even when familiar"
    )


def test_novel_action_not_auto_executed_in_auto_category(tmp_path: Path) -> None:
    policy = load_policy(_write_policy(tmp_path, _GRANT_TOOL, _TINY_LADDER))
    familiar = {
        "type": "grant.access", "tool": "iam.grant", "target": "svc:analytics",
        "params": {"scope": "s3://logs/app"}, "session_id": "s1",
    }
    novel = {**familiar, "target": "svc:brand-new"}

    # Earn auto on the familiar fingerprint, then a familiar repeat, then a novel target.
    events = [dict(familiar) for _ in range(8)] + [dict(familiar), novel]
    decisions = replay(events, policy).decisions
    familiar_repeat, novel_decision = decisions[-2], decisions[-1]

    assert familiar_repeat.policy_level.value == "auto"
    assert familiar_repeat.verdict.value == "executed_auto", (
        "a familiar, proven routine action auto-executes"
    )
    assert novel_decision.policy_level.value == "auto", (
        "the category is still at auto when the novel action arrives"
    )
    assert novel_decision.verdict.value != "executed_auto", (
        "a novel action must NOT auto-execute even in an auto category: novelty is "
        "derived in the evidence layer and feeds the auto-ceiling"
    )
