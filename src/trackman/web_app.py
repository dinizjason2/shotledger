"""ASGI entrypoint for `uvicorn trackman.web_app:app` (e.g. with --reload)."""

import os
from pathlib import Path

from .api import create_app

app = create_app(Path(os.environ.get("TRACKMAN_DATA_DIR", Path.cwd() / "data")))
