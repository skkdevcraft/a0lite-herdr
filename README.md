# a0lite-herdr

Native [Herdr](https://herdr.dev) integration for [a0lite](https://github.com/agent0ai/a0lite).

Reports a0lite's state (`working` / `idle` / `blocked`) and session resume
command to Herdr via the pane reporting protocol, so Herdr can show accurate
status and restore a0lite sessions after a restart. No-op outside Herdr.

## Usage

```python
from a0lite_herdr import Reporter

reporter = Reporter()          # no-op if not inside Herdr
reporter.state("working")
reporter.session("abc123", ["a0lite", "--resume", "abc123"])
reporter.state("idle")
reporter.release()             # on exit