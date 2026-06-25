# M8 — the MCP proxy (governing an agent's tool calls)

This is where "leads with MCP" gets its code. M8 puts AuditGate in front of an MCP
server: it intercepts `tools/call`, governs the call, and forwards it / asks for
approval / just logs it — so an agent earns the right to run its *proven* tool calls
automatically while the risky and novel ones still go to a human, with a receipt for
each.

## Two pieces

### 1. `Governor.govern(action)` — the live decision (the load-bearing part)

`Governor.evaluate()` routes at the `report_only` floor (it has no history), so it
can never return `executed_auto`. The proxy needs the *earned* decision: route the
incoming call at its category's **derived** level. That's `govern()` — the executor
surface deferred since M2.

The clean implementation is replay-based and correct by construction:

```python
def govern(self, action):
    events = self.store.replay_events() + [self._event_for(action)]
    decision = replay(events, self.policy).decisions[-1]  # routed at the derived level
    self.store.append(...)                                # persist the action
    return decision
```

Routing the appended call through `replay` means **`govern()` agrees with
`auditgate replay` verdict-for-verdict** — one source of truth, no parallel routing
logic. (Perf: this replays the ledger per call, O(ledger). Fine for a thin proxy; a
materialized category cache is a future optimization, not M8.)

The proxy maps the verdict to an MCP response:

- `executed_auto` → forward the call to the underlying server, return its result
- `suggested` / `escalated` → do **not** call the tool; return "approval required"
- `reported_only` → "logged, not executed"
- `denied` → refuse

### 2. The thin proxy (`auditgate.mcp.proxy`) — SDK-free core

Map `tools/call (name, arguments)` -> `Action` (name -> type/tool, arguments ->
params, pick a `target` - the repeating identity, so novelty works), call
`govern`, return the mapped response, and forward only when the verdict is
`executed_auto`. The MCP SDK is an **optional dependency** so the core install
stays light:

```toml
[project.optional-dependencies]
mcp = ["mcp>=1.0"]
```

`pip install auditgate[mcp]` for the proxy.

## Scope guardrail (unchanged)

AuditGate governs tool calls; it never connects to SaaS systems. The proxy forwards
to whatever MCP server you put behind it — it doesn't implement the tools.

## What ships in M8

- `Governor.govern(action)` implements the replay-based live decision bridge and
  persists every governed call.
- `auditgate.mcp.proxy` provides SDK-free helpers:
  - `action_from_tool_call(...)`
  - `response_for_decision(...)`
  - `GovernedToolProxy`
- `examples/mcp_proxy/` demonstrates the replay shape.
- `auditgate[mcp]` declares the optional SDK dependency; the core install remains
  SDK-free.

## Tests

- `govern()` matches `replay()` verdict-for-verdict over the same sequence — engine,
  no SDK (the red tests below).
- after a category earns `auto` through `govern()`, a familiar routine call
  auto-executes but a novel one does not.
- each governed call is persisted.
- the verdict -> MCP-response mapping is exercised without the SDK.
- an SDK adapter can sit on top of `GovernedToolProxy` without changing the engine
  path.
