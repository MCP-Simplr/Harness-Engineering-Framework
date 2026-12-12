"""setup/connect-google-cloud.sh, run with fake gcloud and curl that record every call."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "setup" / "connect-google-cloud.sh"
PROJECT = "mcps-" + "a" * 24
CODE = "mcpc_" + "c" * 32
START = {"gcp_project_id": PROJECT, "repository_id": 42, "repository_full_name": "acme/weather",
         "project_slug": "weather"}
OPS = "serviceAccount:ops-deployer@mcp-simplr-ops.iam.gserviceaccount.com"


def find_bash() -> str | None:
    git_bash = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "bash.exe"
    if sys.platform == "win32":
        return str(git_bash) if git_bash.is_file() else None  # never WSL's bash.exe
    return shutil.which("bash")


BASH = find_bash()
pytestmark = pytest.mark.skipif(BASH is None, reason="needs bash (Git Bash on Windows)")

FAKE_GCLOUD = r"""#!/usr/bin/env bash
printf 'gcloud %s\n' "$*" >>"$FAKE_LOG"
args="$*"
case "$args" in
  "projects describe"*"labels.managed-by"*)
    [[ -n "${FAKE_LABEL:-}" ]] || exit 1; echo "$FAKE_LABEL" ;;
  "projects describe"*"projectNumber"*) echo 123456789 ;;
  "projects get-iam-policy"*) [[ "${FAKE_OWNERS-x}" != fails ]] || exit 1; printf '%b' "${FAKE_OWNERS-user:owner@example.com\\n}" ;;
  "billing accounts list"*) printf '%b' "${FAKE_BILLING:-}" ;;
  "billing accounts describe"*) echo AUD ;;
  "billing budgets list"*) echo "${FAKE_BUDGET:-}" ;;
  "billing budgets create"*) [[ -z "${FAKE_BUDGET_FAILS:-}" ]] || exit 1 ;;
  "config get-value account"*) echo "${FAKE_ACCOUNT-owner@example.com}" ;;
  "auth list"*) echo "${FAKE_ACTIVE_ACCOUNT:-}" ;;
  "projects create"*)
    if [[ -n "${FAKE_ID_TAKEN:-}" ]]; then echo "ERROR: The project ID you specified is already in use by another project." >&2; exit 1; fi ;;
  *"remove-iam-policy-binding"*)
    if [[ -n "${FAKE_REMOVE_ERROR:-}" ]]; then echo "$FAKE_REMOVE_ERROR" >&2; exit 1; fi ;;
  *" describe "*) [[ -n "${FAKE_EXISTING:-}" ]] || exit 1 ;;
  "projects add-iam-policy-binding"*ops-deployer*)
    if [[ -n "${FAKE_DOMAIN_BLOCK:-}" ]]; then
      echo "ERROR: violates constraint constraints/iam.allowedPolicyMemberDomains" >&2; exit 1
    fi ;;
esac
exit 0
"""

FAKE_CURL = r"""#!/usr/bin/env bash
url="${@: -1}"
data=""
while [[ $# -gt 0 ]]; do
  [[ "$1" == "--data" ]] && data="$2"
  shift
done
printf 'curl %s %s\n' "$url" "$data" >>"$FAKE_LOG"
case "$url" in
  */v1/deploy/connect/start) printf '%s\n%s' "${FAKE_START_BODY}" "${FAKE_START_STATUS:-200}" ;;
  */v1/deploy/connected) printf '%s\n%s' "${FAKE_CONNECTED_BODY-{\}}" "${FAKE_CONNECTED_STATUS:-200}" ;;
  *) printf 'not found\n404' ;;
