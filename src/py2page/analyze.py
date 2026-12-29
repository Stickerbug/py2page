"""Translate static argument declarations and/or an example argv into form fields."""

import ast
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .declarations import (
    absl_params,
    declaration,
    decorated_params,
    fastcore_params,
    file_role,
    parser_scopes,
    positional_access,
)
from .getopt_args import getopt_params
from .syntax import parse as parse_source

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
    "output_dir",
    "output_directory",
    "outdir",
    "out_dir",
    "output_filename",
    "destdir",
    "dest",
    "destination",
}
INPUT = {
    "fname",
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
    "subprocess": "Subprocess calls can only use helpers embedded in the page.",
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
    commands: dict[str, str] = field(default_factory=dict)
    default_command: str = ""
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
            and node.func.id in ("list", "tuple", "sorted")
            and len(node.args) == 1
        ):
            sequence = literal(node.args[0], names)
            if node.func.id == "sorted" and isinstance(sequence, list):
                return sorted(sequence) if all(isinstance(x, str) for x in sequence) else None
            return sequence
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
                    body = parse_source(archive.read(filename)).body
                except (SyntaxError, RecursionError, ValueError):
                    continue
                names = {}
                for item in body:
                    remember(item, names)
                found.update({a: names.get(b) for a, b in aliases.items()})
                break
    return found


def option_help(value, read):
    """Retain the literal portions of help strings without running formatter calls."""
    text = read(value)
    if isinstance(text, str):
        return text
    if isinstance(value, ast.JoinedStr):
        return "".join(x.value if isinstance(x, ast.Constant) else "…" for x in value.values)
    if isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add):
        return option_help(value.left, read) + option_help(value.right, read)
    if (
        isinstance(value, ast.Call)
        and isinstance(value.func, ast.Attribute)
        and value.func.attr == "format"
    ):
        return option_help(value.func.value, read)
    return ""


def analyze(
    source: bytes,
    *,
    local: bool,
    wheel=None,
    module="",
    symbol="",
    catalog=False,
    modern_fastcore=True,
) -> Analysis:
    info = Analysis()
    try:
        tree = parse_source(source)
    except (SyntaxError, ValueError, RecursionError) as exc:
        if local:
            raise ValueError(f"Cannot parse script: {exc}") from exc
        info.warnings.append("Cannot read this package's syntax. Relying on the example.")
        return info
    constants = imported_choices(tree, wheel, module) if wheel else {}
    nodes = sorted(ast.walk(tree), key=lambda n: getattr(n, "lineno", 0))

    def read(value):
        return literal(value, constants)

    scopes = parser_scopes(nodes, read, info.commands)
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
        if name == "group":
            default = next((read(k.value) for k in node.keywords if k.arg == "default"), None)
            if isinstance(default, str):
                info.default_command = default
        if name == "ArgumentParser":
            description = next(
                (read(k.value) for k in node.keywords if k.arg == "description"), None
            )
            if isinstance(description, str):
                info.description = description
        if name not in ("add_argument", "add_option") or not node.args:
            continue
        kw = {k.arg: read(k.value) for k in node.keywords}
        if catalog:
            help_node = next((k.value for k in node.keywords if k.arg == "help"), None)
            if getattr(help_node, "attr", getattr(help_node, "id", "")) in (
                "SUPPRESS_HELP",
                "SUPPRESS",
            ):
                continue
            kw["help"] = option_help(help_node, read)
            if kw.get("action") in ("version", "help"):
                kw["action"] = "store_true"
        kw["file_role"] = file_role(node, read)
        args = [read(arg) for arg in node.args]
        typ = next((ast.unparse(k.value) for k in node.keywords if k.arg == "type"), "")
        dual_flag = any(
            k.arg == "action"
            and getattr(k.value, "attr", getattr(k.value, "id", "")) == "BooleanOptionalAction"
            for k in node.keywords
        )
        if dual_flag:
            kw["action"] = "store_true"
            args += ["--no-" + a[2:] for a in args if isinstance(a, str) and a.startswith("--")]
        if name == "add_option" and kw.get("action") == "callback" and not kw.get("type"):
            if not kw.get("metavar"):
                kw["action"] = "store_true"
        if node in scopes and scopes[node] is None:
            continue
        arg = declaration(args, kw, kw.get("type") or typ, **scopes.get(node, {}))
        if arg:
            if catalog:
                arg["metavar"] = kw.get("metavar")
                arg["action"] = kw.get("action")
            info.args.append(arg)
    if info.imports & {"absl", "absl.flags"}:
        info.args.extend(a for a in absl_params(nodes, read) if a)
    if modern_fastcore and info.imports & {"fastcore.script", "fastcore.all"}:
        info.args.extend(a for a in fastcore_params(tree, source, read, symbol) if a)
    if "docopt" in info.imports and not info.args:
        from .usage import docopt_params

        info.args.extend(docopt_params(nodes, read))
    if "getopt" in info.imports:
        info.args.extend(a for a in getopt_params(nodes, read) if a)
    info.args.extend(a for a in decorated_params(nodes, read, info.commands) if a)
    if not catalog and not info.commands and not any(not a["flag"] for a in info.args):
        info.args.extend(positional_access(nodes, read, direct=local and not info.args))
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
    label = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", label)
    return label[:1].upper() + label[1:]


