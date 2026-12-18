"""Herdr pane reporting protocol implementation for a0lite."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

SOURCE = "custom:a0lite-herdr"
AGENT = "a0lite"
RUN_TIMEOUT = 2.0
FLUSH_TIMEOUT = 2.5
MAX_RESUME_ARGS = 64
MAX_RESUME_BYTES = 8192
LAUNCHERS = frozenset({"a0lite", "a0"})
VALID_STATES = frozenset({"working", "idle", "blocked"})
State = Literal["working", "idle", "blocked"]

# Process-replacement markers carried through A0 Lite's config.started environment.
CLAIMED_ENV = "A0LITE_HERDR_CLAIMED"
NESTED_ENV = "A0LITE_HERDR_NESTED"


def valid_session_id(session_id: object) -> bool:
    """Whether session_id is a non-empty ASCII alphanumeric chat id."""
    return isinstance(session_id, str) and session_id.isascii() and session_id.isalnum()


def valid_launcher(launcher: object) -> bool:
    """Whether launcher is a plain a0lite/a0 command name allowed for resume."""
    return isinstance(launcher, str) and launcher in LAUNCHERS


def _control_character(char: str) -> bool:
    return ord(char) < 0x20 or 0x7F <= ord(char) <= 0x9F


def _safe_resume_argv(argv: list[str]) -> bool:
    # Full Herdr resume-argv contract. The launcher and session-id validators already
    # constrain the current values; keeping this check guards future callers.
    if not argv or len(argv) > MAX_RESUME_ARGS:
        return False
    if any("'" in arg or any(_control_character(char) for char in arg) for arg in argv):
        return False
    if sum(len(arg.encode("utf-8")) for arg in argv) > MAX_RESUME_BYTES:
        return False
    first = argv[0]
    if not first or first.startswith("-"):
        return False
    return not any(char.isspace() or char in "/\\" for char in first)


def resume_argv(launcher: str | None, session_id: str) -> list[str] | None:
    """Return validated resume argv [launcher, 'resume', session_id], or None when unsafe."""
    if not valid_launcher(launcher) or not valid_session_id(session_id):
        return None
    argv = [launcher, "resume", session_id]
    return argv if _safe_resume_argv(argv) else None


def _startup_or_live_environment() -> Mapping[str, str]:
    """The process's startup environment on Linux, otherwise the current live environment."""
    if sys.platform.startswith("linux"):
        try:
            with open("/proc/self/environ", "rb") as file:
                data = file.read()
        except OSError:
            pass
        else:
            environment: dict[str, str] = {}
            for entry in data.split(b"\0"):
                key, separator, value = entry.partition(b"=")
                if separator:
                    environment[os.fsdecode(key)] = os.fsdecode(value)
            return environment
    return os.environ


def _subprocess_runner(argv: list[str], timeout: float) -> None:
    subprocess.run(
        argv,
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=timeout,
    )


@dataclass
class _PendingReport:
    build: Callable[[int], list[str]]
    coalesce: bool = False


class Reporter:
    """Reports a0lite state/session to Herdr. No-op outside Herdr."""

    def __init__(
        self,
        env: Mapping[str, str] | None = None,
        runner: Callable[[list[str], float], object] | None = None,
        clock: Callable[[], int] | None = None,
        startup_env: Mapping[str, str] | None = None,
    ) -> None:
        environment = os.environ if env is None else env
        if startup_env is not None:
            initial_environment = startup_env
        elif env is not None:
            initial_environment = env
        else:
            initial_environment = _startup_or_live_environment()
        self.nested = "A0LITE_SESSION" in initial_environment or NESTED_ENV in initial_environment
        self.carried_claim = bool(initial_environment.get(CLAIMED_ENV))
        self.enabled = (
            not self.nested
            and environment.get("HERDR_ENV") == "1"
            and bool(environment.get("HERDR_PANE_ID"))
            and bool(environment.get("HERDR_BIN_PATH"))
        )
        self._pane = environment.get("HERDR_PANE_ID", "")
        self._bin = environment.get("HERDR_BIN_PATH", "")
        self._runner = _subprocess_runner if runner is None else runner
        self._clock = time.time_ns if clock is None else clock
        self._seq = 0
        self._queue: list[_PendingReport] = []
        self._busy = False
        self._thread: threading.Thread | None = None
        self._condition = threading.Condition()

    def _next_seq_locked(self) -> int:
        self._seq = max(self._seq + 1, int(self._clock()))
        return self._seq

    def _command(self, operation: str, seq: int, *args: str) -> list[str]:
        return [
            "pane",
            operation,
            self._pane,
            "--source",
            SOURCE,
            "--agent",
            AGENT,
            "--seq",
            str(seq),
            *args,
        ]

    def _enqueue(self, build: Callable[[int], list[str]], *, coalesce: bool = False) -> bool:
        if not self.enabled:
            return False
        report = _PendingReport(build, coalesce)
        with self._condition:
            if coalesce:
                for index, pending in enumerate(self._queue):
                    if pending.coalesce:
                        self._queue[index] = report
                        break
                else:
                    self._queue.append(report)
            else:
                self._queue.append(report)
            if self._thread is None:
                self._thread = threading.Thread(
                    target=self._worker,
                    name="herdr-reporter",
                    daemon=True,
                )
                self._thread.start()
            self._condition.notify()
        return True

    def _worker(self) -> None:
        while True:
            with self._condition:
                while not self._queue:
                    self._condition.wait()
                report = self._queue.pop(0)
                seq = self._next_seq_locked()
                self._busy = True
            try:
                argv = [self._bin, *report.build(seq)]
                self._runner(argv, RUN_TIMEOUT)
            except Exception:
                pass  # never break the agent
            finally:
                with self._condition:
                    self._busy = False
                    self._condition.notify_all()

    def state(self, state: State, message: str | None = None) -> bool:
        """Report agent state: 'working', 'idle', or 'blocked'."""
        if state not in VALID_STATES:
            return False

        def build(seq: int) -> list[str]:
            args = ["--state", state]
            if message:
                args += ["--message", message]
            return self._command("report-agent", seq, *args)

        return self._enqueue(build, coalesce=True)

    def session(self, session_id: str, launcher: str | None = None) -> bool:
        """Report the saved chat, with a resume command when the launcher is safe."""
        if not valid_session_id(session_id):
            return False
        argv = resume_argv(launcher, session_id)

        def build(seq: int) -> list[str]:
            args = ["--agent-session-id", session_id]
            if argv is not None:
                args += ["--", *argv]
            return self._command("report-agent-session", seq, *args)

        return self._enqueue(build)

    def release(self) -> bool:
        """Release pane ownership on exit."""

        def build(seq: int) -> list[str]:
            return self._command("release-agent", seq)

        return self._enqueue(build)

    def _wait_for_idle(self, deadline: float) -> bool:
        with self._condition:
            while self._queue or self._busy:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._condition.wait(remaining)
            return True

    def flush(self, timeout: float = FLUSH_TIMEOUT) -> bool:
        """Wait, bounded by timeout, for queued reports to be delivered."""
        if not self.enabled:
            return True
        return self._wait_for_idle(time.monotonic() + max(0.0, timeout))

    def close(self, timeout: float = FLUSH_TIMEOUT) -> None:
        """Flush queued reports and release within one bounded window."""
        if not self.enabled:
            return
        deadline = time.monotonic() + max(0.0, timeout)
        self._wait_for_idle(deadline)
        self.release()
        self._wait_for_idle(deadline)
