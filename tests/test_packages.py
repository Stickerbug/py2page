"""Resolver and static source checks with small, in-memory releases."""

import hashlib
import io
import json
import unittest
import zipfile
from unittest.mock import patch

from packaging.requirements import Requirement

from py2page.build import format_hints
from py2page.cli import parser, plan
from py2page.packages import Wheel, candidates, release_runtime, resolve, wasm_wheel
from py2page.runtimes import DEFAULT
from py2page.sdist import repack, sources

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
