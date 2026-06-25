# AuditGate threat model (DRAFT — to be completed before M4)

> **Status: placeholder.** The hash-chain / sealing code this describes lands in
> M4; this document must be finalized *before* that code so the claims and the
> implementation agree. Underselling here is the credible move.

## Asset

The decision ledger (evaluations, gate results, overrides) and the integrity of
per-category promotion state.

## What AuditGate detects (tamper-evidence)

- In-place record edits, tail truncation, and reordering — via an append-only
  schema plus a SHA-256 hash chain; `auditgate verify` recomputes the chain from
  genesis and reports the first divergence.

## What AuditGate does NOT protect against (stated plainly)

- A privileged local attacker can delete or replace the whole DB file, bypass
  SQLite triggers with raw file writes, or run a parallel forged chain.
- A compromised AuditGate process can write false records *before* sealing.
- The chain proves internal consistency — **not** authenticity or completeness.

## Trust assumptions

- Tool-descriptor fields (`direction`, `surface`, `data_class`, `default_risk`)
  are **declared by the operator, not detected.** AuditGate governs on declared
  sensitivity; mislabeling is a gap the operator owns.

## Hardening roadmap

1. **M4:** append-only triggers + hash chain + `verify` (detect in-place tampering).
2. **Next:** per-record / per-segment signing (HMAC or ed25519) so a continuation
   cannot be forged without the key, plus exporting the chain head to a separate
   trust domain.
3. **Future:** external anchoring (WORM bucket / transparency log) so full-DB
   swaps and rollbacks become detectable.

## Operational guidance

- Run the ledger DB where the governed agent cannot write to it out-of-band.
- Ship the chain head off-box.

## TODO before M4

- [ ] Finalize record canonicalization for hashing.
- [ ] Decide the signing scheme and key custody.
- [ ] Specify `auditgate verify` output and exit codes.
