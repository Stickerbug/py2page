"""Translate static argument declarations and/or an example argv into form fields."""

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

NUMBER = re.compile(r"([-+]?(?:\d+(?:\.\d*)?|\.\d+))(ms|s|px|%)?")
FILE = re.compile(r"[^/\\:]+\.[a-zA-Z][a-zA-Z0-9]{0,9}$")
OUTPUT = {
    "o",
    "out",
    "outfile",
    "output",
    "out_file",
    "output_file",
    "output_path",
    "dest",
    "destination",
}
INPUT = {
    "file",
    "files",
    "filename",
    "filenames",
    "input",
    "infile",
    "input_file",
    "input_path",
    "path",
    "src",
    "source_file",
}
LIMITATIONS = {
    "subprocess": "External executables cannot run in the browser.",
    "multiprocessing": "Process workers are unavailable. Use a single worker.",
    "socket": "Raw sockets are unavailable in a browser.",
    "requests": "HTTP access is blocked in the offline page.",
    "urllib.request": "HTTP access is blocked in the offline page.",
    "tkinter": "Desktop GUI APIs are unavailable.",
    "ctypes": "Native shared libraries need compatible WebAssembly builds.",
    "os.system": "Shell commands are unavailable in the browser.",
    "os.fork": "Fork is unavailable in the browser.",
}


@dataclass
class Analysis:
    args: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    imports: set[str] = field(default_factory=set)
    stdin: bool = False
    description: str = ""


def literal(node, names):
    if isinstance(node, ast.Name):
        return names.get(node.id)
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, int, float, bool)):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        value = literal(node.operand, names)
        return -value if isinstance(value, (int, float)) else None
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return [literal(item, names) for item in node.elts]
    if isinstance(node, ast.Dict):
        return [literal(key, names) for key in node.keys]
    # Common argparse idioms include choices=types.keys() and list(types.keys()).
    if isinstance(node, ast.Call) and not node.keywords:
        if (
            isinstance(node.func, ast.Name)
            and node.func.id in ("list", "tuple")
            and len(node.args) == 1
        ):
            return literal(node.args[0], names)
        if isinstance(node.func, ast.Attribute) and node.func.attr == "keys" and not node.args:
            return literal(node.func.value, names)
    return None


def remember(node, names):
    if isinstance(node, ast.AnnAssign):
        target = node.target
    elif isinstance(node, ast.Assign) and len(node.targets) == 1:
        target = node.targets[0]
    else:
        return
    if isinstance(target, ast.Name):
        names[target.id] = literal(node.value, names)


def imported_choices(tree, wheel, module):
    """Read one level of sibling constants, limited to names used by choices=."""
    wanted = {
        kw.value.id
        for kw in ast.walk(tree)
        if isinstance(kw, ast.keyword) and kw.arg == "choices" and isinstance(kw.value, ast.Name)
    }
    found = {}
    if not wanted:
        return found
    with wheel.archive() as archive:
        members = set(archive.namelist())
        for node in tree.body:
            if not isinstance(node, ast.ImportFrom) or not node.module:
                continue
            aliases = {
                a.asname or a.name: a.name for a in node.names if (a.asname or a.name) in wanted
            }
            if not aliases:
                continue
            base = module.split(".")[: -node.level] if node.level else []
            path = "/".join([*base, *node.module.split(".")])
            for filename in (path + ".py", path + "/__init__.py"):
                if filename not in members or archive.getinfo(filename).file_size > 256000:
                    continue
                try:
                    body = ast.parse(archive.read(filename)).body
                except (SyntaxError, RecursionError, ValueError):
                    continue
                names = {}
                for item in body:
                    remember(item, names)
                found.update({a: names.get(b) for a, b in aliases.items()})
                break
    return found


