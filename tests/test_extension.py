import asyncio

from support import Box, herdr_env


def run(coro):
    return asyncio.run(coro)


def state_calls(calls):
    result = []
    for argv, _ in calls:
        if argv[1:3] == ["pane", "report-agent"]:
            state = argv[argv.index("--state") + 1]
            message = argv[argv.index("--message") + 1] if "--message" in argv else None
            result.append((state, message))
    return result


def session_calls(calls):
    return [argv for argv, _ in calls if argv[1:3] == ["pane", "report-agent-session"]]


def release_calls(calls):
    return [argv for argv, _ in calls if argv[1:3] == ["pane", "release-agent"]]


def test_bare_interactive_session_reports_idle_and_saved_chat_resume(a0lite_factory):
    a0 = a0lite_factory(command="a0")
    a0.chat.meta["id"] = "chat123"
    a0.chat.saved = True

    async def scenario():
        await a0.launch([])
        await a0.start()

    run(scenario())
    a0.wait_calls(2)
    a0.shutdown(False)
    calls = a0.calls

    assert state_calls(calls) == [("idle", None)]
    sessions = session_calls(calls)
    assert len(sessions) == 1
    argv = sessions[0]
    assert argv[argv.index("--agent-session-id") + 1] == "chat123"
    assert argv[-4:] == ["--", "a0", "resume", "chat123"]
    assert len(release_calls(calls)) == 1
    seqs = [int(argv[argv.index("--seq") + 1]) for argv, _ in calls]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)


def test_unsafe_launcher_reports_session_without_resume_argv(a0lite_factory):
    a0 = a0lite_factory(command="/usr/bin/python /opt/a0lite/__main__.py")
    a0.chat.meta["id"] = "chat123"
    a0.chat.saved = True

    async def scenario():
        await a0.launch([])
        await a0.start()

    run(scenario())
    a0.wait_calls(2)
    a0.shutdown(False)
    sessions = session_calls(a0.calls)
    assert len(sessions) == 1
    assert sessions[0][sessions[0].index("--agent-session-id") + 1] == "chat123"
    assert "--" not in sessions[0]


def test_unsaved_session_reports_idle_without_session_report(a0lite_factory):
    a0 = a0lite_factory()

    async def scenario():
        await a0.launch([])
        await a0.start()

    run(scenario())
    a0.wait_calls(1)
    a0.shutdown(False)
    assert state_calls(a0.calls) == [("idle", None)]
    assert session_calls(a0.calls) == []


def test_reload_and_resume_argv_are_interactive_sessions(a0lite_factory):
    a0 = a0lite_factory()
    a0.chat.meta["id"] = "chat123"
    a0.chat.saved = True

    async def scenario():
        await a0.launch(["resume", "chat123"])
        await a0.start()

    run(scenario())
    a0.wait_calls(2)
    a0.shutdown(False)
    assert state_calls(a0.calls) == [("idle", None)]
    assert len(session_calls(a0.calls)) == 1


def test_one_shot_piped_headless_nested_and_non_herdr_launches_are_silent(a0lite_factory):
    cases = [
        {"env": herdr_env(HERDR_ENV="0")},
        {"env": herdr_env(HERDR_PANE_ID="")},
        {"env": herdr_env(HERDR_BIN_PATH="")},
        {"startup_env": herdr_env(A0LITE_SESSION="parent")},
        {"env": herdr_env(A0LITE_SESSION="parent")},
        {"terminal": False},
    ]
    for options in cases:
        a0 = a0lite_factory(**options)

        async def scenario():
            await a0.launch([])
            await a0.start()
            await a0.work()
            async with a0.dialog("Resume a chat"):
                pass
            a0.chat.meta["id"] = "chat123"
            a0.save_chat("chat123")

        run(scenario())
        a0.shutdown(False)
        a0.shutdown(True)
        assert a0.calls == [], (options, a0.calls)

    for argv in (["info"], ["message", "hello"], ["acp", "worker"], ["pipe"]):
        a0 = a0lite_factory(terminal=True)

        async def scenario():
            await a0.launch(argv)
            async with a0.dialog("Delete files?"):
                pass
            await a0.start()
            await a0.work()
            a0.save_chat("chat123")

        run(scenario())
        a0.shutdown(False)
        a0.shutdown(True)
        assert a0.calls == [], (argv, a0.calls)


