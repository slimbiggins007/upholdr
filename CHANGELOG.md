# Changelog

All notable changes to this project are documented here.

## [0.0.1] — M1 + M2 (unreleased)

### Added
- Project skeleton, packaging (`pyproject.toml`, src layout), CI, Apache-2.0 license.
- Minimal end-to-end loop: `Action -> Gate(s) -> Decision -> SQLite ledger row`.
- Tool descriptor registry (declarative metadata) loaded from `policy.yaml`.
- `tool_registry` gate: resolves the tool and **fails closed on unknown tools**.
- CLI: `auditgate evaluate`.
- CLI: `auditgate replay` for deterministic replay over an ordered JSONL action log.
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

### Reserved for later milestones (see `docs/ROADMAP.md`)
- Override workflows + fail-closed hardening (M3).
- Hash-chain ledger sealing + `verify` (M4).
- Full access/data gate-pack + `agentic_bi` recipe (M5); tiny refunds generality example (M7).
- Operator report + extended CLI (M6).
- Thin MCP proxy (M8).
