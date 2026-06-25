"""AuditGate — a governor for risky AI/agent tool calls with a tamper-evident audit trail.

AuditGate governs tool calls; it never connects to SaaS systems. It is the control
layer that decides what an agent may do automatically, what needs human approval,
and what is only logged — never an integration/iPaaS platform.

This package currently implements the **M1-M8** slices:

    Action -> Gate(s) -> Decision -> SQLite ledger row
    ordered action log + policy config -> decisions + final category state
    operator override -> persisted feedback + cooldown demotion
    ledger append -> monotonic sequence + SHA-256 hash-chain seal
    access/data gate-pack -> per-action risk + evidence-layer novelty
    operator surface -> status/categories/static HTML report
    policy-declared packs -> refunds amount gate + generality recipe
    live governance bridge -> MCP proxy verdict mapping

See ``docs/ROADMAP.md`` for what is deliberately reserved for later milestones
(release polish).
"""

__version__ = "0.0.1"
