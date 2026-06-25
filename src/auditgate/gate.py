from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from auditgate.action import Action
    from auditgate.config import Policy


class Axis(str, Enum):
    """The risk axis a gate speaks to."""

    REVERSIBILITY = "reversibility"
    EXPOSURE = "exposure"
    NOVELTY = "novelty"
    BLAST_RADIUS = "blast_radius"
    DATA_CONFIDENCE = "data_confidence"
    DATA_SENSITIVITY = "data_sensitivity"


class Severity(str, Enum):
    NONE = "none"
    LOW = "low"
    MED = "med"
    HIGH = "high"
    CRITICAL = "critical"


SEVERITY_RANK: dict[Severity, int] = {
    Severity.NONE: 0,
    Severity.LOW: 1,
    Severity.MED: 2,
    Severity.HIGH: 3,
    Severity.CRITICAL: 4,
}


@dataclass
class GateResult:
    """The verdict of a single gate on a single action."""

    gate_name: str
    axis: Axis
    passed: bool
    blocking: bool = False
    severity: Severity = Severity.NONE
    data_complete: bool = True
    reason: str = ""


class Gate(ABC):
    """A pluggable check that scores one risk axis of an action.

    A gate never executes the action; it only judges it. A *blocking* gate whose
    result does not pass forces the engine to fail closed (escalate / deny).
    """

    name: str = "gate"
    axis: Axis = Axis.DATA_CONFIDENCE
    blocking: bool = False

    @abstractmethod
    def evaluate(self, action: Action, policy: Policy) -> GateResult: ...
