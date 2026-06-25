"""AuditGate — a governor for risky AI/agent tool calls with a tamper-evident audit trail.

AuditGate governs tool calls; it never connects to SaaS systems. It is the control
layer that decides what an agent may do automatically, what needs human approval,
and what is only logged — never an integration/iPaaS platform.

This package currently implements the **M1** slice only:

    Action -> Gate(s) -> Decision -> SQLite ledger row

See ``docs/ROADMAP.md`` for what is deliberately reserved for later milestones
(routing matrix + promotion ladder, deterministic replay, hash-chain sealing, the
full gate-pack, the MCP proxy).
"""

__version__ = "0.0.1"
