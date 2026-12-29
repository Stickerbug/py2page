"""Configuration boundaries for retries, analysis and local, integrity-checked builds."""

import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from py2page.adapt import (
    PossibleDestination,
    adapted,
    additional_dependency,
    browser_dependency,
    declared_extra,
    declared_module,
    detect_destination,
    javascript_suggestion,
    portable_command,
    previous_python,
    suggestion,
)
from py2page.cli import parser, settings
from py2page.entrypoints import converter, sample_command, selected_source
from py2page.helpers import helper_programs
from py2page.packages import fetch
from py2page.resolver import Conflict, Edge
from py2page.verify import CommandError


class AdaptationTests(unittest.TestCase):
    def test_onnx_web_needs_a_missing_runtime_and_an_unresolved_dependency(self):
        err = CommandError("ModuleNotFoundError: No module named 'onnxruntime'")
        self.assertIsNone(suggestion(err, {}))
        err.omitted = ["onnxruntime"]
        self.assertEqual(suggestion(err, {"task_only": True})[0], "onnx_runtime")
        self.assertIsNone(suggestion(err, {"onnx_runtime": False}))
        self.assertIsNone(suggestion(err, {"auto_deps": False}))

    def test_thread_pool_and_nested_build_require_evidence(self):
        err = CommandError(
            "multiprocessing/pool.py ThreadPool(2) No module named '_multiprocessing'"
        )
        self.assertEqual(suggestion(err, {})[0], "serial_threads")
        self.assertIsNone(suggestion(err, {"serial_threads": False}))
        self.assertIsNone(
            suggestion(
                CommandError("multiprocessing/pool.py Pool(2) No module named '_multiprocessing'"),
                {},
            )
        )
        problem = CommandError("project_wheel_metadata build/env.py No module named 'venv'")
        self.assertEqual(suggestion(problem, {})[0], "helpers")
        self.assertIsNone(suggestion(problem, {"helpers": False, "task_only": False}))

    def test_never_retry_jupyter_background_loop_serially(self):
        from py2page.diagnostics import classify

        trace = "self.__runner_thread.start()\nRuntimeError: can't start new thread"
        self.assertIsNone(suggestion(CommandError(trace), {"task_only": True}))
        hint = classify(trace)
        self.assertEqual(hint["code"], "kernel")
        self.assertIn("--notebook-kernel", hint["hint"])
        self.assertEqual(
            suggestion(CommandError("can't start new thread"), {})[0], "serial_threads"
        )

    def test_multiple_expected_exit_codes(self):
        args = parser().parse_args(["verify", "page.html", "--exit-code", "0,2,2"])
        self.assertEqual(args.exit_code, (0, 2))
        self.assertEqual(
            parser().parse_args(["verify", "page.html", "--exit-code", "1"]).exit_code, 1
        )
        from py2page.verify import exit_codes

        for bad in ("", "0,", "0,*", "0, 2", ",1", "1,2,0x3", "1," * 16 + "1"):
            with self.assertRaises(ValueError):
                exit_codes(bad)

    def test_retry_only_changes_known_switches(self):
        args = parser().parse_args(
            ["check", "--adapt", "--package", "demo==1", "-e", "demo --a", "--expect", "test"]
        )
        observed = []

        def attempt(options):
            self.assertTrue(options.verify)
            self.assertEqual(options.expect, ["test"])
            observed.append(settings(options))
            if len(observed) == 1:
                raise Conflict("missing", "dep", [Edge(None, "demo")])
            if len(observed) == 2:
                raise CommandError("Command not packaged for this browser: 'jq'")
            if len(observed) == 3:
                raise CommandError("RuntimeError: can't start new thread")
            return [], [], {"warnings": []}, "working page"

        original = settings(args)
        _, _, spec, html = adapted(args, original, attempt)
        self.assertEqual(html, "working page")
        self.assertEqual(spec["adaptation"]["attempts"], 4)
        self.assertEqual(observed[0], {"package": "demo==1", "example": ["demo --a"]})
        self.assertEqual(
            observed[-1], dict(original, task_only=True, helper_tools=["jq"], serial_threads=True)
        )
        self.assertEqual(original, settings(args))
        self.assertFalse(args.verify)

    def test_no_retries_on_content_or_direct_dependency_failures(self):
        msg = "can't start new thread"
        self.assertIsNone(suggestion(ValueError(msg), {}))
        self.assertIsNone(suggestion(CommandError(msg), {"serial_threads": False}))
        self.assertIsNone(suggestion(Conflict("unknown", "dep", [Edge(None)]), {}))
        self.assertIsNone(suggestion(Conflict("unknown", "dep", [Edge(None, "x", True)]), {}))
        self.assertIsNone(
            suggestion(CommandError("Command not packaged for this browser: 'arbitrary'"), {})
        )
        self.assertIsNone(
            suggestion(
                CommandError("Command not packaged for this browser: 'jq'"), {"helpers": False}
            )
        )
        self.assertIsNone(suggestion(CommandError("pip install omitted --js-codegen"), {}))
        for msg in [
            "No module named 'grp'",
            "No module named 'venv'",
            "invalid mode: 'rU'",
            "cannot import name 'openpty' from 'os'",
        ]:
            self.assertEqual(suggestion(CommandError(msg), {})[0], "task_only")

    def test_reject_wrong_source_and_repeated_retries(self):
        for cmd in [
            ["--package", "app"],
            ["--npm", "js"],
            ["--tool", "jq", "-e", "jq ."],
        ]:
            args = parser().parse_args(["check", "--adapt", *cmd])
            with self.assertRaisesRegex(ValueError, "Python, JavaScript or WASI example"):
                adapted(args, settings(args), self.fail)
        calls = []

        def fails(options):
            calls.append(options.serial_threads)
            raise CommandError("can't start new thread")

        args = parser().parse_args(["check", "--adapt", "run.py", "-e", "python run.py"])
        with self.assertRaisesRegex(ValueError, "after --serial-threads"):
            adapted(args, settings(args), fails)
        self.assertEqual(calls, [None, True])

    def test_javascript_retry_only_exposes_declared_and_verified_modules(self):
        module = dict(name="npm-parser", version="2.0.1", direct=True)
        error = "Error: Module not found in bundle: npm-parser"
        self.assertEqual(declared_module(error, [module]), "npm-parser@2.0.1")
        alias = dict(module, alias="@local/plugin")
        self.assertEqual(
            declared_module("Failed to resolve module specifier '@local/plugin'", [alias]),
            "@local/plugin@npm:npm-parser@2.0.1",
        )
        for text in [
            error + "@9",
            error + "/child",
            error + ";exec",
            error + "\n" + error + "2",
            "Module not found in bundle: npm-parser-other",
            "enable --js-codegen",
        ]:
            self.assertIsNone(declared_module(text, [module]))
        self.assertIsNone(declared_module(error, [dict(module, direct=False)]))
        args = parser().parse_args(["check", "--npm", "tool", "--adapt", "-e", "tool -a"])

        def attempt(opt):
            self.assertTrue(opt.verify)
            self.assertFalse(opt.js_codegen)
            if not opt.dependencies:
                problem = CommandError(error)
                problem.module_pin = declared_module(error, [module])
                raise problem
            self.assertEqual(settings(opt)["dependencies"], ["npm-parser@2.0.1"])
            return [], [], {"warnings": []}, "valid page"

        _, _, spec, _ = adapted(args, settings(args), attempt)
        self.assertEqual(spec["adaptation"]["changes"][0]["flag"], "--with npm-parser@2.0.1")

    def test_only_api_errors_can_trigger_native_peer_retry(self):
        config = {"npm": "example"}
        message = "TypeError: Cannot read properties of undefined (reading 'target')"
        err = CommandError(message)
        err.native_peer = {"name": "compiler", "range": ">=1.0.0", "version": "2.0.0"}
        with patch("py2page.npm.previous_peer", return_value="compiler@1.9.0") as resolve:
            for options in (
                {},
                dict(config, dependencies=["compiler@latest"]),
                dict(config, auto_deps=False),
            ):
                self.assertIsNone(javascript_suggestion(err, options))
            err.diagnostics = "Cannot read file 'main.js'"
            self.assertIsNone(javascript_suggestion(err, config))
            resolve.assert_not_called()
            err.diagnostics = message
            self.assertEqual(javascript_suggestion(err, config)[0], "modules")
            self.assertEqual(err.module_pin, "compiler@1.9.0")

    def test_native_retry_requires_a_matching_publisher_and_release(self):
        from py2page.engines import ENGINES
        from py2page.packages import SourceLimit

        version = ENGINES["biome"].version
        cfg = {"npm": "@biomejs/biome@" + version, "example": ["biome format --write code.ts"]}
        problem = CommandError("Cannot run a native executable")
        problem.browser_root = ("@biomejs/biome", version)
        self.assertEqual(portable_command(problem, cfg), ("tool", "biome"))
        for overrides in [
            {"npm": "wrong@" + version},
            {"npm": "@biomejs/biome@0.1.0"},
            {"auto_deps": False},
            {"js_codegen": True},
            {"dependencies": ["x"]},
            {"example": []},
            {"fields": {"x": {}}},
        ]:
            self.assertIsNone(portable_command(problem, {**cfg, **overrides}))
        error = SourceLimit("ruff", ENGINES["ruff"].version, "size")
        request = {"package": "ruff", "example": ["ruff check -"]}
        self.assertEqual(portable_command(error, request), ("tool", "ruff"))
        self.assertIsNone(portable_command(error, {**request, "package": "ruff==0.0.1"}))
        self.assertIsNone(portable_command(error, {**request, "package": "ruff[tool]"}))

    def test_wasi_command_retry_obeys_release_and_dependency_scope(self):
        from py2page.packages import SourceLimit
        from py2page.wasi_ports import WASI_PORTS

        for name, port in WASI_PORTS.items():
            if port.npm:
                error = CommandError("Unavailable native compiler", port.native_failure)
                error.browser_root = (port.npm, port.version)
                req = {"npm": port.npm + "@" + port.version, "example": [name + " file.ts"]}
                self.assertEqual(portable_command(error, req), ("tool", name))
                self.assertIsNone(portable_command(error, dict(req, npm=port.npm + "@5.9.3")))
                unrelated = CommandError("TS2322: Type mismatch")
                unrelated.browser_root = error.browser_root
                self.assertIsNone(portable_command(unrelated, req))
                self.assertIsNone(portable_command(error, dict(req, auto_deps=False)))
                self.assertIsNone(
                    portable_command(
                        Conflict("missing", name, [Edge(None)]),
                        {"package": name, "example": req["example"]},
                    )
                )
                continue
            cfg = {"package": name + "==" + port.version, "example": [name + " input.csv"]}
            missing = Conflict("unsupported", name, [Edge(None)])
            self.assertEqual(portable_command(missing, cfg), ("tool", name))
            self.assertIsNone(portable_command(missing, dict(cfg, package=name + "<1")))
            self.assertIsNone(portable_command(missing, dict(cfg, dependencies=["other"])))
            nested = Conflict("unsupported", name, [Edge(None, "parent")])
            self.assertIsNone(portable_command(nested, cfg))
            self.assertIsNone(portable_command(SourceLimit(name, "0.0.1", "size"), cfg))

    def test_only_the_named_issuer_can_switch_from_an_oversized_native_archive(self):
        from py2page.engines import ENGINES
        from py2page.npm import ArchiveLimit

        for tool, name in (
            ("mmdc", "@mermaid-js/mermaid-cli"),
            ("tailwindcss", "@tailwindcss/cli"),
        ):
            version = ENGINES[tool].version
            cfg = {"npm": name, "example": [tool + " -i -"]}
            error = ArchiveLimit("size")
            self.assertIsNone(portable_command(error, cfg))
            error.browser_root = (name, version)
            self.assertEqual(portable_command(error, cfg), ("tool", tool))
            error.browser_root = (name, version + "-rc.1")
            self.assertIsNone(portable_command(error, cfg))

    def test_script_compatibility_respects_explicit_opt_out(self):
        error = Conflict("Only Python 2", "tool", [Edge(None)])
        self.assertIsNone(suggestion(error, {}))
        error.legacy = True
        self.assertEqual(suggestion(error, {})[0], "task_only")
        self.assertIsNone(suggestion(error, {"task_only": False}))

    def test_portable_retry_keeps_toml_and_expectations(self):
        with tempfile.TemporaryDirectory() as raw:
            cfg = Path(raw) / "page.toml"
            cfg.write_text('npm="rollup@5.2.1"\nexample="rollup app.js"\ntitle="Bundle"')
            args = parser().parse_args(
                ["build", "--adapt", "-c", str(cfg), "--expect", "const answer"]
            )

            def attempt(options):
                config = settings(options)
                if config["npm"] == "rollup@5.2.1":
                    e = CommandError("unsupported native Rollup build")
                    e.browser_root = ("rollup", "5.2.1")
                    raise e
                self.assertEqual(config["npm"], "@rollup/wasm-node@5.2.1")
                self.assertEqual(config["title"], "Bundle")
                self.assertEqual(config["example"], "rollup app.js")
                self.assertEqual(options.expect, ["const answer"])
                self.assertTrue(options.verify)
                return [], [], {"warnings": []}, "page"

            _, _, spec, _ = adapted(args, settings(args), attempt)
            self.assertEqual(spec["adaptation"]["attempts"], 2)

    def test_adapt_accepts_sample_only(self):
        args = parser().parse_args(
            ["check", "--adapt", "--package", "project==1.0", "-s", "input.txt"]
        )

        def attempt(opt):
            self.assertTrue(opt.verify)
            self.assertEqual(settings(opt)["sample"], [Path("input.txt")])
            return [], [], {"warnings": []}, "page"

        _, _, spec, _ = adapted(args, settings(args), attempt)
        self.assertEqual(spec["adaptation"]["attempts"], 1)

    def test_adapt_checks_all_examples_but_respects_explicit_task(self):
        for extra, expected in [([], "all"), (["--task", "1"], 1), (["--task", "2"], 2)]:
            args = parser().parse_args(
                ["check", "--adapt", "run.py", "-e", "run.py a", "-e", "run.py b", *extra]
            )

            def attempt(options):
                self.assertEqual(options.task, expected)
                return [], [], {"warnings": []}, "page"

            adapted(args, settings(args), attempt)

    def test_only_known_legacy_apis_choose_an_older_compatible_runtime(self):
        err = CommandError("module 'pkgutil' has no attribute 'find_loader'")
        self.assertIsNone(previous_python(err))
        err.python = "3.14.2"
        self.assertEqual(previous_python(err), "3.13")
        self.assertIsNone(suggestion(err, {"python": "3.14"}))
        err.python = "3.12.7"
        self.assertIsNone(previous_python(err))
        for log in [
            "pip install --python 3.11",
            "cannot import name 'Num' from 'another_module'",
            "No module named 'arbitrary'",
        ]:
            err = CommandError(log)
            err.python = "3.14.2"
            self.assertIsNone(previous_python(err))
        failure = CommandError("No module named 'cgi'")
        failure.python = "3.14.2"
        args = parser().parse_args(["build", "sample.py", "--adapt", "-e", "sample.py test"])

        def attempt(options):
            if options.python is None:
                raise failure
            self.assertEqual(settings(options)["python"], "3.12")
            return [], [], {"warnings": []}, "page"

        spec = adapted(args, settings(args), attempt)[2]
        self.assertEqual(spec["adaptation"]["changes"][0]["flag"], "--python 3.12")

    def test_unambiguous_destination_is_confirmed_by_a_real_file(self):
        args = parser().parse_args(
            ["check", "app.py", "-e", "app.py in.txt -F saved.txt", "--adapt", "-s", "in.txt"]
        )
        source = dict(
            kind="file", key="arg1", path="in.txt", sample="in.txt", required=True, value="in.txt"
        )
        target = dict(kind="file", key="-F", path="saved.txt", required=True, value="saved.txt")
        sample = dict(fields=[source, target], stdout="output.txt")
        with self.assertRaises(PossibleDestination):
            detect_destination(args, sample, settings(args))
        for change in (
            {"fields": [target]},
            {"fields": [source, target, dict(target, key="arg3")]},
            {"tasks": [sample]},
            {"stdout": "saved.txt"},
        ):
            detect_destination(args, {**sample, **change}, settings(args))
        detect_destination(args, sample, {**settings(args), "fields": {"-F": {"kind": "file"}}})

        def attempt(options):
            if not options.output_arg:
                detect_destination(options, sample, settings(options))
            self.assertEqual(settings(options)["fields"], {"-F": {"kind": "output"}})
            return [], [], {"warnings": [], "verification": {"files": [{"path": filename}]}}, "page"

        filename = "output.txt"
        with self.assertRaisesRegex(ValueError, "did not write"):
            adapted(args, settings(args), attempt)
        filename = "saved.txt"
        spec = adapted(args, settings(args), attempt)[2]
        self.assertEqual(spec["adaptation"]["changes"][0]["flag"], "--output-arg=-F")
        self.assertIsNone(args.output_arg)
        direct = parser().parse_args(["check", "app.py", "--output-arg=-F"])
        self.assertEqual(settings(direct)["fields"], {"-F": {"kind": "output"}})

    def test_shared_destinations_require_identical_roles_and_confirm_each_download(self):
        args = parser().parse_args(
            [
                "check",
                "reverse.wasm",
                "--adapt",
                "-s",
                "rows.txt",
                "-e",
                "reverse rows.txt a.txt",
                "-e",
                "reverse rows.txt b.txt",
            ]
        )
        cfg = settings(args)
        self.assertEqual(cfg["wasm"], Path("reverse.wasm"))
        self.assertNotIn("script", cfg)
        source = dict(kind="file", key="arg1", sample="rows.txt", value="rows.txt")

        def example(filename, key="arg2"):
            target = dict(kind="file", key=key, value=filename, path=filename, required=True)
            return dict(fields=[source, target], stdout="output.txt")

        sample = dict(tasks=[example("a.txt"), example("b.txt")])
        args.task = 1
        detect_destination(args, sample, cfg)
        args.task = "all"
        for task in [example("b.txt", "arg3"), dict(fields=[source])]:
            detect_destination(args, dict(tasks=[example("a.txt"), task]), cfg)

        def attempt(options):
            if not options.output_arg:
                detect_destination(options, sample, cfg)
            self.assertEqual(options.output_arg, ["arg2"])
            jobs = [{"files": [{"path": p}]} for p in paths]
            return [], [], {"warnings": [], "verification": {"tasks": jobs}}, "page"

        paths = ["a.txt"]
        with self.assertRaisesRegex(ValueError, "every task"):
            adapted(args, cfg, attempt)
        paths.append("a.txt")
        with self.assertRaisesRegex(ValueError, "did not write b.txt"):
            adapted(args, cfg, attempt)
        paths[1] = "b.txt"
        self.assertEqual(adapted(args, cfg, attempt)[2]["adaptation"]["attempts"], 2)

    def test_native_diagnostics_cannot_request_python_or_js_settings(self):
        for source in ("reverse.rs", "convert.wasm", "upper.c", "work.go"):
            args = parser().parse_args(["check", source, "--adapt", "-e", "app sample.txt"])

            def attempt(options):
                self.assertFalse(options.task_only or options.serial_threads or options.js_codegen)
                raise CommandError("can't start new thread")

            with self.assertRaisesRegex(CommandError, "can't start new thread"):
                adapted(args, settings(args), attempt)

    def test_sample_extension_only_picks_unique_conversions(self):
        commands = ["yaml2json", "json2yaml", "pdf2txt.py", "markdown-to-html", "other"]
        for extension, expected in [
            ("YML", "yaml2json"),
            ("JSON", "json2yaml"),
            ("pdf", "pdf2txt.py"),
            ("md", "markdown-to-html"),
        ]:
            self.assertEqual(converter(commands, ["a." + extension]), expected)
        self.assertIsNone(converter(commands + ["yaml2toml"], ["a.yaml"]))
        self.assertIsNone(converter(commands, ["a.pdf", "b.pdf"]))
        self.assertIsNone(converter(commands, ["a.txt"]))

    def test_extras_require_published_metadata_and_no_explicit_selection(self):
        options = ["lite", "full", "dev", "arch"]
        message = "Install Garden[full] or garden[lite]."
        self.assertEqual(declared_extra(message, "garden", options), "lite")
        self.assertIsNone(declared_extra(message, "other", options))
        self.assertEqual(declared_extra("garden[lite, arch]", "garden", options), "arch,lite")
        self.assertIsNone(declared_extra("garden[lite, dev]", "garden", options))
        self.assertIsNone(declared_extra("garden[lite, surprise]", "garden", options))
        self.assertIsNone(declared_extra(message, "garden", ["dev"]))
        for guess in (
            "garden[lite] or garden[arch]",
            "garden[dev]",
            "pip install attack[lite]",
            "garden[a;b]",
        ):
            self.assertIsNone(declared_extra(guess, "garden", options))
        err = CommandError(message)
        err.extra = "lite"
        config = dict(package="garden==1.4")
        self.assertEqual(additional_dependency(err, config), "garden[lite]==1.4")
        for update in (
            dict(auto_deps=False),
            dict(package="garden[full]"),
            dict(dependencies=["Garden<2"]),
        ):
            self.assertIsNone(additional_dependency(err, {**config, **update}))
        legacy = CommandError("ModuleNotFoundError: No module named 'pkg_resources'")
        self.assertEqual(additional_dependency(legacy, config), "setuptools==80.9.0")
        self.assertIsNone(additional_dependency(legacy, dict(dependencies=["setuptools>=81"])))
        self.assertIsNone(additional_dependency(CommandError("No module named 'evil'"), config))

    def test_git_helper_and_javascript_aliases_are_narrow_retries(self):
        err = CommandError("unrelated", "Command not packaged for this browser: 'git'")
        self.assertEqual(suggestion(err, {})[0], "helper_tools")
        self.assertIsNone(suggestion(err, {"helpers": False}))
        self.assertIsNone(suggestion(err, {"helper_tools": ["git"]}))
        msg = "Failed to load native binding. Try package forged@1.0.0"
        swc = {"name": "@swc/core", "version": "1.9.0", "direct": True}
        target = "@swc/core@npm:@swc/wasm@1.9.0"
        self.assertEqual(browser_dependency(msg, [swc]), target)
        for invalid in [
            {"direct": False},
            {"name": "other"},
            {"alias": "foo"},
            {"version": "latest"},
        ]:
            self.assertIsNone(browser_dependency(msg, [{**swc, **invalid}]))
        self.assertIsNone(
            browser_dependency(msg + " native Rollup build", [swc, {**swc, "name": "rollup"}])
        )
        err.module_pin = target
        err.wasm_adapter = True
        self.assertEqual(javascript_suggestion(err, {})[0], "modules")
        self.assertIsNone(javascript_suggestion(err, {"auto_deps": False}))
        self.assertIsNone(javascript_suggestion(err, {"dependencies": ["@swc/core@1.8.0"]}))

    def test_nested_xml_adapter_is_release_gated_and_has_an_opt_out(self):
        message = 'Could not find module root given file: "blob:null/placeholder"'
        module = dict(name="node-expat", version="2.4.1")
        pin = "node-expat@npm:expat-wasm@5.0.2"
        self.assertEqual(browser_dependency(message, [module]), pin)
        for wrong in (
            [],
            [dict(module, alias="other")],
            [dict(module, version="2.4.2")],
            [module, module],
        ):
            self.assertIsNone(browser_dependency(message, wrong))
        self.assertIsNone(browser_dependency("other binding failed", [module]))
        err = CommandError(message)
        err.module_pin = pin
        err.wasm_adapter = True
        self.assertIsNone(javascript_suggestion(err, {"dependencies": ["node-expat@2.4.1"]}))
        self.assertIsNone(javascript_suggestion(err, {"auto_deps": False}))

    def test_sample_inference_requires_a_unique_matching_operation(self):
        samples = ["leaf.svg"]
        bins = ["svg-inspect", "svg2png", "svg2pdf"]
        self.assertEqual(sample_command(bins, samples, "shapes"), "svg-inspect")
        self.assertIsNone(sample_command(bins + ["svg-parse"], samples, "shapes"))
        self.assertIsNone(sample_command(bins, ["leaf.pdf"], "shapes"))
        self.assertIsNone(sample_command(bins, samples * 2, "shapes"))

    def test_helper_registry(self):
        registry = {"commands": {"app": "x:app"}}
        self.assertEqual(helper_programs({"helper_tools": ["jq"]}, registry), {})
        self.assertEqual(registry["tools"]["jq"]["kind"], "builtin")
        for name in ["python", "python3", "app", "bad$"]:
            with self.assertRaisesRegex(ValueError, "Duplicate|simple names"):
                helper_programs({"helper_wasm": [Path(name + ".wasm")]}, registry)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            helper_programs({"helper_tools": ["jq", "jq"]}, registry)
        with self.assertRaisesRegex(ValueError, "jq"):
            helper_programs({"helper_tools": ["custom"]}, registry)

    def test_ocr_helper_uses_language_codes_and_respects_opt_out(self):
        err = CommandError("tesseract is not installed or it's not in your PATH.")
        self.assertEqual(suggestion(err, {})[0], "helper_tools")
        self.assertIsNone(suggestion(err, {"helpers": False}))
        cfg = {"helper_tools": ["tesseract"], "example": "pytesseract -l chi_sim+eng note.png"}
        registry = {"commands": {}}
        helper_programs(cfg, registry)
        self.assertEqual(list(registry["tools"]["tesseract"]["models"]), ["chi_sim", "eng"])
        helper_programs(dict(cfg, ocr_languages=["fra"]), registry)
        self.assertEqual(list(registry["tools"]["tesseract"]["models"]), ["fra"])

    def test_only_analyze_relevant_launchers(self):
        source = b"""
def unused(): pass
def app(): return shared()
def shared(): return 1
@decorate
def callback(): pass
"""
        commands = {key: "mod:" + key for key in ("unused", "app", "shared", "callback")}
        selected = selected_source(source, "mod:app", commands)
        self.assertNotIn(b"unused", selected)
        for key in ("def app", "def shared", "def callback"):
            self.assertIn(key.encode(), selected)
        self.assertEqual(len(source.splitlines()), len(selected.splitlines()))
        self.assertEqual(source, selected_source(source, "mod:missing", commands))

    def test_offline_cache_never_fetches_or_skips_integrity(self):
        url = "https://pypi.org/pypi/demo/json"
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, PY2PAGE_CACHE=tmp, PY2PAGE_CACHE_ONLY="1"),
            patch("py2page.packages.urlopen") as remote,
        ):
            with self.assertRaisesRegex(ValueError, "Not in the build cache"):
                fetch(url)
            path = Path(tmp) / hashlib.sha256(url.encode()).hexdigest()
            path.write_bytes(b"old")
            os.utime(path, (1, 1))
            self.assertEqual(fetch(url), b"old")
            self.assertEqual(fetch(url, hashlib.sha256(b"old").hexdigest()), b"old")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                fetch(url, "0" * 64)
            remote.assert_not_called()


if __name__ == "__main__":
    unittest.main()
