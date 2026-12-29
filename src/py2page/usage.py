"""Bind literal Python CLI usage sheets without running their help commands."""

import ast
import re

from .declarations import declaration, name
from .helptext import declarations, usage_patterns


def flags(text, *, docopt=False):
    if docopt:
        # docopt allows whitespace instead of a comma between aliases.
        text = re.sub(r"^([ \t]*-\w)[ \t]+(?=--[\w?])", r"\1, ", text, flags=re.M)
    options, ambiguous = declarations(text)
    for opt in options:
        if (
            set(opt["aliases"]).intersection(ambiguous)
            or opt.get("optional")
            or opt.get("sensitive")
            or opt["flag"] in ("--help", "--version", "-h")
        ):
            continue
        kw = {"help": opt["help"]}
        typ = opt.get("numeric", "")
        if not opt["arity"]:
            kw["action"] = "store_true"
        elif opt["arity"] > 1:
            kw["nargs"] = opt["arity"]
        elif opt.get("hint", "").strip("<>").upper() in ("PATH", "FILE", "FILENAME"):
            typ = "Path"
        if docopt and (default := re.search(r"\[default:\s*([\w.-]{1,64})\]", opt["help"], re.I)):
            kw["default"] = default[1]
        group = opt["group"]
        scope = {} if group.lower() in ("options", "optional arguments") else {"group": group}
        yield declaration(opt["aliases"], kw, typ, **scope)


def supplement_options(info, path):
    """An explicit help file adds missing flags. A source declaration takes precedence."""
    from .wasi import read

    text = read(path, 2).decode("utf8")
    options = list(flags(text))
    if not options:
        raise ValueError("No unambiguous option declarations found in --help-file")
    seen = {alias for arg in info.args for alias in arg["aliases"]}
    info.args.extend(arg for arg in options if not seen.intersection(arg["aliases"]))


def docopt_params(nodes, read):
    calls = [node for node in nodes if isinstance(node, ast.Call) and name(node.func) == "docopt"]
    if len(calls) != 1:
        return
    call = calls[0]
    doc = (
        call.args[0]
        if call.args
        else next((kw.value for kw in call.keywords if kw.arg == "doc"), None)
    )
    text = read(doc)
    if not isinstance(text, str):
        # __doc__ and static wrappers can refer to a module docstring, even
        # when the wheel contains multiple launcher files. Require one sheet.
        sheets = [
            n.value
            for n in nodes
            if isinstance(n, ast.Constant)
            and isinstance(n.value, str)
            and re.search(r"(?im)^[ \t]*usage:", n.value)
        ]
        if len(sheets) != 1:
            return
        text = sheets[0]
    if len(text) > 128000:
        return
    # Only bind a unique positional signature. Leave subcommands, variations
    # and required option operands to the example, where order is explicit.
    signatures = {
        tuple(parts) for _, parts in usage_patterns(text) if parts and not parts[0].startswith("-")
    }
    if len(signatures) == 1:
        signature = next(iter(signatures))
        if all(re.fullmatch(r"(?:<[\w-]+>|\[<[\w-]+>\])", arg) for arg in signature):
            for arg in signature:
                key = arg.strip("[]<>")
                yield declaration([key], {"nargs": "?"} if arg.startswith("[") else {})
    yield from flags(text, docopt=True)