esac
"""


@pytest.fixture
def fake(tmp_path: Path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in {"gcloud": FAKE_GCLOUD, "curl": FAKE_CURL,
                       "python3": f'#!/usr/bin/env bash\nexec "{Path(sys.executable).as_posix()}" "$@"\n'}.items():
        path = bin_dir / name
        path.write_bytes(body.encode())
        path.chmod(0o755)
    log = tmp_path / "calls.log"
    log.touch()

    def run(*args: str, **env: str) -> tuple[subprocess.CompletedProcess, list[str]]:
        start = json.dumps(START)
        full_env = {**os.environ, "FAKE_LOG": log.as_posix(), "RETRY_SECONDS": "0",
                    # Never the real API, even if the fake curl were bypassed.
                    "MCP_SIMPLR_API": "http://127.0.0.1:9",
                    "FAKE_BILLING": "0123AB-4567CD-89EF01\\tMy billing\\n", "FAKE_START_BODY": start, **env}
        # Git Bash puts its own folders first on PATH at start-up, so prepend the fakes inside bash.
        fake_dir = bin_dir.as_posix()
        if sys.platform == "win32":
            fake_dir = "/" + fake_dir[0].lower() + fake_dir[2:]
        command = 'export PATH="$FAKE_DIR:$PATH"; exec bash "$@"'
        full_env["FAKE_DIR"] = fake_dir
        result = subprocess.run([BASH, "-c", command, "bash", SCRIPT.as_posix(), *args], capture_output=True,
                                text=True, env=full_env, stdin=subprocess.DEVNULL, timeout=60)
        return result, log.read_text().splitlines()

    return run


def gcloud_calls(calls: list[str], prefix: str) -> list[str]:
    return [call for call in calls if call.startswith("gcloud " + prefix)]


def test_connects_a_new_project(fake):
    result, calls = fake("--yes", CODE)
    assert result.returncode == 0, result.stderr
    assert gcloud_calls(calls, f"projects create {PROJECT}")
    assert "--labels=managed-by=mcp-simplr" in gcloud_calls(calls, "projects create")[0]
    assert gcloud_calls(calls, f"billing projects link {PROJECT} --billing-account=0123AB-4567CD-89EF01")
    enable = gcloud_calls(calls, "services enable")[0]
    assert "sqladmin.googleapis.com" in enable and "run.googleapis.com" in enable
    # GitHub sign-in is limited to the registered repo on main.
    provider = gcloud_calls(calls, "iam workload-identity-pools providers create-oidc")[0]
    assert "assertion.repository_id=='42' && assertion.ref=='refs/heads/main'" in provider
    # The owner is told there's nothing to copy (the values stay printed for an older workflow);
    # mcp-simplr gets them with the code.
    assert "nothing to copy into GitHub" in result.stdout
    assert "Now confirm it yourself" in result.stdout  # #379: only the owner confirms, on the mcp-simplr page
    assert f"MCP_SIMPLR_GCP_PROJECT={PROJECT}" in result.stdout
    connected = [call for call in calls if "/v1/deploy/connected" in call][0]
    body = json.loads(connected.split(" ", 2)[2])
    assert body == {
        "code": CODE, "project_id": PROJECT, "project_number": "123456789",
        "workload_identity_provider": "projects/123456789/locations/global/workloadIdentityPools/github/providers/github",
        "settings_writer_email": f"settings-writer@{PROJECT}.iam.gserviceaccount.com",
    }


def test_mcp_simplr_role_is_narrow_and_project_only(fake):
    result, calls = fake("--yes", CODE)
    assert result.returncode == 0, result.stderr
    role = [call for call in gcloud_calls(calls, "iam roles create mcpSimplrDeployer")][0]
    permissions = role.split("--permissions=")[1].split(" ")[0].split(",")
    assert "run.services.update" in permissions and "cloudbuild.builds.create" in permissions
    for forbidden in ("secretmanager.versions.access", "cloudsql.instances.delete", "cloudsql.instances.export",
                      "cloudsql.databases.delete", "resourcemanager.projects.setIamPolicy",
                      "serviceusage.services.enable", "iam.serviceAccounts.actAs"):
        assert forbidden not in permissions
    ops_bindings = [call for call in calls if call.startswith("gcloud") and OPS in call]
    assert all(PROJECT in call for call in ops_bindings)
    roles = sorted(call.split("--role=")[1].split(" ")[0] for call in ops_bindings)
    assert roles == [f"projects/{PROJECT}/roles/mcpSimplrDeployer", "roles/iam.serviceAccountUser",
                     "roles/iam.serviceAccountUser"]
    act_as = [call for call in ops_bindings if "serviceAccountUser" in call]
    assert {call.split()[4].split("@")[0] for call in act_as} == {"builder", "runtime"}


def test_rerun_updates_instead_of_creating(fake):
    result, calls = fake("--yes", CODE, FAKE_LABEL="mcp-simplr", FAKE_EXISTING="1", FAKE_BUDGET="budgets/1")
    assert result.returncode == 0, result.stderr
    assert not [call for call in calls if " create" in call and call.startswith("gcloud")]
    assert gcloud_calls(calls, "iam roles update mcpSimplrDeployer")
    assert gcloud_calls(calls, "iam workload-identity-pools providers update-oidc")


def test_refuses_a_project_that_is_not_ours(fake):
    result, calls = fake("--yes", CODE, FAKE_LABEL="someone-else")
    assert result.returncode != 0
    assert "isn't marked as an mcp-simplr project" in result.stderr
    assert not gcloud_calls(calls, "billing projects link")


def test_explains_domain_restricted_sharing(fake):
    result, calls = fake("--yes", CODE, FAKE_DOMAIN_BLOCK="1")
    assert result.returncode != 0
    assert "only allows accounts from its own domain" in result.stderr
    assert not [call for call in calls if "/v1/deploy/connected" in call]


def test_budget_failure_only_warns(fake):
    result, _ = fake("--yes", CODE, FAKE_BUDGET_FAILS="1")
    assert result.returncode == 0, result.stderr
    assert "couldn't create a budget alert" in result.stderr


def test_no_billing_account_points_to_create_one(fake):
    result, calls = fake("--yes", CODE, FAKE_BILLING="")
    assert result.returncode != 0
    assert "billing/create" in result.stderr
    assert not gcloud_calls(calls, "projects create")


def test_rejected_code_shows_the_api_message(fake):
    result, calls = fake("--yes", CODE, FAKE_START_BODY='{"detail": "This connect code has expired."}', FAKE_START_STATUS="410")
    assert result.returncode != 0
    assert "This connect code has expired." in result.stderr
    assert not [call for call in calls if call.startswith("gcloud")]


@pytest.mark.parametrize("field, value", [("gcp_project_id", "mcps-x; rm -rf /"), ("repository_id", "42' || true"),
                                          ("project_slug", "a b"), ("repository_full_name", "acme/w x")])
def test_rejects_unexpected_values_from_the_api(fake, field, value):
    result, calls = fake("--yes", CODE, FAKE_START_BODY=json.dumps({**START, field: value}))
    assert result.returncode != 0
    assert not [call for call in calls if call.startswith("gcloud")]


def test_rejects_a_malformed_code(fake):
    result, calls = fake("not a code!")
    assert result.returncode != 0
    assert not calls


def test_dry_run_changes_nothing(fake):
    result, calls = fake("--dry-run", CODE)
    assert result.returncode == 0, result.stderr
    changes = [call for call in calls if call.startswith("gcloud") and
               any(verb in call for verb in (" create", " link", " enable", "add-iam-policy-binding", " update",
                                            "set-cleanup-policies"))]
    assert changes == []
    assert not [call for call in calls if "/v1/deploy/connected" in call]
    assert "[dry-run] gcloud projects create" in result.stderr


def test_disconnect_removes_only_our_access(fake):
    result, calls = fake("--disconnect", PROJECT)
    assert result.returncode == 0, result.stderr
    gcloud = [call for call in calls if call.startswith("gcloud")]
    assert len(gcloud) == 3
    assert all("remove-iam-policy-binding" in call and OPS in call for call in gcloud)
    assert not [call for call in calls if call.startswith("curl")]


def test_disconnect_rejects_other_project_ids(fake):
    result, calls = fake("--disconnect", "my-production-project")
    assert result.returncode != 0
    assert not calls


def test_dry_run_shows_the_grant_of_our_role(fake):
    result, _ = fake("--dry-run", CODE)
    assert f"[dry-run] gcloud projects add-iam-policy-binding {PROJECT} --member={OPS}" in result.stderr
    assert "Connected." not in result.stdout


def test_shows_which_repo_it_connects(fake):
    result, _ = fake("--yes", CODE)
    assert "acme/weather" in result.stdout and "owner@example.com" in result.stdout


def test_without_a_terminal_or_yes_it_stops_before_changing_anything(fake):
    result, calls = fake(CODE)
    assert result.returncode != 0
    assert not [call for call in calls if call.startswith("gcloud") and "config get-value" not in call]


def test_code_starting_with_a_dash_after_double_dash(fake):
    result, _ = fake("--yes", "--", "mcpc_-" + "c" * 20)
    assert result.returncode == 0, result.stderr


def test_taken_project_id_is_explained(fake):
    result, _ = fake("--yes", CODE, FAKE_ID_TAKEN="1")
    assert result.returncode != 0
    assert "already taken" in result.stderr


def test_malformed_api_reply_is_explained(fake):
    result, calls = fake("--yes", CODE, FAKE_START_BODY="<html>oops</html>")
    assert result.returncode != 0
    assert "unexpected reply from mcp-simplr" in result.stderr
    assert "Traceback" not in result.stderr


def test_disconnect_treats_a_missing_binding_as_removed(fake):
    result, _ = fake("--disconnect", PROJECT,
                     FAKE_REMOVE_ERROR="ERROR: Policy binding with the specified principal, role, and condition not found!")
    assert result.returncode == 0, result.stderr
    assert result.stdout.count("Already removed") == 3


def test_disconnect_fails_loudly_on_other_errors(fake):
    result, _ = fake("--disconnect", PROJECT, FAKE_REMOVE_ERROR="ERROR: PERMISSION_DENIED")
    assert result.returncode != 0
    assert "may still have access" in result.stderr
    assert "can no longer deploy" not in result.stdout


def test_ends_with_the_project_number_to_check_on_the_confirm_page(fake):
    result, _ = fake("--yes", CODE)
    assert result.returncode == 0, result.stderr
    assert "Connected. Google Cloud project number: 123456789" in result.stdout
    assert "confirm link" in result.stdout and "dashboard" in result.stdout


def test_a_failed_run_never_looks_connected(fake):
    """#379: someone else used the leaked code first."""
    result, _ = fake("--yes", CODE, FAKE_CONNECTED_STATUS="404",
                     FAKE_CONNECTED_BODY=json.dumps({"detail": "Unknown connect code."}))
    assert result.returncode != 0
    assert "Unknown connect code." in result.stderr
    assert "Connected" not in result.stdout


