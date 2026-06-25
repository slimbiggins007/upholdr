# Recipe: MCP proxy

This is the positioning demo: AuditGate sits in front of an MCP server, maps
`tools/call` to an `Action`, runs `Governor.govern(...)`, and only forwards the
call when the verdict is `executed_auto`.

AuditGate does not implement the MCP tool. The backing server owns the tool; the
proxy only governs whether the call should be forwarded, held for approval, logged,
or denied.

## Run the replay shape

```bash
auditgate replay examples/mcp_proxy/actions.jsonl --policy examples/mcp_proxy/policy.yaml
```

The familiar `safe.read` call earns `auto`; the novel target is held by the
auto-ceiling.

## SDK note

The pure proxy core lives in `auditgate.mcp.proxy` and has no SDK dependency. The
MCP SDK is optional:

```bash
pip install "auditgate[mcp]"
```
