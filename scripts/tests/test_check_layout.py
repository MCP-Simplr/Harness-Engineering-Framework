import io
import json
from pathlib import Path

import pytest

import check_layout
from check_layout import check_repo, project_for_file, run_cli, run_hook

DEMO = "demo_agent/backend"
STORE = "store_agent/backend"


def messages(root: Path) -> list[str]:
    return [violation.format(root) for violation in check_repo(root)]


def write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def append(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8")


def test_generated_projects_pass(repo):
    assert messages(repo) == []


@pytest.mark.parametrize("code", [
    "import os\nVALUE = os.getenv('X')\n",
    "import os as system\nVALUE = system.environ['X']\n",
    "from os import environ\n",
    "from dotenv import load_dotenv\n",
])
def test_env_reads_outside_config_are_flagged(repo, code):
    write(repo, f"{DEMO}/services/health/reader.py", code + "class Reader:\n    pass\n")

    assert any("read settings from config.py" in message for message in messages(repo))


@pytest.mark.parametrize("code", [
    "import os.path\nVALUE = os.environ['X']\n",
    "from pydantic_settings import BaseSettings\n",
    "import pydantic_settings\n",
])
def test_other_env_readers_outside_config_are_flagged(repo, code):
    write(repo, f"{DEMO}/services/health/shadow.py", code + "class Shadow:\n    pass\n")

    assert any("shadow.py" in message and "read settings from config.py" in message for message in messages(repo))


def test_env_reads_in_tests_are_allowed(repo):
    write(repo, f"{DEMO}/tests/test_env.py", "import os\nos.environ['X'] = '1'\n")

    assert messages(repo) == []


def test_service_file_with_two_classes_and_a_function(repo):
    write(repo, f"{DEMO}/services/health/extra.py", "class One:\n    pass\n\nclass Two:\n    pass\n\ndef helper():\n    pass\n")

    found = messages(repo)
    assert f"{DEMO}/services/health/extra.py:4: a services file holds exactly one public class (found 2)" in found
    assert any("move helper() into the class" in message for message in found)


def test_service_with_a_router_is_flagged(repo):
    write(repo, f"{DEMO}/services/health/routes.py",
          "from fastapi import APIRouter\n\nclass Routes:\n    router = APIRouter()\n")

    assert f"{DEMO}/services/health/routes.py:1: services hold no routes; routers go in endpoints/" in messages(repo)


def test_endpoint_without_router_or_with_a_class(repo):
    write(repo, f"{DEMO}/endpoints/health/bad.py", "class Handler:\n    pass\n")

    found = messages(repo)
    assert f"{DEMO}/endpoints/health/bad.py: define a module-level router = APIRouter(...)" in found
    assert any("endpoints hold a router only; move class Handler" in message for message in found)


def test_models_accept_pydantic_and_enums_only(repo):
    write(repo, f"{DEMO}/models/order.py", (
        "from enum import StrEnum\nfrom pydantic import BaseModel\nfrom models.health import HealthResponse\n\n"
        "class Status(StrEnum):\n    OPEN = 'open'\n\n"
        "class Order(BaseModel):\n    status: Status\n\n"
        "class Detailed(Order):\n    note: str\n\n"
        "class Wrapped(HealthResponse):\n    pass\n\n"
        "class Plain(object):\n    pass\n"
    ))

    assert messages(repo) == [f"{DEMO}/models/order.py:17: models/ holds Pydantic models only; Plain subclasses object"]


def test_models_reject_plain_and_decorated_classes(repo):
    write(repo, f"{DEMO}/models/plain.py", (
        "from dataclasses import dataclass\nfrom enum import Enum\n\n"
        "class Status(str, Enum):\n    OPEN = 'open'\n\n"
        "class Other:\n    pass\n\n"
        "@dataclass\nclass Point:\n    x: int\n"
    ))

    found = messages(repo)
    assert not any("Status" in message for message in found)
    assert f"{DEMO}/models/plain.py:7: models/ holds Pydantic models only; Other must subclass BaseModel or an Enum" in found
    assert any("plain.py:11" in message and "Point a BaseModel, not a decorated class" in message for message in found)


def test_main_registering_a_route_without_a_decorator(repo):
    append(repo, f"{DEMO}/main.py", "\napp.add_api_route('/x', lambda: 1)\n")

    assert any("main.py" in message and "routes go in endpoints/" in message for message in messages(repo))


def test_main_holds_wiring_only(repo):
    append(repo, f"{DEMO}/main.py", "\n\nclass Thing:\n    pass\n\n\n@app.get('/x')\ndef x():\n    return 1\n")

    found = messages(repo)
    assert any("main.py is wiring only; move class Thing" in message for message in found)
    assert any("routes go in endpoints/" in message for message in found)


def test_constants_hold_values_only(repo):
    append(repo, f"{DEMO}/constants.py", "\n\ndef compute():\n    return 1\n")

    assert any("constants.py holds values only; move compute" in message for message in messages(repo))


@pytest.mark.parametrize("relative, expected", [
    ("utils.py", "only main.py, config.py and constants.py live in backend/"),
    ("helpers/tool.py", "helpers/ is not part of the layout"),
    ("services/flat.py", "services files go in services/<domain>/<name>.py"),
    ("endpoints/a/b/c.py", "endpoints files go in endpoints/<area>/<name>.py"),
    ("models/nested/x.py", "models files go in models/<domain>.py"),
])
def test_misplaced_files(repo, relative, expected):
    write(repo, f"{DEMO}/{relative}", "VALUE = 1\n")

    assert any(message.startswith(f"{DEMO}/{relative}: {expected}") for message in messages(repo))


def test_settings_and_env_example_must_match(repo):
    config = repo / DEMO / "config.py"
    config.write_text(config.read_text(encoding="utf-8").replace(
        '    log_level: str = "INFO"\n', '    log_level: str = "INFO"\n    api_key: str\n'), encoding="utf-8")
    append(repo, f"{DEMO}/.env.example", "UNUSED=1\nLOG_LEVEL=DEBUG\nnot a setting\n")

    found = messages(repo)
    assert any(message.startswith(f"{DEMO}/config.py:") and "API_KEY is missing from .env.example" in message for message in found)
    assert any("UNUSED is not a Settings field" in message for message in found)
    assert any("LOG_LEVEL is listed twice" in message for message in found)
    assert any("expected KEY=value" in message for message in found)


def test_missing_required_files(repo):
    (repo / DEMO / "constants.py").unlink()

    assert any(message == f"{DEMO}: missing constants.py" for message in messages(repo))


def test_syntax_error_reports_its_line(repo):
    write(repo, f"{DEMO}/services/health/broken.py", "class Broken:\n    def x(:\n")

    assert any(message.startswith(f"{DEMO}/services/health/broken.py:2: cannot parse") for message in messages(repo))


def test_db_needs_a_database_url_setting(repo):
    (repo / "demo_agent/backend/db").mkdir()

    assert any("db/ exists, so Settings needs a database_url field" in message for message in messages(repo))


def test_db_table_and_repository_rules(repo):
    write(repo, f"{STORE}/db/models/item.py", (
        "from enum import StrEnum\nfrom db.base import Base\n\nclass ItemKind(StrEnum):\n    BOOK = 'book'\n\n"
        "class Item(Base):\n    __tablename__ = 'items'\n"
    ))
    write(repo, f"{STORE}/db/models/two.py", "class A:\n    pass\n\nclass B:\n    pass\n")
    write(repo, f"{STORE}/db/models/nameless.py", "class Nameless:\n    pass\n")
    write(repo, f"{STORE}/db/repositories/items.py", "class ItemRepository:\n    pass\n\nclass Other:\n    pass\n")
    write(repo, f"{STORE}/db/stray.py", "VALUE = 1\n")

    found = messages(repo)
    assert not any("db/models/item.py" in message for message in found)
    assert f"{STORE}/db/models/two.py: a db/models file holds exactly one table class (found 2)" in found
    assert f"{STORE}/db/models/nameless.py:1: Nameless has no __tablename__" in found
    assert any("db/repositories/items.py:4: a db/repositories file holds exactly one public class" in message for message in found)
    assert any(message.startswith(f"{STORE}/db/stray.py: db/ holds base.py") for message in found)


def test_db_rules_only_apply_when_db_exists(repo):
    assert not (repo / DEMO / "db").exists()
    assert "DATABASE_URL" not in (repo / DEMO / ".env.example").read_text(encoding="utf-8")

    assert messages(repo) == []


def test_wrongly_named_project_folder(repo):
    write(repo, "billing/pyproject.toml", "")
    write(repo, "docs/readme.md", "")

    assert messages(repo) == ["billing: project folders are named <name>_agent or <name>_app (create them with just new-agent / just new-app)"]


def test_app_rules(repo):
    append(repo, "demo_app/.env.example", "API_SECRET=x\n")
    write(repo, "demo_app/src/Other.tsx", "// import.meta.env is read in config.ts\nexport const url = import.meta.env.VITE_API_URL;\n")
    write(repo, "demo_app/node_modules/pkg/index.js", "import.meta.env\n")

    found = messages(repo)
    assert any(message.startswith("demo_app/.env.example:3: API_SECRET: app settings start with VITE_") for message in found)
    assert "demo_app/src/Other.tsx:1: read settings in src/config.ts only" not in found
    assert "demo_app/src/Other.tsx:2: read settings in src/config.ts only" in found
    assert not any("node_modules" in message for message in found)


def test_app_missing_config_module(repo):
    (repo / "demo_app/src/config.ts").unlink()

    assert "demo_app: missing src/config.ts" in messages(repo)


def test_project_for_file(repo):
    assert project_for_file(repo, str(repo / DEMO / "main.py")) == repo / "demo_agent"
    assert project_for_file(repo, str(repo / "README.md")) is None
    assert project_for_file(repo, str(repo / "scripts" / "x.py")) is None
    assert project_for_file(repo, str(repo.parent / "elsewhere_agent" / "x.py")) is None


def run_hook_with(monkeypatch, root: Path, payload) -> int:
    text = payload if isinstance(payload, str) else json.dumps(payload)
    monkeypatch.setattr("sys.stdin", io.StringIO(text))
    return run_hook(root)


def test_hook_reports_violations_to_claude(repo, monkeypatch, capsys):
    write(repo, f"{DEMO}/utils.py", "VALUE = 1\n")

    exit_code = run_hook_with(monkeypatch, repo, {"tool_input": {"file_path": str(repo / DEMO / "utils.py")}})

    assert exit_code == check_layout.HOOK_BLOCKING_EXIT
    assert "utils.py: only main.py" in capsys.readouterr().err


@pytest.mark.parametrize("payload", [
    "not json", "[1]", {"tool_input": {}}, {"tool_input": "x"}, {"tool_input": {"file_path": 3}},
    {"tool_input": {"file_path": "README.md"}},
])
def test_hook_ignores_other_files_and_bad_input(repo, monkeypatch, payload):
    assert run_hook_with(monkeypatch, repo, payload) == 0


def test_hook_is_quiet_for_a_clean_project(repo, monkeypatch):
    assert run_hook_with(monkeypatch, repo, {"tool_input": {"file_path": str(repo / DEMO / "main.py")}}) == 0


def test_cli_exit_codes(repo, capsys):
    assert run_cli(repo, []) == 0
    assert run_cli(repo, ["missing_agent"]) == 2
    write(repo, f"{DEMO}/utils.py", "VALUE = 1\n")
    assert run_cli(repo, ["demo_agent"]) == 1
    assert run_cli(repo, ["store_agent", "demo_app"]) == 0
    assert "1 layout problem(s)" in capsys.readouterr().out
