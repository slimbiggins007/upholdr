# M7 — refunds: the domain-agnostic generality proof

Thesis: AuditGate's engine — the earned-autonomy ladder, deterministic replay, the
sealed ledger, the operator report — is **not** access/data-specific. The same
machinery governs a financial domain. M7 proves it with a tiny refunds example.

The refunds domain is a *good* generality test precisely because it stresses two
spots that are currently tuned for access/data.

## Friction 1 — `replay()` hardcoded the access/data pack

Before M7, `replay()` called `packs.access_data.default_gates()` directly. So a
refund was scored by reversibility-by-verb, blast-by-wildcard scope, etc. — gates
that mean nothing for a refund. M7 removes that coupling: policies can declare a
gate-pack with `pack: refunds`, and replay/governor/report paths resolve the pack
from policy.

## Friction 2 — novelty keys on `target`, so map the domain's repeating identity to it

Novelty fingerprints on `target` + an allowlisted param set. For access/data,
`target` is a resource/principal that recurs. For refunds, if you put the unique
`order_id` in `target`, *every* refund is novel and nothing ever settles. The fix
is a recipe convention, not engine code: put the **repeating identity** (the
customer) in `target`, and keep per-event specifics (`order_id`, `amount`) as
params. Then refunds for a known customer become familiar; a new customer is novel.
(This recipe already does that — see `examples/refunds/`.)

## Decision: tiny refunds pack + selectable gates

M7 takes the honest path: a small `packs/refunds.py` with an `AmountGate`
(refund amount -> tiered severity) and a refund-action baseline, selected per
policy. This is slightly more than "recipe only," but it proves the actual
governance claim:

- a small familiar refund can earn `auto`,
- a large refund escalates even when the category is already `auto`,
- a new-customer refund is surfaced by novelty.

## Pack selection

Pack selection is **policy-declared**:

```yaml
pack: refunds
```

This keeps `auditgate replay --db --policy`, `auditgate report --db --policy`,
and `Governor.for_policy(...)` self-describing. Existing policies omit `pack` and
default to `access_data`.

## What ships in M7 (under B)

- `packs/refunds.py`: `AmountGate` (+ refund-action baseline), `default_gates()`.
- Pack selection wired into replay, CLI evaluation, `Governor.for_policy(...)`, and
  report snapshots through replay.
- `examples/refunds/` recipe.
- Tests: a small familiar refund earns auto; a large refund escalates even at auto;
  a new-customer refund is surfaced (novelty).
