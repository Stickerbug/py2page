"""Small static adapters for common declarations. Never import a target CLI."""

import ast
import re


def name(node):
    return getattr(node, "attr", getattr(node, "id", ""))


def keyword_args(node, read):
    return {k.arg: read(k.value) for k in node.keywords if k.arg}


def file_role(call, read):
    """Explicit open modes take precedence over names such as -f and -o."""
    for k in call.keywords:
        t = k.value
        if k.arg == "type" and isinstance(t, ast.Call) and name(t.func) in ("FileType", "File"):
            mode = read(t.args[0]) if t.args else keyword_args(t, read).get("mode", "r")
            if isinstance(mode, str) and mode:
                return "output" if mode[0] in "wax" else "file"
    metavar = keyword_args(call, read).get("metavar")
    if isinstance(metavar, str):
        label = metavar.strip("<>").lower().replace("-", "_")
        if label in ("output_file", "outfile", "out_file", "output_path", "destination"):
            return "output"
        if label in ("input_file", "infile", "in_file", "input_path"):
            return "file"
    help_text = keyword_args(call, read).get("help")
    if isinstance(help_text, str) and re.match(
        r"^(?:(?:write|save|send) (?:the )?(?:output|result[s]?) to |"
        r"(?:output|destination) (?:(?!format\b|name\b)[\w.+-]{1,24} ){0,2}(?:file|path|directory)\b)",
        help_text.strip(),
        re.I,
    ):
        return "output"
    return None


def positional_access(nodes, read, *, direct):
    """Handle simple sys.argv scripts and optparse's untyped positional list.

    Only a contiguous sequence of fixed indices is safe to promote to controls.
    Never interpret the program name or a Python expression as a file to read.
    """
    parents = {child: parent for parent in nodes for child in ast.iter_child_nodes(parent)}
    aliases, optional = {}, set()

    def argv(node):
        return isinstance(node, ast.Attribute) and name(node.value) == "sys" and node.attr == "argv"

    for node in nodes:
        if isinstance(node, ast.ImportFrom) and node.module == "sys" and direct:
            for item in node.names:
                if item.name == "argv":
                    aliases[item.asname or item.name] = 1
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        value, target = node.value, node.targets[0]
        if (
            isinstance(value, ast.Call)
            and name(value.func) in ("parse_args", "getopt", "gnu_getopt")
            and isinstance(target, ast.Tuple)
            and len(target.elts) == 2
            and isinstance(target.elts[1], ast.Name)
        ):
            aliases[target.elts[1].id] = 0
            optional.add(target.elts[1].id)
        if (
            direct
            and isinstance(target, ast.Name)
            and isinstance(value, ast.Subscript)
            and argv(value.value)
            and isinstance(value.slice, ast.Slice)
            and read(value.slice.lower) == 1
            and value.slice.upper is None
            and value.slice.step is None
        ):
            aliases[target.id] = 0

    slots = {}
    for node in nodes:
        if not isinstance(node, ast.Subscript) or not isinstance(node.ctx, ast.Load):
            continue
        offset = (
            1
            if direct and argv(node.value)
            else (aliases.get(node.value.id) if isinstance(node.value, ast.Name) else None)
        )
        index = read(node.slice)
        if offset is None or type(index) is not int or not offset <= index < offset + 32:
            continue
        pos = index + 1 - offset
        parent = parents.get(node)
        kind, role = "", None
        if isinstance(parent, ast.Call) and parent.args and parent.args[0] is node:
            kind = name(parent.func)
            if kind == "open":
                mode = (
                    read(parent.args[1])
                    if len(parent.args) > 1
                    else keyword_args(parent, read).get("mode", "r")
                )
                role = (
                    "output"
                    if isinstance(mode, str) and mode.startswith(("w", "a", "x"))
                    else "file"
                )
            if kind in ("Path", "int", "float", "str", "open"):
                parent = parents.get(parent)
        label = ""
        if isinstance(parent, ast.Assign) and isinstance(parent.targets[0], ast.Name):
            label = parent.targets[0].id
        kw = dict(file_role=role)
        if not offset and node.value.id in optional:
            kw["nargs"] = "?"
        if pos not in slots or role or label:
            slots[pos] = declaration([label or f"arg{pos}"], kw, kind)
    if slots and max(slots) == len(slots):
        return [slots[i] for i in sorted(slots)]
    return []


