"""Local Python discovery, with a synthetic runtime lock and no host execution."""

import base64
import hashlib
import importlib.metadata
import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from py2page.build import prepare
from py2page.cli import parser, plan
from py2page.distributions import installed_files
from py2page.environment import public_environment
from py2page.local import Project, is_python_project
from py2page.runtimes import DEFAULT, RUNTIMES, choose
from py2page.sample_tree import public_samples
from py2page.stdlib import import_providers, split_packages
from py2page.verify import task_number, validate

LOCK = {"info": {"python": "3.14.2"}, "packages": {}}
CORE = {"pyodide-lock.json": json.dumps(LOCK).encode()}


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def file(self, name, text):
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, "utf-8")
        return target

    def app(self, **settings):
        return prepare(dict(script=self.root, **settings), core=CORE)

    def test_script_walk_follows_local_packages_without_project_metadata(self):
        path = self.file("run.py", "from sales.cli import run\nrun()\n")
        self.file("sales/__init__.py", "from .utils import prefix\n")
        self.file("sales/utils.py", "prefix = 'EUR'\n")
        self.file(
            "sales/cli.py",
            """import argparse
from .utils import prefix
def run():
    parser = argparse.ArgumentParser()
    parser.add_argument('--margin', type=float, default=1.5)
    raise RuntimeError('not executed by the builder')
""",
        )
        self.file("sales/unused.py", "raise RuntimeError('no')")
        self.file("user-profile.json", '{"not-a-source":true}')
        self.file("pyproject.toml", "not a valid metadata file")
        self.file("requirements.txt", "-r do-not-read")
        data = self.file("sales/labels.json", '{"total":"Total"}')
        app = prepare(dict(script=path, include=[data]), core=CORE)
        self.assertCountEqual(
            app.sources,
            [
                "run.py",
                "sales/__init__.py",
                "sales/cli.py",
                "sales/utils.py",
                "sales/labels.json",
            ],
        )
        self.assertEqual(
            app.spec["localImports"], ["sales/__init__.py", "sales/cli.py", "sales/utils.py"]
        )
        (field,) = app.spec["fields"]
        self.assertEqual(field["flag"], "--margin")
        self.assertEqual(field["kind"], "number")
        with patch("py2page.build.runtime", return_value=CORE):
            apps, _, spec = plan(parser().parse_args(["build", str(path), "--no-local-imports"]))
        self.assertEqual(list(apps[0].sources), ["run.py"])
        self.assertNotIn("localImports", spec)

    def test_script_auto_includes_neither_private_nor_linked_files(self):
        path = self.file("tool.py", "import utils")
        helper = self.file("utils.py", "import credentials")
        self.file("credentials.py", "fake = True")
        with self.assertRaisesRegex(ValueError, "private"):
            prepare(dict(script=path), core=CORE)
        helper.write_text("import linked")
        (self.root / "linked.py").symlink_to(self.root / "credentials.py")
        with self.assertRaisesRegex(ValueError, "linked"):
            prepare(dict(script=path), core=CORE)
        with tempfile.TemporaryDirectory() as other:
            outside = Path(other) / "unrelated.json"
            outside.write_text("{}")
            with self.assertRaisesRegex(ValueError, "external"):
                prepare(dict(script=path, include=[outside]), core=CORE)

    def test_local_workspace_uri_file_control(self):
        script = self.file("lookup.py", "import sys; print(sys.argv[1])")
        sample = self.file("book.sqlite", "sample")
        for prefix in ("sqlite:///", "sqlite+pysqlite:///", "file:///work/"):
            spec = prepare(
                dict(
                    script=script,
                    sample=[sample],
                    example="python lookup.py " + prefix + "book.sqlite",
                ),
                core=CORE,
            ).spec
            first = spec["fields"][0]
            self.assertEqual(
                (first["kind"], first["uriPrefix"], first["value"]), ("file", prefix, "book.sqlite")
            )
        for arg in ("sqlite:///:memory:", "https://example.org/db", "file:///home/other/db"):
            field = prepare(dict(script=script, example="python lookup.py " + arg), core=CORE).spec[
                "fields"
            ][0]
            self.assertNotIn("uriPrefix", field)

    def test_public_settings(self):
        for value in (["FRUIT=fig"], {"FRUIT": "fig"}):
            self.assertEqual(public_environment(value), {"FRUIT": "fig"})
        for value in (
            ["NO_VALUE"],
            ["THING=x", "THING=y"],
            ["ONLY=ONE\nLINE"],
            ["PATH=/tmp"],
            ["API_KEY=x"],
            ["USER_TOKEN=private"],
            ["NODE_OPTIONS=--x"],
            ["PWD=."],
            {"NAME": 1},
            {"lower": "yes"},
            {"NAME": "x" * 513},
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                public_environment(value)
        self.file("hello.py", "print('ok')")
        spec = prepare(
            {"script": self.root / "hello.py", "public_env": ["STYLE=light"]}, core=CORE
        ).spec
        self.assertEqual(spec["entry"]["publicEnv"], {"STYLE": "light"})
        self.assertTrue(any("STYLE" in w for w in spec["warnings"]))

    def test_task_number(self):
        self.assertEqual(task_number("all"), "all")
        self.assertEqual(task_number("3"), 3)
        for value in ("0", "-1", "1,3", "other"):
            with self.assertRaises(ValueError):
                task_number(value)

    def test_static_project_and_cli(self):
        self.file(
            "pyproject.toml",
            '[project]\nname="sales"\nversion="1.2"\n[project.scripts]\nrows="sales.cli:start"\n[tool.setuptools.package-data]\nsales=["*.json"]',
        )
        self.file("src/sales/__init__.py", "")
        self.file(
            "src/sales/cli.py",
            "from . import core\nraise Exception('never import this')\np.add_argument('input')\n",
        )
        self.file("src/sales/core.py", "x=42")
        self.file("src/sales/data.json", '{"unit":"USD"}')
        self.file("src/sales/.env", "API_KEY=example")
        self.file("other.py", "print('private')")
        self.file("setup.py", "raise Exception('never run')")
        with patch("py2page.build.runtime", return_value=CORE):
            apps, _, spec = plan(parser().parse_args(["check", str(self.root), "--bin", "rows"]))
        self.assertEqual(
            spec["entry"], dict(kind="console", target="sales.cli:start", command="rows")
        )
        self.assertEqual(
            set(spec["sources"]),
            {
                "sales/__init__.py",
                "sales/cli.py",
                "sales/core.py",
                "sales/data.json",
                "sales-1.2.dist-info/METADATA",
            },
        )
        self.assertEqual(base64.b64decode(apps[0].sources["sales/core.py"]), b"x=42")
        self.assertEqual(spec["fields"][0]["kind"], "file")

    def test_module_and_explicit_command(self):
        self.file("garden/__init__.py", "")
        self.file("garden/__main__.py", "from . import utils\np.add_argument('path',nargs='?')")
        self.file("garden/utils.py", "")
        self.assertEqual(self.app().spec["entry"]["kind"], "module")
        app = self.app(example="python -m garden")
        self.assertEqual(app.spec["entry"]["target"], "garden")
        self.assertFalse(app.spec["fields"])
        with self.assertRaises(ValueError):
            self.app(example="python -m pathlib")

    def test_thin_launchers_follow_relative_imports_without_running_code(self):
        self.file("src/plant/__init__.py", "")
        self.file("src/plant/__main__.py", "from . import cli as c\nc.start()\n")
        self.file("src/plant/cli.py", "from .options import parse as start\n")
        self.file(
            "src/plant/options.py",
            "raise RuntimeError()\np.add_argument('--color', choices=['red','blue'])",
        )
        spec = self.app().spec
        self.assertEqual(spec["entry"]["target"], "plant")
        self.assertEqual(spec["fields"][0]["choices"], ["red", "blue"])
        self.file("src/plant/__main__.py", "from .cli import start\nstart()\n")
        self.assertEqual(self.app().spec["fields"][0]["kind"], "select")

    def test_inline_constraints_and_stream_samples(self):
        file = self.file("demo.py", "# /// script\n# requires-python = '<3.14'\n# ///\n")
        with self.assertRaisesRegex(ValueError, "requires Python"):
            prepare(dict(script=file), core=CORE)
        file.write_text("# /// script\n# dependencies = 'bad'\n# ///\n")
        with self.assertRaisesRegex(ValueError, "list of requirements"):
            prepare(dict(script=file), core=CORE)
        file.write_text("print(input())")
        sample = self.file("intro.txt", "Hello")
        spec = prepare(dict(script=file, stdin=True, sample=[sample]), core=CORE).spec
        self.assertEqual(spec["fields"][0]["sample"], "intro.txt")
        self.assertEqual(prepare(dict(script=file, stdin=False), core=CORE).spec["fields"], [])
        sample.write_bytes(b"bad\x00file")
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            self.app(stdin=True, sample=[sample])

    def test_infer_folder_and_batch_without_an_example(self):
        main = self.file("main.py", "p.add_argument('directory')")
        sample = self.file("trees/birch.txt", "Birch")
        spec = self.app(sample=[sample.parent]).spec
        self.assertEqual(spec["fields"][0]["mount"], "trees")
        main.write_text("p.add_argument('files', nargs='+')")
        self.assertTrue(self.app().spec["fields"][0]["expand"])
        main.write_text("import secrets")
        self.file("secrets.py", "private='never share'")
        with self.assertRaisesRegex(ValueError, "private"):
            self.app()

    def test_installed_record_and_disclosure_boundaries(self):
        info = "garden-1.dist-info/"
        values = {
            info + "WHEEL": "Root-Is-Purelib: true\nTag: py3-none-any\n",
            info + "METADATA": "Name: garden\nVersion: 1\n",
            info + "entry_points.txt": "[console_scripts]\ngrow = garden:run\n",
            info + "direct_url.json": '{"url": "file:///home/private/garden"}',
            "garden.py": "raise RuntimeError('never import')\n",
        }
        record = ["../../../bin/grow,,\n"]
        for name, text in values.items():
            data = self.file(name, text).read_bytes()
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
            record.append(f"{name},sha256={digest},{len(data)}\n")
        self.file(info + "RECORD", "".join(record))
        dist = importlib.metadata.PathDistribution(self.root / info)
        wheel = installed_files(dist)
        self.assertEqual(wheel.entry("grow")[0]["target"], "garden:run")
        with wheel.archive() as z:
            self.assertNotIn(info + "direct_url.json", z.namelist())
            self.assertFalse(any("bin/" in name for name in z.namelist()))
        self.file("garden.py", values["garden.py"].replace("never", "might"))
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            installed_files(dist)

    def test_verify_requires_all_expectations_in_one_output(self):
        data = {"one.txt": b"City", "two.txt": b"Lake"}
        args = Namespace(expect=["City", "Lake"], expect_file=None, expect_sha256=None)
        with self.assertRaisesRegex(ValueError, "matches"):
            validate(data, args)
        args.expect = ["City"]
        args.expect_file = "two.txt"
        with self.assertRaisesRegex(ValueError, "matches"):
            validate(data, args)
        args.expect_file = "one.txt"
        args.expect_sha256 = hashlib.sha256(b"City").hexdigest()
        self.assertEqual([r["matched"] for r in validate(data, args)], [True, False])
        args.expect_sha256 = "1234"
        with self.assertRaisesRegex(ValueError, "64 hex"):
            validate(data, args)

    def test_metadata_dependencies(self):
        self.file(
            "setup.cfg",
            "[options]\ninstall_requires=\n    packaging>=22\n[options.entry_points]\nconsole_scripts=\n    example = demo:run\n",
        )
        self.file("demo.py", "def run(): pass")
        self.assertEqual(Project(self.root).dependencies, ["packaging>=22"])
        self.assertEqual(Project(self.root).discover()[0]["target"], "demo:run")
        self.file("pyproject.toml", "[project]\nname='leaf'\nrequires-python='<3.10'\n")
        with self.assertRaisesRegex(ValueError, "requires Python"):
            self.app()

    def test_no_unsafe_build_instructions(self):
        self.file("main.py", "import support")
        self.file("support.py", "")
        self.file("requirements.txt", "Click>=8 # named dependency\n")
        self.assertEqual(Project(self.root).dependencies, ["Click>=8"])
        for req in ["-e .", "-r ../more", "foo @ file:///private.whl"]:
            self.file("requirements.txt", req)
            with self.assertRaisesRegex(ValueError, "requirement|URLs"):
                self.app()
        self.file("requirements.txt", "")
        with self.assertRaises(ValueError):
            self.app(example="python ../app.py")
        self.assertEqual(set(self.app().sources), {"main.py", "support.py"})
        secret = self.file("hidden.key", "example")
        with self.assertRaises(ValueError):
            self.app(include=[secret])
        self.file("go.mod", "module shop")
        self.assertFalse(is_python_project(self.root))

    def test_directory_and_implicit_sidecars(self):
        self.file("main.py", "")
        a = self.file("docs/start.md", "Title")
        b = self.file("config.yml", "x: 3")
        app = self.app(example="main.py build", sample=[a.parent, b])
        tree = app.spec["fields"][0]
        self.assertTrue(tree["implicit"])
        self.assertEqual(tree["tree"], ["config.yml", "docs/start.md"])
        app = self.app(example="main.py config.yml", sample=[a.parent, b])
        root, config = app.spec["fields"]
        self.assertEqual((root["mount"], root["strip"]), ("docs", "docs/"))
        self.assertEqual(config["sample"], "config.yml")
        app = self.app(example="main.py docs -o site", sample=[a.parent])
        self.assertEqual(app.spec["fields"][0]["mount"], "docs")
        self.assertEqual([f["kind"] for f in app.spec["fields"]], ["folder", "literal", "output"])
        app = self.app(example="main.py @files", sample=[b])
        self.assertTrue(app.spec["fields"][0]["expand"])

    def test_only_explicit_typed_design_tokens_are_public(self):
        good = (
            '{"blue":{"type":"color","value":"#16c"},"gap":{"$type":"dimension","$value":"1.5rem"}}'
        )
        palette = self.file("design/tokens.json", good)
        self.assertIn("tokens.json", public_samples([palette]))
        with self.assertRaisesRegex(ValueError, "private"):
            public_samples([palette.parent])
        for data in [
            b'{"token":"x"}',
            b'{"type":"number","value":true}',
            b'{"type":"number","value":1e400}',
            b'{"type":"color","value":"#39D","value":"#789"}',
            b'{"secrets":{"type":"color","value":"#123"}}',
            b'{"type":"color","value":"session"}',
            b"\xff",
        ]:
            palette.write_bytes(data)
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, "private"):
                public_samples([palette])

    def test_private_tree_and_links(self):
        private = self.file("input/.env", "key")
        with self.assertRaisesRegex(ValueError, "private"):
            public_samples([private.parent])
        target = self.file("side.py", "")
        (self.root / "linked.py").symlink_to(target)
        self.file("main.py", "import linked")
        with self.assertRaisesRegex(ValueError, "linked"):
            self.app()
        with self.assertRaisesRegex(ValueError, "linked"):
            public_samples([self.root / "linked.py"])

    def test_dotted_expression_and_repeated_positions(self):
        self.file(
            "main.py",
            "p.add_argument('expression')\np.add_argument('files')\np.add_argument('files')",
        )
        files = [self.file(n, "{}") for n in ("a.json", "b.json")]
        fields = self.app(example="main.py store.name a.json b.json", sample=files).spec["fields"]
        self.assertEqual([f["kind"] for f in fields], ["text", "file", "file"])
        self.assertEqual(len({f["key"] for f in fields}), 3)

    def test_omit_unchanged_optional_argument_and_keep_positional_slots(self):
        self.file(
            "main.py",
            "p.add_argument('input')\np.add_argument('format',nargs='?',default='text')\np.add_argument('encoding',nargs='?',default='utf-8')",
        )
        sample = self.file("data.txt", "text")
        fields = self.app(sample=[sample]).spec["fields"]
        self.assertNotIn("omit", fields[1])
        self.assertEqual(fields[-1]["omit"], "utf-8")
        fields = self.app(example="main.py data.txt text utf-8", sample=[sample]).spec["fields"]
        self.assertNotIn("omit", fields[-1])

    def test_inline_json_and_paths_are_not_uploads(self):
        path = self.file("main.py", "p.add_argument('target')\np.add_argument('input')")
        fields = self.app(example="""main.py store.name '{"store":{"name":"Beech"}}'""").spec[
            "fields"
        ]
        self.assertEqual([p["kind"] for p in fields], ["text", "textarea"])
        fields = self.app(example="main.py places.txt '[1, 2]'").spec["fields"]
        self.assertEqual([p["kind"] for p in fields], ["file", "textarea"])
        fields = self.app(
            example="""main.py store.name '{"store":{"name":"Beech"}}'""",
            sample=[self.file("store.name", "text")],
        ).spec["fields"]
        self.assertEqual(fields[0]["kind"], "file")
        path.write_text("p.add_argument('input', choices=['[1]', '[2]'])")
        self.assertEqual(self.app(example="main.py '[1]'").spec["fields"][0]["kind"], "select")

    def test_sample_can_replace_implicit_stdin_without_duplicate_editor(self):
        main = self.file(
            "main.py", "p.add_argument('input', nargs='?', default='-')\nprint(sys.stdin.read())"
        )
        sample = self.file("stats.txt", "42")
        fields = self.app(sample=[sample]).spec["fields"]
        self.assertEqual([(f["kind"], f.get("sample")) for f in fields], [("file", "stats.txt")])
        main.write_text("p.add_argument('files', nargs='*')\nprint(sys.stdin.read())")
        fields = self.app(sample=[sample]).spec["fields"]
        self.assertTrue(fields[0]["expand"])
        self.assertNotIn("stdin", [f["kind"] for f in fields])
        main.write_text("p.add_argument('files',nargs='*')\np.add_argument('files',nargs='*')")
        fields = self.app(sample=[sample]).spec["fields"]
        self.assertEqual(sum(bool(f.get("expand")) for f in fields), 1)

    def test_subparser_factory_and_sample_win_over_unrelated_positionals(self):
        script = self.file(
            "main.py",
            """
def options_for_another_tool(p):
    p.add_argument("directory")
def command(name, *, help):
    result=subs.add_parser(name,help=help)
    return result
cfg=command("validate-config",help="Check config files.")
cfg.add_argument("filenames",nargs="*")
subs.add_parser("other")
""",
        )
        sample = self.file("demo.yml", "name: A")
        fields = self.app(example="main.py validate-config demo.yml", sample=[sample]).spec[
            "fields"
        ]
        self.assertEqual([f["kind"] for f in fields], ["literal", "file"])
        self.assertEqual(fields[1]["key"], "filenames")
        script.write_text('p.add_argument("directory")')
        fields = self.app(example="main.py demo.yml", sample=[sample]).spec["fields"]
        self.assertEqual(fields[0]["sample"], "demo.yml")

    def test_output_can_precede_named_source(self):
        self.file("main.py", "")
        sample = self.file("price.csv", "cost\n3")
        app = self.app(example="main.py insert out.db records price.csv", sample=[sample])
        self.assertEqual(
            [f["kind"] for f in app.spec["fields"]], ["literal", "output", "text", "file"]
        )

    def test_simple_argv_and_optparse_slots(self):
        entry = self.file(
            "main.py",
            "import sys\nsource = open(sys.argv[1])\namount=int(sys.argv[2])\n"
            "open(sys.argv[3], 'wb')\nprint(sys.argv[0])",
        )
        fields = self.app().spec["fields"]
        self.assertEqual([f["kind"] for f in fields], ["file", "number", "output"])
        self.assertEqual(fields[1]["step"], 1)
        entry.write_text("import sys\na=sys.argv[1:]\nfilename=a[0]\namount=float(a[1])")
        fields = self.app().spec["fields"]
        self.assertEqual([f["kind"] for f in fields], ["file", "number"])
        self.assertTrue(all(f["required"] for f in fields))
        entry.write_text("from sys import argv as args\nprint(args[0], args[2])")
        self.assertFalse(self.app().spec["fields"])
        entry.write_text(
            "options,args=p.parse_args()\ninput_file=args[0]\n"
            "p.add_option('--format',choices=['csv','json'])"
        )
        fields = self.app().spec["fields"]
        self.assertEqual([f["kind"] for f in fields], ["select", "file"])
        self.assertFalse(fields[-1]["required"])

    def test_more_options_respects_aliases_scope_and_secrets(self):
        self.file(
            "main.py",
            "p.add_argument('-l','--limit',type=int,default=3)\np.add_argument('--output')\n"
            "p.add_argument('--secret-token')\np.add_argument('--exec')\n"
            "p.add_argument('--offset',type=int,default=7)\n"
            "g=sub.add_parser('get')\ng.add_argument('--sort', choices=['name','date'])\n"
            "g.add_argument('--quiet',action='store_true')\n"
            "s=sub.add_parser('send')\ns.add_argument('--target')",
        )
        example = "main.py -l 2 get"
        plain = self.app(example=example).spec["fields"]
        fields = self.app(example=example, more_options=True).spec["fields"]
        self.assertEqual(
            [f["key"] for f in fields if not f.get("extra")], [f["key"] for f in plain]
        )
        extras = [f for f in fields if f.get("extra")]
        self.assertEqual([f["key"] for f in extras], ["--offset", "--sort", "--quiet"])
        self.assertEqual(fields[0]["placeholder"], "7")
        self.assertTrue(all(f["advanced"] and not f["value"] for f in extras))
        self.assertFalse(any(f["required"] for f in extras))

    def test_runtime_selection_and_split_modules(self):
        self.assertEqual(choose("tool", None, "<3.14"), RUNTIMES["3.13"])
        with self.assertRaisesRegex(ValueError, "share one Python version"):
            choose("tool", "3.12", "", existing=DEFAULT.python)

        def core(target):
            lock = {"info": {"python": target.python}, "packages": {}}
            return {"pyodide-lock.json": json.dumps(lock).encode()}

        main = self.file("main.py", "import cgi\nimport subprocess")
        with patch("py2page.build.runtime", side_effect=core):
            spec = prepare(dict(script=self.root, fast_start=True)).spec
            self.assertEqual(spec["python"], RUNTIMES["3.12"].python)
            self.assertFalse(spec["fast_start"])
            self.assertIn("cgi", spec["warnings"][0])
            self.assertIn("main", spec["helpers"]["modules"])
            spec = prepare(dict(script=self.root, python="3.13", helpers=False)).spec
            self.assertNotIn("helpers", spec)
            self.assertEqual(spec["python"], RUNTIMES["3.13"].python)
            main.write_text("import imp, cgi")
            self.assertEqual(
                prepare(dict(script=self.root)).spec["python"], RUNTIMES["3.11"].python
            )
            main.write_text("try:\n import cgi\nexcept ImportError:\n pass")
            self.assertEqual(prepare(dict(script=self.root)).spec["python"], DEFAULT.python)
        index = {
            "sqlite3": dict(imports=["sqlite3"], package_type="cpython_module"),
            "tool": dict(imports=["other"], package_type="package"),
        }
        self.assertEqual(split_packages({"sqlite3", "other"}, index), {"sqlite3"})

    def test_inference_only_uses_unique_locked_providers(self):
        def distribution(*imports):
            return dict(imports=list(imports), package_type="package", file_name="demo.whl")

        index = {
            "pyyaml": distribution("yaml", "_yaml"),
            "pillow": distribution("PIL"),
            "a": distribution("shared", "private_library"),
            "b": distribution("shared", "os"),
        }
        self.file("private_library.py", "raise RuntimeError('do not import')")
        found = import_providers(
            {"yaml", "_yaml", "PIL", "shared", "private_library", "os", "unknown"},
            index,
            {"PIL"},
            [self.root],
        )
        self.assertEqual(found, {"yaml": "pyyaml"})
        core = {"pyodide-lock.json": json.dumps(dict(LOCK, packages=index)).encode()}
        script = self.file(
            "main.py",
            "import argparse, yaml, missing\n"
            "try:\n import PIL\nexcept ImportError:\n pass\n"
            "parser = argparse.ArgumentParser()\nparser.add_argument('input')\n",
        )
        with patch("py2page.build.resolve", return_value={}) as resolver:
            spec = prepare(dict(script=script), core).spec
            self.assertEqual(spec["inferredDependencies"], found)
            self.assertEqual(resolver.call_args.kwargs["pinned"], {"pyyaml"})
            spec = prepare(dict(script=script, auto_deps=False), core).spec
            self.assertNotIn("inferredDependencies", spec)
            self.assertTrue(any("yaml" in w and "missing" in w for w in spec["warnings"]))


if __name__ == "__main__":
    unittest.main()
