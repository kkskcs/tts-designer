"""Isolate pytest from live .run/storage.yaml and external DATA_ROOT."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TEST_ISOLATION_DIR = Path(tempfile.mkdtemp(prefix="tts-designer-pytest-"))
os.environ.setdefault("STORAGE_STATE_PATH", str(_TEST_ISOLATION_DIR / "storage.yaml"))
os.environ.setdefault("DATA_ROOT", str(_TEST_ISOLATION_DIR / "data"))
