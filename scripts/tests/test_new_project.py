import pytest

from new_project import TemplateError, create_project, render, validate_name


def generated_text(root):
    return {path: path.read_text(encoding="utf-8") for path in root.rglob("*") if path.is_file()}


@pytest.mark.parametrize("name", ["Demo", "demo-app", "1demo", "demo__x", "demo_", "demo_agent", "demo_app", "x" * 31])
def test_rejects_bad_names(name):
    with pytest.raises(TemplateError):
        validate_name(name)


@pytest.mark.parametrize("name", ["demo", "price_watch", "v2"])
def test_accepts_good_names(name):
    validate_name(name)


def test_agent_without_db(tmp_path):
    create_project("agent", "demo", with_db=False, root=tmp_path)

    backend = tmp_path / "demo_agent" / "backend"
    assert not (backend / "db").exists()
    assert "database_url" not in (backend / "config.py").read_text(encoding="utf-8")
    assert "sqlalchemy" not in (backend / "pyproject.toml").read_text(encoding="utf-8")
    assert (tmp_path / ".claude" / "agents" / "demo-agent.md").is_file()


def test_agent_with_db(tmp_path):
    create_project("agent", "store", with_db=True, root=tmp_path)

    backend = tmp_path / "store_agent" / "backend"
    assert (backend / "db" / "session.py").is_file()
    assert (backend / "db" / "models" / "__init__.py").is_file()
    assert (backend / "db" / "repositories" / "__init__.py").is_file()
    assert "    database_url: str\n" in (backend / "config.py").read_text(encoding="utf-8")
    assert "DATABASE_URL=" in (backend / ".env.example").read_text(encoding="utf-8")


def test_agent_without_mcp(tmp_path):
    create_project("agent", "demo", with_db=False, root=tmp_path)

    backend = tmp_path / "demo_agent" / "backend"
    for mcp_only in ("services/mcp", "endpoints/mcp", "models/mcp.py", "models/charge.py", "tests/services/mcp", "tests/endpoints/mcp"):
        assert not (backend / mcp_only).exists(), mcp_only
    assert "mcp" not in (backend / "pyproject.toml").read_text(encoding="utf-8")
    assert "McpServer" not in (backend / "main.py").read_text(encoding="utf-8")
    assert "MCP_SIMPLR_PUBLIC_URL" not in (backend / ".env.example").read_text(encoding="utf-8")


def test_agent_with_mcp(tmp_path):
    create_project("agent", "tools", with_db=False, root=tmp_path, with_mcp=True)

    backend = tmp_path / "tools_agent" / "backend"
    assert (backend / "services" / "mcp" / "mcp_server.py").is_file()
    assert (backend / "services" / "mcp" / "__init__.py").is_file()
    assert (backend / "endpoints" / "mcp" / "__init__.py").is_file()
    assert (backend / "endpoints" / "mcp" / "protected_resource.py").is_file()
    assert (backend / "models" / "mcp.py").is_file()
    assert (backend / "tests" / "endpoints" / "mcp" / "test_mcp.py").is_file()
    assert '"mcp>=1.26,<2",' in (backend / "pyproject.toml").read_text(encoding="utf-8")
    assert '    mcp_simplr_public_url: str = ""\n' in (backend / "config.py").read_text(encoding="utf-8")
    env_example = (backend / ".env.example").read_text(encoding="utf-8")
    assert "MCP_SIMPLR_PUBLIC_URL=" in env_example and "SIMPLR_PROJECT_KEY=" in env_example
    assert 'app.mount("/", McpAuthGate(' in (backend / "main.py").read_text(encoding="utf-8")


def test_apps_take_no_agent_flags(tmp_path):
    with pytest.raises(TemplateError, match="agents only"):
        create_project("app", "demo", with_db=False, root=tmp_path, with_mcp=True)


def test_no_markers_or_placeholders_are_left(tmp_path):
    create_project("agent", "store", with_db=True, root=tmp_path, with_mcp=True)
    create_project("agent", "demo", with_db=False, root=tmp_path)
    create_project("app", "demo", with_db=False, root=tmp_path)

    for path, text in generated_text(tmp_path).items():
        assert "#{" not in text, path
        assert "{{name}}" not in text and "{{project}}" not in text and "{{slug}}" not in text, path


def test_refuses_to_overwrite(tmp_path):
    create_project("app", "demo", with_db=False, root=tmp_path)

    with pytest.raises(TemplateError, match="demo_app already exists"):
        create_project("app", "demo", with_db=False, root=tmp_path)


def test_render_blocks_and_placeholders():
    text = "a {{name}}\n#{db}\ndb line\n#{/db}\n#{mcp}\nmcp line\n#{/mcp}\nend\n"

    assert render(text, {"name": "x"}, frozenset()) == "a x\nend\n"
    assert render(text, {"name": "x"}, frozenset({"db"})) == "a x\ndb line\nend\n"
    assert render(text, {"name": "x"}, frozenset({"db", "mcp"})) == "a x\ndb line\nmcp line\nend\n"


def test_render_rejects_an_unclosed_block():
    with pytest.raises(TemplateError, match="unclosed"):
        render("#{db}\nline\n", {}, frozenset({"db"}))


@pytest.mark.parametrize("text", ["#{db}\n#{mcp}\n#{/mcp}\n#{/db}\n", "#{nope}\n#{/nope}\n", "#{/db}\n", "#{db}\n#{/mcp}\n"])
def test_render_rejects_bad_blocks(text):
    with pytest.raises(TemplateError):
        render(text, {}, frozenset({"db", "mcp"}))
