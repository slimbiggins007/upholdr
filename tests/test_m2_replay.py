"""M2 contract — deterministic replay + the autonomy ladder.

These tests encode the replay/routing contract. They started red before the M2
implementation and now guard the deterministic replay behavior.

--------------------------------------------------------------------------------
M2 ARCHITECTURE DECISION (locked): ladder state is DERIVED by replaying the ordered
event log; there is NO `categories` table in M2. A materialized categories table may
arrive later purely as a cache. This keeps the determinism proof simple:

        ordered event log + policy config  ->  decisions + final category state

--------------------------------------------------------------------------------
CONTRACT the implementation must satisfy:

    auditgate.replay.replay(events, policy) -> result

      events : list[dict]               raw action records; each MAY carry an
                                        optional "ts" (ISO-8601 string)
      policy : auditgate.config.Policy  tool registry + ladder thresholds under
                                        policy.raw["ladder"]

      result.decisions    : ordered list, one entry per action event. Override
                            events mutate category state but do not create action
                            decisions. Each decision exposes
                            (attribute OR dict key):
                              - "verdict"      Verdict | str  (executed_auto /
                                               suggested / reported_only /
                                               escalated / denied)
                              - "category"     str   (the category key)
                              - "policy_level" PolicyLevel | str — the category's
                                               level AT THE TIME this event decided
                              - "ts"           the timestamp used for this decision,
                                               taken from the EVENT, not now()
      result.final_levels : dict[str, PolicyLevel | str]  category_key -> final
                            ladder level after the WHOLE log

    replay MUST be pure: identical (events, policy) -> identical result, with no
    dependence on wall-clock, RNG, set/dict iteration order, or persistent state.

Ladder thresholds (policy.raw["ladder"]): promote_to_suggest_after,
promote_to_auto_after, min_distinct_sessions, demote_on_override,
demotion_cooldown_clean_after.

The accessors below tolerate either attribute or dict access and either enum or str,
so the contract pins the DATA (verdicts, levels, category keys, timestamps) without
constraining how you model it.
"""

import json
from pathlib import Path

import yaml

from auditgate.config import load_policy

REPO = Path(__file__).resolve().parents[1]
EXAMPLE_ACTIONS = REPO / "examples" / "access_actions.jsonl"
EXAMPLE_POLICY = REPO / "examples" / "policies" / "access_data.policy.yaml"

LEVEL_RANK = {"report_only": 0, "suggest": 1, "auto": 2}


# --- tolerant accessors: pin the data, not the type ---------------------------
def _get(obj, *names):
    for n in names:
        if isinstance(obj, dict):
            if n in obj:
                return obj[n]
        elif hasattr(obj, n):
            return getattr(obj, n)
    raise AssertionError(f"contract: expected one of {names} on {obj!r}")


def _s(x):
    return getattr(x, "value", x)  # enum -> value, str stays str


def _verdict(d):
    return _s(_get(d, "verdict"))


def _category(d):
    return _s(_get(d, "category", "category_key"))


def _level(d):
    return _s(_get(d, "policy_level", "level"))


def _ts(d):
    return _get(d, "ts", "timestamp")


def _final_levels(result):
    raw = _get(result, "final_levels", "categories", "final_state")
    return {k: _s(v) for k, v in dict(raw).items()}


def _decision_seq(result):
    return [(_category(d), _verdict(d)) for d in _get(result, "decisions")]


def _run_replay(events, policy):
    from auditgate.replay import replay  # type: ignore  # M2 deliverable

    return replay(events, policy)


def _load_jsonl(path):
    return [json.loads(ln) for ln in path.read_text().splitlines() if ln.strip()]


def _write_policy(tmp_path, tools, ladder):
    p = tmp_path / "policy.yaml"
    p.write_text(yaml.safe_dump({"tools": tools, "ladder": ladder}, sort_keys=False))
    return p


_SAFE_TOOL = {
    "safe.read": {
        "direction": "read",
        "surface": "internal",
        "data_class": "internal_metrics",
        "default_risk": "low",
    }
}
_MEDIUM_TOOL = {
    "medium.post": {
        "direction": "write",
        "surface": "internal",
        "data_class": "internal_comms",
        "default_risk": "medium",
    }
}
_TINY_LADDER = {
    "promote_to_suggest_after": 2,
    "promote_to_auto_after": 4,
    "min_distinct_sessions": 1,
    "demote_on_override": True,
    "demotion_cooldown_clean_after": 2,
}


def _clean_event():
    # Same category every time (category key = type:tool): a clean, known, low-risk read.
    return {
        "type": "read.metrics",
        "tool": "safe.read",
        "target": "dataset:metrics",
        "params": {"n": 1},
        "session_id": "s1",
    }


def _medium_event():
    # Same category every time, but default_risk=medium -> elevated risk band.
    return {
        "type": "send.update",
        "tool": "medium.post",
        "target": "#ops",
        "params": {"chars": 200},
        "session_id": "s1",
    }


