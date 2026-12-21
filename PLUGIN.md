# Building your plugin for the stores

You write one plugin in [`plugin/`](plugin/). `just build-plugin` turns it into a package for each store:

| Output | Store | What you do with it |
|---|---|---|
| `dist/claude/` | Claude | Put its contents in a **public** repo on github.com; Claude's store reads plugins from there |
| `dist/openai/plugin.zip` | ChatGPT and Codex | Upload it at [platform.openai.com/plugins](https://platform.openai.com/plugins) |

Everything in both packages is public. Anything you charge for belongs on your MCP server, never in `plugin/`.

## What goes in `plugin/`

The folder starts as a working sample. Replace its texts, `example.com` addresses and icon with yours.

| File | What it is |
|---|---|
| `plugin.json` | Name, version, texts, links and icon. Raise `version` for every release |
| `mcp.json` | Your one MCP server. Change its name and `url` (your project's address, ending in `/mcp`); keep the `auth` block |
| `skills/<name>/SKILL.md` | Your free skills, at least one |
| `hooks/` | Optional, `hooks.json` and its scripts. Claude only: OpenAI doesn't accept hooks, so its ZIP leaves this folder out |
| `assets/` | Icons: square, at least 48 by 48 |
| `README.md`, `LICENSE` | Claude's store needs both, with at least 40 words in the README |

`plugin.json` and `mcp.json` use the open Agent Plugins format, which OpenAI reads as it is. The build writes Claude's
versions from them. The build refuses links, hidden files and names that usually hold secrets (such as `.env` or `.key`),
but it can't tell what is in the other files: look through `dist/` before you submit.

On Windows, hook scripts lose the "executable" mark that macOS and Linux need. Call them through `bash` in `hooks.json`.

## Check the result

- Claude: `claude plugin validate dist/claude --strict` (Claude Code 2.1.281 or later; older versions warn about the
  store's link and icon fields). Then choose **Validate** when you submit at [claude.ai/directory/manage](https://claude.ai/directory/manage).
- OpenAI has no local check. It checks the ZIP when you upload it.

The build only makes sure a package can be accepted for checking. Each store then reviews the plugin itself.

## OpenAI's domain check

OpenAI asks you to prove that you control your server's address. It shows you a token:

1. Add it to your GitHub repo as a Variable (or Secret) named `OPENAI_APPS_CHALLENGE`.
2. Run the deploy again (**Actions → mcp-simplr deploy → Run workflow**).
3. Open `https://<your address>/.well-known/openai-apps-challenge`. It should show only the token. Then choose **Verify Domain**.

Every server in one repo with this setting gets the same token, so list one plugin per repo.

A server made before this route was added to the template needs these copied in from `templates/agent/backend/`:
`endpoints/mcp/openai_challenge.py`, `OPENAI_CHALLENGE_PATH` in `constants.py`, `openai_apps_challenge` in `config.py`,
`OPENAI_APPS_CHALLENGE` in `.env.example`, and the import and `include_router` lines for it in `main.py`.

## Charging for a tool

Servers made with `just new-agent <name> --mcp` have `SimplrCharge`; the server's own `CLAUDE.md` shows how to use it.
When a customer needs funds it gives the AI a link to show: your public page for ChatGPT and Codex, where checkout links
aren't allowed, and the top-up page everywhere else. mcp-simplr can't recognise the Codex command-line app yet if it signs
in through an address on the customer's own computer, so that one may still get the top-up page.

Store rules were read on 2026-12-21; the links are in
[`scripts/plugin_build/store_rules.py`](scripts/plugin_build/store_rules.py).
