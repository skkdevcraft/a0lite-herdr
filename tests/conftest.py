"""Self-contained fake A0 Lite extension runtime for wiring tests.

The tests install a minimal fake ``core``/``extensions`` package hierarchy that emulates A0 Lite's
before/after/wrap extension contract and dispatches the extension hooks at A0 Lite's public seam
names. The real ``reporter`` module is loaded from this repository and given its documented test
injection seams (environment mapping and recording runner), so assertions observe the exact Herdr
CLI protocol calls the extension would emit.
"""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import inspect
import sys
import threading
import types
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_MISSING = object()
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


class Runtime:
    """Small faithful subset of A0 Lite's core.extensions dispatcher."""

    def __init__(self) -> None:
        self.before_registry: dict[str, list[tuple[int, object]]] = {}
        self.after_registry: dict[str, list[tuple[int, object]]] = {}
        self.wrap_registry: dict[str, list[tuple[int, object]]] = {}

    def _extend(self, registry, target: str, order: int):
        def register(extension):
            entries = registry.setdefault(target, [])
            entries.append((order, extension))
            entries.sort(key=lambda entry: entry[0])
            return extension

        return register

    def before(self, target: str, order: int = 0):
        return self._extend(self.before_registry, target, order)

    def after(self, target: str, order: int = 0):
        return self._extend(self.after_registry, target, order)

    def wrap(self, target: str, order: int = 0):
        return self._extend(self.wrap_registry, target, order)

    @staticmethod
    def _raise(call: Call) -> None:
        if call.exception:
            raise call.exception

    def call_sync(self, target: str, *args, original=None, **kwargs):
        def func(*call_args, **call_kwargs):
            if original is None:
                return None
            return original(*call_args, **call_kwargs)

        call = Call(func, args, kwargs)

        def run():
            call.result, call.exception = UNSET, None
            for _, extension in self.before_registry.get(target, ()):
                extension(call)
            self._raise(call)
            if call.result is UNSET:
                try:
                    call.result = func(*call.args, **call.kwargs)
                except Exception as error:
                    call.exception = error
            for _, extension in self.after_registry.get(target, ()):
                extension(call)
            self._raise(call)
            return None if call.result is UNSET else call.result

        for _, extension in reversed(self.wrap_registry.get(target, ())):
            run = partial(extension, call, run)
        return run()

    async def call_async(self, target: str, *args, original=None, **kwargs):
        async def func(*call_args, **call_kwargs):
            if original is None:
                return None
            result = original(*call_args, **call_kwargs)
            if inspect.isawaitable(result):
                result = await result
            return result

        call = Call(func, args, kwargs)

        async def run():
            call.result, call.exception = UNSET, None
            for _, extension in self.before_registry.get(target, ()):
                pending = extension(call)
                if inspect.isawaitable(pending):
                    await pending
            self._raise(call)
            if call.result is UNSET:
                try:
                    call.result = await func(*call.args, **call.kwargs)
                except (Exception, asyncio.CancelledError) as error:
                    call.exception = error
            for _, extension in self.after_registry.get(target, ()):
                pending = extension(call)
                if inspect.isawaitable(pending):
                    await pending
            self._raise(call)
            return None if call.result is UNSET else call.result

        for _, extension in reversed(self.wrap_registry.get(target, ())):
            proceed = run

            async def wrapped(call=call, extension=extension, proceed=proceed):
                result = extension(call, proceed)
                if inspect.isawaitable(result):
                    result = await result
                return result

            run = wrapped
        return await run()


