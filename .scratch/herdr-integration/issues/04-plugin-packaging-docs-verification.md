# 04: Plugin packaging, documentation, and end-to-end verification

**What to build:** The repository is a clean installable A0 Lite plugin root with the manifest, extension module, and internal reporter library in the specified layout, with no old public reporter package or compatibility shim left behind. The README accurately explains installation, plugin layout, and behavior. The repository test suite passes from the root and the plugin loads correctly through A0 Lite's plugin package layout.

**Blocked by:** 03 (Extension wiring for A0 Lite interactive session lifecycle).

Status: resolved

- [x] Root `plugin.json` declares name `skkdevcraft/a0lite_herdr`, title `Herdr`, version `0.1.0`, description, and A0 Lite minimum version constraint; `extensions/herdr.py` imports the internal reporter via `from ..reporter import Reporter`.
- [x] No obsolete `a0lite_herdr` package or compatibility import shim remains; tests import the reporter directly with `from reporter import Reporter`.
- [x] Plugin layout can be loaded as the plugin package `plugins.<author>.<repo>` with `extensions/herdr.py` resolving `..reporter` to the root module.
- [x] README documents the install source `skkdevcraft/a0lite-herdr`, plugin layout, development workflow, and observed Herdr behavior accurately without stale claims.
- [x] The project's pytest executable passes from the repository root, all ticket tests are included, and no test artifacts (caches, temp files) remain untracked.

## Answer

Delivered in commit `a42b7bf` (with code review fixes in `0c967cb`). The repository is a clean installable A0 Lite plugin root with `plugin.json` declaring name `skkdevcraft/a0lite_herdr`, title `Herdr`, version `0.1.0`, description, and minimum A0 Lite version; `extensions/herdr.py` imports via `from ..reporter import Reporter`. The obsolete `a0lite_herdr` package and compatibility shim were removed, and tests import `from reporter import Reporter`. The plugin layout loads as `plugins.<author>.<repo>` with `..reporter` resolving to the root module. README documents install source `skkdevcraft/a0lite-herdr`, layout, development workflow, and observed Herdr behavior. Verification: `pytest` passes from repo root with 52 tests passed and no test artifacts left untracked.
