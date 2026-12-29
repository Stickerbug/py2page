"""Build a page from explicit sources. All user content travels through one JSON block."""

import base64
import json
import re
import shlex
import sys
import tomllib
from pathlib import Path
from typing import NamedTuple

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import Version

from . import BRAND, STAMP, libraries
from .analyze import analyze, make_fields, safe_path, title
from .assets import encode, gzip_asset, notice_assets, runtime_assets, sample_assets, wheel_asset
from .entrypoints import conversion_pair, conversion_title, declarations
from .environment import public_environment
from .local import Project, SourceTree, is_python_project
from .packages import coinstalled, release_runtime, resolve, runtime
from .presentation import declares_file, describe
from .runtimes import DEFAULT, RUNTIMES, choose, for_target
from .sample_tree import public_samples
from .stdlib import (
    import_providers,
    legacy_imports,
    module_imports,
    source_requirements,
    split_packages,
    supplement,
)
from .tasks import TEMPLATE, editable_files, organize

ROOT = Path(__file__).parent
WEB = ROOT / "web"
MAX_INPUT = 16 * 1024 * 1024
KEYS = {
    "auto_deps",
    "deps_as_of",
    "local_imports",
    "public_env",
    "more_options",
    "help_file",
    "helpers",
    "helper_wasm",
    "wheels",
    "helper_tools",
    "ocr_languages",
    "serial_threads",
    "serial_pool",
    "notebook_kernel",
    "onnx_runtime",
    "cjk_font",
    "merge_stderr",
    "python",
    "script",
    "directory",
    "bin",
    "package",
    "installed",
    "example",
    "examples",
    "sample",
    "include",
    "dependencies",
    "title",
    "description",
    "action",
    "stdout",
    "stdin",
    "timeout",
    "fields",
    "language",
    "autorun",
    "fast_start",
    "task_only",
}


class Prepared(NamedTuple):
    spec: dict
    sources: dict
    samples: dict
    core: dict
    wheels: dict
    programs: dict | None = None


def explicit_files(files, *, sources=False):
    items = {}
    for path in files:
        name = safe_path(path.name)
        if name.startswith(".") or path.is_symlink() or not path.is_file():
            raise ValueError(f"Expected a regular, non-hidden file: {path}")
        if sources and path.suffix != ".py":
            raise ValueError("Only .py files are supported by --include")
        if path.stat().st_size > MAX_INPUT:
            raise ValueError(f"{path} exceeds the 16 MiB limit")
        if name in items:
            raise ValueError(f"Duplicate filename: {name}")
        items[name] = encode(path.read_bytes())
    if sum(map(len, items.values())) > 48 * 1024 * 1024:
        raise ValueError("Too many embedded files")
    return items


def script_sources(script, include, follow):
    """Read the entry first. An unrelated pyproject.toml must not affect a script."""
    explicit = explicit_files([script, *(p for p in include if p.suffix == ".py")], sources=True)
    tree = SourceTree(script.parent)
    tree.sources = {name: base64.b64decode(text) for name, text in explicit.items()}
    tree.total = sum(len(data) for data in tree.sources.values())
    for path in include:
        if path.suffix != ".py":
            tree.include(path)
    if tree.total > 32 << 20 or len(tree.sources) > 1024:
        raise ValueError("Project exceeds 32 MiB or 1,024 files")
    supplied = set(tree.sources)
    if follow:
        tree.visit(tree.root / script.name)
    extra = sorted(tree.sources.keys() - supplied)
    data = tree.sources[script.name]
    source = declarations(script.name, data, tree.sources.get) if len(tree.sources) > 1 else data
    return {key: encode(raw) for key, raw in sorted(tree.sources.items())}, data, source, extra


def inline_metadata(source):
    blocks = re.findall(rb"(?m)^# /// script\r?\n((?:^#[^\n]*\n)*?)^# ///\r?$", source)
    if not blocks:
        return {}
    if len(blocks) != 1:
        raise ValueError("Use one PEP 723 script block")
    toml = "\n".join(line[1:].removeprefix(" ") for line in blocks[0].decode().splitlines())
    meta = tomllib.loads(toml)
    deps = meta.get("dependencies", [])
    if not isinstance(deps, list) or not all(isinstance(r, str) for r in deps):
        raise ValueError("Inline dependencies must be a list of requirements")
    if not isinstance(meta.get("requires-python", ""), str):
        raise ValueError("Inline requires-python must be a version specifier")
    return meta


# Only consider data formats explicitly advertised as package extras.
FORMATS = frozenset(
    "png jpg jpeg webp gif svg pdf md docx xlsx csv xls ods parquet xml html json yaml toml tsv".split()
)


