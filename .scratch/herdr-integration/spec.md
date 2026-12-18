Status: ready-for-agent

## Problem Statement

A0 Lite sessions running inside Herdr panes are invisible to Herdr's native agent integration. Herdr cannot show whether an A0 Lite pane is working, idle, or waiting on the user, cannot offer a saved chat to resume after a restart, and cannot tell when the agent has left a pane. Users juggling several panes have to inspect each terminal manually and lose the ability to resume A0 Lite chats from Herdr.

## Solution

Ship an installable A0 Lite plugin from this repository that lets the top-level interactive A0 Lite session inside a Herdr pane report itself through Herdr's agent-side pane reporting protocol. The plugin reports lifecycle state (`working`, `idle`, `blocked`) with the source `custom:a0lite-herdr` and agent label `a0lite`, reports the current saved chat with a validated resume command, and releases the pane when the user really exits the session. All reporting happens in the background and failures are ignored, so Herdr never slows down or interrupts A0 Lite. Outside Herdr, in one-shot commands, in piped/headless runs, and in nested A0 Lite processes, the plugin does nothing.

## User Stories

1. As a Herdr user running A0 Lite in a pane, I want the pane to show `working` while A0 Lite is doing agent work, so that I can see at a glance which panes are busy.
2. As a Herdr user, I want a quiet A0 Lite session in a pane to show `idle`, so that I can tell it is ready for input.
3. As a Herdr user, I want an open A0 Lite dialog to show `blocked`, so that I know a pane needs my response before it can continue.
4. As a Herdr user, I want the blocked message to summarize the dialog's label in one short line, so that I can recognize what the pane is waiting for without opening it.
5. As a Herdr user, I want closing a dialog to restore `working` if work is still active and `idle` otherwise, so that pane state stays truthful.
6. As a Herdr user, I want the pre-session project trust dialog to show `blocked` before the session has fully started, so that a pane waiting on trust is not misrepresented as idle.
7. As a Herdr user, I want the saved chat identity reported to Herdr without pretending the agent is idle, so that saving a chat during work does not flip the pane to idle.
8. As a Herdr user, I want Herdr to offer a resume command for the saved chat when a plain `a0lite` or `a0` launcher is on PATH, so that I can restore that exact chat from Herdr.
9. As a Herdr user, I want the resume command omitted when a safe plain launcher cannot be formed, while the session id is still reported, so that Herdr never receives an invalid resume command.
10. As a Herdr user, I want the session id and resume command refreshed whenever a chat is saved, so that Herdr always has the latest resumable chat.
11. As a Herdr user, I want a newly started interactive session to report `idle` immediately with its saved-chat reference if one exists, so that the pane shows the correct starting state.
12. As a Herdr user, I want `/reload` and trust-triggered process restarts to keep pane ownership intact, so that the pane does not flicker to unmanaged or release the agent during an internal restart.
13. As a Herdr user, I want a real exit from the interactive session to release the pane only after queued reports are flushed, so that Herdr clears the agent cleanly and does not see stale state afterward.
14. As a Herdr user, I want an interactive launch that exits before reaching a session to release the pane it claimed, so that failed starts do not leave stale ownership behind.
15. As a Herdr user, I want only the top-level interactive A0 Lite session in a pane to report, so that nested A0 Lite processes do not overwrite or release the outer pane's state.
16. As a Herdr user, I want the plugin to stay silent outside Herdr, for one-shot commands, for piped runs, and for headless ACP/pipe sessions, so that non-interactive use has no side effects.
17. As an A0 Lite user, I want reporting to never block or slow turns, dialogs, or shutdown, so that Herdr integration has no effect on agent responsiveness.
18. As an A0 Lite user, I want repeated rapid state changes to coalesce to the newest state while keeping session and release reports in order, so that Herdr sees current state without a backlog of stale reports.
19. As an A0 Lite user, I want all Herdr reporting failures to be ignored, so that a missing or broken Herdr binary cannot break an A0 Lite session.
20. As an A0 Lite user, I want to install this repository as an A0 Lite plugin using the standard plugin installer, so that setup needs no Herdr-side changes or custom patching.
21. As a developer, I want the reporter logic kept as an internal library used by the plugin extension, so that its behavior can be tested without loading the full A0 Lite runtime.
22. As a developer, I want the old public reporter import path replaced by the clean plugin layout without a compatibility shim, so that the codebase has one supported integration surface.
23. As a developer, I want the Herdr protocol calls to use `report-agent` for state, `report-agent-session` for session/resume updates, and `release-agent` with source, agent, and sequence, so that all calls conform to Herdr's pane protocol.
24. As a developer, I want a single monotonically increasing sequence number across every report from the source, so that Herdr never rejects reports as stale.

