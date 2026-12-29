"""Bounded import checks for modules moved out of the browser's standard library."""

import ast
import base64
import hashlib
import sys
from collections import deque
from contextlib import nullcontext
from importlib.util import resolve_name
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from .syntax import parse as parse_source

# Pure modules present in the pinned 3.12.7 standard library and removed by PEP 594.
# Do not promise native backends such as audioop or crypt.
LAST_STDLIB = {
    # The 3.14 Pyodide build no longer lists this CPython extension.
    "_hashlib": "3.13",
    "lib2to3": "3.12",
    **dict.fromkeys(
        "cgi cgitb chunk imghdr mailcap nntplib pipes sndhdr sunau telnetlib uu xdrlib".split(),
        "3.12",
    ),
    **dict.fromkeys("asynchat asyncore distutils imp smtpd".split(), "3.11"),
}


def legacy_imports(imports, wheels, target):
    """Return the newest target compatible with unconditional removed imports."""
    current = tuple(map(int, target.python.split(".")[:2]))
    old = {
        n
        for n in imports
        if n in LAST_STDLIB and current > tuple(map(int, LAST_STDLIB[n].split(".")))
    }
    for wheel in wheels.values():
        if not old:
            break
        with wheel.archive() as archive:
            # Modern setuptools supplies a vendored distutils when imported.
            # Keep the current Python if the command imports both. A command
            # using distutils alone still selects a compatible stdlib.
            if (
                "distutils" in old
                and "setuptools" in imports
                and "setuptools/_distutils/__init__.py" in archive.NameToInfo
                and "_distutils_hack/__init__.py" in archive.NameToInfo
            ):
                old.discard("distutils")
            old = {
                n
                for n in old
                if n + ".py" not in archive.NameToInfo
                and n + "/__init__.py" not in archive.NameToInfo
            }
    return min(
        (LAST_STDLIB[n] for n in old), key=lambda v: tuple(map(int, v.split("."))), default=None
    ), sorted(old)


def entry_paths(entry):
    target = entry["target"].partition(":")[0]
    if entry["kind"] == "script":
        return [entry["target"].removeprefix("/src/").removeprefix("/pkgs/")]
    stem = target.replace(".", "/")
    leaf = "/__main__.py" if entry["kind"] == "module" else "/__init__.py"
    return [stem + leaf, stem + ".py"]


def direct_imports(source, path):
    """Only unconditional module-level imports. Ignore try/except and version guards."""
    try:
        body = parse_source(source).body
    except (SyntaxError, ValueError, RecursionError):
        return
    # A common guard imports ZoneInfo from the standard library, with a
    # backport on old CPython. The browser always needs time zone data.
    for stmt in body:
        if isinstance(stmt, (ast.Try, ast.If)) and any(
            isinstance(child, ast.ImportFrom) and child.module == "zoneinfo" and child.level == 0
            for child in stmt.body
        ):
            yield "zoneinfo"
        if isinstance(stmt, ast.Import):
            yield from (item.name for item in stmt.names)
        elif isinstance(stmt, ast.ImportFrom):
            try:
                base = resolve_name(
                    "." * stmt.level + (stmt.module or ""),
                    path.rpartition("/")[0].replace("/", "."),
                )
            except ImportError:
                continue
            yield base
            # A symbol may be a packaged sibling. The caller only follows
            # concrete files, so a name like pathlib.Path costs no extra scan.
            yield from (base + "." + item.name for item in stmt.names if item.name != "*")


