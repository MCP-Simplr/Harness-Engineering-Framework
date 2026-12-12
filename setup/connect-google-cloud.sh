#!/usr/bin/env bash
# Connects a Google Cloud project you own to mcp-simplr one-click deployment.
#
#   bash setup/connect-google-cloud.sh <connect-code>                # set up (safe to re-run)
#   bash setup/connect-google-cloud.sh --disconnect <gcp-project-id> # remove mcp-simplr's access
#   options: --dry-run (print the changes instead of making them), --yes (don't ask to confirm)
#
# Run it in Cloud Shell (the link your coding agent or the dashboard gives you), or on macOS, Linux or WSL where
# gcloud is signed in as you. Git Bash on Windows isn't supported. Get the connect code from your coding agent
# (connected to mcp-simplr) or your project's page on the mcp-simplr dashboard.
# With several billing accounts, set BILLING_ACCOUNT=<id> to choose one without being asked.
#
# What it does, in your Google Cloud account, after showing you which repo it connects and asking:
#   1. picks your billing account (asks if you have more than one)
#   2. creates a project for this repo (or reuses it) and links it to that billing account
#   3. turns on the Google APIs a deploy uses
#   4. creates `builder` (runs your Docker builds) and `runtime` (runs your services; reads your settings)
#   5. creates `settings-writer`: only your repo's GitHub workflow, on main, can sign in as it, and it can
#      add settings but never read them
#   6. creates the image store, keeping at most the newest two images per service
#   7. adds a monthly budget alert (default 10 in your billing currency), emailed to your billing admins
#   8. gives mcp-simplr's deploy account the role `mcpSimplrDeployer` on THIS project only (listed below)
#   9. tells mcp-simplr the project is connected and prints its project number, which you check when you confirm the
#      connection on the mcp-simplr page; your repo's deploy workflow then finds the project by itself
#
# Google bills you directly for what your services use. mcp-simplr's deploy account can build and deploy your
# services (and make them public), delete removed services, old images and old setting versions, replace (never
# read) setting values, and create or resize a database and set its user's password. It has no permission to
# read your settings' values, delete or export your database, change who has access to the project, turn on
# APIs, or touch any other project. But it deploys code that runs as `runtime`, which does read your settings
# and use your database, so you trust mcp-simplr with them, as with any host. `--disconnect` removes
# mcp-simplr's access; your services keep running.
set -euo pipefail

MCP_SIMPLR_API="${MCP_SIMPLR_API:-https://api.mcp-simplr.au}"
OPS_SERVICE_ACCOUNT="ops-deployer@mcp-simplr-ops.iam.gserviceaccount.com"
REGION="australia-southeast1"
BUDGET_AMOUNT="${BUDGET_AMOUNT:-10}"
RETRY_SECONDS="${RETRY_SECONDS:-15}"

ARTIFACT_REPO="services"
WIF_POOL="github"
WIF_PROVIDER="github"
SETTINGS_ROLE="settingsWriter"
DEPLOYER_ROLE="mcpSimplrDeployer"
MANAGED_LABEL="managed-by"
MANAGED_VALUE="mcp-simplr"

CODE_PATTERN='mcpc_[A-Za-z0-9_-]{16,128}'
PROJECT_PATTERN='mcps-[0-9a-f]{24}'
REPOSITORY_PATTERN='[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}'
BILLING_PATTERN='[0-9A-F]{6}-[0-9A-F]{6}-[0-9A-F]{6}'

