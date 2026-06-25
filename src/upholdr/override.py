from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class OverrideKind(str, Enum):
    APPROVE = "approve"
    REJECT = "reject"
    REVERSE = "reverse"


DEMOTING_OVERRIDE_KINDS: frozenset[OverrideKind] = frozenset(
    {OverrideKind.REJECT, OverrideKind.REVERSE}
)


@dataclass(frozen=True)
class Override:
    evaluation_id: int
    kind: OverrideKind
    operator: str
    reason: str


def parse_override_kind(value: str | OverrideKind) -> OverrideKind:
    if isinstance(value, OverrideKind):
        return value
    normalized = str(value).strip().lower()
    for kind in OverrideKind:
        if kind.value == normalized:
            return kind
    allowed = ", ".join(k.value for k in OverrideKind)
    raise ValueError(f"unknown override kind {value!r}; expected one of: {allowed}")