def test_pre_session_trust_dialog_blocks_normalizes_message_and_releases_failed_launch(a0lite_factory):
    label = "\n   \n  Trust   these\tfolders?  \nsecond line"
    a0 = a0lite_factory()

    async def scenario():
        await a0.launch([])
        async with a0.dialog(label):
            a0.wait_calls(1)
            assert state_calls(a0.calls) == [("blocked", "Trust these folders?")]
        a0.wait_calls(2)

    run(scenario())
    # Closing the dialog before the session starts restores idle.
    assert state_calls(a0.calls)[-1] == ("idle", None)
    a0.shutdown(False)
    calls = a0.calls
    assert len(release_calls(calls)) == 1
    assert release_calls(calls)[0][1:3] == ["pane", "release-agent"]
    assert calls[-1][0][1:3] == ["pane", "release-agent"]


def test_trust_dialog_message_truncates_and_omits_empty(a0lite_factory):
    a0 = a0lite_factory()
    long_label = "x" * 200
    empty_label = "\n \t\n"

    async def scenario():
        await a0.launch([])
        async with a0.dialog(long_label):
            a0.wait_calls(1)
        a0.wait_calls(2)
        async with a0.dialog(empty_label):
            a0.wait_calls(3)
        a0.wait_calls(4)

    run(scenario())
    states = state_calls(a0.calls)
    assert states[0] == ("blocked", "x" * 120 + "…")
    assert states[2] == ("blocked", None)
    argv = a0.calls[2][0]
    assert "--message" not in argv


def test_trust_dialog_can_exit_while_open_and_release_after_flushing(a0lite_factory):
    a0 = a0lite_factory()

    async def scenario():
        await a0.launch([])
        started = asyncio.Event()
        release = asyncio.Event()

        async def original(box_arg):
            started.set()
            await release.wait()
            return None

        box = Box("Trust these folders?")
        task = asyncio.create_task(
            a0.runtime.call_async("extensions.input.run", box, original=original)
        )
        await started.wait()
        a0.wait_calls(1)
        a0.shutdown(False)
        release.set()
        await task

    run(scenario())
    calls = a0.calls
    assert state_calls(calls) == [("blocked", "Trust these folders?")]
    assert len(release_calls(calls)) == 1
    assert calls[-1][0][1:3] == ["pane", "release-agent"]


def test_trust_restart_preserves_ownership_without_release(a0lite_factory):
    a0 = a0lite_factory()

    async def scenario():
        await a0.launch([])
        async with a0.dialog("Trust these folders?"):
            a0.wait_calls(1)
        a0.wait_calls(2)
        a0.shutdown(True)

    run(scenario())
    calls = a0.calls
    assert state_calls(calls) == [("blocked", "Trust these folders?"), ("idle", None)]
    assert release_calls(calls) == []


def test_state_precedence_work_depth_and_dialog_close(a0lite_factory):
    a0 = a0lite_factory()

    async def scenario():
        await a0.launch([])
        await a0.start()
        a0.wait_calls(1)
        assert state_calls(a0.calls) == [("idle", None)]

        # nested work stays working without emitting another state
        async with a0.work_running():
            a0.wait_calls(2)
            assert state_calls(a0.calls)[-1] == ("working", None)
            await a0.work()
            await a0.work()
            assert len(state_calls(a0.calls)) == 2
        a0.wait_calls(3)
        assert state_calls(a0.calls)[-1] == ("idle", None)

        # blocked wins over working, and closing restores working while work remains
        async with a0.work_running():
            a0.wait_calls(4)
            assert state_calls(a0.calls)[-1] == ("working", None)
            async with a0.dialog("Waiting for an answer\nmore"):
                a0.wait_calls(5)
                assert state_calls(a0.calls)[-1] == ("blocked", "Waiting for an answer")
            a0.wait_calls(6)
            assert state_calls(a0.calls)[-1] == ("working", None)
        a0.wait_calls(7)
        assert state_calls(a0.calls)[-1] == ("idle", None)

    run(scenario())
    a0.shutdown(False)


def test_work_starting_during_dialog_stays_blocked_until_dialog_closes(a0lite_factory):
    a0 = a0lite_factory()

    async def scenario():
        await a0.launch([])
        await a0.start()
        a0.wait_calls(1)
        async with a0.dialog("Blocked"):
            a0.wait_calls(2)
            async with a0.work_running():
                await asyncio.sleep(0)
            # work began and ended while the dialog stayed open: no working/idle flicker
            assert len(state_calls(a0.calls)) == 2
        a0.wait_calls(3)
        assert state_calls(a0.calls)[-1] == ("idle", None)

    run(scenario())
    a0.shutdown(False)


