# M5 — the access/data gate-pack

M1–M4 shipped the engine running on a single risk signal (`tool_registry` scores
by the tool's declared `default_risk`, plus `action_shape` fail-closed). M5 fills
in the real gates so that **risk varies per *action*, not just per tool** — a
`delete` is not a `read`, a wildcard grant is not a scoped one, an export of
customer PII is not a metric read, even when the tool is the same.

This is the first milestone where one category sees a *mix* of risk bands, which
makes `route()`'s auto-ceiling (`"elevated capped at suggest even in auto"`,
`governor.py`) reachable for the first time — see "Tests to add".

## The five gates (each owns one axis)

| Gate | Axis | Reads | Stateless? |
|---|---|---|---|
| `reversibility` | `reversibility` | action verb/type (`read` vs `delete`/`deprovision`) | yes |
| `exposure` | `exposure` | descriptor `surface` + `direction` + target | yes |
| `blast_radius` | `blast_radius` | params: wildcard `*` scope, admin/owner role, affected count | yes |
| `data_confidence` | `data_confidence` | required fields present? (fail closed if missing) | yes |
| `novelty` | `novelty` | has this target/principal/params been seen in this category before? | **NO — needs history** |

Composition needs **no new code**: gates already collapse through
`risk.aggregate()` (worst severity → band). Each new gate just returns a
`GateResult`; the worst one wins. Add them to `packs/access_data.default_gates()`
alongside the existing two.

## Novelty state lives in the evidence layer

Four of the five gates are pure functions of `(action, descriptor)`. **Novelty is
not** — it needs the history of what a category has already seen, and today
`Gate.evaluate(action, policy)` is stateless.

**Decision:** compute novelty in the replay/evidence layer, where per-category
state already lives in `_CategoryEvidence`, and feed it into routing without
widening the gate interface. Gates stay pure.

Novelty should be based on a deterministic action fingerprint derived from a
small, explicit field set (for example `target`, principal-like params, and
scope-like params), using sorted JSON for params so replay remains reproducible.
No wall-clock, RNG, set iteration, or store reads participate in novelty scoring.
Single-shot `Governor.evaluate()` continues to route at the ladder floor; replay
and persisted-ledger replay are the surfaces where derived category history can
change novelty.

## Recipes (config + data + docs on the same engine — no new engine code)

- `examples/agentic_bi/` — the README hero: an agent reads business systems and
  sends outputs; AuditGate decides what's automatic, what needs approval, what's
  logged. **Scaffolded now** (runs today on the M4 engine; gets richer per-action
  nuance once the gates land).
- `examples/refunds/` — tiny generality proof (financial refund approvals). **TODO.**

## Tests to add (M5)

- **Per-action risk variation:** same tool, a benign vs a destructive action →
  different risk band.
- **Auto-ceiling (now reachable):** a category that earned `auto` from routine
  actions, when it meets an elevated/high-risk action, is capped at `suggest` /
  `escalated` — never `executed_auto`.
- **`data_confidence` fail-closed:** an action missing a required field escalates.
- **Novelty:** a first-seen target/principal in a category is treated more
  cautiously than a repeat (shape depends on the fork above).

## Scope guardrail

Still no connectors — the gates read *declared* descriptor metadata and action
params, never the live system. AuditGate governs tool calls; it never connects to
SaaS systems.
