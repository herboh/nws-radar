"""Shared utility helpers."""

import os
import tempfile
from pathlib import Path


def atomic_write(data: bytes, dest: Path) -> None:
    """Write bytes to a destination path atomically."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=dest.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp_path, dest)
    except Exception:
        try:
            os.unlink(tmp_path)
        except FileNotFoundError:
            pass
        raise
