"""Deterministic replay for M2/M3.

Replay is intentionally pure and in-memory:

    ordered event log + policy config -> decisions + final category state

There is no ``categories`` table. A materialized table can arrive later as a cache,
but the source of truth stays the ordered event stream.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from auditgate.action import Action
from auditgate.config import LadderConfig, Policy
from auditgate.decision import PolicyLevel, Verdict
from auditgate.governor import category_key, route
from auditgate.override import DEMOTING_OVERRIDE_KINDS, OverrideKind, parse_override_kind
from auditgate.packs.access_data import default_gates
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
class ReplayResult:
    """All replay decisions plus final derived category levels."""

    decisions: list[ReplayDecision]
    final_levels: dict[str, PolicyLevel]


@dataclass
class _CategoryEvidence:
    clean_count: int = 0
    routine_clean_count: int = 0
    distinct_sessions: set[str] = field(default_factory=set)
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
    gates = default_gates()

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
        risk = aggregate(gate_results)
        verdict, reason = route(level, risk, gate_results)
        decisions.append(
            ReplayDecision(
                verdict=verdict,
                category=cat,
                policy_level=level,
                ts=_event_ts(raw, idx),
                risk_band=risk.band,
                reason=reason,
            )
        )
        _update_state(state, action, raw, risk, ladder)

    final_levels = {cat: _level_for(state, ladder) for cat, state in states.items()}
    return ReplayResult(decisions=decisions, final_levels=final_levels)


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


def _update_state(
    state: _CategoryEvidence,
    action: Action | None,
    raw: Mapping[str, Any],
    risk: RiskAssessment | None,
    ladder: LadderConfig,
) -> None:
    override_kind = _override_kind(raw)
    if override_kind is not None:
        state.overrides += 1
        if ladder.demote_on_override and override_kind in DEMOTING_OVERRIDE_KINDS:
            state.clean_count = 0
            state.routine_clean_count = 0
            state.distinct_sessions.clear()
            state.cooldown_remaining = ladder.demotion_cooldown_clean_after
        return

    if action is None or risk is None:
        return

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