def is_option(token, flags):
    # A numeric switch like getopt's -1 only wins when explicitly declared.
    return token in flags or (
        token.startswith("-") and token != "-" and not NUMBER.fullmatch(token)
    )


def looks_like_file_option(flag):
    key = flag.lstrip("-").replace("-", "_").lower()
    return (
        key in INPUT
        or key
        in {"config", "template", "schema", "data", "style", "mask", "reference", "text", "image"}
        or key.endswith(("file", "_path", "_dir"))
    )


def belongs_to(declaration, command):
    return declaration.get("command") == command or command in declaration.get("alternatives", ())


def parts_from_example(argv, declarations, samples, commands=()):
    """Bind only the arguments present. Preserve order, subcommands and literal tokens."""
    root = [a for a in declarations if not a.get("command")]
    flags = {f: a for a in root for f in a["aliases"]}
    positions = [a for a in root if not a["flag"]]
    command = None
    i = pos = 0
    options = True
    while i < len(argv):
        token = argv[i]
        i += 1
        if token == "--" and options:
            options = False
            yield dict(key="--", kind="literal", value=token)
            continue
        is_flag = options and is_option(token, flags)
        if (
            options
            and not command
            and token in commands
            and (pos >= len(positions) or (not pos and any(v in samples for v in argv[i:])))
        ):
            command = token
            scoped = [a for a in declarations if belongs_to(a, command)]
            flags.update({f: a for a in scoped for f in a["aliases"]})
            # Ignore unused positionals registered on other parsers, e.g.
            # shared argument helpers not called by the selected subcommand.
            positions = positions[:pos] + [a for a in scoped if not a["flag"]]
            yield dict(key="$command", kind="literal", value=token, command=token)
            continue
        if is_flag:
            flag, equals, value = token.partition("=")
            attached = False
            if flag not in flags and len(flag) > 2 and not flag.startswith("--"):
                short = token[:2]
                if short in flags and not flags[short]["boolean"]:
                    flag, equals, value = short, "", token[2:]
                    attached = True
            dec = flags.get(flag, {})
            next_flag = i < len(argv) and is_option(argv[i], flags)
            if dec.get("absl_bool") and equals and value.lower() in ("true", "false", "0", "1"):
                choices = (
                    ["0", "1"]
                    if value in ("0", "1")
                    else [value, "false" if value.lower() == "true" else "true"]
                )
                yield dict(
                    key=flag,
                    flag=flag,
                    value=value,
                    join=True,
                    dec={**dec, "choices": choices, "boolean": False},
                )
                continue
            if dec.get("boolean") and equals:
                raise ValueError(f"{flag} is a switch and does not accept a value")
            if dec.get("boolean") or (
                not equals
                and not dec
                and (
                    i == len(argv)
                    or next_flag
                    or (argv[i] in samples and not looks_like_file_option(flag))
                    or flag.startswith("--no-")
                    or argv[i] in commands
                )
            ):
                yield dict(key=flag, flag=flag, kind="bool", value=True, dec=dec)
                continue
            if not equals and not attached:
                if i == len(argv):
                    raise ValueError(f"Expected a value for {flag}")
                value = argv[i]
                i += 1
            part = dict(key=flag, flag=flag, value=value, join=bool(equals), dec=dec)
            if attached:
                part["attached"] = True
            yield part
            count = dec.get("nargs")
            if isinstance(count, int) and count > 1:
                if count > 64 or count - 1 > len(argv) - i:
                    raise ValueError(f"{flag} expects {count} values (limit 64)")
                for index in range(2, count + 1):
                    yield dict(key=f"{flag}[{index}]", parent=flag, value=argv[i], dec={})
                    i += 1
        else:
            dec = positions[pos] if pos < len(positions) else {}
            pos += 1
            key = dec.get("key", f"arg{pos}")
            kind = (
                "literal"
                if token == "-"
                or (
                    not dec
                    and not command
                    and pos == 1
                    and i < len(argv)
                    and (not is_option(argv[i], flags) or any(a in samples for a in argv[i:]))
                    and not FILE.fullmatch(token)
                    and token not in samples
                    and re.fullmatch(r"[a-z][\w-]+", token)
                )
                else None
            )
            yield dict(key=key, kind=kind, value=token, dec=dec)


