"""Follow thin Python entry points as data, never importing project code."""

import ast
import re
from importlib.util import resolve_name
from pathlib import PurePath

from .syntax import parse as parse_source


def conversion_pair(command):
    """Read format2format and format-to-format executable names, if unambiguous."""
    pair = re.fullmatch(
        r"([a-zA-Z][a-zA-Z0-9]{0,14}?)(?:2|-to-)([a-zA-Z][a-zA-Z0-9]{0,14})(?:\.py)?", command
    )
    return (pair[1].lower(), pair[2].lower()) if pair else None


def conversion_title(commands, formats):
    keys = list(dict.fromkeys(commands))
    if len(keys) == 2:
        pair = conversion_pair(keys[0])
        if (
            pair
            and set(pair) <= formats
            and pair[0] != pair[1]
            and pair[::-1] == conversion_pair(keys[1])
        ):
            return " ↔ ".join(name.upper() for name in pair)


def converter(commands, samples):
    """Pick a unique format2format entry only when a single sample identifies it."""
    if len(samples) != 1:
        return
    suffix = PurePath(next(iter(samples))).suffix.lower().lstrip(".")
    if not suffix:
        return
    aliases = {
        "yml": "yaml",
        "jpeg": "jpg",
        "tex": "latex",
        "markdown": "md",
        "htm": "html",
        "geojson": "geo",
    }
    matches = []
    for command in commands:
        if pair := conversion_pair(command):
            source = pair[0]
            if aliases.get(source, source) == aliases.get(suffix, suffix):
                matches.append(command)
    if len(matches) == 1:
        return matches[0]


def sample_command(commands, samples, package):
    """Prefer a single converter or the only read-oriented member of a CLI family."""
    if len(samples) != 1:
        return
    if match := converter(commands, samples):
        return match
    filename = PurePath(next(iter(samples)))
    if not filename.suffix or len(filename.parts) != 1:
        return
    suffix = filename.suffix[1:].lower()
    base = package.lower().removesuffix("-cli").removesuffix("-utils")
    matches = []
    for cmd in commands:
        key = cmd.lower().removesuffix(".py")
        operation = re.fullmatch(r"([a-z][a-z0-9]{1,47})[-_]?(?:inspect|describe|parse)", key)
        if operation:
            prefix = operation[1]
            family = sum(other.lower().startswith(prefix) for other in commands)
            if prefix == suffix or (base.startswith(prefix) and (base == prefix or family >= 2)):
                matches.append(cmd)
        elif key.endswith(("-format", "_format")):
            prefix = key[:-7]
            if (
                len(prefix) >= 3
                and base.startswith(prefix)
                and filename.stem.lower().startswith(prefix)
            ):
                matches.append(cmd)
    if len(matches) == 1:
        return matches[0]


def selected_source(source, target, commands):
    """Exclude unrelated launchers sharing a module from *analysis* only.

    The bytes executed in the browser stay untouched. Retain referenced
    functions, including mutually recursive ones and decorated callbacks.
    """
    module, _, func = target.partition(":")
    if not func.isidentifier():
        return source
    siblings = {
        value.partition("[")[0].strip().partition(":")[2]
        for value in commands.values()
        if isinstance(value, str) and value.startswith(module + ":")
    } - {func}
    if not siblings:
        return source
    try:
        tree = parse_source(source)
    except (SyntaxError, ValueError, RecursionError):
        return source
    funcs = [f for f in tree.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))]
    if not any(f.name == func for f in funcs):
        return source
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    lines = source.splitlines(keepends=True)
    for f in funcs:
        if f.name not in siblings or f.name in names or f.decorator_list:
            continue
        for i in range(f.lineno - 1, f.end_lineno):
            lines[i] = b"\n"
    return b"".join(lines)


def forwarded(source, path, symbol):
    """Resolve direct imports used by a launcher, including aliases and relative imports."""
    try:
        body = parse_source(source).body
    except (SyntaxError, ValueError, RecursionError):
        return
    package = path.rpartition("/")[0].replace("/", ".")
    # Restrict probes to imported symbols called by the launcher. Never scan an
    # entire distribution just because it contains files named cli.py.
    names = {symbol} if symbol else set()
    for statement in body:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if statement.name != symbol:
                continue
        for node in ast.walk(statement):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Name):
                    names.add(func.id)
                if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
                    names.add(func.value.id + "." + func.attr)
    for node in body:
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        base = ""
        if isinstance(node, ast.ImportFrom):
            try:
                base = resolve_name("." * node.level + (node.module or ""), package)
            except ImportError:
                continue
        for item in node.names:
            alias = item.asname or item.name
            if alias in names and base:
                yield base, item.name
            for call in sorted(n for n in names if n.startswith(alias + ".")):
                yield (base + "." if base else "") + item.name, call.split(".")[-1]


def declarations(path, source, read, symbol=""):
    """Follow up to three small wrapper modules. The entry executed never changes."""
    pieces = {path: source}
    queue = [(path, symbol, 0)]
    while queue and len(pieces) < 6:
        name, symbol, level = queue.pop(0)
        if level >= 3 or len(pieces[name]) > 128000:
            continue
        for module, func in forwarded(pieces[name], name, symbol):
            stem = module.replace(".", "/")
            if len(pieces) >= 6:
                break
            for sibling in (stem + "/__init__.py", stem + ".py"):
                if sibling in pieces:
                    break
                data = read(sibling)
                if data is not None and len(data) <= 512000:
                    pieces[sibling] = data
                    queue.append((sibling, func, level + 1))
                    break
    return b"\n".join(pieces.values())
