from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from auditgate.gate import Severity

_SEV_ALIASES: dict[str, Severity] = {
    "none": Severity.NONE,
    "low": Severity.LOW,
    "med": Severity.MED,
    "medium": Severity.MED,
    "high": Severity.HIGH,
    "critical": Severity.CRITICAL,
    "crit": Severity.CRITICAL,
}


def parse_severity(value: Any, default: Severity = Severity.LOW) -> Severity:
    return _SEV_ALIASES.get(str(value).strip().lower(), default)


@dataclass(frozen=True)
class ToolDescriptor:
    """Declarative metadata about a tool. AuditGate reads this to judge risk; it
    NEVER uses it to call the tool. ``data_class`` is declared by the operator,
    not detected — mislabeling it is a governance gap the operator owns.
    """

    tool: str
    direction: str = "write"        # "read" | "write"
    surface: str = "internal"       # "internal" | "external"
    data_class: str = "unspecified"
    default_risk: Severity = Severity.LOW


# The descriptor applied when a tool is NOT in the registry: worst-case on every
# axis so an unregistered tool always fails closed. (See Policy.descriptor_for.)
UNKNOWN_TOOL = ToolDescriptor(
    tool="<unknown>",
    direction="write",
    surface="external",
    data_class="unknown",
    default_risk=Severity.CRITICAL,
)


@dataclass(frozen=True)
class LadderConfig:
    """Promotion/demotion thresholds for derived category state.

    M2/M3 derive ladder state by replaying the ordered action log. These values are
    read from ``policy.raw["ladder"]`` when present, with conservative defaults
    for zero-config use.
    """

    promote_to_suggest_after: int = 10
    promote_to_auto_after: int = 25
    min_distinct_sessions: int = 3
    demotion_cooldown_clean_after: int = 3
    demote_on_override: bool = True


@dataclass
class Policy:
    """A loaded policy: the tool registry plus raw config kept for later milestones."""

    tools: dict[str, ToolDescriptor] = field(default_factory=dict)
    # Raw config keeps ladder thresholds for M2 and leaves room for later policy sections.
    raw: dict[str, Any] = field(default_factory=dict)

    def descriptor_for(self, tool: str | None) -> ToolDescriptor | None:
        """Return the descriptor for ``tool``, or ``None`` if it is unregistered.

        ``None`` is the signal for "unknown tool" — callers fail closed.
        """
        if tool is None:
            return None
        return self.tools.get(tool)

    def pack(self) -> str:
        raw_pack = str(self.raw.get("pack", "access_data")).strip().lower()
        aliases = {
            "access": "access_data",
            "access-data": "access_data",
            "access_data": "access_data",
            "refund": "refunds",
            "refunds": "refunds",
        }
        return aliases.get(raw_pack, raw_pack)

    def ladder(self) -> LadderConfig:
        raw_ladder = self.raw.get("ladder") or {}
        if not isinstance(raw_ladder, dict):
            return LadderConfig()
        defaults = LadderConfig()
        return LadderConfig(
            promote_to_suggest_after=_as_int(
                raw_ladder.get("promote_to_suggest_after"),
                defaults.promote_to_suggest_after,
            ),
            promote_to_auto_after=_as_int(
                raw_ladder.get("promote_to_auto_after"),
                defaults.promote_to_auto_after,
            ),
            min_distinct_sessions=_as_int(
                raw_ladder.get("min_distinct_sessions"),
                defaults.min_distinct_sessions,
            ),
            demotion_cooldown_clean_after=_as_int(
                raw_ladder.get("demotion_cooldown_clean_after"),
                defaults.demotion_cooldown_clean_after,
            ),
            demote_on_override=_as_bool(
                raw_ladder.get("demote_on_override"),
                defaults.demote_on_override,
            ),
        )


def _as_int(value: Any, default: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(parsed, 0)


def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def load_policy(path: str | Path | None) -> Policy:
    """Load a policy.yaml. Returns an empty policy when ``path`` is None (zero-config)."""
    if path is None:
        return Policy()
    data = yaml.safe_load(Path(path).read_text()) or {}
    tools: dict[str, ToolDescriptor] = {}
    for name, meta in (data.get("tools") or {}).items():
        meta = meta or {}
        tools[name] = ToolDescriptor(
            tool=name,
            direction=str(meta.get("direction", "write")),
            surface=str(meta.get("surface", "internal")),
            data_class=str(meta.get("data_class", "unspecified")),
            default_risk=parse_severity(meta.get("default_risk", "low")),
        )
    return Policy(tools=tools, raw=data)
