"""Bounded retries for trusted offline command examples. Never execute guest diagnostics."""

import re
import shlex
from copy import copy

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from .diagnostics import JUPYTER_RUNNER
from .resolver import Conflict
from .verify import CommandError


class PossibleDestination(ValueError):
    """One unsupplied file might be an output. Require the real download to prove it."""

    def __init__(self, key, paths):
        self.key, self.paths = key, paths
        super().__init__(f"Unfilled file argument {key}")


def detect_destination(args, spec, config):
    """Only override the same unfilled operand after checking every affected task."""
    if args.input or not config.get("example", config.get("examples")):
        return
    if spec.get("tasks") and args.task != "all":
        return
    key = None
    paths = []
    for task in spec.get("tasks") or [spec]:
        candidate = unfilled_operand(args, task, config, spec.get("samples"))
        if not candidate or (key is not None and candidate["key"] != key):
            return
        key = candidate["key"]
        paths.append(candidate["path"])
    raise PossibleDestination(key, paths)


def unfilled_operand(args, spec, config, samples):
    fields = spec["fields"]
    if not (
        args.stdin_file
        or args.expect_file
        or any(f.get("sample") for f in fields)
        or (samples and any(f["kind"] == "stdin" for f in fields))
    ):
        return
    missing = [f for f in fields if f["kind"] == "file" and not f.get("sample")]
    if len(missing) != 1:
        return
    field = missing[0]
    key, path = field["key"], field.get("path")
    if (
        not path
        or not field.get("required")
        or field.get("uriPrefix")
        or path != field.get("value")
        or not re.fullmatch(r"[.@:\w-]{1,128}", key)
        or key in config.get("fields", {})
        or path in (spec.get("stdout"), "output.txt", "diagnostics.txt")
        or any(f.get("stdoutFormat") for f in fields)
        or any(f["kind"] == "output" and f.get("value") == path for f in fields)
    ):
        return
    return field


def declared_extra(message, package, available):
    """Only recognize an explicit profile of the selected package in its own error.

    The registry name and allowed extra values come from previously validated
    metadata. Never read a requirement, shell command or URL from guest text.
    """
    offered = {canonicalize_name(e) for e in available if re.fullmatch(r"[\w.-]{1,64}", e)}
    offered -= {"test", "tests", "dev", "docs", "all", "testing", "lint", "build"}
    requested = set()
    for name, items in re.findall(
        r"(?<![\w.-])([a-zA-Z0-9._-]+)\[([a-zA-Z0-9._-]+(?:,\s*[a-zA-Z0-9._-]+){0,3})\]", message
    ):
        if canonicalize_name(name) != canonicalize_name(package):
            continue
        extras = {canonicalize_name(item.strip()) for item in items.split(",")}
        if extras <= offered:
            requested.add(",".join(sorted(extras)))
    # For example, a --feature option can be on by default while the
    # dependency is distributed under package[feature]. Require both the
    # exact name in the diagnostic and its verified Provides-Extra entry.
    for option, missing in re.findall(
        r"""Invalid value for ['"]--([\w.-]+)['"]:\s*([\w.-]+) (?:is )?not installed\b""",
        message,
    ):
        name = canonicalize_name(option)
        if name in offered and canonicalize_name(missing) == name:
            requested.add(name)
    if requested == {"lite", "full"}:
        return "lite"
    if len(requested) == 1:
        return requested.pop()


def declared_module(message, packages):
    """Return a pin from the validated tree, never the guest-provided spelling or version."""
    from .npm import NAME, SPEC

    missing = {
        a or b
        for a, b in re.findall(
            r"(?:Module not found in bundle|Dynamic require needs a bundled JSON file): "
            r"([@/\w.~-]{1,214})(?=\s|\]|$)"
            r"|Failed to resolve module specifier ['\"]([@/\w.~-]{1,214})['\"]",
            message,
        )
    }
    if len(missing) != 1:
        return
    for item in packages:
        name = item.get("alias", item["name"])
        if item.get("direct") and name in missing and NAME.fullmatch(name):
            pin = f"{item['name']}@{item['version']}"
            if SPEC.fullmatch(pin) and item["version"] != "latest":
                return f"{name}@npm:{pin}" if "alias" in item else pin


