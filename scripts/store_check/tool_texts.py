"""Finds the text an AI client reads about your MCP tools, by reading the server's code (nothing is run).

Covers `add_tool(...)`, `@....tool(...)`, `....tool(...)(function)` and `Tool(...)`, and the same for prompts and
resources: title, description or docstring, parameter descriptions, the
Pydantic models a tool takes or returns, and the server's own `instructions`. A text built while the server runs can't
be read; those places are listed in `unreadable`.
"""
from __future__ import annotations

import ast
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from store_check.finding import TextItem

_SKIPPED_FOLDERS = {"tests", "node_modules", "__pycache__"}
_SERVER_CLASSES = {"FastMCP", "MCPServer", "Server"}
_UNWRAPPED_CALLS = {"dedent", "cleandoc"}  # these take the text as their argument
_UNWRAPPED_METHODS = {"strip", "lstrip", "rstrip", "format"}  # these are called on the text
_DECORATORS = {"tool", "prompt", "resource"}
_ADDERS = {"add_tool", "add_prompt", "add_resource"}
_MAX_DEPTH = 10  # enough for real code; stops a constant defined through itself
_Function = (ast.FunctionDef, ast.AsyncFunctionDef)


@dataclass
class _Module:
    where: str
    tree: ast.Module
    constants: dict[str, ast.expr] = field(default_factory=dict)
    functions: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = field(default_factory=dict)


def _last_name(node: ast.expr | None) -> str:
    """`tool` for `self.mcp.tool`, `Field` for `Field`."""
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def _keyword(call: ast.Call | None, name: str) -> ast.expr | None:
    return next((item.value for item in call.keywords if item.arg == name), None) if call else None


