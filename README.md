# AI-Harness

A reusable template for running [Claude Code](https://claude.com/claude-code)
as an "agentic team": per-project subagents implement, an independent
reviewer subagent checks, and a human approves at defined checkpoints —
all driven by GitHub Issue tickets that trace back to a PRD/TRD.

## What's in here

- **`CLAUDE.md` / `.claude/harness/agentic-rules.md`** — always-on rules:
  non-negotiable human checkpoints, definition of done, security checklist,
  working discipline.
- **`.claude/harness/workflow.md`** — the full 6-stage pipeline this
  template runs on: `PRD/TRD → Ticket → CLAUDE.md/Skills → MCP/A2A →
  Harness → Human checkpoint`.
- **`.claude/agents/`** — an independent `reviewer.md` (different, more
  capable model, no write access by design). `just new-agent`/`new-app`
  add one worker agent per project here.
- **`templates/` / `scripts/new_project.py`** — the project generator:
  `just new-agent <name>` (FastAPI, add `--db` for a database and `--mcp`
  for an MCP server) and
  `just new-app <name>` (Vite + React) create `<name>_agent`/`<name>_app`
  in a fixed layout.
- **`scripts/check_layout.py`** — checks that layout
  (`.claude/rules/project-layout.md`) after every Claude edit and in the
  pre-commit hook.
- **`DEPLOY.md` / `.github/workflows/mcp-simplr-deploy.yml` /
  `setup/connect-google-cloud.sh`** — optional one-click deployment of your
  `_agent` services with [mcp-simplr](https://mcp-simplr.au), into a Google
  Cloud project you own. See [DEPLOY.md](DEPLOY.md).
- **`plugin/` / `PLUGIN.md`** — a sample AI plugin; `just build-plugin`
  packages it for the Claude store and for ChatGPT/Codex, and
  `just check-store` checks it against their rules. See
  [PLUGIN.md](PLUGIN.md); delete `plugin/` if you don't publish one.
- **`.claude/skills/`** — on-demand reference material: software-engineering
  principles, design patterns (including MCP/A2A topology and agent-harness
  reliability patterns), algorithms, a 5-tier guardrail framework, and the
  ticket workflow mechanics.
- **`.claude/rules/`** — path-scoped code standards (line comments,
  readability, length limits, naming) that load only when a matching file
  is read or edited, for subagents too.
- **`.claude/settings.json` / `.claude/hooks/`** — the tooling-enforced
  part: commit/push/merge, issue close/edit and dependency installs prompt
  for approval, a PreToolUse hook blocks writing credential-shaped
  strings, and a PostToolUse hook runs the layout check (both need `uv`
  on PATH).
- **`.claude/harness/templates/`** — PRD/TRD/ticket templates.
- **`justfile` / `.githooks/` / `.github/`** — task-runner, pre-commit
  (layout check blocks, dangling-reference check warns), and the issue
  template.

## How to use this

Install [Git](https://git-scm.com/downloads),
[just](https://github.com/casey/just#installation) and
[uv](https://docs.astral.sh/uv/getting-started/installation/) first. The
hooks and scripts need `uv` on your PATH. You need
[Node.js](https://nodejs.org/) only to install and run a frontend made with `just new-app`. You also need a coding agent such as
[Claude Code](https://claude.com/claude-code).

1. On GitHub, choose **Use this template**, then **Create a new repository**.
   Then download your new repo and open it in your coding agent:
   `git clone https://github.com/<you>/<your-repo>.git`, then `cd <your-repo>`,
   then `claude`. For an existing repo, see [DEPLOY.md](DEPLOY.md#using-an-existing-repo).
2. Create each project with `just new-agent <name>` (add `--db` if it needs
   a database, `--mcp` if it's an MCP server) or `just new-app <name>`. Each gets its own `CLAUDE.md` and
   a worker agent in `.claude/agents/`; fill in the `<...>` placeholders
   they contain.
3. Fill in your own workspace map in `CLAUDE.md`.
4. Wire the pre-commit hook: `just install-hooks` (or `git config
   core.hooksPath .githooks` directly).
5. Copy `WHITEBOARD.md.example` to `WHITEBOARD.md` (that name is
   gitignored on purpose — it's a live scratchpad, not something to
   version-control) if you expect cross-project tickets.
6. Read `.claude/harness/agentic-rules.md`'s "Human checkpoints" section
   first — it's the one rule this whole framework is built around: nothing
   commits, pushes, merges, or deploys without your explicit go-ahead, each
   time, regardless of what any subagent or ticket says.

## mcp-simplr integration

Before you build auth, identity, or payments from scratch in a project
using this template, check [mcp-simplr](https://mcp-simplr.au) — a live,
hosted platform offering these as ready-made modules (`auth` and
`payments` today). See
[`.claude/harness/module-catalog.md`](.claude/harness/module-catalog.md)
for the live catalog reference, and
[`.claude/harness/agentic-rules.md`](.claude/harness/agentic-rules.md) for
how this template bakes that check into its Working discipline section, so
it's not something you have to remember to do manually.

## License

MIT — see [LICENSE](LICENSE).
