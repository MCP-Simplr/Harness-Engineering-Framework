# Connect Google Cloud to mcp-simplr

This sets up a Google Cloud project for your repo, billed to your own Google billing account, and lets
mcp-simplr deploy your `_agent` services into it. It takes about two minutes and is safe to run again.

## Before you start

You need a Google account ([create one](https://accounts.google.com/signup)) and a Google Cloud billing account
with a card. If you don't have one, create it at
[console.cloud.google.com/billing/create](https://console.cloud.google.com/billing/create), then come back.

## Run the setup

Copy the command with your connect code from your coding agent, or from your project's page on the mcp-simplr
dashboard, and paste it into the terminal below. It looks like:

```bash
bash setup/connect-google-cloud.sh -- mcpc_<your-code>
```

It shows which GitHub repo and Google account it connects and asks before changing anything; check that
both are yours. The code works once and expires after about 30 minutes; if it does, get a new one from your
coding agent or the dashboard. Want to see the changes first? Add `--dry-run` before the `--`.

## What mcp-simplr can and can't do in this project

mcp-simplr's deploy account gets one role, `mcpSimplrDeployer`, on this project only. It can build and
deploy your services and make them public, delete services whose `_agent` folder you removed, delete old
images and old setting versions, create settings and add new versions (it can replace a value, never read
one), and create or resize a database and set its user's password (Growth/Pro). It has no permission to read
your settings' values, delete or export a database, change who has access to the project, turn on APIs, or
touch any other project or your billing. The code it deploys runs as `runtime`, which does
read your settings and use your database, so, as with any host, you trust mcp-simplr with them. Google bills
you directly for what your services use, and the setup adds a budget alert (default 10 a month in your
billing currency) that emails you.

To remove mcp-simplr's access (your services keep running):

```bash
bash setup/connect-google-cloud.sh --disconnect <mcps-project-id>
```

## Done

The script ends with `Connected` and your Google Cloud project number. Confirm the connection yourself: open the
confirm link your coding agent gave you, or go back to your project page on the mcp-simplr dashboard (it shows the
question by itself; reload it if you closed it). Check that the page shows the same project number, then answer **Yes**.

Only confirm if this run, your own, printed `Connected`. Then push to `main` (or run the
**mcp-simplr deploy** workflow) to deploy. There's nothing to copy into GitHub: the deploy asks mcp-simplr
which Google Cloud project to use.