def format_hints(examples, samples=()):
    hints = set()
    for example in examples:
        if isinstance(example, dict):
            example = example.get("command", "")
        if not isinstance(example, str):
            continue
        tokens = shlex.split(example)
        for i, token in enumerate(tokens[1:], 1):
            flag, _, value = token.partition("=")
            suffix = Path(value or flag).suffix[1:].lower()
            if suffix in FORMATS:
                hints.add(suffix)
            elif flag in ("--format", "--to", "--output-format") or tokens[i - 1] in (
                "--format",
                "--to",
                "--output-format",
            ):
                fmt = (value or flag).lower()
                if fmt in FORMATS:
                    hints.add(fmt)
    # A folder operand can hide a whole collection of Markdown inputs.
    # Only ask for an extra explicitly advertised by the selected release.
    if "md" in hints or any(Path(path).suffix.lower() in (".md", ".markdown") for path in samples):
        hints.add("markdown")
    return hints


def prepare(config, core=None, *, runtimes=None):
    shared_runtime = core is not None
    if config.keys() - KEYS:
        raise ValueError(f"Unknown settings: {sorted(config.keys() - KEYS)}")
    script, package = config.get("script"), config.get("package")
    selected = config.get("installed")
    if sum(map(bool, (script, package, selected))) != 1:
        raise ValueError(
            "Provide a .py file, Python project, .whl, --installed COMMAND or --package NAME"
        )
    public_env = public_environment(config.get("public_env", {}))
    local_wheels = {}
    if selected or (script and script.suffix == ".whl"):
        from .distributions import installed, local_wheel

        supplied = installed(selected) if selected else local_wheel(script)
        script = None
        local_wheels[supplied.name] = supplied
        package = f"{supplied.name}=={supplied.version}"
    if "examples" in config and "example" in config:
        raise ValueError("Choose example or examples, not both")
    examples = config.get("examples", config.get("example", ""))
    if isinstance(examples, str):
        examples = [examples]
    if not isinstance(examples, list) or not 1 <= len(examples) <= 64:
        raise ValueError("Provide between 1 and 64 example commands")
    multiple = len(examples) > 1
    samples = public_samples(config.get("sample", []))
    if config.get("ocr_languages") and "tesseract" not in config.get("helper_tools", []):
        config = dict(config, helper_tools=[*config.get("helper_tools", []), "tesseract"])
    dependencies = list(config.get("dependencies", []))
    if "git" in config.get("helper_tools", []):
        from .helpers import DULWICH

        dependencies.append(f"dulwich=={DULWICH}")
    sources = {}
    project = None
    inline = {}
    detected_sources = []
    if "local_imports" in config and (
        not isinstance(config["local_imports"], bool) or not script or script.suffix != ".py"
    ):
        raise ValueError("local_imports is a boolean option for a Python script")
    if "bin" in config and not is_python_project(script):
        if not package or selected:
            raise ValueError("Use --bin with a project directory, --package, or a wheel")
        selected = config["bin"]
        if not isinstance(selected, str) or not selected:
            raise ValueError("Expected a non-empty command name for --bin")
    if is_python_project(script):
        root = script.parent if script.name == "pyproject.toml" else script
        project = Project(root, config.get("bin"))
        for resource in config.get("include", []):
            project.include(resource)
        name = project.name
        dependencies += project.dependencies
    elif script:
        sources, raw, source, detected_sources = script_sources(
            script, config.get("include", []), config.get("local_imports", True)
        )
        inline = inline_metadata(raw)
        dependencies += inline.get("dependencies", [])
        name = script.stem
        entry = dict(kind="script", target="/src/" + script.name, command=script.name)
    else:
        if config.get("include"):
            raise ValueError("--include is for local scripts")
        name = canonicalize_name(Requirement(package).name)
        dependencies.insert(0, package)
    requires = project.requires if project else inline.get("requires-python", "")
    supplied_program = bool(local_wheels)
    if supplied_program:
        requires = local_wheels[name].metadata().get("Requires-Python", "")
    requested = config.get("python")
    native_wheel = False
    if local_wheels or "wheels" in config:
        from .distributions import local_requirements

        pins, available, native_wheel = local_requirements(
            config.get("wheels", []), local_wheels, package
        )
        dependencies.extend(pins)
        allowed = SpecifierSet(requires)
        available = {v for v in available if allowed.contains(RUNTIMES[v].python)}
        if not available or (requested and requested not in available):
            raise ValueError(
                "The specified project, Python version and local wheels require different ABIs"
            )
        if not requested and (native_wheel or available != set(RUNTIMES)):
            requested = next(v for v in RUNTIMES if v in available)
    lock = json.loads(core["pyodide-lock.json"]) if core is not None else None
    target = choose(name, requested, requires, existing=lock["info"]["python"] if lock else None)
    published = None
    if package and not supplied_program and not requested and core is None:
        target, published = release_runtime(Requirement(package))
    if core is None:
        # A collection selects the ABI independently for each app. Reuse a
        # compatible runtime without pinning later tools to the first choice.
        if runtimes is None:
            core = runtime(target)
        else:
            if target.python not in runtimes:
                runtimes[target.python] = runtime(target)
            core = runtimes[target.python]
        lock = json.loads(core["pyodide-lock.json"])
    explicit = all(
        ex.strip() if isinstance(ex, str) else isinstance(ex, dict) and ex.get("command")
        for ex in examples
    )
    # A sample-only build can verify its inferred invocation. Empty input,
    # incomplete task lists and explicit blank command entries still fail.
    sample_task = bool(samples) and not ({"examples", "example"} & config.keys())
    merge_stderr = config.get("merge_stderr", False)
    if not isinstance(merge_stderr, bool):
        raise ValueError("merge_stderr must be true or false")
    serial = config.get("serial_threads", False)
    pool = config.get("serial_pool", False)
    notebook = config.get("notebook_kernel", False)
    if notebook and (config.get("task_only") is False or config.get("autorun")):
        raise ValueError("A notebook kernel needs --task-only and manual execution")
    onnx_runtime = config.get("onnx_runtime", False)
    if onnx_runtime and config.get("task_only") is False:
        raise ValueError("--onnx-runtime requires task-only mode")
    task_only = config.get("task_only", notebook or onnx_runtime)
    if onnx_runtime:
        dependencies.append("numpy")
    if notebook:
        dependencies.append("ipython")
    for value, feature in (
        (serial, "Serial threads"),
        (pool, "Serial pool"),
        (notebook, "Notebook kernel"),
        (onnx_runtime, "ONNX Runtime"),
        (task_only, "Task-only mode"),
    ):
        if not isinstance(value, bool) or (value and not (explicit or sample_task)):
            raise ValueError(f"{feature} requires an explicit example command or a sample")
    omitted = [] if task_only else None
    hints = (
        {name: format_hints(examples, samples if config.get("auto_deps", True) else ()) | {"cli"}}
        if package and not Requirement(package).extras
        else {}
    )
    skipped_hints = []
    wheels = resolve(
        dependencies,
        lock,
        hints=hints,
        omitted=omitted,
        local=local_wheels,
        skipped_hints=skipped_hints,
        deps_as_of=config.get("deps_as_of"),
    )
    if package and name not in wheels:
        raise ValueError("Package is excluded by the target environment marker")
    warnings = list(project.warnings) if project else []
    if cutoff := config.get("deps_as_of"):
        warnings.append(
            f"Indirect PyPI dependencies limited to uploads through {cutoff} UTC. "
            "Review older versions before sharing. Explicit requirements and Pyodide pins are unchanged."
        )
    if notebook and not (
        "nbclient" in wheels and "pyzmq" in omitted and "jupyter-client" in wheels
    ):
        raise ValueError("Use --notebook-kernel only with a browser project using nbclient")
    if native_wheel:
        warnings.append(
            "A local WebAssembly wheel selected the browser ABI. Verify imports and shared libraries in an offline run."
        )
    if detected_sources:
        summary = ", ".join(detected_sources[:8]) + ("…" if len(detected_sources) > 8 else "")
        warnings.append(f"Included local imports: {summary}. Use --no-local-imports to disable.")
    if published and Version(wheels[name].version) != Version(published):
        warnings.append(
            f"Selected {name}=={wheels[name].version} for this browser. "
            f"The newest matching release is {published}. Pin a version to require it."
        )
    if public_env:
        warnings.append("Embedded public settings: " + ", ".join(sorted(public_env)))
    if task_only:
        warnings.append(
            "Task-only mode defers unavailable POSIX, terminal, virtual environment and shared "
            "memory calls until use, supports legacy newline and ENOENT checks, and disables "
            "automatic Rich refresh. Verify the selected task."
        )
    if skipped_hints:
        warnings.append(
            "Could not resolve inferred extras. Verify the example or request them explicitly: "
            + ", ".join(skipped_hints)
        )
    fast_start = config.get("fast_start", False)
    if target != DEFAULT:
        if not config.get("python"):
            warnings.append(
                f"Selected Python {target.python} to match the project's release or requirements."
            )
        if fast_start:
            fast_start = False
            warnings.append(
                "Fast start is available on the default Python runtime only. Using normal startup."
            )
    if omitted:
        warnings.append(
            "Task-only build. Unavailable indirect dependencies omitted: "
            + ", ".join(omitted)
            + ". Test real inputs before sharing."
        )
    tasks = []
    inspected = {}
    used_samples = set()
    used_fields = set()
    overrides = config.get("fields", {})
    if not isinstance(overrides, dict):
        raise ValueError("Expected a fields table")
    for number, item in enumerate(examples, 1):
        if isinstance(item, str):
            item = {"command": item}
        if (
            not isinstance(item, dict)
            or item.keys() - {"command", "name", "stdout"}
            or not isinstance(item.get("command"), str)
            or not isinstance(item.get("name", ""), str)
        ):
            raise ValueError(f"Example {number} needs a command string and optional name or stdout")
        argv = shlex.split(item["command"])
        if (multiple or "examples" in config) and not argv:
            raise ValueError(f"Example {number} cannot be empty")
        if any(x in {"|", "||", "&&", ">", ">>", "<", ";"} for x in argv):
            raise ValueError("Use a single command without shell pipes or redirection")
        module = False
        if argv and re.fullmatch(r"(python(w|3(\.\d+)?)?|py)(\.exe)?", Path(argv[0]).name):
            argv.pop(0)
            if argv[:1] == ["-m"]:
                argv.pop(0)
                module = True
                if not (package or project) or not argv:
                    raise ValueError("Use python -m MODULE with a package or Python project")
            elif package:
                raise ValueError("Use a console script name or python -m MODULE with --package")
            if not argv:
                raise ValueError("Expected a script or module after python")
        command = argv.pop(0) if argv else None
        if script and not project and command is not None and Path(command).name != script.name:
            raise ValueError(f"Start example {number} with {script.name} or python {script.name}")
        if selected and command is not None and (command != selected or module):
            raise ValueError(f"Start the example with the selected command {selected!r}")
        selection = (command, module)
        if selection not in inspected:
            if project:
                entry, source = project.discover(command, module=module)
            elif package:
                if module:
                    entry, source = wheels[name].module_entry(command)
                else:
                    entry, source = wheels[name].entry(
                        command or selected,
                        samples=() if config.get("stdin") else samples,
                        warnings=warnings,
                    )
            info = analyze(
                source,
                local=bool(script),
                wheel=wheels.get(name) if package else None,
                module=entry["target"].split(":")[0],
                symbol=entry["target"].partition(":")[2],
                modern_fastcore="fastcore" not in wheels
                or wheels["fastcore"].version.startswith("2."),
            )
            if config.get("help_file"):
                from .usage import supplement_options

                if inspected:
                    raise ValueError("Use one Python entry per --help-file")
                supplement_options(info, config["help_file"])
            inspected[selection] = (entry, info)
        entry, info = inspected[selection]
        if public_env:
            entry = dict(entry, publicEnv=public_env)
        if task_only:
            entry = dict(entry, taskOnly=True)
            if "jupyter-client" in wheels and "pyzmq" in omitted:
                entry["notebookTypes"] = True
                if notebook:
                    entry["notebookKernel"] = True
                else:
                    warnings.append(
                        "Kernel type imports only. ZeroMQ sockets and external Jupyter kernels are unavailable."
                    )
            if (
                package
                and entry["kind"] == "script"
                and entry["target"].removeprefix("/pkgs/") in wheels[name].conversions
            ):
                entry["legacyScript"] = True
                warnings.append(
                    "Python 2 script. Verify text encoding, arithmetic and output carefully. This browser runs converted code on Python 3."
                )
        if merge_stderr:
            entry = dict(entry, mergeStderr=True)
        if serial:
            entry = dict(entry, serialThreads=True)
        if pool:
            entry = dict(entry, serialPool=True)
        try:
            fields = make_fields(
                info,
                argv,
                samples,
                overrides,
                local=bool(script),
                stdin=config.get("stdin"),
                multiple=multiple,
                directory=config.get("directory"),
                exact=bool(command),
                more_options=config.get("more_options", False),
            )
        except ValueError as exc:
            raise ValueError(f"Example {number}: {exc}") from exc
        for f in fields:
            if f["kind"] == "stdin" and "sample" in f:
                raw = base64.b64decode(samples[f["sample"]])
                if len(raw) > 1 << 20 or b"\0" in raw:
                    raise ValueError("A standard input sample must be UTF-8 text up to 1 MiB")
                raw.decode("utf-8")
        used_samples.update(f["sample"] for f in fields if f.get("sample"))
        used_samples.update(n for f in fields for n in f.get("tree", []))
        used_fields.update(f["key"] for f in fields)
        warnings.extend(info.warnings)
        description = next(
            (info.commands.get(f["command"]) for f in fields if f.get("command")), ""
        )
        json_output = any(
            f.get("flag") in ("--print", "--template", "--output-template")
            and isinstance(f.get("value"), str)
            and TEMPLATE.fullmatch(f["value"])
            and f["value"].endswith("j")
            for f in fields
        )
        default_stdout = "output.json" if json_output else "output.txt"
        tasks.append(
            dict(
                fields=fields,
                entry=entry,
                title=item.get("name", ""),
                description=description if isinstance(description, str) else "",
                stdout=safe_path(item.get("stdout", config.get("stdout", default_stdout))),
            )
        )
    if multiple and samples.keys() - used_samples:
        raise ValueError(f"Unused samples: {sorted(samples.keys() - used_samples)}")
    if (multiple or config.get("more_options")) and overrides.keys() - used_fields:
        raise ValueError(f"Unknown fields: {sorted(overrides.keys() - used_fields)}")
    if project:
        sources = {key: encode(data) for key, data in sorted(project.sources.items())}
    imports = module_imports(
        [t["entry"] for t in tasks], sources, wheels.get(name) if package else None
    )
    converting = [w.name for w in wheels.values() if w.conversions]
    if converting:
        imports.add("lib2to3")
        warnings.append(
            "Using the standard 2to3 conversion in the browser for " + ", ".join(converting) + "."
        )
    fallback, legacy = legacy_imports(imports, wheels, target)
    if fallback:
        constraint = wheels[name].metadata().get("Requires-Python", "") if package else requires
        modules = ", ".join(legacy)
        if (
            not shared_runtime
            and not requested
            and SpecifierSet(constraint).contains(RUNTIMES[fallback].python)
        ):
            # Never carry a binary extension between interpreters.
            app = prepare({**config, "python": fallback}, runtimes=runtimes)
            app.spec["warnings"].insert(
                0, f"Selected Python {fallback} for removed standard library imports: {modules}."
            )
            return app
        warnings.append(
            f"Removed standard library modules: {modules}. Consider --python {fallback} or a backport."
        )
    if converting and target.python[:4] not in ("3.11", "3.12"):
        raise ValueError("The selected source packages need lib2to3. Try --python 3.12.")
    extra_stdlib = split_packages(imports, lock["packages"]) - wheels.keys()
    if extra_stdlib:
        wheels = resolve(sorted(extra_stdlib), lock, local=wheels)
    for part in supplement(imports, target.python, sources, wheels):
        wheels[part.name] = part
        warnings.append(f"Included {part.name} from CPython {part.version} for this command.")
    inferred = {}
    if not isinstance(config.get("auto_deps", True), bool):
        raise ValueError("auto_deps must be true or false")
    if script or config.get("auto_deps", True):
        known = (
            sys.stdlib_module_names
            | {"js", "pyodide", "pyodide_js"}
            | {f.split("/")[0].split(".")[0] for f in sources}
        )
        for wheel in wheels.values():
            with wheel.archive() as archive:
                known |= {p.split("/")[0].split(".")[0] for p in archive.namelist()}
        if config.get("auto_deps", True):
            roots = project.roots if project else [script.parent] if script else []
            providers = import_providers(imports, lock["packages"], known, roots)
            declared = {canonicalize_name(Requirement(req).name) for req in dependencies}
            # An unavailable requirement could have explicit version bounds.
            # Do not reintroduce the same distribution via a different import.
            declared.update(omitted or ())
            declared.update(wheels)
            extra = source_requirements(
                wheels.get(name) if package and not supplied_program else None,
                imports - known,
                declared,
            )
            # A published version range takes precedence over a guessed provider.
            declared.update(canonicalize_name(Requirement(d).name) for d in extra)
            inferred = {k: v for k, v in providers.items() if v not in declared}
            if inferred or extra:
                # Preserve pins already selected for this task. Only the
                # runtime lock or an explicitly known provider may resolve an undeclared import.
                from .resolver import Conflict

                try:
                    augmented = resolve(extra, lock, local=wheels, pinned=set(inferred.values()))
                    if conflicts := augmented.keys() & set(omitted or ()):
                        package_name = min(conflicts)
                        raise Conflict(f"{package_name} was explicitly omitted", package_name, [])
                    wheels = augmented
                except Conflict as exc:
                    # Guessed imports cannot override the user's own version pins.
                    # Integrity and transport errors remain fatal.
                    warnings.append(
                        f"Could not add inferred imports: {exc}. Use --with to select dependencies."
                    )
                    inferred = {}
                else:
                    known |= inferred.keys()
                    detected = ", ".join(f"{k} → {v}" for k, v in inferred.items())
                    if detected:
                        warnings.append(
                            f"Added from the Pyodide lock: {detected}. Use --no-auto-deps to disable."
                        )
                    if extra:
                        warnings.append(
                            f"Added for package imports: {', '.join(extra)}. Use --no-auto-deps to disable."
                        )
        unknown = sorted(
            {n.split(".")[0] for _, analysis in inspected.values() for n in analysis.imports}
            - known
        )
        if script and unknown:
            warnings.append(
                f"Review imports {', '.join(unknown)}. Add --with PACKAGE or --include FILE.py."
            )
    timeout = config.get("timeout", 60)
    if not isinstance(timeout, int) or not 1 <= timeout <= 600:
        raise ValueError("Timeout must be 1–600 seconds")
    for key in ("autorun", "stdin", "fast_start", "helpers", "more_options"):
        if key in config and not isinstance(config[key], bool):
            raise ValueError(f"{key} must be true or false")
    language = config.get("language", "en")
    if language not in ("en", "zh"):
        raise ValueError("Language must be en or zh")
    direction = conversion_title((t["entry"]["command"] for t in tasks), FORMATS)
    if direction:
        for t in tasks:
            if not t["title"]:
                t["title"] = " → ".join(p.upper() for p in conversion_pair(t["entry"]["command"]))
    organize(tasks, overrides, language)
    first = tasks[0]
    for wheel in wheels.values():
        if wheel.port:
            warnings.append(
                f"Using {wheel.name}=={wheel.version} built from pinned upstream sources for the selected WebAssembly ABI."
            )
            from .ports import LIMITS

            if limit := LIMITS.get(wheel.name):
                warnings.append(limit)
        elif wheel.platform_digest:
            warnings.append(
                f"Task-only build. {wheel.name}=={wheel.version} ships identical pure Python sources on Linux and Windows. Verify the requested task on WebAssembly."
            )
        elif wheel.python_only:
            warnings.append(
                f"Task-only build. Using {wheel.name}=={wheel.version} Python sources "
                "without native accelerators. Verify the output before sharing."
            )
        elif wheel.source_digest:
            warnings.append(
                f"{wheel.name}=={wheel.version} loaded from static sources. No native code or build hooks ran."
            )
    shared_packages = coinstalled(wheels)
    spec = dict(
        schema=1,
        name=name,
        brand=BRAND,
        language=language,
        title=config.get("title")
        or direction
        or (name if package and "-" in name else title(name)),
        description=config.get("description", info.description if script else ""),
        action=config.get("action", ""),
        fields=first["fields"],
        entry=first["entry"],
        stdout=first["stdout"],
        autorun=config.get("autorun", False),
        fast_start=fast_start,
        timeout=timeout,
        warnings=list(dict.fromkeys(warnings)),
        pyodide=target.version,
        python=lock["info"]["python"],
        sources=list(sources),
        samples=list(samples),
        packages=[
            dict(
                name=w.name,
                version=w.version,
                file=w.filename,
                url=w.url,
                sha256=w.sha256,
                builtin=w.builtin,
                **({"coInstall": True} if w.name in shared_packages else {}),
                **({"convert2to3": list(w.conversions)} if w.conversions else {}),
                **({"pythonOnly": True} if w.python_only else {}),
                **({"browserPort": True} if w.port else {}),
                **({"comparedSha256": w.platform_digest} if w.platform_digest else {}),
                **({"sourceSha256": w.source_digest} if w.source_digest else {}),
            )
            for w in wheels.values()
        ],
    )
    file_fields = [f for task in tasks for f in task["fields"] if f["kind"] == "file"]
    describe(spec, tasks, config, file_fields, language == "zh")
    if editable_files(tasks):
        spec["fileTool"] = True
    if shared := libraries.select(
        wheels,
        target,
        spec["warnings"],
        samples=samples,
        language=language,
        cjk_font=config.get("cjk_font"),
    ):
        spec["libraries"] = shared
    if onnx_runtime:
        from . import onnx

        spec.setdefault("libraries", []).extend(onnx.validate(wheels, target))
        spec["onnxRuntime"] = onnx.VERSION
        spec["warnings"].append(
            "Using ONNX Runtime Web for numeric CPU inference only. Requires WebAssembly SIMD and JSPI. Verify model predictions."
        )
    if detected_sources:
        spec["localImports"] = detected_sources
    if inferred:
        spec["inferredDependencies"] = inferred
    if task_only:
        spec["taskOnly"] = True
    if omitted:
        spec["omitted"] = omitted
    if notebook:
        spec["notebookKernel"] = True
        spec["warnings"].append(
            "Runs trusted notebook code using IPython in the worker. Requires JSPI. No external kernels, sockets, widgets or interactive input."
        )
    if serial:
        spec["serialThreads"] = True
        spec["warnings"].append(
            "Thread targets and ThreadPoolExecutor jobs run synchronously, one at a time. "
            "Do not use with background services, locks or concurrent producers."
        )
    if pool:
        spec["serialPool"] = True
        spec["warnings"].append(
            "multiprocessing.Pool jobs run in order and share Python state. "
            "Use only for independent work. Processes and IPC are unavailable."
        )
    programs = None
    has_tools = bool(config.get("helper_tools") or config.get("helper_wasm"))
    if has_tools and config.get("helpers") is False:
        raise ValueError("Remove --no-helpers when including a helper command")
    if config.get("helpers", has_tools or "subprocess" in imports):
        from .helpers import available_helpers, helper_programs

        registry = spec["helpers"] = available_helpers(wheels, sources)
        if has_tools:
            programs = helper_programs(config, registry)
            if "git" in config.get("helper_tools", []):
                from .helpers import check_git_provider

                check_git_provider(wheels["dulwich"])
                spec["warnings"].append(
                    "Git helper uses Dulwich for read-only workspace queries. No network, "
                    "system Git settings, commits or repository writes."
                )
            if "ruff" in config.get("helper_tools", []):
                spec["warnings"].append(
                    "Ruff helper uses the official browser API for UTF-8 files and .py directories. "
                    "Diagnostics use a concise format. Fixes require --unsafe-fixes."
                )
            if programs:
                spec["warnings"].append("Check redistribution rights for each local WASI helper.")
        spec["warnings"].append(
            "Only packaged helpers can run as child commands. "
            "This requires a browser with WebAssembly JS Promise Integration."
        )
    if any(f["kind"] == "folder" for task in tasks for f in task["fields"]):
        spec["workspace"] = True
    if cutoff:
        spec["depsAsOf"] = cutoff
    if multiple:
        spec.update(schema=2, tasks=tasks)
    return Prepared(spec, sources, samples, core, wheels, programs)


