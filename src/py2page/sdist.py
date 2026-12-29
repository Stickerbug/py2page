"""Extract a small, already laid-out Python sdist as data, without running a backend.

Require PKG-INFO and a published package layout. Never extract to disk or
import a package, run setup.py, invoke a build backend or compile extensions.
"""

import ast
import gzip
import io
import re
import tarfile
import tomllib
import zipfile
from email.parser import BytesParser
from pathlib import PurePosixPath

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

from .syntax import parse as parse_source

MAX = 48 << 20
MEMBERS = 4096
NATIVE = {".so", ".dll", ".pyd", ".dylib", ".a", ".o", ".pyx", ".c", ".cc", ".cpp", ".rs", ".f90"}


class ArchiveLimit(ValueError):
    """A valid optional source may be too large for static inspection."""


def sources(data):
    """Reject links, duplicates, large expansions and non-canonical archive paths."""
    files = {}
    root = None
    seen = set()

    def member(name, folder):
        nonlocal root
        path = PurePosixPath(name)
        if len(seen) >= MEMBERS:
            raise ArchiveLimit("Too many source archive entries")
        if (
            not path.parts
            or name.rstrip("/") != str(path)
            or path.is_absolute()
            or "\\" in name
            or ":" in name
            or ".." in path.parts
            or any(ord(c) < 32 for c in name)
            or len(name) > 360
            or str(path) in seen
        ):
            raise ValueError("Unsafe source archive path")
        seen.add(str(path))
        if root is None:
            root = path.parts[0]
        if path.parts[0] != root or (not folder and len(path.parts) < 2):
            raise ValueError("Expected a single source archive root")
        return "/".join(path.parts[1:])

    if len(data) > 24 << 20:
        raise ValueError("Source archive exceeds 24 MiB")
    if data.startswith(b"PK"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            total = 0
            for item in archive.infolist():
                path = member(item.filename, item.is_dir())
                total += item.file_size
                if total > MAX or (item.external_attr >> 16) & 0o170000 not in (
                    0,
                    0o100000,
                    0o040000,
                ):
                    raise ValueError("Oversized or linked source archive entry")
                if not item.is_dir():
                    files[path] = archive.read(item)
    else:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
            raw = stream.read(MAX + 1)
        if len(raw) > MAX:
            raise ValueError("Source archive expands beyond 48 MiB")
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
            total = 0
            for item in archive:
                path = member(item.name, item.isdir())
                if item.isdir():
                    continue
                total += item.size
                if not item.isfile() or item.size < 0 or total > MAX or item.sparse:
                    raise ValueError("Expected plain files in a source archive")
                files[path] = archive.extractfile(item).read()
    return files


def script_paths(setup):
    if not setup:
        return []
    if len(setup) > 256000:
        raise ValueError("Cannot statically inspect this setup.py")
    try:
        tree = parse_source(setup)
    except (SyntaxError, RecursionError, ValueError) as exc:
        raise ValueError("Cannot statically inspect this setup.py") from exc
    paths = []
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword):
            # Installation hooks are irrelevant when running importable sources
            # directly. A custom build or extension can create required code.
            if node.arg == "cmdclass":
                if isinstance(node.value, ast.Dict) and all(
                    isinstance(key, ast.Constant) and key.value in {"install", "test"}
                    for key in node.value.keys
                ):
                    continue
                if (
                    isinstance(node.value, ast.Call)
                    and isinstance(node.value.func, ast.Name)
                    and node.value.func.id == "dict"
                    and not node.value.args
                    and all(k.arg in {"install", "test"} for k in node.value.keywords)
                ):
                    continue
            if node.arg in ("cmdclass", "ext_modules", "rust_extensions", "cffi_modules"):
                raise ValueError("Source distribution needs a build backend or extensions")
            if node.arg == "scripts" and isinstance(node.value, (ast.List, ast.Tuple)):
                paths.extend(
                    x.value
                    for x in node.value.elts
                    if isinstance(x, ast.Constant) and isinstance(x.value, str)
                )
    return paths


def requires(data):
    """Read legacy egg-info markers and extras without treating them as base requirements."""
    section = ""
    for line in data.decode("utf-8").splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
        elif line and not line.startswith("#"):
            extra, _, condition = section.partition(":")
            req = Requirement(line)
            markers = [
                str(req.marker) if req.marker else "",
                condition,
                f'extra == "{extra}"' if extra else "",
            ]
            req.marker = None
            test = " and ".join(f"({m})" for m in markers if m)
            yield str(Requirement(str(req) + ("; " + test if test else "")))