def declaration(args, kw, typ="", **scope):
    """Normalize parser-specific metadata while retaining spelling of aliases."""
    if not args or not all(isinstance(a, str) and a for a in args):
        return
    if kw.get("action") in ("version", "help"):
        return
    aliases = [a for a in args if a.startswith("-")]
    flag = next((a for a in aliases if a.startswith("--")), aliases[0] if aliases else "")
    key = kw.get("dest") or (flag or args[0]).lstrip("-").replace("-", "_")
    choices = kw.get("choices")
    if not (
        isinstance(choices, list)
        and 0 < len(choices) <= 200
        and all(isinstance(x, (str, int, float)) for x in choices)
    ):
        choices = None
    return dict(
        key=key,
        flag=flag,
        aliases=aliases,
        choices=choices,
        required=bool(kw.get("required")) if flag else kw.get("nargs") not in ("?", "*"),
        type=typ,
        file_role=kw.get("file_role"),
        default=kw.get("default"),
        nargs=kw.get("nargs"),
        boolean=kw.get("action") in ("store_true", "store_false", "count", "store_const"),
        help=kw.get("help") if isinstance(kw.get("help"), str) else "",
        **scope,
    )


def parser_factories(nodes):
    """Recognize helpers that forward their first argument to add_parser()."""
    factories = set()
    for fn in nodes:
        if not isinstance(fn, ast.FunctionDef):
            continue
        params = fn.args.posonlyargs + fn.args.args
        if not params:
            continue
        returned = set()
        for stmt in fn.body:
            if not isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.Return)):
                continue
            call = stmt.value
            if isinstance(stmt, ast.Return) and isinstance(call, ast.Name) and call.id in returned:
                factories.add(fn.name)
            if (
                not isinstance(call, ast.Call)
                or name(call.func) != "add_parser"
                or not call.args
                or not isinstance(call.args[0], ast.Name)
                or call.args[0].id != params[0].arg
            ):
                continue
            if isinstance(stmt, ast.Return):
                factories.add(fn.name)
            else:
                target = stmt.target if isinstance(stmt, ast.AnnAssign) else stmt.targets[0]
                if isinstance(target, ast.Name):
                    returned.add(target.id)
    return factories


def parser_scopes(nodes, read, commands):
    """Follow variables assigned a subparser, argument group or exclusion group."""
    scopes = {}
    bindings = {}
    factories = parser_factories(nodes)
    # A shared argparse parent is a template, not a set of root positionals.
    # Track the specific assignment so a later reuse of its name stays local.
    owners = {}
    parent_users = {}
    inherited = {}
    for node in nodes:
        if isinstance(node, ast.Call) and name(node.func) in ("add_argument", "add_option"):
            owner = name(getattr(node.func, "value", None))
            bindings[node] = scopes.get(owner, {})
            if owner in owners:
                inherited[node] = owners[owner]
        if not isinstance(node, (ast.Assign, ast.AnnAssign, ast.Expr)) or not isinstance(
            node.value, ast.Call
        ):
            continue
        target = (
            name(node.targets[0])
            if isinstance(node, ast.Assign)
            else name(getattr(node, "target", None))
        )
        call = node.value
        kind = name(call.func)
        if kind == "ArgumentParser" and target:
            owners[target] = node
            scopes[target] = {}
            continue
        if kind == "set_defaults" and isinstance(getattr(call.func, "value", None), ast.Call):
            # sub.add_parser("show", parents=[common]).set_defaults(handler=show)
            call = call.func.value
            kind = name(call.func)
            target = ""
        if isinstance(call.func, ast.Name) and kind in factories:
            kind = "add_parser"
        if (not target and kind != "add_parser") or kind not in (
            "add_parser",
            "add_argument_group",
            "add_mutually_exclusive_group",
            "OptionGroup",
        ):
            continue
        scope = scopes.get(name(getattr(call.func, "value", None)), {}).copy()
        index = int(kind == "OptionGroup")
        text = read(call.args[index]) if len(call.args) > index else None
        kw = keyword_args(call, read)
        if kind == "add_mutually_exclusive_group":
            scope.update(exclusive=f"{target}-{node.lineno}", mustChoose=bool(kw.get("required")))
        elif kind == "add_parser" and isinstance(text, str):
            aliases = kw.get("aliases")
            if not isinstance(aliases, list) or len(aliases) > 32:
                aliases = []
            keys = [text, *(a for a in aliases if isinstance(a, str) and a)]
            for key in keys:
                commands[key] = kw.get("help") or kw.get("description") or ""
            scope["command"] = text
            if aliases:
                scope["alternatives"] = tuple(keys[1:])
            parents = next((k.value for k in call.keywords if k.arg == "parents"), None)
            if isinstance(parents, (ast.List, ast.Tuple)):
                for parent in parents.elts:
                    if isinstance(parent, ast.Name) and parent.id in owners:
                        ref = owners[parent.id]
                        parent_users.setdefault(ref, {}).update(dict.fromkeys(keys))
        elif isinstance(text or kw.get("title"), str):
            scope["group"] = text or kw["title"]
        if target:
            scopes[target] = scope
            parent = name(getattr(call.func, "value", None))
            if parent in owners and kind != "add_parser":
                owners[target] = owners[parent]
            else:
                owners.pop(target, None)
    alternatives = {ref: tuple(keys) for ref, keys in parent_users.items()}
    for call, ref in inherited.items():
        if keys := alternatives.get(ref):
            bindings[call] = {**bindings[call], "command": keys[0], "alternatives": keys[1:]}
    dispatch_tables(nodes, read, commands, bindings)
    return bindings


