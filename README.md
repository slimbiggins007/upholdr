# AuditGate

**A governor for risky AI/agent tool calls — with a tamper-evident audit trail.**

> **AuditGate governs tool calls; it never connects to SaaS systems.**
> It is the control layer that decides what an agent may do automatically, what
> needs human approval, and what is only logged. It is *not* an integration / iPaaS
> platform — it never ships connectors and never talks to Shopify, Slack, HubSpot,
> and so on. You (or an aggregator like MCP / Composio / Pipedream) bring the
> tools; AuditGate decides what's allowed.

AuditGate gives an agent **graduated autonomy**: an action starts in `report_only`
(logged, never executed), and a *category* of action earns its way up the ladder to
`suggest` and finally `auto` only after it accumulates clean, logged evidence —
**per risk category, never globally.** Novel or high-risk actions are escalated even
inside an otherwise-automated category, and the engine **fails closed** when data is
missing or a tool is unknown. The audit trail is the product — a SQLite ledger
sealed by a tamper-evident hash chain.

## How it compares

- **vs OPA / Cedar** — those are stateless-per-decision policy engines (allow/deny
  now). AuditGate adds the *temporal* layer they don't model: autonomy earned
  across sessions, promotion/demotion evidence, and a reproducible ledger. It can
  sit *alongside* a policy engine, not replace it.
- **vs LangSmith / Langfuse** — those *observe* agent runs; AuditGate *gates* them.
- **vs human-in-the-loop libraries** — those ask forever; AuditGate's point is to
  ask *less* over time, with receipts to justify it.

## Status: M8 (MCP proxy)

This repo implements the M1 end-to-end slice:

    Action  ->  Gate(s)  ->  Decision  ->  SQLite ledger row

M2 adds deterministic replay and a derived per-category ladder:

    ordered action log + policy config  ->  decisions + final category state

Clean routine observations can promote a category all the way to `auto`. Clean
elevated observations can promote a category to `suggest`, but they do not unlock
auto-execution; high-risk or fail-closed observations stay escalated. Operator
overrides are recorded in the ledger and demoting override kinds (`reject` /
`reverse`) reset promotion counters with a clean-observation cooldown rather than
locking the category forever. Persisted evaluations and overrides can be exported
as a deterministic replay log, so operator feedback feeds the same derived ladder.
M5 adds the access/data gate-pack (data-confidence, reversibility, exposure,
blast-radius, and evidence-layer novelty). M6 adds the operator surface:
`auditgate status`, `auditgate categories`, and a static HTML report that renders
the same replay-derived ladder state plus ledger verification status. M7 adds
policy-declared gate-pack selection and a `refunds` pack that scores refund amount,
proving the engine is not tied to the access/data domain. M8 adds the live
governance bridge (`Governor.govern(...)`) and an SDK-free MCP proxy core that
maps tool calls to AuditGate actions and only forwards calls when the verdict is
`executed_auto`.

Reserved for later milestones (see [`docs/ROADMAP.md`](docs/ROADMAP.md)):
release polish (M9).

## Quickstart

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Evaluate the first sample action against the sample policy; append a ledger row:
auditgate evaluate \
  --file examples/access_actions.jsonl \
  --policy examples/policies/access_data.policy.yaml \
  --db ./auditgate.db

# Record operator feedback against a persisted evaluation:
auditgate override 1 \
  --kind reject \
  --operator alice@example.com \
  --reason "wrong data range" \
  --db ./auditgate.db

# Replay persisted evaluations + overrides from the ledger:
auditgate replay \
  --db ./auditgate.db \
  --policy examples/policies/access_data.policy.yaml

# Verify the ledger hash chain:
auditgate verify --db ./auditgate.db

# Summarize the ledger and derived category state:
auditgate status \
  --db ./auditgate.db \
  --policy examples/policies/access_data.policy.yaml

auditgate categories \
  --db ./auditgate.db \
  --policy examples/policies/access_data.policy.yaml

# Write a static operator report:
auditgate report \
  --db ./auditgate.db \
  --policy examples/policies/access_data.policy.yaml \
  --out report.html

# Replay a log deterministically and watch one category climb the ladder:
auditgate replay \
  examples/ladder_actions.jsonl \
  --policy examples/policies/tiny_ladder.policy.yaml

# Replay the refunds generality proof:
auditgate replay \
  examples/refunds/actions.jsonl \
  --policy examples/refunds/policy.yaml

# Replay the MCP proxy shape:
auditgate replay \
  examples/mcp_proxy/actions.jsonl \
  --policy examples/mcp_proxy/policy.yaml

pytest -q
```

A known tool resolves to `reported_only` (a new category starts at the bottom of
the ladder). An **unknown tool fails closed** to `escalated`. Every evaluation is
written to the SQLite ledger through `auditgate evaluate`; `auditgate replay`
derives ladder state in memory from the ordered log and policy.

## The tool descriptor registry

AuditGate judges risk from *declared* metadata about each tool — never by calling
it. See [`examples/policies/access_data.policy.yaml`](examples/policies/access_data.policy.yaml):

```yaml
tools:
  hubspot.export_contacts:
    direction: read
    surface: internal
    data_class: customer_pii
    default_risk: high
```

`data_class` is **declared by you, not detected** — mislabeling it is a governance
gap you own. An unregistered tool is treated as worst-case and fails closed.

Policies may also select a domain gate-pack. If omitted, AuditGate uses
`access_data`; the refunds recipe uses `pack: refunds`:

```yaml
pack: refunds
```

For MCP proxy work, the SDK dependency is optional:

```bash
pip install "auditgate[mcp]"
```

## License & security

Apache-2.0 ([`LICENSE`](LICENSE)). Security policy: [`SECURITY.md`](SECURITY.md).
Threat model (the ledger is tamper-*evident*, not tamper-*proof*):
[`docs/threat-model.md`](docs/threat-model.md).
