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

from . import BRAND, STAMP
from .analyze import analyze, make_fields, safe_path, title
from .assets import encode, gzip_asset, notice_assets, runtime_assets, sample_assets, wheel_asset
from .entrypoints import conversion_pair, conversion_title, declarations
from .environment import public_environment
from .local import Project, SourceTree, is_python_project
from .packages import release_runtime, resolve, runtime
from .presentation import describe
from .runtimes import DEFAULT, RUNTIMES, choose, for_target
from .sample_tree import public_samples
from .stdlib import import_providers, legacy_imports, module_imports, split_packages
from .tasks import TEMPLATE, editable_files, organize

ROOT = Path(__file__).parent
WEB = ROOT / "web"
MAX_INPUT = 16 * 1024 * 1024
KEYS = {
    "auto_deps",
    "local_imports",
    "public_env",
    "more_options",
    "helpers",
    "helper_wasm",
    "helper_tools",
    "serial_threads",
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


def format_hints(examples):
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
    dependencies = list(config.get("dependencies", []))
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
    if local_wheels:
        requires = local_wheels[name].metadata().get("Requires-Python", "")
    lock = json.loads(core["pyodide-lock.json"]) if core is not None else None
    target = choose(
        name, config.get("python"), requires, existing=lock["info"]["python"] if lock else None
    )
    published = None
    if package and not local_wheels and not config.get("python") and core is None:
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
    serial = config.get("serial_threads", False)
    task_only = config.get("task_only", False)
    for value, feature in ((serial, "Serial threads"), (task_only, "Task-only mode")):
        if not isinstance(value, bool) or (value and not (explicit or sample_task)):
            raise ValueError(f"{feature} requires an explicit example command or a sample")
    omitted = [] if task_only else None
    hints = (
        {name: format_hints(examples) | {"cli"}}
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
    )
    if package and name not in wheels:
        raise ValueError("Package is excluded by the target environment marker")
    warnings = list(project.warnings) if project else []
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
            "Task-only mode defers unavailable POSIX, virtual environment and shared memory calls until use "
            "and accepts legacy universal newline mode. Rich progress displays use manual "
            "refresh. Verify the selected task."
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
    for wheel in wheels.values():
        if wheel.python_only:
            warnings.append(
                f"Task-only build. Using {wheel.name}=={wheel.version} Python sources "
                "without native accelerators. Verify the output before sharing."
            )
        elif wheel.source_digest:
            warnings.append(
                f"{wheel.name}=={wheel.version} loaded from static sources. No native code or build hooks ran."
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
            )
            inspected[selection] = (entry, info)
        entry, info = inspected[selection]
        if public_env:
            entry = dict(entry, publicEnv=public_env)
        if task_only:
            entry = dict(entry, taskOnly=True)
        if serial:
            entry = dict(entry, serialThreads=True)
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
    fallback, legacy = legacy_imports(imports, wheels, target)
    if fallback:
        constraint = wheels[name].metadata().get("Requires-Python", "") if package else requires
        modules = ", ".join(legacy)
        if (
            not shared_runtime
            and not config.get("python")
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
    extra_stdlib = split_packages(imports, lock["packages"]) - wheels.keys()
    if extra_stdlib:
        wheels = resolve(sorted(extra_stdlib), lock, local=wheels)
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
            inferred = {k: v for k, v in providers.items() if v not in wheels and v not in declared}
            if inferred:
                # Preserve pins already selected for this task. Only the
                # runtime lock may resolve an undeclared import.
                from .resolver import Conflict

                try:
                    augmented = resolve([], lock, local=wheels, pinned=set(inferred.values()))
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
                    warnings.append(
                        f"Added from the Pyodide lock: {detected}. Use --no-auto-deps to disable."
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
                **({"pythonOnly": True} if w.python_only else {}),
                **({"sourceSha256": w.source_digest} if w.source_digest else {}),
            )
            for w in wheels.values()
        ],
    )
    file_fields = [f for task in tasks for f in task["fields"] if f["kind"] == "file"]
    describe(spec, tasks, config, file_fields, language == "zh")
    if editable_files(tasks):
        spec["fileTool"] = True
    if detected_sources:
        spec["localImports"] = detected_sources
    if inferred:
        spec["inferredDependencies"] = inferred
    if task_only:
        spec["taskOnly"] = True
    if omitted:
        spec["omitted"] = omitted
    if serial:
        spec["serialThreads"] = True
        spec["warnings"].append(
            "Thread targets and ThreadPoolExecutor jobs run synchronously, one at a time. "
            "Do not use with background services, locks or concurrent producers."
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
            if programs:
                spec["warnings"].append("Check redistribution rights for each local WASI helper.")
        spec["warnings"].append(
            "Only packaged helpers can run as child commands. "
            "This requires a browser with WebAssembly JS Promise Integration."
        )
    if any(f["kind"] == "folder" for task in tasks for f in task["fields"]):
        spec["workspace"] = True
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


def content_policy(connections, *, extension=False, wasm=True, js_codegen=False):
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
    return (
        f"default-src 'none'; script-src {scripts}; style-src 'unsafe-inline'; "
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
    if any(app.spec.get("taskOnly") for app in apps):
        runner += "\n" + read("limited.py")
    if any(app.spec.get("serialThreads") for app in apps):
        runner += "\n" + read("serial.py")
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


UI_SCRIPTS = ("common.js", "ui.js", "tasks.js", "preview.js", "app.js")


def app_template(policy, css, *, extension=False, wasm=True, js_codegen=False):
    return (
        (WEB / "index.html")
        .read_text("utf8")
        .replace("__STAMP__", STAMP)
        .replace(
            "__POLICY__",
            content_policy(policy, extension=extension, wasm=wasm, js_codegen=js_codegen),
        )
        .replace("__STYLE__", css)
        .replace("__FONT__", encode((WEB / "inter.woff2").read_bytes()))
    )


def embed_data(template, data):
    packed = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return template.replace("__DATA__", packed, 1)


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
    return embed_data(template.replace("__PROGRAM__", f"<script>{ui}</script>"), data)


def render(spec, sources, samples, core, wheels, programs=None):
    return render_apps([Prepared(spec, sources, samples, core, wheels, programs)], "offline")