def dispatch_tables(nodes, read, commands, bindings):
    """Recognize a positional choice dispatched through a literal function map."""
    if commands or not any(
        isinstance(n, ast.Call) and name(n.func) == "parse_known_args" for n in nodes
    ):
        return
    funcs = {n.name: n for n in nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    selectors = {}
    for call in bindings:
        if call.args and read(call.args[0]) in ("command", "subcommand", "action", "cmd"):
            choices = keyword_args(call, read).get("choices")
            if (
                isinstance(choices, list)
                and 1 < len(choices) <= 64
                and all(isinstance(c, str) for c in choices)
            ):
                selectors[frozenset(choices)] = call
    if not selectors:
        return
    for item in nodes:
        if not isinstance(item, ast.Dict) or not 1 < len(item.keys) <= 64:
            continue
        keys = [read(k) for k in item.keys]
        if not all(isinstance(k, str) for k in keys) or len(set(keys)) != len(keys):
            continue
        selector = selectors.get(frozenset(keys))
        if not selector or not all(isinstance(v, ast.Name) and v.id in funcs for v in item.values):
            continue
        if len({v.id for v in item.values}) != len(keys):
            continue
        commands.update(dict.fromkeys(keys, ""))
        bindings[selector] = None
        for key, fn in zip(keys, item.values, strict=True):
            for call in ast.walk(funcs[fn.id]):
                if call in bindings and bindings[call] is not None:
                    bindings[call] = {**bindings[call], "command": key}
        return


def absl_params(nodes, read):
    """Read the public absl.flags API and aliases from imports only."""
    namespaces = set()
    functions = {}
    for node in nodes:
        if isinstance(node, ast.ImportFrom) and node.module in ("absl", "absl.flags"):
            for item in node.names:
                if node.module == "absl" and item.name == "flags":
                    namespaces.add(item.asname or item.name)
                elif node.module == "absl.flags":
                    functions[item.asname or item.name] = item.name
        elif isinstance(node, ast.Import):
            for item in node.names:
                if item.name == "absl.flags":
                    namespaces.add(item.asname or "absl.flags")
    if not (namespaces or functions):
        return
    declarations = []
    required = set()
    for node in nodes:
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute):
            owner = func.value
            scope = name(owner)
            if isinstance(owner, ast.Attribute):
                scope = name(owner.value) + "." + scope
            if scope not in namespaces:
                continue
            action = func.attr
        else:
            action = functions.get(name(func), "")
        if action == "mark_flag_as_required" and node.args:
            flag = read(node.args[0])
            if isinstance(flag, str):
                required.add(flag)
            continue
        if not re.fullmatch(r"DEFINE_(?:string|integer|float|bool|boolean|enum|list)", action):
            continue
        kw = keyword_args(node, read)
        keys = ["name", "default"] + (["enum_values"] if action == "DEFINE_enum" else []) + ["help"]
        kw.update({k: read(v) for k, v in zip(keys, node.args, strict=False)})
        key = kw.get("name")
        if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9][\w.-]{0,100}", key):
            continue
        declarations.append((key, action, kw))
    for key, action, kw in declarations:
        aliases = ["--" + key]
        short = kw.get("short_name")
        if isinstance(short, str) and re.fullmatch(r"[\w]", short):
            aliases.append("-" + short)
        typ = {"DEFINE_integer": "int", "DEFINE_float": "float"}.get(action, "str")
        if action in ("DEFINE_bool", "DEFINE_boolean"):
            # An unchanged flag is omitted. Keep the negative form for
            # defaults of true, and recognize explicit alternate spellings.
            negative = "--no" + key
            if kw.get("default") is True:
                aliases.insert(0, negative)
            else:
                aliases.append(negative)
            kw["action"] = "store_true"
            kw["absl_bool"] = True
        kw["choices"] = kw.get("enum_values")
        kw["required"] = key in required or kw.get("required", False)
        yield declaration(aliases, kw, typ, **({"absl_bool": True} if kw.get("absl_bool") else {}))