# Local database URLs and absolute file: URLs pointing into the worker's
# /work directory are operands. Only their relative component is a file path.
WORKSPACE_URI = re.compile(r"(?i)^(sqlite(?:\+[\w-]+)?:///|file:///work/)([^?#%]+)$")


def infer_kind(key, value, dec, samples):
    name = key.lstrip("-").replace("-", "_").lower()
    dest = dec.get("key", name).lower()
    if value.removeprefix("./") in samples:
        return "file"
    if re.match(r"^[a-z][a-z0-9+.-]*://", value, re.I):
        return "text"
    if dec.get("file_role"):
        return dec["file_role"]
    if dec.get("choices"):
        return "select"
    if dec.get("type") in ("float", "int"):
        return "number"
    # A declared --order or --output-format can also be spelled -o.
    canonical = (dec.get("flag") or key).lstrip("-").replace("-", "_")
    if dest in OUTPUT or (canonical in OUTPUT and (canonical != "o" or not dec)):
        return "output"
    if NUMBER.fullmatch(value):
        return "number"
    if re.fullmatch("#[a-fA-F0-9]{6}", value):
        return "color"
    if (
        name in INPUT
        or dest in INPUT
        or dest in ("inputfile", "in_file", "sourcefile")
        or (dest.endswith(("_filename", "_file", "_path")) and FILE.fullmatch(value))
        or dec.get("type", "").endswith("Path")
        or "FileType(" in dec.get("type", "")
    ):
        return "file"
    if dest.lower() in {
        "key",
        "expr",
        "func",
        "function",
        "callable",
        "method",
        "attribute",
        "expression",
        "query",
        "pattern",
        "selector",
        "filter",
        "module",
        "modules",
        "address",
        "hostname",
        "domain",
        "url",
        "version",
        "code",
        "name",
        "message",
        "text",
        "string",
    } and not dec.get("file_role"):
        return "text"
    # Selectors and predicates can end in a dotted member. Prefer a sample
    # or explicit path declaration above, including names with brackets.
    if re.match(r"^(?:_\.\w|\$\.|\.[\[{])", value) or re.search(
        r"\]\.\w|\s(?:[+*/%=|&<>!-]|and|or)\s|\)\.\w", value
    ):
        return "text"
    if not dec.get("flag") and not key.startswith("-") and FILE.fullmatch(value):
        return "file"
    return "text"


