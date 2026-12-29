"""Local-only tests. No downloads, imported target code or launched child processes."""

import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from py2page.catalog import catalog, render_catalog
from py2page.native import Server, arguments, source_url

SOURCE = b"""
raise RuntimeError("Target must not execute")
g = p.add_argument_group('Filters')
g.add_argument("-n", "--name", help="</script><script>bad()</script>")
g.add_argument("--swap", nargs=3, action="append")
g.add_argument("--internal", help=argparse.SUPPRESS)
g.add_argument("--password")
"""
SAMPLE = "http://127.0.0.1:23456/sample.html"
URL = "https://youtu.be/abcdefghijk?list=unused"


class CatalogTests(unittest.TestCase):
    def test_static_args(self):
        spec = catalog(
            SOURCE,
            "test.py",
            script=True,
            examples=["python test.py -n 'abc def' --swap a b c --swap x y z"],
        )
        opts = {a["flag"]: a for a in spec["options"]}
        self.assertEqual(set(opts), {"--name", "--swap", "--password"})
        self.assertEqual(opts["--name"]["group"], "Filters")
        self.assertEqual(opts["--name"]["aliases"], ["-n", "--name"])
        self.assertEqual(opts["--swap"]["arity"], 3)
        self.assertTrue(opts["--swap"]["multiple"])
        parts = spec["tasks"][0]["parts"]
        self.assertEqual([p["values"] for p in parts], [["abc def"], list("abc"), list("xyz")])
        page = render_catalog(spec)
        self.assertNotIn("</script><script>bad()", page)
        self.assertIn("connect-src 'none'", page)
        self.assertNotIn("location.hash", page)

    def test_private_fields_keep_their_shape(self):
        source = SOURCE + b'g.add_argument("-t", "--token", nargs=2)\n'
        spec = catalog(
            source,
            "demo",
            examples=["demo --password=secret-value -tprivate-key private-tail -n actual"],
        )
        parts = spec["tasks"][0]["parts"]
        self.assertEqual([p["spelling"] for p in parts], ["--password", "-t", "-n"])
        self.assertEqual([p["values"] for p in parts], [[""], ["", ""], ["actual"]])
        for value in ("secret-value", "private-key", "private-tail"):
            self.assertNotIn(value, render_catalog(spec))

    def test_unknown_and_malformed(self):
        for example in [
            "demo --unknown x",
            "demo | other",
            "other -n x",
        ]:
            with self.subTest(example=example), self.assertRaises(ValueError):
                catalog(SOURCE, "demo", examples=[example])

    def test_native_policy(self):
        self.assertEqual(source_url(SAMPLE, SAMPLE), SAMPLE)
        for bad in [
            "file:///etc/hosts",
            "http://localhost/",
            "https://youtube.com.evil/watch?v=abcdefghijk",
            "https://test@youtu.be/abcdefghijk",
            "https://youtu.be/abc",
            SAMPLE + "?p=1",
            None,
        ]:
            with self.subTest(url=bad), self.assertRaises(ValueError):
                source_url(bad, SAMPLE)

        def build(opts, ffmpeg=True):
            return arguments({"url": URL, "options": opts}, SAMPLE, ffmpeg)

        args = build({"--format": "best", "--no-playlist": True}, False)
        self.assertEqual(args[-2:], ["--", "https://www.youtube.com/watch?v=abcdefghijk"])
        self.assertEqual(args.count("--no-playlist"), 1)
        self.assertIn("--no-plugin-dirs", args)
        for opts in [
            {"--exec": "echo"},
            {"--output": "../sample"},
            {"--config-locations": "x"},
            {"--cookies-from-browser": "chrome"},
            {"--proxy": "test"},
            {"--format": "--help"},
            {"--list-formats": 1},
            {"--retries": "11"},
            {"--audio-format": "mp3"},
            {"--embed-subs": True, "--no-embed-subs": True},
        ]:
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                build(opts)
        with self.assertRaises(ValueError):
            build({"--extract-audio": True}, False)

    def test_session_boundary(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            Server(catalog(SOURCE, "demo"), Path(tmp)) as srv,
            patch("py2page.native.subprocess.Popen") as spawn,
        ):
            thread = threading.Thread(target=srv.run, daemon=True)
            thread.start()
            headers = {
                "Origin": srv.origin,
                "Authorization": srv.auth.decode(),
                "Content-Type": "application/json",
            }

            def post(endpoint, data=None, **override):
                conn = HTTPConnection("127.0.0.1", srv.server_port, timeout=3)
                try:
                    conn.request(
                        "POST", "/" + endpoint, json.dumps(data or {}), {**headers, **override}
                    )
                    return conn.getresponse().status
                finally:
                    conn.close()

            try:
                self.assertNotIn(srv.auth.split()[1], srv.page)
                self.assertEqual(post("status"), 200)
                for bad in [
                    {"Host": "bad.test"},
                    {"Origin": "null"},
                    {"Authorization": ""},
                    {"Content-Type": "text/plain"},
                ]:
                    self.assertEqual(post("run", **bad), 403)
                self.assertEqual(post("run", {"url": URL, "options": {"--exec": "test"}}), 400)
                spawn.assert_not_called()
                self.assertEqual(post("quit"), 200)
            finally:
                srv.closing = True
                thread.join(2)
            self.assertFalse(thread.is_alive())
