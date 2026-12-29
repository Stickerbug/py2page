"""Offline collection policies, resource sharing and IDs without fetching a runtime."""

import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from py2page.build import Prepared, render_apps
from py2page.cli import parser, plan
from py2page.collection import collect, inputs_for, read_config
from py2page.recipes import projects
from py2page.runtimes import DEFAULT
from py2page.toolbox import Blocks, validate


def core(target=DEFAULT):
    data = dict.fromkeys(target.names, target.python.encode())
    data["pyodide-lock.json"] = json.dumps(
        {"info": {"python": target.python}, "packages": {}}
    ).encode()
    return data


def catalog(page):
    data = page.split('id="bundle">', 1)[1].split("</script>", 1)[0]
    return json.loads(data)["catalog"]


def javascript(tool):
    spec = dict(id=tool, title=tool, engine=dict(abi="javascript"))
    app = dict(assets={"cli": b"program"}, notices={})
    return Prepared(spec, {}, {}, app, {})


class ToolboxTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.script = self.folder / "info.py"
        self.script.write_text("print('never run on the host')", "utf8")

    def test_escapes_json_and_deduplicates_payloads_by_value(self):
        blocks = Blocks()
        evil = "</script><script>alert(1)</script>"
        self.assertEqual(blocks.slot(evil), blocks.slot(evil))
        self.assertNotEqual(blocks.slot("1"), blocks.slot(1))
        self.assertEqual(len(blocks.parts), 3)
        self.assertNotIn(evil, "".join(blocks.parts))
        self.assertIn(r"\u003c/script>", blocks.parts[0])

    @patch("py2page.build.runtime", side_effect=core)
    def test_mixed_slots_reference_the_same_assets(self, runtime):
        apps, _, _ = collect([self.script], "offline")
        apps[0].spec["title"] = "__DATA__</script><script>bad</script>"
        page = render_apps([javascript("js"), *apps, javascript("other")], "offline")
        first, python, last = catalog(page)
        self.assertEqual([p["spec"]["id"] for p in (first, python, last)], ["js", "info", "other"])
        self.assertEqual(first["slots"]["worker"], last["slots"]["worker"])
        self.assertEqual(first["slots"]["assets"], last["slots"]["assets"])
        self.assertNotEqual(first["slots"]["spec"], last["slots"]["spec"])
        self.assertIn("pyodide.mjs", python["slots"]["assets"])
        self.assertNotIn("cli", python["slots"]["assets"])
        policy = re.search(r'Content-Security-Policy" content="([^"]+)"', page)[1]
        self.assertIn("connect-src 'none'", policy)
        self.assertNotIn("'unsafe-eval'", policy)
        self.assertNotIn("</script><script>bad", page)
        self.assertIn("__DATA__", python["spec"]["title"])
        runtime.assert_called_once()

    @patch("py2page.build.runtime", side_effect=core)
    def test_multiple_python_versions_and_duplicate_labels(self, runtime):
        for name, version in (("A", "3.12"), ("a", "3.14"), ("b", "3.12")):
            (self.folder / (name + ".toml")).write_text(
                f'script="info.py"\npython="{version}"\n', "utf8"
            )
        apps, _, _ = collect([self.folder], "offline")
        self.assertEqual(runtime.call_count, 2)
        entries = catalog(render_apps(apps, "offline"))
        self.assertEqual([item["spec"]["id"] for item in entries], ["a", "a-2", "b"])
        one, two, three = [item["slots"]["assets"] for item in entries]
        self.assertEqual(one, three)
        self.assertNotEqual(one, two)
        with self.assertRaisesRegex(ValueError, "one Python version"):
            collect([self.folder], "lite")

    def test_restricted_profiles_cannot_relax_other_commands(self):
        for spec in [
            {"browserApp": "api"},
            {"media": {"links": True}},
            {"engine": {"jsCodegen": True}},
        ]:
            with self.subTest(spec=spec), self.assertRaisesRegex(ValueError, "standalone|own page"):
                validate(spec, "offline")
        with self.assertRaisesRegex(ValueError, "Mixed toolboxes"):
            validate(javascript("node").spec, "lite")
        for key in (
            'tool="gh"',
            "js_codegen=true",
            "media_session=true",
            'api_origin="https://example.org"',
        ):
            cfg = self.folder / "tool.toml"
            cfg.write_text('script="info.py"\n' + key, "utf8")
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "standalone"):
                collect([cfg], "offline")
        with self.assertRaisesRegex(ValueError, "No apps"):
            collect([], "compact")
        with self.assertRaisesRegex(ValueError, "Use --verify"):
            plan(parser().parse_args(["bundle", "--demo", "pysubs2", "--expect-file", "a"]))

    @patch("py2page.build.runtime", side_effect=core)
    def test_tool_manifest_uses_stable_ids_and_resolves_relative_inputs(self, runtime):
        config = self.folder / "set.toml"
        config.write_text(
            '[tools.day]\nscript="info.py"\ntitle="Day"\n'
            '[tools.night]\nscript="info.py"\ntitle="Night"\n',
            "utf8",
        )
        apps, _, _ = collect([config, config], "offline")
        self.assertEqual([app.spec["id"] for app in apps], ["day", "night"])
        self.assertEqual([app.spec["title"] for app in apps], ["Day", "Night"])
        runtime.assert_called_once()
        self.assertIsNone(read_config(config, discover=True))
        with self.assertRaisesRegex(ValueError, "directly to bundle"):
            read_config(config)
        config.write_text(
            '[tools.calc]\nscript="calc.ts"\nsample="items.json"\n'
            '[tools.query]\ntool="jq"\n[tools.data]\nnpm="yamljs@0.3.0"\n',
            "utf8",
        )
        items = list(inputs_for([config], [], []))
        self.assertEqual([name for name, _, _ in items], ["calc", "query", "data"])
        self.assertEqual(items[0][1]["sample"], [self.folder / "items.json"])
        self.assertEqual(items[0][1]["script"], self.folder / "calc.ts")

    def test_toolbox_preserves_build_warnings_outside_runtime_spec(self):
        app = javascript("chart")
        report = dict(app.spec, compiler={"language": "Rust"}, warnings=["example warning"])
        path = self.folder / "chart.rs"
        path.touch()
        with patch("py2page.compiler.source_app", return_value=([app], [path], report)):
            _, _, result = collect([path], "compact")
        self.assertEqual(result["tools"][0]["compiler"]["language"], "Rust")
        self.assertEqual(result["warnings"], ["chart: example warning"])
        self.assertNotIn("compiler", app.spec)

    def test_tool_manifest_rejects_unsafe_and_ambiguous_entries(self):
        config = self.folder / "set.toml"
        for doc in (
            "tools=[]",
            "[tools]",
            '[tools.Mixed]\nscript="info.py"',
            '[tools.info]\nscript=""',
            '[tools.info]\nscript="info.py"\npackage="other"',
            '[tools.info]\nscript="info.py"\nsample="../outside.txt"',
            'script="info.py"\n[tools.info]\ntool="jq"',
            '[tools.info]\nscript="info.py"\njs_codegen=true',
            "\n".join(f'[tools.task{i}]\nscript="info.py"' for i in range(65)),
        ):
            config.write_text(doc, "utf8")
            with self.subTest(doc=doc[:60]), self.assertRaises(ValueError):
                collect([config], "compact")

    def test_selected_examples_keep_sample_checks_and_are_deduplicated(self):
        selected = list(projects(["pyflakes", "python-pyflakes", "marked"]))
        self.assertEqual([row[0] for row in selected], ["python-pyflakes", "npm-marked"])
        self.assertEqual(selected[0][2]["exitCode"], 1)
        self.assertEqual(selected[1][2]["output"], "output.html")
        with self.assertRaisesRegex(ValueError, "standalone"):
            collect([], "compact", demos=["ajv-cli"])