class Harness:
    def __init__(
        self,
        *,
        env=None,
        startup_env=None,
        terminal: bool = True,
        command: str = "a0lite",
        runner=None,
        clock=None,
    ) -> None:
        self.runtime = Runtime()
        self.runner = RecordingRunner() if runner is None else runner
        self.clock = (lambda: 5_000_000_000) if clock is None else clock
        self.terminal = terminal
        self.env = herdr_env() if env is None else dict(env)
        self.startup_env = self.env if startup_env is None else dict(startup_env)
        self.command = command
        self._saved_modules: dict[str, object] = {}
        self.extension = None
        self.reporter = None
        self._module_names = [
            "core",
            "core.extensions",
            "core.paths",
            "extensions",
            "extensions.chat",
            "extensions.input",
            "plugins",
            "plugins.skkdevcraft",
            "plugins.skkdevcraft.a0lite_herdr",
            "plugins.skkdevcraft.a0lite_herdr.reporter",
            "plugins.skkdevcraft.a0lite_herdr.extensions",
            "plugins.skkdevcraft.a0lite_herdr.extensions.herdr",
        ]

    def install(self):
        for name in self._module_names:
            self._saved_modules[name] = sys.modules.get(name, _MISSING)
            sys.modules.pop(name, None)

        core = types.ModuleType("core")
        core.__path__ = []
        core_extensions = types.ModuleType("core.extensions")
        core_extensions.UNSET = UNSET
        core_extensions.Call = Call
        core_extensions.before = self.runtime.before
        core_extensions.after = self.runtime.after
        core_extensions.wrap = self.runtime.wrap
        paths = types.ModuleType("core.paths")
        paths.COMMAND = self.command
        core.paths = paths
        core.extensions = core_extensions

        extensions = types.ModuleType("extensions")
        extensions.__path__ = []
        chat = types.ModuleType("extensions.chat")
        chat.meta = {}
        chat.saved = False
        chat.running = False
        box = types.ModuleType("extensions.input")
        box.Box = Box
        box.on_terminal = lambda: self.terminal
        box.asking = lambda: self.terminal
        extensions.chat = chat
        extensions.input = box

        plugins = types.ModuleType("plugins")
        plugins.__path__ = []
        author = types.ModuleType("plugins.skkdevcraft")
        author.__path__ = []
        plugin = types.ModuleType("plugins.skkdevcraft.a0lite_herdr")
        plugin.__path__ = [str(ROOT)]
        plugin_extensions = types.ModuleType("plugins.skkdevcraft.a0lite_herdr.extensions")
        plugin_extensions.__path__ = [str(ROOT / "extensions")]
        plugins.skkdevcraft = author
        author.a0lite_herdr = plugin
        plugin.extensions = plugin_extensions

        for name, module in {
            "core": core,
            "core.extensions": core_extensions,
            "core.paths": paths,
            "extensions": extensions,
            "extensions.chat": chat,
            "extensions.input": box,
            "plugins": plugins,
            "plugins.skkdevcraft": author,
            "plugins.skkdevcraft.a0lite_herdr": plugin,
            "plugins.skkdevcraft.a0lite_herdr.extensions": plugin_extensions,
        }.items():
            sys.modules[name] = module

        spec = importlib.util.spec_from_file_location(
            "plugins.skkdevcraft.a0lite_herdr.reporter", ROOT / "reporter.py"
        )
        reporter_module = importlib.util.module_from_spec(spec)
        sys.modules["plugins.skkdevcraft.a0lite_herdr.reporter"] = reporter_module
        plugin.reporter = reporter_module
        spec.loader.exec_module(reporter_module)

        harness = self
        real_reporter = reporter_module.Reporter

        class InjectedReporter(real_reporter):
            def __init__(inner_self):
                super().__init__(
                    env=harness.env,
                    runner=harness.runner,
                    clock=harness.clock,
                    startup_env=harness.startup_env,
                )
                harness.reporter = inner_self

        reporter_module.Reporter = InjectedReporter
        self.extension = importlib.import_module(
            "plugins.skkdevcraft.a0lite_herdr.extensions.herdr"
        )
        return self

    def uninstall(self) -> None:
        for name in self._module_names:
            sys.modules.pop(name, None)
        for name, module in self._saved_modules.items():
            if module is not _MISSING:
                sys.modules[name] = module

    @property
    def calls(self):
        return self.runner.snapshot()

    def wait_calls(self, count: int, timeout: float = 2.0):
        assert self.runner.wait_for(count, timeout), (
            f"expected at least {count} Herdr calls, got {self.calls}"
        )

    async def launch(self, argv=None):
        argv = [] if argv is None else list(argv)

        async def original(*args):
            return None

        return await self.runtime.call_async("core.kernel.run", argv, original=original)

    async def start(self):
        await self.runtime.call_async("core.kernel.start", original=lambda: None)

    async def work(self, job=None, *args):
        async def original(target_job, *job_args):
            if job is not None:
                result = job(*job_args)
                if inspect.isawaitable(result):
                    result = await result
                return result
            return None

        await self.runtime.call_async(
            "extensions.agent.work",
            job if job is not None else (lambda *a: None),
            *args,
            original=original,
        )

    @asynccontextmanager
    async def work_running(self, job=None, *args):
        started = asyncio.Event()
        release = asyncio.Event()

        async def original(target_job, *job_args):
            if job is not None:
                result = job(*job_args)
                if inspect.isawaitable(result):
                    result = await result
            started.set()
            await release.wait()
            return None

        task = asyncio.create_task(
            self.runtime.call_async(
                "extensions.agent.work",
                job if job is not None else (lambda *a: None),
                *args,
                original=original,
            )
        )
        await started.wait()
        try:
            yield
        finally:
            release.set()
            await task

    @asynccontextmanager
    async def dialog(self, label: str = "", *, result=None, error=None):
        started = asyncio.Event()
        release = asyncio.Event()
        box = Box(label=label)

        async def original(box_arg):
            started.set()
            await release.wait()
            if error is not None:
                raise error
            return result

        task = asyncio.create_task(
            self.runtime.call_async("extensions.input.run", box, original=original)
        )
        await started.wait()
        try:
            yield box
        finally:
            release.set()
            try:
                await task
            except Exception:
                if error is None:
                    raise

    def save_chat(self, session_id: str | None = None):
        if session_id is not None:
            self.chat.meta["id"] = session_id

        def original():
            self.chat.saved = True

        self.runtime.call_sync("extensions.chat.save", original=original)

    def chat_end(self):
        self.runtime.call_sync("extensions.chat.end", original=lambda: None)

    def shutdown(self, reloading: bool = False):
        self.runtime.call_sync(
            "extensions.commands.shutdown", bool(reloading), original=lambda *args: None
        )

    @property
    def chat(self):
        return sys.modules["extensions.chat"]


@pytest.fixture
def a0lite_factory():
    harnesses: list[Harness] = []

    def make(**options):
        harness = Harness(**options).install()
        harnesses.append(harness)
        return harness

    yield make
    for harness in reversed(harnesses):
        harness.uninstall()
