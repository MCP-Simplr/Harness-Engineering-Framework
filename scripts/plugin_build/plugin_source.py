"""Reads plugin/ and checks everything both store packages rely on."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit

from plugin_build import store_rules as rules
from plugin_build.plugin_error import PluginError
from plugin_build.skill_file import SkillFile

MANIFEST = "plugin.json"
MCP_CONFIG = "mcp.json"
HOOKS_DIR = "hooks"
HOOKS_FILE = "hooks/hooks.json"
OPENAI = "com.openai"
_REQUIRED_FILES = (MANIFEST, MCP_CONFIG, "README.md", "LICENSE")
_FOLDERS = ("skills", "assets", HOOKS_DIR)
# Names that usually hold secrets.
_PRIVATE_SUFFIXES = {".env", ".pem", ".key", ".p12", ".pfx"}
# Left behind by the OS or Python; never part of a plugin.
_JUNK_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini", "__pycache__"}
_REQUIRED_LISTING = ("displayName", "shortDescription", "longDescription", "developerName")
_IMAGE_FIELDS = ("logo", "logoDark", "composerIcon", "composerIconDark")
_REQUIRED_IMAGES = ("logo", "composerIcon")


class PluginSource:
    """plugin/ after checking. Raises PluginError, listing every problem, if it can't be built."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.problems: list[str] = []
        if not root.is_dir():
            raise PluginError([f"{root.name}/ not found"])
        self.files = self._collect_files()  # {path inside the plugin, with forward slashes: file on disk}
        self.manifest = self._read_json(MANIFEST)
        self.mcp_config = self._read_json(MCP_CONFIG)
        self._check_manifest()
        self._check_openai_settings()
        self.server_name, self.server = self._check_server()
        self._check_skills()
        if HOOKS_FILE in self.files:
            self._read_json(HOOKS_FILE)
        if self.problems:
            raise PluginError(self.problems)

    @property
    def openai_settings(self) -> dict:
        return self._object(self._object(self.manifest.get("extensions")).get(OPENAI))

    @property
    def listing(self) -> dict:
        """The store page's texts, links and images: extensions["com.openai"].interface."""
        return self._object(self.openai_settings.get("interface"))

    def _collect_files(self) -> dict[str, Path]:
        """Only known files and folders are packaged, so nothing private slips into a public store."""
        files = {}
        real_root = self.root.resolve()
        # Sorted by the packaged name, because sorting paths ignores case on Windows only.
        for path in sorted(self.root.rglob("*"), key=lambda found: found.relative_to(self.root).as_posix()):
            relative = path.relative_to(self.root)
            name = relative.as_posix()
            if _JUNK_NAMES.intersection(relative.parts):
                continue
            # Also catches Windows folder links (junctions), which is_symlink doesn't report.
            if path.resolve() != real_root / relative:
                self.problems.append(f"{name}: links aren't allowed; copy the file in")
            elif any(part.startswith(".") for part in relative.parts):
                self.problems.append(f"{name}: hidden files aren't allowed; the build writes the ones the stores need")
            elif path.suffix.lower() in _PRIVATE_SUFFIXES:
                self.problems.append(f"{name}: looks like a secret, and store packages are public; move it out of plugin/")
            elif relative.parts[0] not in (*_REQUIRED_FILES, *_FOLDERS):
                self.problems.append(f"{name}: not part of a plugin; use {', '.join((*_REQUIRED_FILES, *_FOLDERS))}")
            elif path.is_file():
                files[name] = path
        for name in _REQUIRED_FILES:
            if name not in files:
                self.problems.append(f"{name}: missing")
        return files

    def _read_text(self, name: str) -> str:
        try:
            return self.files[name].read_text(encoding="utf-8")
        except UnicodeDecodeError:
            self.problems.append(f"{name}: must be UTF-8 text")
            return ""

    def _read_json(self, name: str) -> dict:
        """The file's object, or {} with the problem noted (a missing file is already noted)."""
        if name not in self.files:
            return {}
        text = self._read_text(name)
        try:
            data = json.loads(text)
        except json.JSONDecodeError as error:
            self.problems.append(f"{name}: not valid JSON (line {error.lineno}: {error.msg})")
            return {}
        if not isinstance(data, dict) or not data:
            self.problems.append(f"{name}: must hold a JSON object with your settings")
            return {}
        return data

    def _check_manifest(self) -> None:
        if not self.manifest:
            return
        if self.manifest.get("$schema") != rules.PLUGIN_SCHEMA:
            self.problems.append(f'{MANIFEST}: "$schema" must be "{rules.PLUGIN_SCHEMA}"')
        self._check_keys(self.manifest, rules.MANIFEST_KEYS, MANIFEST)
        name = self._required_text(self.manifest, "name", MANIFEST)
        if name and (not rules.NAME_PATTERN.fullmatch(name) or len(name) > rules.MAX_NAME_LENGTH):
            self.problems.append(f"{MANIFEST}: name must be lower-case letters, digits and single hyphens, "
                                 f"at most {rules.MAX_NAME_LENGTH} characters")
        version = self._required_text(self.manifest, "version", MANIFEST)
        if version and not rules.VERSION_PATTERN.fullmatch(version):
            self.problems.append(f"{MANIFEST}: version must look like 1.0.0")
        description = self._required_text(self.manifest, "description", MANIFEST)
        if len(description) > rules.MAX_DESCRIPTION_LENGTH:
            self.problems.append(f"{MANIFEST}: description is longer than {rules.MAX_DESCRIPTION_LENGTH} characters")
        self._required_text(self._object(self.manifest.get("author")), "name", f"{MANIFEST}: author")

    def _check_openai_settings(self) -> None:
        if not self.manifest:
            return
        for key in ("hooks", "apps"):
            if key in self.openai_settings:
                self.problems.append(f'{MANIFEST}: remove "{key}" from extensions["{OPENAI}"]; OpenAI refuses it')
        where = f'{MANIFEST}: extensions["{OPENAI}"].interface'
        for field in _REQUIRED_LISTING:
            self._required_text(self.listing, field, where)
        for field in _IMAGE_FIELDS:
            path = self.listing.get(field)
            if path is None and field not in _REQUIRED_IMAGES:
                continue
            if not isinstance(path, str) or not path.startswith("./") or path[2:] not in self.files:
                self.problems.append(f"{where}: {field} must name an image in the plugin, such as ./assets/icon.svg")

    def _check_server(self) -> tuple[str, dict]:
        """Exactly one remote MCP server: the owner's own, signed in through mcp-simplr."""
        if not self.mcp_config:
            return "", {}
        if self.mcp_config.get("$schema") != rules.MCP_SCHEMA:
            self.problems.append(f'{MCP_CONFIG}: "$schema" must be "{rules.MCP_SCHEMA}"')
        self._check_keys(self.mcp_config, rules.MCP_CONFIG_KEYS, MCP_CONFIG)
        servers = self._object(self.mcp_config.get("mcpServers"))
        if len(servers) != 1:
            self.problems.append(f"{MCP_CONFIG}: mcpServers must hold exactly one server (found {len(servers)})")
            return "", {}
        [(name, server)] = servers.items()
        server = self._object(server)
        if server.get("type") != "streamable-http":
            self.problems.append(f'{MCP_CONFIG}: {name}: type must be "streamable-http"')
        if not self._is_https(server.get("url")):
            self.problems.append(f"{MCP_CONFIG}: {name}: url must be your server's https:// address, ending in /mcp")
        if "headers" in server:
            self.problems.append(f"{MCP_CONFIG}: {name}: remove headers; customers sign in, and store files are public")
        self._check_sign_in(name, server)
        return name, server

    def _check_sign_in(self, name: str, server: dict) -> None:
        auth = self._object(self._object(self._object(server.get("extensions")).get(OPENAI)).get("auth"))
        client = self._object(auth.get("client"))
        urls = [auth.get("authorizationUrl"), auth.get("tokenUrl")]
        if client.get("mode") == "dcr":
            urls.append(auth.get("registrationUrl"))
        if auth.get("type") != "oauth" or not client.get("mode") or not all(self._is_https(url) for url in urls):
            self.problems.append(f'{MCP_CONFIG}: {name}: keep the extensions["{OPENAI}"].auth block from the template; '
                                 "OpenAI needs the sign-in addresses")

    def _check_skills(self) -> None:
        """OpenAI only takes a ZIP with at least one skill, each in its own folder directly under skills/."""
        skill_files = [name for name in self.files if name.startswith("skills/") and name.count("/") == 2
                       and name.endswith("/SKILL.md")]
        if not skill_files:
            self.problems.append("skills/: needs at least one skills/<name>/SKILL.md")
        folders = {Path(name).parts[1] for name in skill_files}
        for name in self.files:
            if name.startswith("skills/") and Path(name).parts[1] not in folders:
                self.problems.append(f"{name}: belongs to no skill; each skill is a skills/<name>/ folder with a SKILL.md")
        seen: set[str] = set()
        for name in skill_files:
            self._check_skill(name, seen)

    def _check_skill(self, name: str, seen: set[str]) -> None:
        skill = SkillFile(self._read_text(name))
        if skill.fields is None:
            self.problems.append(f"{name}: must start with front matter between two --- lines")
            return
        for key in skill.unquoted_keys:
            self.problems.append(f'{name}: put {key} in quotes, because it contains ": "')
        skill_name = self._required_text(skill.fields, "name", name)
        if skill_name in seen:
            self.problems.append(f"{name}: another skill is already named {skill_name}")
        seen.add(skill_name)
        if len(f"{self.manifest.get('name')}:{skill_name}") > rules.MAX_QUALIFIED_SKILL_NAME_LENGTH:
            self.problems.append(f"{name}: the plugin and skill names together are longer than "
                                 f"{rules.MAX_QUALIFIED_SKILL_NAME_LENGTH - 1} characters")
        if len(self._required_text(skill.fields, "description", name)) > rules.MAX_SKILL_DESCRIPTION_LENGTH:
            self.problems.append(f"{name}: description is longer than {rules.MAX_SKILL_DESCRIPTION_LENGTH} characters")
        if "hooks" in skill.fields:
            self.problems.append(f"{name}: put hooks in {HOOKS_FILE}, which the ChatGPT/Codex build leaves out")
        if not skill.body.strip():
            self.problems.append(f"{name}: has no instructions after the front matter")

    def _check_keys(self, holder: dict, allowed: set[str], where: str) -> None:
        for key in holder:
            if key not in allowed:
                self.problems.append(f'{where}: "{key}" isn\'t allowed here; use {", ".join(sorted(allowed))}')

    def _required_text(self, holder: dict, field: str, where: str) -> str:
        """The field's text, or "" with the problem noted."""
        value = holder.get(field)
        if isinstance(value, str) and value.strip():
            return value
        self.problems.append(f"{where}: {field} is required")
        return ""

    @staticmethod
    def _object(value: object) -> dict:
        return value if isinstance(value, dict) else {}

    @staticmethod
    def _is_https(value: object) -> bool:
        """An absolute https address without a user name, password or fragment."""
        if not isinstance(value, str):
            return False
        try:
            parts = urlsplit(value)
        except ValueError:
            return False
        return parts.scheme == "https" and bool(parts.hostname) and "@" not in parts.netloc and not parts.fragment