## Implementation Decisions

### Plugin shape and installation
- The repository root is the installable A0 Lite plugin root: `plugin.json` at the root, the extension module `extensions/herdr.py`, and the internal reporter library `reporter.py` at the root imported relatively by the extension (`from ..reporter import Reporter`).
- Install source is `skkdevcraft/a0lite-herdr`; the plugin name is the lowercase-valid `skkdevcraft/a0lite_herdr` with title `Herdr`, version `0.1.0`, and an A0 Lite minimum version constraint.
- The existing reporter remains an internal library module imported by the extension; no compatibility shim is provided for the old public import API.
- Development-only files (`tests/`, `docs/`, `.scratch/`, `pyproject.toml`) stay in the repository but are not loaded by A0 Lite; a0lite imports only `extensions/*.py` and the modules they reach. The tests import the reporter directly with `from reporter import Reporter`.

### Activation and nested-session guard
- Reporting is active only for an interactive, top-level A0 Lite session whose terminal is inside Herdr (Herdr environment marker, pane id, and Herdr binary path present).
- Reporting stays silent for one-shot commands (`a0lite info`, `a0lite message`), piped runs, headless ACP/pipe sessions, and any run outside Herdr.
- If `A0LITE_SESSION` was present in the process environment at startup, the entire reporter is disabled. Because launch configuration removes that variable from the live environment before plugins load, the startup value must be recovered from the process's initial environment on Linux rather than only from the current environment. The implementation must still satisfy the inherited-variable guard on non-Linux platforms to the extent the platform exposes it; no broader cross-platform mechanism is required beyond reading the startup value where available.

### State model and precedence
- Reported states are `working`, `idle`, and `blocked`; Herdr's `unknown` is never sent by this plugin.
- Precedence is: any open A0 Lite dialog (including the pre-session project trust dialog) means `blocked`; otherwise active agent work (turns and standalone compaction, including tool calls) means `working`; otherwise an active session means `idle`.
- Closing a blocked dialog recomputes the state from the remaining conditions, yielding `working` if work is active or `idle` otherwise.
- The blocked message is the dialog label's first non-empty line, whitespace-collapsed, capped at 120 characters with a trailing `…` when truncated; `--message` is omitted when the resulting text is empty.

### Lifecycle and ownership
- At interactive session start, report `idle` with the saved-chat reference when available.
- Never release the pane during `/reload` or trust-triggered process restarts; shutdown reports triggered by process replacement include the reloading indication and must preserve ownership through the restart.
- Release on real session exit only, after a bounded flush so previously queued reports complete first.
- If an interactive launch claims the pane and exits before reaching a session, release it on exit.
- Pre-session trust dialogs are reported as `blocked`; trust-triggered restarts pass ownership through without release.