def analyze(source: bytes, *, local: bool, wheel=None, module="") -> Analysis:
    info = Analysis()
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError) as exc:
        if local:
            raise ValueError(f"Cannot parse script: {exc}") from exc
        info.warnings.append("Cannot read this package's syntax. Relying on the example.")
        return info
    constants = imported_choices(tree, wheel, module) if wheel else {}
    nodes = sorted(ast.walk(tree), key=lambda n: getattr(n, "lineno", 0))
    for node in nodes:
        remember(node, constants)
        if isinstance(node, ast.Import):
            info.imports.update(n.name for n in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            info.imports.add(node.module)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            attr = node.value.id + "." + node.attr
            if attr == "sys.stdin":
                info.stdin = True
            if attr in LIMITATIONS:
                info.imports.add(attr)
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        if name == "input" and isinstance(node.func, ast.Name):
            info.stdin = True
        kw = {k.arg: literal(k.value, constants) for k in node.keywords}
        if name == "ArgumentParser" and isinstance(kw.get("description"), str):
            info.description = kw["description"]
        if name != "add_argument" or not node.args:
            continue
        args = [literal(arg, constants) for arg in node.args]
        if not all(isinstance(arg, str) and arg for arg in args):
            continue
        if kw.get("action") in ("version", "help"):
            continue
        typ = next((ast.unparse(k.value) for k in node.keywords if k.arg == "type"), "")
        flag = max(args, key=len) if args[0].startswith("-") else ""
        key = kw.get("dest") or (flag or args[0]).lstrip("-").replace("-", "_")
        choices = kw.get("choices")
        if (
            not isinstance(choices, list)
            or len(choices) > 200
            or not all(isinstance(x, (str, int, float)) for x in choices)
        ):
            choices = None
        info.args.append(
            dict(
                key=key,
                flag=flag,
                aliases=args if flag else [],
                choices=choices,
                required=bool(kw.get("required")) if flag else kw.get("nargs") not in ("?", "*"),
                type=typ,
                default=kw.get("default"),
                nargs=kw.get("nargs"),
                boolean=kw.get("action") in ("store_true", "store_false", "count", "store_const"),
                help=kw.get("help") if isinstance(kw.get("help"), str) else "",
            )
        )
    for module, message in LIMITATIONS.items():
        if any(n == module or n.startswith(module + ".") for n in info.imports):
            if message not in info.warnings:
                info.warnings.append(message)
    return info


def safe_path(value):
    if (
        not value
        or len(value) > 250
        or ":" in value
        or "\\" in value
        or "\0" in value
        or any(p in {"", ".", ".."} for p in value.split("/"))
    ):
        raise ValueError(f"Use a relative file path inside the app, got {value!r}")
    return value


def title(key):
    label = key.lstrip("-").replace("_", " ").replace("-", " ")
    return label[:1].upper() + label[1:]


def parts_from_example(argv, declarations, samples):
    """Bind only the arguments present. Preserve order, subcommands and literal tokens."""
    flags = {f: a for a in declarations for f in a["aliases"]}
    positions = [a for a in declarations if not a["flag"]]
    i = pos = 0
    options = True
    while i < len(argv):
        token = argv[i]
        i += 1
        if token == "--" and options:
            options = False
            yield dict(key="--", kind="literal", value=token)
            continue
        is_flag = options and token.startswith("-") and token != "-" and not NUMBER.fullmatch(token)
        if is_flag:
            flag, equals, value = token.partition("=")
            dec = flags.get(flag, {})
            next_flag = (
                i < len(argv)
                and argv[i].startswith("-")
                and not NUMBER.fullmatch(argv[i])
                and argv[i] != "-"
            )
            if dec.get("boolean") or (
                not equals and not dec and (i == len(argv) or next_flag or argv[i] in samples)
            ):
                yield dict(key=flag, flag=flag, kind="bool", value=True, dec=dec)
                continue
            if not equals:
                if i == len(argv):
                    raise ValueError(f"Expected a value for {flag}")
                value = argv[i]
                i += 1
            yield dict(key=flag, flag=flag, value=value, join=bool(equals), dec=dec)
        else:
            dec = positions[pos] if pos < len(positions) else {}
            pos += 1
            key = dec.get("key", f"arg{pos}")
            kind = (
                "literal"
                if token == "-"
                or (
                    not dec
                    and pos == 1
                    and i < len(argv)
                    and not FILE.fullmatch(token)
                    and token not in samples
                    and re.fullmatch(r"[a-z][\w-]+", token)
                )
                else None
            )
            yield dict(key=key, kind=kind, value=token, dec=dec)


def infer_kind(key, value, dec, samples):
    name = key.lstrip("-").replace("-", "_")
    dest = dec.get("key", name)
    if value in samples:
        return "file"
    if name in OUTPUT or dest in OUTPUT:
        return "output"
    if dec.get("choices"):
        return "select"
    if dec.get("type") in ("float", "int"):
        return "number"
    if NUMBER.fullmatch(value):
        return "number"
    if re.fullmatch("#[a-fA-F0-9]{6}", value):
        return "color"
    if (
        name in INPUT
        or dest in INPUT
        or dec.get("type", "").endswith("Path")
        or "FileType(" in dec.get("type", "")
    ):
        return "file"
    if not dec.get("flag") and not key.startswith("-") and FILE.fullmatch(value):
        return "file"
    return "text"


def make_fields(info: Analysis, args, samples, overrides, *, local, stdin=False):
    if args:
        parts = list(parts_from_example(args, info.args, samples))
    else:
        parts = []
        for d in info.args:
            if not local and d["flag"] and not d["required"]:
                continue
            default = d["default"]
            if isinstance(default, list):
                default = None
            if d["nargs"] not in (None, 0, 1, "?"):
                info.warnings.append(
                    f"{d['key']} accepts multiple values. Supply an example to bind each value."
                )
            parts.append(
                dict(
                    key=d["flag"] or d["key"],
                    flag=d["flag"],
                    dec=d,
                    kind="bool" if d["boolean"] else None,
                    value=False if d["boolean"] else "" if default is None else str(default),
                )
            )
    used, seen, controls = set(), set(), 0
    for p in parts:
        key, value, d = p["key"], p["value"], p.pop("dec", {})
        if key in seen:
            raise ValueError(f"Repeated argument {key!r}. Use a single value per option.")
        seen.add(key)
        custom = overrides.get(key, {})
        if not isinstance(custom, dict):
            raise ValueError(f"Expected a [fields.{key}] table")
        unknown = custom.keys() - {
            "label",
            "kind",
            "help",
            "min",
            "max",
            "step",
            "choices",
            "value",
            "advanced",
            "unit",
            "required",
            "accept",
            "optionLabels",
        }
        if unknown:
            raise ValueError(f"Unsupported field settings for {key}: {sorted(unknown)}")
        value = custom.get("value", value)
        kind = custom.get("kind") or ("select" if "choices" in custom else p.get("kind"))
        kind = kind or infer_kind(key, str(value), d, samples)
        if kind not in (
            "file",
            "text",
            "textarea",
            "number",
            "select",
            "bool",
            "color",
            "literal",
            "output",
        ):
            raise ValueError(f"Unsupported field kind {kind!r}")
        if kind != "bool":
            value = str(value)
        p.update(kind=kind, value=value)
        if kind == "output":
            if not value and not d.get("required"):
                p["kind"] = "omit"
            else:
                p["value"] = safe_path(value or "output.txt")
        if kind in ("literal", "output"):
            continue
        p.update(
            label=title(d.get("key") or key),
            required=bool(args) or d.get("required", False),
            advanced=controls >= 4 and not d.get("required") and kind != "file",
        )
        if d.get("help") and local:
            p["help"] = d["help"].replace("%(default)s", str(d.get("default")))
        if kind == "file":
            if not value and len(samples) == 1 and not used:
                value = next(iter(samples))
            if value:
                p["path"] = safe_path(value.removeprefix("./"))
                filename = Path(value).name
                if filename in samples:
                    p["sample"] = filename
                    used.add(filename)
                if FILE.fullmatch(filename):
                    p["accept"] = Path(filename).suffix
            p["customLabel"] = "label" in custom
            p["label"] = "Input file" if key.startswith("arg") else p["label"]
        if kind == "number":
            number = NUMBER.fullmatch(str(value))
            if number:
                p["value"], p["unit"] = number.group(1), number.group(2) or ""
            p["step"] = 1 if d.get("type") == "int" else "any"
        if kind == "select":
            values = custom.get("choices", d.get("choices"))
            if not values or not isinstance(values, list):
                raise ValueError(f"Supply choices for {key}")
            p["choices"] = list(map(str, values))
            if value and value not in p["choices"]:
                raise ValueError(f"{value!r} is not a choice for {key}")
        p.update({k: v for k, v in custom.items() if k not in ("choices", "value")})
        controls += 1
    if overrides.keys() - seen:
        raise ValueError(
            f"No such field in command: {sorted(overrides.keys() - seen)}. Available: {sorted(seen)}"
        )
    if samples.keys() - used:
        raise ValueError(f"Use the sample filename in the command: {sorted(samples.keys() - used)}")
    if stdin or (local and info.stdin) or "-" in args:
        parts.insert(0, dict(key="stdin", kind="stdin", label="Input text", value=""))
    if not args and not parts and not local:
        info.warnings.append("No fields detected. Add --example with a working command.")
    return [p for p in parts if p["kind"] != "omit"]
