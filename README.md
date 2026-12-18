# a0lite-herdr

Native [Herdr](https://herdr.dev) integration for [a0lite](https://github.com/agent0ai/a0lite).

Reports a0lite's state (`working` / `idle` / `blocked`) and session resume
command to Herdr via the pane reporting protocol, so Herdr can show accurate
status and restore a0lite sessions after a restart. No-op outside Herdr.

## Plugin layout

The repository root is the a0lite plugin root:

```
plugin.json         plugin manifest (name: skkdevcraft/a0lite_herdr)
extensions/herdr.py a0lite extension loaded by the plugin system
reporter.py         internal Herdr pane reporting library
tests/              development tests, not loaded by a0lite
docs/               development docs
.scratch/           specs and implementation notes
```

## Install

From GitHub:

```
a0lite /plugins install skkdevcraft/a0lite-herdr
```

While developing, link the working tree into a0lite's config root:

```sh
mkdir -p ~/.a0lite/config/.a0lite/plugins/skkdevcraft
ln -s "$PWD" ~/.a0lite/config/.a0lite/plugins/skkdevcraft/a0lite_herdr
```

Then check `/plugins` and use `/reload` after changes.
