# 04: Plugin packaging, documentation, and end-to-end verification

**What to build:** The repository is a clean installable A0 Lite plugin root with the manifest, extension module, and internal reporter library in the specified layout, with no old public reporter package or compatibility shim left behind. The README accurately explains installation, plugin layout, and behavior. The repository test suite passes from the root and the plugin loads correctly through A0 Lite's plugin package layout.

**Blocked by:** 03 (Extension wiring for A0 Lite interactive session lifecycle).

**Status:** ready-for-agent

- [ ] Root `plugin.json` declares name `skkdevcraft/a0lite_herdr`, title `Herdr`, version `0.1.0`, description, and A0 Lite minimum version constraint; `extensions/herdr.py` imports the internal reporter via `from ..reporter import Reporter`.
- [ ] No obsolete `a0lite_herdr` package or compatibility import shim remains; tests import the reporter directly with `from reporter import Reporter`.
- [ ] Plugin layout can be loaded as the plugin package `plugins.<author>.<repo>` with `extensions/herdr.py` resolving `..reporter` to the root module.
- [ ] README documents the install source `skkdevcraft/a0lite-herdr`, plugin layout, development workflow, and observed Herdr behavior accurately without stale claims.
- [ ] The project's pytest executable passes from the repository root, all ticket tests are included, and no test artifacts (caches, temp files) remain untracked.
