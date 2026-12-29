"""Local tests. No external binaries, network, or installed toolchains."""

import json
import tempfile
import unittest
from pathlib import Path

from py2page.catalog import render_catalog
from py2page.cli import parser, plan
from py2page.engines import prepare_tool
from py2page.helptext import from_file, from_help

HELP = """
Usage: demo [options]
Flags:
  -a, --all          search all
  -b, --brief        brief
  -f, --file=PATH    open a file
      --[no-]color[=<WHEN>] show colored output
      --token string   </script><script>bad()</script>
      --arg name value  bind a variable
      --kind <KIND>
          [possible values: txt, csv, md]
"""


class HelpTests(unittest.TestCase):
    def test_aliases_clusters_terminator_and_redaction(self):
        cmd = "demo list -abf in.txt --color --token=PRIVATE --arg key 'two words' -- -a"
        spec = from_help(HELP, "demo list", [cmd])
        form = spec["tasks"][0]["parts"]
        self.assertEqual([p.get("flag") for p in form[:3]], ["--all", "--brief", "--file"])
        self.assertEqual(len({p["cluster"] for p in form[:3]}), 1)
        self.assertEqual(form[2]["values"], ["in.txt"])
        self.assertEqual(form[3]["values"], [])
        self.assertEqual(form[4]["values"], [""])
        self.assertEqual(form[5]["values"], ["key", "two words"])
        self.assertEqual(form[-2]["literal"], "--")
        self.assertEqual(form[-1]["value"], "-a")
        options = {o["flag"]: o for o in spec["options"]}
        self.assertEqual(options["--no-color"]["arity"], 0)
        self.assertEqual(options["--kind"]["suggestions"], ["txt", "csv", "md"])
        page = render_catalog(spec)
        self.assertNotIn("PRIVATE", page)
        self.assertNotIn("<script>bad()", page)

    def test_indent_and_prose(self):
        sample = """    -., --hidden
        --fake should never become a declaration
    -f FILE, --file=FILE
"""
        self.assertEqual(len(from_help(sample, "search")["options"]), 2)
        text = "  -a,  --all      all\n       --limit=N   max\n"
        self.assertEqual(len(from_help(text, "fetch")["options"]), 2)
        columns = "  -x ARG     --example=ARG\n             --toc[=true|false], --table-of-contents[=true|false]"
        self.assertEqual(len(from_help(columns, "convert", ["convert --toc"])["options"]), 2)

    def test_multiple_saved_scopes(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder) / "help.txt"
            more = Path(folder) / "more.txt"
            base.write_text("Usage: mux [input -i infile]...\n-c[:<stream>] <codec>  pick codec")
            more.write_text("  -rate   <float>    E..V..  quality\n  -i   other")
            args = parser().parse_args(
                [
                    "commands",
                    "--help-file",
                    str(base),
                    "--help-file",
                    str(more),
                    "--program",
                    "mux",
                    "-e",
                    "mux -i a -c:v example -rate 23 b",
                ]
            )
            spec = from_file(args)
            self.assertEqual(spec["inspection"]["ambiguous"], ["-i"])
            parts = spec["tasks"][0]["parts"]
            self.assertEqual(parts[1]["spelling"], "-c:v")
            self.assertEqual(parts[2]["values"], ["23"])

    def test_unknown_options_are_not_invented(self):
        with self.assertRaisesRegex(ValueError, "Unsupported option"):
            from_help("-c <codec>  codec\n-rate <n>  quality", "mux", ["mux -crf 5"])
        with self.assertRaisesRegex(ValueError, "expects"):
            from_help(HELP, "demo", ["demo --arg key"])
        with self.assertRaises(ValueError):
            from_help(HELP, "../file")


