"""Deterministic replay for M2/M3.

Replay is intentionally pure and in-memory:

    ordered event log + policy config -> decisions + final category state

There is no ``categories`` table. A materialized table can arrive later as a cache,
but the source of truth stays the ordered event stream.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from auditgate.action import Action
from auditgate.config import LadderConfig, Policy
from auditgate.decision import PolicyLevel, Verdict
from auditgate.gate import Axis, GateResult, Severity
from auditgate.governor import category_key, route
from auditgate.override import DEMOTING_OVERRIDE_KINDS, OverrideKind, parse_override_kind
from auditgate.packs import default_gates_for_policy
from auditgate.risk import RiskAssessment, RiskBand, aggregate


@dataclass(frozen=True)
class ReplayDecision:
    """The observable replay decision contract."""

    verdict: Verdict
    category: str
    policy_level: PolicyLevel
    ts: str
    risk_band: RiskBand
    reason: str


@dataclass(frozen=True)
class CategoryStats:
    """Derived per-category replay state for operator surfaces."""

    level: PolicyLevel
    clean_count: int
    routine_clean_count: int
    distinct_sessions: int
    overrides: int
    cooldown_remaining: int


@dataclass(frozen=True)
class ReplayResult:
    """All replay decisions plus final derived category levels."""

    decisions: list[ReplayDecision]
    final_levels: dict[str, PolicyLevel]
    category_stats: dict[str, CategoryStats] = field(default_factory=dict)


@dataclass
class _CategoryEvidence:
    clean_count: int = 0
    routine_clean_count: int = 0
    distinct_sessions: set[str] = field(default_factory=set)
    seen_fingerprints: set[str] = field(default_factory=set)
    overrides: int = 0
    cooldown_remaining: int = 0


def replay(events: Sequence[Mapping[str, Any]], policy: Policy) -> ReplayResult:
    """Replay raw action events through the routing matrix.

    This function must not read wall-clock time, persistent state, RNG, or any
    unordered container for observable output. Event timestamps are copied from
    ``event["ts"]`` / ``event["timestamp"]`` when present; otherwise a deterministic
    positional placeholder is used.
    """

    ladder = policy.ladder()
    states: dict[str, _CategoryEvidence] = {}
    decisions: list[ReplayDecision] = []
    gates = default_gates_for_policy(policy)

    for idx, raw in enumerate(events):
        if _is_override_event(raw):
            cat = str(raw["category"])
            state = states.setdefault(cat, _CategoryEvidence())
            _update_state(state, None, raw, None, ladder)
            continue

        action = Action.from_dict(raw)
        cat = category_key(action)
        state = states.setdefault(cat, _CategoryEvidence())
        level = _level_for(state, ladder)

        gate_results = [g.evaluate(action, policy) for g in gates]
        base_risk = aggregate(gate_results)
        fingerprint = _action_fingerprint(action)
        novelty_result = _novelty_result(fingerprint not in state.seen_fingerprints)
        routing_results = [*gate_results, novelty_result]
        routing_risk = aggregate(routing_results)
        verdict, reason = route(level, routing_risk, routing_results)
        decisions.append(
            ReplayDecision(
                verdict=verdict,
                category=cat,
                policy_level=level,
                ts=_event_ts(raw, idx),
                risk_band=routing_risk.band,
                reason=reason,
            )
        )
        _update_state(state, action, raw, base_risk, ladder, fingerprint)

    category_stats = {
        cat: _category_stats(state, ladder)
        for cat, state in states.items()
    }
    final_levels = {cat: stats.level for cat, stats in category_stats.items()}
    return ReplayResult(
        decisions=decisions,
        final_levels=final_levels,
        category_stats=category_stats,
    )


def _event_ts(raw: Mapping[str, Any], idx: int) -> str:
    ts = raw.get("ts", raw.get("timestamp"))
    if ts is not None:
        return str(ts)
    return f"event:{idx:06d}"


def _level_for(state: _CategoryEvidence, ladder: LadderConfig) -> PolicyLevel:
    if state.cooldown_remaining > 0:
        return PolicyLevel.REPORT_ONLY
    if len(state.distinct_sessions) < ladder.min_distinct_sessions:
        return PolicyLevel.REPORT_ONLY
    if state.routine_clean_count >= ladder.promote_to_auto_after:
        return PolicyLevel.AUTO
    if state.clean_count >= ladder.promote_to_suggest_after:
        return PolicyLevel.SUGGEST
    return PolicyLevel.REPORT_ONLY


def _category_stats(
    state: _CategoryEvidence,
    ladder: LadderConfig,
) -> CategoryStats:
    return CategoryStats(
        level=_level_for(state, ladder),
        clean_count=state.clean_count,
        routine_clean_count=state.routine_clean_count,
        distinct_sessions=len(state.distinct_sessions),
        overrides=state.overrides,
        cooldown_remaining=state.cooldown_remaining,
    )


def _update_state(
    state: _CategoryEvidence,
    action: Action | None,
    raw: Mapping[str, Any],
    risk: RiskAssessment | None,
    ladder: LadderConfig,
    fingerprint: str | None = None,
) -> None:
    override_kind = _override_kind(raw)
    if override_kind is not None:
        state.overrides += 1
        if ladder.demote_on_override and override_kind in DEMOTING_OVERRIDE_KINDS:
            state.clean_count = 0
            state.routine_clean_count = 0
            state.distinct_sessions.clear()
            state.seen_fingerprints.clear()
            state.cooldown_remaining = ladder.demotion_cooldown_clean_after
        return

    if action is None or risk is None:
        return

    if fingerprint is not None:
        state.seen_fingerprints.add(fingerprint)

    if _is_clean_observation(risk):
        state.clean_count += 1
        state.distinct_sessions.add(action.session_id)
        if risk.band is RiskBand.ROUTINE:
            state.routine_clean_count += 1
        if state.cooldown_remaining > 0:
            state.cooldown_remaining -= 1


def _override_kind(raw: Mapping[str, Any]) -> OverrideKind | None:
    value = raw.get("override_kind", raw.get("override", raw.get("human_override")))
    if value is None or value is False:
        return None
    if value is True:
        return OverrideKind.REJECT
    return parse_override_kind(str(value))


def _is_override_event(raw: Mapping[str, Any]) -> bool:
    return raw.get("event") == "override" or raw.get("kind") == "override"


def _is_clean_observation(risk: RiskAssessment) -> bool:
    return (
        risk.band is not RiskBand.HIGH
        and not risk.blocking_fail
        and not risk.data_incomplete
    )


def _novelty_result(is_novel: bool) -> GateResult:
    if is_novel:
        return GateResult(
            gate_name="novelty",
            axis=Axis.NOVELTY,
            passed=True,
            severity=Severity.MED,
            reason="first-seen action fingerprint in category",
        )
    return GateResult(
        gate_name="novelty",
        axis=Axis.NOVELTY,
        passed=True,
        severity=Severity.NONE,
        reason="familiar action fingerprint in category",
    )


_FINGERPRINT_PARAM_KEYS = (
    "account",
    "account_id",
    "path",
    "principal",
    "principal_id",
    "range",
    "resource",
    "role",
    "roles",
    "scope",
    "scopes",
    "subject",
    "user",
    "user_id",
)


def _action_fingerprint(action: Action) -> str:
    params = {
        key: action.params[key]
        for key in _FINGERPRINT_PARAM_KEYS
        if key in action.params
    }
    payload = {
        "target": action.target,
        "params": params,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
