"""Named demos use separate public fixtures and the ordinary build path."""

import io
import json
import tempfile
import tomllib
import unittest
import zipfile
from contextlib import ExitStack, redirect_stdout
from importlib.resources import files
from pathlib import Path
from unittest.mock import patch

from py2page import recipes
from py2page.cli import main, parser, settings


class RecipeTests(unittest.TestCase):
    def invoke(self, *argv, code=0):
        output = io.StringIO()
        with redirect_stdout(output), patch("py2page.packages.urlopen", side_effect=AssertionError):
            self.assertEqual(main(["demo", *argv, "--json"]), code, output.getvalue())
        return json.loads(output.getvalue())

    def test_list_and_unambiguous_key(self):
        result = self.invoke("--list", "pysubs2")
        self.assertEqual([item["id"] for item in result], ["python-pysubs2"])
        self.assertEqual(self.invoke("--list", "not-a-real-example-yet"), [])
        self.assertIn("npm-json5", self.invoke("json5", code=2)["error"])
        self.assertIn("No example", self.invoke("../foo", code=2)["error"])
        self.assertIn("--js-codegen", self.invoke("pug-cli", code=2)["error"])
        self.assertIn("does not need", self.invoke("pysubs2", "--js-codegen", code=2)["error"])
        self.assertIn("Build options", self.invoke("--list", "--verify", code=2)["error"])

    def test_no_overwrite_and_no_build_on_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "Example app"
            self.invoke("pysubs2", "--export", str(dest))
            self.assertIn(b"-->", (dest / "samples/demo.srt").read_bytes())
            config = dest / "page.toml"
            self.assertEqual(tomllib.loads(config.read_text())["sample"], ["samples/demo.srt"])
            config.write_text("my work")
            self.invoke("python-pysubs2", "--export", str(dest), code=2)
            self.assertEqual(config.read_text(), "my work")

    def test_generated_project_is_an_ordinary_build(self):
        cli = parser()
        with ExitStack() as stack:
            args = cli.parse_args(["demo", "pyflakes", "--verify", "--compact", "--language", "zh"])
            build = recipes.select(args, cli, stack)
            cfg = settings(build)
            self.assertEqual(build.command, "build")
            self.assertEqual(build.exit_code, 1)
            self.assertTrue(build.expect_file)
            self.assertEqual(cfg["language"], "zh")
            self.assertEqual(cfg["mode"], "compact")
            self.assertTrue(cfg["example"].startswith("pyflakes "))
            self.assertTrue(cfg["sample"][0].is_file())
            custom = cli.parse_args(["demo", "pyflakes", "--verify", "-i", "good.py"])
            replacement = recipes.select(custom, cli, stack)
            self.assertEqual(replacement.exit_code, 0)
            self.assertIsNone(replacement.expect_file)
        self.assertFalse(build.config.exists())

    def test_catalog_and_recipes_agree(self):
        with (
            files("py2page.examples").joinpath("starters.zip").open("rb") as data,
            zipfile.ZipFile(data) as archive,
        ):
            rows = json.loads(archive.read("index.json"))
            ids = {r["id"] for r in rows}
            self.assertEqual(len(ids), len(rows))
            self.assertEqual(ids, {n.split("/")[0] for n in archive.namelist() if "/" in n})
            for row in rows:
                project = recipes.prepare(archive, row)
                cfg = tomllib.loads(project["page.toml"].decode())
                self.assertTrue({"npm", "package", "tool"} & cfg.keys())
                self.assertEqual(cfg["example"], row["command"])
                self.assertEqual(cfg.get("js_codegen", False), row.get("jsCodegen", False))
                for sample in cfg.get("sample", []):
                    self.assertTrue(
                        any(p == sample or p.startswith(sample + "/") for p in project), sample
                    )

    def test_archive_member_cannot_escape(self):
        with zipfile.ZipFile(io.BytesIO(), "w") as archive:
            archive.writestr("python-demo/page.toml", "package='demo'")
            archive.writestr("python-demo/samples/../private", "bad")
            with self.assertRaises(ValueError):
                recipes.prepare(archive, {"id": "python-demo"})
