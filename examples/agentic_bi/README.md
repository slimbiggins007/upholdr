# Recipe: agentic BI

**The pitch, made concrete:** your agent can read business systems and send
outputs — but AuditGate decides what it may do **automatically**, what needs
**human approval**, and what is only **logged**, and it keeps a tamper-evident
receipt for every call.

AuditGate governs the tool calls; it never connects to Shopify, HubSpot, Slack, or
anything else. You (or an aggregator like MCP / Composio) bring the tools — this
recipe just declares them and lets AuditGate govern.

## The tools this agent can touch

| Tool | direction | surface | data_class | first-sight verdict |
|---|---|---|---|---|
| `google_sheets.read` | read | internal | internal_metrics | logged (low) |
| `shopify.orders_read` | read | internal | customer_pii | logged (elevated) |
| `hubspot.contacts_export` | read | internal | customer_pii | **escalated** (high) |
| `drive.read_folder` | read | internal | confidential | logged (elevated) |
| `slack.post_message` | write | internal | internal_comms | logged (elevated) |
| `email.send_external` | write | **external** | outbound_report | **escalated** (high) |

A brand-new category starts at `report_only`; high-risk calls (PII export, external
send) escalate from first sight; the rest are logged while they accumulate the
clean evidence that earns `suggest` and eventually `auto`.

## Run it

```bash
auditgate replay examples/agentic_bi/actions.jsonl \
  --policy examples/agentic_bi/policy.yaml
```

Each line prints the category, the level it was at, and the verdict. Run the same
log twice — the output is identical (deterministic replay).

## What M5 adds

Today this runs on the M4 engine, which scores by each tool's declared
`default_risk`. **M5's gate-pack makes risk vary per *action*** — e.g. a
`customer_level` orders read or a wildcard-scoped action scores higher than a
plain metric read on the *same* tool — so a category that has earned `auto` on
routine reads still escalates the genuinely risky call. See
[`docs/gate-pack.md`](../../docs/gate-pack.md).
