"""No SDK required. File discovery, command inference and asset representation."""

import base64
import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from py2page.assets import encode, sample_assets
from py2page.cli import parser, plan
from py2page.compiler import build_command
from py2page.project import discover


class CSourceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def write(self, name, text):
        file = self.root / name
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_text(text, "utf8")
        return file

    def inspect(self, *args):
        cmd = parser().parse_args(["check", *map(str, args)])
        with patch("subprocess.Popen", side_effect=AssertionError("host command")):
            return plan(cmd)[2]

    def test_c_directory_and_getopt_cluster(self):
        self.write("Makefile", "all:\n\tfalse")
        self.write("src/library.c", '/* int main() {} */\nconst char *s = "int main() {}";')
        self.write("src/foo_test.c", "int main() {}")
        self.write("tools/other.cc", "int main() {}")
        self.write(
            "examples/convert.cpp",
            r"""
            struct option flags[] = {
                {"number", required_argument, NULL, 'n'},
                {"reverse", no_argument, NULL, 'r'}
            };
            int main(int argc, char **argv) {
                // getopt(argc, argv, "fake");
                return getopt_long(argc, argv, "rn:o:", flags, NULL);
            }""",
        )
        with self.assertRaisesRegex(ValueError, "convert, other"):
            self.inspect(self.root)
        spec = self.inspect(self.root, "-e", "convert -rn5 -oresult.png input.bmp")
        info = spec["compiler"]
        self.assertEqual(
            (info["language"], info["source_files"], info["source_options"]), ("C++", 2, 3)
        )
        self.assertFalse(info["compiled"])
        self.assertNotIn(str(self.root), json.dumps(spec))
        r, n, o, src = spec["fields"]
        self.assertEqual((r["kind"], r["cluster"], n["cluster"]), ("bool", 1, 1))
        self.assertEqual((n["kind"], n["value"], n["attached"]), ("number", "5", True))
        self.assertEqual((o["kind"], src["kind"]), ("output", "file"))

    def test_options_are_opt_in_and_only_documented_switches(self):
        path = self.write(
            "filter.c",
            r"""
            /* " --ghost   Not real\n" */
            int main() {
                puts("Usage: filter [options]\n"
                     "Format options:\n"
                     "  -h, --help    Print usage\n"
                     "  -f, --full    Full rows\n"
                     "      --trim    Trim fields\n"
                     "      --width NUM  Set column width\n"
                     "      --token   Secret option\n");
            }""",
        )
        self.assertEqual(len(self.inspect(path, "-e", "filter -f data.csv")["fields"]), 2)
        spec = self.inspect(path, "-e", "filter -f data.csv", "--more-options")
        self.assertEqual([f["key"] for f in spec["fields"]], ["-f", "--trim", "arg1"])
        extra = spec["fields"][1]
        self.assertEqual(
            (extra["kind"], extra["advanced"], extra["value"], extra["group"]),
            ("bool", True, False, "Format options"),
        )

    def test_positional_output_needs_evidence(self):
        path = self.write("convert.c", 'int main() {fopen(argv[2], "wb");}')
        fields = self.inspect(path, "-e", "convert a.txt b.bin")["fields"]
        self.assertEqual([f["kind"] for f in fields], ["file", "output"])
        sample = self.write("b.bin", "second")
        spec = self.inspect(path, "-s", sample, "-e", "convert a.txt b.bin")
        self.assertEqual([f["kind"] for f in spec["fields"]], ["file", "file"])
        path.write_text('int main(){ /* fopen(argv[2], "w"); */ write(1,argv[2],3); }')
        spec = self.inspect(path, "-e", "convert a.txt b.bin")
        self.assertEqual([f["kind"] for f in spec["fields"]], ["file", "file"])

    def test_build_plan_is_bounded_and_never_uses_host_cc(self):
        file = self.write("tool.c", "int main(){return clock();}")
        part = self.write("parts/@file.c", "int helper;")
        pattern = self.root / "parts/*.c"
        project = discover(file, include=[pattern], define=["FOO=2"])
        with patch("py2page.ctoolchain.compiler", return_value=("wasi-sdk", "/sdk/bin/clang")):
            args, _, _ = build_command(project, self.root / "app.wasm", False)
        self.assertIn("-DFOO=2", args)
        self.assertIn(str(part), args)
        self.assertIn("-lwasi-emulated-process-clocks", args)
        self.assertNotIn("@file.c", args)
        for value in ("-fplugin=x", "X=1 --flag", "@options"):
            with self.assertRaisesRegex(ValueError, "define"):
                discover(file, define=[value])
        with self.assertRaisesRegex(ValueError, "recursive"):
            discover(file, include=[self.root / "**.c"])
        with patch.dict("os.environ", {"WASI_SDK_PATH": str(self.root / "none")}):
            with self.assertRaisesRegex(ValueError, "WASI_SDK_PATH"):
                build_command(project, self.root / "app.wasm", True)

    def test_compress_only_large_samples_with_a_meaningful_saving(self):
        data = b"abcd" * 5000
        small, large = encode(b"xyz"), encode(data)
        samples = sample_assets({"small.bin": small, "big.bin": large})
        self.assertEqual(samples["small.bin"], small)
        item = samples["big.bin"]
        self.assertEqual(item["codec"], "gzip")
        self.assertEqual(gzip.decompress(base64.b64decode(item["data"])), data)
