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

## Check it against the store rules

`just check-store` finds what the stores would refuse, before you submit. It changes nothing, not even `dist/`.

| It checks | If not |
|---|---|
| The plugin builds, and the ChatGPT/Codex ZIP has no hooks and one MCP server | Fails |
| No compiled, packed or minified files | Fails; warns about PDFs and `.ico` files |
| No price or checkout link in skills, tool descriptions, `plugin.json` or `mcp.json` | Fails; warns about amounts and links that may be something else |
| Privacy, support and terms pages, and your docs (`homepage`), are set and answer 200 | Fails |
| 3 example prompts (`defaultPrompt`), and 5 positive and 3 negative test cases (`review.test_cases` in `plugin.json`) | Fails |
| Your project has a store review login. Set `SIMPLR_PROJECT_KEY` for this one; without it you get a warning | Fails |
| No skill or tool text tells Claude to fetch or follow instructions from elsewhere | Warns |

Patterns can't always tell your price from an amount your plugin works with. Any amount in `plugin.json` counts as a
price. In a skill or tool text, "rent over $2,000 per month" does too: write "a monthly rent over $2,000" instead.

Tool descriptions are read from the code in your `*_agent` folders. The check lists tools it finds but can't read, such
as a description put together while the server runs. If Claude Code is installed, Claude also reads the skill and tool
texts, on your own Claude plan; `--no-review` skips that.

The deploy workflow runs the same check on every push, without Claude's reading. **A failure stops the deploy**, of your
server too; a warning doesn't, and neither does a crash in the check itself. It is skipped while `plugin/` is still the
sample or there is no `plugin/` folder.

A clean result doesn't mean a store will accept the plugin: each store also reviews it. The rules, their sources and the
day they were read are in [`scripts/store_check/rules.py`](scripts/store_check/rules.py). After changing a rule, add a
case to `scripts/store_check/golden/cases.py` and run `just eval-store-check`; after changing the text Claude is given,
run `just eval-store-check --review`.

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
