"""Herdr pane reporting protocol implementation for a0lite."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping

SOURCE = "custom:a0lite-herdr"
AGENT = "a0lite"
RUN_TIMEOUT = 2.0
FLUSH_TIMEOUT = 2.5
MAX_RESUME_ARGS = 64
MAX_RESUME_BYTES = 8192
LAUNCHERS = frozenset({"a0lite", "a0"})


def valid_session_id(session_id: object) -> bool:
    """Whether session_id is a non-empty ASCII alphanumeric chat id."""
    return isinstance(session_id, str) and session_id.isascii() and session_id.isalnum()


def valid_launcher(launcher: object) -> bool:
    """Whether launcher is a plain a0lite/a0 command name allowed for resume."""
    return isinstance(launcher, str) and launcher in LAUNCHERS


def _control_character(char: str) -> bool:
    return ord(char) < 0x20 or 0x7F <= ord(char) <= 0x9F


def _safe_resume_argv(argv: list[str]) -> bool:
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


def _read_process_startup_env() -> Mapping[str, str]:
    """Recover the environment the process started with, falling back to the live one."""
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


class _Command:
    __slots__ = ("kind", "argv")

    def __init__(self, kind: str, argv: list[str]) -> None:
        self.kind = kind
        self.argv = argv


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
            initial_environment = _read_process_startup_env()
        self._enabled = (
            "A0LITE_SESSION" not in initial_environment
            and environment.get("HERDR_ENV") == "1"
            and bool(environment.get("HERDR_PANE_ID"))
            and bool(environment.get("HERDR_BIN_PATH"))
        )
        self._pane = environment.get("HERDR_PANE_ID", "")
        self._bin = environment.get("HERDR_BIN_PATH", "")
        self._runner = _subprocess_runner if runner is None else runner
        self._clock = time.time_ns if clock is None else clock
        self._seq = 0
        self._queue: list[_Command] = []
        self._busy = False
        self._thread: threading.Thread | None = None
        self._condition = threading.Condition()

    def _next_seq_locked(self) -> int:
        self._seq = max(self._seq + 1, int(self._clock()))
        return self._seq

    def _enqueue(self, kind: str, build: Callable[[int], list[str]]) -> None:
        if not self._enabled:
            return
        with self._condition:
            if kind == "state":
                self._queue = [command for command in self._queue if command.kind != "state"]
            seq = self._next_seq_locked()
            self._queue.append(_Command(kind, [self._bin, *build(seq)]))
            if self._thread is None:
                self._thread = threading.Thread(
                    target=self._worker,
                    name="herdr-reporter",
                    daemon=True,
                )
                self._thread.start()
            self._condition.notify()

    def _worker(self) -> None:
        while True:
            with self._condition:
                while not self._queue:
                    self._condition.wait()
                command = self._queue.pop(0)
                self._busy = True
            try:
                self._runner(command.argv, RUN_TIMEOUT)
            except Exception:
                pass  # never break the agent
            finally:
                with self._condition:
                    self._busy = False
                    self._condition.notify_all()

    def state(self, state: str, message: str | None = None) -> None:
        """Report agent state: 'working', 'idle', or 'blocked'."""

        def build(seq: int) -> list[str]:
            args = [
                "pane",
                "report-agent",
                self._pane,
                "--source",
                SOURCE,
                "--agent",
                AGENT,
                "--state",
                state,
                "--seq",
                str(seq),
            ]
            if message:
                args += ["--message", message]
            return args

        self._enqueue("state", build)

    def session(self, session_id: str, launcher: str | None = None) -> None:
        """Report the saved chat, with a resume command when the launcher is safe."""
        if not valid_session_id(session_id):
            return

        def build(seq: int) -> list[str]:
            args = [
                "pane",
                "report-agent-session",
                self._pane,
                "--source",
                SOURCE,
                "--agent",
                AGENT,
                "--seq",
                str(seq),
                "--agent-session-id",
                session_id,
            ]
            argv = resume_argv(launcher, session_id)
            if argv is not None:
                args += ["--", *argv]
            return args

        self._enqueue("session", build)

    def release(self) -> None:
        """Release pane ownership on exit."""

        def build(seq: int) -> list[str]:
            return [
                "pane",
                "release-agent",
                self._pane,
                "--source",
                SOURCE,
                "--agent",
                AGENT,
                "--seq",
                str(seq),
            ]

        self._enqueue("release", build)

    def flush(self, timeout: float = FLUSH_TIMEOUT) -> bool:
        """Wait, bounded by timeout, for queued reports to be delivered."""
        if not self._enabled:
            return True
        deadline = time.monotonic() + max(0.0, timeout)
        with self._condition:
            while self._queue or self._busy:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._condition.wait(remaining)
            return True

    def close(self, timeout: float = FLUSH_TIMEOUT) -> None:
        """Flush queued reports within a bounded window, then release the pane."""
        if not self._enabled:
            return
        self.flush(timeout)
        self.release()
        self.flush(max(0.0, min(timeout, RUN_TIMEOUT)))
