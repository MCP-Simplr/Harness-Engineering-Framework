from pathlib import Path

import pytest

from check_layout import check_project, check_repo
from layout.deploy_workflow import WORKFLOW, WorkflowError, listed_names, render_block, setting_line, update_workflow
from new_project import TemplateError, create_project

TEMPLATE_WORKFLOW = Path(__file__).resolve().parents[2] / WORKFLOW
BLOCK = "        env:\n          A: b\n          # settings:start\n          # settings:end\n        run: x\n"


def messages(root: Path) -> list[str]:
    return [violation.format(root) for violation in check_repo(root)]


def test_the_template_workflow_names_each_setting_instead_of_passing_all_secrets():
    text = TEMPLATE_WORKFLOW.read_text(encoding="utf-8")

    assert "toJSON(" not in text
    assert listed_names(text) == []  # the template itself has no agents


def test_a_secret_wins_over_a_variable():
    assert setting_line("API_KEY") == "SETTING_API_KEY: ${{ secrets.API_KEY || vars.API_KEY }}"


def test_render_block_keeps_the_markers_indent_and_sorts():
    rendered = render_block(BLOCK, ["ZED", "API_KEY"])

    assert rendered == ("        env:\n          A: b\n          # settings:start\n"
                        "          SETTING_API_KEY: ${{ secrets.API_KEY || vars.API_KEY }}\n"
                        "          SETTING_ZED: ${{ secrets.ZED || vars.ZED }}\n"
                        "          # settings:end\n        run: x\n")
    assert listed_names(rendered) == ["API_KEY", "ZED"]
    assert render_block(rendered, ["API_KEY", "ZED"]) == rendered
    assert render_block(rendered, []) == BLOCK


def test_a_hand_edited_line_does_not_count_as_passed():
    edited = render_block(BLOCK, ["API_KEY", "ZED"]).replace("secrets.API_KEY ||", "secrets.OTHER ||")

    assert listed_names(edited) == ["ZED"]
    assert render_block(edited, ["API_KEY", "ZED"]) == render_block(BLOCK, ["API_KEY", "ZED"])


@pytest.mark.parametrize("text", [
    "env:\n  A: b\n",
    "# settings:end\n# settings:start\n",
    "# settings:start\n# settings:start\n# settings:end\n",
])
def test_a_missing_or_broken_block_is_an_error(text):
    with pytest.raises(WorkflowError):
        listed_names(text)


def test_new_agents_are_added_to_the_workflow(deploying_repo):
    listed = listed_names((deploying_repo / WORKFLOW).read_text(encoding="utf-8"))

    # GITHUB_TOKEN and MCP_SIMPLR_PUBLIC_URL are never passed; app settings aren't either.
    assert listed == ["DATABASE_URL", "LOG_LEVEL", "OPENAI_APPS_CHALLENGE", "SIMPLR_PROJECT_KEY"]
    assert messages(deploying_repo) == []
    assert update_workflow(deploying_repo) is False  # already up to date


def test_new_agent_refuses_a_workflow_without_a_block(tmp_path):
    (tmp_path / WORKFLOW).parent.mkdir(parents=True)
    (tmp_path / WORKFLOW).write_text("env:\n  GITHUB_SECRETS_JSON: ${{ toJSON(secrets) }}\n", encoding="utf-8")

    with pytest.raises(TemplateError, match="settings:start"):
        create_project("agent", "demo", with_db=False, root=tmp_path)
    assert not (tmp_path / "demo_agent").exists()


def test_layout_check_flags_a_setting_the_workflow_does_not_pass(deploying_repo):
    env_example = deploying_repo / "demo_agent/backend/.env.example"
    env_example.write_text(env_example.read_text(encoding="utf-8") + "NEW_KEY=\n", encoding="utf-8")

    flagged = [violation.message for violation in check_project(deploying_repo / "demo_agent")]

    assert any("doesn't pass NEW_KEY" in message and "update-deploy-workflow" in message for message in flagged)
    assert update_workflow(deploying_repo) is True
    # config.py doesn't read NEW_KEY yet, which the layout check also reports; the deploy now passes it.
    assert not any("doesn't pass" in message for message in messages(deploying_repo))
    assert "NEW_KEY" in listed_names((deploying_repo / WORKFLOW).read_text(encoding="utf-8"))


def test_layout_check_flags_a_setting_no_env_example_lists(deploying_repo):
    workflow = deploying_repo / WORKFLOW
    workflow.write_text(render_block(workflow.read_text(encoding="utf-8"), ["LOG_LEVEL", "DATABASE_URL",
                        "OPENAI_APPS_CHALLENGE", "SIMPLR_PROJECT_KEY", "OLD_KEY"]), encoding="utf-8")

    assert any("still passes OLD_KEY" in message for message in messages(deploying_repo))


def test_layout_check_flags_an_old_workflow(deploying_repo):
    (deploying_repo / WORKFLOW).write_text("env:\n  GITHUB_SECRETS_JSON: ${{ toJSON(secrets) }}\n", encoding="utf-8")

    assert any("settings:start" in message for message in messages(deploying_repo))


def test_repos_without_the_workflow_are_not_checked(repo):
    assert messages(repo) == []
