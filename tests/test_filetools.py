"""Check command binding and local sample handling without a browser or downloads."""

import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from py2page.engines import prepare_tool
from py2page.packages import fetch


def app(tool, *examples, **options):
    return prepare_tool({"tool": tool, "example": examples, **options}, "compact")


class FileTools(unittest.TestCase):
    def test_defaults(self):
        for name, tabs in (("magick", 3), ("ffmpeg", 4), ("pandoc", 3), ("sqlite3", 2)):
            with self.subTest(tool=name):
                page = app(name)
                self.assertTrue(page.spec["autorun"])
                self.assertEqual(len(page.spec["tasks"]), tabs)
                self.assertEqual(page.spec["timeout"], 120 if name in ("pandoc", "ffmpeg") else 30)
                for task in page.spec["tasks"]:
                    files = [f for f in task["fields"] if f["kind"] == "file"]
                    self.assertEqual(len(files), 1)
                    self.assertIn(files[0]["sample"], page.samples["files"])

    def test_options_and_task_names(self):
        page = app(
            "magick",
            "magick in.jpg -resize 320x -strip out.webp",
            "magick in.jpg -rotate -90 ccw.png",
        )
        self.assertEqual([task["title"] for task in page.spec["tasks"]], ["WEBP", "PNG"])
        self.assertFalse(page.spec["autorun"])
        self.assertEqual(page.samples["files"], {})
        fields = page.spec["fields"]
        self.assertEqual((fields[1]["value"], fields[1]["suffix"]), ("320", "x"))
        self.assertEqual(fields[-1]["prefix"], "out.")
        page = app(
            "ffmpeg", "ffmpeg -ss 0.4 -i in.mp4 -vf scale=800:-2 -c:v libx264 out.mp4", timeout=48
        )
        self.assertEqual(
            [f.get("flag") for f in page.spec["fields"]], ["-ss", "-i", "-vf", "-c:v", None]
        )
        self.assertEqual(page.spec["timeout"], 48)
        self.assertEqual(
            app("pandoc", "pandoc -f markdown -t docx in.md").spec["stdout"], "converted.docx"
        )
        page = app("sqlite", "sqlite3 -json in.db 'SELECT 1 AS result'")
        self.assertEqual(page.spec["fields"][0]["value"], "json")

    def test_only_explicit_samples_enter_the_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "notes.md"
            sample.write_text("sample-content-here")
            (sample.parent / "extra.md").write_text("unrelated")
            page = app("pandoc", "pandoc doc.md -o doc.html", sample=[sample])
            self.assertEqual(list(page.samples["files"]), ["notes.md"])
            spec = json.dumps(page.spec)
            self.assertNotIn(str(sample.parent), spec)
            self.assertNotIn("sample-content-here", spec)
            self.assertFalse(page.spec["autorun"])
            with self.assertRaisesRegex(ValueError, "matching"):
                app("ffmpeg", "ffmpeg -i video.mp4 -vn sound.wav", sample=[sample])

    def test_rejections(self):
        for example in (
            "magick https://example.invalid/picture.jpg x.png",
            "magick in.png -resize 99999x image.jpg",
            "magick in.jpg -draw foo out.jpg",
            "magick -flip in.jpg out.jpg",
            "magick sample.png sample.png",
            "ffmpeg -i input.mp4 -i other.mp4 result.mp4",
            "ffmpeg -i input.mp4 -vf movie=extra.mp4 result.mp4",
            "ffmpeg -i input.mp4 ../result.mp4",
            "ffmpeg -i input.mp4 frame%d.png",
            "pandoc notes.md --filter cmd -o result.html",
            "pandoc notes.md -o result.pdf",
            "pandoc notes.md -t markdown -o html.docx",
            "sqlite3 db.sqlite .dump",
            "sqlite3 db.sqlite 'DELETE FROM t'",
        ):
            with self.subTest(example=example), self.assertRaises(ValueError):
                app(example.split()[0], example)

    def test_partial_download_retries_but_never_caches_a_mismatch(self):
        def reply(body):
            f = io.BytesIO(body)
            f.headers = {"Content-Length": "4"}
            return f

        url = "https://registry.npmjs.org/dummy.tgz"
        digest = hashlib.sha256(b"file").hexdigest()
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict("os.environ", PY2PAGE_CACHE_ONLY="0"),
            patch("py2page.packages.cache_dir", return_value=Path(temp)),
            patch("py2page.packages.time.sleep"),
            patch("py2page.packages.urlopen") as get,
        ):
            get.side_effect = [reply(b"f"), reply(b"nope")]
            with self.assertRaisesRegex(ValueError, "mismatch"):
                fetch(url, digest)
            self.assertFalse(list(Path(temp).iterdir()))
            get.side_effect = [reply(b"fi"), reply(b"file")]
            self.assertEqual(fetch(url, digest), b"file")
            self.assertEqual(fetch(url, digest), b"file")
            self.assertEqual(get.call_count, 4)
