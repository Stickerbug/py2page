"""Check source discovery, validation and build boundaries without requiring an SDK."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from py2page.cli import parser, plan
from py2page.compiler import build_command
from py2page.project import discover
from py2page.wasm_interface import check_interface

HEADER = b"\0asm\1\0\0\0"
EXPORTS = b"\x07\x13\x02\x06memory\x02\x00\x06_start\x00\x00"


class SourceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, "utf8")
        return path

    def inspect(self, *args):
        return plan(parser().parse_args(["check", *map(str, args)]))[2]

    def test_adapt_plans_a_rust_destination_before_compiling(self):
        from py2page.adapt import PossibleDestination

        source = self.write("reverse.rs", "fn main() {}")
        input_path = self.write("rows.txt", "plum\npear\n")
        args = parser().parse_args(
            [
                "build",
                str(source),
                "-e",
                "reverse rows.txt mixed.txt",
                "-s",
                str(input_path),
                "--adapt",
            ]
        )
        args.verify = True
        with (
            patch("py2page.compiler.compile_project") as build,
            self.assertRaises(PossibleDestination),
        ):
            plan(args)
        build.assert_not_called()

    def test_go_discovery_and_flags_never_launch_a_compiler(self):
        self.write("go.mod", "module example.com/tools/v4\n")
        self.write(
            "cmd/pack/main.go",
            """package main
import "flag"
// flag.Int("ghost", 7, "ignore")
var doc = `flag.String("example", "", "sample")`
var size = flag.Uint("s", 2, "image size (pixel)")
var invert = flag.Bool("i", false, "invert black and white")
func main() {}
""",
        )
        self.write("cmd/list/main.go", "package main")
        self.write("cmd/ignore/doc_test.go", "package main")
        with patch("subprocess.Popen", side_effect=AssertionError("compiler started")):
            with self.assertRaisesRegex(ValueError, "list, pack"):
                self.inspect(self.root)
            spec = self.inspect(
                self.root / "go.mod", "-e", "pack -i -s 4 --output converted.png hello"
            )
        info = spec["compiler"]
        self.assertEqual(
            (info["driver"], info["entry"], info["source_options"]), ("go", "./cmd/pack", 2)
        )
        self.assertFalse(info["compiled"])
        self.assertIsNone(spec["engine"]["sha256"])
        self.assertNotIn(str(self.root), json.dumps(spec))
        self.assertEqual([f["kind"] for f in spec["fields"]], ["bool", "number", "output", "text"])
        self.assertEqual(spec["fields"][1]["min"], 0)
        self.assertEqual(self.inspect(self.root, "--bin", "list")["name"], "list")
        flag = self.inspect(self.root, "-e", "pack -i=false")["fields"][1]
        self.assertEqual((flag["kind"], flag["value"], flag["join"]), ("select", "false", True))

    def test_cargo_requires_cli_trust_and_uses_named_binary(self):
        self.write(
            "Cargo.toml",
            """[package]
name = "demo"
default-run = "main-tool"
[[bin]]
name = "main-tool"
path = "app/entry.rs"
""",
        )
        self.write("src/bin/other.rs", "fn main(){}")
        self.write("app/entry.rs", 'fn main(){ let _ = env!("CARGO_PKG_VERSION"); }')
        self.write("build.rs", 'fn main() {panic!("Never run during check")}')
        self.write("Cargo.lock", "")
        config = self.write("app.toml", 'script="."\ntrust_build=true\n')
        with patch("subprocess.Popen", side_effect=AssertionError("untrusted build")):
            self.assertEqual(self.inspect(self.root)["name"], "main-tool")
            self.assertEqual(self.inspect(self.root, "-e", "other")["name"], "other")
            with self.assertRaisesRegex(ValueError, "--trust-build"):
                self.inspect(self.root, "--compile")
            with self.assertRaisesRegex(ValueError, "trust_build"):
                self.inspect("-c", config, "--compile")
        with patch("shutil.which", return_value="/usr/bin/cargo"):
            args, _, out = build_command(discover(self.root), self.root / "tmp", True)
        self.assertIn("--locked", args)
        self.assertIn("--offline", args)
        self.assertEqual(out.name, "main-tool.wasm")

    def test_bad_example_rejected_before_compilation_and_no_silent_fallback(self):
        path = self.write("sample.rs", "fn main() {}")
        with patch(
            "py2page.compiler.compile_project", side_effect=AssertionError("unexpected compile")
        ):
            with self.assertRaisesRegex(ValueError, "Start each example"):
                self.inspect(path, "-e", "other data.csv", "--compile")
        with patch("shutil.which", return_value=None):
            spec = self.inspect(path)
            self.assertFalse(spec["compiler"]["on_path"])
            with self.assertRaisesRegex(ValueError, "rustup target add"):
                self.inspect(path, "--compile")

    def test_compiler_args_are_separate_from_user_input(self):
        self.write("go.mod", "module example.org/example/v10")
        self.write("main.go", "package main")
        with patch("shutil.which", return_value="/usr/bin/go"):
            args, env, _ = build_command(discover(self.root), self.root / "app.wasm", True)
        self.assertEqual(args[-1], ".")
        self.assertIn("-trimpath", args)
        self.assertIn("-mod=readonly", args)
        self.assertEqual(
            (env["GOOS"], env["GOARCH"], env["CGO_ENABLED"], env["GOPROXY"]),
            ("wasip1", "wasm", "0", "off"),
        )
        self.assertEqual(discover(self.root).binary, "example")
        self.write("Cargo.toml", "[package]\nname='demo'")
        with self.assertRaisesRegex(ValueError, "Both Go and Rust"):
            self.inspect(self.root)

    def test_wasm_tables_reject_unknown_imports_and_truncation(self):
        imported = b"\1\x16wasi_snapshot_preview1\x08fd_write\0\0"
        wasm = HEADER + b"\x02" + bytes([len(imported)]) + imported + EXPORTS
        self.assertEqual(check_interface(wasm), ["fd_write"])
        for data in (
            wasm.replace(b"fd_write", b"anything"),
            wasm[:-1],
            HEADER,
            HEADER + b"\2\x80",
            HEADER + EXPORTS + EXPORTS,
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                check_interface(data)
