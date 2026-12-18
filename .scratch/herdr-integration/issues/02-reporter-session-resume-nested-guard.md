# 02: Reporter session, resume validation, and nested-session guard

**What to build:** The internal reporter library reports saved-chat identity and validated resume commands through Herdr's `report-agent-session` operation without reporting an `idle` state. Resume argv is exactly `[launcher, "resume", "<chat-id>"]` and is only included when the chat id is saved and valid and the launcher is a plain `a0lite` or `a0` command name satisfying Herdr's resume command rules; otherwise only the session id is sent. The reporter also disables itself completely when `A0LITE_SESSION` was present in the process's startup environment, recovering the startup value on Linux from the process's initial environment even after launch configuration removes the variable from the live environment.

**Blocked by:** 01 (Reporter delivery core for state and release reports).

**Status:** ready-for-agent

- [ ] Session reports emit `pane report-agent-session` with pane id, source, agent, monotonic `--seq`, `--agent-session-id <chat-id>`, and only include a `--` resume separator plus `[launcher, "resume", "<chat-id>"]` when the resume argv is valid.
- [ ] Saving a chat during active work never emits an `idle` state report.
- [ ] Chat ids are validated as alphanumeric; launchers are accepted only as plain `a0lite` or `a0` command names with no slashes, whitespace, apostrophes, or control characters; invalid or unsafe resume data omits resume argv while still reporting the session id when the id is valid.
- [ ] Reporter is a complete no-op when `A0LITE_SESSION` was present in the initial process environment, including on Linux when the live environment no longer contains it; the guard is disabled for a real top-level session whose startup environment lacked it.
- [ ] Reporting requires Herdr's environment marker, pane id, and binary path; all failures remain swallowed.
- [ ] Tests cover exact session protocol arguments, resume acceptance/omission rules, startup-environment nested guard behavior, and absence of state reports from session updates.
