import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_inline_scripts as cis

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def test_selects_only_classic_inline_scripts():
    html = ('<script>var a=1</script><script src="x.js"></script><script type="application/ld+json">{"a":1}</script>'
            '<script type="module">import x from "y"</script><script>  </script><script type="text/javascript">var b=2</script>')
    assert list(cis.inline_scripts(html)) == ["var a=1", "var b=2"]


def test_flags_a_syntax_error_and_passes_valid_code():
    assert cis.check("<script>function f(){return 1}</script>") == []
    errors = cis.check("<script>function f(){</script>")
    assert len(errors) == 1 and "inline script 0" in errors[0]


def test_index_html_inline_scripts_parse():
    root = Path(__file__).resolve().parent.parent
    assert cis.check((root / "index.html").read_text(encoding="utf8")) == []
