import subprocess

import sync_deploy_settings
from sync_deploy_settings import SecretManagerWriter, collect_values, setting_names


def completed(returncode=0, stderr=""):
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout="", stderr=stderr)


class FakeGcloud:
    """Records each gcloud call and answers with the queued results."""

    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def __call__(self, command, input, capture_output, text):
        self.calls.append((command, input))
        return self.results.pop(0)


def test_setting_names_come_from_every_agent(repo):
    (repo / "store_agent/backend/.env.example").write_text("DATABASE_URL=x\nGITHUB_TOKEN=x\nAPI_KEY=\n", encoding="utf-8")

    # tools_agent (--mcp) also lists MCP_SIMPLR_PUBLIC_URL, which the deploy sets itself: never copied.
    assert setting_names(repo) == ["API_KEY", "DATABASE_URL", "LOG_LEVEL", "OPENAI_APPS_CHALLENGE", "SIMPLR_PROJECT_KEY"]


def test_app_settings_are_not_copied(repo):
    assert "VITE_API_URL" not in setting_names(repo)


def test_values_come_from_the_named_settings_and_gaps_are_reported():
    values, missing = collect_values(
        ["API_KEY", "LOG_LEVEL", "MISSING", "EMPTY"],
        environ={"SETTING_API_KEY": "secret-value", "SETTING_LOG_LEVEL": "DEBUG", "SETTING_EMPTY": "",
                 "API_KEY": "not-a-setting", "SETTING_UNLISTED": "x"},
    )

    assert values == {"API_KEY": "secret-value", "LOG_LEVEL": "DEBUG"}
    assert missing == ["MISSING", "EMPTY"]


def test_adds_a_version_with_the_value_on_stdin():
    gcloud = FakeGcloud(completed())

    assert SecretManagerWriter("proj", runner=gcloud).write("API_KEY", "v1") is None
    command, stdin = gcloud.calls[0]
    assert command[:4] == ["gcloud", "secrets", "versions", "add"]
    assert "--data-file=-" in command and "--project=proj" in command
    assert "v1" not in command
    assert stdin == "v1"


def test_creates_the_secret_when_it_does_not_exist():
    gcloud = FakeGcloud(completed(1, "ERROR: NOT_FOUND: Secret [API_KEY] not found"), completed())

    assert SecretManagerWriter("proj", runner=gcloud).write("API_KEY", "v1") is None
    assert gcloud.calls[1][0][:4] == ["gcloud", "secrets", "create", "API_KEY"]
    assert gcloud.calls[1][1] == "v1"


def test_main_never_prints_values(deploying_repo, monkeypatch, capsys):
    repo = deploying_repo
    (repo / "demo_agent/backend/.env.example").write_text("LOG_LEVEL=INFO\nAPI_KEY=\nDENIED_KEY=\nUNSET=\n", encoding="utf-8")
    monkeypatch.setattr(sync_deploy_settings, "REPO_ROOT", repo)
    assert sync_deploy_settings.main(["--update-workflow"]) == 0  # pass the edited .env.example's settings
    secret_values = {"API_KEY": "value-one-123", "DENIED_KEY": "value-two-456"}
    gcloud = FakeGcloud(completed(), completed(1, "ERROR: PERMISSION_DENIED"), completed())
    monkeypatch.setattr(sync_deploy_settings, "SecretManagerWriter", lambda project: SecretManagerWriter(project, gcloud))
    monkeypatch.setenv("GCP_PROJECT", "proj")
    for name, value in {**secret_values, "LOG_LEVEL": "DEBUG"}.items():
        monkeypatch.setenv(f"SETTING_{name}", value)

    exit_code = sync_deploy_settings.main([])

    output = capsys.readouterr()
    printed = output.out + output.err
    assert exit_code == 1
    assert "Could not copy DENIED_KEY" in printed
    # tools_agent (--mcp) adds SIMPLR_PROJECT_KEY; MCP_SIMPLR_PUBLIC_URL is the deploy's, so never reported.
    assert "Not set in GitHub, so not copied: DATABASE_URL, OPENAI_APPS_CHALLENGE, SIMPLR_PROJECT_KEY, UNSET" in printed
    for value in [*secret_values.values(), "DEBUG"]:
        assert value not in printed


def test_main_stops_when_the_workflow_does_not_pass_a_setting(deploying_repo, monkeypatch, capsys):
    repo = deploying_repo
    (repo / "demo_agent/backend/.env.example").write_text("LOG_LEVEL=INFO\nNEW_KEY=\n", encoding="utf-8")
    gcloud = FakeGcloud()
    monkeypatch.setattr(sync_deploy_settings, "REPO_ROOT", repo)
    monkeypatch.setattr(sync_deploy_settings, "SecretManagerWriter", lambda project: SecretManagerWriter(project, gcloud))
    monkeypatch.setenv("GCP_PROJECT", "proj")
    monkeypatch.setenv("SETTING_NEW_KEY", "value-three-789")

    exit_code = sync_deploy_settings.main([])

    printed = capsys.readouterr().out
    assert exit_code == 1
    assert "doesn't pass NEW_KEY to the deploy" in printed and "update-deploy-workflow" in printed
    assert "value-three-789" not in printed
    assert gcloud.calls == []  # nothing is copied until every setting is passed


def test_main_stops_without_a_workflow(repo, monkeypatch, capsys):
    monkeypatch.setattr(sync_deploy_settings, "REPO_ROOT", repo)
    monkeypatch.setenv("GCP_PROJECT", "proj")

    assert sync_deploy_settings.main([]) == 1
    assert "mcp-simplr-deploy.yml isn't in this repo" in capsys.readouterr().out


def test_other_errors_are_returned_without_retrying():
    gcloud = FakeGcloud(completed(1, "ERROR: PERMISSION_DENIED"))

    assert SecretManagerWriter("proj", runner=gcloud).write("API_KEY", "v1") == "ERROR: PERMISSION_DENIED"
    assert len(gcloud.calls) == 1
