"""A parsed .py file and the questions the layout rules ask about it (stdlib `ast` only)."""
from __future__ import annotations

import ast
from pathlib import Path

# os functions/attributes that read or change environment variables.
ENV_ATTRIBUTES = {"getenv", "getenvb", "environ", "environb", "putenv", "unsetenv"}
ROUTE_REGISTRATIONS = {"add_api_route", "add_route", "add_api_websocket_route", "add_websocket_route"}
# Libraries whose whole job is reading env vars; a second BaseSettings class would bypass config.py.
ENV_READER_MODULES = {"dotenv", "pydantic_settings"}
# Decorator method names that register a FastAPI route, e.g. @router.get(...).
ROUTE_METHODS = {"get", "post", "put", "patch", "delete", "options", "head", "trace", "api_route", "route", "websocket"}


def base_name(node: ast.expr) -> str:
    """Last name of a class base: `BaseModel`, `pydantic.BaseModel` and `RootModel[int]` give the bare name."""
    if isinstance(node, ast.Subscript):
        return base_name(node.value)
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ""


def is_public(name: str) -> bool:
    return not name.startswith("_")


class PythonSource:
    """One parsed Python file. Raises SyntaxError from `parse` when the file doesn't parse."""

    def __init__(self, path: Path, tree: ast.Module) -> None:
        self.path = path
        self.tree = tree

    @classmethod
    def parse(cls, path: Path) -> PythonSource:
        text = path.read_text(encoding="utf-8")
        return cls(path, ast.parse(text, filename=str(path)))

    def classes(self) -> list[ast.ClassDef]:
        return [node for node in self.tree.body if isinstance(node, ast.ClassDef)]

    def public_classes(self) -> list[ast.ClassDef]:
        return [node for node in self.classes() if is_public(node.name)]

    def public_functions(self) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
        functions = (ast.FunctionDef, ast.AsyncFunctionDef)
        return [node for node in self.tree.body if isinstance(node, functions) and is_public(node.name)]

    def env_access_lines(self) -> list[int]:
        """Lines that read the environment directly (os.getenv/environ, dotenv, pydantic_settings) instead of via config.py."""
        os_aliases = self._os_aliases()
        lines = []
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import) and any(alias.name.split(".")[0] in ENV_READER_MODULES for alias in node.names):
                lines.append(node.lineno)
            elif isinstance(node, ast.ImportFrom) and self._imports_env(node):
                lines.append(node.lineno)
            elif isinstance(node, ast.Attribute) and node.attr in ENV_ATTRIBUTES:
                if isinstance(node.value, ast.Name) and node.value.id in os_aliases:
                    lines.append(node.lineno)
        return sorted(set(lines))

    def route_decorator_lines(self) -> list[int]:
        lines = []
        for node in ast.walk(self.tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                is_call = isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
                if is_call and decorator.func.attr in ROUTE_METHODS:
                    lines.append(decorator.lineno)
        return lines

    def route_registration_lines(self) -> list[int]:
        """Lines registering a route without a decorator, e.g. app.add_api_route(...)."""
        lines = []
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in ROUTE_REGISTRATIONS:
                    lines.append(node.lineno)
        return lines

    def api_router_lines(self) -> list[int]:
        """Lines that mention APIRouter at all (import, call or attribute)."""
        lines = []
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Name) and node.id == "APIRouter":
                lines.append(node.lineno)
            elif isinstance(node, ast.Attribute) and node.attr == "APIRouter":
                lines.append(node.lineno)
            elif isinstance(node, ast.ImportFrom) and any(alias.name == "APIRouter" for alias in node.names):
                lines.append(node.lineno)
        return sorted(set(lines))

    def defines_router(self) -> bool:
        """True when a module-level assignment's value is an `APIRouter(...)` call."""
        for node in self.tree.body:
            value = node.value if isinstance(node, (ast.Assign, ast.AnnAssign)) else None
            if isinstance(value, ast.Call) and base_name(value.func) == "APIRouter":
                return True
        return False

    def names_imported_from_models(self) -> set[str]:
        """Names imported from this project's own models/ (absolute `models...` or a relative import)."""
        names = set()
        for node in self.tree.body:
            if not isinstance(node, ast.ImportFrom):
                continue
            module = node.module or ""
            if node.level > 0 or module == "models" or module.startswith("models."):
                names.update(alias.asname or alias.name for alias in node.names)
        return names

    def _os_aliases(self) -> set[str]:
        """Names bound to the os module: `import os`, `import os as x`, and `import os.path` (binds `os`)."""
        aliases = set()
        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Import):
                continue
            for alias in node.names:
                if alias.name == "os":
                    aliases.add(alias.asname or "os")
                elif alias.name.startswith("os.") and alias.asname is None:
                    aliases.add("os")
        return aliases

    @staticmethod
    def _imports_env(node: ast.ImportFrom) -> bool:
        module = node.module or ""
        if module.split(".")[0] in ENV_READER_MODULES:
            return True
        return module == "os" and any(alias.name in ENV_ATTRIBUTES for alias in node.names)


def settings_classes(source: PythonSource) -> list[ast.ClassDef]:
    """Classes that subclass pydantic-settings' BaseSettings."""
    return [cls for cls in source.classes() if any(base_name(base).endswith("BaseSettings") for base in cls.bases)]


def settings_fields(cls: ast.ClassDef) -> dict[str, int]:
    """{FIELD_NAME (upper-cased): line} for each annotated field, skipping model_config and ClassVars."""
    fields = {}
    for node in cls.body:
        if not isinstance(node, ast.AnnAssign) or not isinstance(node.target, ast.Name):
            continue
        name = node.target.id
        if name == "model_config" or not is_public(name) or base_name(node.annotation) == "ClassVar":
            continue
        fields[name.upper()] = node.lineno
    return fields
