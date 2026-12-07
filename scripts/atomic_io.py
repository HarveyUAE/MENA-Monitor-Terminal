"""Atomic JSON writes shared by the collectors, so a crash never leaves a truncated data file."""
import json
import os
import tempfile
from pathlib import Path


def write_json(path, data, *, indent=None, separators=None, ensure_ascii=False, newline=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        with temp:
            json.dump(data, temp, ensure_ascii=ensure_ascii, indent=indent, separators=separators)
            if newline:
                temp.write("\n")
            temp.flush()
            os.fsync(temp.fileno())
        os.chmod(temp.name, 0o644)
        os.replace(temp.name, path)
    finally:
        if os.path.exists(temp.name):
            os.unlink(temp.name)
