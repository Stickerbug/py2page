"""Classify common incompatibilities without turning program output into advice."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from py2page.cli import main
from py2page.diagnostics import classify


class DiagnosticTests(unittest.TestCase):
    def test_priority_and_unknown_logs(self):
        cases = {
            "No module named 'pwd'": "process",
            "No module named 'a_b'": "module",
            "Verification still failed after --helpers: FileNotFoundError: "
            "Command not packaged for this browser: 'git'": "process",
            "Expected exit 0, got 1: Error: Cannot find native binding": "binary",
            "Expected exit 0, got 1: Module not found in bundle: ./abc": "module",
            "Expected exit 0, got 1: usage: demo\nunexpected extra argument": "usage",
            "Expected exit 0, got 2: 3 issues": "exit",
            "demo has no compatible pure Python archive, WebAssembly wheel": "package",
            "Refusing linked, hidden or private sample: data": "private",
            "Page attempted an external request": "network",
            "No downloaded file matches all expectations": "content",
            "Task 2: Invalid form defaults or missing input": "inputs",
            "Too many entries in npm archive": "archive",
            "EvalError: Evaluating a string as JavaScript violates the policy": "codegen",
        }
        for message, code in cases.items():
            with self.subTest(message):
                self.assertEqual(classify(message)["code"], code)
        self.assertIsNone(classify("the wheel stopped turning"))
        self.assertIsNone(classify("this example does not need --js-codegen"))

    def test_json_keeps_original_message_and_separates_hint(self):
        log = "ModuleNotFoundError: No module named 'unreviewed-input'"
        for message in (log, "unknown issue"):
            with (
                redirect_stdout(io.StringIO()) as stream,
                patch("py2page.cli.candidate", side_effect=ValueError(message)),
            ):
                self.assertEqual(main(["check", "task.py", "--json"]), 2)
            report = json.loads(stream.getvalue())
            self.assertEqual(report["error"], message)
            if message == log:
                self.assertEqual(report["diagnostic"]["code"], "module")
                self.assertNotIn("unreviewed-input", report["diagnostic"]["hint"])
            else:
                self.assertNotIn("diagnostic", report)

    def test_human_readable_failure(self):
        with (
            redirect_stderr(io.StringIO()) as stream,
            patch("py2page.cli.candidate", side_effect=ValueError("No downloadable result")),
        ):
            self.assertEqual(main(["check", "task.py"]), 2)
        self.assertIn("Hint: ", stream.getvalue())
        self.assertIn("stdout", stream.getvalue())