APIS=(
  cloudresourcemanager.googleapis.com serviceusage.googleapis.com cloudbilling.googleapis.com
  billingbudgets.googleapis.com iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com
  run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com
  secretmanager.googleapis.com sqladmin.googleapis.com logging.googleapis.com
)
BUILDER_ROLES=(roles/artifactregistry.writer roles/logging.logWriter roles/storage.objectViewer)
# Services read their own settings and reach their own database (created on demand, Growth/Pro).
RUNTIME_ROLES=(roles/secretmanager.secretAccessor roles/cloudsql.client)
# Add settings; never read them back.
SETTINGS_PERMISSIONS="secretmanager.secrets.create,secretmanager.versions.add"
# What mcp-simplr's deploy needs in this project. Not in it: reading a setting's value
# (secretmanager.versions.access), reading stored files (storage.objects.get/list), deleting or exporting a
# database, changing IAM policies, turning on APIs, billing. `actAs` is granted separately, on `builder` and
# `runtime` only. Code deployed as `runtime` can still read what `runtime` can (see the header).
DEPLOYER_PERMISSIONS=(
  resourcemanager.projects.get serviceusage.services.use serviceusage.services.get serviceusage.services.list
  run.services.create run.services.get run.services.list run.services.update run.services.delete
  run.services.getIamPolicy run.services.setIamPolicy run.operations.get run.revisions.get run.revisions.list
  run.configurations.get run.routes.get
  cloudbuild.builds.create cloudbuild.builds.get
  storage.buckets.create storage.buckets.get storage.buckets.list storage.objects.create
  artifactregistry.repositories.get artifactregistry.repositories.downloadArtifacts
  artifactregistry.packages.get artifactregistry.packages.list
  artifactregistry.dockerimages.get artifactregistry.dockerimages.list
  artifactregistry.versions.get artifactregistry.versions.list artifactregistry.versions.delete
  artifactregistry.tags.get artifactregistry.tags.list artifactregistry.tags.delete
  secretmanager.secrets.get secretmanager.secrets.list secretmanager.secrets.create
  secretmanager.versions.get secretmanager.versions.list secretmanager.versions.add
  secretmanager.versions.destroy
  cloudsql.instances.create cloudsql.instances.get cloudsql.instances.list cloudsql.instances.update
  cloudsql.databases.create
  cloudsql.users.create cloudsql.users.list cloudsql.users.update
)
CLEANUP_POLICY='[{"name":"keep-newest-two","action":{"type":"Keep"},"mostRecentVersions":{"keepCount":2}},{"name":"delete-the-rest","action":{"type":"Delete"},"condition":{"tagState":"ANY"}}]'

DRY_RUN=0
ASSUME_YES=0

