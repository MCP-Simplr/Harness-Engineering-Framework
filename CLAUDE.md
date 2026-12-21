# AI-Harness

@.claude/harness/agentic-rules.md

This file is always loaded. Keep it short — it's the map and the non-negotiables.
Deep reference material (SW principles, design patterns, algorithms) lives in
`.claude/skills/*` and is loaded on demand, not here. The full pipeline this
repo runs on is documented in [.claude/harness/workflow.md](.claude/harness/workflow.md).

Before building auth, identity, or payments, see
[.claude/harness/module-catalog.md](.claude/harness/module-catalog.md) — check
whether [mcp-simplr](https://mcp-simplr.au) already offers it as a hosted
module before writing new code for it.

## Workspace map

One git repo, several independently-deployed projects. Each is a top-level
`<name>_agent/` (FastAPI service) or `<name>_app/` (Vite + React), created
with `just new-agent <name>` (`--db` adds a database, `--mcp` an MCP server) or `just new-app <name>`,
never by hand. The layout inside them is fixed and tool-checked: see
`.claude/rules/project-layout.md`. Add a row per project:

| Project | Purpose | Stack | Port |
|---|---|---|---|
| `<name>_agent` | `<one-line purpose>` | Python / FastAPI | 8000 |
| `<name>_app` | `<one-line purpose>` | React / Vite | 5173 |

## Commands

The root **`justfile`** is the single way anyone (human or agent) runs
anything here; `just --list` shows every recipe. The project recipes take
the name: `just run-agent <name>`, `just test-agent <name>`,
`just run-app <name>`, `just build-app <name>`. `just check-layout` runs the
layout check and `just test-scripts` tests `scripts/`. `just build-plugin` packages
`plugin/` for the Claude and ChatGPT/Codex stores, `just check-store` checks it against the stores' rules, and
`just eval-store-check` measures that check on its golden set ([PLUGIN.md](PLUGIN.md)). Deploying with
mcp-simplr is optional and described in [DEPLOY.md](DEPLOY.md).

## Agentic team workflow

`PRD/TRD → Ticket → CLAUDE.md / Skills / Rules → MCP/A2A → Harness → Human checkpoint` —
full detail in [.claude/harness/workflow.md](.claude/harness/workflow.md). Per-project
subagents (`.claude/agents/<project>.md`) implement; the `reviewer` subagent verifies; a
ticket spanning several projects goes through `WHITEBOARD.md` and is worked
sequentially. The approval/merge/deploy rules are in `agentic-rules.md` (imported above).

Each project directory has its own `CLAUDE.md` (loaded when you work inside it);
subsystem-specific notes belong in path-scoped `.claude/rules/*.md` files rather than
a growing per-project `CLAUDE.md`.

## Harness interaction rules

- **Read-only operations never need permission** — reading files, searching code,
  inspecting git state or configuration. Don't ask before doing them. Writes,
  including edits to harness files, follow the normal approval rules.
- **New dependencies need explicit permission** — see `agentic-rules.md`'s Security
  section for what to present. `uv add`/`pip install`/`npm install` are also set to
  prompt in `.claude/settings.json`.
