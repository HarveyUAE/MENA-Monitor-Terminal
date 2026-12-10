#!/usr/bin/env python3
"""Syntax-check the inline <script> blocks of an HTML file with `node --check`.

CI only checked the standalone *.js files, so a stray bracket in index.html's inline scripts
could ship a blank site. Usage: check_inline_scripts.py [index.html]
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script>", re.S | re.I)
CLASSIC_TYPES = {"", "text/javascript", "application/javascript"}


def inline_scripts(html):
    """Yield the bodies of classic inline scripts (no src, not JSON or a module)."""
    for attrs, body in SCRIPT.findall(html):
        if re.search(r"\bsrc\s*=", attrs, re.I) or not body.strip():
            continue
        kind = re.search(r"\btype\s*=\s*[\"']?([^\"'\s>]+)", attrs, re.I)
        if (kind.group(1).lower() if kind else "") in CLASSIC_TYPES:
            yield body


def check(html):
    """Return a list of error texts, one per inline script that fails node --check."""
    errors = []
    for index, body in enumerate(inline_scripts(html)):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / f"inline{index}.js"
            path.write_text(body, encoding="utf8")
            result = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
        if result.returncode:
            errors.append(f"inline script {index}:\n{result.stderr}")
    return errors


def main(argv):
    path = Path(argv[1] if len(argv) > 1 else "index.html")
    html = path.read_text(encoding="utf8")
    count = sum(1 for _ in inline_scripts(html))
    errors = check(html)
    for error in errors:
        print(f"::error::{path}: {error}")
    print(f"Checked {count} inline script(s) in {path}: {len(errors)} failed")
    return 1 if errors or not count else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
