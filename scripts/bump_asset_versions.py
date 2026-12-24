#!/usr/bin/env python3
"""Keep the ?v= cache busters on index.html's local scripts and stylesheets in step with the files.

The version is the first 8 hex characters of the file's SHA-1, so it changes exactly when the file does and
nobody has to remember to bump it by hand.

It also keeps the list of preload links in step with the script tags. Chrome does not look ahead for scripts on a page whose
security policy is a meta tag, so without that list some 40 scripts are fetched one after another. Usage:

    python3 scripts/bump_asset_versions.py           rewrite index.html in place
    python3 scripts/bump_asset_versions.py --check   exit 1 and list the stale tags (CI, pre-commit)
"""
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TAG = re.compile(r'(<(?:script|link)\b[^>]*?\b(?:src|href)=")([^"?#:]+\.(?:js|css))(?:\?v=[^"]*)?(")', re.I)

SCRIPT = re.compile(r'<script\b[^>]*?\bsrc="([^"?#:]+\.js\?v=[^"]*)"', re.I)
PRELOADS = re.compile(r'(<!-- preload: [^\n]*-->\n)(?:<link rel="preload"[^>\n]*>\n)*(<!-- /preload -->)')


def digest(path):
    return hashlib.sha1(path.read_bytes()).hexdigest()[:8]


def rewrite(html, root=ROOT):
    """Return (new_html, stale) where stale lists the files whose tag carried a missing or old version."""
    stale = []

    def swap(match):
        head, name, tail = match.groups()
        path = root / name
        if not path.is_file():
            return match.group(0)
        new = f"{head}{name}?v={digest(path)}{tail}"
        if new != match.group(0):
            stale.append(name)
        return new

    html = TAG.sub(swap, html)
    links = "".join(f'<link rel="preload" href="{src}" as="script">\n' for src in SCRIPT.findall(html))
    listed = PRELOADS.sub(lambda match: match.group(1) + links + match.group(2), html)
    if listed != html and not stale:
        stale.append("the preload list")
    return listed, stale


def main(argv):
    index = ROOT / "index.html"
    html = index.read_text(encoding="utf-8")
    new, stale = rewrite(html)
    if "--check" in argv:
        for name in stale:
            print("stale version:", name)
        return 1 if stale else 0
    if new != html:
        index.write_text(new, encoding="utf-8")
    print(f"updated {len(stale)} tag(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