class EngineTests(unittest.TestCase):
    def test_examples_and_unsupported_modes(self):
        for cmd in ("jq", "ruff", "esbuild"):
            spec = prepare_tool({"tool": cmd}, "compact").spec
            self.assertNotIn("python", spec)
            self.assertGreaterEqual(len(spec["tasks"]), 2)
            self.assertEqual(len(spec["engine"]["sha256"]), 64)
        for config in (
            {"tool": "esbuild", "example": ["esbuild --serve=9000"]},
            {"tool": "ruff", "example": ["ruff check --fix -"]},
            {"tool": "jq", "example": ["jq . input.json other.json"]},
            {"tool": "jq", "example": ["jq . ../input.json"]},
            {"tool": "ruff", "example": ["ruff format folder"]},
            {"tool": "esbuild", "example": ["esbuild app.ts --outfile=app.ts"]},
            {"tool": "esbuild", "example": ["esbuild --outfile=app.js"]},
            {"tool": "esbuild", "example": ["esbuild app.ts --loader=css"]},
            {"tool": "jq", "package": "other"},
            {"tool": "ruff", "example": ["ruff format --line-length 500 -"]},
        ):
            with self.assertRaises(ValueError):
                prepare_tool(config, "offline")
        with self.assertRaises(ValueError):
            prepare_tool({"tool": "jq"}, "lite")

    def test_search_profile_and_positional_patterns(self):
        spec = prepare_tool({"tool": "rg"}, "compact").spec
        self.assertEqual(
            [t["entry"]["preview"] for t in spec["tasks"]], ["lines", "paths", "counts"]
        )
        self.assertTrue(spec["workspace"] and spec["autorun"])
        for task in spec["tasks"]:
            query = next(f for f in task["fields"] if f.get("query"))
            self.assertFalse(query.get("advanced") or query.get("fixed"))
        for pattern in (".", "docs/", "--help", "@files"):
            cfg = {"tool": "rg", "example": [f"rg -in -- {pattern} src"]}
            spec = prepare_tool(cfg, "compact").spec
            self.assertFalse(spec["autorun"])
            self.assertEqual(next(f["value"] for f in spec["fields"] if f.get("query")), pattern)
            self.assertEqual(spec["fields"][-1]["mount"], "src")
        for arg in ("--pre cat", "-P", "-j4", "--mmap", "--engine=pcre2"):
            with self.subTest(arg=arg), self.assertRaises(ValueError):
                prepare_tool({"tool": "rg", "example": [f"rg {arg} needle ."]}, "offline")

    def test_wasi_virtual_paths_and_multiple_samples(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            wasm = root / "test.wasm"
            wasm.write_bytes(b"\0asm\1\0\0\0")
            samples = [root / "a.bin", root / "b.bin"]
            for sample in samples:
                sample.write_bytes(b"\0\xff")
            base = {"wasm": wasm, "sample": samples}
            app = prepare_tool({**base, "directory": "virtual", "stdin": True}, "compact")
            self.assertEqual(set(app.samples["files"]), {"a.bin", "b.bin"})
            self.assertEqual([f["kind"] for f in app.spec["fields"]], ["stdin", "folder"])
            self.assertNotIn(str(root), json.dumps(app.spec))
            for folder in ("../", "x/../y/", "/root", "C:\\tmp", "dir//name"):
                with self.subTest(folder=folder), self.assertRaises(ValueError):
                    prepare_tool({**base, "directory": folder}, "compact")
            for commands in (["test"], ["test src/ @files"]):
                with self.subTest(commands=commands), self.assertRaises(ValueError):
                    prepare_tool({**base, "example": commands}, "compact")
            nested = root / "docs" / "index"
            nested.mkdir(parents=True)
            (nested / "page.md").write_bytes(b"Hello")
            app = prepare_tool(
                {
                    "wasm": wasm,
                    "sample": [root / "docs", samples[0]],
                    "example": ["test docs", "test a.bin", "test"],
                },
                "compact",
            )
            folder, file, editor = [t["fields"][0] for t in app.spec["tasks"]]
            self.assertEqual(folder["tree"], ["docs/index/page.md"])
            self.assertEqual(folder["strip"], "docs/")
            self.assertEqual(folder["mount"], "docs")
            self.assertEqual(file["sample"], "a.bin")
            self.assertEqual(editor["kind"], "stdin")

    def test_wasi_is_not_executed_and_sample_not_in_json(self):
        with tempfile.TemporaryDirectory() as temp:
            wasm = Path(temp) / "local.wasm"
            wasm.write_bytes(b"\0asm\1\0\0\0")
            help_file = Path(temp) / "help.txt"
            help_file.write_text("  -i,  --indent uint    indent size")
            sample = Path(temp) / "sample.txt"
            sample.write_text("private-sample-contents")
            params = [
                "check",
                "--wasm",
                str(wasm),
                "--help-file",
                str(help_file),
                "-e",
                "local -i 2",
                "-s",
                str(sample),
            ]
            apps, _, spec = plan(parser().parse_args(params))
            self.assertFalse(spec["autorun"])
            self.assertEqual(spec["fields"][1]["kind"], "number")
            self.assertNotIn("private-sample-contents", json.dumps(spec))
            self.assertEqual(apps[0].samples["stdin"], sample.read_text())
            wasm.write_bytes(b"not wasm")
            with self.assertRaisesRegex(ValueError, "core"):
                plan(parser().parse_args(params))