def test_chat_save_refreshes_session_without_idle_and_launcher(a0lite_factory):
    a0 = a0lite_factory(command="a0lite")

    async def scenario():
        await a0.launch([])
        await a0.start()
        a0.wait_calls(1)
        assert state_calls(a0.calls) == [("idle", None)]

        async with a0.work_running():
            a0.wait_calls(2)
            assert state_calls(a0.calls)[-1] == ("working", None)
            a0.save_chat("chatone")
            a0.wait_calls(3)
            a0.save_chat("chattwo")
            a0.wait_calls(4)
            # saving during work never emitted an idle state
            assert state_calls(a0.calls) == [("idle", None), ("working", None)]
        a0.wait_calls(5)
        assert state_calls(a0.calls)[-1] == ("idle", None)

    run(scenario())
    a0.shutdown(False)
    calls = a0.calls
    assert state_calls(calls) == [("idle", None), ("working", None), ("idle", None)]
    sessions = session_calls(calls)
    assert [argv[argv.index("--agent-session-id") + 1] for argv in sessions] == [
        "chatone",
        "chattwo",
    ]
    assert all(
        argv[-4:] == ["--", "a0lite", "resume", argv[argv.index("--agent-session-id") + 1]]
        for argv in sessions
    )


def test_chat_end_cleans_up_extension_state(a0lite_factory):
    a0 = a0lite_factory()
    a0.chat.meta["id"] = "chat123"
    a0.chat.saved = True

    async def scenario():
        await a0.launch([])
        await a0.start()
        a0.wait_calls(2)
        a0.chat_end()
        a0.save_chat("other")
        async with a0.dialog("ignored"):
            pass
        await a0.work()

    run(scenario())
    count = len(a0.calls)
    a0.shutdown(False)
    assert len(a0.calls) == count
    assert release_calls(a0.calls) == []


def test_reload_restart_flushes_without_release(a0lite_factory):
    a0 = a0lite_factory()

    async def scenario():
        await a0.launch([])
        await a0.start()

    run(scenario())
    a0.shutdown(True)
    calls = a0.calls
    assert state_calls(calls) == [("idle", None)]
    assert release_calls(calls) == []


def test_real_exit_flushes_queued_reports_before_release(a0lite_factory):
    a0 = a0lite_factory()

    async def scenario():
        await a0.launch([])
        await a0.start()
        a0.wait_calls(1)
        assert state_calls(a0.calls) == [("idle", None)]
        async with a0.work_running():
            a0.wait_calls(2)
            assert state_calls(a0.calls)[-1] == ("working", None)
            a0.shutdown(False)
            assert state_calls(a0.calls) == [("idle", None), ("working", None)]
            assert len(release_calls(a0.calls)) == 1
            assert a0.calls[-1][0][1:3] == ["pane", "release-agent"]

    run(scenario())
    calls = a0.calls
    assert [argv[1:3] for argv, _ in calls] == [
        ["pane", "report-agent"],
        ["pane", "report-agent"],
        ["pane", "release-agent"],
    ]


def test_hooks_are_nonblocking_and_never_raise(a0lite_factory):
    import threading
    import time

    entered = threading.Event()
    unblock = threading.Event()
    calls = []
    lock = threading.Lock()

    def blocked_runner(argv, timeout):
        with lock:
            calls.append(list(argv))
            first = len(calls) == 1
        if first:
            entered.set()
            unblock.wait(2)

    a0 = a0lite_factory(runner=blocked_runner)

    async def scenario():
        await a0.launch([])
        await a0.start()
        assert entered.wait(1)
        start = time.monotonic()
        await a0.work()
        async with a0.dialog("Blocked"):
            pass
        a0.save_chat("chat123")
        assert time.monotonic() - start < 1

    run(scenario())
    unblock.set()
    a0.shutdown(False)

    a0 = a0lite_factory(command="a0")
    a0.chat.meta["id"] = "chat123"
    a0.chat.saved = True

    def fail(*args, **kwargs):
        raise RuntimeError("broken reporter")

    async def scenario_broken():
        await a0.launch([])
        broken = a0.reporter
        broken.state = fail
        broken.session = fail
        broken.flush = fail
        broken.close = fail
        await a0.start()
        async with a0.dialog("Blocked"):
            pass
        await a0.work()
        a0.save_chat("chat123")

    run(scenario_broken())
    a0.shutdown(False)
    a0.shutdown(True)


