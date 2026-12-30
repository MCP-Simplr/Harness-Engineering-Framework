# Deploying with mcp-simplr

One-click deployment builds and runs your `<name>_agent` services on Google Cloud, in a project you own.
Google bills you directly for what the services use; mcp-simplr only deploys. After a one-time setup you
push to GitHub and mcp-simplr builds and deploys the code.

You can create the GitHub repo any time before you link it (step 1.3). Creating the mcp-simplr project
doesn't need it.

### Using an existing repo

First, download this framework into a temporary folder **outside** your repo, next to it. From inside
your repo, run `git clone https://github.com/MCP-Simplr/Harness-Engineering-Framework.git ../harness-tmp`.
Or choose **Code → Download ZIP** on GitHub and unzip it next to your repo. Copy the paths below into your
repo, keeping the same folders. If your repo already has a `CLAUDE.md`, `.claude/` or `justfile`, merge them
instead of overwriting. Delete the temporary folder, then commit and push.

You don't need the whole template to deploy. Copy these into your repo:
- [`.github/workflows/mcp-simplr-deploy.yml`](.github/workflows/mcp-simplr-deploy.yml)
- [`scripts/deploy_config.py`](scripts/deploy_config.py)
- [`scripts/sync_deploy_settings.py`](scripts/sync_deploy_settings.py)
- [`scripts/layout/`](scripts/layout/)
- Only if you publish a store plugin: [`scripts/check_store.py`](scripts/check_store.py),
  [`scripts/store_check/`](scripts/store_check/) and [`scripts/plugin_build/`](scripts/plugin_build/)

The workflow uses those scripts to find your Google Cloud project and copy your settings. Lay out each service like this:

```
<name>_agent/
  backend/
    Dockerfile
    .env.example   # every setting the service reads, example values only
```