def click_param(call, read, scope):
    args = [read(a) for a in call.args]
    kw = keyword_args(call, read)
    kw["file_role"] = file_role(call, read)
    if name(call.func) == "option":
        aliases = [a for a in args if isinstance(a, str) and a.startswith("-")]
        args = [arg for alias in aliases for arg in alias.split("/") if arg.startswith("-")]
        if (
            len(args) > len(aliases)
            or kw.get("is_flag")
            or kw.get("count")
            or kw.get("flag_value") is not None
        ):
            kw["action"] = "store_true"
    elif kw.get("required") is False or (
        "default" in kw and "required" not in kw and kw.get("nargs") in (None, 1)
    ):
        # Click can default a File to sys.stdin or sys.stdout. A non-literal
        # default is not a reason to insert an output path into the command.
        kw["nargs"] = "?"
    typ = next((k.value for k in call.keywords if k.arg == "type"), None)
    if isinstance(typ, ast.Call) and name(typ.func) == "Choice" and typ.args:
        kw["choices"] = read(typ.args[0])
    return declaration(args, kw, name(typ.func if isinstance(typ, ast.Call) else typ), **scope)


def signature(fn, *, variadic=False):
    plain = fn.args.posonlyargs + fn.args.args
    defaults = [None] * (len(plain) - len(fn.args.defaults)) + fn.args.defaults
    yield from zip(plain, defaults)
    if variadic and fn.args.vararg:
        yield fn.args.vararg, None
    yield from zip(fn.args.kwonlyargs, fn.args.kw_defaults)


def fastcore_params(tree, source, read, symbol):
    """Read modern fastcore.script call_parse signatures without invoking decorators."""
    decorators = set()
    endpoints = []
    enums = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module in ("fastcore.script", "fastcore.all"):
            for alias in node.names:
                if alias.name in ("call_parse", "*"):
                    decorators.add(alias.asname or "call_parse")
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            call = node.value
            if isinstance(call, ast.Call) and name(call.func) == "str_enum":
                values = [read(value) for value in call.args[1:]]
                if values and all(isinstance(value, str) for value in values):
                    enums[node.targets[0].id] = values
        if not isinstance(node, ast.FunctionDef) or (symbol and node.name != symbol):
            continue
        for dec in node.decorator_list:
            func = dec.func if isinstance(dec, ast.Call) else dec
            if isinstance(func, ast.Name) and func.id in decorators:
                pos = keyword_args(dec, read).get("pos") if isinstance(dec, ast.Call) else None
                endpoints.append((node, pos if isinstance(pos, list) else []))
                break
    if len(endpoints) != 1:
        return
    fn, pos = endpoints[0]
    lines = source.splitlines()
    for param, default in signature(fn, variadic=True):
        kw = {}
        annotation = param.annotation
        if (
            isinstance(annotation, ast.Subscript)
            and name(annotation.value) == "Annotated"
            and isinstance(annotation.slice, ast.Tuple)
            and annotation.slice.elts
        ):
            annotation, *meta = annotation.slice.elts
            for item in meta:
                if isinstance(item, ast.Dict):
                    for key, value in zip(item.keys, item.values):
                        field = read(key)
                        if field in ("action", "choices", "required", "nargs", "opt", "default"):
                            kw[field] = read(value)
                elif isinstance(read(item), str):
                    kw.setdefault("help", read(item))
        # fastcore treats a trailing comment on an argument as its help text.
        end = default or param
        if end.end_lineno and end.end_lineno <= len(lines):
            tail = lines[end.end_lineno - 1][end.end_col_offset :]
            comment = re.fullmatch(rb"\s*,?\s*#\s*(.+)", tail)
            if comment:
                kw.setdefault("help", comment[1].decode("utf-8", "replace").strip()[:240])
        typ = name(annotation)
        if typ in enums:
            kw.setdefault("choices", enums[typ])
            if isinstance(default, ast.Attribute) and default.attr in enums[typ]:
                kw.setdefault("default", default.attr)
        key = param.arg
        switch = typ in ("bool", "store_true", "store_false") and "action" not in kw
        has_default = default is not None or "default" in kw
        kw.setdefault("default", read(default))
        negated = switch and typ == "bool" and kw["default"] is True
        if switch:
            kw["action"] = "store_false" if negated or typ == "store_false" else "store_true"
        optional = key not in pos and param is not fn.args.vararg and (has_default or switch)
        if kw.get("opt", optional):
            flag = ("--no-" if negated else "--") + key.lower().replace("_", "-")
            short = next((c.lower() for c in key if c.isupper()), "")
            args = [flag, "-" + short] if short else [flag]
        else:
            args = [key]
            if param is fn.args.vararg:
                kw.setdefault("nargs", "*")
            elif has_default:
                kw.setdefault("nargs", "?")
        yield declaration(args, kw, typ)


