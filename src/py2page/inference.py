"""Interpret example commands without importing the program or running its help.

Help determines option arity when supplied. Otherwise use the *set* of examples
to distinguish switches from value options. Keep form order independent of argv.
"""

import re
import shlex
from pathlib import PurePosixPath

from .analyze import INPUT, NUMBER, OUTPUT, is_option, resolve_fields, safe_path, title
from .arguments import bind
from .catalog import SENSITIVE
from .helptext import SECRET
from .presentation import FORMATS

# A dotted query (.items, .a.b or .[] | .name) is not a file. Avoid treating
# URLs, expressions and version numbers as host paths.
FILENAME = re.compile(r"[\w][\w .+-]*\.[A-Za-z][\w]{0,9}")

FORMAT_KEYS = {"format", "output-format", "out-format", "to"}
QUERY = re.compile(r"^(?:[.$\[]|map\(|select\()")
SUBCOMMANDS = frozenset(
    "build check convert encode decode extract export format generate inspect list "
    "merge pack print query render run show sort split validate view".split()
)


def filename(value, samples):
    leaf = PurePosixPath(value).name
    return (
        bool(value)
        and not value.removeprefix("./").startswith((".", "-", "/"))
        and (leaf in samples or bool(FILENAME.fullmatch(leaf)))
        and not any(c in value for c in r":\*?[]|")
    )


def tokenize(command, example):
    if not isinstance(example, str):
        raise ValueError("Use a command string")
    tokens = shlex.split(example)
    if not tokens or tokens[0] != command:
        raise ValueError(f"Start each example with {command}")
    if any("\0" in v or v in ("|", "||", "&&", ">", ">>", "<", ";") for v in tokens):
        raise ValueError("Use one command without shell pipes or redirection")
    return tokens[1:]


def declared_cluster(token, known):
    """Leave clusters and attached values to bind() if every flag is declared."""
    if (
        len(token) < 3
        or token.startswith("--")
        or any(len(a) > 2 and not a.startswith("--") for a in known)
    ):
        return False
    for letter in token[1:]:
        option = known.get("-" + letter)
        if not option:
            return False
        if option["arity"]:
            return True
    return True


