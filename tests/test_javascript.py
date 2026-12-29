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

    def test_file_runner_requires_a_supported_public_api_and_file_operation(self):
        from py2page.js_launchers import file_runner

        tree = npm.Tree(self.root)
        target = "dist/cjs/index.cjs"
        tree.put(tree.root / target, b"throw Error('host must not run the program')")
        api = {"./cjs/api": {"require": {"default": "./" + target}}}
        meta = {"name": "tsx", "exports": api}
        entries = {"tsx": "dist/cli.js"}
        records = [{"command": "tsx sums.ts print"}]
        for row in ["tsx watch values.ts", "tsx -e 1", "tsx --test other.ts", "tsx app.mts"]:
            self.assertIsNone(file_runner(tree, meta, entries, records + [{"command": row}]))
        self.assertIsNone(file_runner(tree, dict(meta, name="other"), entries, records))
        api["./cjs/api"]["require"]["default"] = "./../bad.cjs"
        self.assertIsNone(file_runner(tree, meta, entries, records))
        api["./cjs/api"]["require"]["default"] = "./" + target
        self.assertEqual(file_runner(tree, meta, entries, records), "tsx/cjs/api")
        self.assertNotIn("sums.ts", (tree.root / entries["tsx"]).read_text())

    def test_browser_compiler_uses_compatible_published_runtime_dependency(self):
        meta = {"dependencies": {"esbuild": "~0.28.0"}}
        info = dict(
            name="esbuild",
            version="0.28.2",
            optionalDependencies={
                "@esbuild/darwin-arm64": "0.28.2",
                "@esbuild/linux-x64": "0.28.2",
            },
        )
        with patch("py2page.npm.metadata", return_value=info) as fetch:
            self.assertIsNone(npm.browser_compiler({"devDependencies": meta["dependencies"]}, {}))
            self.assertIsNone(npm.browser_compiler(meta, {"esbuild": "0.28.0"}))
            fetch.assert_not_called()
            self.assertEqual(npm.browser_compiler(meta, {}), "0.28.2")
            info["version"] = "0.27.9"
            self.assertIsNone(npm.browser_compiler(meta, {}))

    def test_only_static_node_forwarders_are_accepted(self):
        from py2page.js_launchers import dispatch

        tree = npm.Tree(self.root)
        path = "libexec/crop"
        script = self.root / path
        script.parent.mkdir()
        (self.root / "run.js").write_text("console.log('go')")
        script.write_text('#!/bin/sh\nset -e\nexec node "$(dirname "$0")/../run.js" "$@"\n')
        self.assertEqual(dispatch(tree, "crop", path, []), ("run.js", set()))
        script.write_text("""#!/usr/bin/env bash
libexec_path="$(abs_dirname "$0")"
export ROOT="$(abs_dirname "$libexec_path")"
command="$1"
command_path="$(command -v "crop-$command" || true)"
shift
exec "$command_path" "$@"
""")
        records = [{"command": "crop cut flower.png"}]
        sub = script.with_name("crop-cut")
        for bad in (
            'node "$ROOT/run.js" "$@"',
            'exec node "$ROOT/run.js $@',
            "exec node $OTHER/run.js $@",
            "exec node $ROOT/../run.js $@",
            "exec node $ROOT/run.js $@ && echo test",
            "exec node $ROOT/run.js --verbose $@",
        ):
            sub.write_text("#!/bin/sh\n" + bad + "\n")
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "Shell launcher"):
                dispatch(tree, "crop", path, records)
        sub.write_text('#!/bin/sh\nexec node "$' + '{ROOT}/run.js" "$@"\n')
        for missing in ([], [{"command": "crop .invalid"}], records + [{"command": "crop resize"}]):
            with self.assertRaises(ValueError):
                dispatch(tree, "crop", path, missing)
        target, verbs = dispatch(tree, "crop", path, records)
        self.assertEqual(verbs, {"cut"})
        content = (self.root / target).read_text()
        self.assertIn('require("./run.js")', content)
        self.assertNotIn("flower.png", content)

    def test_brotli_resource_is_opt_in_and_checked(self):
        from py2page.javascript import brotli_resource

        tree = npm.Tree(self.root)
        tree.put(self.root / "main.js", b"require('node:zlib').gzipSync('abc')")
        self.assertFalse(tree.uses_brotli)
        self.assertEqual(pack_resources(tree), b"")
        tree.put(self.root / "next.mjs", b"import {brotliDecompress} from 'node:zlib'")
        self.assertTrue(tree.uses_brotli)
        brotli_resource(tree)
        self.assertEqual(len(tree.resources), 1)
        self.assertTrue((self.root / tree.resources[0]).read_bytes().startswith(b"\0asm"))
        self.assertIn("Brotli Authors", tree.notices["Brotli 1.2.1"])
        with self.assertRaisesRegex(ValueError, "Reserved"):
            brotli_resource(tree)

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

    def test_installed_commands_and_implicit_project_file(self):
        from py2page.javascript import command_names

        sources = [
            "lib/commands/inspect.js",
            "node_modules/another/commands/read.js",
            "lib/commands/index.js",
        ]
        self.assertEqual(list(command_names(sources)), ["inspect"])
        script = self.root / "manifest.js"
        script.write_text("throw Error('not run')")
        data = self.root / "package.json"
        data.write_text('{"name":"tree"}')
        spec = self.inspect(script, "-s", data, "-e", "node manifest.js get name")
        first = spec["fields"][0]
        self.assertEqual(
            (first["kind"], first["path"], first["implicit"]), ("file", "package.json", True)
        )
        pipe = self.inspect(script, "-s", data, "-e", "node manifest.js get name", "--stdin")
        self.assertEqual(pipe["fields"][0]["kind"], "stdin")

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

    def test_published_config_and_executable_notice_names(self):
        files = archive(
            [
                ("package/package.json", b'{"name":"renderer","version":"1.0.0"}'),
                ("package/LICENSE.txt", b"Actual license"),
                ("package/license.js", b"module.exports = () => 4"),
                ("package/.renderer.yml", b"theme: dark"),
                ("package/.other.yml", b"private"),
                ("package/.env", b"private"),
                ("package/index.js", b"readFileSync(__dirname + '/.renderer.yml')"),
            ]
        )
        tree = npm.Tree(self.root)
        tree._stage(self.root, "renderer", ("1.0.0", files, "test-signature"))
        self.assertTrue((tree.root / "license.js").exists())
        self.assertIn(".renderer.yml", tree.resources)
        for hidden in [".env", ".other.yml"]:
            self.assertFalse((tree.root / hidden).exists())
        self.assertIn("Actual license", "".join(tree.notices.values()))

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

    def test_scoped_cli_uses_its_own_launcher_without_overriding_a_pin(self):
        meta = {"name": "@garden/cli", "bin": {"garden": "main.js", "garden-index": "index.js"}}
        warnings = []
        self.assertEqual(choose_bin(meta, None, warnings=warnings), ("garden", "main.js"))
        self.assertTrue(warnings)
        self.assertEqual(choose_bin(meta, "garden-index"), ("garden-index", "index.js"))
        with self.assertRaisesRegex(ValueError, "--bin"):
            choose_bin(meta, "wrong")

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

    def test_alias_reuse_respects_nested_semver(self):
        with releases(
            dict(name="parent", version="2.0.0", dependencies={"compiler": "^2"}),
            dict(name="old", version="1.0.0", dependencies={"compiler": "^1"}),
            dict(name="browser", version="2.0.1"),
            dict(name="compiler", version="1.3.0"),
        ):
            tree = npm.Tree(self.root)
            direct = npm.overrides(["compiler@npm:browser@2.0.1"])
            tree.install(dict(dependencies={"old": "1.0.0", "parent": "2.0.0"}), direct=direct)
            self.assertFalse((self.root / "node_modules/parent/node_modules/compiler").exists())
            nested = self.root / "node_modules/old/node_modules/compiler/package.json"
            self.assertEqual(json.loads(nested.read_text())["version"], "1.3.0")
            self.assertEqual(len(tree.packages), 4)

    def test_versioned_archive_has_one_root(self):
        packed = archive([("Math-v2.0.2/build/cli.js", b"program")])
        files = list(npm.entries(packed, "math"))
        self.assertEqual([(str(k), v) for k, v in files], [("build/cli.js", b"program")])
        for root in ("Math-v2.0.3", "math-v2.0.2", "Other-v2.0.2"):
            with self.subTest(root=root), self.assertRaises(ValueError):
                list(
                    npm.entries(
                        archive([("Math-v2.0.2/readme.txt", b""), (root + "/code.js", b"")]), "math"
                    )
                )
        with self.assertRaises(ValueError):
            list(npm.entries(packed, "other"))

    def test_long_published_peer_range_is_still_bounded(self):
        peers = " || ".join(f"^1.{i}.0" for i in range(20))
        self.assertEqual(npm.dependencies({"peerDependencies": {"first": peers}}), {"first": peers})
        self.assertTrue(list(npm.matching(["1.17.0"], peers)))
        for spec in ("a" * 1025, " || ".join(["^1"] * 33)):
            with self.assertRaises(ValueError):
                npm.dependencies({"dependencies": {"first": spec}})

    def test_native_peer_retry_stays_within_the_declared_range(self):
        spec = {"peerDependencies": {"compiler": ">=2.1.0"}}
        variants = {"cli-linux-arm": "3.1.0", "cli-darwin-x64": "3.1.0"}
        latest = dict(name="compiler", version="3.1.0", optionalDependencies=variants)
        with releases(
            dict(name="compiler", version="2.0.0", main="old.js"),
            dict(name="compiler", version="2.4.1", main="ok.js"),
            dict(name="compiler", version="2.5.0-rc.1", main="unstable.js"),
            latest,
        ):
            tree = npm.Tree(self.root)
            tree.install(spec)
            hint = npm.native_peer(spec, tree.packages, {})
            self.assertEqual(hint, {"name": "compiler", "version": "3.1.0", "range": ">=2.1.0"})
            self.assertEqual(npm.previous_peer(hint), "compiler@2.4.1")
            self.assertIsNone(npm.previous_peer(dict(hint, range="^3")))
            self.assertIsNone(npm.native_peer(spec, tree.packages, {"compiler": "3.1.0"}))
            self.assertIsNone(npm.native_peer(spec, tree.packages * 2, {}))
            self.assertIsNone(
                npm.native_peer(dict(spec, dependencies={"compiler": "*"}), tree.packages, {})
            )
            self.assertIsNone(
                npm.native_peer(spec, [dict(tree.packages[0], nativeVariants=False)], {})
            )

    def test_launcher_requirement_requires_a_unique_published_range(self):
        def hint(spec="~2.0.1", names=("format",), deps=None, overrides=None):
            return npm.launcher_requirement(
                {"devDependencies": {"format": spec}, "dependencies": deps or {}},
                names,
                overrides or {},
            )

        self.assertEqual(hint(), {"name": "format", "range": "~2.0.1"})
        for value in (
            "latest",
            "*",
            "file:local",
            "npm:test@1.0.0",
            "1.0.1 || 3",
            "https://x.invalid",
            None,
            {},
            True,
        ):
            self.assertIsNone(hint(value))
        self.assertIsNone(hint(names=("not-offered",)))
        self.assertIsNone(hint(names=("format", "extra")))
        self.assertIsNone(hint(deps={"format": "^1"}))
        self.assertIsNone(hint(overrides={"format": "1.0.0"}))

    def test_resource_payload_uses_unencoded_bytes(self):
        tree = npm.Tree(self.root / "app")
        for name, data in [("b.wasm", b"\x00asm"), ("a.json", b"{}"), ("empty.json", b"")]:
            tree.put(tree.root / name, data)
            tree.resources.append(name)
        tree.resources.append("b.wasm")
        data = pack_resources(tree)
        offset = int.from_bytes(data[:4], "little") + 4
        self.assertEqual(data[offset:], b"{}\x00asm")
        index = json.loads(data[4:offset])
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
