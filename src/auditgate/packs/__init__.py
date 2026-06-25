"""Gate-packs: bundles of gates for a domain."""

from __future__ import annotations

from auditgate.config import Policy
from auditgate.gate import Gate


def default_gates_for_policy(policy: Policy) -> list[Gate]:
    """Resolve the policy-declared gate-pack.

    ``access_data`` remains the default so existing policies keep their behavior.
    """
    pack = policy.pack()
    if pack == "access_data":
        from auditgate.packs.access_data import default_gates

        return default_gates()
    if pack == "refunds":
        from auditgate.packs.refunds import default_gates

        return default_gates()
    raise ValueError(f"unknown gate pack {pack!r}")