# These projects publish browser implementations in lockstep with their
# native packages. Only substitute an installed direct dependency, never the
# selected program itself. Use its verified version, not text in a diagnostic.
BROWSER_PACKAGES = {
    "rollup": ("@rollup/wasm-node", ("native Rollup build",)),
    "esbuild": ("esbuild-wasm", ("Unsupported platform: linux wasm32",)),
    "@swc/core": ("@swc/wasm", ("Failed to load native binding",)),
    "lightningcss": ("lightningcss-wasm", ("lightningcss.linux-wasm32-",)),
}


def browser_dependency(message, packages):
    matches = set()
    for module in packages:
        name = module["name"]
        if not module.get("direct") or module.get("alias") or name not in BROWSER_PACKAGES:
            continue
        target, failures = BROWSER_PACKAGES[name]
        version = module["version"]
        if re.fullmatch(r"\d+\.\d+\.\d+", version) and any(f in message for f in failures):
            matches.add(f"{name}@npm:{target}@{version}")
    if len(matches) == 1:
        return matches.pop()
    # This bridge has independent version numbers. Only the exact installed
    # native binding is eligible. The final file must pass browser verification.
    if (
        not matches
        and "Could not find module root given file:" in message
        and "blob:" in message
        and [m["version"] for m in packages if m["name"] == "node-expat" and not m.get("alias")]
        == ["2.4.1"]
    ):
        return "node-expat@npm:expat-wasm@5.0.2"


def javascript_suggestion(error, settings):
    from .npm import overrides

    if not isinstance(error, CommandError) or not settings.get("auto_deps", True):
        return
    pin = getattr(error, "module_pin", None)
    missing = getattr(error, "launcher_dependency", None)
    if not pin and missing and settings.get("npm"):
        from .npm import SPEC, matching, metadata

        name, requirement = missing["name"], missing["range"]
        if name in overrides(settings.get("dependencies", [])):
            return
        info = metadata(name, requirement)
        version = info.get("version", "")
        pin = f"{name}@{version}"
        if (
            info.get("name") != name
            or not SPEC.fullmatch(pin)
            or not any(matching([version], requirement))
        ):
            return
        error.module_pin = pin
        return (
            "modules",
            f"The published launcher exits without {pin}, declared as a development dependency",
        )
    peer = getattr(error, "native_peer", None)
    if (
        not pin
        and peer
        and settings.get("npm")
        and peer["name"] not in overrides(settings.get("dependencies", []))
        and re.search(
            r"TypeError: (?:Cannot read propert(?:y|ies) of undefined|[^\n]{1,120} is not a (?:function|constructor))",
            error.diagnostics,
        )
    ):
        from .npm import previous_peer

        if pin := previous_peer(peer):
            error.module_pin = pin
            return (
                "modules",
                f"Use {pin} within the declared peer range after an API error with the native release",
            )
    if not pin:
        return
    if overrides([pin]).keys() & overrides(settings.get("dependencies", [])).keys():
        return
    if getattr(error, "wasm_adapter", False):
        if pin == "node-expat@npm:expat-wasm@5.0.2":
            return (
                "modules",
                "Use Expat Wasm for basic XML parser events without external entities or DTDs",
            )
        return "modules", f"Use a matching WebAssembly distribution for {pin.split('@npm:')[0]}"
    return "modules", f"The command loads the declared dependency {pin} by name"