@pytest.mark.parametrize("account", ["", "(unset)"])
def test_no_signed_in_google_account_stops_before_any_change(fake, account):
    result, calls = fake("--yes", CODE, FAKE_ACCOUNT=account)
    assert result.returncode != 0
    assert "gcloud auth login" in result.stderr and "accounts.google.com/signup" in result.stderr
    assert not gcloud_calls(calls, "projects create")


def test_shows_the_account_it_will_use(fake):
    result, _ = fake("--dry-run", CODE, FAKE_ACCOUNT="", FAKE_ACTIVE_ACCOUNT="active@example.com")
    assert result.returncode == 0, result.stderr
    assert "active@example.com" in result.stdout and "Wrong Google account?" in result.stdout


def test_several_billing_accounts_need_a_choice(fake):
    two = "0123AB-4567CD-89EF01\\tMine\\nAAAAAA-BBBBBB-CCCCCC\\tWork\\n"
    result, calls = fake("--yes", CODE, FAKE_BILLING=two)
    assert result.returncode != 0
    assert "BILLING_ACCOUNT=" in result.stderr and "AAAAAA-BBBBBB-CCCCCC" in result.stdout
    assert not gcloud_calls(calls, "projects create")

    result, calls = fake("--yes", CODE, FAKE_BILLING=two, BILLING_ACCOUNT="AAAAAA-BBBBBB-CCCCCC")
    assert result.returncode == 0, result.stderr
    assert gcloud_calls(calls, f"billing projects link {PROJECT} --billing-account=AAAAAA-BBBBBB-CCCCCC")


