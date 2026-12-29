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

    def test_tsc_compiler_operands_and_presets(self):
        from unittest.mock import patch

        base = {"tool": "tsc"}
        with self.assertRaisesRegex(ValueError, "one-shot"):
            prepare_tool(dict(base, example="tsc -w demo.ts"), "compact")
        resources = (self.wasm.read_bytes(), "compiler notices")
        with (
            patch("py2page.wasi_ports.published_command", return_value=resources),
            patch("py2page.wasi_ports.check_interface"),
        ):
            plain = "tsc --strict false --outDir public -t es2022 demo.ts"
            emit = plain.replace("demo.ts", "--declaration --sourceMap demo.ts")
            app = prepare_tool(dict(base, example=[plain, emit]), "compact")
            first, second = app.spec["tasks"]
            self.assertEqual([first["title"], second["title"]], ["Standard", "Type declarations"])
            flag, folder, target, source = first["fields"]
            self.assertEqual((flag["kind"], flag["value"]), ("select", "false"))
            self.assertEqual((folder["kind"], folder["value"]), ("output", "public"))
            self.assertIn("es2022", target["choices"])
            self.assertEqual((source["kind"], source["value"]), ("file", "demo.ts"))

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

    def test_short_configuration_options_follow_sample_evidence(self):
        config = self.root / "config.json"
        source = self.root / "card.css"
        for p in (config, source):
            p.write_text("{}")
        task = self.plan("convert -c config.json card.css", sample=[config, source])
        a, b = task.spec["fields"]
        self.assertEqual(
            (a["flag"], a["kind"], a["sample"], b["sample"]),
            ("-c", "file", config.name, source.name),
        )
        task = self.plan("convert -f config.json list", sample=[config])
        self.assertEqual(task.spec["fields"][0]["sample"], config.name)
        # e.g. js-yaml -c config.json uses -c as a switch.
        task = self.plan("convert -c config.json", sample=[config])
        self.assertEqual([x["kind"] for x in task.spec["fields"]], ["bool", "file"])
        task = self.plan("convert -f config.json", "convert -f", sample=[config])
        self.assertEqual(task.spec["tasks"][0]["fields"][0]["kind"], "bool")

    def test_folder_options_and_numeric_bounds_stay_together(self):
        folder = self.root / "data"
        folder.mkdir()
        (folder / "cover.json").write_text("{}")
        task = self.plan("convert --temp-dir data --min-lines 6", sample=[folder])
        f, d, n = task.spec["fields"]
        self.assertEqual((f["mount"], d["flag"], d["kind"]), ("data", "--temp-dir", "literal"))
        self.assertEqual((n["kind"], n["min"]), ("number", 0))

    def test_named_conversion_destination_needs_strong_evidence(self):
        from py2page.wasi import plan_tasks

        source = self.root / "card.html"
        source.write_text("test")

        def field(cmd, dest, samples):
            item = {"command": f"{cmd} card.html {dest}"}
            return plan_tasks(dict(sample=samples), [item], cmd, [], [])[0]["fields"][1]["kind"]

        self.assertEqual(field("html-pdf", "card.pdf", [source]), "output")
        self.assertEqual(field("compare", "card.pdf", [source]), "file")
        self.assertEqual(field("html-pdf", "other.pdf", [source]), "file")
        self.assertEqual(field("html-pdf", "card.pdf", [source, self.root / "card.pdf"]), "file")

    def test_saved_usage_requires_consistent_positional_evidence(self):
        def kinds(usage, command, samples=()):
            self.help.write_text(usage)
            app = self.plan(command, help_file=self.help, sample=list(samples))
            return [f["kind"] for f in app.spec["fields"]]

        many = "Usage:\n  convert [options] INPUT... OUTPUT_FILE\n  convert --serve INPUT...\n"
        self.assertEqual(kinds(many, "convert a.csv b.csv result.html"), ["file", "file", "output"])
        one = "Usage: convert tidy [FLAGS] <input> <out>\n"
        self.assertEqual(kinds(one, "convert tidy a.xml b.csv"), ["literal", "file", "output"])
        self.assertEqual(kinds(one, "convert scan a.xml b.csv")[-1], "file")
        self.assertEqual(kinds(many + "  convert INPUT OTHER\n", "convert a.csv b.csv")[-1], "file")
        self.assertEqual(kinds("Usage: convert SRC [DEST]", "convert a.dat b.csv")[-1], "file")
        self.assertEqual(kinds("Usage: other INPUT DEST", "convert a.dat b.csv")[-1], "file")
        sample = self.root / "b.csv"
        sample.write_text("value\n6\n")
        self.assertEqual(kinds(many, "convert a.csv b.csv", [sample])[-1], "file")

    def test_qualified_output_and_matching_input(self):
        from py2page.inference import bindings, flag_parts

        def kinds(argv):
            options, lookup = next(
                bindings("tool", [dict(command="tool " + argv)], [], {"main.js"}, False, [])
            )
            return [
                field["kind"] for opt in options for field in flag_parts(opt, lookup[opt["flag"]])
            ]

        self.assertEqual(kinds("--js main.js --js_output_file bundle.js"), ["file", "output"])
        self.assertEqual(kinds("--format-output-path=report.json"), ["output"])
        self.assertEqual(kinds("--format-output-path main.js"), ["file"])

    def test_compiled_release_defaults_and_saved_help(self):
        from dataclasses import replace

        from py2page.wasi_ports import WASI_PORTS, read_resource

        source = self.root / "west coast.csv"
        source.write_text("fruit,quantity\napple,1\n")
        cfg = dict(tool="csvtotable", sample=[source])
        app = prepare_tool(cfg, "compact")
        first, last = app.spec["fields"]
        self.assertEqual((first["sample"], last["kind"]), (source.name, "output"))
        self.assertEqual(app.spec["engine"]["abi"], "wasi_snapshot_preview1")
        self.assertFalse(app.spec["warnings"])
        page = prepare_tool(
            dict(cfg, language="zh", example='csvtotable --theme nord "west coast.csv" table.html'),
            "compact",
        )
        theme, upload, _dest = page.spec["fields"]
        self.assertEqual((theme["label"], theme["kind"]), ("主题", "select"))
        self.assertIn("solarized", theme["choices"])
        self.assertNotIn("group", theme)
        self.assertLess(upload["priority"], theme.get("priority", 1))
        port = WASI_PORTS["csvtotable"]
        self.assertEqual(app.spec["engine"]["sha256"], port.wasm)
        self.assertEqual(app.spec["engine"]["sourceSha256"], port.source_sha256)
        with self.assertRaisesRegex(ValueError, "checksum"):
            read_resource("csvtotable", replace(port, help="0" * 64), "help")
        with self.assertRaisesRegex(ValueError, "server"):
            prepare_tool(dict(cfg, example="csvtotable --serve input.csv"), "compact")
        with self.assertRaisesRegex(ValueError, "Git filters"):
            prepare_tool(dict(tool="nb-clean", example="nb-clean add-filter"), "compact")

    def test_colon_file_options_preserve_spelling(self):
        samples = []
        for name in ["fruit.xml", "fruit.xsl"]:
            path = self.root / name
            path.write_text("<grove/>")
            samples.append(path)
        app = self.plan("convert -s:fruit.xml -xsl:fruit.xsl -o:result.txt", sample=samples)
        fields = app.spec["fields"]
        self.assertEqual(
            [(f["flag"], f["kind"], f["join"]) for f in fields],
            [("-s", "file", ":"), ("-xsl", "file", ":"), ("-o", "output", ":")],
        )
        self.assertEqual(fields[1]["sample"], "fruit.xsl")
        code = self.plan("convert -c:v libx264")
        self.assertIn("-c:v", [f.get("flag") for f in code.spec["fields"]])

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

    def test_config_and_sibling_tree_preserve_the_directory(self):
        config = self.root / "project.json"
        config.write_text('{"include":["src/*.ts"]}')
        contents = self.root / "src"
        contents.mkdir()
        (contents / "page.ts").write_text("export const answer = 42")
        app = self.plan("convert project.json", sample=[config, contents])
        field, named = app.spec["fields"]
        self.assertEqual(named["sample"], "project.json")
        self.assertEqual(field["tree"], ["src/page.ts"])
        self.assertEqual((field["mount"], field["strip"]), ("src", "src/"))
        single = self.plan("convert .", sample=[contents])
        self.assertEqual(single.spec["fields"][0]["mount"], "")

    def test_named_directory_and_sibling_sources_share_a_project_root(self):
        reports = self.root / "reports"
        reports.mkdir()
        (reports / "stats.json").write_text("{}")
        script = self.root / "calc.js"
        script.write_text("console.log(900)")
        for spelling in ("--temp-directory=reports", "reports"):
            app = self.plan(f"convert {spelling}", sample=[reports, script])
            folder = app.spec["fields"][0]
            self.assertEqual(folder["projectFolder"], "reports")
            self.assertEqual(folder["tree"], ["calc.js", "reports/stats.json"])
            self.assertEqual((folder["mount"], folder["strip"]), ("", ""))
            self.assertEqual(folder["value"], "reports")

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

    def test_lexical_token_limits_require_counts(self):
        page = self.plan("convert text.txt --min-tokens 7 --max-tokens=300")
        fields = [f for f in page.spec["fields"] if "tokens" in f["key"]]
        self.assertEqual([f["kind"] for f in fields], ["number", "number"])
        self.assertEqual([f["min"] for f in fields], [0, 0])
        project = self.plan("convert . --min-tokens 40")
        field = next(f for f in project.spec["fields"] if f["key"] == "--min-tokens")
        self.assertEqual((field["kind"], field["min"]), ("number", 0))
        self.help.write_text("Options:\n  -k, --min-tokens int  Minimum tokens\n")
        declared = self.plan("convert . -k 12", help_file=self.help)
        limits = [f for f in declared.spec["fields"] if f["kind"] == "number"]
        self.assertEqual(len(limits), 1)
        with self.assertRaisesRegex(ValueError, "sensitive"):
            self.plan("convert . -k secret", help_file=self.help)
        for arg in (
            "--token 123",
            "--max-tokens bad",
            "--min-tokens",
            "--auth-token=1",
            "--min-tokens=abc",
            "--max-tokens=0123456789123456",
        ):
            with self.subTest(arg=arg), self.assertRaisesRegex(ValueError, "sensitive"):
                self.plan("convert text.txt " + arg)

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
