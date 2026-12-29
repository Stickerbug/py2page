"""Follow thin Python entry points as data, never importing project code."""

import ast
import heapq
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


def dotted_call(expr):
    """Recover direct dotted references. Computed call targets stay opaque."""
    parts = []
    while isinstance(expr, ast.Attribute):
        parts.append(expr.attr)
        expr = expr.value
    if isinstance(expr, ast.Name):
        return ".".join([expr.id, *reversed(parts)])
    return ""


def forwarded(source, path, symbol):
    """Find imports a launcher calls, including lazy imports and local wrappers."""
    try:
        body = parse_source(source).body
    except (SyntaxError, ValueError, RecursionError):
        return
    package = path.rpartition("/")[0].replace("/", ".")
    definitions = {
        item.name: item
        for item in body
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }
    pending = [
        item
        for item in body
        if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    ]
    names = set()
    imports = []
    visited = set()
    if symbol:
        names.add(symbol)
    # Follow same-module helper calls, including a method on a named class.
    # Each definition is inspected at most once. Never scan unrelated launchers.
    while True:
        for statement in pending:
            for node in ast.walk(statement):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    imports.append(node)
                elif isinstance(node, ast.Call) and (target := dotted_call(node.func)):
                    names.add(target)
        reached = {n.partition(".")[0] for n in names} & definitions.keys() - visited
        if not reached or len(visited) >= 24:
            break
        reached = sorted(reached)[: 24 - len(visited)]
        visited.update(reached)
        pending = [definitions[key] for key in reached]

    paths = {}
    for target in sorted(names):
        paths.setdefault(target.partition(".")[0], []).append(target)
    links = {}
    for node in imports:
        base = ""
        if isinstance(node, ast.ImportFrom):
            try:
                base = resolve_name("." * node.level + (node.module or ""), package)
            except ImportError:
                continue
        for item in node.names:
            alias = item.asname or item.name
            for target in paths.get(alias.partition(".")[0], ()):
                if target == alias and base:
                    links[base, item.name] = None
                elif target.startswith(alias + "."):
                    module = (base + "." if base else "") + item.name
                    tail = target[len(alias) + 1 :]
                    links[module, tail.partition(".")[0]] = None
                    # 'from pkg.mod import Class; Class.parse_args()'
                    if base:
                        links[base, item.name] = None
                    if "." in tail:
                        sub, _, leaf = tail.rpartition(".")
                        links[module + "." + sub, leaf] = None

    yield from links


PARSER_NAME = re.compile(
    r"(?:^|[._])(?:cmdline|args?|parser|parse|arguments?|options?|flags?)(?:$|[._])",
    re.I,
)
LAUNCHER_NAME = re.compile(
    r"(?:^|[._])(?:cli|main|app(?:lication)?|bootstrap|launcher|config(?:uration)?)(?:$|[._])", re.I
)
PARSER_SOURCE = re.compile(
    rb"\b(?:add_argument|add_option|option|argument|docopt|call_parse|typer\.Option|typer\.Argument)\s*\("
    rb"|@call_parse\b|@[\w.]+\.command\("
)


def declarations(path, source, read, symbol="", *, parser_only=False, exclude=()):
    """Read a bounded graph of launchers. The entry executed never changes."""
    pieces = {path: source}
    queue = []
    seen = set()
    fallback = b""
    visited = {(path, symbol)}

    def enqueue(name, function, depth):
        if depth > 4 or len(pieces[name]) > 128000:
            return
        for module, func in forwarded(pieces[name], name, function):
            if (module, func) in seen or len(seen) >= 256:
                continue
            seen.add((module, func))
            ref = module.rsplit(".", 1)[-1] + "." + func
            priority = 0 if PARSER_NAME.search(ref) else 1 if LAUNCHER_NAME.search(ref) else 2
            heapq.heappush(queue, (priority, depth, len(seen), module, func))

    enqueue(path, symbol, 1)
    while queue and len(visited) < 12:
        priority, depth, _, module, func = heapq.heappop(queue)
        stem = module.replace(".", "/")
        for sibling in (stem + "/__init__.py", stem + ".py"):
            if sibling not in pieces:
                data = read(sibling)
                if data is None or len(data) > 512000:
                    continue
                pieces[sibling] = data
                # A CLI can import another program. Prefer its own parser or
                # launcher over a generic helper and never merge both catalogs.
                if parser_only and sibling not in exclude and PARSER_SOURCE.search(data):
                    if priority < 2:
                        return data
                    fallback = fallback or data
            if (sibling, func) not in visited:
                visited.add((sibling, func))
                enqueue(sibling, func, depth + 1)
            break
    return fallback if parser_only else b"\n".join(pieces.values())