def wheel_notices(wheel):
    with wheel.archive() as z:
        return {
            name: z.read(name).decode("utf-8", "replace")
            for name in z.namelist()
            if re.match(r"(licen[cs]e|copyright|notice|copying)", Path(name).name, re.I)
        }


def content_policy(connections, *, extension=False, wasm=True, js_codegen=False, document=False):
    scripts = (
        "'self' 'wasm-unsafe-eval'" if extension else "'unsafe-inline' 'wasm-unsafe-eval' blob:"
    )
    if js_codegen:
        if extension or connections != "'none'":
            raise ValueError("JavaScript code generation is for offline pages only")
        scripts += " 'unsafe-eval'"
    if not wasm:
        scripts = scripts.replace(" 'wasm-unsafe-eval'", "")
    workers = "'self'" if extension else "blob:"
    frames = "frame-src blob:; " if document else ""
    return (
        f"default-src 'none'; {frames}script-src {scripts}; style-src 'unsafe-inline'; "
        f"img-src data: blob:; media-src blob:; font-src data:; worker-src {workers}; "
        f"connect-src {connections}; form-action 'none'; base-uri 'none'; object-src 'none'"
    )


def page_parts(apps, mode):
    """A shared runtime and wheel pool with per-tool inputs, arguments and dependencies."""

    def read(name):
        source = (WEB / name).read_text("utf8")
        if name == "media-net.js":
            # Bind both fetch paths to this build, independent of job input.
            source = source.replace("__MEDIA_ACCESS__", access)
            source = source.replace("__MEDIA_ORIGIN__", media.get("origin", ""))
        return source

    if apps[0].spec.get("engine"):
        from .engines import engine_data

        if len(apps) != 1:
            raise ValueError("Each WebAssembly app needs a standalone page")
        extras = ["engine.js"]
        renderer = apps[0].spec["engine"].get("abi") == "dom"
        if renderer:
            extras.append("document-frame.js")
        style = read("style.css") + read("engine.css")
        if apps[0].spec.get("fileTool"):
            extras.append("file-preview.js")
            style += read("file-app.css")
        if apps[0].spec["engine"].get("abi") == "xdiff":
            extras.append("git-preview.js")
            style += read("git.css")
        if apps[0].spec.get("workspace"):
            extras.append("workspace.js")
            style += read("workspace.css")
        return (
            app_template(
                "'none'",
                style,
                document=renderer,
                js_codegen=apps[0].spec["engine"].get("abi") == "javascript"
                and apps[0].spec["engine"].get("jsCodegen") is True,
            ),
            "\n".join(read(x) for x in (*extras, *UI_SCRIPTS)),
            engine_data(apps[0], mode),
        )

    assets, remote = runtime_assets(
        apps[0].core,
        mode,
        fast_start=apps[0].spec.get("fast_start", False),
        target=for_target(apps[0].spec.get("python", DEFAULT.python)),
    )
    worker = read("worker-common.js") + "\n" + read("worker.js")
    runner = read("run.py")
    if any(lib["name"] == "layout" for app in apps for lib in app.spec.get("libraries", ())):
        runner += "\n" + read("layout.py")
    if any(w.conversions for app in apps for w in app.wheels.values()):
        runner += "\n" + read("convert2to3.py")
    if any(app.spec.get("taskOnly") for app in apps):
        runner += "\n" + read("limited.py")
    if any(app.spec.get("entry", {}).get("notebookTypes") for app in apps):
        runner += "\n" + read("notebook.py")
    if any(app.spec.get("notebookKernel") for app in apps):
        runner += "\n" + read("kernel.py")
    if any(app.spec.get("onnxRuntime") for app in apps):
        runner += "\n" + read("onnx.py")
        worker += "\n" + read("onnx.js")
    if any(app.spec.get("serialThreads") or app.spec.get("serialPool") for app in apps):
        runner += "\n" + read("serial.py")
    if any("git" in app.spec.get("helpers", {}).get("tools", {}) for app in apps):
        runner += "\n" + read("git-helper.py")
    if any("ruff" in app.spec.get("helpers", {}).get("tools", {}) for app in apps):
        runner += "\n" + read("ruff-helper.py")
        worker += "\n" + read("ruff-helper.js")
    if any("tesseract" in app.spec.get("helpers", {}).get("tools", {}) for app in apps):
        worker += "\n" + read("raster.js") + "\n" + read("ocr.js") + "\n" + read("ocr-helper.js")
    if any(app.programs is not None for app in apps):
        worker += "\n" + read("helper-tools.js")
        if any(app.programs for app in apps):
            worker += "\n" + read("wasi-files.js") + "\n" + read("engine-wasi.js")
    if any(app.spec.get("helpers") for app in apps):
        worker += "\n" + read("helpers.js")
        runner += "\n" + read("helpers.py")
    media = apps[0].spec.get("media")
    if media:
        if len(apps) != 1 or remote:
            raise ValueError("Media needs its own self-contained HTML")
        access = "session" if media.get("session") else "public" if media["links"] else "offline"
        if media.get("extension"):
            access = "extension"
        worker = "\n".join([read("media-net.js"), read("media-worker.js"), worker])
    if mode == "compact":
        codec = (ROOT / "vendor" / "fzstd-0.1.1.min.js").read_text("utf8")
        worker = ";\n".join([codec, read("compact.js"), worker])
    pool = {}
    catalog = []
    for app in apps:
        libraries.pack(app.spec.get("libraries", ()), mode, pool)
        for wheel in app.wheels.values():
            if wheel.sha256 not in pool:
                pool[wheel.sha256] = {
                    "asset": wheel_asset(wheel, mode),
                    "notices": notice_assets(wheel_notices(wheel)),
                }
        catalog.append(dict(spec=app.spec, sources=app.sources, samples=sample_assets(app.samples)))
    # Native file engines provide their own terms. Include only the components
    # used by this page, plus all downstream notices supplied by its packages.
    components = ["cpython", "emscripten", "inter", "py2page", "pyodide"]
    if mode == "compact":
        components.append("fzstd")
    if media:
        components.append("mediabunny")
    notices = {name: (ROOT / "licenses" / f"{name}.txt").read_text("utf-8") for name in components}
    for item, app in zip(catalog, apps):
        if app.programs is not None:
            from .helpers import pack_tools

            item["toolAssets"] = pack_tools(app, mode, notices)
    data = dict(
        assets=assets,
        remote=remote,
        pool=pool,
        notices=notice_assets(notices),
        worker=worker,
        runner=runner,
    )
    if media:
        catalog[0]["sources"] = {
            "media_adapter.py": encode((WEB / "media_runtime.py").read_bytes())
        }
        if not media.get("extension"):
            data["processor"] = gzip_asset((ROOT / "vendor" / "mediabunny-1.66.8.js").read_bytes())
        data["clips"] = {
            n: encode((WEB / n).read_bytes())
            for n in ("bay-720.webm", "bay-360.webm", "bay.en.vtt", "bay.zh-Hans.vtt")
        }
    if len(catalog) == 1:
        data.update(catalog[0])
    else:
        data["catalog"] = catalog
    policy = " ".join(item["url"] for item in remote.values()) or "'none'"
    scripts = list(UI_SCRIPTS)
    if media:
        scripts[-1:-1] = ["media.js", "media-folder.js"]
        if media["links"]:
            scripts[-1:-1] = ["media-net.js", "media-disk.js"]
            policy = media.get("origin") or ("'self'" if media.get("session") else "https:")
            if media.get("extension"):
                scripts.insert(-1, "extension.js")
    if remote:
        scripts.insert(0, "lite.js")
    css = read("style.css") + (read("media.css") if media else "")
    if any(
        f["kind"] == "stdin"
        for app in apps
        for task in app.spec.get("tasks", [app.spec])
        for f in task.get("fields", [])
    ):
        scripts.insert(0, "engine.js")
        css += read("engine.css")
    if any(app.spec.get("fileTool") for app in apps):
        scripts.insert(0, "file-preview.js")
        css += read("file-app.css")
    if any(app.spec.get("workspace") for app in apps):
        scripts.insert(0, "workspace.js")
        css += read("workspace.css")
    if media and media.get("extension"):
        css += read("extension.css")
    template = app_template(policy, css, extension=bool(media and media.get("extension")))
    return template, "\n".join(read(x) for x in scripts), data