def additional_dependency(error, settings):
    if not settings.get("auto_deps", True):
        return
    dependencies = [Requirement(r) for r in settings.get("dependencies", ())]
    names = {canonicalize_name(r.name) for r in dependencies}
    if (
        re.search(r"No module named ['\"]pkg_resources['\"]", str(error))
        and "setuptools" not in names
    ):
        return "setuptools==80.9.0"
    if not settings.get("package"):
        return
    package = Requirement(settings["package"])
    name = canonicalize_name(package.name)
    if package.extras or name in names or package.url or package.marker:
        return
    provider = getattr(error, "provider", None)
    if provider:
        if canonicalize_name(Requirement(provider).name) not in names:
            return provider
        return
    if extra := getattr(error, "extra", None):
        return f"{name}[{extra}]{package.specifier}"


def previous_python(error):
    """Recognize only APIs known to exist in the pinned browser distributions."""
    from .stdlib import LAST_STDLIB

    running = getattr(error, "python", None)
    if not running:
        return
    message = str(error)
    match = re.search(r"No module named ['\"]([\w]+)['\"]", message)
    version = LAST_STDLIB.get(match[1]) if match else None
    if not version:
        # Do not take a version string, package or URL from the guest log.
        groups = [
            ("3.13", "pkgutil", ("find_loader", "get_loader")),
            ("3.13", "ast", ("Num", "Str", "Bytes", "NameConstant", "Ellipsis")),
            ("3.11", "pkgutil", ("ImpImporter", "ImpLoader")),
            ("3.11", "configparser", ("SafeConfigParser",)),
        ]
        for target, module, names in groups:
            if any(
                f"module '{module}' has no attribute '{name}'" in message
                or f"cannot import name '{name}' from '{module}'" in message
                for name in names
            ):
                version = target
                break
    if version and tuple(map(int, running.split(".")[:2])) > tuple(map(int, version.split("."))):
        return version


def requested_helper(message):
    if "Bad git executable" in message and "GIT_PYTHON_GIT_EXECUTABLE" in message:
        return "git"
    if "tesseract is not installed or it's not in your PATH" in message:
        return "tesseract"
    names = {
        helper
        for helper in ("jq", "git", "ruff", "tesseract")
        if f"Command not packaged for this browser: '{helper}'" in message
    }
    if len(names) == 1:
        return names.pop()


def suggestion(error, settings):
    """Only allow flags with known semantics. Respect explicit opt-outs in TOML and CLI."""
    if isinstance(error, Conflict):
        if error.legacy and "task_only" not in settings:
            return (
                "task_only",
                "Check if the Python 2 distribution contains only convertible scripts",
            )
        if error.indirect and "task_only" not in settings:
            return "task_only", "An indirect dependency has no browser build"
        return
    if not isinstance(error, CommandError):
        return
    message = error.diagnostics
    if "python" not in settings and (version := previous_python(error)):
        return "python", f"The program uses a standard library API available in Python {version}"
    if (
        settings.get("auto_deps", True)
        and "onnx_runtime" not in settings
        and "onnxruntime" in getattr(error, "omitted", [])
        and "No module named 'onnxruntime'" in message
    ):
        return "onnx_runtime", "Use ONNX Runtime Web for a missing ONNX CPU inference backend"
    if (
        getattr(error, "cutoff", None)
        and settings.get("auto_deps", True)
        and "deps_as_of" not in settings
    ):
        return "deps_as_of", "A required API was present when the project was published"
    if dependency := additional_dependency(error, settings):
        return "dependencies", f"The command needs {dependency} at runtime"
    # PEP 517 frontends can hide the failure of the in-process project
    # under a second, isolated fallback. Only retry the packaged Python
    # hooks. Browser workers do not create a venv or download build tools.
    if (
        "helpers" not in settings
        and "project_wheel_metadata" in message
        and "build/env.py" in message
        and "No module named 'venv'" in message
    ):
        return "helpers", "Try the packaged build backend in a child worker"
    if "task_only" not in settings and re.search(
        r"No module named ['\"](?:grp|pwd|venv|_posixshmem|curses)['\"]"
        r"|cannot import name ['\"]openpty['\"] from ['\"]os['\"]"
        r"|invalid mode: ['\"](?:rU|Ur|U)['\"]"
        r"|FileNotFoundError: \[Errno 44\] No such file or directory"
        r"|rich/live\.py[\s\S]*can't start new thread",
        message,
    ):
        return "task_only", "The command imports an unavailable OS API or uses a legacy mode"
    if settings.get("helpers") is not False:
        if (
            "Failed to find runtime dependency" in message
            and "in PATH" in message
            and "helpers" not in settings
        ):
            return "helpers", "The command checks PATH for packaged helpers"
        helper = requested_helper(message)
        if helper and helper not in settings.get("helper_tools", ()):
            return "helper_tools", f"The command requested a {helper} executable"
        if "helpers" not in settings and "emscripten does not support processes" in message:
            return "helpers", "The command called subprocess"
    if re.search(JUPYTER_RUNNER, message):
        # Notebook execution is an explicit trust decision, never an automatic retry.
        return
    if "serial_threads" not in settings:
        if "can't start new thread" in message:
            return "serial_threads", "The command tried to start a thread"
        if (
            "No module named '_multiprocessing'" in message
            and "multiprocessing/pool.py" in message
            and ("ThreadPool(" in message or "multiprocessing/dummy/" in message)
        ):
            return "serial_threads", "The thread pool needs an unavailable system semaphore"


