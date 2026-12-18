# a0lite-herdr

Native [Herdr](https://herdr.dev) integration for [A0 Lite](https://github.com/agent0ai/a0lite).

The plugin reports the top-level interactive A0 Lite session in a Herdr pane to
Herdr: its state (`working` / `idle` / `blocked`), the saved chat and a
validated resume command, and release of the pane on exit. Reporting is silent
outside Herdr and in one-shot, piped, headless, and nested A0 Lite processes.

## Install

Install from GitHub with the A0 Lite plugin installer:

```sh
a0lite plugins install skkdevcraft/a0lite-herdr
```

Inside a running A0 Lite session, use `/plugins install skkdevcraft/a0lite-herdr`.
The install source is `skkdevcraft/a0lite-herdr`; the plugin is named
`skkdevcraft/a0lite_herdr` and is recorded as installed from that source.
Requires A0 Lite `>=0.16`.

## Plugin layout

The repository root is the installable A0 Lite plugin root:

```
plugin.json          plugin manifest
extensions/herdr.py  A0 Lite extension loaded by the plugin system
reporter.py          internal Herdr pane reporting library
pyproject.toml       development/test configuration
tests/               development tests, not loaded by A0 Lite
docs/                development docs
.scratch/            specs and implementation notes
```

A0 Lite imports only `extensions/*.py` and the modules they reach. The
extension imports the reporter from the plugin root with
`from ..reporter import Reporter`; there is no separate `a0lite_herdr` package
or compatibility import shim. `reporter.py` is an internal library, not a
public API.

## Development

Link a working tree into A0 Lite's config root so the plugin loads like an
installed one:

```sh
mkdir -p ~/.a0lite/config/.a0lite/plugins/skkdevcraft
ln -s "$PWD" ~/.a0lite/config/.a0lite/plugins/skkdevcraft/a0lite_herdr
```

Check `/plugins` and use `/reload` after changes. To test end to end, run
`a0lite` interactively in a Herdr pane; start A0 Lite outside Herdr and no
reports are sent.

Run the test suite from the repository root with the environment's `pytest`
executable:

```sh
pytest
```

The tests are self-contained: they fake the A0 Lite extension seams and the
Herdr CLI boundary, and do not require an installed A0 Lite or Herdr.

## Behavior

- Reporting is active only for an interactive, top-level A0 Lite session inside
  a Herdr pane (`HERDR_ENV=1`, non-empty `HERDR_PANE_ID`, and `HERDR_BIN_PATH`).
  It is silent outside Herdr, for one-shot commands, for piped and headless
  ACP/pipe runs, and when `A0LITE_SESSION` was present in the process
  environment at startup (nested A0 Lite). On Linux the startup environment is
  recovered from `/proc/self/environ` because A0 Lite clears the live variable
  before plugins load.
- State precedence is: any open dialog (including the pre-session project trust
  dialog) is `blocked`; otherwise active agent work (turns, tool calls, and
  standalone compaction) is `working`; otherwise an active session is `idle`.
  Closing a dialog recomputes the state from what remains.
- A blocked message is the dialog label's first non-empty line, whitespace
  collapsed, capped at 120 characters with a trailing `…` when truncated, and
  omitted when empty.
- At interactive session start the plugin reports `idle` and then the saved
  chat reference when available. Saving a chat refreshes the session reference
  without changing state.
- The session id is the saved chat id, which must be ASCII alphanumeric. Resume
  argv is `[launcher, "resume", "<chat-id>"]` only when the chat is saved and
  the launcher is the plain command name `a0lite` or `a0`; otherwise only the
  session id is reported, without resume argv.
- `/reload` and trust-triggered process restarts flush pending reports without
  releasing the pane. A real exit flushes queued reports with a bounded wait
  (about 2.5 seconds), then releases the pane. An interactive launch that
  claimed the pane and exits before reaching a session also releases it.
- Reporting runs on one background daemon worker thread. Hooks only enqueue
  reports; rapid state changes coalesce to the newest pending state while
  session and release reports keep their order. Each Herdr CLI call has a
  2-second timeout, and all delivery failures are ignored.

## Herdr protocol

The plugin invokes Herdr's CLI at `HERDR_BIN_PATH` with source
`custom:a0lite-herdr` and agent `a0lite`, and one monotonically increasing
`--seq` across all reports from the source:

- State: `herdr pane report-agent <pane> --source custom:a0lite-herdr --agent a0lite --state working|idle|blocked --seq <n> [--message <text>]`
- Session: `herdr pane report-agent-session <pane> --source custom:a0lite-herdr --agent a0lite --seq <n> --agent-session-id <chat-id> [-- <launcher> resume <chat-id>]`
- Release: `herdr pane release-agent <pane> --source custom:a0lite-herdr --agent a0lite --seq <n>`

Observed Herdr behavior (verified against Herdr 0.9.5):

- Herdr accepts agent states `idle`, `working`, `blocked`, and `unknown`; this
  plugin sends only `working`, `idle`, and `blocked`.
- A resume command is rejected unless the same source already holds the pane
  from a state report, which is why the initial `idle` state report is sent
  before the session report.
- Resume argv must start with a plain command name on `PATH`, stay within
  Herdr's argument-count and byte-size limits, and contain no apostrophe or
  control characters. When no resume argv is valid, the session report omits
  the `--` separator and still reports only the session id.
- Herdr requires no custom patch and no Herdr-side plugin; it only needs the
  pane agent reporting commands above and the standard `HERDR_*` pane
  environment.