def offer_options(info, parts, overrides):
    """Offer optional scalar values without changing the original command or subcommand scope."""
    from .catalog import SENSITIVE
    from .helptext import SECRET

    used = {p.get("flag") for p in parts}
    command = next((p.get("command") for p in parts if p.get("command")), None)
    global_options, local_options = [], []
    for d in info.args:
        flag = d["flag"]
        if (
            not flag
            or d["required"]
            or (d.get("command") and not belongs_to(d, command))
            or d.get("mustChoose")
            or d.get("nargs") not in (None, 0, 1, "?")
            or any(a in used or SENSITIVE.search(a) or SECRET.search(a) for a in d["aliases"])
            or flag in ("--help", "-h", "--version", "--completion", "--help-all")
            or re.search(r"(?:^|[-_])(config|exec|plugin|upload|delete|overwrite)(?:[-_]|$)", flag)
        ):
            continue
        kind = "bool" if d["boolean"] else infer_kind(flag, "", d, {})
        if kind not in ("bool", "select", "text", "number"):
            continue
        used.update(d["aliases"])
        option = dict(
            key=flag, flag=flag, dec=d, extra=True, value=False if d["boolean"] else "", kind=kind
        )
        if isinstance(d["default"], (int, float, str)) and not d["boolean"]:
            option["placeholder"] = str(d["default"])[:80]
        (local_options if d.get("command") else global_options).append(option)
        if len(local_options) + len(global_options) >= 80:
            info.warnings.append("Showing up to 80 additional options. Put others in the example.")
            break
    for options, index in (
        (local_options, next((i + 1 for i, p in enumerate(parts) if p.get("command")), 0)),
        (global_options, 0),
    ):
        extra = resolve_fields(options, {}, overrides, explicit=False, local=True, multiple=True)
        parts[index:index] = extra


def default_file(parts, info, samples, overrides, *, local, stdin, directory):
    """Bind a single unambiguous sample when no example was supplied.

    A positional default of '-' often means stdin only if no file was given.
    Keep implicit sidecars for local scripts which take no argv at all.
    """
    if (
        len(samples) != 1
        or stdin
        or directory
        or (info.commands and info.default_command not in info.commands)
    ):
        return
    name = next(iter(samples))
    if "/" in name:
        return
    inputs, plausible = [], []
    for part in parts:
        key, dec = part["key"], part["dec"]
        if (key in overrides and {"kind", "value"}.intersection(overrides[key])) or part.get(
            "kind"
        ):
            continue
        kind = infer_kind(key, str(part["value"]), dec, {})
        if part.get("flag") and kind != "file":
            continue
        if kind == "file" or (
            dec.get("nargs") in ("*", "+", -1)
            and key in ("files", "paths", "filenames", "inputs", "src")
        ):
            inputs.append(part)
        elif kind == "text" and part["value"] in ("", "-"):
            if (
                not local
                or key.lower() == Path(name).suffix[1:].lower()
                or re.search(r"\b(?:files?|paths?|filenames?)\b", str(dec.get("help", "")), re.I)
            ):
                plausible.append(part)
    slots = inputs or plausible
    if len(slots) == 1:
        part = slots[0]
        if part["dec"].get("nargs") in ("*", "+", -1) and not part.get("flag"):
            part["value"] = "@files"
        else:
            part.update(value=name, kind="file")
    elif not parts and not local:
        optional = [
            d
            for d in info.args
            if d.get("flag")
            and not d["boolean"]
            and not d.get("command")
            and d["key"] in ("filename", "infile", "input_file", "input_path", "inputfile")
            and infer_kind(d["flag"], "", d, {}) == "file"
            and d["flag"] not in overrides
        ]
        if len(optional) == 1:
            dec = optional[0]
            parts.append(dict(key=dec["flag"], flag=dec["flag"], value=name, kind="file", dec=dec))
            return
        parts.append(dict(key="input_file", value=name, kind="file", dec={"required": True}))
        info.warnings.append(
            "Assuming the sample is the first file argument. Use --stdin or --example to change it."
        )


