"""Read one saved CLI help scope as data, without running the command.

Recognize common help columns, not a particular language or binary. An option
record is evidence of a declaration, never of browser execution capability.
"""

import re
import shlex

from . import BRAND
from .analyze import title
from .arguments import bind, label_tasks
from .catalog import SENSITIVE

ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\n]*\x07)")
FLAG = re.compile(r"--?(?:\[no-])?[\w?.][\w?.-]*", re.ASCII)
SECRET = re.compile(
    r"^--(?:env|header|user|pass|auth(?:entication)?|key|credentials?|authorization)$", re.I
)


def parse_row(signature, group, description):
    aliases = []
    negatives = []
    tail = ""
    stream = False
    for item in re.split(r",\s*(?=-)", signature):
        m = FLAG.match(item)
        if not m:
            return None
        suffix = item[m.end() :]
        if suffix and suffix[0] not in " =[:<":
            return None
        if suffix.startswith("[:") and "]" in suffix:
            suffix = suffix.partition("]")[2]
            stream = True
        alias = m.group()
        if "[no-]" in alias:
            negatives.append(alias.replace("[no-]", "no-"))
            alias = alias.replace("[no-]", "")
        aliases.append(alias)
        if suffix.strip():
            tail = suffix.strip()
    flag = next((a for a in aliases if a.startswith("--")), aliases[0])
    optional = tail.startswith("[") and tail.endswith("]")
    if optional:
        tail = tail[1:-1]
    join = tail[:1] if tail.startswith(("=", ":")) else None
    hint = tail.lstrip("=:")
    arity = int(bool(tail))
    if hint and re.fullmatch(r"[\w-]+(?: [\w-]+){1,3}", hint):
        arity = len(hint.split())
    if arity > 1 and any(w in hint.lower().split() for w in ("the", "or", "and", "to", "for")):
        return None
    opt = dict(
        flag=flag, aliases=aliases, group=group, label=title(flag), help=description, arity=arity
    )
    if arity:
        opt["hint"] = hint
        if join:
            opt["join"] = join
        if optional:
            opt["optional"] = True
        if hint.lower().strip("<>") in (
            "int",
            "uint",
            "uint16",
            "uint32",
            "int16",
            "int32",
            "int64",
            "uint64",
            "integer",
        ):
            opt["numeric"] = "int"
        if hint.lower().strip("<>") in ("float", "double", "number", "decimal"):
            opt["numeric"] = "float"
        if hint in ("strings", "list", "map"):
            opt["multiple"] = True
        if any(SENSITIVE.search(a) or SECRET.search(a) for a in aliases):
            opt["sensitive"] = True
    if stream:
        opt.update(specifier=True, multiple=True)
    if negatives:
        opt.update(negative=negatives, exclusive="switch:" + flag)
    return opt


def usage_patterns(text):
    """Read conservative positional signatures from named Usage sections.

    Keep only a literal verb, placeholders and a single optional input list.
    A bare filename in the examples below a usage block conveys no direction.
    """
    rows = []
    block = False
    for line in ANSI.sub("", text).splitlines():
        line = line.strip()
        marker, sep, rest = line.partition(":")
        if sep and marker.strip().lower() in {"usage", "synopsis"}:
            block = True
            line = rest.strip()
            if not line:
                continue
        elif not block:
            continue
        elif not line or line.endswith(":") or len(line) > 1024:
            block = False
            continue
        if len(rows) >= 32:
            return ()
        command, *parts = line.split()
        if not re.fullmatch(r"(?:\./)?[\w.+-]{1,128}", command):
            continue
        parts = [p for p in parts if p.lower() not in ("[options]", "[flags]", "[option]...")]
        rows.append((command.removeprefix("./"), parts))
    return rows


def usage_roles(patterns, command, operands):
    """Require agreement before hiding a verb or converting a file into output."""
    matches = set()
    for name, parts in patterns:
        if name != command or not parts:
            continue
        prefix = 0
        if re.fullmatch(r"[a-z][\w-]{0,62}", parts[0]):
            if not operands or parts[0] != operands[0]:
                continue
            prefix = 1
        args = parts[prefix:]
        if not args or any(p.startswith("-") for p in args):
            continue
        rest = len(operands) - prefix
        required = sum(not p.startswith("[") for p in args)
        if rest < required or (rest > len(args) and not any(p.endswith("...") for p in args)):
            continue
        last = args[-1].strip("<>").upper().replace("-", "_")
        destination = (
            last
            in {"OUTPUT", "OUT", "OUTFILE", "OUTPUT_FILE", "OUTPUT_PATH", "DEST", "DESTINATION"}
            and required == len(args)
            and rest > 1
            and all(
                re.fullmatch(r"(?:<[a-zA-Z][\w-]*>|[A-Z][A-Z0-9_-]*)(?:\.\.\.)?", a) for a in args
            )
        )
        matches.add((prefix, destination))
    return (
        {a for a, _ in matches} == {1},
        {b for _, b in matches} == {True},
    )


