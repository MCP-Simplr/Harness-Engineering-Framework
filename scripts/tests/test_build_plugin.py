import json
import shutil
import sys
import zipfile

import pytest

from build_plugin import REPO_ROOT, build, sample_files
from plugin_build import store_rules
from plugin_build.plugin_error import PluginError
from plugin_build.skill_file import SkillFile

SKILL = "skills/get-started/SKILL.md"


@pytest.fixture
def root(tmp_path):
    """A repo holding a copy of the sample plugin."""
    shutil.copytree(REPO_ROOT / "plugin", tmp_path / "plugin")
    return tmp_path


def edit_json(root, name, change):
    path = root / "plugin" / name
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def write(root, name, text):
    path = root / "plugin" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def problems(root):
    with pytest.raises(PluginError) as caught:
        build(root)
    return "\n".join(caught.value.problems)


def zip_names(root):
    with zipfile.ZipFile(root / "dist" / "openai" / "plugin.zip") as archive:
        assert archive.testzip() is None
        return archive.namelist()


def test_the_claude_folder_holds_everything_in_claudes_format(root):
    build(root)

    claude = root / "dist" / "claude"
    names = {path.relative_to(claude).as_posix() for path in claude.rglob("*") if path.is_file()}
    assert names == {".claude-plugin/plugin.json", ".mcp.json", "README.md", "LICENSE", "assets/icon.svg", "hooks/hooks.json", SKILL}
    manifest = json.loads((claude / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["name"] == "sample-reports"
    assert manifest["displayName"] == "Sample Reports"
    assert manifest["supportUrl"] == "https://example.com/support"
    assert "extensions" not in manifest and "$schema" not in manifest
    assert json.loads((claude / ".mcp.json").read_text(encoding="utf-8")) == {
        "mcpServers": {"sample-reports": {"type": "http", "url": "https://mcp.example.com/mcp"}},
    }


def test_the_openai_zip_has_no_hooks_and_one_server(root):
    write(root, "hooks/scripts/start.sh", "echo hi\n")
    build(root)

    assert sorted(zip_names(root)) == ["LICENSE", "README.md", "assets/icon.svg", "mcp.json", "plugin.json", SKILL]
    with zipfile.ZipFile(root / "dist" / "openai" / "plugin.zip") as archive:
        [server] = json.loads(archive.read("mcp.json"))["mcpServers"].values()
        assert archive.read(SKILL) == (root / "dist" / "claude" / SKILL).read_bytes()
    assert server["extensions"]["com.openai"]["auth"]["client"] == {"mode": "cimd"}
    assert (root / "dist" / "claude" / "hooks" / "scripts" / "start.sh").is_file()


def test_the_same_plugin_gives_the_same_zip(root):
    build(root)
    first = (root / "dist" / "openai" / "plugin.zip").read_bytes()
    (root / "plugin" / "README.md").touch()
    build(root)

    assert (root / "dist" / "openai" / "plugin.zip").read_bytes() == first


def test_a_rebuild_drops_removed_files(root):
    write(root, "assets/old.txt", "old")
    build(root)
    (root / "plugin" / "assets" / "old.txt").unlink()
    build(root)

    assert not (root / "dist" / "claude" / "assets" / "old.txt").exists()
    assert "assets/old.txt" not in zip_names(root)


def test_hooks_are_optional(root):
    shutil.rmtree(root / "plugin" / "hooks")
    build(root)

    assert not (root / "dist" / "claude" / "hooks").exists()


def test_a_failed_build_leaves_the_last_one_alone(root):
    build(root)
    before = (root / "dist" / "openai" / "plugin.zip").read_bytes()
    (root / "plugin" / "README.md").unlink()

    assert "README.md: missing" in problems(root)
    assert (root / "dist" / "openai" / "plugin.zip").read_bytes() == before
    assert sorted(path.name for path in (root / "dist").iterdir()) == ["claude", "openai"]


def test_never_deletes_a_git_repo_in_dist(root):
    build(root)
    (root / "dist" / "claude" / ".git").mkdir()

    assert "is a git repo" in problems(root)
    assert (root / "dist" / "claude" / ".git").is_dir()


def test_reports_every_problem_at_once(root):
    edit_json(root, "plugin.json", lambda data: data.update(version="1", name="Bad Name"))
    found = problems(root)

    assert "version must look like" in found and "name must be lower-case" in found


@pytest.mark.parametrize("servers", [{}, {"one": {}, "two": {}}])
def test_needs_exactly_one_server(root, servers):
    edit_json(root, "mcp.json", lambda data: data.update(mcpServers=servers))

    assert "exactly one server" in problems(root)


@pytest.mark.parametrize(("change", "words"), [
    ({"type": "stdio", "command": "run"}, "streamable-http"),
    ({"url": "http://mcp.example.com/mcp"}, "https:// address"),
    ({"url": "https://user:pass@mcp.example.com/mcp"}, "https:// address"),
    ({"headers": {"Authorization": "Bearer x"}}, "remove headers"),
    ({"extensions": {}}, "auth block"),
])
def test_refuses_a_server_openai_would_refuse(root, change, words):
    edit_json(root, "mcp.json", lambda data: data["mcpServers"]["sample-reports"].update(change))

    assert words in problems(root)


@pytest.mark.parametrize(("name", "words"), [
    (".env", "hidden files"),
    ("skills/get-started/.env", "hidden files"),
    ("skills/get-started/prod.env", "looks like a secret"),
    ("assets/server.KEY", "looks like a secret"),
    ("notes.txt", "not part of a plugin"),
    ("commands/go.md", "not part of a plugin"),
    ("skills/loose.md", "belongs to no skill"),
])
def test_refuses_files_that_dont_belong(root, name, words):
    write(root, name, "x")

    assert f"{name}: {words}" in problems(root)


def test_leaves_out_what_the_system_adds(root):
    write(root, "assets/.DS_Store", "x")
    write(root, "skills/get-started/__pycache__/a.pyc", "x")
    build(root)

    assert not [name for name in zip_names(root) if "DS_Store" in name or "pycache" in name]


def test_refuses_links(root, tmp_path):
    private = tmp_path / "private"
    private.mkdir()
    (private / "notes.txt").write_text("private", encoding="utf-8")
    link = root / "plugin" / "assets" / "linked"
    if sys.platform == "win32":
        import _winapi  # Windows only: a junction, which needs no admin rights
        _winapi.CreateJunction(str(private), str(link))
    else:
        link.symlink_to(private)

    assert "assets/linked: links aren't allowed" in problems(root)


@pytest.mark.parametrize(("text", "words"), [
    ("# No front matter", "front matter"),
    ("---\nname: a\n---\nBody", "description is required"),
    ("---\ndescription: a\n---\nBody", "name is required"),
    ("---\nname: a\ndescription: b\n---\n", "no instructions"),
    ("---\nname: a\ndescription: b\nhooks:\n  Stop: []\n---\nBody", "put hooks in hooks/hooks.json"),
    ("---\nname: a\ndescription: Reports: from notes\n---\nBody", "put description in quotes"),
    (f"---\nname: a\ndescription: {'b' * 1025}\n---\nBody", "longer than 1024"),
    (f"---\nname: {'a' * 60}\ndescription: b\n---\nBody", "names together"),
])
def test_refuses_a_bad_skill(root, text, words):
    write(root, SKILL, text)

    assert words in problems(root)


def test_refuses_two_skills_with_one_name(root):
    shutil.copytree(root / "plugin" / "skills" / "get-started", root / "plugin" / "skills" / "other")

    assert "already named get-started" in problems(root)


@pytest.mark.parametrize("key", ["hooks", "apps"])
def test_refuses_hooks_and_apps_in_openais_settings(root, key):
    edit_json(root, "plugin.json", lambda data: data["extensions"]["com.openai"].update({key: "./x.json"}))

    assert f'remove "{key}"' in problems(root)


def test_every_image_must_exist(root):
    edit_json(root, "plugin.json",
              lambda data: data["extensions"]["com.openai"]["interface"].update(logoDark="./assets/none.png"))

    assert "logoDark must name an image" in problems(root)


@pytest.mark.parametrize("text", ["{", "[]", '"text"', "{}"])
@pytest.mark.parametrize("name", ["plugin.json", "mcp.json", "hooks/hooks.json"])
def test_a_broken_json_file_is_a_plain_problem(root, name, text):
    write(root, name, text)

    assert f"{name}: " in problems(root)


@pytest.mark.parametrize(("name", "key"), [("plugin.json", "hooks"), ("plugin.json", "mcpServers"), ("mcp.json", "servers")])
def test_refuses_top_level_keys_outside_the_format(root, name, key):
    edit_json(root, name, lambda data: data.update({key: {}}))

    assert f'{name}: "{key}" isn\'t allowed here' in problems(root)


@pytest.mark.parametrize(("limit", "value", "words"), [
    ("MAX_ZIP_ENTRIES", 2, "OpenAI allows 2"),
    ("MAX_ZIP_BYTES", 10, "100 MB limit"),
    ("MAX_ZIP_ENTRY_BYTES", 10, "for one file"),
    ("MAX_ZIP_UNPACKED_BYTES", 10, "add up to more"),
    ("MAX_ZIP_PATH_SEGMENTS", 2, "folders deep"),
])
def test_refuses_a_zip_over_openais_limits(root, monkeypatch, limit, value, words):
    monkeypatch.setattr(store_rules, limit, value)

    assert words in problems(root)
    assert not (root / "dist" / "openai").exists()


def test_warns_only_while_the_sample_addresses_are_left(root):
    assert sample_files(build(root)) == ["plugin.json", "mcp.json"]
    for name in ("plugin.json", "mcp.json"):
        path = root / "plugin" / name
        path.write_text(path.read_text(encoding="utf-8").replace("example.com", "acme.test"), encoding="utf-8")
    assert sample_files(build(root)) == []


def test_front_matter_reads_blocks_and_quotes():
    skill = SkillFile('---\nname: "a"\ndescription: >-\n  One\n  two: three\nmetadata:\n  x: y\n---\nBody')

    assert skill.fields == {"name": "a", "description": "One two: three", "metadata": "x: y"}
    assert skill.body == "Body"
