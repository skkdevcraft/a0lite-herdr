# 03: Extension wiring for A0 Lite interactive session lifecycle

**What to build:** The A0 Lite plugin extension wires the internal reporter into A0 Lite's extension seams so that only the top-level interactive A0 Lite session inside a Herdr pane reports itself. It reports `idle` with saved-chat/resume data at session start, `working` while agent work (turns, standalone compaction, nested work, tool calls) is active, `blocked` whenever an input dialog is open (including the pre-session project trust dialog) with a one-line blocked message derived from the dialog label, and restores `idle`/`working` when dialogs close. Chat saves refresh session id/resume data without forcing idle. Reloads and trust-triggered restarts pass pane ownership through without release, real exits flush and release, and interactive launches that claim the pane but fail before reaching a session release on exit. One-shot commands, piped/headless ACP/pipe runs, non-terminal runs, nested A0 Lite processes, and runs outside Herdr stay silent.

**Blocked by:** 02 (Reporter session, resume validation, and nested-session guard).

Status: resolved

- [x] Activation is limited to the top-level interactive terminal session inside Herdr; one-shot commands, piped runs, headless ACP/pipe sessions, nested sessions, and non-Herdr runs emit nothing.
- [x] Pre-session project trust dialog reports `blocked`, and if the interactive launch exits before reaching a session, the claimed pane is released on exit.
- [x] State precedence is blocked (any open dialog, including trust) over working (active turns/compaction/nested work/tool calls) over idle (active session, including initial session start).
- [x] Blocked message is the dialog label's first non-empty line, whitespace-collapsed, capped at 120 characters with a trailing `…` when truncated, and `--message` is omitted when empty.
- [x] Closing a blocked dialog recomputes state to `working` if work is active, otherwise `idle`.
- [x] Chat save events refresh session id/resume reporting without emitting an idle state report; chat end performs cleanup; launcher is derived from A0 Lite's command path and only plain `a0lite`/`a0` launchers produce resume argv.
- [x] Reload and trust-triggered restarts preserve ownership without releasing; real shutdown flushes then releases; reporting never blocks agent turns, dialogs, or shutdown.
- [x] Tests exercise extension wiring through A0 Lite extension seams with fake terminal/Herdr environments and fake chat/dialog/work events, covering activation gating, precedence, lifecycle, trust dialogs, reload versus exit, and session reporting.

## Answer

Delivered in commit `748b4ed` (with code review fixes in `0c967cb`). The extension at `extensions/herdr.py` wires the internal reporter into A0 Lite's extension seams for top-level interactive terminal sessions inside Herdr only, leaving one-shot, piped/headless ACP, non-terminal, nested, and non-Herdr runs silent. State precedence is blocked (any open dialog, including the pre-session project trust dialog) over working (turns, standalone compaction, nested work, tool calls) over idle (active session start). Blocked messages use the first non-empty line of the dialog label, whitespace-collapsed, capped at 120 characters with `…`, and omitted when empty; closing a dialog recomputes working or idle. Chat saves refresh session/resume reporting without forcing idle; launcher derives from A0 Lite's command path and only plain `a0lite`/`a0` produce resume argv. Reload and trust restarts pass ownership through without release, real exits flush then release, and failed interactive launches that claimed the pane release on exit. Covered by extension lifecycle wiring tests in the pytest suite (52 passed from repo root).
