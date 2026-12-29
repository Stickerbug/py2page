"""Offline planning tests. Only the browser suite executes the commands."""

import json
import tempfile
import unittest
from pathlib import Path

from py2page.engines import prepare_tool


class InferenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.wasm = self.root / "convert.wasm"
        self.wasm.write_bytes(b"\0asm\1\0\0\0")
        self.help = self.root / "help.txt"
        self.help.write_text(
            """Flags:
  -a, --alpha        use alpha
  -b, --brief        brief
  -n, --limit uint   item count
  --quality float    quality
  -o, --output-format string  export [json|csv]
  --key string       API key
"""
        )

    def plan(self, *commands, **config):
        if commands:
            config["example"] = list(commands)
        return prepare_tool({"wasm": self.wasm, **config}, "compact")

    def test_output_format_presets_keep_query_and_share_source(self):
        result = self.plan("convert -o=json -I=2 .products data.yaml", "convert -o=csv . data.yaml")
        first, second = result.spec["tasks"]
        self.assertEqual((first["title"], second["title"]), ("JSON", "CSV"))
        self.assertEqual(second["stdout"], "output.csv")
        fmt, indent, query, file = first["fields"]
        self.assertTrue(fmt["fixed"] and fmt["join"])
        self.assertEqual((indent["kind"], query["kind"], file["kind"]), ("number", "text", "file"))
        self.assertEqual(file["share"], second["fields"][-1]["share"])
        self.assertLess(file["priority"], query["priority"])
        self.assertEqual(second["fields"][1]["concept"], "query")
        self.assertIn("option arity", " ".join(result.spec["warnings"]))

    def test_implicit_working_directory_for_sibling_samples(self):
        files = []
        for name in ("main.js", "lib.js"):
            path = self.root / name
            path.write_text("export default 42")
            files.append(path)
        app = self.plan("convert main.js", sample=files)
        folder, main = app.spec["fields"]
        self.assertTrue(folder["implicit"])
        self.assertEqual(folder["tree"], ["lib.js"])
        self.assertEqual(main["sample"], "main.js")
        app = self.plan("convert", sample=files, stdin=False)
        self.assertEqual(app.spec["fields"][0]["tree"], ["lib.js", "main.js"])

    def test_named_directory_option_preserves_spelling_and_output_role(self):
        pages = self.root / "pages"
        pages.mkdir()
        (pages / "index.md").write_text("Hello")
        for spelling in ("--input=pages", "--input ./pages/", "--src pages"):
            app = self.plan(f"convert {spelling} --output=site", sample=[pages])
            folder, source, target = app.spec["fields"]
            self.assertTrue(folder["implicit"])
            self.assertEqual(folder["mount"], "pages")
            self.assertEqual(folder["tree"], ["pages/index.md"])
            self.assertEqual(source["kind"], "literal")
            self.assertEqual(bool(source.get("join")), "=" in spelling)
            self.assertEqual(target["kind"], "output")
        with self.assertRaisesRegex(ValueError, "one input folder"):
            self.plan("convert --input=pages pages", sample=[pages])
        with self.assertRaisesRegex(ValueError, "relative"):
            self.plan("convert --input=../pages/ --output out")

    def test_named_paths_require_explicit_samples(self):
        data = self.root / "input.bin"
        data.write_bytes(b"not public")
        app = self.plan("convert -o result.json ./input.bin")
        self.assertFalse(app.samples["files"])
        self.assertEqual([f["kind"] for f in app.spec["fields"]], ["output", "file"])
        self.assertTrue(app.spec["fields"][1]["relative"])
        app = self.plan("convert -o result.json input.bin", sample=[data], stdin=True)
        self.assertEqual(app.spec["fields"][0]["kind"], "stdin")
        self.assertEqual(list(app.samples["files"]), ["input.bin"])
        self.assertNotIn("not public", json.dumps(app.spec))
        with self.assertRaisesRegex(ValueError, "Match --sample"):
            self.plan("convert another.bin", sample=[data])

    def test_destination_binding_respects_declared_switches(self):
        spec = self.plan("convert theme.css -F out.css", fields={"-F": {"kind": "output"}}).spec
        self.assertEqual([f["kind"] for f in spec["fields"]], ["file", "output"])
        self.assertEqual(spec["fields"][-1]["value"], "out.css")
        with self.assertRaisesRegex(ValueError, "no filename operand"):
            self.plan(
                "convert theme.css -b", help_file=self.help, fields={"-b": {"kind": "output"}}
            )
        with self.assertRaisesRegex(ValueError, "no filename operand"):
            self.plan("convert theme.css --force", fields={"--force": {"kind": "output"}})

    def test_strict_help_and_original_spelling(self):
        result = self.plan("convert -abn5 --quality=0.8 -o=csv -- data.json", help_file=self.help)
        a, b, n, q, fmt, end, src = result.spec["fields"]
        self.assertEqual(len({p["cluster"] for p in (a, b, n)}), 1)
        self.assertTrue(n["attached"])
        self.assertEqual((n["step"], n["min"], q["step"]), (1, 0, "any"))
        self.assertEqual((fmt["kind"], fmt["choices"]), ("select", ["json", "csv"]))
        self.assertEqual((fmt["flag"], fmt["longFlag"]), ("-o", "--output-format"))
        self.assertEqual(end["value"], "--")
        self.assertEqual(src["path"], "data.json")
        with self.assertRaisesRegex(ValueError, "Unsupported option"):
            self.plan("convert --unknown", help_file=self.help)

    def test_overrides_and_switch_evidence(self):
        app = self.plan(
            examples=[
                dict(name="Plain", command="convert --brief hello.world", stdout="page.txt"),
                dict(name="Full", command="convert hello.world --brief"),
            ],
            fields={"arg1": dict(label="Message", kind="text"), "--brief": dict(advanced=True)},
        )
        first, last = app.spec["tasks"]
        self.assertEqual((first["title"], first["stdout"]), ("Plain", "page.txt"))
        self.assertEqual(first["fields"][-1]["label"], "Message")
        self.assertEqual(last["fields"][-1]["kind"], "bool")
        self.assertTrue(first["fields"][1]["advanced"])
        with self.assertRaisesRegex(ValueError, "Unknown fields"):
            self.plan("convert data.txt", fields={"arg2": {}})

    def test_unsafe_or_ambiguous_examples(self):
        for cmd in (
            "wrong data.json",
            "convert data.json | cat",
            "convert --password=p",
            "convert ../data.json",
            "convert /home/user/data.txt",
            "convert -o ../data.txt x",
            "convert data.json data.json",
        ):
            with self.subTest(cmd=cmd), self.assertRaises(ValueError):
                self.plan(cmd)
        with self.assertRaisesRegex(ValueError, "sensitive"):
            self.plan("convert --key private", help_file=self.help)
