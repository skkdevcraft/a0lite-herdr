import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from reporter import AGENT, CLAIMED_ENV, NESTED_ENV, SOURCE, Reporter, resume_argv
from support import RecordingRunner, herdr_env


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
        reporter.session("chat1", "a0lite")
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
                "--seq",
                "1000000000",
                "--state",
                "working",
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
                "--seq",
                "1000000001",
                "--state",
                "idle",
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
                "--seq",
                "1000000002",
                "--state",
                "blocked",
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
                "--seq",
                "1000000003",
                "--state",
                "blocked",
            ],
            2.0,
        ),
    ]


def test_session_report_uses_report_agent_session_without_state():
    runner = RecordingRunner()
    reporter = Reporter(env=herdr_env(), runner=runner, clock=lambda: 3_000_000_000)

    reporter.session("chat1", "a0lite")
    assert reporter.flush(2) is True

    assert runner.calls == [
        (
            [
                "/usr/bin/herdr",
                "pane",
                "report-agent-session",
                "w1:p1",
                "--source",
                SOURCE,
                "--agent",
                AGENT,
                "--seq",
                "3000000000",
                "--agent-session-id",
                "chat1",
                "--",
                "a0lite",
                "resume",
                "chat1",
            ],
            2.0,
        )
    ]


def test_session_updates_do_not_emit_idle_state_reports():
    runner = RecordingRunner()
    reporter = Reporter(env=herdr_env(), runner=runner, clock=lambda: 3_000_000_000)

    reporter.state("working")
    assert reporter.flush(2) is True
    reporter.session("chat1", "a0lite")
    assert reporter.flush(2) is True

    assert [call[0][1:3] for call in runner.calls] == [
        ["pane", "report-agent"],
        ["pane", "report-agent-session"],
    ]
    assert all("--state" not in call[0] for call in runner.calls[1:])


def test_session_accepts_only_plain_a0lite_or_a0_launchers():
    for launcher in ("a0lite", "a0"):
        runner = RecordingRunner()
        reporter = Reporter(env=herdr_env(), runner=runner, clock=lambda: 2_000_000_000)
        reporter.session("chat1", launcher)
        assert reporter.flush(2) is True
        assert runner.calls[0][0][-4:] == ["--", launcher, "resume", "chat1"]


def test_unsafe_launchers_omit_resume_argv_but_still_report_session():
    unsafe = [
        None,
        "",
        "/usr/bin/a0lite",
        "python /opt/a0lite/__main__.py",
        "a0lite ",
        " a0lite",
        "a0lite\n",
        "a0lite\t",
        "a0lite'",
        "a0li/te",
        "a0\\lite",
        "other",
    ]
    for launcher in unsafe:
        runner = RecordingRunner()
        reporter = Reporter(env=herdr_env(), runner=runner, clock=lambda: 2_000_000_000)
        reporter.session("chat1", launcher)
        assert reporter.flush(2) is True
        assert runner.calls == [
            (
                [
                    "/usr/bin/herdr",
                    "pane",
                    "report-agent-session",
                    "w1:p1",
                    "--source",
                    SOURCE,
                    "--agent",
                    AGENT,
                    "--seq",
                    "2000000000",
                    "--agent-session-id",
                    "chat1",
                ],
                2.0,
            )
        ]


def test_invalid_chat_ids_emit_no_session_report():
    for session_id in [
        "",
        "chat-1",
        "chat_1",
        "chat 1",
        "../chat",
        "chat'1",
        "chat\n1",
        "chat\x7f1",
        "caf\u00e9",
    ]:
        runner = RecordingRunner()
        reporter = Reporter(env=herdr_env(), runner=runner, clock=lambda: 2_000_000_000)
        reporter.session(session_id, "a0lite")
        assert reporter.flush(2) is True
        assert runner.calls == []


def test_long_chat_id_omits_resume_argv_but_still_reports_valid_session_id():
    accepted_id = "a" * (8192 - len("a0lite") - len("resume"))
    rejected_id = accepted_id + "a"
    for session_id, has_resume in ((accepted_id, True), (rejected_id, False)):
        runner = RecordingRunner()
        reporter = Reporter(env=herdr_env(), runner=runner, clock=lambda: 2_000_000_000)
        reporter.session(session_id, "a0lite")
        assert reporter.flush(2) is True
        argv = runner.calls[0][0]
        assert argv[1:3] == ["pane", "report-agent-session"]
        assert argv[argv.index("--agent-session-id") + 1] == session_id
        assert ("--" in argv) is has_resume
        if has_resume:
            assert argv[-4:] == ["--", "a0lite", "resume", session_id]


def test_resume_argv_builder_validates_launcher_and_session_id():
    assert resume_argv("a0lite", "chat1") == ["a0lite", "resume", "chat1"]
    assert resume_argv("a0", "chat123") == ["a0", "resume", "chat123"]
    assert resume_argv(None, "chat1") is None
    assert resume_argv("/usr/bin/a0lite", "chat1") is None
    assert resume_argv("python /opt/a0lite/__main__.py", "chat1") is None
    assert resume_argv("a0lite", "bad-id") is None
    assert resume_argv("a0lite", "") is None
    assert resume_argv("a0lite", "a" * 8180) == ["a0lite", "resume", "a" * 8180]
    assert resume_argv("a0lite", "a" * 8181) is None


def test_reporter_is_noop_when_a0lite_session_was_in_startup_environment():
    runner = RecordingRunner()
    reporter = Reporter(
        env=herdr_env(),
        startup_env=herdr_env(A0LITE_SESSION="parent-session"),
        runner=runner,
    )
    reporter.state("working")
    reporter.session("chat1", "a0lite")
    reporter.release()
    reporter.close()
    assert runner.calls == []


