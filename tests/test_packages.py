"""Resolver and static source checks with small, in-memory releases."""

import base64
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from packaging.requirements import Requirement

from py2page.build import format_hints
from py2page.cli import parser, plan
from py2page.optional import declared_provider, previous_provider, release_cutoff
from py2page.packages import Wheel, candidates, release_runtime, resolve, wasm_wheel
from py2page.runtimes import DEFAULT
from py2page.sdist import guarded_namespace, optional_mypyc, repack, script_paths, sources
from py2page.stdlib import legacy_imports, module_imports, source_requirements, supplement

LOCK = {"info": {"python": "3.14.2"}, "packages": {}}


def archive(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for path, value in files.items():
            z.writestr(path, value)
    return out.getvalue()


def release(name, version, requires=(), extra="", files=None):
    info = f"Name: {name}\nVersion: {version}\n{extra}"
    info += "".join(f"Requires-Dist: {value}\n" for value in requires)
    data = archive({name + "-" + version + ".dist-info/METADATA": info, **(files or {})})
    return Wheel(name, version, name + ".whl", "", hashlib.sha256(data).hexdigest(), False, data)


def resolve_with(available, requirements, *, lock=LOCK, **options):
    def choices(req, *_, **kwargs):
        return (w for w in available if w.name == req.name and req.specifier.contains(w.version))

    with (
        patch("py2page.resolver.candidates", side_effect=choices),
        patch("py2page.resolver.acquire", side_effect=lambda name, item: item),
    ):
        return resolve(requirements, lock, **options)


class BrowserPortTests(unittest.TestCase):
    def test_exact_source_release_and_binary_digest(self):
        from dataclasses import replace

        from py2page import ports
        from py2page.packages import acquire

        for (name, version), entry in ports.PORTS.items():
            with self.subTest(port=name):
                src = dict(
                    packagetype="sdist",
                    filename=name + ".tar.gz",
                    url="source",
                    digests={"sha256": entry.source},
                )

                def match(**kw):
                    return ports.available(name, version, [{**src, **kw}], DEFAULT.python)

                self.assertEqual(match(), (entry, "source"))
                self.assertIsNone(match(yanked=True))
                self.assertIsNone(match(digests={"sha256": "0" * 64}))
                self.assertIsNone(match(requires_python="<3.14"))
                self.assertIsNone(match(packagetype="bdist_wheel"))
                self.assertIsNone(ports.available(name, version + ".1", [src], DEFAULT.python))
                self.assertIsNone(ports.available(name, version, [src], "3.13.2"))
                with patch(
                    "py2page.packages.matching_releases",
                    return_value=({version: [src]}, [(None, version)]),
                ):
                    value = next(candidates(Requirement(name), {}, DEFAULT.python, main=True))
                    self.assertEqual(value, (entry, "source"))
                wheel = acquire(name, value)
                self.assertTrue(wheel.port)
                self.assertEqual((wheel.source_digest, wheel.sha256), (entry.source, entry.digest))
                self.assertEqual(wheel.metadata()["Version"], version)
                with self.assertRaisesRegex(ValueError, "integrity"):
                    replace(entry, digest="0" * 64).load(name, "source")

    def test_task_only_matching_platform_payloads(self):
        from py2page import ports
        from py2page.packages import acquire

        def item(platform, *, pure=True, tag="", extra=None):
            label = "py3-none-" + platform
            payload = archive(
                {
                    "leaf-1.dist-info/METADATA": "Name: leaf\nVersion: 1\n",
                    "leaf-1.dist-info/WHEEL": f"Root-Is-Purelib: {pure}\nTag: {tag or label}\n",
                    "leaf-1.dist-info/RECORD": label,
                    "leaf/__init__.py": "total=42",
                    **(extra or {}),
                }
            )
            return dict(
                filename="leaf-1-" + label + ".whl",
                url=platform,
                size=len(payload),
                digests={"sha256": hashlib.sha256(payload).hexdigest()},
            ), payload

        linux = "manylinux_2_17_x86_64"
        windows = "win_amd64"
        a, left = item(linux)
        b, right = item(windows)
        self.assertIsNone(ports.portable_pair("1", [a], DEFAULT.python))
        for change in [
            dict(yanked=True),
            dict(size=3 << 20),
            dict(digests={}),
            dict(requires_python="<3"),
        ]:
            self.assertIsNone(ports.portable_pair("1", [a, {**b, **change}], DEFAULT.python))
        with patch(
            "py2page.packages.matching_releases", return_value=({"1": [a, b]}, [(None, "1")])
        ):

            def find(optional):
                return next(
                    candidates(
                        Requirement("leaf"),
                        {},
                        DEFAULT.python,
                        main=False,
                        optional_sources=optional,
                    ),
                    None,
                )

            self.assertIsNone(find(False))
            pair = find(True)
        with patch("py2page.packages.fetch", side_effect=[left, right]):
            wheel = acquire("leaf", pair)
        self.assertTrue(wheel.python_only)
        self.assertEqual(wheel.platform_digest, b["digests"]["sha256"])
        for changes in [
            dict(pure=False),
            dict(tag="py3-none-any"),
            dict(extra={"leaf/__init__.py": "total=7"}),
            dict(extra={"leaf/other.so": "unsafe"}),
            dict(extra={"hook.pth": "entry"}),
            dict(extra={"leaf/mod.py": b"data\0"}),
            dict(extra={"leaf-1.dist-info/hook.py": "code"}),
            dict(extra={"leaf-1.dist-info/METADATA": "Name: leaf\nVersion: 2\n"}),
        ]:
            file, data = item(windows, **changes)
            pair = ports.portable_pair("1", [a, file], DEFAULT.python)
            with (
                self.subTest(kwargs=changes),
                patch("py2page.packages.fetch", side_effect=[left, data]),
            ):
                self.assertIsNone(acquire("leaf", pair))
        file, data = item(windows, extra={"../bad.py": "no"})
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            ports.pure_contents(data, "leaf", "1", file["filename"])


class WheelTests(unittest.TestCase):
    def test_console_follows_lazy_imports_and_preloaded_modules_as_data(self):
        pkg = release(
            "orchard",
            "1",
            files={
                "orchard-1.dist-info/entry_points.txt": "[console_scripts]\nfruit = orchard.run:main\n",
                "orchard/run.py": """
import orchard.daemon
def main():
    start()
    orchard.daemon.run()

def start():
    from .bootstrap import Application as App
    App.create()

def unused():
    from . import old
    old.register()
""",
                "orchard/bootstrap.py": """
from . import parser
class Application:
    @staticmethod
    def create():
        return parser.args()
""",
                "orchard/parser.py": """
raise RuntimeError('never import on the build machine')
def args():
    p.add_argument('--fresh', action='store_true')
""",
                "orchard/daemon.py": "def run(): p.add_argument('--daemon')",
                "orchard/old.py": "def register(): p.add_argument('--unused')",
            },
        )
        entry, source = pkg.entry("fruit")
        self.assertEqual(entry["target"], "orchard.run:main")
        self.assertIn(b"--fresh", source)
        self.assertNotIn(b"--daemon", source)
        self.assertNotIn(b"--unused", source)
        with pkg.archive() as z:
            self.assertNotIn(b"--fresh", z.read("orchard/run.py"))

    def test_qualified_module_reference_and_wrapper_cycle(self):
        from py2page.entrypoints import declarations

        sources = {
            "plant/cli.py": b"import plant.ops.args\ndef run(): plant.ops.args.read()",
            "plant/ops/args.py": b"from ..cli import run\ndef read(): p.add_argument('tree'); run()",
        }
        result = declarations("plant/cli.py", sources["plant/cli.py"], sources.get, "run")
        self.assertEqual(result.count(b"add_argument('tree')"), 1)
        self.assertEqual(result.count(b"def run"), 1)

    def test_shared_wheel_directory(self):
        from dataclasses import replace

        from py2page.packages import coinstalled

        plugin = release("leaf", "1", files={"tree/box/leaf/__init__.py": ""})
        common = release("tree", "1", files={"tree/box/__init__.py": ""})
        common = replace(common, builtin=True, filename="tree-1-py3-none-any.whl")
        self.assertEqual(coinstalled({"tree": common, "leaf": plugin}), {"tree"})
        self.assertFalse(coinstalled({"tree": common}))
        native = replace(common, filename="tree-1-cp314-cp314-emscripten_wasm32.whl")
        self.assertFalse(coinstalled({"tree": native, "leaf": plugin}))
        with self.assertRaisesRegex(ValueError, "Conflicting Python modules"):
            coinstalled({"tree": common, "leaf": replace(common, builtin=False)})

    def test_optional_import_requires_correct_metadata(self):
        root = release("box", "1", ['leaf>=1; extra == "tests"'])

        def provider(missing, suggested):
            msg = f"Please install '{suggested}'. No module named '{missing}'"
            return declared_provider(msg, root, {"box": root}, "3.14.2", None)

        self.assertEqual(provider("leaf", "leaf"), "leaf>=1")
        self.assertIsNone(provider("leaf", "leaves"))
        self.assertIsNone(provider("other", "other"))
        self.assertIsNone(provider("leaf", "leaf>=3"))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.script = self.root / "calc.py"
        self.script.write_text("import florist\nprint(florist.amount())\n")
        self.tag = "cp313-cp313-pyemscripten_2025_0_wasm32"

    def make(self, tag=None, *, name="florist", members=None, metadata="", declared=None):
        tag = tag or self.tag
        wheel = self.root / f"{name}-1-{tag}.whl"
        base = f"{name}-1.dist-info"
        wheel.write_bytes(
            archive(
                {
                    base + "/METADATA": f"Name: {name}\nVersion: 1\n" + metadata,
                    base
                    + "/WHEEL": f"Tag: {declared or tag}\nRoot-Is-Purelib: {'true' if tag.endswith('-any') else 'false'}\n",
                    **(
                        members
                        if members is not None
                        else {"florist/core.so": b"\x00asm\x01\x00\x00\x00"}
                    ),
                }
            )
        )
        return wheel

    def test_binary_requires_a_matching_tag_and_wasm_module(self):
        from py2page.distributions import local_wheel

        self.assertEqual(local_wheel(self.make()).name, "florist")
        for kwargs in (
            {"tag": "cp313-cp313-manylinux_2_28_x86_64"},
            {"tag": "cp314-cp314-pyemscripten_2025_0_wasm32"},
            {"members": {"lib.so.3": b"\x7fELF"}},
            {"members": {"site.pth": "import private"}},
            {"declared": "py3-none-any"},
            {"tag": "py3-none-any"},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                local_wheel(self.make(**kwargs))

    def test_local_wheels_join_normal_version_resolution(self):
        from py2page.build import prepare
        from py2page.collection import read_config

        build = self.root / "app.toml"
        core = {"pyodide-lock.json": json.dumps(LOCK)}
        wheel = self.make("py3-none-any", members={"florist.py": "def amount(): return 5"})
        build.write_text(f'script="calc.py"\nwheels="{wheel.name}"\ndependencies=["florist>=1"]')
        cfg = read_config(build)
        app = prepare(cfg, core=core)
        self.assertEqual(list(app.wheels), ["florist"])
        self.assertEqual(app.wheels["florist"].data, wheel.read_bytes())
        with self.assertRaisesRegex(ValueError, "conflicts"):
            prepare(dict(cfg, dependencies=["florist>=2"]), core=core)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            prepare(dict(cfg, wheels=[wheel, wheel]), core=core)
        build.write_text('script="calc.py"\nwheels="../outside.whl"')
        with self.assertRaisesRegex(ValueError, "inside"):
            read_config(build)

    def test_multiple_binary_wheels_need_one_runtime(self):
        from py2page.build import prepare

        a = self.make()
        b = self.make("cp314-cp314-pyemscripten_2026_0_wasm32", name="sun")
        for opts in (dict(wheels=[a], python="3.14"), dict(wheels=[a, b])):
            with self.subTest(opts=opts), self.assertRaisesRegex(ValueError, "ABI"):
                prepare(dict(script=self.script, **opts))


class ResolverTests(unittest.TestCase):
    def test_runtime_metadata_fills_missing_python_edges(self):
        core = release(
            "core",
            "1",
            [
                "other",
                "absent>=2",
                'tz;sys_platform == "emscripten"',
                'host;sys_platform == "linux"',
            ],
        )
        core.builtin = True
        lib = release("other", "1")
        lib.builtin = True
        lock = {
            **LOCK,
            "packages": {
                "core": {"depends": ["other"]},
                "other": {"depends": [], "file_name": "other-1-wasm32.whl"},
            },
        }
        wheels = resolve_with(
            [core, lib, release("absent", "1"), release("absent", "2"), release("tz", "1")],
            ["core"],
            lock=lock,
        )
        self.assertEqual(set(wheels), {"core", "other", "absent", "tz"})
        self.assertEqual(wheels["absent"].version, "2")

    def test_revisit_earlier_selection_and_drop_unreachable_children(self):
        available = [
            release("main", "1", ["utils", "tools"]),
            release("utils", "2", ["old"]),
            release("utils", "1", ["fresh"]),
            release("tools", "1", ["utils<2"]),
            release("fresh", "1"),
        ]
        pins = resolve_with(available, ["main"])
        self.assertEqual(pins["utils"].version, "1")
        self.assertEqual(pins.keys(), {"main", "utils", "tools", "fresh"})
        with self.assertRaisesRegex(ValueError, "conflicts|compatible"):
            resolve_with(available, ["main", "utils==2"])

    def test_compatible_plugin_can_lie_beyond_newest_five_releases(self):
        files = {
            str(n): [
                {
                    "filename": f"plugin-{n}-py3-none-any.whl",
                    "url": "u",
                    "digests": {"sha256": "a" * 64},
                }
            ]
            for n in range(1, 18)
        }
        with patch("py2page.packages.fetch", return_value=json.dumps({"releases": files})):
            found = list(candidates(Requirement("plugin>=7"), {}, "3.14.2", main=False))
        self.assertEqual([v for v, *_ in found], [str(n) for n in range(17, 7, -1)])

    def test_cutoff_filters_individual_artifacts_before_limiting_history(self):
        def record(day):
            return dict(
                filename="plugin-1-py3-none-any.whl",
                url="u",
                upload_time=day,
                digests={"sha256": "1" * 64},
            )

        index = {str(n): [record("2026-03-03T01:02:03")] for n in range(2, 100)}
        index["1"] = [record(None), record("2026-03-02T23:59:59")]
        with patch("py2page.packages.fetch", return_value=json.dumps({"releases": index})):
            choices = list(
                candidates(Requirement("plugin"), {}, "3.14.2", main=False, as_of="2026-03-02")
            )
        self.assertEqual([v for v, *_ in choices], ["1"])
        for invalid in ["", "2026-02-30", "20260101", True]:
            with self.assertRaisesRegex(ValueError, "deps-as-of"):
                resolve_with([], [], deps_as_of=invalid)

    def test_indirect_dependency_date_needs_a_verified_missing_api(self):
        now = release("tools", "1.2.3", files={"tools/lib.py": "def new(): pass"})
        now.filename = "tools-1.2.3-py3-none-any.whl"
        previous = release("tools", "1.2.1", files={"tools/lib.py": "def open_file(): pass"})
        root = release("notes", "2", requires=["worker"])
        source = "import sys\nfrom tools.lib import open_file\n"
        caller = release("worker", "3", requires=["tools>=1.1"], files={"cli/main.py": source})
        trace = (
            'File "/pkgs/cli/main.py", line 2, in <module>\n'
            "ImportError: cannot import name 'open_file' from 'tools.lib' (/pkgs/tools/lib.py)"
        )

        def record(w, day):
            return dict(
                filename=f"{w.name}-{w.version}-py3-none-any.whl",
                url=w.version,
                upload_time_iso_8601=day + "T14:05:44.100Z",
                size=len(w.data),
                digests={"sha256": w.sha256},
            )

        index = {
            "notes": {"2": [record(root, "2026-01-17")]},
            "tools": {
                "1.2.1": [record(previous, "2026-01-10")],
                "1.2.3": [record(now, "2026-01-18")],
            },
        }

        def fetch(url, sha=None):
            if url == "1.2.1":
                self.assertEqual(sha, previous.sha256)
                return previous.data
            return json.dumps({"releases": index[url.split("/")[-2]]})

        def retry(log=trace, **keys):
            wheels = dict(notes=root, worker=caller, tools=now)
            return release_cutoff(log, root, wheels, "3.14.2", dict(package="notes==2", **keys))

        with patch("py2page.packages.fetch", side_effect=fetch) as download:
            self.assertIsNone(retry(dependencies=["tools==1.2.3"]))
            self.assertIsNone(retry(deps_as_of="2026-01-20"))
            self.assertIsNone(retry(auto_deps=False))
            self.assertIsNone(retry(trace.replace("open_file", "new")))
            self.assertIsNone(retry(trace.replace("line 2", "line 1")))
            self.assertIsNone(retry(trace.replace("tools.lib", "untrusted.lib")))
            download.assert_not_called()
            self.assertEqual(retry(), "2026-01-17")
            index["notes"]["2"][0]["digests"]["sha256"] = "0" * 64
            self.assertIsNone(retry())

    def test_missing_submodule_needs_a_static_import_and_verified_wheel_member(self):
        active = release("leaf", "2.4.5", files={"leaf/__init__.py": ""})
        active.filename = "leaf-2.4.5-py3-none-any.whl"
        app = release("garden", "1", files={"main.py": "from leaf.legacy import shade"})
        message = "ModuleNotFoundError: No module named 'leaf.legacy'"

        def retry(root=app, log=message, **overrides):
            return previous_provider(
                log, root, {"leaf": active}, "3.14.2", dict(package="garden", **overrides)
            )

        data = {}
        records = {}
        for label in ("2.4.4", "2.3.2", "2.3.1", "2.2.0", "2.1.1", "1.9.3"):
            files = {"leaf/__init__.py": ""}
            if label != "2.3.2":
                files["leaf/legacy.py"] = "shade = True"
            older = release("leaf", label, files=files)
            data[label] = older.data
            records[label] = [
                dict(
                    filename=f"leaf-{label}-py3-none-any.whl",
                    size=len(older.data),
                    url=label,
                    digests={"sha256": older.sha256},
                )
            ]

        queries = []

        def fetch(url, digest=None):
            if not digest:
                self.assertEqual(url, "https://pypi.org/pypi/leaf/json")
                return json.dumps(dict(releases=records))
            self.assertEqual(hashlib.sha256(data[url]).hexdigest(), digest)
            queries.append(url)
            return data[url]

        with patch("py2page.packages.fetch", side_effect=fetch) as request:
            self.assertIsNone(retry(auto_deps=False))
            self.assertIsNone(retry(dependencies=["leaf>=2"]))
            self.assertIsNone(retry(wheels=[Path("leaf.whl")]))
            self.assertIsNone(
                retry(log=message + "\nModuleNotFoundError: No module named 'leaf.misc'")
            )
            self.assertIsNone(retry(log=message.replace("leaf.", "other.")))
            self.assertIsNone(
                retry(release("garden", "1", files={"main.py": "# import leaf.legacy"}))
            )
            self.assertIsNone(
                retry(
                    release("garden", "1", files={"main.py": "if False:\n    import leaf.legacy"})
                )
            )
            request.assert_not_called()
            self.assertEqual(retry(), "leaf==2.2.0")
            self.assertEqual(queries, ["2.3.2", "2.2.0"])
            declared = release(
                "garden", "1", ["leaf>=2.3"], files={"main.py": "import leaf.legacy"}
            )
            self.assertIsNone(retry(declared))
            self.assertEqual(queries[-1], "2.3.2")

    def test_retry_providers_must_be_declared_and_unambiguous(self):
        direct = release(
            "demo",
            "1",
            [
                'paint>=2; extra == "commands"',
                'extra-helper; extra == "lint"',
                'shape<3; sys_platform != "emscripten" and python_version >= "3.14"',
                'shape<2; sys_platform != "emscripten" and python_version < "3.14"',
                'foo @ https://example.invalid/pkg ; extra == "toolchain"',
            ],
        )
        support = release(
            "aux",
            "1",
            [
                'transport==1.2; sys_platform != "emscripten"',
                'platform>=3; sys_platform != "emscripten"',
            ],
        )

        def retry(message, extra=None, **others):
            return declared_provider(
                message, direct, dict(demo=direct, aux=support, **others), "3.14.2", extra
            )

        self.assertEqual(retry("The paint command must be installed"), "paint>=2")
        self.assertEqual(retry("Command \x60extra-helper\x60 not found"), "extra-helper")
        self.assertIsNone(retry("pip install foo"))
        self.assertIsNone(retry("The foo command must be installed"))
        self.assertIsNone(retry("The missing command must be installed"))
        self.assertEqual(retry("missing", "shape"), "shape<3")
        self.assertIsNone(retry("missing", "shape", shape=release("shape", "2")))
        self.assertEqual(retry("No module named 'transport'"), "transport==1.2")
        other = release("other", "1", ['transport==1.4; sys_platform != "emscripten"'])
        self.assertIsNone(retry("No module named 'transport'", other=other))
        self.assertIsNone(retry("No module named 'platform'"))

    def test_platform_range_retry_requires_static_evidence_in_the_failing_wheel(self):
        file = "chart/command.py"
        message = "File \"/pkgs/chart/command.py\", line 2, in <module>\nModuleNotFoundError: No module named 'transport'"

        def retry(code, spec=">=3", line=2, path=file, child=False):
            wheel = release(
                "chart",
                "1",
                [f'transport{spec}; sys_platform != "emscripten"'],
                files={path: code},
            )
            other = release("app", "1", files={file: code} if child else None)
            return declared_provider(
                message.replace("line 2", f"line {line}"),
                other,
                {"app": other, "chart": wheel},
                "3.14.2",
                None,
            )

        direct = "import sys\nfrom transport.sync import send"
        self.assertEqual(retry(direct), "transport>=3")
        self.assertEqual(retry("# tools\nimport transport as t", spec="~=3.5"), "transport~=3.5")
        self.assertIsNone(retry(direct, line=1))
        self.assertIsNone(retry(direct, spec=""))
        self.assertIsNone(retry(direct, spec="<5"))
        self.assertIsNone(retry(direct, path="chart/elsewhere.py", child=True))
        self.assertIsNone(retry("if enabled:\n import transport"))
        self.assertIsNone(retry("pass\nfrom .transport import load"))
        self.assertIsNone(retry("pass\nimport transport2"))

    def test_packaged_sibling_and_version_specific_cpython_files(self):
        built = release(
            "chart",
            "1",
            files={
                "chart/__init__.py": b"from chart import scale",
                "chart/scale.py": b"import dbm",
                "chart/never.py": b"import lib2to3",
            },
        )
        imported = module_imports([dict(kind="console", target="chart:main")], {}, built)
        self.assertEqual(imported, {"dbm"})
        for module, version, path in [
            ("dbm", "3.14.2", "dbm/dumb.py"),
            ("lib2to3", "3.12.7", "lib2to3/Grammar.txt"),
            ("lib2to3", "3.11.3", "lib2to3/Grammar.txt"),
        ]:
            (part,) = supplement({module}, version, {}, {})
            self.assertEqual(part.metadata()["Version"], version)
            with part.archive() as z:
                self.assertIn(path, z.namelist())
            self.assertFalse(list(supplement({module}, "3.13.2", {}, {})))
            self.assertFalse(list(supplement({module}, version, {module + ".py": ""}, {})))
            self.assertFalse(list(supplement({module}, version, {}, {"existing": part})))

    def test_old_script_archives_require_opt_in_and_contain_only_scripts(self):
        from py2page.packages import LegacyScripts, legacy_script_paths
        from py2page.web.convert2to3 import legacy_open

        name = "tool-1.data/scripts/convert.py"
        release = {
            "filename": "tool-1-py2-none-any.whl",
            "size": 400,
            "digests": {"sha256": "1" * 64},
            "url": "source",
        }
        req = Requirement("tool==1")
        with patch(
            "py2page.packages.matching_releases", return_value=({"1": [release]}, [(1, "1")])
        ):
            self.assertEqual(list(candidates(req, {}, "3.12.7", main=True)), [])
            self.assertEqual(
                list(candidates(req, {}, "3.12.7", main=False, legacy_scripts=True)), []
            )
            self.assertIsInstance(
                next(candidates(req, {}, "3.12.7", main=True, legacy_scripts=True)), LegacyScripts
            )
            release["requires_python"] = "<3"
            self.assertEqual(
                list(candidates(req, {}, "3.12.7", main=True, legacy_scripts=True)), []
            )
        files = {name: b"print 1", "tool-1.dist-info/METADATA": b"Name: tool"}
        self.assertEqual(legacy_script_paths(archive(files)), (name,))
        for other in ["helper.py", "loader.pth", "tool-1.data/scripts/load.so", "tool/__init__.py"]:
            self.assertEqual(legacy_script_paths(archive({**files, other: b""})), ())
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "text.txt"
            doc.write_bytes("树Leaf\r\n".encode())
            with legacy_open(doc) as source:
                raw = source.read()
            self.assertEqual(raw.decode("utf-8").encode("ascii", "ignore"), "Leaf\r\n")
            with legacy_open(doc, "rb") as source:
                self.assertEqual(source.read(), doc.read_bytes())
            with legacy_open(doc, "rU") as source:
                self.assertEqual(source.readline().decode("utf8"), "树Leaf\n")

    def test_only_the_standard_legacy_builder_can_request_conversion(self):
        fallback = b"""try:
    from distutils.command.build_py import build_py_2to3 as conv
except ImportError:
    from distutils.command.build_py import build_py as conv
"""
        setup = b"setup(cmdclass={'build_py':conv},scripts=['tool'])"
        site = {"lib/demo.py": b"print 2", "lib/readme.txt": b"text"}
        files = []
        self.assertEqual(script_paths(fallback + setup, conversions=files, site=site), ["tool"])
        self.assertEqual(files, ["lib/demo.py"])
        for directive in [
            b"",
            fallback + b"conv = other\n",
            fallback.replace(b"ImportError", b"Exception"),
            fallback.replace(b"distutils", b"thirdparty"),
            fallback + b"def conv(): pass\n",
        ]:
            with self.subTest(directive=directive), self.assertRaisesRegex(ValueError, "backend"):
                script_paths(directive + setup, conversions=[], site=site)
        for large in [{"x.py": b"a" * (2**21 + 1)}, {f"{i}.py": b"a" for i in range(129)}]:
            with self.assertRaisesRegex(ValueError, "limits"):
                script_paths(fallback + setup, conversions=[], site=large)

    def test_mypyc_requires_an_optional_build_and_complete_python_source(self):
        config = b"""[tool.hatch.build.targets.wheel.hooks.mypyc]
enable-by-default = false
include = ["src/demo/main.py"]
"""
        files = {"pyproject.toml": config, "src/demo/__init__.py": b"", "src/demo/main.py": b"x=1"}
        self.assertTrue(optional_mypyc(files, ["src/demo"]))
        for old, new in [
            (b"false", b"true"),
            (b"main.py", b"missing.py"),
            (b"src/demo", b"src/other"),
        ]:
            self.assertFalse(
                optional_mypyc({**files, "pyproject.toml": config.replace(old, new)}, ["src/demo"])
            )
        del files["src/demo/main.py"]
        self.assertFalse(optional_mypyc(files, ["src/demo"]))

    def test_versioned_data_can_choose_one_already_declared_optional_backend(self):
        root = release(
            "tool",
            "1",
            ['atlas-reader>=2; extra == "backends"', 'sheet-reader; extra == "backends"'],
        )
        message = "No validation backend available. Install one of 'atlas-reader', 'sheet-reader', 'evil-reader'"

        def retry(doc):
            samples = {"doc.json": base64.b64encode(json.dumps(doc).encode()).decode()}
            return declared_provider(message, root, {"tool": root}, "3.14.2", None, samples=samples)

        self.assertEqual(retry({"atlas": "2.4.1"}), "atlas-reader>=2")
        for data in [{"atlas": "path"}, {"evil": "2.4.1"}, {"atlas": "1.0", "sheet": "2.0"}, []]:
            self.assertIsNone(retry(data))

    def test_optional_formats_in_folder_and_browser_tzdata(self):
        from py2page.stdlib import import_providers

        self.assertEqual(format_hints(["write content"], ["content/note.md"]), {"markdown"})
        self.assertEqual(format_hints(["write content"], ["content/note.txt"]), set())
        self.assertEqual(format_hints(["write review.md"]), {"md", "markdown"})
        self.assertEqual(import_providers({"zoneinfo"}, {}, set()), {})
        index = {"tzdata": {"package_type": "package", "file_name": "tzdata.whl"}}
        self.assertEqual(import_providers({"zoneinfo"}, index, set()), {"zoneinfo": "tzdata"})
        self.assertEqual(import_providers({"zoneinfo"}, index, {"tzdata"}), {})

    def test_target_markers_extras_and_cycles(self):
        available = [
            release(
                "main",
                "1",
                [
                    'imaging; extra == "png"',
                    'win; sys_platform == "win32"',
                    'browser; python_version >= "3.14" and platform_machine == "wasm32"',
                ],
                extra="Provides-Extra: png\n",
            ),
            release("imaging", "1", ["main"]),
            release("browser", "1"),
        ]
        hints = {"main": format_hints(["main --output=pic.png"])}
        self.assertEqual(
            set(resolve_with(available, ["main"], hints=hints)), {"main", "browser", "imaging"}
        )
        self.assertNotIn("imaging", resolve_with(available, ["main"]))

    def test_omissions_always_opt_in_and_never_direct(self):
        main = release("tool", "1", ["native-extension"])
        with self.assertRaisesRegex(ValueError, "native-extension"):
            resolve_with([main], ["tool"])
        absent = []
        self.assertEqual(list(resolve_with([main], ["tool"], omitted=absent)), ["tool"])
        self.assertEqual(absent, ["native-extension"])
        with self.assertRaisesRegex(ValueError, "native-extension"):
            resolve_with([main], ["tool", "native-extension"], omitted=[])
        with self.assertRaisesRegex(ValueError, "named package"):
            resolve(["tool @ file:///tmp/not-a-wheel"], LOCK, omitted=[])

    def test_unavailable_optional_guess_does_not_override_user(self):
        available = [
            release("chart", "1", ['binary; extra == "png"'], extra="Provides-Extra: png\n")
        ]
        args = dict(hints={"chart": {"png"}}, skipped_hints=[])
        self.assertEqual(set(resolve_with(available, ["chart"], **args)), {"chart"})
        self.assertEqual(args["skipped_hints"], ["chart[png]"])
        with self.assertRaisesRegex(ValueError, "Required by chart"):
            resolve_with(available, ["chart[png]"], **args)

    def test_pypi_native_requires_matching_browser_and_python_abi(self):
        def wheel(tags, **values):
            return dict(filename=f"codec-1-{tags}.whl", **values)

        tags = "cp314-cp314-pyemscripten_2026_0_wasm32"
        match = wheel(tags)
        invalid = [
            wheel(tags, yanked=True),
            wheel(tags, requires_python=">=3.15"),
            wheel("cp314-cp314-manylinux_2_17_x86_64"),
            wheel("cp313-cp313-pyemscripten_2026_0_wasm32"),
            wheel("cp314-cp314-pyemscripten_2025_0_wasm32"),
            wheel("cp314-cp314-wasi_wasm32"),
            wheel("py3-none-wasi_wasm32"),
            wheel("py3-none-pyemscripten_2025_0_wasm32"),
            wheel("py315-none-pyemscripten_2026_0_wasm32"),
            wheel("py3-cp314-pyemscripten_2026_0_wasm32"),
        ]
        self.assertIsNone(wasm_wheel(invalid, "3.14.2"))
        self.assertEqual(wasm_wheel(invalid + [match], "3.14.2"), match)
        ctypes = wheel("py3-none-pyemscripten_2026_0_wasm32")
        self.assertEqual(wasm_wheel(invalid + [ctypes], "3.14.2"), ctypes)
        self.assertIsNone(wasm_wheel([match], "3.13.2"))
        legacy = wheel("cp312-cp312-pyodide_2024_0_wasm32")
        self.assertEqual(wasm_wheel([legacy], "3.12.7"), legacy)

    def test_runtime_selection_uses_compatible_wheel_not_host_tags(self):
        releases = {
            "releases": {
                "4": [{"filename": "thing-4-py3-none-any.whl", "yanked": True}],
                "3": [{"filename": "thing-3-py3-none-any.whl", "requires_python": "<3.14"}],
                "2": [{"filename": "thing-2-cp312-cp312-pyodide_2024_0_wasm32.whl"}],
                "1": [{"filename": "thing-1-py3-none-any.whl"}],
            }
        }
        with patch("py2page.packages.fetch", return_value=json.dumps(releases)):
            target, version = release_runtime(Requirement("thing"))
            self.assertEqual((target.python, version), ("3.13.2", "3"))
            target, version = release_runtime(Requirement("thing==2"))
            self.assertEqual((target.python, version), ("3.12.7", "2"))
            self.assertEqual(release_runtime(Requirement("thing==1"))[0].python, "3.14.2")

    def test_select_compatible_release_without_ignoring_pins(self):
        def upload(v, **values):
            return dict(
                filename=f"thing-{v}-py3-none-any.whl",
                url="unused",
                digests=dict(sha256="a" * 64),
                **values,
            )

        meta = {
            "releases": {
                "1": [upload(1)],
                "2": [upload(2, yanked=True)],
                "3": [upload(3, requires_python=">=3.15")],
            }
        }
        with patch("py2page.packages.fetch", return_value=json.dumps(meta)):
            self.assertEqual(
                next(candidates(Requirement("thing"), {}, "3.14.2", main=True))[0], "1"
            )
            self.assertEqual(list(candidates(Requirement("thing==3"), {}, "3.14.2", main=True)), [])

    def test_package_bin_with_several_entries(self):
        matrix = release(
            "garden",
            "1",
            files={
                "garden-1.dist-info/entry_points.txt": "[console_scripts]\ninspect = soil:main\nwater = water:main\n",
                "soil.py": "p.add_argument('file')",
                "water.py": "raise AssertionError('never')",
            },
        )
        with (
            patch(
                "py2page.build.release_runtime",
                return_value=(DEFAULT, None),
            ),
            patch(
                "py2page.build.runtime",
                return_value={"pyodide-lock.json": json.dumps(LOCK).encode()},
            ),
            patch("py2page.build.resolve", return_value={"garden": matrix}),
        ):
            args = parser().parse_args(["check", "--package", "garden", "--bin", "inspect"])
            self.assertEqual(plan(args)[2]["entry"]["target"], "soil:main")
            args = parser().parse_args(
                ["check", "--package", "garden", "--bin", "inspect", "-e", "water"]
            )
            with self.assertRaisesRegex(ValueError, "selected command"):
                plan(args)

    def test_vendored_metadata_is_not_a_second_project(self):
        wheel = release(
            "entry",
            "1",
            files={
                "entry/__main__.py": "print(42)",
                "entry/_vendor/other-2.dist-info/METADATA": "Name: other\nVersion: 2\n",
                "entry/_vendor/other-2.dist-info/entry_points.txt": "[console_scripts]\nfake = other:run",
            },
        )
        self.assertEqual(wheel.metadata()["Name"], "entry")
        self.assertEqual(wheel.entry(None)[0]["kind"], "module")
        with self.assertRaisesRegex(ValueError, "Unknown command"):
            wheel.entry("fake")
        with self.assertRaisesRegex(ValueError, "module"):
            wheel.module_entry("unrelated")


class StaticArchiveTests(unittest.TestCase):
    def test_optional_namespace_accelerator_requires_matching_guard(self):
        candidate = "src/a/iface/core.py"
        source = b"""def select():
    catch = () if required() else (ImportError,)
    try:
        from a.iface import _fast
        return _fast
    except catch:
        return False
"""
        files = {"src/a/iface/_fast.c": b"", candidate: source}
        self.assertTrue(guarded_namespace(files, ["src/a"]))
        for old, new in [
            (b"ImportError", b"SystemError"),
            (b"a.iface", b"a.other"),
            (b"_fast", b"_else"),
            (b"return False", b"raise"),
        ]:
            self.assertFalse(
                guarded_namespace({**files, candidate: source.replace(old, new)}, ["src/a"])
            )
        self.assertFalse(guarded_namespace({**files, "src/native.cc": b""}, ["src/a"]))

    def test_setuptools_must_supply_distutils_and_be_imported(self):
        files = {"setuptools/_distutils/__init__.py": b"", "_distutils_hack/__init__.py": b""}
        wheels = {"setuptools": release("setuptools", "80", files=files)}
        modules = {"setuptools", "distutils"}
        self.assertEqual(legacy_imports(modules, wheels, DEFAULT), (None, []))
        self.assertEqual(legacy_imports({"distutils"}, wheels, DEFAULT)[0], "3.11")
        self.assertEqual(legacy_imports(modules, {}, DEFAULT)[0], "3.11")

    def setUp(self):
        self.files = {
            "project-1/PKG-INFO": "Metadata-Version: 1.1\nName: project\nVersion: 1\n",
            "project-1/project.egg-info/top_level.txt": "demo\n",
            "project-1/project.egg-info/requires.txt": "helper>=2\n[test]\noptional\n",
            "project-1/project.egg-info/entry_points.txt": "[console_scripts]\nview = demo:main\n",
            "project-1/demo.py": "def main(): return 0\n",
            "project-1/LICENSE": "MIT",
            "project-1/bin/tool": "#!/usr/bin/env python\nprint(42)\n",
            "project-1/setup.py": "raise RuntimeError('must never execute')\nsetup(scripts=['bin/tool'])",
        }

    def test_read_static_sources_extras_and_scripts(self):
        data = repack(archive(self.files), "project", "1")
        wheel = Wheel("project", "1", "project.zip", "", "a" * 64, False, data)
        self.assertEqual(wheel.entry("view")[0]["target"], "demo:main")
        self.assertEqual(wheel.entry("tool")[0]["kind"], "script")
        self.assertEqual(
            wheel.metadata().get_all("Requires-Dist"), ["helper>=2", 'optional; extra == "test"']
        )
        with wheel.archive() as z:
            self.assertNotIn("setup.py", z.namelist())
            self.assertIn("project-1.dist-info/licenses/LICENSE", z.namelist())

    def test_only_verified_imports_use_legacy_sdist_requirements(self):
        files = {k: v for k, v in self.files.items() if not k.endswith("requires.txt")}
        files["project-1/requirements.txt"] = (
            "forms>=2  # runtime\npytest\n--index-url https://example.invalid\n"
            "bad @ file:///tmp/secret\n-e .\nextras[test]\n"
        )
        hints = []
        data = repack(archive(files), "project", "1", hints=hints)
        self.assertEqual(hints, ["forms>=2", "pytest"])
        w = Wheel(
            "project", "1", "project.zip", "", "a" * 64, False, data, requirements=tuple(hints)
        )
        self.assertEqual(source_requirements(w, {"forms", "bad", "other"}, set()), ["forms>=2"])
        self.assertFalse(source_requirements(w, {"forms"}, {"forms"}))
        self.assertNotIn("example.invalid", str(w.metadata()))

    def test_static_backend_requires_a_retry_and_a_python_implementation(self):
        files = {
            "p/PKG-INFO": self.files["project-1/PKG-INFO"],
            "p/project.egg-info/top_level.txt": "project\n",
            "p/project/backends/fast.c": "native",
            "p/project/__init__.py": (
                "choices = ('fast', 'python')\ndef use():\n"
                " for key in choices:\n  try: return select(key)\n  except ImportError: pass\n"
            ),
        }
        self.assertIsNone(repack(archive(files), "project", "1", probe=True))
        files["p/project/backends/python.py"] = "parser = str"
        data = repack(archive(files), "project", "1", probe=True)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertIn("project/backends/python.py", z.namelist())
            self.assertNotIn("project/backends/fast.c", z.namelist())
        files["p/project/__init__.py"] = files["p/project/__init__.py"].replace("pass", "raise")
        self.assertIsNone(repack(archive(files), "project", "1", probe=True))

    def test_task_only_requires_parallel_sources_and_declared_layout(self):
        files = {
            "project-1/PKG-INFO": self.files["project-1/PKG-INFO"],
            "project-1/setup.py": "raise AssertionError('never run')",
            "project-1/pyproject.toml": '[tool.scikit-build.wheel]\npackages = ["src/demo"]',
            "project-1/src/demo/__init__.py": "",
            "project-1/src/demo/score.py": "try:\n from ._native import score\nexcept ImportError:\n from .score_py import score\n",
            "project-1/src/demo/_native.cpp": "native",
        }
        self.assertIsNone(repack(archive(files), "project", "1", python_only=True))
        files["project-1/src/demo/score_py.py"] = "def score(): return 42"
        with self.assertRaises(ValueError):
            repack(archive(files), "project", "1")
        packed = repack(archive(files), "project", "1", python_only=True)
        with zipfile.ZipFile(io.BytesIO(packed)) as z:
            self.assertIn("demo/score_py.py", z.namelist())
            self.assertNotIn("demo/_native.cpp", z.namelist())
            self.assertNotIn("setup.py", z.namelist())
        files["project-1/pyproject.toml"] = (
            '[tool.scikit-build.wheel]\npackages = ["src/demo","src/demo"]'
        )
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            repack(archive(files), "project", "1", python_only=True)
        files["project-1/pyproject.toml"] = '[tool.scikit-build.wheel]\npackages = ["../demo"]'
        self.assertIsNone(repack(archive(files), "project", "1", python_only=True))

    def test_task_only_accepts_a_matching_local_function_fallback(self):
        path = "p/project/tools.py"
        data = """def slow(v): return v * 2
try:
    from project.fast import double as scale
except ImportError:
    scale = slow
"""
        files = {
            "p/PKG-INFO": self.files["project-1/PKG-INFO"],
            "p/project.egg-info/top_level.txt": "project\n",
            "p/project/fast.c": "native",
            "p/project/__init__.py": "",
            path: data,
        }
        result = repack(archive(files), "project", "1", python_only=True)
        with zipfile.ZipFile(io.BytesIO(result)) as z:
            self.assertEqual(z.read("project/tools.py"), data.encode())
            self.assertNotIn("project/fast.c", z.namelist())
        self.assertEqual(repack(archive(files), "project", "1", probe=True), result)
        for new in ("other = slow", "scale = missing", "scale = None", "raise"):
            modified = {**files, path: data.replace("scale = slow", new)}
            self.assertIsNone(repack(archive(modified), "project", "1", probe=True))
            self.assertIsNone(repack(archive(modified), "project", "1", python_only=True))

    def test_optional_import_guard_requires_a_real_disabled_path(self):
        path = "p/project/__init__.py"
        files = {
            "p/PKG-INFO": self.files["project-1/PKG-INFO"],
            "p/project.egg-info/top_level.txt": "project\n",
            "p/project/fast.c": "native",
            path: "try:\n from .fast import *\n HAS_NATIVE = True\nexcept ImportError:\n HAS_NATIVE = False\n",
        }
        packed = repack(archive(files), "project", "1", python_only=True)
        with zipfile.ZipFile(io.BytesIO(packed)) as z:
            self.assertIn("project/__init__.py", z.namelist())
            self.assertNotIn("project/fast.c", z.namelist())
        for handler in ["NOT_NATIVE=False", "HAS_NATIVE=True", "raise"]:
            modified = {**files, path: files[path].replace("HAS_NATIVE = False", handler)}
            self.assertIsNone(repack(archive(modified), "project", "1", python_only=True))

    def test_pep621_script_source_and_install_only_hooks(self):
        files = {
            "project-1/PKG-INFO": self.files["project-1/PKG-INFO"],
            "project-1/setup.py": "raise AssertionError('never run')\nsetup(cmdclass={'install': install})",
            "project-1/pyproject.toml": '[project]\nname = "project"\n[project.scripts]\nshow = "demo:run"\n',
            "project-1/src/demo/__init__.py": "def run(): print('ok')",
        }
        packed = repack(archive(files), "project", "1", probe=True)
        wheel = Wheel("project", "1", "project.zip", "", "a" * 64, False, packed)
        self.assertEqual(wheel.entry(None)[0]["command"], "show")
        files["project-1/setup.py"] = "setup(cmdclass={'build_py': custom})"
        with self.assertRaisesRegex(ValueError, "backend"):
            repack(archive(files), "project", "1")
        files["project-1/native.c"] = ""
        self.assertIsNone(repack(archive(files), "project", "1", probe=True))

    def test_legacy_package_with_identity_mapping(self):
        files = {
            "project-1/PKG-INFO": self.files["project-1/PKG-INFO"],
            "project-1/setup.py": "raise AssertionError('never run')\nsetup(name='project', packages=['demo','demo.lang'], package_dir={'demo':'demo'}, cmdclass=dict(test=Tests))",
            "project-1/demo/__init__.py": "",
            "project-1/demo/lang/words.txt": "sample",
        }
        with zipfile.ZipFile(io.BytesIO(repack(archive(files), "project", "1"))) as site:
            self.assertIn("demo/lang/words.txt", site.namelist())
            self.assertNotIn("setup.py", site.namelist())
        for bad in ("../demo", "elsewhere"):
            changed = dict(files)
            changed["project-1/setup.py"] = files["project-1/setup.py"].replace(
                ":'demo'", ":" + repr(bad)
            )
            self.assertIsNone(repack(archive(changed), "project", "1", probe=True))

    def test_optional_native_accelerator_must_have_guarded_python_file(self):
        files = {
            "project-1/PKG-INFO": self.files["project-1/PKG-INFO"],
            "project-1/project.egg-info/top_level.txt": "_project\nproject\n",
            "project-1/setup.py": "setup(ext_modules=[Extension('_project')])",
            "project-1/project.py": "try:\n import _project\nexcept ImportError:\n pass\n",
            "project-1/_project.c": "",
        }
        packed = repack(archive(files), "project", "1", probe=True)
        with zipfile.ZipFile(io.BytesIO(packed)) as site:
            self.assertIn("project.py", site.namelist())
            self.assertNotIn("_project.c", site.namelist())
        for code in ("import _project", "try:\n import _other\nexcept ImportError:\n pass\n"):
            files["project-1/project.py"] = code
            self.assertIsNone(repack(archive(files), "project", "1", probe=True))

    def test_missing_implementation_is_only_optional_during_task_only_probes(self):
        data = archive(
            {
                "project-1/PKG-INFO": "Name: project\nVersion: 1\n",
                "project-1/project.egg-info/top_level.txt": "",
            }
        )
        self.assertIsNone(repack(data, "project", "1", probe=True, python_only=True))
        with self.assertRaisesRegex(ValueError, "module names"):
            repack(data, "project", "1")
        with patch("py2page.sdist.MEMBERS", 1):
            self.assertIsNone(repack(data, "project", "1", probe=True, python_only=True))
            with self.assertRaisesRegex(ValueError, "Too many"):
                repack(data, "project", "1", probe=True)
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            repack(
                archive({"project-1/../unsafe": ""}), "project", "1", probe=True, python_only=True
            )

    def test_unsafe_archives_and_build_steps(self):
        for path in ("/abs", "project-1/../secret", "project-1/file\\\\name", "other/secret"):
            with self.assertRaises(ValueError):
                sources(archive({**self.files, path: "x"}))
        link = zipfile.ZipInfo("project-1/linked")
        link.external_attr = 0o120777 << 16
        with self.assertRaisesRegex(ValueError, "linked"):
            sources(archive({**self.files, link: "target"}))
        for extra in ({"project-1/demo.c": ""}, {"project-1/setup.py": "setup(ext_modules=[])"}):
            with self.assertRaises(ValueError):
                repack(archive({**self.files, **extra}), "project", "1")


if __name__ == "__main__":
    unittest.main()