def portable_command(error, config):
    """Try a matching browser build for a native CLI.

    The input must be an explicitly named command. Only switch when there
    are no untranslatable settings. Never take the target from program output.
    """
    from .engines import ENGINES
    from .npm import ArchiveLimit, parse_spec
    from .packages import SourceLimit
    from .wasi_ports import WASI_PORTS

    if not config.get("example") or not config.get("auto_deps", True):
        return
    if set(config) - {
        "package",
        "npm",
        "example",
        "fast_start",
        "auto_deps",
        "mode",
        "language",
        "sample",
        "stdin",
        "stdout",
        "title",
        "description",
        "action",
        "timeout",
    }:
        return
    if config.get("package") and isinstance(error, (Conflict, SourceLimit)):
        req = Requirement(config["package"])
        tool = canonicalize_name(req.name)
        if tool == "ruff":
            version = ENGINES[tool].version
        elif tool in WASI_PORTS and not WASI_PORTS[tool].npm:
            version = WASI_PORTS[tool].version
        else:
            return
        if req.marker or req.url or req.extras or not req.specifier.contains(version):
            return
        if isinstance(error, Conflict) and error.causes != {tool, ""}:
            return
        if isinstance(error, SourceLimit) and (error.package, error.version) != (
            tool,
            version,
        ):
            return
    elif config.get("npm") and isinstance(error, (CommandError, ArchiveLimit)):
        name, pin = parse_spec(config["npm"])
        pkg, version = getattr(error, "browser_root", None) or (None, None)
        if (
            name != pkg
            or not version
            or not re.fullmatch(r"\d+\.\d+\.\d+", version)
            or pin not in ("latest", version)
        ):
            return
        if (
            name == "rollup"
            and isinstance(error, CommandError)
            and "native Rollup build" in error.diagnostics
        ):
            return "npm", "@rollup/wasm-node@" + version
        for command, port in WASI_PORTS.items():
            if (
                (port.npm, port.version) == (name, version)
                and isinstance(error, CommandError)
                and port.native_failure
                and port.native_failure in error.diagnostics
            ):
                return "tool", command
        tool = {
            "esbuild": "esbuild",
            "@biomejs/biome": "biome",
            "@tailwindcss/cli": "tailwindcss",
            "@mermaid-js/mermaid-cli": "mmdc",
        }.get(name)
        if not tool or version != ENGINES[tool].version:
            return
    else:
        return
    return "tool", tool


