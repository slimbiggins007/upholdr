from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Action:
    """A proposed operation an agent wants to perform.

    AuditGate *evaluates* Actions; it never executes the underlying tool itself.
    The ``tool`` field references a descriptor in the policy's tool registry
    (see :mod:`auditgate.config`). An action whose ``tool`` is not registered is
    treated as worst-case and fails closed.
    """

    type: str
    target: str = ""
    tool: str | None = None
    params: Mapping[str, Any] = field(default_factory=dict)
    session_id: str = "default"

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> Action:
        return cls(
            type=str(d.get("type", "")),
            target=d.get("target", ""),
            tool=d.get("tool"),
            params=dict(d.get("params", {})),
            session_id=d.get("session_id", "default"),
        )
