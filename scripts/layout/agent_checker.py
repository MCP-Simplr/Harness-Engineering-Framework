"""Layout rules for a `<name>_agent` project (see .claude/rules/project-layout.md)."""
from __future__ import annotations

import ast
from pathlib import Path

from layout.env_file import read_env_keys
from layout.python_source import PythonSource, base_name, settings_classes, settings_fields
from layout.violation import Violation

REQUIRED_FILES = ("main.py", "config.py", "constants.py", ".env.example", "Dockerfile", "pyproject.toml")
REQUIRED_DIRS = ("services", "endpoints", "models", "tests")
ROOT_FILES = {"main.py": "main", "config.py": "config", "constants.py": "constants", "__init__.py": "init"}
PACKAGES = {"db", "services", "endpoints", "models", "tests"}
DB_SUPPORT_FILES = {"__init__.py", "base.py", "session.py"}
# package -> (kind, path depth including the file, where its files go)
CODE_PACKAGES = {
    "services": ("service", 3, "services/<domain>/<name>.py"),
    "endpoints": ("endpoint", 3, "endpoints/<area>/<name>.py"),
    "models": ("model", 2, "models/<domain>.py"),
}
ENUM_BASES = {"Enum", "StrEnum", "IntEnum"}
# Pydantic model bases, plus the Enum types a model's fields use.
MODEL_BASES = {"BaseModel", "RootModel", "Generic"} | ENUM_BASES
# Value types an Enum may mix in, as in `class Status(str, Enum)`.
ENUM_MIXINS = {"str", "int"}
# Never descend into tool output or virtualenvs.
SKIPPED_DIRS = {".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", "node_modules", "dist", "build"}
DATABASE_SETTING = "DATABASE_URL"


class AgentChecker:
    """Checks one `<name>_agent/backend/` tree. `check()` returns every violation found."""

    def __init__(self, project: Path) -> None:
        self.project = project
        self.backend = project / "backend"
        self.has_db = (self.backend / "db").is_dir()

    def check(self) -> list[Violation]:
        if not self.backend.is_dir():
            return [Violation(self.project, None, "missing backend/ (create projects with: just new-agent <name>)")]
        violations = self._check_required()
        for path in self._python_files():
            violations += self._check_python_file(path)
        violations += self._check_settings()
        return violations

    def _check_required(self) -> list[Violation]:
        violations = []
        for name in REQUIRED_FILES:
            if not (self.backend / name).is_file():
                violations.append(Violation(self.backend, None, f"missing {name}"))
        for name in REQUIRED_DIRS:
            if not (self.backend / name).is_dir():
                violations.append(Violation(self.backend, None, f"missing {name}/"))
        return violations

    def _python_files(self) -> list[Path]:
        files = []
        for path in sorted(self.backend.rglob("*.py")):
            if not SKIPPED_DIRS.intersection(path.relative_to(self.backend).parts):
                files.append(path)
        return files

    def _check_python_file(self, path: Path) -> list[Violation]:
        parts = path.relative_to(self.backend).parts
        kind, placement_error = self._kind(parts)
        if placement_error:
            return [Violation(path, None, placement_error)]
        try:
            source = PythonSource.parse(path)
        except SyntaxError as error:
            return [Violation(path, error.lineno, f"cannot parse: {error.msg}")]
        violations = []
        if kind not in ("config", "test"):
            for line in source.env_access_lines():
                violations.append(Violation(path, line, "read settings from config.py, not the environment directly"))
        rule = KIND_RULES.get(kind)
        if rule:
            violations += rule(source)
        return violations

    def _kind(self, parts: tuple[str, ...]) -> tuple[str, str | None]:
        """Which part of the layout a file belongs to, or an error saying where it should go."""
        if len(parts) == 1:
            if parts[0] in ROOT_FILES:
                return ROOT_FILES[parts[0]], None
            return "", "only main.py, config.py and constants.py live in backend/; move this into services/<domain>/"
        top = parts[0]
        if top not in PACKAGES:
            return "", f"{top}/ is not part of the layout; use services/, endpoints/, models/ or db/"
        if top == "tests":
            return "test", None
        if parts[-1] == "__init__.py":
            return "init", None
        if top == "db":
            return self._db_kind(parts)
        kind, depth, where = CODE_PACKAGES[top]
        if len(parts) != depth:
            return "", f"{top} files go in {where}"
        return kind, None

    @staticmethod
    def _db_kind(parts: tuple[str, ...]) -> tuple[str, str | None]:
        if len(parts) == 2 and parts[1] in DB_SUPPORT_FILES:
            return "db_support", None
        if len(parts) == 3 and parts[1] == "models":
            return "db_table", None
        if len(parts) == 3 and parts[1] == "repositories":
            return "db_repository", None
        return "", "db/ holds base.py, session.py, models/<table>.py and repositories/<aggregate>.py only"

    def _check_settings(self) -> list[Violation]:
        config_path = self.backend / "config.py"
        env_path = self.backend / ".env.example"
        if not config_path.is_file() or not env_path.is_file():
            return []
        try:
            source = PythonSource.parse(config_path)
        except SyntaxError:
            return []  # already reported by the per-file check
        classes = settings_classes(source)
        if len(classes) != 1:
            return [Violation(config_path, None, f"define exactly one BaseSettings class (found {len(classes)})")]
        fields = settings_fields(classes[0])
        env_keys, violations = read_env_keys(env_path)
        for name, line in fields.items():
            if name not in env_keys:
                violations.append(Violation(config_path, line, f"{name} is missing from .env.example"))
        for key, line in env_keys.items():
            if key not in fields:
                violations.append(Violation(env_path, line, f"{key} is not a Settings field in config.py"))
        if self.has_db and DATABASE_SETTING not in fields:
            violations.append(Violation(config_path, classes[0].lineno, "db/ exists, so Settings needs a database_url field"))
        return violations