class ToolTexts:
    def __init__(self, root: Path) -> None:
        self.items: list[TextItem] = []
        self.unreadable: list[str] = []
        self.tool_count = 0
        self._shared_constants: dict[str, ast.expr] = {}
        self._classes: dict[str, tuple[_Module, ast.ClassDef]] = {}
        self._seen_classes: set[str] = set()
        modules = [module for path in self._sources(root) if (module := self._parse(path, root))]
        for module in modules:
            self._read_module(module)

    @staticmethod
    def _sources(root: Path) -> list[Path]:
        return sorted(
            path for path in root.glob("*_agent/backend/**/*.py")
            if path.is_file() and not any(part in _SKIPPED_FOLDERS or part.startswith(".") for part in path.relative_to(root).parts)
        )

    def _parse(self, path: Path, root: Path) -> _Module | None:
        where = path.relative_to(root).as_posix()
        try:
            module = _Module(where, ast.parse(path.read_text(encoding="utf-8")))
        # ValueError: not UTF-8, or null bytes. RecursionError and MemoryError: a huge generated expression.
        except (SyntaxError, ValueError, OSError, RecursionError, MemoryError):
            self.unreadable.append(where)
            return None
        for node in module.tree.body:
            if isinstance(node, ast.Assign):
                module.constants.update({_last_name(target): node.value for target in node.targets})
            elif isinstance(node, ast.AnnAssign) and node.value:
                module.constants[_last_name(node.target)] = node.value
        for node in ast.walk(module.tree):
            if isinstance(node, _Function):
                module.functions[node.name] = node
            elif isinstance(node, ast.ClassDef):
                self._classes[node.name] = (module, node)
        self._shared_constants.update(module.constants)
        return module

    def _read_module(self, module: _Module) -> None:
        used: set[int] = set()  # the .tool(...) calls whose function was found
        for node in ast.walk(module.tree):
            if isinstance(node, _Function):
                for decorator in node.decorator_list:
                    call = decorator if isinstance(decorator, ast.Call) else None
                    if _last_name(call.func if call else decorator) in _DECORATORS:
                        used.add(id(call))
                        self._read_tool(module, call, node)
            elif isinstance(node, ast.Call):
                self._read_call(module, node, used)
        for node in ast.walk(module.tree):
            if self._is_registration(node) and id(node) not in used:
                self.unreadable.append(f"{module.where}:{node.lineno}: .{node.func.attr}(...)")

    @staticmethod
    def _is_registration(node: ast.AST) -> bool:
        """`something.tool(...)` with a name or description, as opposed to some other method called `tool`."""
        return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _DECORATORS
                and bool(_keyword(node, "description") or _keyword(node, "name")))

    def _read_call(self, module: _Module, node: ast.Call, used: set[int]) -> None:
        called = _last_name(node.func)
        if isinstance(node.func, ast.Call) and _last_name(node.func.func) in _DECORATORS:  # mcp.tool(...)(function)
            used.add(id(node.func))
            self._read_tool(module, node.func, self._function(module, node))
        elif called in _ADDERS:
            given = node.args[0] if node.args else _keyword(node, "fn")
            if not isinstance(given, ast.Call):  # add_tool(Tool(...)): the inner call is read on its own
                self._read_tool(module, node, self._function(module, node))
        elif called == "from_function":
            self._read_tool(module, node, self._function(module, node))
        elif called == "Tool" and any(item.arg in ("name", None) for item in node.keywords):  # the SDK's low-level server
            self._read_tool(module, node, self._function(module, node))
            self._read_schema(module, node)
        elif called in _SERVER_CLASSES:
            given = _keyword(node, "instructions") or (node.args[1] if len(node.args) > 1 else None)
            self._add(module, f"{module.where}: server instructions", given)

    @staticmethod
    def _function(module: _Module, call: ast.Call) -> ast.AST | None:
        given = call.args[0] if call.args else _keyword(call, "fn")
        return module.functions.get(_last_name(given))

    def _read_schema(self, module: _Module, call: ast.Call) -> None:
        """The descriptions inside a Tool's inputSchema, written as a dict."""
        for node in ast.walk(_keyword(call, "inputSchema") or ast.Dict([], [])):
            for key, value in zip(node.keys, node.values) if isinstance(node, ast.Dict) else ():
                if isinstance(key, ast.Constant) and key.value == "description" and not isinstance(value, ast.Dict):
                    self._add(module, f"{module.where}: tool schema", value)

    def _read_tool(self, module: _Module, call: ast.Call | None, function: ast.AST | None) -> None:
        self.tool_count += 1
        name = _keyword(call, "name")
        if name is None and call and call.args and isinstance(call.args[0], ast.Constant):  # @mcp.tool("name")
            name = call.args[0]
        shown_name = self._text(module, name) or getattr(function, "name", None) or "(unnamed)"
        where = f"{module.where}: tool {shown_name}"
        self.items.append(TextItem(where, shown_name))  # a name like get_playbook says something too
        by_position = self._texts_by_position(call)
        for given in by_position:
            self._add(module, where, given)
        self._add(module, where, _keyword(call, "title"))
        self._add(module, where, _keyword(_keyword_call(call, "annotations"), "title"))
        description = _keyword(call, "description")
        if description is not None:
            self._add(module, where, description)
        elif (function is None and not by_position) or self._is_unpacked(call):
            self.unreadable.append(where)
        elif function is not None and (docstring := ast.get_docstring(function)):
            self.items.append(TextItem(where, docstring))
        if function is not None:
            self._read_parameters(module, where, function)

    @staticmethod
    def _is_unpacked(call: ast.Call | None) -> bool:
        """`Tool(**settings)`: the texts are somewhere else."""
        return call is not None and any(item.arg is None for item in call.keywords)

    @staticmethod
    def _texts_by_position(call: ast.Call | None) -> list[ast.expr]:
        """Name, title and description may be given without their keywords. add_tool's first argument is the function."""
        called = _last_name(call.func) if call else ""
        if called in _ADDERS:
            return call.args[1:]
        return call.args if called in _DECORATORS else []

    def _read_parameters(self, module: _Module, where: str, function: ast.AST) -> None:
        self._read_fields(module, where, function.args)
        if function.returns:
            self._read_fields(module, where, function.returns)

    def _read_fields(self, module: _Module, where: str, tree: ast.AST) -> None:
        """Every Field(description=...) in the tree, and in the models it names."""
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _last_name(node.func) == "Field":
                self._add(module, where, _keyword(node, "description"))
            elif isinstance(node, (ast.Name, ast.Attribute)):
                self._read_model(_last_name(node))

    def _read_model(self, name: str) -> None:
        if name not in self._classes or name in self._seen_classes:
            return
        self._seen_classes.add(name)
        module, model = self._classes[name]
        where = f"{module.where}: {name}"
        if docstring := ast.get_docstring(model):
            self.items.append(TextItem(where, docstring))
        for statement in model.body:
            if isinstance(statement, ast.AnnAssign):
                self._read_fields(module, where, statement)

    def _add(self, module: _Module, where: str, node: ast.expr | None) -> None:
        if node is None or (isinstance(node, ast.Constant) and node.value is None):
            return
        text = self._text(module, node)
        if text is None:
            self.unreadable.append(where)
        else:
            self.items.append(TextItem(where, text))

    def _text(self, module: _Module, node: ast.expr | None, depth: int = 0) -> str | None:
        """The text an expression stands for, or None when only running it would tell."""
        if node is None or depth > _MAX_DEPTH:
            return None
        if isinstance(node, ast.Constant):
            return str(node.value) if isinstance(node.value, (str, int, float)) else None  # numbers: f"up to {MAX}"
        if isinstance(node, ast.JoinedStr):
            return self._joined(self._f_string_parts(module, node, depth))
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return self._joined(self._text(module, side, depth + 1) for side in (node.left, node.right))
        if isinstance(node, (ast.Name, ast.Attribute)):
            name = _last_name(node)
            return self._text(module, module.constants.get(name) or self._shared_constants.get(name), depth + 1)
        if isinstance(node, ast.Call):
            called = _last_name(node.func)
            if called in _UNWRAPPED_CALLS and node.args:
                return self._text(module, node.args[0], depth + 1)
            if called in _UNWRAPPED_METHODS and isinstance(node.func, ast.Attribute):
                return self._text(module, node.func.value, depth + 1)
        return None

    def _f_string_parts(self, module: _Module, node: ast.JoinedStr, depth: int) -> Iterator[str | None]:
        for part in node.values:
            inner = part.value if isinstance(part, ast.FormattedValue) else part
            yield self._text(module, inner, depth + 1)

    @staticmethod
    def _joined(parts: Iterator[str | None]) -> str | None:
        found = list(parts)
        return None if None in found else "".join(found)


def _keyword_call(call: ast.Call | None, name: str) -> ast.Call | None:
    value = _keyword(call, name)
    return value if isinstance(value, ast.Call) else None