# --- 1. Deterministic replay --------------------------------------------------
def test_replay_is_deterministic():
    events = _load_jsonl(EXAMPLE_ACTIONS)
    policy = load_policy(EXAMPLE_POLICY)

    r1 = _run_replay(events, policy)
    r2 = _run_replay(events, policy)
    expected_decisions = [
        ("read.revenue_summary:google_sheets.read", "reported_only"),
        ("read.contacts_export:hubspot.export_contacts", "escalated"),
        ("send.executive_summary:slack.post_message", "reported_only"),
        ("send.external_report:email.send_external", "escalated"),
        ("grant.s3_read:iam.grant_permission", "escalated"),
        ("send.mystery_payload:totally.unregistered_tool", "escalated"),
    ]
    expected_levels = {
        "read.revenue_summary:google_sheets.read": "report_only",
        "read.contacts_export:hubspot.export_contacts": "report_only",
        "send.executive_summary:slack.post_message": "report_only",
        "send.external_report:email.send_external": "report_only",
        "grant.s3_read:iam.grant_permission": "report_only",
        "send.mystery_payload:totally.unregistered_tool": "report_only",
    }

    assert _decision_seq(r1) == _decision_seq(r2), "same log+policy -> same decisions"
    assert _final_levels(r1) == _final_levels(r2), "same log+policy -> same final state"
    assert _decision_seq(r1) == expected_decisions
    assert _final_levels(r1) == expected_levels


# --- 2. Ladder climb: report_only -> suggest -> auto --------------------------
def test_routine_category_climbs_the_ladder(tmp_path):
    policy = load_policy(_write_policy(tmp_path, _SAFE_TOOL, _TINY_LADDER))
    events = [_clean_event() for _ in range(8)]

    result = _run_replay(events, policy)
    cat = "read.metrics:safe.read"

    levels = [_level(d) for d in _get(result, "decisions")]
    ranks = [LEVEL_RANK[str(x)] for x in levels]

    assert levels[0] == "report_only", "a brand-new category starts at report_only"
    assert ranks == sorted(ranks), f"ladder must only climb, never regress: {levels}"
    assert set(levels) == {"report_only", "suggest", "auto"}, (
        f"all three rungs must appear, and suggest must not be skipped: {levels}"
    )
    assert _final_levels(result)[cat] == "auto", "8 clean obs past the thresholds -> auto"


def test_elevated_category_climbs_to_suggest_but_never_auto(tmp_path):
    policy = load_policy(_write_policy(tmp_path, _MEDIUM_TOOL, _TINY_LADDER))
    events = [_medium_event() for _ in range(8)]

    result = _run_replay(events, policy)
    cat = "send.update:medium.post"
    levels = [_level(d) for d in _get(result, "decisions")]
    verdicts = [_verdict(d) for d in _get(result, "decisions")]

    assert levels[0] == "report_only", "a brand-new elevated category starts at report_only"
    assert "suggest" in levels, "clean elevated evidence should earn human-review suggestions"
    assert "auto" not in levels, "elevated-only evidence must not unlock auto execution"
    assert "executed_auto" not in verdicts, "medium-risk actions are never auto-executed"
    assert "suggested" in verdicts, "medium-risk actions should surface after enough clean evidence"
    assert _final_levels(result)[cat] == "suggest"


def test_demoting_override_resets_routine_auto_counter(tmp_path):
    ladder = {
        **_TINY_LADDER,
        "min_distinct_sessions": 0,
    }
    policy = load_policy(_write_policy(tmp_path, _SAFE_TOOL, ladder))
    demoting_override = {**_clean_event(), "override": True}
    events = [_clean_event() for _ in range(6)] + [demoting_override]

    result = _run_replay(events, policy)
    cat = "read.metrics:safe.read"

    assert _final_levels(result)[cat] == "report_only", (
        "demote_on_override must reset all promotion counters, including routine_clean_count"
    )


# --- 3. Auto ceiling / fail-closed survives auto ------------------------------
def test_unknown_action_escalates_even_when_a_category_is_auto(tmp_path):
    policy = load_policy(_write_policy(tmp_path, _SAFE_TOOL, _TINY_LADDER))

    # Drive read.metrics:safe.read to auto, then one more routine action + an unknown tool.
    events = [_clean_event() for _ in range(6)]
    routine_after_auto = {
        "type": "read.metrics",
        "tool": "safe.read",
        "target": "dataset:metrics",
        "params": {"n": 2},
        "session_id": "s1",
    }
    unknown = {"type": "send.mystery", "tool": "not.registered", "target": "?", "session_id": "s1"}
    events += [routine_after_auto, unknown]

    decisions = _get(_run_replay(events, policy), "decisions")
    routine_decision, unknown_decision = decisions[-2], decisions[-1]

    # The proven routine action auto-executes...
    assert _level(routine_decision) == "auto"
    assert _verdict(routine_decision) == "executed_auto", (
        "a proven routine action in an auto category should auto-execute"
    )
    # ...but autonomy is per-category and fail-closed: the unknown tool still escalates
    # and must NOT execute, even though another category has reached auto.
    assert _verdict(unknown_decision) == "escalated"
    assert _verdict(unknown_decision) != "executed_auto", "fail-closed must survive auto"


# --- 4. Timestamp source: event ts, never datetime.now() ----------------------
def test_replay_uses_event_timestamps_not_wall_clock(tmp_path):
    policy = load_policy(_write_policy(tmp_path, _SAFE_TOOL, _TINY_LADDER))

    # Fixed timestamps far in the past; wall-clock can never coincidentally match.
    stamps = [f"2020-01-01T00:00:0{i}+00:00" for i in range(3)]
    events = [{**_clean_event(), "ts": stamps[i]} for i in range(3)]

    decisions = _get(_run_replay(events, policy), "decisions")

    used = [str(_ts(d)) for d in decisions]
    assert used == stamps, (
        f"each decision must use its event's ts, not now(): expected {stamps}, got {used}"
    )