@pytest.mark.parametrize("owners", ["user:attacker@example.com\\n", "user:notowner@example.com\\n", "", "fails"])
def test_someone_elses_project_with_our_id_and_label_is_refused(fake, owners):
    """#391: someone creates the id first, labels it and gives the owner's account access; it must not be used."""
    result, calls = fake("--yes", CODE, FAKE_LABEL="mcp-simplr", FAKE_OWNERS=owners)
    assert result.returncode != 0
    assert "isn't an Owner of it. Nothing was changed." in result.stderr
    assert "Connected" not in result.stdout
    for change in ("billing projects link", "services enable", "projects add-iam-policy-binding"):
        assert not gcloud_calls(calls, change)


def test_your_own_existing_project_is_reused(fake):
    result, calls = fake("--yes", CODE, FAKE_LABEL="mcp-simplr", FAKE_OWNERS="user:Owner@Example.com\\n")
    assert result.returncode == 0, result.stderr
    assert not gcloud_calls(calls, "projects create")
    assert "Owners too" not in result.stdout


def test_other_owners_of_an_existing_project_are_shown(fake):
    both = "user:owner@example.com\\nuser:colleague@example.com\\n"
    result, _ = fake("--dry-run", CODE, FAKE_LABEL="mcp-simplr", FAKE_OWNERS=both)
    assert result.returncode == 0, result.stderr
    assert "Owners too" in result.stdout and "colleague@example.com" in result.stdout
