from pathlib import Path

import pytest

from shotledger.config import archive_dir_from_env

VAR = "SHOTLEDGER_ARCHIVE_DIR"


def test_env_var_unset_is_none(monkeypatch):
    monkeypatch.delenv(VAR, raising=False)
    assert archive_dir_from_env() is None


@pytest.mark.parametrize("value", ["", "   ", "\t\n"])
def test_blank_env_var_is_none(monkeypatch, value):
    monkeypatch.setenv(VAR, value)
    assert archive_dir_from_env() is None


def test_env_var_expands_user(monkeypatch):
    monkeypatch.setenv(VAR, "~/shot-vault")
    result = archive_dir_from_env()
    assert result == Path.home() / "shot-vault"
    assert "~" not in str(result)


def test_env_var_relative_is_resolved_against_cwd(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(VAR, "vault")
    assert archive_dir_from_env() == tmp_path / "vault"


def test_env_var_absolute_is_kept(monkeypatch, tmp_path):
    monkeypatch.setenv(VAR, str(tmp_path / "vault"))
    assert archive_dir_from_env() == tmp_path / "vault"