def module_imports(entries, sources, wheel=None):
    """Inspect just the launchers and their direct local graph, never host sys.path."""
    with wheel.archive() if wheel else nullcontext() as archive:
        names = archive.NameToInfo if archive else sources
        queue = deque()
        seen, found = set(), set()
        budget = 1 << 20

        def enqueue(path):
            if path in names and path not in seen and len(seen) < 48:
                seen.add(path)
                queue.append(path)
                folder = path.rpartition("/")[0]
                if path.endswith("/__init__.py"):
                    folder = folder.rpartition("/")[0]
                if folder:
                    enqueue(folder + "/__init__.py")

        for entry in entries:
            for path in entry_paths(entry):
                if path in names:
                    enqueue(path)
                    break
        while queue:
            path = queue.popleft()
            if archive:
                if archive.getinfo(path).file_size > budget:
                    continue
                data = archive.read(path)
            else:
                if len(sources[path]) > ((budget + 2) // 3) * 4:
                    continue
                data = base64.b64decode(sources[path])
                if len(data) > budget:
                    continue
            budget -= len(data)
            for module in direct_imports(data, path):
                root = module.partition(".")[0]
                if root + ".py" not in names and root + "/__init__.py" not in names:
                    found.add(root)
                stem = module.replace(".", "/")
                enqueue(stem + ".py")
                enqueue(stem + "/__init__.py")
        return found


def source_requirements(root, missing, declared):
    """Intersect imports with a public sdist's own list, never guess a PyPI name."""
    if not root:
        return []
    names = {canonicalize_name(name) for name in missing if not name.startswith("_")}
    result = []
    for item in root.requirements:
        req = Requirement(item)
        name = canonicalize_name(req.name)
        if name in names and name not in declared:
            result.append(str(req))
    # setuptools 81+ no longer supplies pkg_resources. Use a fixed provider
    # for this legacy import, with the same opt-out as other inferred deps.
    if "pkg_resources" in missing and "setuptools" not in declared:
        result.append("setuptools==80.9.0")
    return sorted(set(result)) if len(result) <= 8 else []


# Small omitted modules extracted by tools/stdlib_parts.py. No network
# resolution. Never mix Python minor versions or install a global import alias.
SUPPLEMENTS = {
    ("3.11.3", "lib2to3"): "893ad5312b73f6587708723ebbf634d496212d29090570777854d56d69dbd98c",
    ("3.12.7", "lib2to3"): "4b32366956c16f80bb71d1050154a55da85f6af4d12489e5778bb12235bc6a28",
    ("3.14.2", "dbm"): "48d72c5612ffdb7354b7b7a4f5e1f94ac0e6ebfb8710675dfc7058ba357c50c9",
}


def supplement(imports, python, sources, wheels):
    from .packages import Wheel

    needed = {module for version, module in SUPPLEMENTS if version == python and module in imports}
    if "shelve" in imports and (python, "dbm") in SUPPLEMENTS:
        needed.add("dbm")
    if not needed:
        return
    for path in sources:
        needed.discard(path.split("/")[0].split(".")[0])
    for wheel in wheels.values():
        with wheel.archive() as archive:
            needed -= {
                m
                for m in needed
                if m + ".py" in archive.NameToInfo or m + "/__init__.py" in archive.NameToInfo
            }
    for module in sorted(needed):
        name = f"cpython-{module}"
        if name in wheels:
            raise ValueError(f"Conflicting standard library supplement: {name}")
        filename = f"{name}-{python}.zip"
        data = (Path(__file__).parent / "vendor" / filename).read_bytes()
        digest = SUPPLEMENTS[python, module]
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"CPython supplement SHA-256 mismatch: {filename}")
        url = f"https://github.com/python/cpython/tree/v{python}/Lib/{module}"
        yield Wheel(name, python, filename, url, digest, False, data)


def split_packages(imports, index):
    """Some Pyodide releases ship sqlite3, ssl and lzma as separate, ABI-pinned packages."""
    return {
        name
        for name, metadata in index.items()
        if metadata.get("package_type") == "cpython_module"
        and imports.intersection(metadata.get("imports", []))
    }


def import_providers(imports, index, known, roots=()):
    """Only unambiguous top-level imports advertised by the pinned browser runtime.

    Never send an unknown module name to a package index. In particular, a
    local module or a sibling of a single-file script must win over the name
    of a public library, even when it has not been included yet.
    """
    missing = imports - known - sys.stdlib_module_names
    candidates = {}
    for name, item in index.items():
        if item.get("package_type") != "package" or not item.get("file_name", "").endswith(".whl"):
            continue
        for module in missing.intersection(item.get("imports", [])):
            if module.startswith("_") or not module.isidentifier():
                continue
            candidates.setdefault(module, set()).add(name)
    result = {}
    for module, names in candidates.items():
        if len(names) != 1 or any(
            (root / (module + ".py")).exists() or (root / module).exists() for root in roots
        ):
            continue
        result[module] = next(iter(names))
    # The standard zoneinfo module is built in, but the virtual OS has no
    # system time zone database. Use the one shipped with the runtime.
    if (
        "zoneinfo" in imports
        and "tzdata" in index
        and "tzdata" not in known
        and not any((root / "tzdata").exists() or (root / "tzdata.py").exists() for root in roots)
    ):
        result["zoneinfo"] = "tzdata"
    return dict(sorted(result.items()))
