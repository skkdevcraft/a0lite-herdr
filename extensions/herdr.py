"""A0 Lite extension: reports this session's state and chat to its Herdr pane."""

from __future__ import annotations

from dataclasses import dataclass
from functools import wraps

from core import config, paths
from core.extensions import UNSET, Call, after, before
from extensions import chat, input as box

from ..reporter import CLAIMED_ENV, NESTED_ENV, Reporter, State

MAX_MESSAGE = 120
ELLIPSIS = "…"

# A0 Lite's session.launch strips leading launch options before core.kernel.run.
# Bare launches and these commands enter an interactive session.
INTERACTIVE_COMMANDS = frozenset({"resume", "clear", "new"})

_active = False  # this process is the top-level interactive session in a Herdr pane
_started = False  # core.kernel.start has been reached for that session
_claimed = False  # a state or session report has been sent (Herdr pane ownership claimed)
_work_depth = 0  # nested extensions.agent.work calls (turns, compaction, tools)
_reporter: Reporter | None = None


@dataclass
class _Dialog:
    target: object
    message: str | None


_dialogs: list[_Dialog] = []  # open input.run dialogs and their blocked messages


def _guarded(hook):
    """Swallow every failure from a lifecycle hook so A0 Lite is never interrupted."""

    @wraps(hook)
    def wrapper(*args, **kwargs):
        try:
            return hook(*args, **kwargs)
        except Exception:
            return None

    return wrapper


def _get_reporter() -> Reporter:
    global _reporter
    if _reporter is None:
        _reporter = Reporter()
    return _reporter


def _set_state(*, active: bool, claimed: bool = False) -> None:
    global _active, _started, _claimed, _work_depth
    _active = active
    _started = False
    _claimed = claimed
    _work_depth = 0
    _dialogs.clear()


def _activate() -> None:
    reporter = _get_reporter()
    _set_state(active=True, claimed=bool(reporter.enabled and reporter.carried_claim))


def _reset() -> None:
    _set_state(active=False)


def _interactive_argv(argv: object) -> bool:
    args = list(argv) if argv else []
    if not args:
        return True
    first = args[0]
    return isinstance(first, str) and first.lstrip("/-") in INTERACTIVE_COMMANDS


def _blocked_message(target: object) -> str | None:
    label = "" if target is None else target.label
    if not isinstance(label, str):
        label = str(label or "")
    for line in label.splitlines():
        collapsed = " ".join(line.split())
        if collapsed:
            if len(collapsed) > MAX_MESSAGE:
                return collapsed[:MAX_MESSAGE] + ELLIPSIS
            return collapsed
    return None


def _emit_state() -> None:
    global _claimed
    if not _active:
        return
    state: State
    if _dialogs:
        state, message = "blocked", _dialogs[-1].message
    elif _work_depth > 0:
        state, message = "working", None
    else:
        state, message = "idle", None
    if _get_reporter().state(state, message):
        _claimed = True


def _report_session() -> None:
    global _claimed
    if not (_active and _started and chat.saved):
        return
    session_id = chat.meta.get("id")
    if not session_id:
        return
    if _get_reporter().session(session_id, paths.COMMAND):
        _claimed = True


def _remove_dialog(target: object) -> bool:
    for index in range(len(_dialogs) - 1, -1, -1):
        if _dialogs[index].target is target:
            del _dialogs[index]
            return True
    return False


def _carry_startup_state(reporter: Reporter) -> None:
    """Carry process-replacement markers through A0 Lite's start environment.

    A private nested marker is used instead of restoring A0LITE_SESSION so A0 Lite's
    own launch routing stays unchanged for the replaced process.
    """
    started = config.started
    if reporter.nested:
        started[NESTED_ENV] = "1"
    else:
        started.pop(NESTED_ENV, None)
    if _claimed:
        started[CLAIMED_ENV] = "1"
    else:
        started.pop(CLAIMED_ENV, None)


@before("core.kernel.run")
@_guarded
def classify_launch(call: Call) -> None:
    if call.result is not UNSET:
        return
    argv = call.args[0] if call.args else []
    if _interactive_argv(argv) and box.on_terminal():
        _activate()


@after("core.kernel.start")
@_guarded
def session_started(call: Call) -> None:
    global _started
    if not (_active and box.on_terminal()) or _started:
        return
    _started = True
    _emit_state()
    _report_session()


@before("extensions.input.run", order=1)  # after A0 Lite's own rejection hooks (e.g. session.no_dialog)
@_guarded
def dialog_opened(call: Call) -> None:
    if not (_active and box.on_terminal()):
        return
    target = call.args[0] if call.args else None
    _dialogs.append(_Dialog(target, _blocked_message(target)))
    _emit_state()


@after("extensions.input.run")
@_guarded
def dialog_closed(call: Call) -> None:
    if not _active:
        return
    target = call.args[0] if call.args else None
    if _remove_dialog(target):
        _emit_state()


@before("extensions.agent.work")
@_guarded
def work_started(call: Call) -> None:
    global _work_depth
    if not (_active and _started):
        return
    _work_depth += 1
    if _work_depth == 1 and not _dialogs:
        _emit_state()


@after("extensions.agent.work")
@_guarded
def work_finished(call: Call) -> None:
    global _work_depth
    if not (_active and _started):
        return
    if _work_depth > 0:
        _work_depth -= 1
    if _work_depth == 0 and not _dialogs:
        _emit_state()


@after("extensions.chat.save")
@_guarded
def chat_saved(call: Call) -> None:
    _report_session()


@after("extensions.chat.end")
@_guarded
def chat_ended(call: Call) -> None:
    _reset()


@before("extensions.commands.shutdown")
@_guarded
def shutdown(call: Call) -> None:
    reloading = bool(call.args[0]) if call.args else False
    if reloading:
        reporter = _get_reporter()
        _carry_startup_state(reporter)
        if _active or _claimed:
            reporter.flush()
    else:
        try:
            if _claimed:
                _get_reporter().close()
        finally:
            _reset()