def typer_params(fn, read, scope):
    for param, default in signature(fn):
        annotation = param.annotation
        call = default if isinstance(default, ast.Call) else None
        if (
            isinstance(annotation, ast.Subscript)
            and name(annotation.value) == "Annotated"
            and isinstance(annotation.slice, ast.Tuple)
        ):
            annotation, *extra = annotation.slice.elts
            call = next(
                (
                    a
                    for a in extra
                    if isinstance(a, ast.Call) and name(a.func) in ("Option", "Argument")
                ),
                call,
            )
        kind = name(call.func) if call else ""
        kw = keyword_args(call, read) if call else {}
        options = call.args if call else []
        if call and call is default:
            default = options[0] if options else None
            options = options[1:]
        required = (
            default is None or isinstance(default, ast.Constant) and default.value is Ellipsis
        )
        kw.update(default=read(default), required=required)
        if isinstance(annotation, ast.Subscript) and name(annotation.value) == "Literal":
            kw["choices"] = read(annotation.slice)
        if kind == "Option" or (kind != "Argument" and not required):
            args = [
                a for item in options if isinstance((a := read(item)), str) and a.startswith("-")
            ]
            args = args or ["--" + param.arg.replace("_", "-")]
            if name(annotation) == "bool":
                kw["action"] = "store_true"
        else:
            args = [param.arg]
            if not required:
                kw["nargs"] = "?"
        yield declaration(args, kw, name(annotation), **scope)


def decorated_params(nodes, read, commands):
    """Read simple Click decorators and Typer function signatures in source order."""
    has_typer = any(
        isinstance(n, ast.ImportFrom)
        and n.module == "typer"
        or isinstance(n, ast.Import)
        and any(a.name == "typer" for a in n.names)
        for n in nodes
    )
    functions = []
    for fn in nodes:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        calls = [d for d in fn.decorator_list if isinstance(d, ast.Call)]
        params = [d for d in calls if name(d.func) in ("option", "argument")]
        cmd = next((d for d in calls if name(d.func) in ("command", "group", "callback")), None)
        if params or (has_typer and cmd):
            functions.append((fn, params, cmd))
    for fn, params, cmd in functions:
        scope = {}
        if (
            cmd
            and name(cmd.func) == "command"
            and (
                len(functions) > 1
                or isinstance(cmd.func, ast.Attribute)
                and name(cmd.func.value) not in ("click", "typer")
                and not has_typer
            )
        ):
            label = read(cmd.args[0]) if cmd.args else keyword_args(cmd, read).get("name")
            command = label if isinstance(label, str) else fn.name.replace("_", "-")
            commands[command] = ast.get_docstring(fn) or ""
            scope["command"] = command
        if params:
            for call in params:
                yield click_param(call, read, scope)
        elif has_typer:
            yield from typer_params(fn, read, scope)
