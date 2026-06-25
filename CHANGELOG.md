# Changelog

All notable changes to this project are documented here.

## [0.0.1] — M1 (unreleased)

### Added
- Project skeleton, packaging (`pyproject.toml`, src layout), CI, Apache-2.0 license.
- Minimal end-to-end loop: `Action -> Gate(s) -> Decision -> SQLite ledger row`.
- Tool descriptor registry (declarative metadata) loaded from `policy.yaml`.
- `tool_registry` gate: resolves the tool and **fails closed on unknown tools**.
- CLI: `auditgate evaluate`.
- One acceptance test proving the loop and the fail-closed path.

### Reserved for later milestones (see `docs/ROADMAP.md`)
- Routing matrix + per-category promotion/demotion ladder (M2).
- Deterministic replay (M2).
- Hash-chain ledger sealing + `verify` (M4).
- Full access/data gate-pack + `agentic_bi` recipe (M5); tiny refunds generality example (M7).
- Operator report + extended CLI (M6).
- Thin MCP proxy (M8).
