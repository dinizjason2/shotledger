"""Tests for the env-var driven serve config the container image relies on."""
import sys
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from shotledger.cli import main

seen = {}


def fake_run(app=None, **kwargs):
    seen["app"] = app
    seen.update(kwargs)


@pytest.fixture(autouse=True)
def fake_uvicorn(monkeypatch):
    """Stub uvicorn so serve() never binds a socket; records its arguments."""
    monkeypatch.setitem(sys.modules, "uvicorn", SimpleNamespace(run=fake_run))
    seen.clear()


def invoke(*args):
    return CliRunner().invoke(main, ["serve", *args])


def test_serve_binds_localhost_by_default(monkeypatch):
    monkeypatch.delenv("SHOTLEDGER_HOST", raising=False)
    monkeypatch.delenv("SHOTLEDGER_PORT", raising=False)
    result = invoke()
    assert result.exit_code == 0, result.output
    assert seen["host"] == "127.0.0.1"
    assert seen["port"] == 8321


def test_serve_reads_env_when_flags_omitted(monkeypatch):
    monkeypatch.setenv("SHOTLEDGER_HOST", "0.0.0.0")
    monkeypatch.setenv("SHOTLEDGER_PORT", "9000")
    result = invoke()
    assert result.exit_code == 0, result.output
    assert seen["host"] == "0.0.0.0"
    assert seen["port"] == 9000


def test_explicit_flags_beat_env(monkeypatch):
    monkeypatch.setenv("SHOTLEDGER_HOST", "0.0.0.0")
    monkeypatch.setenv("SHOTLEDGER_PORT", "9000")
    result = invoke("--host", "127.0.0.1", "--port", "8321")
    assert result.exit_code == 0, result.output
    assert seen["host"] == "127.0.0.1"
    assert seen["port"] == 8321


def test_reload_uses_import_string(monkeypatch):
    monkeypatch.delenv("SHOTLEDGER_HOST", raising=False)
    result = invoke("--reload")
    assert result.exit_code == 0, result.output
    assert seen["reload"] is True
    assert seen["app"] == "shotledger.web_app:app"
