import os
from a0lite_herdr import Reporter


def test_noop_outside_herdr(monkeypatch):
    monkeypatch.delenv("HERDR_ENV", raising=False)
    r = Reporter()
    assert r._enabled is False
    r.state("working")  # must not raise


def test_enabled_inside_herdr(monkeypatch):
    monkeypatch.setenv("HERDR_ENV", "1")
    monkeypatch.setenv("HERDR_PANE_ID", "pane-1")
    monkeypatch.setenv("HERDR_BIN_PATH", "/usr/bin/herdr")
    assert Reporter()._enabled is True