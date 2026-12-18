"""Herdr pane reporting protocol implementation for a0lite."""

from __future__ import annotations

import os
import subprocess
import time

SOURCE = "custom:a0lite-herdr"
AGENT = "a0lite"


class Reporter:
    """Reports a0lite state/session to Herdr. No-op outside Herdr."""

    def __init__(self) -> None:
        self._enabled = (
            os.environ.get("HERDR_ENV") == "1"
            and bool(os.environ.get("HERDR_PANE_ID"))
            and bool(os.environ.get("HERDR_BIN_PATH"))
        )
        self._pane = os.environ.get("HERDR_PANE_ID", "")
        self._bin = os.environ.get("HERDR_BIN_PATH", "")
        self._seq = 0

    def _next_seq(self) -> int:
        # Monotonic, timestamp-based; Herdr ignores out-of-order reports.
        self._seq = max(self._seq + 1, int(time.time() * 1000))
        return self._seq

    def _run(self, *args: str) -> None:
        if not self._enabled:
            return
        try:
            subprocess.run(
                [self._bin, *args],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
        except (OSError, subprocess.SubprocessError):
            pass  # never break the agent

    def state(self, state: str, message: str | None = None) -> None:
        """Report agent state: 'working', 'idle', or 'blocked'."""
        args = [
            "pane", "report-agent", self._pane,
            "--source", SOURCE,
            "--agent", AGENT,
            "--state", state,
            "--seq", str(self._next_seq()),
        ]
        if message:
            args += ["--message", message]
        self._run(*args)

    def session(self, session_id: str, resume_argv: list[str]) -> None:
        """Report the command to resume the current a0lite session."""
        self._run(
            "pane", "report-agent", self._pane,
            "--source", SOURCE,
            "--agent", AGENT,
            "--state", "idle",
            "--seq", str(self._next_seq()),
            "--agent-session-id", session_id,
            "--", *resume_argv,
        )

    def release(self) -> None:
        """Release pane ownership on exit."""
        self._run("pane", "release-agent", self._pane, "--source", SOURCE)