def source_layout(files, egg, partial):
    """Read a static package list from egg-info or a wheel configuration."""
    if egg:
        modules = files[egg + "/top_level.txt"].decode("utf-8").split()
        prefix = egg.rpartition("/")[0]
        if not modules and partial:
            return []  # Some platform-only distributions expose no Python modules.
        if not modules or not all(s.isidentifier() for s in modules):
            raise ValueError("Missing or invalid published module names")
        return [prefix + "/" + m if prefix else m for m in modules]
    if not partial or len(files.get("pyproject.toml", b"")) > 256000:
        return []
    config = tomllib.loads(files.get("pyproject.toml", b"").decode("utf-8"))
    for table in ("tool.scikit-build.wheel", "tool.hatch.build.targets.wheel"):
        node = config
        for part in table.split("."):
            node = node.get(part, {}) if isinstance(node, dict) else {}
        paths = node.get("packages") if isinstance(node, dict) else None
        if (
            isinstance(paths, list)
            and paths
            and all(
                isinstance(p, str) and all(s.isidentifier() for s in p.split("/")) for p in paths
            )
        ):
            return paths
    return []


def guarded_accelerator(data):
    """A packaged fallback that binds a capability flag on ImportError."""
    if len(data) > 256000 or b"ImportError" not in data:
        return False
    try:
        tree = parse_source(data)
    except (SyntaxError, ValueError, RecursionError):
        return False

    def flag(stmt, value):
        if (
            isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
            and isinstance(stmt.value, ast.Constant)
            and stmt.value.value is value
        ):
            return stmt.targets[0].id

    for node in tree.body:
        if not isinstance(node, ast.Try) or len(node.body) != 2 or len(node.handlers) != 1:
            continue
        imp, success = node.body
        handler = node.handlers[0]
        if (
            isinstance(imp, ast.ImportFrom)
            and imp.level == 1
            and imp.module
            and getattr(handler.type, "id", "") == "ImportError"
            and len(handler.body) == 1
            and (key := flag(success, True))
            and key == flag(handler.body[0], False)
        ):
            return True
    return False


def has_python_implementation(files, layout):
    """Look for a parallel implementation, not just wrappers of a missing binary."""
    for root in layout:
        if root + "/__init__.py" not in files:
            continue
        if guarded_accelerator(files[root + "/__init__.py"]):
            return True
        package = {n: v for n, v in files.items() if n.startswith(root + "/") and n.endswith(".py")}
        alternate = any(n.endswith("_py.py") and n[:-6] + ".py" in package for n in package)
        if alternate and any(b"ImportError" in source for source in package.values()):
            return True
    return False


def project_scripts(files, name):
    """A PEP 621 CLI with a single import tree and published package metadata."""
    data = files.get("pyproject.toml", b"")
    if not data or len(data) > 256000:
        return [], b""
    project = tomllib.loads(data.decode("utf-8")).get("project")
    if not isinstance(project, dict) or not isinstance(project.get("scripts"), dict):
        return [], b""
    if not isinstance(project.get("name"), str) or canonicalize_name(project["name"]) != name:
        return [], b""
    entries = []
    roots = set()
    for key, value in project["scripts"].items():
        if (
            not re.fullmatch(r"[\w][\w.+-]{0,99}", key)
            or not isinstance(value, str)
            or value.count(":") != 1
            or not all(n.isidentifier() for n in value.replace(":", ".").split("."))
        ):
            raise ValueError("Invalid source console entry")
        module = value.partition(":")[0].replace(".", "/")
        candidates = [
            prefix
            for prefix in ("", "src/")
            if prefix + module + ".py" in files or prefix + module + "/__init__.py" in files
        ]
        if len(candidates) != 1:
            return [], b""
        roots.add(candidates[0] + module.partition("/")[0])
        entries.append(f"{key} = {value}")
    if not entries or len(roots) != 1:
        return [], b""
    return sorted(roots), ("[console_scripts]\n" + "\n".join(entries) + "\n").encode()


def setup_layout(files, name):
    """Older releases may have PKG-INFO and a literal setup(packages=[...]) only."""
    data = files.get("setup.py", b"")
    if not data or len(data) > 256000:
        return []
    try:
        tree = parse_source(data)
    except (SyntaxError, ValueError, RecursionError):
        return []
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and getattr(node.func, "id", getattr(node.func, "attr", "")) == "setup"
    ]
    if len(calls) != 1 or calls[0].args:
        return []
    args = {kw.arg: kw.value for kw in calls[0].keywords}
    declared = getattr(args.get("name"), "value", None)
    packages = args.get("packages")
    if (
        None in args
        or args.keys() & {"py_modules", "install_requires", "entry_points"}
        or not isinstance(declared, str)
        or canonicalize_name(declared) != name
        or not isinstance(packages, (ast.List, ast.Tuple))
    ):
        return []
    roots = set()
    for child in packages.elts:
        if not isinstance(child, ast.Constant) or not isinstance(child.value, str):
            return []
        if not all(s.isidentifier() for s in child.value.split(".")):
            return []
        roots.add(child.value.split(".")[0])
    if directories := args.get("package_dir"):
        # Accept redundant identity mappings, never follow an arbitrary path.
        if not isinstance(directories, ast.Dict) or not all(
            isinstance(key, ast.Constant)
            and isinstance(value, ast.Constant)
            and key.value in roots
            and key.value == value.value
            for key, value in zip(directories.keys, directories.values, strict=True)
        ):
            return []
    if len(roots) == 1 and next(iter(roots)) + "/__init__.py" in files:
        return sorted(roots)
    return []


