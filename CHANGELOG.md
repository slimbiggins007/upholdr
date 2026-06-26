# Changelog

All notable changes to this project are documented here.

## [0.1.0] — 2026-06-25

First public release (milestones M1–M9).

### Added
- Project skeleton, packaging (`pyproject.toml`, src layout), CI, Apache-2.0 license.
- Minimal end-to-end loop: `Action -> Gate(s) -> Decision -> SQLite ledger row`.
- Tool descriptor registry (declarative metadata) loaded from `policy.yaml`.
- `tool_registry` gate: resolves the tool and **fails closed on unknown tools**.
- CLI: `upholdr evaluate`.
- CLI: `upholdr replay` for deterministic replay over an ordered JSONL action log.
- M2 routing matrix: fail-closed conditions win; high-risk escalates; auto executes
  only routine actions; elevated risk is capped at suggest.
- Derived per-category ladder state: `report_only -> suggest -> auto` from the
  ordered event log + policy thresholds, with no categories table in M2.
- Elevated categories can earn `suggest` after clean evidence but cannot unlock
  `executed_auto`; auto promotion requires routine clean evidence.
- Golden replay contract tests covering determinism, ladder climb, auto ceiling,
  and event-sourced timestamps.
- Tiny ladder demo: `examples/ladder_actions.jsonl` +
  `examples/policies/tiny_ladder.policy.yaml`.
- One acceptance test proving the loop and the fail-closed path.
- M3 override workflow: `governor.override(...)`, `upholdr override`, and a
  SQLite `overrides` ledger table for operator feedback.
- Persisted evaluations + overrides export to the same deterministic replay event
  stream, closing the loop between `upholdr override` and derived ladder state.
- CLI: `upholdr replay --db` replays persisted evaluations + overrides from a
  SQLite ledger.
- Demoting override kinds (`reject`, `reverse`) reset promotion counters and use a
  clean-observation cooldown instead of a permanent zero-overrides lock.
- Hardened fail-closed paths for malformed actions with missing required action
  type, even when the tool itself is registered.
- M4 tamper-evident ledger: shared monotonic sequence across evaluations and
  overrides, SHA-256 hash chain, append-only SQLite triggers, and
  `upholdr verify`.
- M5 access/data gate-pack: data-confidence, reversibility, exposure, and
  blast-radius gates, plus evidence-layer novelty that feeds routing without
  widening the stateless gate interface.
- `examples/agentic_bi/` recipe showing the README-hero workflow: business-system
  reads, internal posts, external sends, and escalations on the same engine.
- M6 operator surface: `upholdr status`, `upholdr categories`, and
  `upholdr report --out report.html`, all deriving category state through the
  same ledger replay path as `upholdr replay`.
- Static HTML operator report with escaped ledger content and ledger verification
  status surfaced at the top.
- M7 policy-declared gate-pack selection (`pack: ...`) with `access_data` as the
  default pack and a new `refunds` pack.
- Refunds generality recipe: small familiar refunds can earn `auto`, large refunds
  escalate by amount even in an auto category, and new customers are surfaced by
  novelty.
- M8 live governance bridge: `Governor.govern(...)` routes incoming calls at the
  replay-derived category level, persists each call, and matches `upholdr replay`
  verdict-for-verdict.
- SDK-free MCP proxy core: `upholdr.mcp.proxy` maps `tools/call` to `Action` and
  maps verdicts to forward / approval-required / logged / denied responses.
- Optional MCP extra: `upholdr[mcp]`.
- `examples/mcp_proxy/` recipe demonstrating the MCP proxy shape without adding
  connectors to core.

- M9 release engineering: PyPI Trusted Publishing + build-provenance workflow
  (`.github/workflows/release.yml`), packaging classifiers, version `0.1.0`,
  `docs/RELEASING.md`, and publish-ready README / SECURITY docs.
