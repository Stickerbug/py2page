"""Verify local gallery discovery stays limited to recorded, tested pages."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from tools.package_gallery import generate, package


class GalleryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        spec = {"name": "app", "language": "en", "title": "My app", "engine": {"package": "lib"}}
        payload = json.dumps({"spec": spec})
        self.page = self.folder / "test.html"
        self.page.write_text(f'<script id="bundle">{payload}</script>', encoding="utf8")
        check = {"offline": True, "requests": 0, "status": "verified"}
        item = {
            "command": "py2page build app.py",
            "file": self.page.name,
            "sha256": hashlib.sha256(self.page.read_bytes()).hexdigest(),
            "bytes": self.page.stat().st_size,
            "verification": {
                **check,
                "tasks": [{**check, "files": [{"sha256": "c" * 64}]}],
            },
        }
        (self.folder / "gallery.json").write_text(json.dumps([item]), encoding="utf8")

    def test_archive_only_includes_listed_pages(self):
        (self.folder / "draft.html").write_text("private", encoding="utf8")
        names = generate(self.folder)
        self.assertEqual(names, ["index.html", "gallery.json", "test.html"])
        page = (self.folder / "index.html").read_text(encoding="utf8")
        self.assertIn('"program":"lib"', page)
        target = self.folder / "examples.zip"
        package(self.folder, names, target)
        with ZipFile(target) as archive:
            self.assertNotIn("draft.html", archive.namelist())
            self.assertEqual(archive.read("test.html"), self.page.read_bytes())
        with self.assertRaises(ValueError):
            package(self.folder, names, target)

    def test_stale_or_unrelated_output_is_rejected(self):
        (self.folder / "index.html").write_text("existing content", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "unrelated"):
            generate(self.folder)
        self.page.write_text("changed", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "differs"):
            generate(self.folder)