UI_SCRIPTS = ("common.js", "raster.js", "ui.js", "tasks.js", "preview.js", "app.js")


def app_template(policy, css, *, extension=False, wasm=True, js_codegen=False, document=False):
    return (
        (WEB / "index.html")
        .read_text("utf8")
        .replace("__STAMP__", STAMP)
        .replace(
            "__POLICY__",
            content_policy(
                policy, extension=extension, wasm=wasm, js_codegen=js_codegen, document=document
            ),
        )
        .replace("__STYLE__", css)
        .replace("__FONT__", encode((WEB / "inter.woff2").read_bytes()))
    )


def embed_data(template, data):
    packed = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return template.replace("__DATA__", packed, 1)


def render_page(template, ui, data, apps, blocks=""):
    """Add optional viewers once, outside every command's worker and asset pool."""
    from .pdf_preview import payload, wants_pdf

    viewers = []
    if any(wants_pdf(app.spec) for app in apps):
        data["pdf"] = payload()
        viewers.append("pdf")
    if any(declares_file(app.spec, ".ipynb", "application/x-ipynb+json") for app in apps):
        viewers.append("notebook")
    for viewer in viewers:
        style = (WEB / f"{viewer}-preview.css").read_text("utf8")
        template = template.replace("</style>", style + "</style>", 1)
        ui = (WEB / f"{viewer}-preview.js").read_text("utf8") + "\n" + ui
    program = blocks + f"<script>{ui}</script>"
    return embed_data(template.replace("__PROGRAM__", program, 1), data)


def render_apps(apps, mode):
    if len(apps) > 1 and (
        any(a.spec.get("engine") or a.spec.get("browserApp") for a in apps)
        or len({a.spec.get("python") for a in apps}) > 1
    ):
        from .toolbox import render as render_toolbox

        return render_toolbox(apps, mode)
    if apps[0].spec.get("browserApp"):
        from .browserapps import page

        return page(apps[0])
    template, ui, data = page_parts(apps, mode)
    return render_page(template, ui, data, apps)


def render(spec, sources, samples, core, wheels, programs=None):
    return render_apps([Prepared(spec, sources, samples, core, wheels, programs)], "offline")