say() { printf '%s\n' "$*"; }
step() { printf '\n== %s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# Changes go through `run`, so --dry-run prints them instead (to stderr, so it shows even where a real
# command's output is hidden). Reads always run.
run() {
  if [[ "$DRY_RUN" == 1 ]]; then
    printf '  [dry-run] %s\n' "$*" >&2
    return 0
  fi
  "$@"
}

# A new service account takes a few seconds to be visible everywhere.
retry() {
  local attempt
  for attempt in 1 2 3 4; do
    if run "$@"; then
      return 0
    fi
    if [[ "$attempt" == 4 ]]; then
      die "gave up after 4 tries: $*"
    fi
    say "  Google hasn't caught up yet; trying again in ${RETRY_SECONDS}s"
    sleep "$RETRY_SECONDS"
  done
}

# json_get <key> < json: prints a string/number field, "" if missing; fails if the input isn't a JSON object.
json_get() {
  python3 -c '
import json, sys
try:
    value = json.load(sys.stdin)
except ValueError:
    sys.exit(1)
if not isinstance(value, dict):
    sys.exit(1)
value = value.get(sys.argv[1])
if isinstance(value, list):  # FastAPI validation errors: [{"msg": ...}, ...]
    value = "; ".join(str(item.get("msg", item)) if isinstance(item, dict) else str(item) for item in value)
print("" if value is None else value)' "$1"
}

json_object() {  # json_object key value [key value ...] -> {"key": "value", ...}
  python3 -c 'import json, sys; a = sys.argv[1:]; print(json.dumps(dict(zip(a[::2], a[1::2]))))' "$@"
}

matches() { [[ "$2" =~ ^($1)$ ]]; }

# POST to the mcp-simplr API. Prints the response body; fails with the API's message on an error status.
api_post() {
  local path="$1" body="$2" response status detail
  response=$(curl -sS --max-time 30 -X POST -H "Content-Type: application/json" --data "$body" \
    -w $'\n%{http_code}' "$MCP_SIMPLR_API$path") || die "couldn't reach $MCP_SIMPLR_API; check your connection and re-run"
  status="${response##*$'\n'}"
  response="${response%$'\n'*}"
  if [[ ! "$status" =~ ^2 ]]; then
    detail=$(json_get detail <<<"$response" 2>/dev/null) || detail=""
    die "mcp-simplr refused ($status): ${detail:-$response}"
  fi
  printf '%s' "$response"
}

field() {  # field <key> <json>: like json_get, but a malformed reply stops the script
  json_get "$1" <<<"$2" 2>/dev/null || die "unexpected reply from mcp-simplr; try again or email contact@mcp-simplr.au"
}

service_account() { printf '%s@%s.iam.gserviceaccount.com' "$1" "$PROJECT"; }

usage() {
  sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//'
  exit "${1:-2}"
}

confirm() {
  [[ "$ASSUME_YES" == 1 || "$DRY_RUN" == 1 ]] && return 0
  local answer
  printf '%s [y/N] ' "$1"
  { read -r answer </dev/tty; } 2>/dev/null || die "no answer; re-run with --yes to skip this question"
  [[ "$answer" == [yY] || "$answer" == [yY][eE][sS] ]] || die "stopped; nothing was changed"
}

# ---------------------------------------------------------------------------------------------------------

# The Google account gcloud uses, "" if none is signed in.
signed_in_account() {
  local account
  account=$(gcloud config get-value account 2>/dev/null || true)
  if [[ -z "$account" || "$account" == "(unset)" ]]; then
    account=$(gcloud auth list --filter=status:ACTIVE --format="value(account)" 2>/dev/null || true)
  fi
  printf '%s' "$account"
}

start_connect() {
  step "Checking your connect code with mcp-simplr"
  local response
  response=$(api_post /v1/deploy/connect/start "$(json_object code "$CODE")")
  PROJECT=$(field gcp_project_id "$response")
  REPOSITORY_ID=$(field repository_id "$response")
  REPOSITORY=$(field repository_full_name "$response")
  SLUG=$(field project_slug "$response")
  # These end up in gcloud arguments: accept only the shapes we expect.
  matches "$PROJECT_PATTERN" "$PROJECT" || die "unexpected project id from mcp-simplr"
  matches '[1-9][0-9]{0,19}' "$REPOSITORY_ID" || die "unexpected repository id from mcp-simplr"
  matches "$REPOSITORY_PATTERN" "$REPOSITORY" || die "unexpected repository name from mcp-simplr"
  matches '[a-z0-9][a-z0-9-]{0,62}' "$SLUG" || die "unexpected project name from mcp-simplr"
  ACCOUNT=$(signed_in_account)
  [[ -n "$ACCOUNT" ]] || die "no Google account is signed in. Run: gcloud auth login (no account yet? https://accounts.google.com/signup), then re-run this command. Nothing was changed."
  say "  This connects GitHub repo $REPOSITORY (mcp-simplr project \"$SLUG\")"
  say "  to Google Cloud project $PROJECT, with your Google account $ACCOUNT."
  say "  Only that repo's workflow on main will be able to add settings, and mcp-simplr will deploy it there."
  say "  Wrong Google account? Answer N, switch with: gcloud auth login, and re-run this command."
  confirm "  Are this repo and this Google account yours, and do you want to continue?"
}

pick_billing_account() {
  step "Billing account"
  if [[ -n "${BILLING_ACCOUNT:-}" ]]; then
    matches "$BILLING_PATTERN" "$BILLING_ACCOUNT" || die "BILLING_ACCOUNT has an unexpected format"
    say "  Using $BILLING_ACCOUNT"
    return
  fi
  local listing lines=() line
  listing=$(gcloud billing accounts list --filter=open=true --format="value(name.basename(),displayName)") \
    || die "couldn't list your billing accounts (see the error above)"
  while IFS= read -r line; do
    if [[ -n "$line" ]]; then
      lines+=("$line")
    fi
  done <<<"$listing"
  if [[ ${#lines[@]} == 0 ]]; then
    die "you have no open billing account. Create one at https://console.cloud.google.com/billing/create (Google asks for a card), then re-run this command."
  fi
  if [[ ${#lines[@]} == 1 ]]; then
    BILLING_ACCOUNT="${lines[0]%%$'\t'*}"
  else
    local i choice
    for i in "${!lines[@]}"; do
      say "  $((i + 1))) ${lines[$i]//$'\t'/  }"
    done
    read -r -p "Which billing account pays for this project? (number) " choice </dev/tty \
      || die "no answer; choose one from the list above and re-run with BILLING_ACCOUNT=<its id> in front of the command"
    if ! matches '[1-9][0-9]{0,3}' "$choice" || ((choice > ${#lines[@]})); then
      die "no billing account $choice"
    fi
    BILLING_ACCOUNT="${lines[$((choice - 1))]%%$'\t'*}"
  fi
  matches "$BILLING_PATTERN" "$BILLING_ACCOUNT" || die "unexpected billing account id"
  say "  Using $BILLING_ACCOUNT"
}

# The project id isn't secret, so someone else could create it first, label it and give your account access. Then this
# script would set up THEIR project. The label proves nothing, so only go on if you are an Owner: Google makes someone
# outside the project's organisation accept an invitation for that, so it can't be done behind your back.
check_existing_project() {
  local owners member is_owner=0 others=""
  owners=$(gcloud projects get-iam-policy "$PROJECT" --flatten="bindings[].members" \
    --filter="bindings.role=roles/owner" --format="value(bindings.members)" 2>/dev/null) || owners=""
  while IFS= read -r member; do
    member=$(printf '%s' "${member#*:}" | tr '[:upper:]' '[:lower:]' | tr -d '\r')
    if [[ "$member" == "$(printf '%s' "$ACCOUNT" | tr '[:upper:]' '[:lower:]')" ]]; then
      is_owner=1
    elif [[ -n "$member" ]]; then
      others="$others    $member"$'\n'
    fi
  done <<<"$owners"
  [[ "$is_owner" == 1 ]] || die "$PROJECT already exists, but $ACCOUNT isn't an Owner of it. Nothing was changed. If you set it up with another Google account, switch with: gcloud auth login. Otherwise it may be someone else's project: don't use it, and email contact@mcp-simplr.au."
  [[ -n "$others" ]] || return 0
  say "  These accounts are Owners too, and can read the settings you deploy:"
  printf '%s' "$others"
  confirm "  Do you know and trust all of them?"
}

create_project() {
  step "Project $PROJECT"
  local label output
  if label=$(gcloud projects describe "$PROJECT" --format="value(labels.$MANAGED_LABEL)" 2>/dev/null); then
    [[ "$label" == "$MANAGED_VALUE" ]] || die "$PROJECT exists but isn't marked as an mcp-simplr project; stopping"
    say "  Already exists"
    check_existing_project
  elif ! output=$(run gcloud projects create "$PROJECT" --name="mcp-simplr ${SLUG:0:19}" \
      --labels="$MANAGED_LABEL=$MANAGED_VALUE" 2>&1); then
    if [[ "$output" == *"already in use"* || "$output" == *"already exists"* || "$output" == *"ALREADY_EXISTS"* ]]; then
      die "Google won't create $PROJECT: that id is already taken (or belonged to a deleted project, and Google never reuses ids), and your account can't see it. Email contact@mcp-simplr.au with your mcp-simplr project name."
    fi
    die "couldn't create $PROJECT: $output"
  else
    [[ -z "$output" ]] || printf '%s\n' "$output" >&2
  fi
  run gcloud billing projects link "$PROJECT" --billing-account="$BILLING_ACCOUNT" >/dev/null
  PROJECT_NUMBER=$(gcloud projects describe "$PROJECT" --format="value(projectNumber)" 2>/dev/null || true)
  if [[ -z "$PROJECT_NUMBER" && "$DRY_RUN" == 1 ]]; then
    PROJECT_NUMBER="<project-number>"
  fi
  [[ -n "$PROJECT_NUMBER" ]] || die "couldn't read $PROJECT's number"
}

enable_apis() {
  step "Turning on Google APIs (takes a minute the first time)"
  run gcloud services enable "${APIS[@]}" --project="$PROJECT"
}

ensure_service_account() {
  local name="$1" description="$2"
  if gcloud iam service-accounts describe "$(service_account "$name")" --project="$PROJECT" >/dev/null 2>&1; then
    return
  fi
  run gcloud iam service-accounts create "$name" --display-name="$description" --project="$PROJECT"
}

bind_project_role() {  # bind_project_role <member> <role>
  retry gcloud projects add-iam-policy-binding "$PROJECT" --member="$1" --role="$2" --condition=None >/dev/null
}

ensure_custom_role() {  # ensure_custom_role <role id> <title> <comma-separated permissions>
  local verb=create
  if gcloud iam roles describe "$1" --project="$PROJECT" >/dev/null 2>&1; then
    verb=update
  fi
  # `update` replaces the whole list, so a re-run also removes permissions we no longer need.
  run gcloud iam roles "$verb" "$1" --project="$PROJECT" --title="$2" --permissions="$3" --stage=GA >/dev/null
}

create_accounts() {
  step "Accounts: builder, runtime, settings-writer"
  ensure_service_account builder "Runs Docker builds"
  ensure_service_account runtime "Runs your services"
  ensure_service_account settings-writer "Adds settings from GitHub; can't read them"
  local role
  for role in "${BUILDER_ROLES[@]}"; do
    bind_project_role "serviceAccount:$(service_account builder)" "$role"
  done
  for role in "${RUNTIME_ROLES[@]}"; do
    bind_project_role "serviceAccount:$(service_account runtime)" "$role"
  done
  ensure_custom_role "$SETTINGS_ROLE" "mcp-simplr settings writer" "$SETTINGS_PERMISSIONS"
  bind_project_role "serviceAccount:$(service_account settings-writer)" "projects/$PROJECT/roles/$SETTINGS_ROLE"
}

github_sign_in() {
  step "GitHub sign-in for $REPOSITORY (id $REPOSITORY_ID), main branch only"
  local scope=(--location=global --project="$PROJECT")
  if ! gcloud iam workload-identity-pools describe "$WIF_POOL" "${scope[@]}" >/dev/null 2>&1; then
    run gcloud iam workload-identity-pools create "$WIF_POOL" "${scope[@]}" --display-name="GitHub Actions"
  fi
  local condition="assertion.repository_id=='$REPOSITORY_ID' && assertion.ref=='refs/heads/main'"
  if gcloud iam workload-identity-pools providers describe "$WIF_PROVIDER" --workload-identity-pool="$WIF_POOL" \
      "${scope[@]}" >/dev/null 2>&1; then
    run gcloud iam workload-identity-pools providers update-oidc "$WIF_PROVIDER" \
      --workload-identity-pool="$WIF_POOL" "${scope[@]}" --attribute-condition="$condition"
  else
    run gcloud iam workload-identity-pools providers create-oidc "$WIF_PROVIDER" \
      --workload-identity-pool="$WIF_POOL" "${scope[@]}" --attribute-condition="$condition" \
      --issuer-uri=https://token.actions.githubusercontent.com \
      --attribute-mapping="google.subject=assertion.sub,attribute.repository_id=assertion.repository_id,attribute.ref=assertion.ref"
  fi
  local member="principalSet://iam.googleapis.com/projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/$WIF_POOL/attribute.repository_id/$REPOSITORY_ID"
  retry gcloud iam service-accounts add-iam-policy-binding "$(service_account settings-writer)" \
    --role=roles/iam.workloadIdentityUser --member="$member" --project="$PROJECT" >/dev/null
}

image_store() {
  step "Image store (keeps at most the newest two images per service)"
  local scope=(--location="$REGION" --project="$PROJECT")
  if ! gcloud artifacts repositories describe "$ARTIFACT_REPO" "${scope[@]}" >/dev/null 2>&1; then
    run gcloud artifacts repositories create "$ARTIFACT_REPO" "${scope[@]}" --repository-format=docker
  fi
  POLICY_FILE=$(mktemp)
  trap 'rm -f "$POLICY_FILE"' EXIT
  printf '%s' "$CLEANUP_POLICY" >"$POLICY_FILE"
  run gcloud artifacts repositories set-cleanup-policies "$ARTIFACT_REPO" "${scope[@]}" \
    --policy="$POLICY_FILE" --no-dry-run >/dev/null
}

budget_alert() {
  step "Budget alert"
  local name="mcp-simplr $PROJECT" currency existing
  local page="https://console.cloud.google.com/billing/$BILLING_ACCOUNT/budgets"
  currency=$(gcloud billing accounts describe "$BILLING_ACCOUNT" --format="value(currencyCode)" 2>/dev/null || true)
  existing=$(gcloud billing budgets list --billing-account="$BILLING_ACCOUNT" --billing-project="$PROJECT" \
    --filter="displayName=\"$name\"" --format="value(name)" 2>/dev/null || true)
  if [[ -n "$existing" ]]; then
    say "  Already set; change the amount at $page"
    return
  fi
  if [[ -z "$currency" ]] || ! run gcloud billing budgets create --billing-account="$BILLING_ACCOUNT" \
      --billing-project="$PROJECT" --display-name="$name" --budget-amount="$BUDGET_AMOUNT$currency" \
      --filter-projects="projects/$PROJECT" --threshold-rule=percent=0.5 --threshold-rule=percent=0.9 \
      --threshold-rule=percent=1.0 >/dev/null; then
    warn "couldn't create a budget alert (you may not be a billing account admin). Google doesn't stop spending at a budget; it only emails. Set one at $page"
    return
  fi
  say "  Emails at 50%, 90% and 100% of $BUDGET_AMOUNT $currency a month. Change the amount at $page"
}

domain_blocked() {
  [[ "$1" == *allowedPolicyMemberDomains* || "$1" == *allowedPolicyMembers* || "$1" == *"permitted customer"* ]]
}

grant_mcp_simplr() {
  step "Giving mcp-simplr's deploy account the $DEPLOYER_ROLE role on $PROJECT only"
  local permissions
  permissions=$(IFS=,; printf '%s' "${DEPLOYER_PERMISSIONS[*]}")
  ensure_custom_role "$DEPLOYER_ROLE" "mcp-simplr deployer" "$permissions"
  local member="serviceAccount:$OPS_SERVICE_ACCOUNT" output attempt
  local binding=(gcloud projects add-iam-policy-binding "$PROJECT" --member="$member"
    --role="projects/$PROJECT/roles/$DEPLOYER_ROLE" --condition=None)
  if [[ "$DRY_RUN" == 1 ]]; then
    run "${binding[@]}"
  else
    for attempt in 1 2 3 4; do
      if output=$("${binding[@]}" 2>&1 >/dev/null); then
        break
      fi
      if domain_blocked "$output"; then
        die "your Google Cloud organisation only allows accounts from its own domain, so it blocks mcp-simplr's deploy account. An organisation admin can allow it for this project only (policy iam.allowedPolicyMemberDomains, or iam.managed.allowedPolicyMembers, on $PROJECT); email contact@mcp-simplr.au for the customer id to allow. Then re-run this command."
      fi
      [[ "$attempt" != 4 ]] || die "couldn't give mcp-simplr access: $output"
      say "  Google hasn't caught up yet; trying again in ${RETRY_SECONDS}s"
      sleep "$RETRY_SECONDS"
    done
  fi
  local account
  for account in builder runtime; do
    retry gcloud iam service-accounts add-iam-policy-binding "$(service_account "$account")" \
      --role=roles/iam.serviceAccountUser --member="$member" --project="$PROJECT" >/dev/null
  done
}

finish_connect() {
  step "Telling mcp-simplr"
  local provider="projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/$WIF_POOL/providers/$WIF_PROVIDER"
  local settings_writer
  settings_writer=$(service_account settings-writer)
  if [[ "$DRY_RUN" == 1 ]]; then
    say "  [dry-run] POST $MCP_SIMPLR_API/v1/deploy/connected"
    say ""
    say "Dry run finished; nothing was changed. Run again without --dry-run to connect."
    return
  fi
  api_post /v1/deploy/connected "$(json_object code "$CODE" project_id "$PROJECT" project_number "$PROJECT_NUMBER" \
    workload_identity_provider "$provider" settings_writer_email "$settings_writer")" >/dev/null
  say ""
  say "Connected. Google Cloud project number: $PROJECT_NUMBER"
  say "Now confirm it yourself: open the confirm link from your coding agent, or your project page on the mcp-simplr"
  say "dashboard. Check that it shows the same project number, then answer Yes."
  say "Then push to main (or run the mcp-simplr deploy workflow) to deploy; there's nothing to copy into GitHub."
  say "Only an older deploy workflow (one with 'if: vars.MCP_SIMPLR_GCP_PROJECT') needs these as GitHub Variables:"
  say "  MCP_SIMPLR_GCP_PROJECT=$PROJECT"
  say "  MCP_SIMPLR_WORKLOAD_IDENTITY_PROVIDER=$provider"
  say "  MCP_SIMPLR_SERVICE_ACCOUNT=$settings_writer"
}

# Removes one binding. "Not there" counts as removed; any other error stops the script.
remove_binding() {  # remove_binding <description> <gcloud args...>
  local description="$1" output
  shift
  if [[ "$DRY_RUN" == 1 ]]; then
    run gcloud "$@"
    return
  fi
  if output=$(gcloud "$@" 2>&1 >/dev/null); then
    say "  Removed: $description"
  elif [[ "$output" == *"Policy binding with the specified"*"not found"* ]]; then
    say "  Already removed: $description"
  else
    die "couldn't remove $description, so mcp-simplr may still have access: $output"
  fi
}

disconnect() {
  step "Removing mcp-simplr's access to $PROJECT"
  local member="serviceAccount:$OPS_SERVICE_ACCOUNT" account
  remove_binding "the $DEPLOYER_ROLE role" projects remove-iam-policy-binding "$PROJECT" --member="$member" \
    --role="projects/$PROJECT/roles/$DEPLOYER_ROLE" --condition=None
  for account in builder runtime; do
    remove_binding "use of $account" iam service-accounts remove-iam-policy-binding "$(service_account "$account")" \
      --role=roles/iam.serviceAccountUser --member="$member" --project="$PROJECT"
  done
  say ""
  if [[ "$DRY_RUN" == 1 ]]; then
    say "Dry run finished; nothing was changed."
    return
  fi
  say "Done. mcp-simplr can no longer deploy. Your services keep running and you keep paying Google for them."
  say "Deleting the project stops all costs, but its id can never be reused, so it can't be reconnected."
}

main() {
  local mode=connect
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --dry-run) DRY_RUN=1 ;;
      --yes) ASSUME_YES=1 ;;
      --disconnect) mode=disconnect ;;
      -h | --help) usage 0 ;;
      --) shift; break ;;
      -*) usage ;;
      *) break ;;
    esac
    shift
  done
  [[ $# == 1 ]] || usage
  command -v gcloud >/dev/null || die "gcloud isn't installed; use Cloud Shell (https://shell.cloud.google.com)"
  # Run it: on Windows `python3` can be a stub that only opens the Microsoft Store.
  python3 -c '' >/dev/null 2>&1 || die "python3 isn't installed; use Cloud Shell (https://shell.cloud.google.com)"
  if [[ "$mode" == disconnect ]]; then
    PROJECT="$1"
    matches "$PROJECT_PATTERN" "$PROJECT" || die "that isn't an mcp-simplr project id (mcps-...)"
    disconnect
    return
  fi
  CODE="$1"
  matches "$CODE_PATTERN" "$CODE" || die "that doesn't look like a connect code (mcpc_...); copy it again from your coding agent or the dashboard"
  start_connect
  pick_billing_account
  create_project
  enable_apis
  create_accounts
  github_sign_in
  image_store
  budget_alert
  grant_mcp_simplr
  finish_connect
}

main "$@"
