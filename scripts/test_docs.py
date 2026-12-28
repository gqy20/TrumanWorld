import tempfile
import unittest
from pathlib import Path

from check_docs import check


class DocumentationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "docs").mkdir()
        (self.root / "README.md").write_text(
            '<a href="docs/guide.md#中文标题">guide</a>', encoding="utf8"
        )
        self.guide = self.root / "docs/guide.md"

    def test_tables_images_and_duplicates(self):
        self.guide.write_text(
            "# 中文标题\n# 中文标题\n[again](#中文标题-1)\n"
            "![image](a%20b.png)\n[external](https://example.org)\n"
            "```md\n[example](missing)\n```\n",
            encoding="utf8",
        )
        (self.root / "docs/a b.png").touch()
        self.assertEqual(check(self.root), [])
        self.guide.write_text(
            "# renamed\n\n| target |\n|---|\n| [broken](gone.md) |\n![image](missing.png)",
            encoding="utf8",
        )
        errors = "\n".join(check(self.root))
        for reason in ("unknown anchor", "gone.md", "missing.png"):
            self.assertIn(reason, errors)

    def test_orphan_cycle_is_not_reachable(self):
        self.guide.write_text("# 中文标题", encoding="utf8")
        for a, b in (("a", "b"), ("b", "a")):
            (self.root / f"docs/{a}.md").write_text(f"[link]({b}.md)", encoding="utf8")
        self.assertEqual(sum("unreachable" in error for error in check(self.root)), 2)
