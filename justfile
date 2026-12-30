# Task runner for the whole workspace. Install `just`: https://github.com/casey/just
# Run `just` with no args to list every recipe.
#
# Projects are <name>_agent (FastAPI) and <name>_app (Vite + React) folders made by the generator
# below, so one set of recipes takes the project name instead of each project getting its own.

set shell := ["bash", "-cu"]

default:
    @just --list

# ── New projects ─────────────────────────────────────────────────────────

# Create <name>_agent/, a FastAPI service. Add --db for db/models, db/repositories and DATABASE_URL,
# and --mcp for an MCP server at /mcp that customers sign in to through mcp-simplr (DEPLOY.md).
new-agent name *flags:
    uv run --no-project python scripts/new_project.py agent {{name}} {{flags}}

# Create <name>_app/, a Vite + React app.
new-app name:
    uv run --no-project python scripts/new_project.py app {{name}}

# ── Agents (each backend/ is its own uv project with its own .venv) ─────────

run-agent name:
    cd {{name}}_agent/backend && uv run uvicorn main:app --reload --port 8000

test-agent name:
    cd {{name}}_agent/backend && uv run pytest

# ── Apps ─────────────────────────────────────────────────────────────────

run-app name:
    cd {{name}}_app && npm run dev

build-app name:
    cd {{name}}_app && npm run build

# ── Store plugin (plugin/README.md is the plugin's own; PLUGIN.md explains the build) ─────────

# Build plugin/ for both stores: dist/claude/ (Claude) and dist/openai/plugin.zip (ChatGPT and Codex).
build-plugin:
    uv run --no-project python scripts/build_plugin.py

# Check the plugin against both stores' rules before you submit it. Flags: --no-review (skip Claude reading the texts).
check-store *flags:
    uv run --no-project python scripts/check_store.py {{flags}}

# Measure check-store on its golden set. Add --review after changing scripts/store_check/reviewer_prompt.md.
eval-store-check *flags:
    uv run --no-project python scripts/eval_store_check.py {{flags}}

# ── Repo-wide tooling ────────────────────────────────────────────────────

# One-time local setup: wires up the pre-commit hook (layout check blocks; dangling refs warn).
install-hooks:
    git config core.hooksPath .githooks

# Layout check (.claude/rules/project-layout.md). No args: every project; or name projects to check.
check-layout *projects:
    uv run --no-project python scripts/check_layout.py {{projects}}

# After editing an *_agent/backend/.env.example: list its settings in the deploy workflow.
update-deploy-workflow:
    uv run --no-project python scripts/sync_deploy_settings.py --update-workflow

# Warn-only dangling-reference check: staged deletions vs HEAD, grepped
# against the index (what the commit will actually contain, not the
# working tree). This is what .githooks/pre-commit runs automatically;
# call it directly to check before staging, or pass a `range` of two refs
# as one quoted arg to check deletions between two refs instead.
check-dangling-refs range="":
    uv run --no-project python scripts/check_dangling_refs.py {{ if range == "" { "" } else { "--range " + range } }}

# Tests for scripts/ (layout check, generator, deploy settings copy). Only pytest is needed.
test-scripts:
    uv run --no-project --with pytest python -m pytest scripts/tests