def _options(argv, switches, samples, known, paths):
    """Guess only spellings actually present. Never manufacture short aliases."""
    found = {}
    qualifiers = set()
    for word in argv:
        if word == "--":
            break
        if word.startswith("--"):
            option = word.partition("=")[0].lstrip("-").replace("-", "_")
            if option.endswith(("_output_path", "_output_file")):
                qualifiers.add(option.rsplit("_", 2)[0])
    for i, token in enumerate(argv):
        if token == "--":
            break
        if not is_option(token, {}):
            continue
        flag, eq, joined = token.partition("=")
        # Saxon-style single-dash paths use a colon instead of a separate
        # operand. Do not split stream selectors (-c:v), URLs or known aliases.
        base, colon, value = token.partition(":")
        if (
            colon
            and not eq
            and re.fullmatch(r"-[A-Za-z][\w-]*", base)
            and filename(value, samples)
            and flag not in known
            and base not in known
        ):
            if SENSITIVE.search(base) or SECRET.fullmatch(base):
                raise ValueError("Do not put sensitive options in examples")
            if base in found and found[base].get("join") != ":":
                raise ValueError(f"Ambiguous option {base}. Supply --help-file")
            found[base] = dict(
                flag=base,
                aliases=[base],
                arity=1,
                label=title(base),
                help="",
                join=":",
                hint="file",
            )
            continue
        if flag in known or declared_cluster(token, known):
            continue
        if not re.fullmatch(r"--?[\w?.][\w.:-]*", flag):
            raise ValueError("Supply --help-file for non-standard options")
        following = argv[i + 1] if i + 1 < len(argv) else None
        # Source analysers and tokenizers count lexical tokens. Exempt
        # only an explicit numeric bound, never an access token or file.
        count = flag in ("--min-tokens", "--max-tokens") and re.fullmatch(
            r"[0-9]{1,9}", joined if eq else (following or "")
        )
        if not count and (SENSITIVE.search(flag) or SECRET.fullmatch(flag)):
            raise ValueError("Do not put sensitive options in examples")
        name = flag.lstrip("-").replace("-", "_")
        takes_path = (
            flag in paths
            or name in INPUT | OUTPUT | {"i", "in", "from_file"}
            or name.endswith(("_file", "_path"))
        )
        if name in ("config", "schema", "template", "config_file") and following:
            takes_path |= filename(following, samples)
        # A short flag before a filename can also be a standalone switch.
        # Require an additional operand (or an explicit equals sign) and
        # evidence from supplied samples before joining the two.
        operand = joined if eq else following
        supplied = operand and operand.removeprefix("./") in samples
        named_file = (
            flag in ("-c", "-f")
            and supplied
            and filename(operand, {})
            and (
                eq
                or flag == "-c"
                and any(other in samples and other != operand for other in argv)
                or flag == "-f"
                and any(not is_option(v, {}) for v in argv[i + 2 :] + argv[:i])
            )
        )
        # A path can be qualified by its format, e.g. --js input.js
        # --js_output_file bundle.js. A supplied file is never an inferred destination.
        paired = supplied and name in qualifiers
        if paired or (
            flag == "--project" and supplied and operand.lower().endswith((".json", ".toml"))
        ):
            named_file = True
        takes_path |= bool(named_file) or bool(
            operand
            and name.endswith(("_directory", "_dir"))
            and operand.removeprefix("./").removesuffix("/") in samples
        )
        # Some exporters use --FORMAT output.FORMAT next to a distinct
        # input. A bare switch or a supplied sample still wins.
        destination = (
            not eq
            and name in FORMATS
            and following is not None
            and following not in samples
            and filename(following, samples)
            and PurePosixPath(following).suffix.lower() == "." + name
            and any(value in samples for value in argv)
        )
        destination |= bool(
            name.endswith(("_output_file", "_output_path"))
            and not supplied
            and operand
            and filename(operand, {})
        )
        takes_path |= destination
        arity = int(
            bool(eq)
            or (
                following is not None
                and flag not in switches
                and not flag.startswith("--no-")
                and not is_option(following, {})
                and (
                    takes_path
                    or not filename(following, samples)
                    and following not in (".", "@files")
                    and not following.endswith("/")
                    and not (
                        QUERY.match(following)
                        and not NUMBER.fullmatch(following)
                        and name not in ("query", "filter", "expr", "expression", "e")
                    )
                )
            )
        )
        if flag in found and found[flag]["arity"] != arity:
            raise ValueError(f"Ambiguous option {flag}. Supply --help-file")
        found[flag] = dict(flag=flag, aliases=[flag], arity=arity, label=title(flag), help="")
        if arity and named_file:
            found[flag]["hint"] = "file"
        if count or (
            flag
            in (
                "--min-lines",
                "--max-lines",
                "--min-words",
                "--max-words",
                "--max-workers",
                "--max-depth",
                "--limit",
                "--count",
                "--jobs",
                "--threads",
            )
            and re.fullmatch(r"[0-9]{1,9}", operand or "")
        ):
            found[flag].update(numeric="int", hint="uint")
        if arity and destination:
            found[flag]["destination"] = True
    return list(found.values())


def _count_option(opt):
    """Distinguish a tokenizer's numeric bounds from credential fields."""
    aliases = opt["aliases"]
    counters = {"--min-tokens", "--max-tokens"}
    if (
        opt.get("sensitive")
        and opt["arity"] == 1
        and counters.intersection(aliases)
        and all(a in counters or len(a) == 2 for a in aliases)
    ):
        return dict(opt, sensitive=False, numeric="int", hint="uint", token_count=True)
    return opt


