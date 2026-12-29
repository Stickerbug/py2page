"""Find an optional provider inside the selected releases, never via a guest command."""

import ast
import base64
import json
import re

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

from .resolver import browser_environment
from .syntax import parse as parse_source


def requirements(wheel):
    if wheel.builtin and wheel.filename.endswith(".zip"):
        return
    for text in wheel.metadata().get_all("Requires-Dist", []):
        req = Requirement(text)
        if not (req.url or req.extras):
            yield req


def previous_provider(message, root, wheels, python, settings):
    """Look for an imported submodule removed from an already selected dependency.

    Inspect at most one compatible pure wheel from each of two earlier minor
    lines. The full resolver still checks the new pin against every requirement.
    A diagnostic alone must never supply a name for a registry lookup.
    """
    from .packages import acquire, matching_releases, universal
    from .stdlib import direct_imports

    if (
        not settings.get("auto_deps", True)
        or not settings.get("package")
        or settings.get("wheels")
        or not python
    ):
        return
    names = set(
        re.findall(
            r"""ModuleNotFoundError: No module named ['"]([A-Za-z]\w{0,62}(?:\.[A-Za-z_]\w{0,62}){1,5})['"]""",
            message,
        )
    )
    if len(names) != 1:
        return
    module = names.pop()
    top = module.split(".")[0]
    name = canonicalize_name(top)
    active = wheels.get(name)
    if (
        not active
        or name == root.name
        or not active.filename.endswith("-none-any.whl")
        or any(
            canonicalize_name(Requirement(r).name) == name for r in settings.get("dependencies", ())
        )
    ):
        return
    current = Version(active.version)
    if current.epoch or current.minor == 0 or current.is_prerelease or current.local:
        return
    stems = [module.replace(".", "/") + ext for ext in (".py", "/__init__.py")]
    with active.archive() as z:
        if top + "/__init__.py" not in z.NameToInfo or any(s in z.NameToInfo for s in stems):
            return
    budget = 1 << 20
    with root.archive() as z:
        for info in z.infolist()[:512]:
            if not info.filename.endswith(".py") or info.file_size > budget:
                continue
            budget -= info.file_size
            data = z.read(info)
            if module.encode() in data and module in direct_imports(data, info.filename):
                break
        else:
            return
    floor = max(current.minor - 2, 0)
    req = Requirement(f"{active.name}>={current.major}.{floor},<{current.major}.{current.minor}")
    constraints = [
        r.specifier
        for r in requirements(root)
        if not r.marker and canonicalize_name(r.name) == name
    ]
    releases, versions = matching_releases(req)
    inspected = set()
    for version, label in versions:
        if (
            version.minor in inspected
            or version.local
            or version.is_prerelease
            or any(not spec.contains(version) for spec in constraints)
        ):
            continue
        file = universal({"urls": releases[label]}, python)
        if not file or not 0 < file.get("size", 0) <= 4 << 20:
            continue
        inspected.add(version.minor)
        older = acquire(
            name, (label, file["filename"], file["url"], file["digests"]["sha256"], False)
        )
        older.metadata()
        with older.archive() as z:
            if any(s in z.NameToInfo for s in stems):
                return f"{name}=={label}"


def missing_command(message):
    found = set()
    for a, b in re.findall(
        r"Command `([a-zA-Z0-9_][\w.-]{0,79})` not found\b"
        r"|The ([a-zA-Z0-9_][\w.-]{0,79}) command must be installed\b",
        message,
    ):
        found.add(canonicalize_name(a or b))
    if len(found) == 1:
        return found.pop()


