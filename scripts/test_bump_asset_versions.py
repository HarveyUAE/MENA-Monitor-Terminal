import tempfile
import unittest
from pathlib import Path

import bump_asset_versions as bump


class BumpTests(unittest.TestCase):
    def test_version_follows_content_and_missing_files_are_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.js").write_text("one")
            (root / "s.css").write_text("body{}")
            html = '<script src="a.js?v=old"></script><link rel="stylesheet" href="s.css"><script src="gone.js?v=1"></script><script src="https://x.test/a.js"></script>'
            new, stale = bump.rewrite(html, root)
            self.assertEqual(sorted(stale), ["a.js", "s.css"])
            self.assertIn(f"a.js?v={bump.digest(root / 'a.js')}", new)
            self.assertIn(f"s.css?v={bump.digest(root / 's.css')}", new)
            self.assertIn("gone.js?v=1", new)
            self.assertIn("https://x.test/a.js", new)
            again, stale2 = bump.rewrite(new, root)
            self.assertEqual(stale2, [])
            self.assertEqual(again, new)
            (root / "a.js").write_text("two")
            self.assertEqual(bump.rewrite(new, root)[1], ["a.js"])

    def test_index_html_versions_are_current(self):
        self.assertEqual(bump.rewrite((bump.ROOT / "index.html").read_text(encoding="utf-8"))[1], [], "run scripts/bump_asset_versions.py")


if __name__ == "__main__":
    unittest.main()