def optional_accelerator(files, layout, name):
    """A standalone module explicitly catching failure to import its private accelerator."""
    module = name.replace("-", "_")
    accelerator = "_" + module
    if set(layout) != {module, accelerator}:
        return False
    data = files.get(module + ".py", b"")
    if not data or len(data) > 512000:
        return False
    try:
        tree = parse_source(data)
    except (SyntaxError, ValueError, RecursionError):
        return False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try) or len(node.body) != 1:
            continue
        stmt = node.body[0]
        if not (
            isinstance(stmt, ast.Import)
            and len(stmt.names) == 1
            and stmt.names[0].name == accelerator
        ):
            continue
        if any(
            getattr(h.type, "id", "") == "ImportError"
            and len(h.body) == 1
            and isinstance(h.body[0], ast.Pass)
            for h in node.handlers
        ):
            return True
    return False


def repack(data, name, version, *, python_only=False, probe=False):
    try:
        files = sources(data)
    except ArchiveLimit:
        if probe and python_only:
            return None  # This optional implementation will be reported as omitted.
        raise
    info = files.get("PKG-INFO", b"")
    meta = BytesParser().parsebytes(info, headersonly=True)
    if (
        not meta.get("Name")
        or canonicalize_name(meta["Name"]) != name
        or Version(meta.get("Version", "")) != Version(version)
    ):
        raise ValueError("Source distribution metadata does not match the requested release")
    lists = [n for n in files if n.endswith(".egg-info/top_level.txt")]
    egg = lists[0].rsplit("/", 1)[0] if len(lists) == 1 else ""
    layout = source_layout(files, egg, python_only)
    entry_points = b""
    if not layout and not python_only:
        layout, entry_points = project_scripts(files, name)
        if not layout:
            layout = setup_layout(files, name)
    accelerator = probe and optional_accelerator(files, layout, name)
    if accelerator:
        layout = [name.replace("-", "_")]
    elif python_only:
        if not has_python_implementation(files, layout):
            return None
    elif not layout or any(PurePosixPath(n).suffix.lower() in NATIVE for n in files):
        if probe:
            return None
        raise ValueError("Expected a pure Python source distribution with a module list")
    dist = f"{name.replace('-', '_')}-{version}"
    site = {}
    for root in layout:
        module = root.rsplit("/", 1)[-1]
        if root + ".py" in files:
            site[module + ".py"] = files[root + ".py"]
        else:
            package = root + "/"
            if not any(n.startswith(package) and n.endswith(".py") for n in files):
                raise ValueError(f"No ready-to-import sources for {module}")
            for key, value in files.items():
                if not key.startswith(package) or key.endswith((".pyc", ".pyo")):
                    continue
                if python_only and not key.endswith((".py", ".json", ".txt", ".csv")):
                    continue
                target = module + "/" + key.removeprefix(package)
                if target in site:
                    raise ValueError("Conflicting Python source paths")
                site[target] = value
    for script in script_paths(None if python_only or accelerator else files.get("setup.py")):
        if script in files and b"python" in files[script][:100].split(b"\n", 1)[0].lower():
            site[f"{dist}.data/scripts/{PurePosixPath(script).name}"] = files[script]
    folder = f"{dist}.dist-info/"
    if entry := files.get(egg + "/entry_points.txt") or entry_points:
        site[folder + "entry_points.txt"] = entry
    if not meta.get("Requires-Dist"):
        headers = [
            f"Requires-Dist: {line}\n" for line in requires(files.get(egg + "/requires.txt", b""))
        ]
        info = "".join(headers).encode() + info
    site[folder + "METADATA"] = info
    for path, value in files.items():
        if re.fullmatch(r"(?:licen[cs]e|copying|notice|copyright)[\w.-]*", path, re.I):
            site[folder + "licenses/" + path] = value
    # Deterministic extraction ZIP. It is local to our loader, not a distributable wheel.
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for path, value in sorted(site.items()):
            archive.writestr(zipfile.ZipInfo(path), value, compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()
