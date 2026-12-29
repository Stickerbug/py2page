"""Read getopt option strings and explicit alias tests, without importing the tool."""

import ast

from .declarations import declaration, name


def option_specs(short, long):
    if isinstance(short, str):
        short = short.lstrip("+")
        for i, char in enumerate(short):
            if char not in ":-?+":
                yield "-" + char, not short[i + 1 :].startswith(":")
    if isinstance(long, str):
        long = [long]
    if isinstance(long, list):
        for item in long:
            if isinstance(item, str) and item:
                yield "--" + item.rstrip("=?"), not item.endswith(("=", "=?"))


def branches(loop, read):
    """Learn aliases from e.g. 'for opt, val in opts: if opt in ("-s", "--sep")'."""
    if not isinstance(loop.target, ast.Tuple) or len(loop.target.elts) != 2:
        return
    option, value = map(name, loop.target.elts)
    for node in ast.walk(loop):
        if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
            continue
        test = node.test
        if name(test.left) != option or len(test.ops) != 1:
            continue
        aliases = read(test.comparators[0])
        if isinstance(test.ops[0], ast.Eq):
            aliases = [aliases]
        elif not isinstance(test.ops[0], ast.In):
            continue
        if not isinstance(aliases, list) or not all(isinstance(x, str) for x in aliases):
            continue
        choices = None
        for check in node.body:
            if not isinstance(check, ast.If) or not isinstance(check.test, ast.Compare):
                continue
            guard = check.test
            if (
                name(guard.left) == value
                and len(guard.ops) == 1
                and isinstance(guard.ops[0], ast.NotIn)
                and any(
                    isinstance(n, ast.Raise)
                    or isinstance(n, ast.Expr)
                    and isinstance(n.value, ast.Call)
                    and name(n.value.func) == "exit"
                    for n in check.body
                )
            ):
                choices = read(guard.comparators[0])
        yield aliases, choices


def getopt_params(nodes, read):
    """Keep short/long spelling and arity independent unless the source pairs them."""
    loops = [n for n in nodes if isinstance(n, ast.For) and isinstance(n.iter, ast.Name)]
    for node in nodes:
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
            continue
        call = node.value
        target = node.targets[0]
        if (
            name(call.func) not in ("getopt", "gnu_getopt")
            or not isinstance(target, ast.Tuple)
            or len(target.elts) != 2
            or len(call.args) < 2
        ):
            continue
        flags = dict(
            option_specs(read(call.args[1]), read(call.args[2]) if len(call.args) > 2 else None)
        )
        groups = {}
        for loop in loops:
            if loop.iter.id != name(target.elts[0]) or loop.lineno <= node.lineno:
                continue
            for aliases, choices in branches(loop, read):
                for flag in aliases:
                    if flag in flags:
                        group = [a for a in aliases if flags.get(a) == flags[flag]]
                        groups[flag] = group, choices
        seen = set()
        for flag, switch in flags.items():
            aliases, choices = groups.get(flag, ([flag], None))
            if flag in seen or "--help" in aliases or "--version" in aliases:
                continue
            seen.update(aliases)
            kw = {"action": "store_true" if switch else "store", "choices": choices}
            yield declaration(aliases, kw)