### Session/resume reporting
- State updates use Herdr's agent state report; session identity and resume updates use Herdr's agent-session report, so saving a chat during active work does not report `idle`.
- The Herdr agent session id is the saved chat id.
- Resume argv is exactly `[launcher, "resume", "<chat-id>"]`, included only when the chat is saved and the launcher is a plain command name (`a0lite` or `a0`, derived from A0 Lite's command path) with no slashes or whitespace and satisfying Herdr's command rules (plain PATH command, argument and byte-size limits, no apostrophe or control characters). Otherwise only the session id is reported without a resume command.
- Chat ids are validated as alphanumeric; resuming by id restores the isolated chat configuration.

### Delivery
- Reporting runs on one background daemon worker thread; agent and UI hooks only enqueue work.
- The queue keeps only the newest pending state report while preserving the order of session and release reports.
- Each Herdr CLI invocation is a subprocess with a 2-second timeout; all failures are swallowed and no report ever blocks or slows the agent.
- Exit performs a bounded flush of roughly 2.5 seconds before issuing release, so queued session/state reports run first.
- One source-wide monotonic sequence value is used across state, session, and release reports, increasing even for reports generated within the same timestamp; timestamp-nanosecond values with a `max(last + 1, now)` guard satisfy this.

### Herdr protocol contract
- State reports invoke Herdr's pane agent-state command with pane id, `--source custom:a0lite-herdr`, `--agent a0lite`, `--state working|idle|blocked`, `--seq <n>`, and optional `--message <text>`.
- Session reports invoke Herdr's pane agent-session command with pane id, source, agent, `--seq <n>`, `--agent-session-id <chat-id>`, and optional resume argv separator followed by launcher and `resume` and chat id.
- Release invokes Herdr's pane release-agent command with pane id, source, agent, and `--seq <n>`.
- Herdr's environment inside a pane supplies `HERDR_ENV=1`, `HERDR_PANE_ID`, `HERDR_BIN_PATH`, and `HERDR_SOCKET_PATH`; reporting requires the marker, pane id, and binary path. Herdr state values are limited to `idle`, `working`, `blocked`, and `unknown` (no `done`).
- Herdr rejects resume commands unless the source already holds the pane via a state report, the first argument is a plain command name on PATH, and argv obeys Herdr's length/content limits.

### A0 Lite integration seams
- Hook activation at the interactive run path rather than for one-shot commands, using A0 Lite's extension hooks around session start, input dialogs, agent work, chat save, chat end, and shutdown.
- Use the input extension's dialog state and labels to detect open dialogs and derive blocked messages, including pre-session trust dialogs.
- Use the agent work wrapper to bracket active work, including compaction.
- Use chat save events to refresh saved-chat identity/resume data; use chat end for cleanup.
- Use commands shutdown with its reloading flag to distinguish real exit from process replacement; the normal shutdown path also runs at exit.
- Use the terminal/session APIs to determine whether the process is an interactive terminal session and to release on failed launches that never reached a session.

## Testing Decisions

- Tests verify externally visible behavior: the exact Herdr commands and arguments emitted, the state chosen for given dialog/work/session conditions, the blocked message text, resume argv acceptance/omission, nested-session and non-Herdr silence, coalescing/order, sequence monotonicity, failure swallowing, restart pass-through, and release/flushing behavior.
- The reporter library is tested at its highest seam by injecting a recording subprocess runner or fake Herdr boundary and a controlled environment/queue, avoiding assertions on internal threading details except where timing/flush behavior is observable.
- Extension wiring is tested through A0 Lite's extension seams with fake terminal/Herdr environments and fake chat/dialog/work events, covering activation gating, precedence, lifecycle, trust dialogs, reload versus exit, and session reporting.
- Follow the existing plain pytest-style test style already used for the reporter, and keep tests isolated from the surrounding agent session environment by clearing inherited `A0LITE_SESSION` where needed.
- A poor test would assert private helper names, internal thread scheduling, or exact wall-clock timing; good tests observe emitted protocol calls, resulting state, and bounded completion behavior.

## Out of Scope

- A Herdr plugin, Herdr-side changes or pull request, or any modification to Herdr itself.
- Pane metadata, custom status labels, or extra control actions beyond state, saved chat/resume, and release.
- Compatibility with the old public `from a0lite_herdr import Reporter` API.
- Cross-platform nested-session detection beyond reading the startup environment where the platform permits.
- Reporting from non-interactive, piped, one-shot, headless ACP/pipe, or nested A0 Lite processes.
- Reporting `unknown`, `done`, or additional Herdr states.

## Further Notes

- Herdr docs consulted for this spec include the agent integration guide, socket API, CLI reference, integrations, and session state docs; `pane report-agent`, `pane report-agent-session`, and `pane release-agent` are the relevant CLI operations.
- Existing reporter behavior already has source `custom:a0lite-herdr`, agent `a0lite`, Herdr environment gating, 2-second subprocess timeout, and swallowed failures; it needs changing from reporting sessions as idle-state reports to the session command, adding `--agent` and `--seq` to release, adding monotonic sequencing, coalescing, nested gating, and resume validation/cleanup.
- When implementing, add the root plugin manifest and extension, update the internal reporter and existing tests, and refresh the README; verify with the project's pytest executable from the repository root and remove any test artifacts.
