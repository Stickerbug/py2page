"""JavaScript builds use an isolated, data-only staging tree."""

import base64
import hashlib
import io
import json
import tarfile
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from py2page import npm
from py2page.arguments import bind
from py2page.build import content_policy
from py2page.cli import parser, plan
from py2page.javascript import choose_bin, pack_resources, script_options, stage_project
from py2page.js_sources import stage_script


def archive(names):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as bundle:
        for name, body in names:
            info = tarfile.TarInfo(name)
            if body is None:
                info.type = tarfile.SYMTYPE
                info.linkname = "../../outside"
                bundle.addfile(info)
            else:
                info.size = len(body)
                bundle.addfile(info, io.BytesIO(body))
    return out.getvalue()


@contextmanager
def releases(*metas):
    data = {}
    for meta in metas:
        name = meta["name"]
        version = meta["version"]
        url = npm.REGISTRY + name + "/-/" + name.split("/")[-1] + "-" + version + ".tgz"
        tar = archive(
            [
                ("package/package.json", json.dumps(meta).encode()),
                ("package/bin/demo", b"#!/usr/bin/env node\nthrow Error('not host code')"),
                ("package/LICENSE", b"License in archive"),
                ("package/node_modules/.bin/danger", b"never"),
            ]
        )
        sri = "sha512-" + base64.b64encode(hashlib.sha512(tar).digest()).decode("ascii")
        info = dict(meta, dist=dict(tarball=url, integrity=sri))
        pack = data.setdefault(npm.REGISTRY + name, dict(versions={}))
        pack["versions"][version] = info
        data[npm.REGISTRY + name + "/" + version] = info
        data[url] = tar

    def fetch(url):
        value = data[url]
        return value if isinstance(value, bytes) else json.dumps(value).encode()

    with patch("py2page.npm.fetch", side_effect=fetch):
        yield data


class JavaScriptTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def inspect(self, *args):
        cmd = parser().parse_args(["check", *map(str, args)])
        return plan(cmd)[2]

    def test_file_and_project_discovery(self):
        script = self.root / "amounts.ts"
        script.write_text("throw Error('inspection must never run the source')")
        file = self.root / "orders.json"
        file.write_text("[]")
        spec = self.inspect(script, "-e", "node amounts.ts orders.json -o out.json", "-s", file)
        self.assertFalse(spec["compiler"]["compiled"])
        self.assertEqual(spec["engine"]["abi"], "javascript")
        self.assertEqual(spec["fields"][0]["sample"], "orders.json")
        self.assertTrue(spec["fields"][0]["inline"])
        self.assertEqual(spec["fields"][-1]["kind"], "output")
        with self.assertRaisesRegex(ValueError, "Start your example"):
            self.inspect(script, "-e", "node ordinary.ts")
        with self.assertRaisesRegex(ValueError, "--verify"):
            self.inspect(script, "--expect", "text")

        package = self.root / "package.json"
        package.write_text(
            json.dumps(
                {
                    "name": "test",
                    "bin": {"report": "./amounts.ts", "check": "./check.js"},
                    "scripts": {"preinstall": "never copy this"},
                }
            )
        )
        hidden = self.root / "credentials.json"
        hidden.write_text('{"private":true}')
        (self.root / "linked.js").symlink_to(script)
        spec = self.inspect(package, "-e", "report orders.json")
        self.assertEqual(spec["entry"]["command"], "report")
        with self.assertRaisesRegex(ValueError, "--bin"):
            self.inspect(self.root)
        with tempfile.TemporaryDirectory() as folder:
            tree = npm.Tree(Path(folder) / "program")
            stage_project(tree, self.root)
            self.assertFalse((tree.root / "credentials.json").exists())
            self.assertFalse((tree.root / "linked.js").exists())
            self.assertNotIn("preinstall", (tree.root / "package.json").read_text())

    def test_multiple_bins_require_real_commands_and_respect_a_pin(self):
        package = self.root / "package.json"
        package.write_text(
            json.dumps(dict(name="converter", bin={"csv2tsv": "a.js", "tsv2csv": "b.ts"}))
        )
        (self.root / "a.js").write_text("throw Error('not executed')")
        (self.root / "b.ts").write_text("throw Error('not executed')")
        args = [self.root, "-e", "csv2tsv a.csv", "-e", "tsv2csv b.tsv"]
        spec = self.inspect(*args)
        self.assertEqual(spec["engine"]["commands"], ["csv2tsv", "tsv2csv"])
        self.assertEqual(spec["title"], "CSV ↔ TSV")
        self.assertEqual(self.inspect(*args, "--title", "Manual")["title"], "Manual")
        self.assertEqual([t["entry"]["command"] for t in spec["tasks"]], ["csv2tsv", "tsv2csv"])
        self.assertEqual([t["stdout"] for t in spec["tasks"]], ["output.tsv", "output.csv"])
        with self.assertRaisesRegex(ValueError, "Start each"):
            self.inspect(*args, "--bin", "csv2tsv")
        with self.assertRaisesRegex(ValueError, "Choose --bin"):
            self.inspect(*args, "-e", "absent demo.tsv")

    def test_local_source_graph_is_bounded(self):
        with tempfile.TemporaryDirectory() as folder:
            project = self.root / "cli"
            (project / "lib").mkdir(parents=True)
            (project / "main.ts").write_text(
                "import {price} from './lib'; import './secret.json'; import '../outside.js';\n"
                "require('./linked/private.js'); require('./.hidden');\n"
            )
            (project / "lib/index.ts").write_text("export {price} from './values.js'")
            (project / "lib/values.ts").write_text(
                "import './index'; const data = require('../rates.json')"
            )
            (project / "rates.json").write_text('{"price": 2}')
            (project / "secret.json").write_text('{"secret": true}')
            (project / ".hidden.js").write_text("throw Error('hidden')")
            (project / "ignored.js").write_text("throw Error('ignored')")
            (self.root / "outside.js").write_text("throw Error('outside')")
            (self.root / "private.js").write_text("throw Error('private')")
            (project / "linked").symlink_to(self.root, target_is_directory=True)
            tree = npm.Tree(Path(folder) / "app")
            stage_script(tree, project / "main.ts", [])
            self.assertEqual(
                set(
                    p.relative_to(tree.root).as_posix() for p in tree.root.rglob("*") if p.is_file()
                ),
                {"main.ts", "lib/index.ts", "lib/values.ts", "rates.json"},
            )
            self.assertFalse(tree.resources)

    def test_single_sample_and_trusted_codegen_controls(self):
        code = self.root / "convert.js"
        code.write_text("throw new Error('must not run')")
        data = self.root / "data.txt"
        data.write_text("data")
        basic = self.inspect(code, "--sample", data)
        self.assertEqual(basic["fields"][0]["sample"], "data.txt")
        self.assertFalse(basic["engine"]["jsCodegen"])
        self.assertEqual(
            self.inspect(code, "--sample", data, "--stdin")["fields"][0]["kind"], "stdin"
        )
        opted = self.inspect(code, "--js-codegen")
        self.assertTrue(opted["engine"]["jsCodegen"])
        self.assertNotIn("'unsafe-eval'", content_policy("'none'"))
        self.assertIn("'unsafe-eval'", content_policy("'none'", js_codegen=True))
        with self.assertRaisesRegex(ValueError, "offline"):
            content_policy("https://example.org", js_codegen=True)
        with self.assertRaisesRegex(ValueError, "offline"):
            content_policy("'none'", js_codegen=True, extension=True)
        opts = script_options(
            [("-o, --out-file [out]", "output file"), ("-v, --verbose", "details")]
        )
        self.assertEqual(bind(["-o", "new.js"], opts)[0]["values"], ["new.js"])
        self.assertEqual(bind(["-o", "-v"], opts)[0]["values"], [])

    def test_public_pins_and_archives(self):
        self.assertEqual(npm.parse_spec("@scope/tool@1.2.3"), ("@scope/tool", "1.2.3"))
        for value in (
            "../foo",
            "file:app.js",
            "http://localhost/a",
            "./x",
            "a@file:///src",
            "x@1 --help",
        ):
            with self.assertRaises(ValueError):
                npm.parse_spec(value)
        for path in ("./x", "/absolute.js", "package/../secret", "package/a//c", "package/a\\b"):
            with self.assertRaises(ValueError):
                list(npm.entries(archive([(path, b"x")])))
        for files in [[("package/link", None)], [("package/a", b"x"), ("package/a", b"y")]]:
            with self.assertRaises(ValueError):
                list(npm.entries(archive(files)))
        with self.assertRaises(ValueError):
            choose_bin(dict(name="x", bin="../bad.js"), "x")
        self.assertEqual(npm.dependencies({"dependencies": []}), {})
        self.assertEqual(len(list(npm.matching(["2.5.0", "3.0.0"], ">= 2.1.2 < 3.0.0"))), 1)
        # An older scoped archive may use its published name as its sole root.
        sample = archive([("types/package.json", b"{}")])
        self.assertEqual(len(list(npm.entries(sample, "types"))), 1)
        versioned = archive([("types v2.0/package.json", b"{}")])
        self.assertEqual(str(next(npm.entries(versioned, "types"))[0]), "package.json")
        with self.assertRaises(ValueError):
            list(npm.entries(versioned, "other"))
        with self.assertRaises(ValueError):
            list(npm.entries(archive([("types/a", b""), ("package/b", b"")]), "types"))

    def test_registry_internal_dot_segments_are_canonical(self):
        file = ("package/./src/./bin.js", b"entry")
        path, contents = next(npm.entries(archive([file])))
        self.assertEqual(str(path), "src/bin.js")
        self.assertEqual(contents, b"entry")
        same = archive([file, ("package/src/bin.js", b"entry")])
        self.assertEqual(list(npm.entries(same)), [(path, contents)])
        with self.assertRaises(ValueError):
            list(npm.entries(archive([file, file])))
        for bad in ["./package/cli", "package/a/.", "package/./../cli", "package/src/bin.js"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                list(npm.entries(archive([file, (bad, b"conflict")])))

    def test_registry_integrity_and_version_conflicts(self):
        app = dict(
            name="@group/report",
            version="1.0.0",
            bin={"report": "bin/demo"},
            dependencies={"library": "^2.0.0", "util": "^1.0.0"},
        )
        with releases(
            app,
            dict(name="library", version="2.4.0", dependencies={"util": "~2.0.0"}),
            dict(name="util", version="1.2.0"),
            dict(name="util", version="2.0.4"),
        ) as data:
            tree = npm.Tree(self.root)
            meta = tree.package(self.root, "@group/report", "1.0.0")
            tree.install(meta)
            self.assertEqual(len(tree.packages), 4)
            self.assertTrue(
                (self.root / "node_modules/library/node_modules/util/bin/demo").is_file()
            )
            self.assertFalse((self.root / "node_modules/.bin/danger").exists())
            self.assertIn("License in archive", tree.notices["@group/report@1.0.0"])
            info = data[npm.REGISTRY + "@group/report/1.0.0"]
            data[info["dist"]["tarball"]] = b"bad"
            with self.assertRaisesRegex(ValueError, "SHA-512 mismatch"):
                npm.distribution("@group/report", info)
            info["dist"]["tarball"] = "https://untrusted.invalid/"
            with self.assertRaisesRegex(ValueError, "location"):
                npm.distribution("@group/report", info)
            with self.assertRaisesRegex(ValueError, "version range"):
                npm.metadata("tool", "file:../../outside")

    def test_npm_additions_and_declared_aliases(self):
        with releases(
            dict(name="@scope/browser", version="1.0.0"), dict(name="math", version="2.4.0")
        ):
            tree = npm.Tree(self.root)
            direct = npm.overrides(["@scope/add@npm:@scope/browser@1.0.0", "math@2.4.0"])
            tree.install(dict(peerDependencies={"@scope/add": "^2"}), direct=direct)
            self.assertEqual([p["name"] for p in tree.packages], ["@scope/browser", "math"])
            self.assertEqual(tree.packages[0]["alias"], "@scope/add")
            self.assertTrue((self.root / "node_modules/@scope/add/bin/demo").is_file())
            self.assertFalse((self.root / "node_modules/@scope/browser").exists())
        for pins in [
            ["a", "a@1.0.0"],
            ["x@npm:latest"],
            ["../../a@npm:a@2.0.0"],
            ["x@npm:file:../project"],
            "x@2.3.4",
            [1],
        ]:
            with self.subTest(pins=pins), self.assertRaises(ValueError):
                npm.overrides(pins)

    def test_resource_payload_uses_unencoded_bytes(self):
        tree = npm.Tree(self.root / "app")
        for name, data in [("b.wasm", b"\x00asm"), ("a.json", b"{}"), ("empty.json", b"")]:
            tree.put(tree.root / name, data)
            tree.resources.append(name)
        tree.resources.append("b.wasm")
        self.assertEqual(pack_resources(tree), b"{}\x00asm")
        index = json.loads((self.root / "resources.json").read_text())
        self.assertEqual(
            index, [["/app/a.json", 0, 2], ["/app/b.wasm", 2, 4], ["/app/empty.json", 6, 0]]
        )
        tree.resources.append("../outside")
        with self.assertRaisesRegex(ValueError, "runtime data"):
            pack_resources(tree)

    def test_equivalent_aliases_need_one_target(self):
        bins = {"tool": "cmd.js", "extra": "cmd.js", "tool-cli": "cmd.js"}
        meta = dict(name="@scope/cli", bin=bins)
        self.assertEqual(choose_bin(meta, None), ("tool", "cmd.js"))
        bins["extra"] = "other.js"
        with self.assertRaisesRegex(ValueError, "Choose --bin"):
            choose_bin(meta, None)
        self.assertEqual(choose_bin(meta, "extra"), ("extra", "other.js"))

    def test_ambiguous_switches_are_not_used_as_ground_truth(self):
        opts = script_options(
            [
                ("-n, --number <int>", "Quantity"),
                ("-o, --output <path>", "Output file"),
                ("-o, --offset <int>", "Bytes"),
            ]
        )
        self.assertEqual([o["flag"] for o in opts], ["--number"])
        self.assertEqual(opts[0]["numeric"], "int")


if __name__ == "__main__":
    unittest.main()
