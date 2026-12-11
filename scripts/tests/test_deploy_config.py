import deploy_config
from deploy_config import run

API = "https://api.mcp-simplr.au"
VALUES = {
    "gcp_project": "acme-agent-123",
    "workload_identity_provider": "projects/123456/locations/global/workloadIdentityPools/github/providers/github",
    "service_account": "settings-writer@acme-agent-123.iam.gserviceaccount.com",
}


class FakeHttp:
    """Answers GitHub's token request, then mcp-simplr's config request, recording both."""

    def __init__(self, config_status=200, config_body=None, token_status=200):
        self.config = (config_status, config_body if config_body is not None else {"ready": True, **VALUES})
        self.token = (token_status, {"value": "oidc-token"} if token_status == 200 else None)
        self.calls = []

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, headers, body))
        return self.token if url.startswith("https://token.actions") else self.config


def env(tmp_path, **extra):
    values = {
        "MCP_SIMPLR_API": API,
        "ACTIONS_ID_TOKEN_REQUEST_URL": "https://token.actions.example/abc?api-version=2.0",
        "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "request-token",
        "GITHUB_OUTPUT": str(tmp_path / "output"),
    }
    values.update(extra)
    return values


def outputs(tmp_path) -> dict:
    lines = (tmp_path / "output").read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines)


def test_connected_repo_gets_its_values_from_mcp_simplr(tmp_path, capsys):
    http = FakeHttp()

    assert run(env(tmp_path), http) == 0

    assert outputs(tmp_path) == {"ready": "true", **VALUES}
    token_call, config_call = http.calls
    assert token_call[1].endswith("&audience=https%3A%2F%2Fapi.mcp-simplr.au")
    assert config_call[:2] == ("POST", f"{API}/v1/deploy/config")
    assert config_call[2]["Authorization"] == "Bearer oidc-token"
    assert "::add-mask::oidc-token" in capsys.readouterr().out


def test_variables_win_and_nothing_is_asked(tmp_path):
    http = FakeHttp()
    variables = {
        "VAR_GCP_PROJECT": "old-project-1", "VAR_WORKLOAD_IDENTITY_PROVIDER": VALUES["workload_identity_provider"],
        "VAR_SERVICE_ACCOUNT": VALUES["service_account"],
    }

    assert run(env(tmp_path, **variables), http) == 0

    assert outputs(tmp_path)["gcp_project"] == "old-project-1"
    assert http.calls == []


def test_some_variables_set_still_asks_mcp_simplr(tmp_path):
    http = FakeHttp()

    assert run(env(tmp_path, VAR_GCP_PROJECT="old-project-1"), http) == 0

    assert outputs(tmp_path)["gcp_project"] == VALUES["gcp_project"]


def test_not_connected_is_a_notice_and_not_a_failure(tmp_path, capsys):
    message = "This repo's project isn't connected to Google Cloud yet.\n::error::not from us"
    http = FakeHttp(config_body={"ready": False, "missing": "google_cloud", "message": message})

    assert run(env(tmp_path), http) == 0

    assert outputs(tmp_path) == {"ready": "false", "gcp_project": "", "workload_identity_provider": "", "service_account": ""}
    out = capsys.readouterr().out
    # One line only, so the message can't start another workflow command.
    assert "::notice title=Not deployed::This repo's project isn't connected to Google Cloud yet. ::error::not from us" in out
    assert "\n::error::" not in out


def test_a_refused_request_fails_with_the_reason(tmp_path, capsys):
    http = FakeHttp(config_status=401, config_body={"detail": "Could not verify the GitHub identity token for this deploy."})

    assert run(env(tmp_path), http) == 1

    assert "::error::mcp-simplr didn't answer (HTTP 401): Could not verify the GitHub identity token" in capsys.readouterr().out
    assert not (tmp_path / "output").exists()


def test_no_identity_token_fails(tmp_path, capsys):
    assert run(env(tmp_path, ACTIONS_ID_TOKEN_REQUEST_URL=""), FakeHttp()) == 1
    assert "id-token: write" in capsys.readouterr().out


def test_github_refusing_a_token_fails(tmp_path):
    assert run(env(tmp_path), FakeHttp(token_status=500)) == 1


def test_a_value_that_could_add_an_output_is_refused(tmp_path, capsys):
    body = {"ready": True, **VALUES, "gcp_project": "acme\nready=true"}

    assert run(env(tmp_path), FakeHttp(config_body=body)) == 1

    assert "mcp-simplr's answer has an unexpected gcp_project" in capsys.readouterr().out
    assert not (tmp_path / "output").exists()


def test_unreachable_api_fails_without_a_traceback(tmp_path, capsys, monkeypatch):
    def broken(*_args, **_kwargs):
        raise deploy_config.urllib.error.URLError("connection refused")

    monkeypatch.setattr(deploy_config.urllib.request, "urlopen", broken)

    assert run(env(tmp_path)) == 1
    assert "Couldn't reach token.actions.example" in capsys.readouterr().out


def test_a_malformed_variable_is_named_as_the_cause(tmp_path, capsys):
    variables = {
        "VAR_GCP_PROJECT": "bad project", "VAR_WORKLOAD_IDENTITY_PROVIDER": VALUES["workload_identity_provider"],
        "VAR_SERVICE_ACCOUNT": VALUES["service_account"],
    }
    http = FakeHttp()

    assert run(env(tmp_path, **variables), http) == 1

    assert "A MCP_SIMPLR_* GitHub Variable has an unexpected gcp_project" in capsys.readouterr().out
    assert http.calls == []
