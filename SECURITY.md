# Security policy

## Reporting a vulnerability

Please report security issues privately to the maintainer (replace with a real
contact before publishing). Do not open public issues for security reports.

## What AuditGate's audit trail does and does not guarantee

AuditGate's ledger is designed to be **tamper-evident, not tamper-proof.**

- **Detects (planned, M4):** in-place edits, tail truncation, and reordering of
  ledger records, via an append-only SQLite schema and a SHA-256 hash chain that
  `auditgate verify` recomputes from genesis.
- **Does NOT protect against:** an attacker with filesystem or process access can
  delete or replace the entire database, or run a compromised AuditGate process
  that writes false records before sealing. The hash chain proves *internal
  consistency*, not authenticity or completeness.

See [`docs/threat-model.md`](docs/threat-model.md) for the full model and the
hardening roadmap (record signing, off-box chain-head export, external anchoring).

> **M1 note:** the hash chain is not implemented yet — the store is append-only by
> convention only. Treat the M1 ledger as non-authoritative.
