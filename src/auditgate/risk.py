from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from auditgate.gate import SEVERITY_RANK, GateResult, Severity


class RiskBand(str, Enum):
    ROUTINE = "routine"
    ELEVATED = "elevated"
    HIGH = "high"


@dataclass
class RiskAssessment:
    band: RiskBand
    blocking_fail: bool
    data_incomplete: bool
    worst_severity: Severity


_BAND_BY_SEVERITY: dict[Severity, RiskBand] = {
    Severity.NONE: RiskBand.ROUTINE,
    Severity.LOW: RiskBand.ROUTINE,
    Severity.MED: RiskBand.ELEVATED,
    Severity.HIGH: RiskBand.HIGH,
    Severity.CRITICAL: RiskBand.HIGH,
}


def aggregate(results: list[GateResult]) -> RiskAssessment:
    """Collapse gate results into the minimum needed to drive M1's fail-closed path.

    NOTE(M2): the *routing matrix* — policy-level x risk_band, the auto-ceiling,
    and novelty handling — is intentionally NOT implemented here. That is the
    engine's load-bearing logic and lands in M2. M1 only needs to know whether a
    blocking gate failed and whether any data was incomplete.
    """
    blocking_fail = any((not r.passed) and r.blocking for r in results)
    data_incomplete = any(not r.data_complete for r in results)
    worst = max(
        (r.severity for r in results),
        key=lambda s: SEVERITY_RANK[s],
        default=Severity.NONE,
    )
    return RiskAssessment(
        band=_BAND_BY_SEVERITY[worst],
        blocking_fail=blocking_fail,
        data_incomplete=data_incomplete,
        worst_severity=worst,
    )
