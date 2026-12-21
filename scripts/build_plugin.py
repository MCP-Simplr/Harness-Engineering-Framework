#!/usr/bin/env python3
"""
Builds the store packages from plugin/ (normally via `just build-plugin`):

    dist/claude/            for Claude: put its contents in a public github.com repo
    dist/openai/plugin.zip  for ChatGPT and Codex: upload it at https://platform.openai.com/plugins

It checks what a package needs to be accepted at all; the stores run their own checks and review after that.
Nothing in dist/ changes unless both packages build. Stdlib only. Exit codes: 0 built, 1 plugin/ has problems.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from plugin_build.claude_package import ClaudePackage  # noqa: E402  (needs the sys.path line above)
from plugin_build.openai_package import OpenAIPackage  # noqa: E402
from plugin_build.plugin_error import PluginError  # noqa: E402
from plugin_build.plugin_source import MANIFEST, MCP_CONFIG, PluginSource  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
# The sample plugin's address, which every owner has to replace.
SAMPLE_DOMAIN = "example.com"


def build(root: Path) -> PluginSource:
    """Build both packages in a temporary folder first, then replace the old ones."""
    source = PluginSource(root / "plugin")
    dist = root / "dist"
    claude, openai = dist / "claude", dist / "openai"
    if (claude / ".git").exists():
        raise PluginError(["dist/claude/ is a git repo and building replaces the folder; keep that repo somewhere else"])
    dist.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dist) as folder:
        fresh = Path(folder)
        ClaudePackage(source).write(fresh / "claude")
        (fresh / "openai").mkdir()
        OpenAIPackage(source).write(fresh / "openai" / "plugin.zip")
        for old, new in ((claude, fresh / "claude"), (openai, fresh / "openai")):
            if old.exists():
                shutil.rmtree(old)
            new.rename(old)
    return source


def sample_files(source: PluginSource) -> list[str]:
    """Which of the two JSON files still name the sample's address."""
    return [name for name in (MANIFEST, MCP_CONFIG)
            if SAMPLE_DOMAIN in source.files[name].read_text(encoding="utf-8")]


def main() -> int:
    try:
        source = build(REPO_ROOT)
    except PluginError as error:
        print("Not built. Fix these in plugin/:", file=sys.stderr)
        for problem in error.problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    print(f"Built {source.manifest['name']} {source.manifest['version']}:")
    print("  dist/claude/             Claude")
    print("  dist/openai/plugin.zip   ChatGPT and Codex")
    for name in sample_files(source):
        print(f"Warning: plugin/{name} still uses the sample's {SAMPLE_DOMAIN} addresses. Replace them before you submit.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
