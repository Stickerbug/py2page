"""Trace simple published shell launchers to their actual Node entry points.

Shell syntax is never evaluated. Accept only exact argv forwarding in a
single command, or an adjacent command-per-file subcommand dispatcher.
"""

import json
import re
import shlex

SHELL = re.compile(r"^#!\s*/(?:usr/bin/env\s+|(?:usr/)?bin/)(?:ba)?sh(?:\s|$)")
KEY = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")
SCRIPT = r"(?:[\w-]+/)*[\w.-]+\.[cm]?js"


def body(path):
    if not path.is_file() or path.stat().st_size > 16384:
        return
    text = path.read_bytes().decode("utf8", "replace")
    if SHELL.match(text):
        return [
            line.strip()
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#") and line.strip() != "set -e"
        ]


def forwarded(lines):
    if lines and len(lines) == 1:
        return re.fullmatch(
            rf'exec\s+node\s+(?P<quote>"?)\$(?:\{{(?P<braced>[A-Za-z_]\w*)\}}|(?P<plain>[A-Za-z_]\w*))/(?P<script>{SCRIPT})(?P=quote)\s+(?:"\$@"|\$@)',
            lines[0],
            flags=re.ASCII,
        )


def file_runner(tree, meta, entries, records):
    """Use a published loader instead of the Node CLI's IPC/ESM bootstrap.

    Only the opt-in JS branch may call this. Never interpret a launcher flag
    as a script, or embed user filenames or argument strings in source.
    """
    if meta.get("name") != "tsx" or list(entries) != ["tsx"] or not records:
        return
    for record in records:
        args = shlex.split(record["command"])
        if (
            len(args) < 2
            or args[0] != "tsx"
            or args[1].startswith(("-", "/"))
            or not args[1].endswith((".ts", ".tsx", ".cts", ".js", ".cjs", ".jsx"))
        ):
            return
    target = meta.get("exports")
    for part in ("./cjs/api", "require", "default"):
        if not isinstance(target, dict):
            return
        target = target.get(part)
    if (
        not isinstance(target, str)
        or not re.fullmatch(r"\./(?:[\w-]+/)*[\w-]+\.cjs", target, re.ASCII)
        or not (tree.root / target).is_file()
    ):
        return
    script = "file-runner.cjs"
    if (tree.root / script).exists():
        return
    # Use the package's real require() hook, which invokes esbuild for every
    # imported TypeScript file. Keep arguments after the script untouched.
    tree.put(
        tree.root / script,
        (
            "const {require: load} = require(" + json.dumps(target) + ");\n"
            "const path = require('node:path');\n"
            "process.argv.splice(1, 1);\n"
            "const file = path.resolve(process.argv[1]);\n"
            "if (!file.startsWith('/work/')) throw Error('Choose a workspace file');\n"
            "process.argv[1] = file;\n"
            "load(file, __filename);\n"
        ).encode(),
    )
    entries["tsx"] = script
    return "tsx/cjs/api"


def dispatch(tree, command, entry, records):
    path = tree.root / entry
    lines = body(path)
    if lines is None:
        return entry, set()
    usage = "Shell launcher needs a direct Node entry or a supported JS subcommand example"
    if len(lines) == 1:
        plain = re.fullmatch(
            rf'exec\s+node\s+"\$\(dirname "\$0"\)/((?:\.\./)?{SCRIPT})"\s+"\$@"',
            lines[0],
            flags=re.ASCII,
        )
        if plain:
            target = (path.parent / plain[1]).resolve()
            if target.is_relative_to(tree.root.resolve()) and target.is_file():
                return target.relative_to(tree.root.resolve()).as_posix(), set()
    # The bin selects a sibling named "<command>-<verb>". Its root
    # variable must refer to the package directory, not the user's cwd.
    if (
        path.parent.parent != tree.root
        or 'command="$1"' not in lines
        or not any(f'command -v "{command}-$command"' in line for line in lines)
        or 'shift\nexec "$command_path" "$@"' not in "\n".join(lines)
        or not records
    ):
        raise ValueError(usage)
    verbs = {}
    for item in records:
        args = shlex.split(item["command"])
        if not args or args[0] != command:
            continue
        if len(args) < 2 or not KEY.fullmatch(args[1]):
            raise ValueError(usage)
        verb = args[1]
        match = forwarded(body(path.with_name(command + "-" + verb)))
        if not match:
            raise ValueError(usage)
        var = match["braced"] or match["plain"]
        target = (tree.root / match["script"]).resolve()
        if (
            'libexec_path="$(abs_dirname "$0")"' not in lines
            or f'export {var}="$(abs_dirname "$libexec_path")"' not in lines
            or not target.is_relative_to(tree.root.resolve())
            or not target.is_file()
        ):
            raise ValueError(usage)
        verbs[verb] = match["script"]
    if not verbs:
        raise ValueError(usage)
    # This finite table runs in the browser. Only known modules can be
    # entered. An uploaded filename can never become executable code here.
    script = ["switch (process.argv[2]) {"]
    for verb, source in verbs.items():
        script.append(
            f"case {json.dumps(verb)}: process.argv.splice(1,2,__dirname+{json.dumps('/' + source)}); require({json.dumps('./' + source)}); break;"
        )
    script.append("default: throw Error('Choose a bundled subcommand'); }")
    name = f"py2page-{command}-dispatcher.cjs"
    if (tree.root / name).exists():
        raise ValueError("Reserved command dispatcher path")
    tree.put(tree.root / name, "\n".join(script).encode())
    return name, set(verbs)
