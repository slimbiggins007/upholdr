# AuditGate roadmap

Build order is "thinnest runnable slice first, then thicken." Every milestone is
something you can run and test.

- [x] **M1 — skeleton + minimal loop.** `Action -> Gate(s) -> Decision -> SQLite row`.
      Minimal gate stack, one CLI path (`auditgate evaluate`), one acceptance test.
- [x] **M2 — routing matrix + promotion ladder + deterministic replay.**
      `report_only -> suggest -> auto`, earned per category; demotion on override;
      elevated categories can earn `suggest` but not auto-execution; `policy.yaml`
      thresholds wired; novel/high-risk escalates even inside `auto`;
      `auditgate replay <jsonl>` reproduces state exactly (pure function of the
      ordered event log + policy config — no wall-clock / RNG / dict-order).
- [x] **M3 — overrides + demotion + fail-closed paths hardened.**
      `governor.override(...)` and `auditgate override` persist operator
      feedback; `reject` / `reverse` demote with a clean-observation cooldown
      instead of a permanent zero-overrides lock; persisted overrides feed the
      derived replay ladder; malformed actions fail closed.
- [x] **M4 — tamper-evident ledger.** Hash chain + append-only triggers +
      `auditgate verify`. Finalize `docs/threat-model.md` first.
- [x] **M5 — access/data gate-pack** (reversibility / exposure / novelty /
      blast-radius / data-confidence) **+ `agentic_bi` recipe** (the README hero).
- [x] **M6 — operator report (static HTML) + CLI** (`status`, `categories`, `report`).
- [x] **M7 — refunds generality example.** Policy-declared `pack: refunds`,
      amount-aware refund gate-pack, and a recipe proving the engine is not
      access/data-specific.
- [x] **M8 — thin MCP proxy** governing MCP-style tool calls.
      `Governor.govern(...)` routes live calls at replay-derived category level;
      `auditgate.mcp.proxy` maps governed verdicts to forward / approval-required
      / logged / denied responses.
- [ ] **M9 — packaging, release provenance, docs polish.**

## Scope guardrails

- AuditGate governs tool calls; it **never connects to SaaS systems**. No
  connectors in core — that's the iPaaS fight (Airbyte / Paragon / Composio).
  If there's ever traction, wrap *one* aggregator (MCP / Composio / Pipedream)
  rather than writing integrations.
- `data_class` is **declared, not detected**.
- The audit ledger is **tamper-evident, not tamper-proof** (see threat model).
