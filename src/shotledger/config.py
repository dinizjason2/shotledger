"""Configuration read from the environment, so a container can be pointed at
extra storage without any code or flag changes."""

import os
from pathlib import Path

ARCHIVE_DIR_ENV = "SHOTLEDGER_ARCHIVE_DIR"


def archive_dir_from_env() -> Path | None:
    """Long-term raw-JSON archive directory, or None if archiving is off.

    Reads SHOTLEDGER_ARCHIVE_DIR. Blank/unset means off; ``~`` is expanded and
    relative paths resolve against the current directory.
    """
    return _resolve(os.environ.get(ARCHIVE_DIR_ENV))


def resolve_archive_dir(explicit: Path | str | None = None) -> Path | None:
    """An explicit path (CLI flag / test) wins over SHOTLEDGER_ARCHIVE_DIR."""
    return _resolve(explicit) if explicit else archive_dir_from_env()


def _resolve(value: Path | str | None) -> Path | None:
    if value is None or not str(value).strip():
        return None
    return Path(value).expanduser().resolve()
