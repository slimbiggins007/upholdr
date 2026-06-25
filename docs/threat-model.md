# AuditGate threat model

> Scope: the M4 tamper-evident ledger. The claims here are deliberately narrower
> than the implementation could be marketed. Underselling here is the credible
> move — AuditGate's ledger is **tamper-evident, not tamper-proof.**

## Asset

The decision ledger — `evaluations`, `gate_results`, and `overrides` — and the
integrity of the per-category ladder state that is *derived* from replaying it.

## Ordering basis

The ledger is a single ordered log. Records across `evaluations` and `overrides`
are sequenced by one **monotonic append-sequence** (not wall-clock time), so the
order is total, reproducible, and independent of clock skew. The hash chain and
`Store.replay_events()` both order on that sequence. (This replaces the M3
`ORDER BY ts, …` ordering, which leaned on the clock being non-decreasing.)

## What AuditGate detects (tamper-evidence)

- **In-place edits, deletion, and reordering** of ledger records, via a SHA-256
  **hash chain**: each record commits to the previous record's hash, so any
  change breaks the chain from that point forward. `auditgate verify` recomputes
  the chain from genesis and reports the first divergence.
- **Casual mutation** via the persistence API, via **append-only SQLite triggers**
  that reject `UPDATE`/`DELETE` on the ledger tables. This stops accidental and
  unprivileged tampering through the normal connection; the hash chain is the
  defense-in-depth that survives an attacker who bypasses the triggers.

## What AuditGate does NOT protect against (stated plainly)

- A privileged local attacker can **delete or replace the entire database file**,
  or drop the triggers (raw file/`sqlite_master` access) and **rewrite a fresh,
  internally-consistent forged chain.** Without record signing, the chain proves
  *internal consistency*, **not authenticity** — anyone who can recompute SHA-256
  can forge a valid-looking chain.
- A **compromised AuditGate process** can write false records *before* they are
  sealed.
- The chain proves **internal consistency, not completeness** — it cannot, on its
  own, detect a wholesale rollback to an earlier valid state.
- Tail-truncation detection depends on the local `ledger_seq.next_seq` counter.
  A privileged attacker who truncates the tail and rewrites that counter can make
  the remaining chain verify. The fix is the planned off-box chain-head export /
  external anchoring, not a stronger local counter.

## Trust assumptions

- Tool-descriptor fields (`direction`, `surface`, `data_class`, `default_risk`)
  are **declared by the operator, not detected.** AuditGate governs on declared
  sensitivity; mislabeling is a gap the operator owns.

## Hardening roadmap

1. **M4 (this milestone):** monotonic append-sequence + SHA-256 hash chain +
   append-only triggers + `auditgate verify` — detect in-place tampering,
   deletion, and reordering.
2. **Next:** **record signing** (HMAC or ed25519 with an operator-held key) so a
   continuation cannot be forged without the key — this is what upgrades the chain
   from *integrity* to *authenticity* — plus **exporting the chain head** to a
   separate trust domain.
3. **Future:** **external anchoring** (WORM bucket / transparency log) so a
   full-database swap or rollback becomes detectable across trust domains.

## Operational guidance

- Run the ledger database where the governed agent cannot write to it
  out-of-band.
- Ship the chain head off-box on a schedule.
- Treat `verify` failure as an incident, not a warning.
