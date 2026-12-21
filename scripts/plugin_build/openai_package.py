"""Writes dist/openai/plugin.zip, the file uploaded to OpenAI for ChatGPT and Codex."""
from __future__ import annotations

import zipfile
from pathlib import Path

from plugin_build import store_rules as rules
from plugin_build.plugin_error import PluginError
from plugin_build.plugin_source import HOOKS_DIR, PluginSource

# A fixed time (the earliest a ZIP can hold), so the same plugin/ always gives the same file.
_ENTRY_TIME = (1980, 1, 1, 0, 0, 0)
_REGULAR_FILE = 0o100644 << 16  # a plain, non-executable file, in the ZIP's Unix mode field


class OpenAIPackage:
    def __init__(self, source: PluginSource) -> None:
        # plugin/ already uses OpenAI's format; only the hooks, which its public directory refuses, are left out.
        self.files = {name: path for name, path in source.files.items() if not name.startswith(f"{HOOKS_DIR}/")}

    def write(self, target: Path) -> None:
        """target's folder must exist. The caller throws the file away if this raises."""
        self._check_contents()
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, path in self.files.items():
                entry = zipfile.ZipInfo(name, date_time=_ENTRY_TIME)
                entry.compress_type = zipfile.ZIP_DEFLATED
                entry.create_system = 3  # Unix, so the mode below is read the same on every system
                entry.external_attr = _REGULAR_FILE
                archive.writestr(entry, path.read_bytes())
        if target.stat().st_size > rules.MAX_ZIP_BYTES:
            raise PluginError(["the ChatGPT/Codex ZIP is over OpenAI's 100 MB limit; make the files smaller"])

    def _check_contents(self) -> None:
        problems = []
        if len(self.files) > rules.MAX_ZIP_ENTRIES:
            problems.append(f"{len(self.files):,} files; OpenAI allows {rules.MAX_ZIP_ENTRIES:,}")
        sizes = {name: path.stat().st_size for name, path in self.files.items()}
        if sum(sizes.values()) > rules.MAX_ZIP_UNPACKED_BYTES:
            problems.append("the files add up to more than OpenAI's 512 MiB")
        seen: set[str] = set()
        for name, size in sizes.items():
            if size > rules.MAX_ZIP_ENTRY_BYTES:
                problems.append(f"{name}: over OpenAI's 100 MiB limit for one file")
            if name.count("/") + 1 > rules.MAX_ZIP_PATH_SEGMENTS:
                problems.append(f"{name}: more than {rules.MAX_ZIP_PATH_SEGMENTS} folders deep")
            if name.casefold() in seen:
                problems.append(f"{name}: another file differs only in upper and lower case")
            seen.add(name.casefold())
        if problems:
            raise PluginError(problems)
