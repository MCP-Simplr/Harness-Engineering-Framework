# Deploying with mcp-simplr

One-click deployment builds and runs your `<name>_agent` services on Google Cloud, in a project you own.
Google bills you directly for what the services use; mcp-simplr only deploys. After a one-time setup you
push to GitHub and mcp-simplr builds and deploys the code.

## 1. Pick a plan, register the repo, connect Google Cloud

1. Sign in at [mcp-simplr.au](https://mcp-simplr.au) and pick a plan for your project.
2. In the dashboard, register this GitHub repo against the project.
3. You need a Google account and a Google Cloud billing account with a card
   ([create one](https://console.cloud.google.com/billing/create)).
4. On the dashboard, click **Connect Google Cloud**. It opens Google Cloud Shell with
   [`setup/connect-google-cloud.sh`](setup/connect-google-cloud.sh) and shows the command to paste, with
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
5. The script, and then the dashboard, show three values. Add each one as a GitHub repo **Variable**
   (repo **Settings → Secrets and variables → Actions → Variables → New repository variable**):

   | Variable | What it is |
   |---|---|
   | `MCP_SIMPLR_GCP_PROJECT` | your Google Cloud project for this repo |
   | `MCP_SIMPLR_WORKLOAD_IDENTITY_PROVIDER` | lets this repo's workflow sign in without a stored key |
   | `MCP_SIMPLR_SERVICE_ACCOUNT` | the account the workflow signs in as; it can create and update settings, never read them |

   None of these is secret. Until they are set, the deploy workflow is skipped.

## 2. Add your settings as GitHub Secrets

Each service lists every setting it reads in `<name>_agent/backend/.env.example`. For **every** name
in those files, add a GitHub repo **Secret** with the same name and the real value (**Settings →
Secrets and variables → Actions → Secrets → New repository secret**). A setting that isn't secret
(e.g. `LOG_LEVEL`) can be a Variable instead.

- Only names listed in an `.env.example` are copied. Other Secrets in the repo are never sent anywhere.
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
`*.run.app` web address. `<name>_app` frontends aren't hosted: put an app's `npm run build` output
(`dist/`) on any static host.

## 4. See the result

- The **workflow log** (Actions tab) says whether mcp-simplr accepted the deploy, and if not, why.
- Your project's page on the [mcp-simplr.au](https://mcp-simplr.au) dashboard shows each deploy's status
  once it has finished, with the service address or the error.

## Limits

| | Starter | Growth (coming soon) | Pro (coming soon) |
|---|---|---|---|
| Hosted services (`_agent` folders) | 1 | 3 | 10 |
| Max instances / memory per service | 1 / 512 MiB | 3 / 1 GiB | 10 / 2 GiB |
| Deploys per day | 5 | 30 | 100 |
| Database | bring your own `DATABASE_URL` | created for you | created for you |

A deploy is refused, and the workflow log says why, when:
- the project's plan is unpaid or cancelled,
- Google Cloud isn't connected (or the access was removed),
- the day's deploy limit is used up, or
- the repo has more `_agent` folders than the plan's hosted services.

There's no limit on requests. Services scale to zero when idle, and Google bills your billing account for
what they use, under Google's own pricing (including any free tier it offers). The budget alert defaults to
10 a month in your billing currency and emails you at 50%, 90% and 100% of it; Google doesn't stop services
at a budget. Change the amount under **Billing → Budgets & alerts** in the Google Cloud console.

## Databases

Generate a service with a database using `just new-agent <name> --db`. It reads the `DATABASE_URL`
setting. Bring your own Postgres database and add its connection string as the `DATABASE_URL` Secret.
On Growth and Pro (coming soon), a deploy creates a small Cloud SQL database in your project when an
`.env.example` lists `DATABASE_URL` and you haven't set your own; Google bills it to you.

## Help

If anything doesn't work, email [contact@mcp-simplr.au](mailto:contact@mcp-simplr.au) with the repo
name and a link to the workflow run.
