import threading
import time

from reporter import AGENT, SOURCE, Reporter


def herdr_env(**overrides):
    environment = {
        "HERDR_ENV": "1",
        "HERDR_PANE_ID": "w1:p1",
        "HERDR_BIN_PATH": "/usr/bin/herdr",
    }
    environment.update(overrides)
    return environment


class RecordingRunner:
    def __init__(self):
        self.calls = []
        self.lock = threading.Lock()

    def __call__(self, argv, timeout):
        with self.lock:
            self.calls.append((list(argv), timeout))


def test_reporter_is_silent_without_complete_herdr_environment():
    environments = [
        {},
        herdr_env(HERDR_ENV="0"),
        herdr_env(HERDR_ENV=""),
        herdr_env(HERDR_PANE_ID=""),
        herdr_env(HERDR_BIN_PATH=""),
    ]
    for environment in environments:
        runner = RecordingRunner()
        reporter = Reporter(env=environment, runner=runner)
        reporter.state("working")
        reporter.session("chat1", ["a0lite", "resume", "chat1"])
        reporter.release()
        reporter.close()
        assert runner.calls == []


def test_state_reports_exact_herdr_command_and_omits_empty_message():
    runner = RecordingRunner()
    reporter = Reporter(env=herdr_env(), runner=runner, clock=lambda: 1_000_000_000)

    reporter.state("working")
    assert reporter.flush(2) is True
    reporter.state("idle", None)
    assert reporter.flush(2) is True
    reporter.state("blocked", "Trust these folders?")
    assert reporter.flush(2) is True
    reporter.state("blocked", "")
    assert reporter.flush(2) is True

    assert runner.calls == [
        (
            [
                "/usr/bin/herdr",
                "pane",
                "report-agent",
                "w1:p1",
                "--source",
                SOURCE,
                "--agent",
                AGENT,
                "--state",
                "working",
                "--seq",
                "1000000000",
            ],
            2.0,
        ),
        (
            [
                "/usr/bin/herdr",
                "pane",
                "report-agent",
                "w1:p1",
                "--source",
                SOURCE,
                "--agent",
                AGENT,
                "--state",
                "idle",
                "--seq",
                "1000000001",
            ],
            2.0,
        ),
        (
            [
                "/usr/bin/herdr",
                "pane",
                "report-agent",
                "w1:p1",
                "--source",
                SOURCE,
                "--agent",
                AGENT,
                "--state",
                "blocked",
                "--seq",
                "1000000002",
                "--message",
                "Trust these folders?",
            ],
            2.0,
        ),
        (
            [
                "/usr/bin/herdr",
                "pane",
                "report-agent",
                "w1:p1",
                "--source",
                SOURCE,
                "--agent",
                AGENT,
                "--state",
                "blocked",
                "--seq",
                "1000000003",
            ],
            2.0,
        ),
    ]


def test_release_reports_exact_herdr_command_with_agent_and_seq():
    runner = RecordingRunner()
    reporter = Reporter(env=herdr_env(), runner=runner, clock=lambda: 4_200_000_000)

    reporter.release()
    assert reporter.flush(2) is True

    assert runner.calls == [
        (
            [
                "/usr/bin/herdr",
                "pane",
                "release-agent",
                "w1:p1",
                "--source",
                SOURCE,
                "--agent",
                AGENT,
                "--seq",
                "4200000000",
            ],
            2.0,
        )
    ]


def test_reporting_runs_on_one_background_daemon_worker_thread():
    caller = threading.get_ident()
    seen = []
    lock = threading.Lock()

    def runner(argv, timeout):
        current = threading.current_thread()
        with lock:
            seen.append((current.ident, current.daemon))

    reporter = Reporter(env=herdr_env(), runner=runner)
    reporter.state("working")
    reporter.state("idle")
    assert reporter.flush(2) is True

    assert len(seen) >= 1
    assert all(ident != caller and daemon is True for ident, daemon in seen)
    assert len({ident for ident, _ in seen}) == 1


def test_rapid_state_changes_coalesce_to_newest_pending_state():
    entered = threading.Event()
    unblock = threading.Event()
    calls = []
    lock = threading.Lock()
    first = True

    def runner(argv, timeout):
        nonlocal first
        with lock:
            calls.append(list(argv))
            is_first = first
            first = False
        if is_first:
            entered.set()
            assert unblock.wait(2)

    reporter = Reporter(env=herdr_env(), runner=runner, clock=lambda: 9_000_000_000)
    reporter.state("working")
    assert entered.wait(1)
    reporter.state("idle")
    reporter.state("blocked", "Waiting for trust")
    unblock.set()
    assert reporter.flush(2) is True

    states = []
    for argv in calls:
        state = argv[argv.index("--state") + 1]
        message = argv[argv.index("--message") + 1] if "--message" in argv else None
        states.append((state, message))
    assert states == [("working", None), ("blocked", "Waiting for trust")]