def bindings(command, examples, options, samples, strict, warnings, paths=()):
    options = [_count_option(option) for option in options]
    rows = [tokenize(command, item["command"]) for item in examples]
    # A bare spelling at the end of another example is strong evidence of a switch.
    switches = set()
    for row in rows:
        for i, token in enumerate(row):
            if token == "--":
                break
            if (
                is_option(token, {})
                and "=" not in token
                and (i == len(row) - 1 or is_option(row[i + 1], {}))
            ):
                switches.add(token)
    known = {alias: option for option in options for alias in option["aliases"]}
    warned = False
    for i, row in enumerate(rows, 1):
        try:
            inferred = [] if strict else _options(row, switches, samples, known, paths)
            # With an explicit format, an existing input and a distinct
            # destination, an undeclared --file is usually the export path.
            # Never supersede help, a sample, or a known file switch.
            if "--format" in row and "--file" in row and "--file" not in known:
                index = row.index("--file")
                if (
                    index + 1 < len(row)
                    and filename(row[index + 1], samples)
                    and row[index + 1] not in samples
                    and any(x in samples for x in row[:index])
                ):
                    for option in inferred:
                        if option["flag"] == "--file":
                            option["destination"] = True
                            warnings.append(
                                "Inferred --file as the output. Set its field kind to file for a second input."
                            )
            declared = [*options, *inferred]
            if inferred and not warned:
                warned = True
                warnings.append(
                    "Inferred option arity from examples. Check the form or supply --help-file for exact declarations."
                )
            yield bind(row, declared), {o["flag"]: o for o in declared}
        except ValueError as exc:
            raise ValueError(f"Example {i}: {exc}") from exc


def flag_parts(part, opt, *, folder=False):
    """Project one bound option into fields, including its actual join syntax."""
    flag = part["spelling"]
    if opt.get("token_count") and not all(re.fullmatch(r"[0-9]{1,9}", x) for x in part["values"]):
        raise ValueError("Choose non-sensitive options for browser apps")
    if opt.get("sensitive") or part.get("redacted"):
        raise ValueError("Choose non-sensitive options for browser apps")
    canonical = opt["flag"]
    name = canonical.lstrip("-").replace("-", "_")
    desc = opt.get("help", "")
    hint = opt.get("hint", "").strip("<>").lower()
    dec = dict(key=name, flag=canonical, help=desc, type=opt.get("numeric", ""))
    if opt.get("group", "").lower() not in (
        "flags",
        "options",
        "command options",
        "global flags",
        "global options",
        "",
    ):
        dec["group"] = opt["group"]
    if opt.get("exclusive"):
        dec.update(exclusive=opt["exclusive"], mustChoose=False)
    # Prefer descriptive help for a single-letter Go flag without a long alias.
    if len(canonical) == 2 and desc:
        short = re.split(r"[.,;(\n]", desc, maxsplit=1)[0].strip()
        if 2 <= len(short) <= 32:
            dec["key"] = short
            if desc == short:
                dec["help"] = ""
    base = dict(key=flag, flag=flag, longFlag=canonical, dec=dec)
    if opt.get("concept"):
        base["concept"] = opt["concept"]
        dec["key"] = opt["concept"]
    if len(canonical) == 2 and dec["key"] != name:
        base["concept"] = dec["key"].lower().replace(" ", "-")
    if hint in ("uint", "uint16", "uint32", "uint64"):
        base["min"] = 0
    if part.get("cluster"):
        base["cluster"] = part["cluster"]
    values = part["values"]
    if not values:
        yield dict(**base, kind="bool", value=True)
        return
    for j, value in enumerate(values):
        sub = base if not j else dict(key=f"{flag}:{j + 1}", dec=dict(key=f"{name} {j + 1}"))
        sub["value"] = value
        if not j:
            if part["join"] == "=":
                sub["join"] = True
            elif part["join"] == "":
                sub["attached"] = True
            elif part["join"] == ":":
                sub["join"] = ":"
        k = name if not j else ""
        if folder and (k in OUTPUT or opt.get("destination")) and k != "o":
            sub["kind"] = "output"
        elif folder:
            # A search pattern or glob can look exactly like a filename.
            sub["kind"] = "number" if opt.get("numeric") and NUMBER.fullmatch(value) else "text"
        elif value == "-" or (
            value in (".", "./")
            and (
                k in INPUT | OUTPUT | {"cwd", "dir", "directory", "base", "path"}
                or hint in ("path", "dir")
            )
        ):
            sub["kind"] = "literal"
        elif (
            k == "o" and value.lower() in FORMATS and not re.search(r"\b(file|path)\b", desc, re.I)
        ):
            sub["longFlag"] = "--output-format"
            sub["dec"]["key"] = "output_format"
            sub["kind"] = "text"
        elif k.replace("_", "-") in {"stdin-filepath", "stdin-filename", "assume-filename"} or (
            k in {"filename", "file", "filepath", "path"}
            and re.search(
                r"\b(?:when|if|while|for)\s+(?:reading\s+)?(?:from\s+)?(?:stdin|standard input)\b",
                desc,
                re.I,
            )
        ):
            # A virtual source name selects a parser or labels diagnostics. Most
            # compilers and linters expect the actual bytes on standard input.
            sub.update(kind="text", advanced=True, stdinName=True)
        elif k.replace("_", "-") in FORMAT_KEYS:
            if value in opt.get("suggestions", []):
                sub.update(kind="select")
                sub["dec"]["choices"] = opt["suggestions"]
            else:
                sub.update(kind="text")
        elif (
            k in OUTPUT
            or opt.get("destination")
            or (
                not j
                and re.search(r"\b(?:output|out|destination) (?:file|path)\b", desc, re.I)
                and hint in ("path", "file", "string")
            )
        ):
            sub["kind"] = "output"
        elif (
            k in INPUT
            or (k in ("config", "schema", "template") and filename(value, {}))
            or k.endswith(("_file", "_path"))
            or hint in ("file", "filename", "path")
            or k in ("i", "in")
            and filename(value, {})
        ):
            sub["kind"] = "file"
        elif opt.get("suggestions") and value in opt["suggestions"]:
            sub["kind"] = "select"
            sub["dec"]["choices"] = opt["suggestions"]
        elif opt.get("numeric") and not NUMBER.fullmatch(value):
            sub["kind"] = "text"
        yield sub


