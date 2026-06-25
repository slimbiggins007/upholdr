# Recipe: refunds (generality proof)

Same engine, a different domain. AuditGate doesn't know what a "refund" is — it
governs the tool calls, earns autonomy per category, and keeps receipts, exactly as
it does for access/data.

The story in `actions.jsonl`: an agent approves a run of small refunds for a known
customer. They're logged, then — once the category has a clean track record —
auto-approved. But:

- a **$9,500** refund should escalate even though the category is on auto-pilot, and
- a refund for a **new customer** should be surfaced for approval (novelty).

Note the recipe puts the *customer* in `target` (the repeating identity novelty
tracks) and keeps `order_id` / `amount` as params — so refunds for a known customer
settle into familiarity while a new customer stands out.

## Run it

```bash
auditgate replay examples/refunds/actions.jsonl --policy examples/refunds/policy.yaml
```

## Status

This recipe uses `pack: refunds`, which selects the M7 refunds gate-pack. Small
familiar refunds can earn `auto`; the $9,500 refund still escalates because
`AmountGate` sees the amount; and the new customer refund is surfaced by novelty.
See [`docs/refunds-generality.md`](../../docs/refunds-generality.md).
