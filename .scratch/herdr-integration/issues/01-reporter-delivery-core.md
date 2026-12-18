# 01: Reporter delivery core for state and release reports

**What to build:** The internal reporter library becomes a non-blocking Herdr pane reporting transport for agent state and release reports. It is active only inside a Herdr pane with the Herdr marker, pane id, and binary path; otherwise every call is silent. State and release calls only enqueue work to one background daemon worker; state reports coalesce to the newest pending state while release reports keep their order relative to other report kinds. Each Herdr CLI invocation is a subprocess with a 2-second timeout, failures are swallowed, sequence numbers are source-wide and strictly monotonic using nanosecond timestamps with a `max(last + 1, now)` guard, and exit can flush pending reports within a bounded window before issuing release.

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent

- [ ] Reporter is silent unless `HERDR_ENV=1`, a pane id, and a Herdr binary path are present, and all reporting failures are ignored without slowing or breaking the caller.
- [ ] State reports emit `pane report-agent` with pane id, `--source custom:a0lite-herdr`, `--agent a0lite`, `--state working|idle|blocked`, monotonic `--seq`, and optional `--message` omitted when empty.
- [ ] Release reports emit `pane release-agent` with pane id, source, agent, and monotonic `--seq`.
- [ ] Reporting uses one background daemon worker thread; hooks/callers only enqueue work and never wait for Herdr subprocesses.
- [ ] Repeated rapid state changes coalesce so only the newest pending state is delivered, while session and release reports preserve ordering.
- [ ] A single sequence value is shared across all report kinds and strictly increases even when reports are generated within the same timestamp.
- [ ] Exit performs a bounded (~2.5s) flush of queued reports before issuing release, and each subprocess invocation has a 2-second timeout with swallowed errors.
- [ ] Tests observe emitted Herdr protocol calls and foreground completion/flush behavior through an injected recording runner or fake Herdr boundary, using the repository's plain pytest style.