def add_switches(tasks, options, overrides, warnings):
    """Offer documented switches, off by default, without changing the example argv."""
    seen = {f.get("longFlag", f["key"]) for task in tasks for f in task["fields"]}
    parts = []
    for option in options:
        flag = option["flag"]
        if (
            option["arity"]
            or not (option.get("help") or option.get("declared"))
            or not flag.startswith("--")
            or flag in ("--help", "--version", "--completion", "--help-all")
            or option.get("sensitive")
            or option.get("explicitOnly")
            or option.get("exclusive")
            or any(
                a in seen or SENSITIVE.search(a) or SECRET.fullmatch(a) for a in option["aliases"]
            )
        ):
            continue
        seen.update(option["aliases"])
        part = next(flag_parts(dict(spelling=flag, values=[]), option))
        part.update(value=False, extra=True)
        parts.append(part)
        if len(parts) >= 80:
            warnings.append(
                "Showing at most 80 additional switches. Put other options in the examples."
            )
            break
    if not parts:
        warnings.append("No additional documented switches found. Try --help-file.")
        return
    for task in tasks:
        fields = task["fields"]
        # Keep the first positional and the -- separator after the extra switches.
        index = next(
            (i for i, f in enumerate(fields) if not f.get("flag") and not f.get("command")),
            len(fields),
        )
        extra = resolve_fields(
            [dict(p) for p in parts], {}, overrides, explicit=False, local=True, multiple=True
        )
        fields[index:index] = extra


def positional(value, index, samples, zh, *, command=False, folder=False):
    key = f"arg{index}"
    base = dict(key=key, value=value)
    if command:
        return dict(**base, kind="literal", command=value)
    if value == "-":
        return dict(**base, kind="literal")
    if folder:
        return dict(**base, kind="text")
    if (
        value.startswith(("../", "/")) or re.match(r"^[A-Za-z]:[\\/]", value)
    ) and FILENAME.fullmatch(re.split(r"[\\/]", value)[-1]):
        raise ValueError("Use a relative example filename, without a host path")
    if filename(value, samples):
        safe_path(value.removeprefix("./"))
        return dict(**base, kind="file")
    if value and (QUERY.search(value) or " | " in value) and not NUMBER.fullmatch(value):
        return dict(
            **base, kind="text", concept="query", dec=dict(key="查询表达式" if zh else "Query")
        )
    if NUMBER.fullmatch(value) or re.fullmatch("#[a-fA-F0-9]{6}", value):
        return base
    return dict(**base, kind="textarea" if "\n" in value else "text")


def output_format(field):
    """Recognize explicit output-format requests. Keep filenames out of format lists."""
    name = field.get("longFlag", field.get("flag", "")).lstrip("-").replace("_", "-")
    if field["kind"] == "bool":
        fmt = name.removeprefix("to-").removesuffix("-output")
    elif name in FORMAT_KEYS and field["kind"] in ("text", "select"):
        fmt = str(field["value"]).lower()
    else:
        return None
    return fmt if fmt in FORMATS else None
