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

    def test_the_named_styles_are_joined_in_order_without_their_comments(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "b.css").write_text("/* note */\nb{color:red}\n")
            (root / "a.css").write_text("a{background:url(x.webp)}")
            joined = bump.joined_styles("<!-- styles: b.css a.css -->", root)
            self.assertLess(joined.index("b{color:red}"), joined.index("a{background:url(x.webp)}"))
            self.assertNotIn("note", joined)
            self.assertIsNone(bump.joined_styles("<p>none</p>", root))
            with self.assertRaises(FileNotFoundError):   # a sheet that is missing must not go unnoticed
                bump.joined_styles("<!-- styles: gone.css -->", root)

    def test_the_preload_list_follows_the_script_tags(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("a.js", "b.js"):
                (root / name).write_text(name)
            tags = f'<script src="a.js?v={bump.digest(root / "a.js")}"></script>\n<script src="b.js?v={bump.digest(root / "b.js")}" defer></script>'
            new, stale = bump.rewrite("<!-- preload: note -->\n<link rel=\"preload\" href=\"gone.js\" as=\"script\">\n<!-- /preload -->\n" + tags, root)
            self.assertEqual(stale, ["the preload list"])
            self.assertNotIn("gone.js", new)
            self.assertEqual(new.count('rel="preload"'), 2)
            self.assertLess(new.index('href="b.js'), new.index('src="a.js'))
            self.assertEqual(bump.rewrite(new, root), (new, []))
            # A comment that only looks like the start of the list does not take the page between them with it.
            page = "<!-- preload: another note -->\n<p>Today</p>\n" + new
            self.assertEqual(bump.rewrite(page, root), (page, []))

    def test_every_script_on_the_page_is_preloaded(self):
        html = (bump.ROOT / "index.html").read_text(encoding="utf-8")
        scripts = bump.SCRIPT.findall(html)
        self.assertGreater(len(scripts), 30)
        self.assertEqual(html.count(' as="script">'), len(scripts))
        for src in scripts:
            self.assertIn(f'<link rel="preload" href="{src}" as="script">', html[:html.index(f'src="{src}"')])

    def test_index_html_versions_are_current(self):
        html = (bump.ROOT / "index.html").read_text(encoding="utf-8")
        self.assertEqual(bump.rewrite(html)[1], [], "run scripts/bump_asset_versions.py")
        self.assertTrue(bump.joined_styles(html) == (bump.ROOT / "site.css").read_text(encoding="utf-8"), "site.css is old: run scripts/bump_asset_versions.py")


if __name__ == "__main__":
    unittest.main()