def make_fields(
    info: Analysis,
    args,
    samples,
    overrides,
    *,
    local,
    stdin=None,
    multiple=False,
    directory=None,
    exact=False,
    more_options=False,
):
    from .sample_tree import classify, folder_control

    if args:
        parts = list(parts_from_example(args, info.args, samples, info.commands))
    elif exact:
        parts = []
    else:
        parts = []
        if info.commands and info.default_command not in info.commands:
            info.warnings.append("Choose subcommands with --example: " + ", ".join(info.commands))
        for d in info.args:
            if d.get("command") and not belongs_to(d, info.default_command):
                continue
            if not local and d["flag"] and not d["required"]:
                continue
            default = d["default"]
            # The same variadic operand can be registered in two conditional
            # parser branches with different minimum counts.
            if (
                not d["flag"]
                and d["nargs"] in ("*", "+", -1)
                and any(
                    p["key"] == d["key"]
                    and p["dec"].get("nargs") in ("*", "+", -1)
                    and all(p["dec"].get(k) == d.get(k) for k in ("type", "choices", "file_role"))
                    for p in parts
                )
            ):
                continue
            if isinstance(default, list):
                default = None
            if d["nargs"] not in (None, 0, 1, "?") and d["key"] not in (
                "files",
                "paths",
                "filenames",
                "inputs",
                "src",
            ):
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
        default_file(parts, info, samples, overrides, local=local, stdin=stdin, directory=directory)
    classify(parts, samples, overrides, directory, explicit=bool(args))
    parts = resolve_fields(
        parts,
        samples,
        overrides,
        explicit=bool(args),
        local=local,
        multiple=multiple or more_options,
        python_inputs=True,
    )
    if more_options:
        offer_options(info, parts, overrides)
    editor = (
        stdin
        if stdin is not None
        else (
            "-" in args
            or (
                info.stdin
                and (local or not args)
                and not any(
                    p["kind"] == "file" or p.get("directory") or p.get("value") == "@files"
                    for p in parts
                )
            )
        )
    )
    if editor:
        source = dict(key="stdin", kind="stdin", label="Input text", value="")
        if (
            len(samples) == 1
            and directory is None
            and not any(
                f.get("sample")
                or f["kind"] == "file"
                or f["value"] in ("@files", ".", "./")
                or f.get("directory")
                for f in parts
            )
        ):
            name = next(iter(samples))
            if "/" not in name:
                source["sample"] = name
        parts.insert(0, source)
    folder_control(parts, samples, directory, multiple=multiple)
    if not args and not exact:
        for part in parts:
            if part.get("expand"):
                part["plainNames"] = True
    if not args and not parts and not local:
        info.warnings.append("No fields detected. Add --example with a working command.")
    return parts


def json_arguments(parts):
    """Distinguish inline documents and their selectors from sample filenames."""
    kinds, documents = {}, {}
    for part in parts:
        value = part.get("value")
        if not isinstance(value, str) or len(value) > 131072:
            continue
        if value.lstrip().startswith(("{", "[")):
            try:
                document = json.loads(value)
            except (ValueError, RecursionError):
                continue
            kinds[value] = "textarea"
            if isinstance(document, dict):
                documents.update(document)
    if documents:
        for part in parts:
            value = part.get("value")
            if not isinstance(value, str) or "." not in value or len(value) > 512:
                continue
            current = documents
            for key in value.removeprefix("$").removeprefix(".").split("."):
                if not isinstance(current, dict) or key not in current:
                    break
                current = current[key]
            else:
                kinds[value] = "text"
    return kinds


