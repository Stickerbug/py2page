"""Bounded retries for trusted Python and JS examples. Never execute guest diagnostics."""

import re
from copy import copy

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from .resolver import Conflict
from .verify import CommandError


class PossibleDestination(ValueError):
    """One unsupplied file might be an output. Require the real download to prove it."""

    def __init__(self, key, path):
        self.key, self.path = key, path
        super().__init__(f"Unfilled file argument {key}")


def detect_destination(args, spec, config):
    """Probe a single ambiguous operand, never a user-specified or shared input."""
    fields = spec["fields"]
    if args.input or spec.get("tasks") or not config.get("example", config.get("examples")):
        return
    if not (
        args.stdin_file
        or args.expect_file
        or any(f.get("sample") for f in fields)
        or (spec.get("samples") and any(f["kind"] == "stdin" for f in fields))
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
    raise PossibleDestination(key, path)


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


def javascript_suggestion(error, settings):
    from .npm import overrides

    pin = getattr(error, "module_pin", None)
    if not isinstance(error, CommandError) or not pin:
        return
    if overrides([pin]).keys() & overrides(settings.get("dependencies", [])).keys():
        return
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
    extra = getattr(error, "extra", None)
    if not extra or not settings.get("package"):
        return
    package = Requirement(settings["package"])
    name = canonicalize_name(package.name)
    if package.extras or name in names or package.url or package.marker:
        return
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


def suggestion(error, settings):
    """Only allow flags with known semantics. Respect explicit opt-outs in TOML and CLI."""
    if isinstance(error, Conflict):
        if error.indirect and "task_only" not in settings:
            return "task_only", "An indirect dependency has no browser build"
        return
    if not isinstance(error, CommandError):
        return
    message = str(error)
    if "python" not in settings and (version := previous_python(error)):
        return "python", f"The program uses a standard library API available in Python {version}"
    if dependency := additional_dependency(error, settings):
        return "dependencies", f"The command needs {dependency} at runtime"
    if "task_only" not in settings and re.search(
        r"No module named ['\"](?:grp|pwd|venv|_posixshmem)['\"]"
        r"|cannot import name ['\"]openpty['\"] from ['\"]os['\"]"
        r"|invalid mode: ['\"](?:rU|Ur|U)['\"]"
        r"|rich/live\.py[\s\S]*can't start new thread",
        message,
    ):
        return "task_only", "The command imports an unavailable OS API or uses a legacy mode"
    if settings.get("helpers") is not False:
        if (
            "jq" not in settings.get("helper_tools", ())
            and "Command not packaged for this browser: 'jq'" in message
        ):
            return "helper_tools", "The command requested a jq executable"
        if "helpers" not in settings and "emscripten does not support processes" in message:
            return "helpers", "The command called subprocess"
    if "serial_threads" not in settings and "can't start new thread" in message:
        return "serial_threads", "The command tried to start a thread"


def adapted(args, config, attempt):
    """Verify each candidate before permitting the caller to write any files."""
    from .javascript import is_javascript
    from .local import is_python_project
    from .project import is_source

    path = config.get("script")
    javascript = bool(config.get("npm")) or is_javascript(path)
    if (
        not (path or config.get("package") or config.get("installed") or config.get("npm"))
        or config.keys() & {"tool", "wasm", "download_url"}
        or ("help_file" in config and not javascript)
        or any(k.startswith("media_") for k in config)
        or (not javascript and is_source(path) and not is_python_project(path))
        or config.get("mode") == "lite"
        or not (config.get("example") or config.get("examples") or config.get("sample"))
    ):
        raise ValueError(
            "--adapt needs a Python or JavaScript example or sample for an offline or compact page"
        )
    options = copy(args)
    options.verify = True
    examples = config.get("example") or config.get("examples")
    if options.task is None and isinstance(examples, (list, tuple)) and len(examples) > 1:
        options.task = "all"
    changes = []
    destination = None
    for index in range(4):
        try:
            apps, protected, spec, page = attempt(options)
        except PossibleDestination as error:
            if index == 3 or destination is not None:
                raise
            destination = error.path
            options.output_arg = [*(options.output_arg or []), error.key]
            changes.append(
                dict(
                    flag="--output-arg=" + error.key,
                    reason="The program wrote the missing file argument as a download",
                )
            )
        except ValueError as error:
            change = (javascript_suggestion if javascript else suggestion)(error, config)
            if not change or index == 3:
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
                flag = "--with " + dependency
                value = [*config.get(key, []), dependency]
            elif key == "python":
                value = previous_python(error)
                flag = "--python " + value
            elif key == "helper_tools":
                flag = "--helper-tool jq"
                value = [*config.get(key, []), "jq"]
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
                if not all(any(f["path"] == destination for f in job["files"]) for job in jobs):
                    raise ValueError(
                        f"The program did not write {destination}. Provide its input with --sample."
                    )
            spec["adaptation"] = {"attempts": index + 1, "changes": changes}
            for item in changes:
                spec["warnings"].append(f"Applied {item['flag']}. {item['reason']}.")
            return apps, protected, spec, page