def test_clear_and_new_launches_report_like_bare_and_resume_sessions(a0lite_factory):
    for argv in ([], ["resume", "chat123"], ["clear"], ["new"]):
        a0 = a0lite_factory()
        a0.chat.meta["id"] = "chat123"
        a0.chat.saved = True

        async def scenario():
            await a0.launch(argv)
            await a0.start()

        run(scenario())
        a0.wait_calls(2)
        a0.shutdown(False)
        calls = a0.calls
        assert state_calls(calls) == [("idle", None)], argv
        sessions = session_calls(calls)
        assert len(sessions) == 1, argv
        assert sessions[0][sessions[0].index("--agent-session-id") + 1] == "chat123"
        assert len(release_calls(calls)) == 1, argv


def test_rejected_dialog_attempt_emits_no_blocked_state(a0lite_factory):
    a0 = a0lite_factory()

    def reject(call):
        raise RuntimeError("This command asks something, which it cannot do from outside the session.")

    a0.runtime.before("extensions.input.run")(reject)

    async def scenario():
        await a0.launch([])
        try:
            await a0.runtime.call_async(
                "extensions.input.run", Box("Resume a chat"), original=lambda box: "chat123"
            )
        except RuntimeError:
            pass
        else:
            raise AssertionError("dialog attempt should have been rejected")
        assert a0.calls == []

        await a0.start()
        a0.wait_calls(1)
        assert state_calls(a0.calls) == [("idle", None)]
        try:
            await a0.runtime.call_async(
                "extensions.input.run", Box("Resume a chat"), original=lambda box: "chat123"
            )
        except RuntimeError:
            pass
        else:
            raise AssertionError("dialog attempt should have been rejected")

    run(scenario())
    a0.shutdown(False)
    calls = a0.calls
    assert state_calls(calls) == [("idle", None)]
    assert len(release_calls(calls)) == 1


def test_rejected_pre_session_dialog_does_not_claim_or_release_pane(a0lite_factory):
    a0 = a0lite_factory()

    def reject(call):
        raise RuntimeError("no dialog from outside the session")

    a0.runtime.before("extensions.input.run")(reject)

    async def scenario():
        await a0.launch([])
        try:
            await a0.runtime.call_async(
                "extensions.input.run", Box("Trust these folders?"), original=lambda box: None
            )
        except RuntimeError:
            pass
        else:
            raise AssertionError("dialog attempt should have been rejected")

    run(scenario())
    a0.shutdown(False)
    assert a0.calls == []


def test_trust_restart_then_failed_launch_releases_inherited_pane_ownership(a0lite_factory):
    a0 = a0lite_factory()

    async def scenario():
        await a0.launch(["resume"])
        async with a0.dialog("Trust these folders?"):
            a0.wait_calls(1)
        a0.wait_calls(2)
        a0.shutdown(True)
        a0.chat_end()

    run(scenario())
    assert release_calls(a0.calls) == []

    restarted = dict(a0.config.started)
    b = a0lite_factory(env=restarted, startup_env=restarted)

    async def restart_launch_fails():
        await b.launch(["resume", "badid"])

    run(restart_launch_fails())
    assert b.calls == []
    b.shutdown(False)
    calls = b.calls
    assert state_calls(calls) == []
    assert len(release_calls(calls)) == 1
    assert calls[-1][0][1:3] == ["pane", "release-agent"]


def test_nested_process_stays_silent_across_reload_and_trust_restart(a0lite_factory):
    a0 = a0lite_factory(env=herdr_env(), startup_env=herdr_env(A0LITE_SESSION="parent"))

    async def scenario():
        await a0.launch([])
        await a0.start()
        await a0.work()
        async with a0.dialog("Trust these folders?"):
            pass
        a0.save_chat("chat123")
        a0.shutdown(True)
        a0.chat_end()

    run(scenario())
    assert a0.calls == []

    restarted = dict(a0.config.started)
    assert "A0LITE_SESSION" not in restarted
    b = a0lite_factory(env=restarted, startup_env=restarted)

    async def after_reload():
        await b.launch(["resume", "chat123"])
        await b.start()
        await b.work()
        async with b.dialog("Ignored"):
            pass
        b.save_chat("chat123")
        b.shutdown(True)
        b.chat_end()

    run(after_reload())
    assert b.calls == []

    # The marker also survives a second process replacement.
    restarted_again = dict(b.config.started)
    c = a0lite_factory(env=restarted_again, startup_env=restarted_again)

    async def after_second_restart():
        await c.launch([])
        await c.start()
        await c.work()
        c.shutdown(False)

    run(after_second_restart())
    assert c.calls == []
