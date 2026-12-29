"""No networking or execution required to test browser media selection."""

import hashlib
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from py2page import media
from py2page.cli import parser, plan

# Tiny inert declarations exercise the same AST binding as the installed wheel.
OPTIONS = b"""
p.add_argument("-F","--list-formats", action="store_true")
p.add_argument("-x","--extract-audio", action="store_true")
p.add_argument("--skip-download", "--no-download", action="store_true")
p.add_argument("--write-subs", "--write-srt", action="store_true")
p.add_argument("-f","--format")
p.add_argument("-o","--output")
p.add_argument("-P","--paths")
p.add_argument("-w","--no-overwrites", action="store_true")
p.add_argument("--cookies")
p.add_argument("--cookies-from-browser")
p.add_argument("--proxy")
p.add_argument("--exec")
p.add_argument("--audio-format")
p.add_argument("--sub-format")
p.add_argument("--sub-langs", "--srt-langs")
p.add_argument("--replace-in-metadata", nargs=3)
"""


class MediaTests(unittest.TestCase):
    def build(self, *args, digest=media.WHEEL_SHA256):
        wheel = SimpleNamespace(
            sha256=digest,
            entry=lambda command: (dict(command=command, target="demo:run"), OPTIONS),
        )
        tool = SimpleNamespace(spec={}, wheels={"yt-dlp": wheel})
        with patch.object(media, "prepare", return_value=tool):
            return plan(parser().parse_args(["check", "--package", "yt-dlp", *args]))[-1]

    def test_offline_and_online(self):
        app = self.build()
        self.assertFalse(app["media"]["links"])
        self.assertEqual(len(app["tasks"]), 4)
        self.assertEqual(app["entry"]["kind"], "media")
        spec = self.build(
            "--media-links",
            "-e",
            "yt-dlp -F https://example.invalid/secret",
            "-e",
            "yt-dlp -f 'best[height<=480]' https://example.invalid/secret",
            "-e",
            "yt-dlp --skip-download --write-subs --sub-langs en https://example.invalid/secret",
            "-e",
            "yt-dlp -x https://example.invalid/secret",
        )
        tasks = spec["tasks"]
        self.assertTrue(spec["media"]["links"])
        self.assertEqual(spec["stdout"], "formats.json")
        self.assertEqual(
            [t["entry"]["target"] for t in tasks], ["grid", "video", "captions", "audio"]
        )
        self.assertEqual(tasks[1]["fields"][0]["value"], "best[height<=480]")
        self.assertEqual(tasks[2]["fields"][0]["value"], "en")
        self.assertNotIn("secret", json.dumps(spec))
        self.assertFalse(
            media.matches(dict(package="yt-dlp", example="yt-dlp --load-info-json clip.json"))
        )

    def test_download_preset_requires_explicit_plain_public_url(self):
        address = "https://courses.example.invalid/download/open-1"
        spec = self.build("--download-url", address)
        self.assertEqual(spec["media"]["downloadURL"], address)
        self.assertTrue(spec["media"]["links"])
        for bad in (
            "http://example.org/x",
            "https://127.0.0.1/x",
            "https://localhost/x",
            "https://a:b@site.invalid/x",
            "https://video.invalid:444/x",
            "https://youtu.be/demo1234567",
            "https://a.example/../x",
            address + "?token=secret",
            address + "#secret",
            address + "%20secret",
        ):
            with self.subTest(url=bad), self.assertRaisesRegex(ValueError, "shareable") as err:
                self.build("--download-url", bad)
            self.assertNotIn("secret", str(err.exception))
        with self.assertRaises(ValueError):
            self.build("--download-url", address, "--media-session")
        with self.assertRaisesRegex(ValueError, "original video"):
            self.build("--download-url", address, "-e", "yt-dlp -F https://example.invalid/watch")

    def test_sign_in_stays_on_one_configured_site(self):
        for args in (
            ("--download-url", "https://school.example.invalid/lesson"),
            ("--media-session",),
        ):
            spec = self.build(*args, "--sign-in-path", "/account/login")
            self.assertEqual(spec["media"]["signInPath"], "/account/login")
        with self.assertRaisesRegex(ValueError, "requires"):
            self.build("--media-links", "--sign-in-path", "/login")
        for bad in (
            "https://elsewhere.invalid/",
            "//elsewhere.invalid/",
            "/login?key=secret",
            "/login#secret",
            "/%2fredirect",
            "/foo/../login",
            "/a\\b",
            "/a//b",
            "cookies.txt",
            "",
        ):
            with self.subTest(path=bad), self.assertRaisesRegex(ValueError, "plain") as err:
                self.build("--media-session", "--sign-in-path", bad)
            self.assertNotIn("secret", str(err.exception))

    def test_browser_session_is_explicit_and_separate(self):
        self.assertFalse(self.build("--media-links")["media"]["session"])
        spec = self.build("--media-session", "-e", "yt-dlp https://example.invalid/clip?hidden=1")
        self.assertTrue(spec["media"]["session"])
        self.assertNotIn("hidden=1", json.dumps(spec))
        with self.assertRaisesRegex(ValueError, "Media access"):
            plan(parser().parse_args(["build", "--media-session", "--package", "another"]))
        spec = self.build(
            "--media-session", "-e", "yt-dlp --cookies cookies.txt https://example.invalid/clip"
        )
        self.assertNotIn("cookies.txt", json.dumps(spec))
        self.assertEqual(spec["tasks"][0]["bindings"][0]["status"], "unavailable")
        self.assertTrue(spec["media"]["session"])

    def test_preserve_known_options_without_executing_them(self):
        for arg in [
            "--exec private-value",
            "--cookies private-value",
            "--cookies-from-browser private-value",
            "--proxy https://private-value.invalid",
            "--write-subs",
            "--format arbitrary",
            "--output ../private-value",
            "--extract-audio --audio-format mp3",
            "--replace-in-metadata title private-value replacement",
        ]:
            with self.subTest(arg=arg):
                spec = self.build(
                    "--media-links", "-e", f"yt-dlp {arg} https://example.invalid/media"
                )
                fields = spec["tasks"][0]
                self.assertNotIn("private-value", json.dumps(spec))
                self.assertIn(
                    fields["bindings"][-1]["status"], {"value", "unavailable", "combination"}
                )
                self.assertIn(fields["bindings"][-1]["flag"], " ".join(spec["warnings"]))

    def test_automatic_binding_without_turning_on_network_access(self):
        spec = self.build(
            "-e",
            "yt-dlp -f best -f 'b[height<=540]' -o 'part.%(ext)s' https://example.invalid/clip",
            "-e",
            "yt-dlp -f best https://example.invalid/clip",
            "-e",
            "yt-dlp --no-download --write-srt --srt-langs pt-BR https://example.invalid/clip",
        )
        one, two, sub = spec["tasks"]
        self.assertFalse(spec["media"]["links"])
        self.assertNotEqual(one["id"], two["id"])
        self.assertEqual(one["bindings"][0]["status"], "overridden")
        self.assertEqual(one["fields"][0]["value"], "best[height<=540]")
        self.assertEqual(one["fields"][-1]["value"], "part")
        self.assertEqual(two["fields"][0]["value"], "best")
        self.assertEqual(sub["fields"][0]["value"], "pt-BR")
        self.assertEqual(sub["bindings"][-1]["spelling"], "--srt-langs")
        self.assertNotIn("example.invalid", json.dumps(spec))

    def test_directory_options_require_permission_and_keep_relative_names(self):
        cmd = "yt-dlp -P unused -P 'home:Clips/Day 1' -w https://example.invalid/v"
        spec = self.build("-e", cmd)
        task = spec["tasks"][0]
        self.assertEqual(task["folder"], ["Clips", "Day 1"])
        self.assertTrue(task["noOverwrites"])
        self.assertEqual(
            [b["status"] for b in task["bindings"]], ["overridden", "permission", "permission"]
        )
        self.assertIn("picker", " ".join(spec["warnings"]))
        self.assertNotIn("unused", json.dumps(spec))
        for path in [
            "/Users/private",
            "../private",
            r"C:\private",
            r"abc\..\private",
            "temp:private",
            "private//more",
            "private/.",
        ]:
            with self.subTest(path=path):
                spec = self.build("-e", f"yt-dlp -P '{path}' https://example.invalid/v")
                self.assertNotIn("private", json.dumps(spec))
                self.assertEqual(spec["tasks"][0]["bindings"][0]["status"], "value")

    def test_session_origin_is_a_single_site(self):
        good = "https://Files.School.test/"
        spec = self.build("--media-session", "--media-origin", good, "--sign-in-path", "/account")
        self.assertEqual(spec["media"]["origin"], "https://files.school.test")
        self.assertIn("X-Media-Session", spec["warnings"][0])
        with self.assertRaisesRegex(ValueError, "--media-session"):
            self.build("--media-links", "--media-origin", good)
        for bad in (
            "https://*.school.test",
            good + "file",
            good + "?user=1",
            "http://files.school.test",
            "https://user@files.school.test",
            "https://127.0.0.1",
            "https://files.school.test:9000",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.build("--media-session", "--media-origin", bad)

    def test_optional_extension_keeps_html_offline(self):
        spec = self.build("--media-extension", "https://FILES.school.test/")
        self.assertEqual(spec["extension"], {"origin": "https://files.school.test"})
        self.assertEqual(spec["media"], {"links": False, "session": False})
        for bad in (
            "https://*.school.test",
            "https://files.school.test/video",
            "https://127.0.0.1",
            "http://files.school.test",
            "https://user@school.test",
            "https://files.school.test?secret",
            "https://youtu.be",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.build("--media-extension", bad)
        for extra in (
            ["--download-url", "https://files.school.test/file"],
            ["--sign-in-path", "/account"],
            ["--media-origin", "https://files.school.test"],
        ):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                self.build("--media-extension", "https://files.school.test", *extra)
        with self.assertRaisesRegex(ValueError, "yt-dlp"):
            plan(
                parser().parse_args(
                    [
                        "check",
                        "--media-extension",
                        "https://files.school.test",
                        "--package",
                        "other",
                    ]
                )
            )

    def test_rejects_scope_expansion(self):
        with self.assertRaises(ValueError):
            self.build("--media-links", digest="0" * 64)
        with self.assertRaises(ValueError):
            self.build("--media-links", "--with", "untrusted")
        with self.assertRaises(ValueError):
            plan(parser().parse_args(["build", "--media-links", "--package", "another"]))
        for arg in ["--missing x", "-x -F", "--format", "--replace-in-metadata title"]:
            with self.subTest(arg=arg), self.assertRaises(ValueError):
                self.build("--media-links", "-e", f"yt-dlp {arg} https://example.invalid/media")

    def test_mediabunny_distribution(self):
        module = Path(media.__file__).parent / "vendor" / "mediabunny-1.66.8.js"
        self.assertEqual(
            hashlib.sha256(module.read_bytes()).hexdigest(),
            "e3792bdb58f6ea8de3d74a30b380057661a7621447a54df21090a0b3c8da8d8b",
        )