To also use the framework (agents, reviewer, human checkpoints), copy the files above plus `CLAUDE.md`,
`.claude/`, `justfile`, `scripts/`, `templates/` and `.githooks/`. Then run `just install-hooks` in your repo.
This needs [just](https://github.com/casey/just#installation) and
[uv](https://docs.astral.sh/uv/getting-started/installation/).

### How setup works

You set up with your coding agent (Claude Code, Cursor or similar). Connect it to mcp-simplr's MCP server (the
dashboard's Services tab shows how) and ask it to set you up. It can do most of the work, but the steps that pay,
grant access or connect accounts stay yours.

You need an mcp-simplr account and a payment card, a GitHub account that can push to the repo, and a Google account
with a Google Cloud billing account. You don't have to be signed in anywhere first: each page asks.

After each link, tell the agent when you're done. It checks with the MCP tool `get_project_setup`, which shows what is
done and what comes next. You can stop at any point and carry on later in a new chat.

1. The agent agrees a project name and plan with you, then calls the MCP tool `prepare_project`. It checks them
   and gives you a link. It creates nothing and charges nothing.
2. You open the link and sign in. Check the name and plan, add a card if you have none saved, then choose
   **Create and start ...**, which charges your card. Copy the project key yourself: it is shown once, and
   the agent should never ask for it.
3. The agent gives you a GitHub link (`connect_github`). You sign in, choose the repo and go back to the agent.
4. The agent gives you a Cloud Shell link and a command with a one-time code (`connect_google_cloud`). You run it
   and approve it there. When it ends with `Connected`, open the confirm link the agent gave you, check that the
   project number matches the one the script printed, and answer **Yes**. Only you can confirm, never the agent.
   Then you, or the agent with your OK, add the Secrets (step 2). Add the project key, `SIMPLR_PROJECT_KEY`, yourself:
   run `gh secret set SIMPLR_PROJECT_KEY` in your own terminal, or add it on GitHub if you don't use `gh`.

   On macOS, Linux or WSL, with `gcloud` signed in as you, the agent can run the script for you: it
   must show you the `--dry-run` output and get your OK first. Git Bash on Windows isn't supported.
5. The agent pushes and reads the `mcp-simplr deploy` check on the commit (step 4) to see whether the deploy
   worked, and fixes what the message says if it didn't.

## 1. Pick a plan, link the repo, connect Google Cloud

These are the same steps as in [How setup works](#how-setup-works), with the details of what each one does.

1. Sign up at [mcp-simplr.au](https://mcp-simplr.au) and connect your coding agent. Agree a project name and plan with it,
   then create the project and pay on the page it links to.
2. Ask your agent to connect GitHub and open its link. You're sent to GitHub to sign in; you need push
   (or admin) access to the repo. If the **MCP-Simplr GitHub App** isn't installed on the repo yet, GitHub asks you to install it. It can read
   the repo's contents (never change them) and post each deploy's result as a check. mcp-simplr reads your code
   only through this App, with a short-lived token limited to this one repo.
3. Pick your repo from the list we show; you never type a repo name. mcp-simplr checks that you can
   push to the repo (or administer it) and that the App is installed on it. A deploy from a repo that isn't
   verified is refused; if it later shows as not verified, ask your agent for a new GitHub link.
4. You need a Google account ([create one](https://accounts.google.com/signup)) and a Google Cloud billing account with a card
   ([create one](https://console.cloud.google.com/billing/create)).
5. Ask your agent to connect Google Cloud. It gives you a link that opens Google Cloud Shell with
   [`setup/connect-google-cloud.sh`](setup/connect-google-cloud.sh), and the command to paste, with
   a one-time code. The script shows which repo it connects and asks before changing anything. It creates
   a project for this repo on your billing account, adds a budget alert that emails you, and gives
   mcp-simplr's deploy account one narrow role on that project only. That account can build and deploy
   your services there and make them public, delete removed services and old images and setting versions,
   replace (never read) setting values, and create or resize a database. It has no permission to read your
   settings' values, delete or export a database, change who has access to the project, or touch anything
   else in your account. The code it deploys runs as your
   services' account, which does read your settings and use your database, so, as with any host, you
   trust mcp-simplr with them. `--disconnect` removes the access (your services keep running). Add
   `--dry-run` to see the changes first.
6. Confirm the connection, only if your own run printed `Connected`: open the confirm link from your coding agent.
   Check that the project number it shows is the one the script printed, then answer **Yes**. If the script showed an error or the number is
   different, choose **No**, ask your agent for a new code and run it again.
   Deploys use the connection only after you confirm, so someone who got hold of your code can't point
   your deploys at their own Google Cloud project.
7. There's nothing to copy into GitHub for Google Cloud. Each deploy first asks mcp-simplr which project to
   use, with GitHub's proof of which repo and branch it runs for (`POST /v1/deploy/config`), and mcp-simplr
   only answers for the repo you connected. Until GitHub and Google Cloud are connected and you've confirmed
   the connection, a push ends with a **Not deployed** notice in the workflow run that says what to do next;
   nothing fails.

   Set up before this? If your repo has the three `MCP_SIMPLR_*` GitHub Variables, they keep working and win
   over asking mcp-simplr; you can leave them or delete them. An older `mcp-simplr-deploy.yml` (one with
   `if: vars.MCP_SIMPLR_GCP_PROJECT != ''`) still needs them; copy the current workflow and
   `scripts/deploy_config.py` from this template to stop needing them. Either way, a project connected before
   the confirmation step was added must still be confirmed once (step 6); until then its deploys are
   refused with that reason.

## 2. Add your settings as GitHub Secrets

Each service lists every setting it reads in `<name>_agent/backend/.env.example`. For **every** name
in those files, add a GitHub repo **Secret** with the same name and the real value (**Settings →
Secrets and variables → Actions → Secrets → New repository secret**). A setting that isn't secret
(e.g. `LOG_LEVEL`) can be a Variable instead.

- Only names listed in an `.env.example` are copied. Other Secrets in the repo are never sent anywhere.
- The workflow names each setting on its own line, in the settings block of `mcp-simplr-deploy.yml`.
  `just new-agent` adds a new service's settings there. **After adding a name to an `.env.example` by hand, run
  `just update-deploy-workflow`** (without the framework: `python3 scripts/sync_deploy_settings.py --update-workflow`)
  and commit the workflow with it. `just check-layout` says when the block is out of date, and a deploy stops with
  that reason before copying anything. The workflow can't simply pass every Secret: GitHub holds runs that do that
  for manual approval as possibly malicious.
- A name means the same value for every service: if two `_agent`s both list `DATABASE_URL`, both get
  the one `DATABASE_URL` Secret. Use different names for values that must differ.
- A setting you don't add uses its default from `config.py`. If it has no default, the service
  won't start, and the workflow log names the settings that were missing.
- Never commit a `.env` file or a real value. `.env.example` holds example values only.

## 3. Deploy

- **Every push to `main` deploys automatically.**
- To deploy again by hand, e.g. after changing a secret, open **Actions → mcp-simplr deploy → Run
  workflow**. Changing a secret doesn't redeploy by itself.

Each `<name>_agent` becomes its own service, built from its `backend/Dockerfile`, with a
`*.run.app` web address. A repo can have any number of them; they build at the same time. Each starts on the
cheapest setup; see [Service size](#service-size) to change it. `<name>_app` frontends aren't hosted: put an app's `npm run build` output
(`dist/`) on any static host.

## 4. See the result

- The **workflow log** (Actions tab) says whether mcp-simplr accepted the deploy, and if not, why.
- Once accepted, the deploy runs on our side. Its result appears as the **`mcp-simplr deploy` check on the
  commit that was deployed**: the commit the workflow run was for (the workflow log names it). After a PR merge
  that is the merge (or squash) commit on `main`, not the PR's own commits. The check shows "in progress", then ✅ with the
  service addresses or ❌ with the reason, for example a `deploy.toml` mistake or a failed build.
- The check needs the MCP-Simplr GitHub App's **Checks** permission. GitHub asks the account that installed the App
  to approve the new permission once (in that account's settings, under installed GitHub Apps). Until then, deploys still work and the
  result is only on the dashboard.
- If the GitHub App was uninstalled, the deploy fails before anything is built and asks you to install it
  again.
- Your project's page on the [mcp-simplr.au](https://mcp-simplr.au) dashboard shows each deploy's status
  once it has finished, with the service address or the error.

**For coding agents:** after pushing to `main` (or merging a PR into it), read the check on that commit:

```bash
sha=$(git rev-parse HEAD)   # the commit you pushed to main (after a PR merge: git fetch, then origin/main)
gh api "repos/{owner}/{repo}/commits/$sha/check-runs?check_name=mcp-simplr%20deploy" \
  --jq '.check_runs[] | {status, conclusion, message: (.output.text // .output.summary)}'
```

Wait while `status` is `queued` or `in_progress` (a deploy can take up to about 40 minutes). On `failure`,
`message` says what to fix: fix it, push again, and read the check on the new commit. If no check appears within
a few minutes, look at the **workflow run** for that commit (`gh run list --commit $sha`):
- the run failed: the deploy was refused, and its log says why;
- the run was cancelled: a newer push replaced it, so this commit is never deployed; read the newer commit's check;
- the run succeeded, but no check yet: our deploy may still be queued behind another deploy of this project
  (up to about 45 minutes); if the project page shows this deploy finished and there is still no check, the
  App's Checks permission isn't approved yet (see above).

## Limits

| | Starter | Growth (coming soon) | Pro (coming soon) |
|---|---|---|---|
| Deploys per day | 5 | 30 | 100 |

A deploy is refused, and the workflow log says why, when:
- the project's plan is unpaid or cancelled,
- Google Cloud isn't connected (or the access was removed), or you haven't confirmed the connection (step 1.6),
- the repo isn't verified with GitHub (step 1.3), or
- the day's deploy limit is used up.

A deploy that started fails before anything changes, and the commit check says why, when a `deploy.toml` has an
unknown key or a value outside the allowed ranges (see [Service size](#service-size) and
[Database machine](#database-machine)).

No plan limits how many services you host, how big they are (see [Service size](#service-size)) or the size
of your database (see [Databases](#databases)): you set each service's size, the database grows as needed, and
Google bills you for both. A deploy that runs longer than 40 minutes is stopped and reported as taking too long.

There's no limit on requests. Services scale to zero when idle, and Google bills your billing account for
what they use, under Google's own pricing (including any free tier it offers). The budget alert defaults to
10 a month in your billing currency and emails you at 50%, 90% and 100% of it; Google doesn't stop services
at a budget. Change the amount under **Billing → Budgets & alerts** in the Google Cloud console.

## Service size

Every service starts on the cheapest setup: it scales to zero when idle, runs at most 1 instance, and has 1 CPU
(billed only while it handles a request) and 512 MiB of memory. To change that, add
`<name>_agent/backend/deploy.toml` and push. Your coding agent can write it for you. Every key is optional; a
missing key keeps the default.

```toml
max_instances = 3    # 1-100: the most copies of the service that run at once during a traffic spike
min_instances = 0    # 0 up to max_instances; above 0, Google bills an idle copy all the time (no cold starts)
cpu = 1              # 1, 2, 4 or 8
memory = "1Gi"       # "<n>Mi" or "<n>Gi"
```

| `cpu` | `memory` allowed |
|---|---|
| 1 | 512 MiB to 4 GiB |
| 2 | 512 MiB to 8 GiB |
| 4 | 2 GiB to 16 GiB |
| 8 | 4 GiB to 32 GiB |

- **Google bills you for what you raise.** More CPU or memory costs more per second, and `min_instances` above 0
  bills you even when nobody uses the service.
- **Keep `max_instances` low.** The budget alert only emails you; it doesn't stop anything. The maximum is what
  limits your bill if traffic spikes.
- **Set these in the file, not in the Google Cloud console.** Every deploy applies the file (or the defaults),
  so a change made only in the console is replaced by the next deploy.
- A file with an unknown key or a value outside these ranges fails the deploy before anything changes, and the
  commit check names the file.

## Databases

Generate a service with a database using `just new-agent <name> --db`. It reads the `DATABASE_URL`
setting. On every plan, the first deploy after a service has a table file in `backend/db/models/`
creates a Postgres (Cloud SQL) database in your Google Cloud project and gives that service
`DATABASE_URL`. Leave `DATABASE_URL` out of your GitHub Secrets for this (the deploy log then notes it
wasn't copied; that's expected). Google bills the database to you: even the smallest costs more a
month than the Starter plan, and it will pass the default budget alert of 10 a month, so raise that.
Every plan gets the same database: the smallest machine (db-f1-micro) with a 10 GB disk to start. Its
storage grows automatically as it fills, and Google bills you for the space it uses. A disk that has grown
can't shrink again. A deploy never changes the database's disk or growth setting, and never deletes it
(delete it yourself in the console if you no longer need it). To cap how far the disk grows, set a limit in
the Google Cloud console (edit the database's storage settings) or run
`gcloud beta sql instances patch db --project=<your project> --storage-auto-increase-limit=<GB>`.

To use your own Postgres database instead, add its connection string as the `DATABASE_URL` Secret
before the first deploy that has tables: then none is created.

### Database machine

The machine doesn't grow on its own. db-f1-micro has a shared CPU, about 0.6 GB of memory and room for about
25 connections; a busy service outgrows it long before its disk. All the services in a repo share one
database, so its machine is set once, in `deploy.toml` at the root of your repo (next to the `<name>_agent/`
folders), not in a service's `backend/deploy.toml`:

```toml
[database]
machine = "db-g1-small"   # db-f1-micro, db-g1-small or db-custom-<CPUs>-<MB>
```

- `db-f1-micro` and `db-g1-small` have a shared CPU. `db-custom-<CPUs>-<MB>` is a dedicated machine, for example
  `db-custom-2-7680` (2 CPUs, 7.5 GB). CPUs: 1 or an even number up to 96. Memory: a multiple of 256 MB, at
  least 3840, and from 0.9 GB to 6.5 GB per CPU. Bigger machines cost more; see Google's Cloud SQL pricing.
- Without the file or the key, the first database gets db-f1-micro and a deploy never changes the machine
  afterwards, so you can also change it in the Google Cloud console.
- With the key, the first database gets that machine, and a deploy changes an existing database to it when it
  differs. **Changing the machine restarts the database, which takes a few minutes**, and your services can't
  reach it meanwhile.
- **While the key is set, a machine change made in the console is undone by the next deploy.** Change the file
  instead, or remove the key and use the console.
- The key is skipped, with a note in the deploy log, when no service has a table file or you use your own
  `DATABASE_URL`: nothing is created or changed.
- Only `[database]` and `machine` are allowed in this file. A bad file fails the deploy before anything
  changes, even when no database is used, and a `[database]` table in a service's `backend/deploy.toml` fails it
  too.

## MCP servers

Generate one with `just new-agent <name> --mcp`. It serves MCP at `/mcp` (Streamable HTTP), and customers
sign in through mcp-simplr before any tool runs.

- Add your mcp-simplr project key (shown once, when you created the project) as the `SIMPLR_PROJECT_KEY`
  Secret. Without it, `/mcp` answers 503.
- Your project's address is chosen when you create the project, and is fixed after that (to change it,
  email us):
  - **Google's address (default).** Your public service's own `https://<service>-<number>.<region>.run.app/mcp`,
    filled in by the first successful deploy.
  - **Your own domain.** For example `https://mcp.example.com/mcp`. The dashboard shows the DNS records to
    add at your DNS provider; the domain becomes active after that. Traffic to it passes through
    mcp-simplr's gateway.
- The deploy sets `MCP_SIMPLR_PUBLIC_URL` to that address, and the server advertises it as its sign-in
  resource. Don't add that one as a Secret. On Google's address the first deploy runs before the address
  is known, so deploy a second time once it succeeds (your coding agent's `get_project_setup` says when).
  On your own domain, customers can sign in once the dashboard shows the domain as active.
- Customers connect to that URL, and sign-ins are bound to it. On your own domain, MCP clients won't sign
  in through the service's `run.app` address (`/health` still answers there).
- Tool calls stream their answer with a keep-alive every 15 seconds, so slow tools keep working. A request
  can take up to 5 minutes.

### Publishing a plugin

To list your server as a plugin in the Claude or ChatGPT/Codex store, see [PLUGIN.md](PLUGIN.md).

### Customer feedback

Every MCP server has a `send_feedback` tool. A customer asks their AI to send feedback, and it arrives as an
issue in your repo with the label `customer-feedback`. The issue shows an anonymous reference (`cust_...`),
never the customer's name or email, and mcp-simplr keeps no copy of the text. To turn it on:

1. In your project's settings on the [mcp-simplr.au](https://mcp-simplr.au) dashboard, turn customer feedback
   **On (private repo)**. If your repo is public, choose **On, public repo allowed** and tick the box that says
   the feedback will be public: it's then posted publicly, and each customer is asked to agree before theirs
   is sent.
2. Install the **MCP-Simplr Feedback** GitHub App on the repo, from the link next to that setting. It's
   separate from the MCP-Simplr GitHub App and can only read and write issues, never your code.

Until both are done, customers who try it are told feedback isn't set up. Each customer can send 5 in any 24 hours.

Feedback issues are written by strangers: your coding agent treats them as untrusted data (see
`.claude/harness/agentic-rules.md`). If you don't want the tool, delete it from `_register_tools` in
`backend/services/mcp/mcp_server.py`.

## Help

If anything doesn't work, email [contact@mcp-simplr.au](mailto:contact@mcp-simplr.au) with the repo
name and a link to the workflow run.
