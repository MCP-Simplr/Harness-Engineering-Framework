# Deploying with mcp-simplr

One-click deployment hosts your `<name>_agent` services for you on Google Cloud. You don't need a
Google account or any cloud setup: you push to GitHub and mcp-simplr builds and runs the code.

## 1. Pick a plan and register the repo

1. Sign in at [mcp-simplr.au](https://mcp-simplr.au) and pick a plan for your project.
2. In the dashboard, register this GitHub repo against the project.
3. The dashboard then shows three values. Add each one as a GitHub repo **Variable** (repo
   **Settings → Secrets and variables → Actions → Variables → New repository variable**):

   | Variable | What it is |
   |---|---|
   | `MCP_SIMPLR_GCP_PROJECT` | the Google Cloud project we created for this repo |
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
| Monthly hosting allowance | A$3 of compute (about 14 hours of a busy instance) | coming soon | coming soon |
| Deploys per day | 10 | 30 | 100 |
| Database | bring your own `DATABASE_URL` | included | included |

A deploy is refused, and the workflow log says why, when:
- the project's plan is unpaid or cancelled,
- the day's deploy limit is used up,
- the repo has more `_agent` folders than the plan's hosted services, or
- the project is paused (below).

There's no limit on requests. A service only uses its allowance while it's starting up or handling
requests: an idle service costs nothing. On Starter that's about 250,000 requests a month if each takes
200 ms; more when requests overlap, fewer when each request wakes an idle service (start-up time counts).
We check every hour, adding up all of the repo's services. When this month's allowance is used up, every
service is paused (its address stops answering; nothing is deleted) until the 1st of next month (Sydney
time) or within the hour after a plan upgrade, and the dashboard says so. Deploy again after it resumes.

Separately, each project has a monthly spending limit that also covers builds and storage. If it's
reached, the services are paused the same way and stay paused until we've looked at what happened: email
[contact@mcp-simplr.au](mailto:contact@mcp-simplr.au).

## Databases

Generate a service with a database using `just new-agent <name> --db`. It reads the `DATABASE_URL`
setting. Bring your own Postgres database and add its connection string as the `DATABASE_URL` Secret.
Growth and Pro (coming soon) will include a database.

## Help

If anything doesn't work, email [contact@mcp-simplr.au](mailto:contact@mcp-simplr.au) with the repo
name and a link to the workflow run.