def test_reporter_is_noop_when_injected_environment_has_a0lite_session():
    for value in ("parent-session", ""):
        runner = RecordingRunner()
        reporter = Reporter(env=herdr_env(A0LITE_SESSION=value), runner=runner)
        reporter.state("working")
        reporter.session("chat1", "a0lite")
        reporter.release()
        reporter.close()
        assert runner.calls == []


def test_reporter_guard_uses_startup_environment_not_later_environment():
    runner = RecordingRunner()
    reporter = Reporter(
        env=herdr_env(A0LITE_SESSION="set-after-start"),
        startup_env=herdr_env(),
        runner=runner,
        clock=lambda: 6_000_000_000,
    )
    reporter.session("chat1", "a0lite")
    assert reporter.flush(2) is True
    assert len(runner.calls) == 1
    assert runner.calls[0][0][1:3] == ["pane", "report-agent-session"]


def test_linux_recovers_startup_a0lite_session_after_it_is_removed_from_live_environment():
    if not Path("/proc/self/environ").exists():
        return
    root = Path(__file__).resolve().parent.parent
    child_env = {
        **os.environ,
        "HERDR_ENV": "1",
        "HERDR_PANE_ID": "w1:p1",
        "HERDR_BIN_PATH": "/usr/bin/herdr",
        "A0LITE_SESSION": "parent-session",
    }
    script = """
import os
from reporter import Reporter

calls = []
def runner(argv, timeout):
    calls.append(list(argv))

assert os.environ.pop("A0LITE_SESSION", None) == "parent-session"
reporter = Reporter(runner=runner)
reporter.state("working")
reporter.session("chat1", "a0lite")
reporter.release()
reporter.close()
assert calls == [], calls
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=root,
        env=child_env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr


def test_linux_reporter_stays_enabled_when_startup_environment_lacked_a0lite_session():
    if not Path("/proc/self/environ").exists():
        return
    root = Path(__file__).resolve().parent.parent
    child_env = {key: value for key, value in os.environ.items() if key != "A0LITE_SESSION"}
    child_env.update(
        HERDR_ENV="1",
        HERDR_PANE_ID="w1:p1",
        HERDR_BIN_PATH="/usr/bin/herdr",
    )
    script = """
import os
from reporter import Reporter

calls = []
def runner(argv, timeout):
    calls.append(list(argv))

os.environ["A0LITE_SESSION"] = "set-by-running-session"
reporter = Reporter(runner=runner)
reporter.state("working")
reporter.session("chat1", "a0lite")
assert reporter.flush(2) is True
assert len(calls) == 2, calls
assert calls[0][1:3] == ["pane", "report-agent"]
assert calls[1][1:3] == ["pane", "report-agent-session"]
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=root,
        env=child_env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr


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
    reporter.session("chat1", "a0lite")
    assert entered.wait(1)
    reporter.state("working")
    reporter.session("chat2", "a0lite")
    reporter.state("blocked", "Waiting")
    unblock.set()
    assert reporter.flush(2) is True
    reporter.release()
    assert reporter.flush(2) is True

    assert [report_kind(argv) for argv in calls] == [
        "session:chat1",
        "state:blocked",
        "session:chat2",
        "release",
    ]
    assert_sequences_strictly_increase(calls)


def assert_sequences_strictly_increase(calls):
    seqs = [int(argv[argv.index("--seq") + 1]) for argv in calls]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs), seqs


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
    reporter.session("chat1", "a0lite")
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
    reporter.session("chat1", "a0lite")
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
    timeout = 0.5
    start = time.monotonic()
    reporter.close(timeout=timeout)
    elapsed = time.monotonic() - start
    assert elapsed < timeout * 1.7, elapsed
    assert [report_kind(argv) for argv in calls] == ["state:working"]
    unblock.set()
    assert reporter.flush(2) is True
    assert [report_kind(argv) for argv in calls] == ["state:working", "release"]


def test_pending_state_coalesces_in_place_before_session_reports():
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

    reporter = Reporter(env=herdr_env(), runner=runner, clock=lambda: 7_000_000_000)
    reporter.state("working")
    assert entered.wait(1)
    reporter.state("idle")
    reporter.session("chat1", "a0lite")
    reporter.state("blocked", "Waiting")
    unblock.set()
    assert reporter.flush(2) is True

    assert [report_kind(argv) for argv in calls] == [
        "state:working",
        "state:blocked",
        "session:chat1",
    ]
    assert_sequences_strictly_increase(calls)


def test_invalid_state_is_not_reported():
    runner = RecordingRunner()
    reporter = Reporter(env=herdr_env(), runner=runner)
    assert reporter.state("unknown") is False
    assert reporter.session("chat1", "a0lite") is True
    assert reporter.flush(2) is True
    assert [report_kind(argv) for argv, _ in runner.calls] == ["session:chat1"]


def test_startup_nested_marker_disables_reporter_after_process_replacement():
    runner = RecordingRunner()
    reporter = Reporter(
        env=herdr_env(),
        startup_env=herdr_env(**{NESTED_ENV: "1"}),
        runner=runner,
    )
    assert reporter.enabled is False
    assert reporter.nested is True
    assert reporter.state("working") is False
    assert reporter.release() is False
    assert runner.calls == []


def test_carried_claim_marker_is_reported_for_restart_continuation():
    runner = RecordingRunner()
    reporter = Reporter(
        env=herdr_env(),
        startup_env=herdr_env(**{CLAIMED_ENV: "1"}),
        runner=runner,
    )
    assert reporter.enabled is True
    assert reporter.carried_claim is True
    assert reporter.nested is False