def report_kind(argv):
    if "release-agent" in argv:
        return "release"
    if "--agent-session-id" in argv:
        return "session:" + argv[argv.index("--agent-session-id") + 1]
    return "state:" + argv[argv.index("--state") + 1]


def test_coalescing_preserves_order_of_session_and_release_reports():
    entered = threading.Event()
    unblock = threading.Event()
    calls = []
    lock = threading.Lock()
    first = True

    def runner(argv, timeout):
        nonlocal first
        with lock:
            calls.append(list(argv))
            is_first = first
            first = False
        if is_first:
            entered.set()
            assert unblock.wait(2)

    reporter = Reporter(env=herdr_env(), runner=runner)
    reporter.session("chat1", ["a0lite", "resume", "chat1"])
    assert entered.wait(1)
    reporter.state("working")
    reporter.session("chat2", ["a0lite", "resume", "chat2"])
    reporter.state("blocked", "Waiting")
    unblock.set()
    assert reporter.flush(2) is True
    reporter.release()
    assert reporter.flush(2) is True

    assert [report_kind(argv) for argv in calls] == [
        "session:chat1",
        "session:chat2",
        "state:blocked",
        "release",
    ]


def test_sequence_is_shared_and_strictly_increases_at_the_same_timestamp():
    ticks = iter(
        [
            5_000_000_001,
            5_000_000_001,
            5_000_000_001,
            5_000_000_000,
        ]
    )
    runner = RecordingRunner()
    reporter = Reporter(
        env=herdr_env(),
        runner=runner,
        clock=lambda: next(ticks),
    )

    reporter.state("working")
    assert reporter.flush(2) is True
    reporter.session("chat1", ["a0lite", "resume", "chat1"])
    assert reporter.flush(2) is True
    reporter.state("idle")
    assert reporter.flush(2) is True
    reporter.release()
    assert reporter.flush(2) is True

    seqs = [int(argv[argv.index("--seq") + 1]) for argv, _ in runner.calls]
    assert seqs == [5_000_000_001, 5_000_000_002, 5_000_000_003, 5_000_000_004]


def test_reporting_failures_are_swallowed_and_later_reports_still_run():
    attempts = []
    lock = threading.Lock()

    def runner(argv, timeout):
        with lock:
            attempts.append(list(argv))
        if len(attempts) < 3:
            raise RuntimeError("herdr failed")

    reporter = Reporter(env=herdr_env(), runner=runner)
    reporter.state("working")
    assert reporter.flush(2) is True
    reporter.state("idle")
    assert reporter.flush(2) is True
    reporter.release()
    assert reporter.flush(2) is True

    assert len(attempts) == 3
    assert report_kind(attempts[-1]) == "release"


def test_missing_herdr_binary_is_ignored():
    reporter = Reporter(env=herdr_env(HERDR_BIN_PATH="/nonexistent/herdr"))
    reporter.state("working")
    assert reporter.flush(2) is True
    reporter.release()
    assert reporter.flush(2) is True


def test_close_flushes_queued_reports_before_releasing_pane():
    calls = []

    def runner(argv, timeout):
        calls.append(list(argv))

    reporter = Reporter(env=herdr_env(), runner=runner)
    reporter.state("working")
    reporter.session("chat1", ["a0lite", "resume", "chat1"])
    reporter.close()

    assert [report_kind(argv) for argv in calls] == [
        "state:working",
        "session:chat1",
        "release",
    ]


def test_report_calls_do_not_wait_for_a_busy_worker():
    entered = threading.Event()
    unblock = threading.Event()

    def runner(argv, timeout):
        entered.set()
        unblock.wait(2)

    reporter = Reporter(env=herdr_env(), runner=runner)
    start = time.monotonic()
    reporter.state("working")
    reporter.state("idle")
    reporter.release()
    elapsed = time.monotonic() - start
    assert elapsed < 1
    assert entered.wait(1)
    unblock.set()
    assert reporter.flush(2) is True


def test_close_is_bounded_when_the_worker_is_stuck():
    entered = threading.Event()
    unblock = threading.Event()
    calls = []
    lock = threading.Lock()

    def runner(argv, timeout):
        with lock:
            calls.append(list(argv))
            is_first = len(calls) == 1
        if is_first:
            entered.set()
            assert unblock.wait(5)

    reporter = Reporter(env=herdr_env(), runner=runner)
    reporter.state("working")
    assert entered.wait(1)
    start = time.monotonic()
    reporter.close(timeout=0.2)
    elapsed = time.monotonic() - start
    assert elapsed < 2
    assert [report_kind(argv) for argv in calls] == ["state:working"]
    unblock.set()
    assert reporter.flush(2) is True
    assert [report_kind(argv) for argv in calls] == ["state:working", "release"]
