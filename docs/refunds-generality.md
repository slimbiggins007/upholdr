# M7 — refunds: the domain-agnostic generality proof

Thesis: AuditGate's engine — the earned-autonomy ladder, deterministic replay, the
sealed ledger, the operator report — is **not** access/data-specific. The same
machinery governs a financial domain. M7 proves it with a tiny refunds example.

The refunds domain is a *good* generality test precisely because it stresses two
spots that are currently tuned for access/data.

## Friction 1 — `replay()` hardcodes the access/data pack

`replay()` calls `packs.access_data.default_gates()` directly. So today a refund is
scored by reversibility-by-verb, blast-by-wildcard scope, etc. — gates that mean
nothing for a refund. To govern refunds *on their own terms*, the gate-pack has to
be **selectable**. That's the real generality-enabling change, and it's a coupling
worth removing anyway (it also matters for M8/MCP).

## Friction 2 — novelty keys on `target`, so map the domain's repeating identity to it

Novelty fingerprints on `target` + an allowlisted param set. For access/data,
`target` is a resource/principal that recurs. For refunds, if you put the unique
`order_id` in `target`, *every* refund is novel and nothing ever settles. The fix
is a recipe convention, not engine code: put the **repeating identity** (the
customer) in `target`, and keep per-event specifics (`order_id`, `amount`) as
params. Then refunds for a known customer become familiar; a new customer is novel.
(This recipe already does that — see `examples/refunds/`.)

## The fork — decide this first; it sets M7's size

- **(A) Recipe on the existing engine.** Refunds governed by tool `default_risk` +
  novelty + data_confidence. Truly tiny (config + data + README, no code). But
  **shallow**: `amount` is invisible, so a $9,500 refund and a $9 refund score the
  same — and once the category earns auto, the big one **auto-approves**. That
  undercuts the whole pitch. (The recipe smoke shows exactly this today.)
- **(B) Tiny refunds pack + selectable gates.** A small `packs/refunds.py` with an
  `AmountGate` (refund amount → tiered severity) and a refund-reversibility
  baseline, selected per policy; `replay()` / the report use the chosen pack
  instead of hardcoding access/data. Slightly more than "tiny," but it's the honest
  proof: a large or novel refund escalates even in an auto category; a small,
  familiar one is auto-approved.

**Recommendation: (B).** (A) doesn't actually tell a refund story — the one risk
that matters (amount) can't be seen. (B) is still small (one gate plus making the
pack pluggable), and the pluggability is real architectural value beyond refunds.

## Design decision for (B): how is the pack selected?

- **policy-declared** — `pack: refunds` in the policy; `replay()` / `Governor` /
  `build_snapshot` resolve the pack from it. Keeps the CLI `replay --db --policy`
  surface unchanged and self-describing. *(My lean.)*
- **passed-in** — `replay(events, policy, gates=...)`; `Governor` already takes
  `gates`, so this is consistent but pushes pack choice to the call site.

Pick one — it shapes the red tests, which I'll write once you decide.

## What ships in M7 (under B)

- `packs/refunds.py`: `AmountGate` (+ refund-reversibility baseline), `default_gates()`.
- Pack selection wired into `replay()` and `report.build_snapshot()`.
- `examples/refunds/` recipe (scaffolded now).
- Tests: a small familiar refund earns auto; a large refund escalates even at auto;
  a new-customer refund is surfaced (novelty).
