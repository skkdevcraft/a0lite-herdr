import json
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_plugin_manifest_declares_installable_metadata():
    manifest = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))

    assert manifest["name"] == "skkdevcraft/a0lite_herdr"
    assert re.fullmatch(r"[a-z_][a-z0-9_]*/[a-z_][a-z0-9_]*", manifest["name"])
    assert manifest["title"] == "Herdr"
    assert manifest["version"] == "0.1.0"
    assert isinstance(manifest["description"], str) and manifest["description"].strip()
    assert re.fullmatch(r">=\d+(?:\.\d+)*", manifest["a0lite"])


def test_plugin_layout_has_no_legacy_public_package_or_shim():
    assert (ROOT / "extensions" / "herdr.py").is_file()
    assert (ROOT / "reporter.py").is_file()
    assert not (ROOT / "a0lite_herdr").exists()
    assert not list(ROOT.glob("a0lite_herdr.py"))

    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import importlib.util, os, sys; sys.path[:] = [os.getcwd()]; "
            "assert importlib.util.find_spec('a0lite_herdr') is None",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr


def test_plugin_loads_as_a0lite_plugin_package_and_resolves_root_reporter():
    script = textwrap.dedent(
        """
        import importlib
        import sys
        import types
        from pathlib import Path

        root = Path.cwd()
        registered = []

        def package(name, folders):
            module = sys.modules[name] = types.ModuleType(name)
            module.__path__ = [str(folder) for folder in folders]
            parent, _, child = name.rpartition(".")
            if parent:
                setattr(sys.modules[parent], child, module)
            return module

        def hook(kind):
            def decorator(target, order=0):
                def register(function):
                    registered.append((kind, target, order))
                    return function
                return register
            return decorator

        before, after, wrap = hook("before"), hook("after"), hook("wrap")

        class Call:
            pass

        core = package("core", [])
        core_extensions = package("core.extensions", [])
        core_extensions.UNSET = object()
        core_extensions.Call = Call
        core_extensions.before = before
        core_extensions.after = after
        core_extensions.wrap = wrap
        core.extensions = core_extensions

        paths = package("core.paths", [])
        paths.COMMAND = "a0lite"
        core.paths = paths

        extensions = package("extensions", [])
        chat = package("extensions.chat", [])
        chat.meta = {}
        chat.saved = False
        box = package("extensions.input", [])
        box.on_terminal = lambda: False
        extensions.chat = chat
        extensions.input = box

        package("plugins", [])
        package("plugins.skkdevcraft", [])
        plugin = package("plugins.skkdevcraft.a0lite_herdr", [root])
        package("plugins.skkdevcraft.a0lite_herdr.extensions", [root / "extensions"])
        assert plugin.__path__ == [str(root)]
        assert "plugins.skkdevcraft.a0lite_herdr.reporter" not in sys.modules

        extension = importlib.import_module("plugins.skkdevcraft.a0lite_herdr.extensions.herdr")
        reporter = sys.modules["plugins.skkdevcraft.a0lite_herdr.reporter"]

        assert Path(reporter.__file__).resolve() == (root / "reporter.py").resolve()
        assert extension.Reporter is reporter.Reporter
        assert extension.__package__ == "plugins.skkdevcraft.a0lite_herdr.extensions"
        assert {target for _, target, _ in registered} == {
            "core.kernel.run",
            "core.kernel.start",
            "extensions.input.run",
            "extensions.agent.work",
            "extensions.chat.save",
            "extensions.chat.end",
            "extensions.commands.shutdown",
        }
        """
    )
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