def listed_values(option):
    """A labelled list with its default is stronger evidence than commas in prose."""
    match = re.fullmatch(
        r"([\w -]{1,50}):\s*([\w.-]+(?:,\s*[\w.-]+){1,31})"
        r"""\s*\(default:\s*["']?([\w.-]+)["']?\)""",
        option["help"],
        re.I,
    )
    if not match:
        return []
    label = match[1].lower().split()
    noun = option["flag"].lstrip("-").split("-")[-1].lower()
    if not label or label[-1] not in (noun, "choices", "options", "values"):
        return []
    values = [item.strip() for item in match[2].split(",")]
    return values if match[3] in values and len(set(values)) == len(values) else []


def declarations(text):
    """Split a plain-text help scope. Keep track of unresolved duplicates."""
    text = ANSI.sub("", text).expandtabs(8)
    rows = {}
    seen = {}
    conflicts = set()
    synopsis = {}
    group = "Options"
    last = None
    # Some usage sheets put the long option in a second column, on its own
    # when there is no alias. Only accept a deep column seen in a paired row.
    columns = {
        m.start(1) - text.rfind("\n", 0, m.start(1)) - 1
        for m in re.finditer(r"^ {0,6}-\w [A-Z][^\n]{0,18}? {2,}(--\w)", text, re.M)
    }
    # Learn the long-option column from -q, --quiet rows (including
    # formats that indent long-only options by seven or more spaces).
    if not re.search(r"^ {0,6}--[\w?]", text, re.M):
        columns.update(
            m.start(1) - text.rfind("\n", 0, m.start(1)) - 1
            for m in re.finditer(r"^ {0,6}-[\w?.], +(--\w)", text, re.M)
        )
    for raw in text.splitlines():
        line = raw.strip()
        indent = len(raw) - len(raw.lstrip())
        if len(line) > 4096:
            last = None
            continue
        if (
            indent < 3
            and not line.startswith("-")
            and (
                line.endswith(":")
                or line.lower().endswith(" options")
                or (line.isupper() and " " not in line.strip("-"))
                or line.endswith(" FLAGS")
            )
            and 2 <= len(line) <= 80
        ):
            group = line.rstrip(":")
            last = None
            continue
        if line.lower().startswith("usage:"):
            for flag, hint in re.findall(r"(?<!\S)(--?\w+)\s+(\w+)(?=\])", line):
                synopsis[flag] = hint
            last = None
            continue
        if group.lower() in ("examples", "example", "getting help"):
            continue
        # Deep text can quote an option at the start of a wrapped sentence.
        # A declaration at that depth has either a column gap or no prose.
        continuation = indent > 6 and (
            indent not in columns or (" " in line and "  " not in line and ", -" not in line)
        )
        if not line.startswith("-") or continuation:
            if last and indent >= 6 and line and len(last["help"]) < 520:
                last["help"] = (last["help"] + " " + line).strip()[:720]
            continue
        # Aligned aliases can have arbitrary spacing after the comma. A
        # crowded message column can instead leave just one space after
        # a bracketed metavar (e.g. --color[=<when>] show colored diff).
        line = re.sub(r",\s+(?=--?\w)", ", ", line)
        parts = re.split(r"\s{2,}", line)
        signature = parts.pop(0)
        # urfave/cli repeats the whole declaration, aliases included, for
        # list flags. The bracketed copy does not add a new value or alias.
        first, sep, repeat = signature.partition(" [ ")
        if sep and repeat == first + " ]":
            signature = first
        if (
            parts
            and parts[0].startswith("--")
            and not signature.startswith("--")
            and FLAG.match(parts[0])
            and not signature.endswith(",")
        ):
            signature += ", " + parts.pop(0)
        if (
            parts
            and parts[0].startswith("<")
            and parts[0].endswith(">")
            and FLAG.fullmatch(signature)
        ):
            signature += " " + parts.pop(0)
            if parts and re.fullmatch(r"[A-Z.]{6,}", parts[0]):
                parts.pop(0)
        crowded = re.match(r"(.+[\]>]) ([a-z][a-z]+ .+)$", signature)
        prose = re.fullmatch(r"(--[\w-]+) ([a-z]+ [a-z]+ [a-z]+ .+)", signature)
        if match := crowded or prose:
            signature = match[1]
            parts.insert(0, match[2])
        opt = parse_row(signature, group, " ".join(parts))
        if not opt:
            last = None
            continue
        flag = opt["flag"]
        if flag in rows:
            other = rows[flag]
            if (other["arity"], other.get("join")) != (opt["arity"], opt.get("join")):
                conflicts.add(flag)
                if not other["arity"] and opt["arity"]:
                    other.update(
                        arity=opt["arity"], optional=True, join=opt.get("join"), hint=opt["hint"]
                    )
            last = None
            continue
        if flag in seen:
            conflicts.add(flag)
            continue
        for alias in opt["aliases"][:]:
            if alias in seen:
                conflicts.add(alias)
                opt["aliases"].remove(alias)
            else:
                seen[alias] = flag
        rows[flag] = last = opt
    for flag, hint in synopsis.items():
        if flag not in seen:
            rows[flag] = parse_row(flag + " " + hint, "Usage", "")
    for opt in list(rows.values()):
        for negative in opt.pop("negative", []):
            if negative not in rows and negative not in seen:
                rows[negative] = dict(
                    flag=negative,
                    aliases=[negative],
                    help="",
                    group=opt["group"],
                    label=title(negative),
                    arity=0,
                    exclusive=opt["exclusive"],
                )
        choices = re.search(r"\[possible values:\s*([^\]]+)\]", opt["help"], re.I)
        if choices:
            values = [s.strip() for s in choices[1].split(",")]
        else:
            match = re.search(
                r"[<{\[]([\w.-]+(?:\|[\w.-]+)+)[>}\]]", opt.get("hint", "") + " " + opt["help"]
            )
            values = match[1].split("|") if match else listed_values(opt)
        if (
            values
            and opt["arity"] == 1
            and not opt.get("sensitive")
            and all(re.fullmatch(r"[\w.-]+", v) for v in values)
        ):
            opt["suggestions"] = values
        if re.search(r"\b(multiple times|more than once|can be repeated)\b", opt["help"], re.I):
            opt["multiple"] = True
    return list(rows.values()), sorted(conflicts)


