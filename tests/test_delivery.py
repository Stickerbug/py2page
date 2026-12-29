"""Small regression tests around the three formats. No network or browser needed."""

import base64
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import zstandard as zstd

from py2page.assets import (
    CDN,
    STARTUP_SHA,
    compact_asset,
    runtime_assets,
    startup_stdlib,
    stored_stdlib,
    wheel_asset,
)
from py2page.build import Prepared, render_apps
from py2page.cli import parser, plan
from py2page.collection import collect
from py2page.output import write_page
from py2page.packages import CORE, PYODIDE, Wheel

FAKE_CORE = dict.fromkeys(CORE, b"fixture")
FAKE_CORE["pyodide-lock.json"] = b'{"info":{"python":"3.14.2"},"packages":{}}'


def example_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("pkg/__init__.py", b"hello")
        z.writestr("pkg/data", bytes(range(256)))
    return buf.getvalue()


class DeliveryTests(unittest.TestCase):
    def test_shared_wheel_data_handles_conflicts_without_install_scripts(self):
        import runpy

        from py2page.build import __file__ as build_file

        install = runpy.run_path(str(Path(build_file).parent / "web/run.py"))["install_wheel_data"]
        with tempfile.TemporaryDirectory() as folder:
            prefix = Path(folder) / "prefix"
            packages = Path(folder) / "pkgs"
            a = packages / "renderer.data"
            share = a / "data/share/templates"
            share.mkdir(parents=True)
            (share / "base.html").write_text("example")
            (a / "scripts").mkdir()
            (a / "scripts/launch").write_text("raise AssertionError")
            (a / "purelib").mkdir()
            (a / "platlib").mkdir()
            self.assertEqual(install(packages, prefix), [str(a / "purelib"), str(a / "platlib")])
            self.assertFalse((prefix / "scripts").exists())
            self.assertEqual((prefix / "share/templates/base.html").read_text(), "example")
            other = packages / "theme.data/data/share/templates"
            other.mkdir(parents=True)
            (other / "base.html").write_text("example")
            install(packages, prefix)
            (other / "base.html").write_text("conflicting template")
            with self.assertRaisesRegex(ValueError, "Conflicting shared wheel data"):
                install(packages, prefix)

    def test_shared_graphics_library_pinned_and_optional(self):
        from dataclasses import replace

        from py2page.libraries import LIBRARIES, pack, select
        from py2page.runtimes import DEFAULT, RUNTIMES

        warnings = []
        binding = {"cairocffi"}
        self.assertEqual(select({"cffi"}, DEFAULT, warnings), [])
        self.assertEqual(select(binding, RUNTIMES["3.12"], warnings), [])
        self.assertIn("ABI", warnings[-1])
        libs = select(binding, DEFAULT, warnings)
        self.assertEqual([lib["file"] for lib in libs], ["libcairo.so.2"])
        pool = {}
        pack(libs * 2, "offline", pool)
        self.assertEqual(len(pool), 1)
        self.assertIn("cairo 1.18.6", pool[libs[0]["sha256"]]["notices"])
        with self.assertRaisesRegex(ValueError, "integrity"):
            replace(LIBRARIES["cairocffi"], sha256="0" * 64).payload("offline")

    def test_text_layout_and_font_selection(self):
        from py2page.libraries import EAST_ASIAN, pack, select
        from py2page.runtimes import DEFAULT

        def pdf(sample=b"", **opts):
            samples = {"demo.html": base64.b64encode(sample).decode()}
            return select({"weasyprint"}, DEFAULT, [], samples=samples, **opts)

        plain = pdf()
        self.assertEqual(
            [x["file"] for x in plain], ["liblayout.so", "DejaVuSans.ttf", "DejaVuSans-Bold.ttf"]
        )
        with_font = [*plain, EAST_ASIAN.record()]
        self.assertEqual(pdf(language="zh"), with_font)
        self.assertEqual(pdf(cjk_font=True), with_font)
        self.assertEqual(pdf(language="zh", cjk_font=False), plain)
        self.assertEqual(pdf("中文".encode(), cjk_font=False), plain)
        # A UTF-8 code point cut by the prefix boundary should not hide earlier matches.
        self.assertEqual(pdf("海".encode() + b"a" * 49148 + "景".encode()), with_font)
        self.assertEqual(pdf(b"a" * 49152 + "試".encode()), plain)
        self.assertEqual(pdf(b"\xff" + "試".encode()), plain)
        self.assertEqual(pdf("かな".encode()), with_font)
        with self.assertRaisesRegex(ValueError, "WeasyPrint"):
            select({"cffi"}, DEFAULT, [], cjk_font=True)
        pool = {}
        pack(with_font, "compact", pool)
        self.assertEqual(len(pool), 4)
        self.assertIn("DroidSansFallbackFull 8.1.0r7", pool[EAST_ASIAN.sha256]["notices"])

    def test_compact_python_wheel_preserves_members_and_metadata(self):
        from py2page.assets import gzip_asset

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
            for i in range(60):
                archive.writestr(f"p/{i}.py", bytes(range(256)) * 10)
            archive.writestr("p.dist-info/RECORD", b"original,metadata,42")
            archive.writestr("p.dist-info/licenses/LICENSE", b"example license")
        data = buf.getvalue()
        wheel = Wheel("p", "1", "p.whl", "", hashlib.sha256(data).hexdigest(), False, data)
        original = gzip_asset(data)
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict("os.environ", PY2PAGE_CACHE=folder),
        ):
            asset = wheel_asset(wheel, "compact")
        self.assertEqual(asset["codec"], "zstd")
        self.assertLess(len(asset["data"]), len(original["data"]))
        frame = base64.b85decode(asset["data"].replace("/", "<"))
        raw = zstd.decompress(frame[: len(frame) - asset["pad"]])
        with wheel.archive() as a, zipfile.ZipFile(io.BytesIO(raw)) as b:
            self.assertEqual(a.namelist(), b.namelist())
            for name in a.namelist():
                self.assertEqual(a.read(name), b.read(name))
        self.assertEqual(wheel_asset(wheel, "offline"), original)
        wheel.builtin = True
        self.assertEqual(wheel_asset(wheel, "compact"), original)
        wheel.builtin = False
        with zipfile.ZipFile(buf, "a") as archive:
            archive.writestr("../outside", b"unsafe")
        wheel.data = buf.getvalue()
        with self.assertRaisesRegex(ValueError, "Unsafe wheel member"):
            wheel_asset(wheel, "compact")

    def test_stdlib_and_cached_compression(self):
        original = example_zip()
        raw = stored_stdlib(original)
        with zipfile.ZipFile(io.BytesIO(original)) as a, zipfile.ZipFile(io.BytesIO(raw)) as b:
            self.assertEqual(a.namelist(), b.namelist())
            for name in a.namelist():
                self.assertEqual(a.read(name), b.read(name))
                self.assertEqual(b.getinfo(name).compress_type, zipfile.ZIP_STORED)
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict("os.environ", PY2PAGE_CACHE=folder),
        ):
            asset = compact_asset(raw)
            self.assertNotIn("<", asset["data"])
            frame = base64.b85decode(asset["data"].replace("/", "<"))
            self.assertEqual(zstd.decompress(frame[: len(frame) - asset["pad"]]), raw)
            path = next((Path(folder) / "compact-v1").iterdir())
            path.write_bytes(zstd.compress(bytes(len(raw))))
            self.assertEqual(compact_asset(raw), asset)
            path.write_bytes(b"truncated")
            self.assertEqual(compact_asset(raw), asset)

    def test_lite_uses_only_fixed_urls_and_pinned_digests(self):
        assets, remote = runtime_assets(FAKE_CORE, "lite")
        self.assertFalse(assets)
        self.assertEqual(set(remote), set(CORE))
        for name, item in remote.items():
            self.assertEqual(item["url"], CDN + name)
            want = base64.b64encode(hashlib.sha256(FAKE_CORE[name]).digest()).decode()
            self.assertEqual(item["integrity"], "sha256-" + want)

    @patch("py2page.build.runtime", return_value=FAKE_CORE)
    def test_discovery_duplicates_and_mode(self, fetch):
        with tempfile.TemporaryDirectory() as folder:
            d = Path(folder)
            for file in ("a.py", "b.py", "_private.py", ".secret.py"):
                (d / file).write_text("print('ok')")
            (d / "pyproject.toml").write_text("[project]")
            _, _, info = collect([d, d / "a.py"], "compact")
            self.assertEqual([s["id"] for s in info["tools"]], ["a", "b"])
            self.assertEqual(fetch.call_count, 1)
            config = d / "a.toml"
            config.write_text('script = "a.py"\nmode = "lite"')
            apps, _, info = collect([d, d / "a.py"], "compact")
            self.assertEqual([a.spec["id"] for a in apps], ["a", "a-2"])
            self.assertTrue(all(a.spec["mode"] == "compact" for a in apps))
            for args, expected in (([], "lite"), (["--offline"], "offline")):
                _, _, item = plan(parser().parse_args(["build", "-c", str(config), *args]))
                self.assertEqual(item["mode"], expected)

    @patch("py2page.build.runtime", return_value=FAKE_CORE)
    def test_pdf_viewer_selection_sharing_and_opt_out(self, runtime):
        from py2page.pdf_preview import DIGESTS, asset, wants_pdf

        self.assertFalse(wants_pdf({"fields": [{"kind": "text", "value": "draft.pdf"}]}))
        self.assertTrue(wants_pdf({"tasks": [{"stdout": "draft.PDF"}]}))
        self.assertTrue(wants_pdf({"fields": [{"kind": "file", "accept": ".txt, .pdf"}]}))
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "page.py"
            script.write_text("print('sample')", "utf8")
            cmd = ["build", str(script), "--stdout", "book.pdf"]
            apps, _, report = plan(parser().parse_args(cmd))
            self.assertTrue(report["pdfPreview"])
            page = render_apps(apps * 2, "offline")
            self.assertEqual(page.count("pdfjsWorker ="), 1)
            self.assertIn("object-src 'none'", page)
            self.assertNotIn("'unsafe-eval'", page)
            apps, _, report = plan(parser().parse_args([*cmd, "--no-pdf-preview"]))
            self.assertFalse(report["pdfPreview"])
            self.assertNotIn("pdfjsWorker =", render_apps(apps, "offline"))
            config = script.with_suffix(".toml")
            config.write_text('script="page.py"\npdf_preview=true', "utf8")
            members, _, _ = collect([script, config], "compact")
            self.assertTrue(members[1].spec["pdfPreview"])
            config.write_text('script="page.py"\npdf_preview=1', "utf8")
            with self.assertRaisesRegex(ValueError, "pdf_preview"):
                collect([config], "compact")
        with patch.dict(DIGESTS, {"pdf.min.mjs": "0" * 64}):
            with self.assertRaisesRegex(ValueError, "checksum"):
                asset("pdf.min.mjs")

    def test_duplicate_wheels_stored_once(self):
        data = example_zip()
        digest = hashlib.sha256(data).hexdigest()
        wheel = Wheel("demo", "1", "demo.whl", "", digest, False, data)
        app = Prepared({}, {}, {}, FAKE_CORE, {"demo": wheel})
        page = render_apps([app, app], "offline")
        payload = json.loads(page.split('id="bundle">', 1)[1].split("</script>", 1)[0])
        self.assertEqual(list(payload["pool"]), [digest])
        self.assertEqual(len(payload["catalog"]), 2)
        self.assertEqual(len(payload["assets"]), len(CORE))

    def test_fast_start_integrity_and_modes(self):
        from py2page.build import ROOT

        path = ROOT / "vendor" / f"startup-{PYODIDE}.zst"
        data = zstd.decompress(path.read_bytes())
        self.assertEqual(hashlib.sha256(data).hexdigest(), STARTUP_SHA)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            self.assertGreater(len(archive.namelist()), 100)
            for filename in archive.namelist():
                self.assertTrue(filename.endswith(".pyc"))
                self.assertEqual(int.from_bytes(archive.read(filename)[4:8], "little"), 3)
        with self.assertRaisesRegex(ValueError, "pinned"):
            startup_stdlib(b"wrong version")
        with self.assertRaisesRegex(ValueError, "Fast start"):
            plan(parser().parse_args(["demo", "--fast-start", "--lite"]))
        with patch("py2page.build.runtime", return_value=FAKE_CORE):
            with tempfile.TemporaryDirectory() as folder:
                d = Path(folder)
                (d / "main.py").write_text("print(42)")
                config = d / "main.toml"
                config.write_text('script="main.py"\nfast_start=true')
                args = ["build", "-c", str(config)]
                self.assertTrue(plan(parser().parse_args(args))[2]["fast_start"])
                self.assertFalse(
                    plan(parser().parse_args(args + ["--no-fast-start"]))[2]["fast_start"]
                )
                apps, _, report = collect([d], "compact", fast_start=True)
                self.assertTrue(apps[0].spec["fast_start"] and report["fast_start"])

    def test_extension_archive_is_separate_and_protected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.html"
            archive = path.with_name("test-extension.zip")
            files = {"manifest.json": "{}", "icon.png": b"icon"}
            result = write_page(path, "test", [], with_zip=True, extension=files)
            self.assertEqual(result["extension"]["archive"], str(archive))
            with zipfile.ZipFile(path.with_suffix(".zip")) as z:
                self.assertEqual(z.namelist(), ["test.html"])
            with zipfile.ZipFile(archive) as z:
                self.assertEqual(set(z.namelist()), set(files))
            other = path.with_name("other.html")
            other.with_name("other-extension.zip").write_bytes(b"keep")
            with self.assertRaisesRegex(ValueError, "overwrite"):
                write_page(other, "page", [], with_zip=True, extension=files)
            self.assertFalse(other.exists())
            self.assertFalse(other.with_suffix(".zip").exists())

    def test_archive_protects_existing_files(self):
        with tempfile.TemporaryDirectory() as folder:
            d = Path(folder)
            archive = d / "app.zip"
            archive.write_bytes(b"private data")
            with self.assertRaises(ValueError):
                write_page(d / "app.html", "new", [], with_zip=True)
            self.assertEqual(archive.read_bytes(), b"private data")
            self.assertFalse((d / "app.html").exists())
            with self.assertRaises(ValueError):
                write_page(d / "input.html", "new", [d / "input.html"])
