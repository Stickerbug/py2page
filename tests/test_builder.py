"""Fast checks for the boundaries between source, command, files and HTML."""

import io
import json
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from py2page.analyze import analyze, make_fields, safe_path
from py2page.build import explicit_files, render
from py2page.cli import main, parser, settings
from py2page.packages import validate_archive


class BuilderTests(unittest.TestCase):
    @patch(
        "py2page.build.runtime",
        return_value={"pyodide-lock.json": b'{"info":{"python":"3.14.2"},"packages":{}}'},
    )
    @patch("py2page.cli.webbrowser.open", return_value=False)
    def test_demo_from_package(self, browser, runtime):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "my demo.html"
            for launch in (False, True):
                with redirect_stdout(io.StringIO()) as log:
                    command = ["demo", "--json", "-o", str(out)]
                    self.assertEqual(main(command + (["--open"] if launch else [])), 0)
                spec = json.loads(log.getvalue())
                self.assertTrue(spec["autorun"])
                self.assertEqual(spec["sources"], ["palette.py"])
                self.assertEqual(out.stat().st_size, spec["bytes"])
                if launch:
                    browser.assert_called_once_with(out.resolve().as_uri())
                    self.assertFalse(spec["opened"])
                else:
                    browser.assert_not_called()

    def test_static_only(self):
        info = analyze(
            b"""
raise RuntimeError('must not execute')
parser.add_argument("input")
parser.add_argument("--scale", type=float, default=0.5)
parser.add_argument("--mode", choices=["fast","full"])
parser.add_argument("--copy", action="store_true")
""",
            local=True,
        )
        fields = make_fields(info, [], {}, {}, local=True)
        self.assertEqual([f["kind"] for f in fields], ["file", "number", "select", "bool"])
        self.assertEqual(fields[1]["value"], "0.5")
        self.assertTrue(fields[0]["required"])

    def test_example_binding(self):
        info = analyze(b"", local=True)
        fields = make_fields(
            info, ["--delay=-1.5s", "in.srt", "-o", "out.vtt"], {"in.srt": "bytes"}, {}, local=True
        )
        self.assertEqual([f["kind"] for f in fields], ["number", "file", "output"])
        self.assertEqual((fields[0]["unit"], fields[0]["value"]), ("s", "-1.5"))
        self.assertTrue(fields[0]["join"])

    def test_private_files_and_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text("PRIVATE")
            with self.assertRaises(ValueError):
                explicit_files([path])
            cfg = Path(tmp) / "app.toml"
            cfg.write_text('sample = "../secret.txt"')
            with self.assertRaises(ValueError):
                settings(parser().parse_args(["build", "-c", str(cfg)]))
        for path in ("../x", "/x", "a\\b", "C:/x"):
            with self.assertRaises(ValueError):
                safe_path(path)
            with zipfile.ZipFile(io.BytesIO(), "w") as z:
                z.writestr(path, "contents")
                with self.assertRaises(ValueError):
                    validate_archive(z)

    def test_no_markup_interpolation(self):
        page = render({"title": "</script><script>oops()"}, {}, {}, {}, {})
        self.assertNotIn("<script>oops()", page)
        self.assertIn(r"\u003c/script>", page)
        self.assertIn("connect-src 'none'", page)


if __name__ == "__main__":
    unittest.main()