def hinted_backend(message, samples):
    """Disambiguate an advertised backend list by a versioned data format.

    A marker such as {"format": "1.2"} can identify "format-validator".
    Never use an input key or a log message as the name of a new requirement.
    """
    offered = re.search(
        r"""\bNo [\w -]{0,48}backend available[.!]\s+Install one of (["'\w., -]{1,320})""",
        message,
        re.I,
    )
    if not offered or len(samples) != 1:
        return
    filename, payload = next(iter(samples.items()))
    if not filename.endswith(".json") or not isinstance(payload, str) or len(payload) > 1 << 20:
        return
    try:
        document = json.loads(base64.b64decode(payload, validate=True))
    except (RecursionError, ValueError):
        return
    if not isinstance(document, dict) or len(document) > 256:
        return
    formats = {
        canonicalize_name(k)
        for k, v in document.items()
        if re.fullmatch(r"[a-zA-Z]\w{1,47}", k)
        and isinstance(v, str)
        and re.fullmatch(r"\d{1,4}(?:\.\d{1,4}){1,3}", v)
    }
    candidates = {
        canonicalize_name(s) for s in re.findall(r"""["']([\w.-]{1,99})["']""", offered[1])
    }
    matches = {c for c in candidates if any(c.startswith(fmt + "-") for fmt in formats)}
    if len(matches) == 1:
        return matches.pop()


