"""Bounded import checks for modules moved out of the browser's standard library."""

import ast
import base64
import sys
from collections import deque
from contextlib import nullcontext
from importlib.util import resolve_name

from .syntax import parse as parse_source

# Pure modules present in the pinned 3.12.7 standard library and removed by PEP 594.
# Do not promise native backends such as audioop or crypt.
LAST_STDLIB = {
    **dict.fromkeys(
        "cgi cgitb chunk imghdr mailcap nntplib pipes sndhdr sunau telnetlib uu xdrlib".split(),
        "3.12",
    ),
    **dict.fromkeys("asynchat asyncore imp smtpd".split(), "3.11"),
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
    for stmt in body:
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
            if not stmt.module:
                yield from (base + "." + item.name for item in stmt.names)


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
    return dict(sorted(result.items()))
