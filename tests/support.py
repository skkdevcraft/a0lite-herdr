"""Shared test doubles for the reporter and extension wiring tests."""

from __future__ import annotations

import sys
import threading
import types
from dataclasses import dataclass, field

UNSET = object()


@dataclass
class Call:
    func: object
    args: tuple
    kwargs: dict
    result: object = UNSET
    exception: BaseException | None = None
    _extras: dict = field(default_factory=dict)


class Box:
    def __init__(self, label: str = "") -> None:
        self.label = label
        self.text = ""
        self.choices = None


def herdr_env(**overrides):
    environment = {
        "HERDR_ENV": "1",
        "HERDR_PANE_ID": "w1:p1",
        "HERDR_BIN_PATH": "/usr/bin/herdr",
    }
    environment.update(overrides)
    return environment


class RecordingRunner:
    def __init__(self) -> None:
        self.calls: list[tuple[list[str], float]] = []
        self._condition = threading.Condition()

    def __call__(self, argv, timeout):
        with self._condition:
            self.calls.append((list(argv), timeout))
            self._condition.notify_all()

    def snapshot(self):
        with self._condition:
            return [(list(argv), timeout) for argv, timeout in self.calls]

    def wait_for(self, count: int, timeout: float = 2.0) -> bool:
        with self._condition:
            return self._condition.wait_for(lambda: len(self.calls) >= count, timeout)


def install_a0lite_module_tree(
    root,
    *,
    before,
    after,
    wrap,
    Call,
    command="a0lite",
    terminal=False,
):
    """Install the minimal fake core/extensions/plugins hierarchy used by wiring tests."""
    core = types.ModuleType("core")
    core.__path__ = []
    core_extensions = types.ModuleType("core.extensions")
    core_extensions.UNSET = UNSET
    core_extensions.Call = Call
    core_extensions.before = before
    core_extensions.after = after
    core_extensions.wrap = wrap
    paths = types.ModuleType("core.paths")
    paths.COMMAND = command
    config = types.ModuleType("core.config")
    config.started = {}
    core.paths = paths
    core.config = config
    core.extensions = core_extensions

    extensions = types.ModuleType("extensions")
    extensions.__path__ = []
    chat = types.ModuleType("extensions.chat")
    chat.meta = {}
    chat.saved = False
    chat.running = False
    box = types.ModuleType("extensions.input")
    box.Box = Box
    box.on_terminal = lambda: terminal
    box.asking = lambda: terminal
    extensions.chat = chat
    extensions.input = box

    plugins = types.ModuleType("plugins")
    plugins.__path__ = []
    author = types.ModuleType("plugins.skkdevcraft")
    author.__path__ = []
    plugin = types.ModuleType("plugins.skkdevcraft.a0lite_herdr")
    plugin.__path__ = [str(root)]
    plugin_extensions = types.ModuleType("plugins.skkdevcraft.a0lite_herdr.extensions")
    plugin_extensions.__path__ = [str(root / "extensions")]
    plugins.skkdevcraft = author
    author.a0lite_herdr = plugin
    plugin.extensions = plugin_extensions

    modules = {
        "core": core,
        "core.extensions": core_extensions,
        "core.paths": paths,
        "core.config": config,
        "extensions": extensions,
        "extensions.chat": chat,
        "extensions.input": box,
        "plugins": plugins,
        "plugins.skkdevcraft": author,
        "plugins.skkdevcraft.a0lite_herdr": plugin,
        "plugins.skkdevcraft.a0lite_herdr.extensions": plugin_extensions,
    }
    for name, module in modules.items():
        sys.modules[name] = module
    return modules
