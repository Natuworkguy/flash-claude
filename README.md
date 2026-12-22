# Claude for Flash

A [Flash](https://github.com/Natuworkguy/Flash) extension that adds
Anthropic's Claude models as a model provider. Once it is installed,
Claude is picked like any other model:

```text
/model @claude/opus-5-5
```

It also shows in the web UI's model menu, can be a spark's model, and
runs sub-agents. Everything Flash does with a model works: tools,
images, thinking, and streaming in the web UI.

## Install

```text
/extension install github@Natuworkguy/flash-claude
```

The repository is private, so that works where git can already sign in
to GitHub as someone with access. Anywhere else, clone it and install
from the folder:

```bash
git clone https://github.com/Natuworkguy/flash-claude
flash install path@flash-claude
```

For API usage, press **Connect Claude Console** in its settings (or `/extension press claude
login` in the terminal). It installs the `ant` program if it is not
there and opens your browser to sign in, and no API key is needed. It
needs a Flash new enough to show buttons in an extension's settings.

Or leave **Account** blank and give it an API key from the Claude Console. The easiest place is
its own settings: on Flash's Extensions page, **Settings** on Claude,
then **API key**. It shows as bullets and is never shown again, only
that it is saved. In the terminal:

```text
/extension set claude api_key sk-ant-...
```

That key goes ahead of one in the environment, so it works whatever
`ANTHROPIC_API_KEY` is. Leave it empty to use `ANTHROPIC_API_KEY`
(`/set ANTHROPIC_API_KEY sk-ant-...`), or nothing at all if you signed in
with `ant auth login`.

The first request installs Anthropic's Python SDK into the extension's
own folder, which takes a few seconds once. Nothing is added to the
Python Flash runs on.

## Use your Claude subscription

In **Extensions → Claude → Settings**:

1. If you don't already have Claude Code, click **Install Claude Code**
   (macOS and Linux). On Windows, follow Anthropic's [setup instructions](https://code.claude.com/docs/en/setup).
2. Click **Connect Claude Plan** and choose your Claude subscription in
   the browser, not Claude Console. A verified sign-in says Connected.
3. Choose **Claude Plan Sonnet**, **Opus**, or **Haiku** in the model
   picker, or use `/model @claude-plan/sonnet`.

**Plan account** is optional. Give each plan login a short name if
you want to switch between accounts. Sign-ins are isolated from one
another and from the existing Claude Console sign-in.

This uses the official Claude Code binary in print mode, with all its
built-in and MCP tools disabled. Claude can propose a **Flash** tool;
Flash still applies its normal permission and approval rules. This mode
supports text and Flash tool requests, not image input or token-by-token
streaming. It does not use API keys or fall back to Console. Anthropic
applies your [subscription limits](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan)
and any extra usage you've enabled for that plan. Use an
`@claude/…` model to explicitly switch back to the API provider.

## Switch Claude accounts

In Flash, open **Extensions → Claude → Settings**. In **Account**, choose
**Add another account…**, type a name such as `personal`, and press **Log
in**. Finish the official Claude Console sign-in in your browser. Repeat
with another name such as `work`. Then pick either saved account from the
dropdown without signing in again. On earlier versions of Flash the field
is plain text; enter the saved name instead. For terminal use:

```text
/extension set claude account personal
/extension press claude login
/extension set claude account work
/extension press claude login
/extension set claude account personal
```

Names ignore case and can contain up to 32 letters, digits, hyphens or
underscores, starting with a letter or digit. The setting applies to
future Claude requests from this Flash installation, including requests
from existing chats. To keep messages separate, start a new chat before
using a different account. Flash does not switch accounts when sign-in
fails or a limit is reached.

Leave **Account** blank to return to your original API key or `ant`
sign-in. Named accounts use the browser sign-in, not the default API key,
and don't show the default account's balance. Each named sign-in is
managed by `ant` in its own local directory under
`~/.flash/claude-accounts/`. The extension does not alter the sign-ins
used by other applications.

## Models

`/model` lists what the API offers your key. Before the first request,
or offline, it lists the current models:

| Flash name | Model |
| --- | --- |
| `@claude/opus-5-5` | Claude Opus 5.5, the default choice |
| `@claude/fable-5-1` | Claude Fable 5.1, the most capable |
| `@claude/sonnet-5-5` | Claude Sonnet 5.5, quicker and cheaper |
| `@claude/haiku-5-5` | Claude Haiku 5.5, the fastest |

Every name is the API's model id without `claude-`, so any model your
key can use works, such as `@claude/opus-4-8`. A version can be written
with a dot too, as the models are named: `@claude/opus-5.5` is
`@claude/opus-5-5`.

## Settings

The API key is set on the Extensions page, or with `/extension set claude api_key <key>`. The rest are set with `/set NAME VALUE`, saved in `~/.flash.env`.

| Setting | Meaning |
| --- | --- |
| Account | Pick a named Claude sign-in. Blank keeps the existing credentials. |
| Connect Claude Console | A button: installs `ant` if it is missing, then signs you in to the selected account. |
| API key (the extension's own setting) | Your key, kept by Flash and shown only as bullets. Goes ahead of `ANTHROPIC_API_KEY`. |
| `ANTHROPIC_API_KEY` | Your key, if the setting is empty. Not needed after `ant auth login`. |
| Effort (the extension's own setting) | How hard Claude thinks: `low`, `medium`, `high` (the default), `xhigh` or `max`. Higher is slower and costs more; `xhigh` suits long coding work. While a `@claude` model is in use it is a slider in Flash's message box, beside the model; the picker is in the prompt bar. A reply Flash asks to think harder (Think harder, or Flash turning thinking on by itself) runs at `max`. |
| `CLAUDE_EFFORT` | The same, for a Flash too old to have the Effort setting. |

## How it talks to Claude

- **Thinking** is adaptive, and its summary shows where Flash shows a
  model's thinking. Models older than 4.6 run without it.
- **Replies are replayed exactly.** Flash keeps only a reply's text and
  tool calls; the extension keeps the rest (thinking and tool ids) in
  `.replies/` in its folder, the newest 2000, and sends each reply back
  as Claude wrote it.
- **Prompt caching** is on, so each step of a long task re-reads the
  conversation so far at the cached price.
- **Refusal fallback** is on for the models that support it: if a
  safety check declines a request, the API runs it again on a model
  that can take it, in the same call.
- **Large pictures are shrunk to fit.** The API takes no side over
  8000 pixels (2000 once a request has more than 20 pictures) and no
  more than 5 MB, so a bigger one, such as a full-page screenshot, is
  scaled down first. That installs Pillow into the extension's folder
  the first time it is needed; if it cannot, the picture is left out
  with a note instead of failing the request.
- **A cut-off tool call is never run**: if a reply runs out of room in
  the middle of a tool call, Flash is told so instead.

Your conversations go to Anthropic's API, so `/stats` never counts these
models as running on your own machine.

## Development

```bash
python -m pytest
```

The account tests exercise the login, provider and balance programs
with stand-ins for `ant` and the SDK. They do not open a browser or
call the API.

MIT licensed. See [LICENSE](LICENSE).

## Your balance

Turn on **Show my balance** in this extension's settings, and while a chat
uses a `@claude/` model, what is left on your API account shows under the
message box, on the web and in the terminal.

The API has no way to read the prepaid credit left on an account, so it is
worked out from what you spend. It needs an **Admin API key** (Claude Console,
Settings, Admin keys), which only reads your organization's costs here:

- Set **Balance** and **Balance as of** to the credit you had on a day, and
  the line says roughly what is left now: `Claude ≈ $60.98 left · 4h ago`.
- Leave Balance at 0, and it says what this month has cost so far:
  `Claude $13.01 this month · 4h ago`.

The figures come from the Usage and Cost Analytics API, which runs a few
hours behind (it refreshes within 4 to 24 hours), so the line says how fresh
they are. It is looked at every five minutes at most, and only with the
switch on.