def combine(texts):
    """Only merge scopes explicitly supplied by the caller, in priority order."""
    options = []
    aliases = {}
    conflicts = set()
    for text in texts:
        rows, issues = declarations(text)
        conflicts.update(issues)
        for row in rows:
            known = next((aliases[s] for s in row["aliases"] if s in aliases), None)
            if known:
                if any(known.get(k) != row.get(k) for k in ("arity", "optional", "aliases")):
                    conflicts.add(row["flag"])
                continue
            options.append(row)
            for alias in row["aliases"]:
                aliases[alias] = row
    return options, sorted(conflicts)


def from_help(text, program, examples=(), language="en"):
    prefix = shlex.split(program or "")
    if not prefix or any(not re.fullmatch(r"[\w][\w.+-]*", p) for p in prefix):
        raise ValueError("Supply --program 'NAME [SUBCOMMAND ...]' without paths or options")
    options, duplicates = combine([text] if isinstance(text, str) else text)
    if not options:
        raise ValueError("No option declarations found. Save plain-text help for one command.")
    if len(options) > 4000:
        raise ValueError("Use a smaller help scope (up to 4000 options)")
    tasks = []
    for i, example in enumerate(examples or [program], 1):
        tokens = shlex.split(example)
        if tokens[: len(prefix)] != prefix:
            raise ValueError("Each example must start with the exact --program command")
        parts = bind(tokens[len(prefix) :], options)
        arg = 0
        for p in parts:
            if "value" in p:
                arg += 1
                p["label"] = ("输入 " if language == "zh" else "Argument ") + str(arg)
        tasks.append(dict(title=("任务 " if language == "zh" else "Task ") + str(i), parts=parts))
    label_tasks(tasks)
    return dict(
        schema=1,
        mode="command",
        brand=BRAND,
        language=language,
        title=" ".join(prefix),
        program=prefix,
        version="",
        video=False,
        options=options,
        tasks=tasks,
        inspection=dict(source="help", ambiguous=duplicates),
    )


def from_file(args):
    if args.script or args.package or not args.help_file or not args.program:
        raise ValueError("Use --help-file FILE with --program NAME only")
    texts = []
    total = 0
    for path in args.help_file:
        if path.is_symlink() or not path.is_file():
            raise ValueError("Supply regular UTF-8 help files")
        total += path.stat().st_size
        if total > 2 * 1024**2 or len(texts) >= 8:
            raise ValueError("Supply at most eight help files totaling up to 2 MiB")
        texts.append(path.read_text("utf8"))
    spec = from_help(texts, args.program, args.example, args.language)
    if args.notice:
        if (
            args.notice.is_symlink()
            or not args.notice.is_file()
            or args.notice.stat().st_size > 1024**2
        ):
            raise ValueError("Supply a regular UTF-8 license file up to 1 MiB")
        spec["license"] = args.notice.read_text("utf8")
    return spec
