---
paths:
  - "*_agent/**"
  - "*_app/**"
  - "templates/**"
  - "scripts/check_layout.py"
  - "scripts/layout/**"
---

# Project layout (tooling-enforced)

Every project is a top-level `<name>_agent/` (FastAPI service) or `<name>_app/` (Vite + React). Create
them with `just new-agent <name>` (add `--db` for a database, `--mcp` for an MCP server) or
`just new-app <name>`, never by hand.
`scripts/check_layout.py` checks the rules below. It runs after every Claude Write/Edit inside a
project (PostToolUse hook in `.claude/settings.json`) and in `.githooks/pre-commit` (blocks the commit).
Run it yourself with `just check-layout`.

**Why:** a fixed layout means any agent or person finds code in the same place in every project, and
the mcp-simplr deploy can build any project without per-project setup.

```
<name>_agent/
  CLAUDE.md
  backend/                          the Docker build context; all paths below are inside it
    main.py                         app wiring only: create the app, include routers, middleware
    config.py                       one pydantic-settings BaseSettings class; the only env reader
    constants.py                    fixed values only, no classes or functions
    .env.example                    every Settings field, upper-cased, no real values
    Dockerfile, pyproject.toml
    deploy.toml                     optional: Cloud Run instances, CPU, memory (DEPLOY.md "Service size")
    services/<domain>/<name>.py     one public class per file, no routes
    endpoints/<area>/<name>.py      a module-level router = APIRouter(...); handlers call services
    models/<domain>.py              Pydantic models (and the Enums they use) only
    tests/                          mirrors the tree above; anything goes here
    db/                             only with --db:
      base.py, session.py           the declarative Base, engine and session dependency
      models/<table>.py             one SQLAlchemy table class (with __tablename__) per file
      repositories/<aggregate>.py   one public repository class per file
    services/mcp/, endpoints/mcp/,  only with --mcp: the MCP server, its sign-in check
    models/mcp.py                   and its OAuth resource metadata (same rules as above)
<name>_app/
  package.json, .env.example        every key starts with VITE_ (public: it ends up in the browser)
  src/config.ts                     the only file that reads import.meta.env
```

Fixing a violation:
- **Env read outside `config.py`**: add a field to `Settings`, list it in `.env.example`, and call
  `get_settings().<field>`.
- **Two classes in a services file**: split into one file each in the same `services/<domain>/`.
- **Public helper function** in services/repositories: make it a method, or private (`_name`).
- **Settings and `.env.example` differ**: they must list the same names; add the missing side.
- **The deploy doesn't pass a setting** (or still passes a removed one): run `just update-deploy-workflow`
  and commit `.github/workflows/mcp-simplr-deploy.yml` with the change. Don't edit its settings block by hand.
- **A folder not in the tree** (`utils/`, `helpers/`): move the code into a service under
  `services/<domain>/`.
- **`db/` without `database_url`**: databases are added with the `DATABASE_URL` setting; add the field.

Private helpers (`_name`), `__init__.py` files and `tests/` aren't checked. An Enum a column uses may
sit in the same `db/models/` file as its table. The checker uses only the standard library (`ast`), so
it can't follow imports: a base class in `models/` must be imported from your own `models` package or
be one of BaseModel, RootModel, Generic or an Enum (`class Status(str, Enum)` is fine). It compares
Settings field names to `.env.example` as-is, so don't use `env_prefix` or field aliases in `config.py`.