def _check_main(source: PythonSource) -> list[Violation]:
    violations = [Violation(source.path, cls.lineno, f"main.py is wiring only; move class {cls.name} to services/ or models/")
                  for cls in source.classes()]
    for line in sorted(source.route_decorator_lines() + source.route_registration_lines()):
        violations.append(Violation(source.path, line, "routes go in endpoints/<area>/<name>.py, not main.py"))
    return violations


def _check_constants(source: PythonSource) -> list[Violation]:
    definitions = [*source.classes(), *source.public_functions()]
    return [Violation(source.path, node.lineno, f"constants.py holds values only; move {node.name} elsewhere")
            for node in definitions]


def _one_public_class(source: PythonSource, what: str) -> list[Violation]:
    classes = source.public_classes()
    violations = []
    if len(classes) != 1:
        line = classes[1].lineno if len(classes) > 1 else None
        violations.append(Violation(source.path, line, f"a {what} file holds exactly one public class (found {len(classes)})"))
    for function in source.public_functions():
        violations.append(Violation(source.path, function.lineno,
                                    f"move {function.name}() into the class, or make it private (_{function.name})"))
    return violations


def _check_service(source: PythonSource) -> list[Violation]:
    violations = _one_public_class(source, "services")
    for line in sorted(set(source.api_router_lines() + source.route_decorator_lines())):
        violations.append(Violation(source.path, line, "services hold no routes; routers go in endpoints/"))
    return violations


def _check_repository(source: PythonSource) -> list[Violation]:
    return _one_public_class(source, "db/repositories")


def _check_endpoint(source: PythonSource) -> list[Violation]:
    violations = [Violation(source.path, cls.lineno, f"endpoints hold a router only; move class {cls.name} to services/ or models/")
                  for cls in source.classes()]
    if not source.defines_router():
        violations.append(Violation(source.path, None, "define a module-level router = APIRouter(...)"))
    return violations


def _is_enum(cls: ast.ClassDef) -> bool:
    return any(base_name(base) in ENUM_BASES for base in cls.bases)


def _check_model(source: PythonSource) -> list[Violation]:
    allowed = MODEL_BASES | source.names_imported_from_models()
    violations = []
    for cls in source.classes():
        if cls.decorator_list:
            violations.append(Violation(source.path, cls.lineno,
                                        f"models/ holds Pydantic models only; make {cls.name} a BaseModel, not a decorated class"))
        elif not cls.bases:
            violations.append(Violation(source.path, cls.lineno,
                                        f"models/ holds Pydantic models only; {cls.name} must subclass BaseModel or an Enum"))
        # `class Status(str, Enum)` is the usual way to give an Enum string values.
        class_allowed = allowed | ENUM_MIXINS if _is_enum(cls) else allowed
        for base in cls.bases:
            name = base_name(base)
            if name not in class_allowed:
                violations.append(Violation(source.path, cls.lineno,
                                            f"models/ holds Pydantic models only; {cls.name} subclasses {name or 'an expression'}"))
        allowed.add(cls.name)  # later classes may build on this one
    for function in source.public_functions():
        violations.append(Violation(source.path, function.lineno, f"models/ holds models only; move {function.name}() to services/"))
    return violations


def _check_table(source: PythonSource) -> list[Violation]:
    # An Enum a column uses may sit next to its table; every other class counts as a table.
    classes = [cls for cls in source.classes() if not _is_enum(cls)]
    if len(classes) != 1:
        return [Violation(source.path, None, f"a db/models file holds exactly one table class (found {len(classes)})")]
    table = classes[0]
    if not _has_tablename(table):
        return [Violation(source.path, table.lineno, f"{table.name} has no __tablename__")]
    return []


def _has_tablename(cls: ast.ClassDef) -> bool:
    for node in cls.body:
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue
        if any(isinstance(target, ast.Name) and target.id == "__tablename__" for target in targets):
            return True
    return False


KIND_RULES = {
    "main": _check_main,
    "constants": _check_constants,
    "service": _check_service,
    "endpoint": _check_endpoint,
    "model": _check_model,
    "db_table": _check_table,
    "db_repository": _check_repository,
}
