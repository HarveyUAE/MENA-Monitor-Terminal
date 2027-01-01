"""Atomic writes shared by the collectors, so a crash never leaves a truncated data file."""
import json
import os
import tempfile
from pathlib import Path


def write_json(path, data, *, indent=None, separators=None, ensure_ascii=False, newline=True):
    _write(path, lambda temp: (json.dump(data, temp, ensure_ascii=ensure_ascii, indent=indent, separators=separators), newline and temp.write("\n")))


def write_text(path, text):
    _write(path, lambda temp: temp.write(text))


def _write(path, fill):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        with temp:
            fill(temp)
            temp.flush()
            os.fsync(temp.fileno())
        os.chmod(temp.name, 0o644)
        os.replace(temp.name, path)
    finally:
        if os.path.exists(temp.name):
            os.unlink(temp.name)