def adapted(args, config, attempt):
    """Verify each candidate before permitting the caller to write any files."""
    from .javascript import is_javascript
    from .local import is_python_project
    from .project import is_source

    path = config.get("script")
    javascript = bool(config.get("npm")) or is_javascript(path)
    native = bool(config.get("wasm")) or (
        not javascript and is_source(path) and not is_python_project(path)
    )
    if (
        not (
            native or path or config.get("package") or config.get("installed") or config.get("npm")
        )
        or config.keys() & {"tool", "download_url"}
        or any(k.startswith("media_") for k in config)
        or config.get("mode") == "lite"
        or not (config.get("example") or config.get("examples") or config.get("sample"))
    ):
        raise ValueError(
            "--adapt needs a Python, JavaScript or WASI example or sample for an offline or compact page"
        )
    options = copy(args)
    options.verify = True
    examples = config.get("example") or config.get("examples")
    if options.task is None and isinstance(examples, (list, tuple)) and len(examples) > 1:
        options.task = "all"
    changes = []
    destination = None
    # A CLI extra can require both task-only resolution and subprocess
    # support before the guest can report which packaged helper it needs.
    max_changes = 4
    for index in range(max_changes + 1):
        try:
            apps, protected, spec, page = attempt(options)
        except PossibleDestination as error:
            if index == max_changes or destination is not None:
                raise
            destination = error.paths
            options.output_arg = [*(options.output_arg or []), error.key]
            changes.append(
                dict(
                    flag="--output-arg=" + error.key,
                    reason="The program wrote the missing file argument as a download in each tested task",
                )
            )
        except ValueError as error:
            portable = portable_command(error, config) if not changes else None
            if portable:
                key, value = portable
                # Reconstruct the verified effective settings, including TOML
                # values. Discard only options for the old interpreter.
                config = {
                    k: v
                    for k, v in config.items()
                    if k not in ("package", "npm", "fast_start", "auto_deps")
                }
                config[key] = value
                for arg in ("config", "package", "npm", "fast_start", "auto_deps"):
                    setattr(options, arg, None)
                for field, setting in config.items():
                    setattr(options, field, setting)
                changes.append(
                    {
                        "flag": f"--{key} {value}",
                        "reason": "Use a browser build of this release. Check the supported options and results",
                    }
                )
                continue
            change = (
                None
                if native or "tool" in config
                else (javascript_suggestion if javascript else suggestion)(error, config)
            )
            if not change or index == max_changes:
                if changes:
                    flags = " ".join(item["flag"] for item in changes)
                    raise ValueError(f"Verification still failed after {flags}: {error}") from error
                raise
            key, reason = change
            if key in ("dependencies", "modules"):
                dependency = (
                    error.module_pin if javascript else additional_dependency(error, config)
                )
                key = "dependencies"
                flag = shlex.join(["--with", dependency])
                value = [*config.get(key, []), dependency]
            elif key == "deps_as_of":
                value = error.cutoff
                flag = "--deps-as-of " + value
            elif key == "python":
                value = previous_python(error)
                flag = "--python " + value
            elif key == "helper_tools":
                helper = requested_helper(error.diagnostics)
                flag = "--helper-tool " + helper
                value = [*config.get(key, []), helper]
            else:
                flag = "--" + key.replace("_", "-")
                value = True
            config = {**config, key: value}
            setattr(options, key, value)
            changes.append({"flag": flag, "reason": reason})
        else:
            if destination:
                result = spec["verification"]
                jobs = result.get("tasks", [result])
                if len(jobs) != len(destination):
                    raise ValueError(
                        "Verify a download from every task before changing a shared field"
                    )
                for path, job in zip(destination, jobs, strict=True):
                    if not any(f["path"] == path for f in job["files"]):
                        raise ValueError(
                            f"The program did not write {path}. Provide its input with --sample."
                        )
            spec["adaptation"] = {"attempts": index + 1, "changes": changes}
            for item in changes:
                spec["warnings"].append(f"Applied {item['flag']}. {item['reason']}.")
            return apps, protected, spec, page