def resolve_fields(parts, samples, overrides, *, explicit, local, multiple, python_inputs=False):
    """Apply the same types, override validation and sample rules to Python and WASI."""
    used, seen, controls = set(), set(), 0
    occurrences = {}
    selected = set()
    inline = json_arguments(parts) if explicit else {}
    for p in parts:
        key, value, d = p["key"], p["value"], p.pop("dec", {})
        occurrences[key] = occurrences.get(key, 0) + 1
        if key in seen:
            if not explicit:
                raise ValueError(
                    f"Ambiguous argument {key!r}. Provide an example for the desired command."
                )
            key = p["key"] = f"{key}:{occurrences[key]}"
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
            "group",
            "when",
        }
        if unknown:
            raise ValueError(f"Unsupported field settings for {key}: {sorted(unknown)}")
        value = custom.get("value", value)
        if (
            explicit
            and isinstance(value, str)
            and (uri := WORKSPACE_URI.fullmatch(value))
            and uri[2] != ":memory:"
            and custom.get("kind", "file") == "file"
            and (uri[2] in samples or FILE.fullmatch(uri[2]))
        ):
            value = safe_path(uri[2])
            p.update(kind="file", uriPrefix=uri[1])
        kind = custom.get("kind") or ("select" if "choices" in custom else p.get("kind"))
        if (
            not kind
            and not d.get("choices")
            and not d.get("file_role")
            and str(value) not in samples
        ):
            kind = inline.get(str(value))
        kind = kind or infer_kind(p.get("flag") or key, str(value), d, samples)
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
        if kind in ("output", "file") and (p.get("kind") == "bool" or d.get("boolean")):
            raise ValueError(f"Switch {key} has no filename operand")
        if kind == "literal" and p.get("kind") == "bool":
            # A fixed switch contributes a single token, never a stringified True.
            p.update(kind="bool", value=bool(value), fixed=True)
            continue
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
            required=explicit or d.get("required", False),
            advanced=controls >= 4 and not d.get("required") and kind != "file",
        )
        if p.get("flag") and len(p["flag"]) == 2 and d.get("flag", "").startswith("--"):
            p["longFlag"] = d["flag"]
        if d.get("group"):
            p["group"] = d["group"]
        if d.get("exclusive"):
            p.update(exclusive=d["exclusive"], mustChoose=d["mustChoose"])
            if explicit and d["exclusive"] in selected:
                raise ValueError(f"Mutually exclusive arguments used together at {key}")
            selected.add(d["exclusive"])
        if d.get("help") and local:
            p["help"] = d["help"].replace("%(default)s", str(d.get("default")))
        if kind == "file":
            if not value and len(samples) == 1 and not used:
                value = next(iter(samples))
            if value:
                p["path"] = safe_path(value.removeprefix("./"))
                filename = Path(value).name
                name = p["path"] if python_inputs and p["path"] in samples else filename
                if name in samples:
                    p["sample"] = name
                    used.add(name)
                if python_inputs and value.startswith("./"):
                    p["relative"] = True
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
        # Preserve the program's own optional defaults. A positional may only
        # be omitted at the end, otherwise following operands would shift.
        if (
            python_inputs
            and not explicit
            and not p["required"]
            and kind in {"text", "number", "select", "color", "textarea"}
            and "value" not in custom
            and d.get("default") is not None
            and str(value) == str(d["default"])
            and (p.get("flag") or p is parts[-1])
        ):
            p["omit"] = p["value"]
        p.update({k: v for k, v in custom.items() if k not in ("choices", "value")})
        controls += 1
    if not multiple and overrides.keys() - seen:
        raise ValueError(
            f"No such field in command: {sorted(overrides.keys() - seen)}. Available: {sorted(seen)}"
        )
    if not multiple and not python_inputs and samples.keys() - used:
        raise ValueError(f"Use the sample filename in the command: {sorted(samples.keys() - used)}")
    return [p for p in parts if p["kind"] != "omit"]
