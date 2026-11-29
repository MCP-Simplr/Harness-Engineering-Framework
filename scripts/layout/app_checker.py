"""Layout rules for a `<name>_app` (Vite + React) project (see .claude/rules/project-layout.md)."""
from __future__ import annotations

from pathlib import Path

from layout.env_file import read_env_keys
from layout.violation import Violation

REQUIRED_FILES = ("package.json", ".env.example", "src/config.ts")
CONFIG_MODULE = Path("src") / "config.ts"
# Type declarations name env keys but don't read them.
ENV_DECLARATION_FILES = {"vite-env.d.ts"}
SOURCE_SUFFIXES = {".ts", ".tsx", ".js", ".jsx"}
SKIPPED_DIRS = {"node_modules", "dist", "build", ".vite", "coverage"}
# Vite only exposes keys with this prefix to the app, and puts them all in the browser bundle.
PUBLIC_PREFIX = "VITE_"
ENV_READ = "import.meta.env"
COMMENT_PREFIXES = ("//", "/*", "*")


class AppChecker:
    """Checks one `<name>_app/` tree. `check()` returns every violation found."""

    def __init__(self, project: Path) -> None:
        self.project = project

    def check(self) -> list[Violation]:
        violations = [Violation(self.project, None, f"missing {name}")
                      for name in REQUIRED_FILES if not (self.project / name).is_file()]
        env_path = self.project / ".env.example"
        if env_path.is_file():
            violations += self._check_env_keys(env_path)
        violations += self._check_env_reads()
        return violations

    @staticmethod
    def _check_env_keys(env_path: Path) -> list[Violation]:
        keys, violations = read_env_keys(env_path)
        for key, line in keys.items():
            if not key.startswith(PUBLIC_PREFIX):
                violations.append(Violation(env_path, line,
                                            f"{key}: app settings start with VITE_ and are public; secrets belong in an _agent"))
        return violations

    def _check_env_reads(self) -> list[Violation]:
        source_dir = self.project / "src"
        if not source_dir.is_dir():
            return []
        violations = []
        for path in sorted(source_dir.rglob("*")):
            if not self._is_checked_source(path):
                continue
            for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                # Text match, not a parser: skip whole-line comments so mentioning it in a comment is fine.
                if ENV_READ in line and not line.lstrip().startswith(COMMENT_PREFIXES):
                    violations.append(Violation(path, line_number, "read settings in src/config.ts only"))
        return violations

    def _is_checked_source(self, path: Path) -> bool:
        relative = path.relative_to(self.project)
        if not path.is_file() or path.suffix not in SOURCE_SUFFIXES or SKIPPED_DIRS.intersection(relative.parts):
            return False
        return relative != CONFIG_MODULE and path.name not in ENV_DECLARATION_FILES
