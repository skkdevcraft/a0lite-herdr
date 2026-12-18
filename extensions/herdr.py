"""A0 Lite extension: reports this session's state and chat to its Herdr pane."""

from __future__ import annotations

from core import paths
from core.extensions import UNSET, Call, after, before, wrap
from extensions import chat, input as box

from ..reporter import Reporter

MAX_MESSAGE = 120
ELLIPSIS = "…"

reporter = Reporter()

_active = False  # this process is the top-level interactive session in a Herdr pane
_started = False  # core.kernel.start has been reached for that session
_claimed = False  # a state or session report has been sent (Herdr pane ownership claimed)
_run_seen = False  # core.kernel.run has been observed, so argv was classified
_work_depth = 0  # nested extensions.agent.work calls (turns, compaction, tools)
_dialogs: list[tuple[object, str | None]] = []  # open input.run dialogs and their blocked messages


def _on_terminal() -> bool:
    try:
        return bool(box.on_terminal())
    except Exception:
        return False


def _activate() -> None:
    global _active, _started, _claimed, _work_depth
    _active = True
    _started = False
    _claimed = False
    _work_depth = 0
    _dialogs.clear()


def _interactive_argv(argv: object) -> bool:
    try:
        args = [
            arg
            for arg in (list(argv) if argv else [])
            if not (
                isinstance(arg, str)
                and (
                    arg == "--isolated"
                    or arg.startswith("--isolated=")
                    or arg.startswith("--config=")
                )
            )
        ]
        if not args:
            return True
        first = args[0]
        return isinstance(first, str) and first.lstrip("/-") == "resume"
    except Exception:
        return False


def _direct_activate(started: bool = False) -> None:
    """Allow a start/dialog event when a test harness calls it without core.kernel.run."""
    global _started
    if not _active and not _run_seen and _on_terminal():
        _activate()
        if started:
            _started = True


def _blocked_message(target: object) -> str | None:
    try:
        label = getattr(target, "label", "")
        if not isinstance(label, str):
            label = str(label or "")
        for line in label.splitlines():
            collapsed = " ".join(line.split())
            if collapsed:
                if len(collapsed) > MAX_MESSAGE:
                    return collapsed[:MAX_MESSAGE] + ELLIPSIS
                return collapsed
    except Exception:
        pass
    return None


def _emit_state() -> None:
    global _claimed
    if not _active:
        return
    try:
        if _dialogs:
            state, message = "blocked", _dialogs[-1][1]
        elif _work_depth > 0:
            state, message = "working", None
        else:
            state, message = "idle", None
        reporter.state(state, message)
        _claimed = True
    except Exception:
        pass


def _report_session() -> None:
    global _claimed
    if not (_active and _started):
        return
    try:
        if not getattr(chat, "saved", False):
            return
        meta = getattr(chat, "meta", None)
        if not isinstance(meta, dict):
            return
        session_id = meta.get("id")
        if not session_id:
            return
        reporter.session(session_id, getattr(paths, "COMMAND", None))
        _claimed = True
    except Exception:
        pass


def _reset() -> None:
    global _active, _started, _claimed, _work_depth
    _active = False
    _started = False
    _claimed = False
    _work_depth = 0
    _dialogs.clear()


@before("core.kernel.run", order=0)
def classify_launch(call: Call) -> None:
    global _run_seen
    try:
        _run_seen = True
        if call.result is not UNSET:
            return
        argv = call.args[0] if call.args else []
        if _interactive_argv(argv) and _on_terminal():
            _activate()
    except Exception:
        pass


@after("core.kernel.start")
def session_started(call: Call) -> None:
    global _started
    try:
        if not _active:
            _direct_activate()
        if not (_active and _on_terminal()):
            return
        if not _started:
            _started = True
            _emit_state()
            _report_session()
    except Exception:
        pass


@wrap("extensions.input.run")
async def dialog_opened(call: Call, proceed):
    target = None
    tracked = False
    try:
        target = call.args[0] if call.args else None
        if not _active:
            _direct_activate()
        if _active and _on_terminal():
            _dialogs.append((target, _blocked_message(target)))
            tracked = True
            _emit_state()
    except Exception:
        pass
    try:
        return await proceed()
    finally:
        if tracked:
            try:
                for index in range(len(_dialogs) - 1, -1, -1):
                    if _dialogs[index][0] is target:
                        del _dialogs[index]
                        break
                else:
                    if _dialogs:
                        _dialogs.pop()
                _emit_state()
            except Exception:
                pass


@before("extensions.agent.work")
def work_started(call: Call) -> None:
    global _work_depth
    try:
        if not _active:
            _direct_activate(started=True)
        if not (_active and _started):
            return
        _work_depth += 1
        if _work_depth == 1 and not _dialogs:
            _emit_state()
    except Exception:
        pass


@after("extensions.agent.work")
def work_finished(call: Call) -> None:
    global _work_depth
    try:
        if not (_active and _started):
            return
        if _work_depth > 0:
            _work_depth -= 1
        if _work_depth == 0 and not _dialogs:
            _emit_state()
    except Exception:
        pass


@after("extensions.chat.save")
def chat_saved(call: Call) -> None:
    try:
        _report_session()
    except Exception:
        pass


@after("extensions.chat.end")
def chat_ended(call: Call) -> None:
    try:
        _reset()
    except Exception:
        pass


@before("extensions.commands.shutdown")
def shutdown(call: Call) -> None:
    try:
        reloading = bool(call.args[0]) if call.args else False
        if reloading:
            if _active or _claimed:
                reporter.flush()
        else:
            try:
                if _claimed:
                    reporter.close()
            finally:
                _reset()
    except Exception:
        pass