def traced_import(wheel, message, missing, *, symbol=None, module=None):
    """Match an unconditional failing import to the package that declared it.

    Ranged platform exclusions are only reconsidered when the final guest
    frame names the precise import site in that already verified archive.
    """
    frames = re.findall(r'File "/pkgs/([\w./-]{1,255}\.py)", line (\d{1,7})', message)
    if not frames:
        return False
    path, line = frames[-1]
    if any(segment in {"", ".", ".."} for segment in path.split("/")):
        return False
    with wheel.archive() as z:
        if path not in z.NameToInfo or z.getinfo(path).file_size > 512 << 10:
            return False
        try:
            body = parse_source(z.read(path)).body
        except (ValueError, SyntaxError, RecursionError):
            return False
    for node in body:
        if node.lineno != int(line):
            continue
        if symbol:
            if (
                isinstance(node, ast.ImportFrom)
                and not node.level
                and node.module == module
                and any(item.name == symbol for item in node.names)
            ):
                return True
            continue
        if isinstance(node, ast.Import):
            names = [item.name for item in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names = [node.module]
        else:
            continue
        if any(name and canonicalize_name(name.split(".")[0]) == missing for name in names):
            return True
    return False


def defines(wheel, module, symbol):
    """Look only at the packaged source, and decline dynamic re-exports."""
    base = module.replace(".", "/")
    with wheel.archive() as z:
        paths = [s for s in (base + ".py", base + "/__init__.py") if s in z.NameToInfo]
        if len(paths) != 1 or z.getinfo(paths[0]).file_size > 512 << 10:
            return None
        try:
            body = parse_source(z.read(paths[0])).body
        except (SyntaxError, ValueError, RecursionError):
            return None
    definitions = {
        n.name for n in body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }
    if "__getattr__" in definitions:
        return None
    return symbol in definitions


def release_cutoff(message, root, wheels, python, settings):
    """Try a coherent set of indirect dependencies for a removed API.

    A traceback is a hint, never authority for a lookup. Check the exact
    importing line, declared edge, and the provider's source both now and at
    the root package's upload date. Read at most one earlier pure wheel.
    """
    from .packages import acquire, matching_releases, universal, upload_day

    if (
        not settings.get("package")
        or not settings.get("auto_deps", True)
        or "deps_as_of" in settings
        or settings.get("wheels")
        or root.builtin
        or not python
    ):
        return
    matches = set(
        re.findall(
            r"""ImportError: cannot import name ['"]([A-Za-z_]\w{0,79})['"] from ['"]([A-Za-z]\w{0,62}(?:\.[A-Za-z_]\w{0,62}){0,5})['"] \(/pkgs/""",
            message,
        )
    )
    if len(matches) != 1:
        return
    symbol, module = matches.pop()
    name = canonicalize_name(module.partition(".")[0])
    active = wheels.get(name)
    if (
        not active
        or active.builtin
        or active.name == root.name
        or not active.filename.endswith("-none-any.whl")
        or any(
            canonicalize_name(Requirement(x).name) == name for x in settings.get("dependencies", ())
        )
        or defines(active, module, symbol) is not False
    ):
        return
    for importer in wheels.values():
        edges = [
            r for r in requirements(importer) if not r.marker and canonicalize_name(r.name) == name
        ]
        if edges and traced_import(importer, message, name, module=module, symbol=symbol):
            break
    else:
        return
    releases, _ = matching_releases(Requirement(f"{root.name}=={root.version}"))
    digest = root.source_digest or root.sha256
    day = next(
        (
            upload_day(f)
            for f in releases.get(root.version, [])
            if not f.get("yanked") and f.get("digests", {}).get("sha256") == digest
        ),
        None,
    )
    if not day:
        return
    req = Requirement(active.name)
    for edge in edges:
        req.specifier &= edge.specifier
    releases, choices = matching_releases(req, as_of=day)
    current = Version(active.version)
    for version, label in choices:
        if version >= current or version.major != current.major:
            return
        file = universal({"urls": releases[label]}, python)
        if not file:
            continue
        if not 0 < file.get("size", 0) <= 4 << 20:
            return
        old = acquire(
            active.name, (label, file["filename"], file["url"], file["digests"]["sha256"], False)
        )
        old.metadata()
        if defines(old, module, symbol):
            return day
        return


def declared_provider(message, root, wheels, python, extra, *, samples=None):
    """Use only named metadata from a previously verified archive.

    A CLI may select just one tool of a whole optional toolchain. Another
    common case is a portable task importing a Python adapter that its parent
    skipped under sys_platform != 'emscripten'. Check those exact declarations.
    A misspelt or arbitrary name in output is never a registry lookup.
    """
    command = missing_command(message) or hinted_backend(message, samples or {})
    module = re.search(r"""No module named ['"]([a-zA-Z]\w{0,99})['"]""", message)
    # Some commands catch ImportError and explicitly identify the same
    # optional module in their diagnostic. Only install a declared dependency,
    # never the whole test suite or a name taken from guest text.
    if not command and module:
        missing_name = canonicalize_name(module[1])
        suggestions = re.findall(
            r"""(?i)\bplease install\s+[\x60'"]([a-z][\w.-]{0,99})[\x60'"]""", message
        )
        if {canonicalize_name(s) for s in suggestions} == {missing_name}:
            command = missing_name
    requested = set(extra.split(",")) if extra else set()
    if not (command or module or requested):
        return
    env = browser_environment(python)
    providers = {}
    for req in requirements(root):
        name = canonicalize_name(req.name)
        if name in wheels or not req.marker:
            continue
        marker = str(req.marker)
        if name == command and re.fullmatch(r'extra == "[\w.-]+"', marker):
            # Extract just this one requirement, never a suite of dev tools.
            providers.setdefault(name, set()).add(str(req.specifier))
        elif name in requested and 'sys_platform != "emscripten"' in marker:
            if "extra" not in marker and req.marker.evaluate({**env, "sys_platform": "linux"}):
                providers.setdefault(name, set()).add(str(req.specifier))
    if module and not providers:
        # Some libraries conditionally drop their transport dependency but
        # the launcher imports that same module directly. Preserve the original
        # constraint and require separate source evidence for a range.
        missing = canonicalize_name(module[1])
        if missing in wheels:
            return
        for wheel in wheels.values():
            for req in requirements(wheel):
                if (
                    canonicalize_name(req.name) == missing
                    and str(req.marker) == 'sys_platform != "emscripten"'
                    and (
                        re.fullmatch(r"==[0-9][a-zA-Z0-9.+-]{0,63}", str(req.specifier))
                        or (
                            any(s.operator in (">=", "~=") for s in req.specifier)
                            and traced_import(wheel, message, missing)
                        )
                    )
                ):
                    providers.setdefault(canonicalize_name(req.name), set()).add(str(req.specifier))
    for name, versions in sorted(providers.items()):
        if len(versions) == 1:
            return name + next(iter(versions))
