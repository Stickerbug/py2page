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

    def test_ocr_models_and_fields(self):
        spec = app(
            "tesseract", "tesseract picture.png out -l chi_sim+eng --psm 6 pdf", language="zh"
        ).spec
        models = spec["engine"]["models"]
        self.assertEqual(list(models), ["chi_sim", "eng"])
        self.assertTrue(all(len(v) == 64 for v in models.values()))
        self.assertEqual(spec["stdout"], "out.pdf")
        fields = {item["key"]: item for item in spec["fields"]}
        self.assertEqual(fields["-l"]["optionLabels"]["chi_sim+eng"], "简体中文 + 英语")
        self.assertEqual(fields["--psm"]["value"], "6")
        self.assertEqual(fields["format"]["value"], "pdf")
        self.assertTrue(app("tesseract").spec["autorun"])
        self.assertEqual(app("tesseract", "tesseract in.jpg out makebox").spec["stdout"], "out.box")
        multi = app("tesseract", "tesseract in.jpg out -l jpn", "tesseract receipt.png text").spec
        self.assertEqual(set(multi["engine"]["models"]), {"eng", "jpn"})

    def test_ocr_rejects_unsafe_or_unavailable_modes(self):
        for bad in ["-l ../eng", "-l osd", "-l eng+", "--psm 0", "--tessdata-dir /tmp", "pdf txt"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                app("tesseract", "tesseract in.jpg out " + bad)
        with self.assertRaisesRegex(ValueError, "four"):
            app("tesseract", ocr_languages=["eng", "deu", "jpn", "ita", "ara"])
        with self.assertRaisesRegex(ValueError, "simple"):
            app("tesseract", "tesseract photo.jpg dir/result")
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            app("sqlite3", ocr_languages=["eng"])

    def test_document_engines_bind_input_and_output_flags(self):
        diagram = app("mmdc", "mmdc --input=plan.mmd -o out/plan.svg --width 640 -t dark")
        spec = diagram.spec
        self.assertTrue(spec["entry"]["pairedStreams"])
        self.assertEqual(spec["stdout"], "out/plan.svg")
        self.assertEqual(
            [f["kind"] for f in spec["fields"]], ["file", "output", "number", "select"]
        )
        self.assertTrue(spec["fields"][0]["join"])
        self.assertEqual(spec["fields"][-1]["value"], "dark")
        self.assertEqual(
            app("tailwindcss", "tailwindcss -i theme.css --output=site.css").spec["stdout"],
            "site.css",
        )
        self.assertIn("审核", app("mmdc", language="zh").spec["fields"][0]["value"])
        for tool, args in [
            ("mmdc", "-i a.mmd -o ../x.svg"),
            ("mmdc", "-i a.mmd -o file.pdf"),
            ("mmdc", "-i a.mmd --width 4097"),
            ("mmdc", "-i a.mmd -t bogus"),
            ("mmdc", "-i file.txt -i foo.txt"),
            ("mmdc", "-i file.png"),
            ("tailwindcss", "-i a.css -o a.css"),
            ("tailwindcss", "--minify -i a.css"),
            ("tailwindcss", "-i a.css b.css"),
            ("tailwindcss", "-i style.css -o no.html"),
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                app(tool, tool + " " + args)

    def test_biome_preserves_the_source_type_and_output_path(self):
        default = app("biome")
        self.assertTrue(default.spec["autorun"])
        self.assertEqual(
            [task["stdout"] for task in default.spec["tasks"]], ["sample.ts", "diagnostics.json"]
        )
        path = next(f for f in default.spec["fields"] if f.get("flag") == "--stdin-file-path")
        self.assertTrue(path["fixed"])
        spec = app("biome", "biome format --indent-width=24 --write src/places.tsx").spec
        self.assertEqual(spec["entry"]["filename"], "src/places.tsx")
        self.assertEqual(spec["stdout"], "places.tsx")
        self.assertEqual(spec["fields"][-1]["accept"], ".tsx")
        self.assertEqual(app("biome", "biome lint file.json").spec["stdout"], "diagnostics.json")
        for command in (
            "format file.ts",
            "lint file.py",
            "format --write --stdin-file-path=main.js",
            "format --write --indent-width=25 main.js",
            "lint --write file.js",
            "format --stdin-file-path=../x.ts",
            "format --write a.ts b.ts",
        ):
            with self.subTest(command=command), self.assertRaises(ValueError):
                app("biome", "biome " + command)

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
