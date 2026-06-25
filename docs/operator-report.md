# M6 — the operator surface (status / categories / report)

M1–M5 built the engine and the sealed ledger. M6 makes it **visible**: three CLI
commands and a static HTML report that turn the ledger + derived ladder into
something a person (or someone reading the repo) can actually look at. No server.

## Commands

- **`auditgate status --db … --policy …`** — one-screen summary: total
  evaluations, number of categories, verdict breakdown (auto / suggested /
  reported_only / escalated), override count, and the `verify` result
  (intact / tampered).
- **`auditgate categories --db … --policy …`** — the promotion-readiness table,
  one row per category: current level, clean / routine-clean counts, distinct
  sessions, overrides, cooldown remaining.
- **`auditgate report --db … --policy … --out report.html`** — a static HTML
  operator report: recent decisions, the per-category promotion-readiness table,
  the override / incident log, gate health (verdict distribution), and the ledger
  `verify` status up top.

## Load-bearing requirement: one source of truth

`status` / `categories` / `report` **must derive ladder state by replaying the
ledger** — `Store.replay_events()` → `replay()` → `final_levels` — the *same*
derivation `auditgate replay` uses. Do **not** recompute levels independently, or
the report and the engine can disagree. The report should also surface
`Store.verify()` so the operator sees tamper-evidence status alongside the data.

## Two design notes

- **Policy is required at report time.** The ledger doesn't persist thresholds, so
  these commands take `--policy` (consistent with `auditgate replay --db`). Future
  option: persist a policy hash/snapshot in the ledger so the report is
  self-contained; for now, pass `--policy`.
- **Escape rendered strings.** The report renders operator- and agent-supplied
  values (category keys, action targets, override reasons, operators) into HTML.
  Run them through `html.escape` — a report that's judged on security shouldn't be
  an injection vector. Plain stdlib string templating is enough for a static page;
  reach for `jinja2` only if you want it (it'd be a new dependency with
  autoescaping on).

## Tests to add (M6)

- `status` exits 0 and reports the evaluation/category counts.
- `categories` exits 0 and shows each category with its derived level.
- `report --out` writes an HTML file containing the categories and their levels.
- (recommended) the level shown matches `replay(store.replay_events(), policy)` —
  the single-source-of-truth check.
