"""Small local C/C++ commands. Read source as text, never run a build system."""

import re

from .project import C_SUFFIXES, Project, child_dirs, choose, read_source

# Keep offsets intact while matching declarations outside comments and literals.
TOKENS = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\\n])*\'', re.S)
MAIN = re.compile(r"\b(?:int|auto|signed|void|int32_t)\s+main\s*\([^;{}]*\)\s*(?:->\s*int\s*)?\{")
DEFINE = re.compile(r"[a-zA-Z_]\w*(?:=[\w.+-]+)?", re.ASCII)


def code(text):
    return TOKENS.sub(lambda m: " " * len(m[0]), text)


def candidates(root):
    """Shallow search only. Ignore dependencies, other commands and test harnesses."""
    folders = [root, root / "src", root / "tools", root / "examples", root / "cmd"]
    folders.extend(child_dirs(root / "cmd"))
    folders.extend(
        p for p in child_dirs(root) if any((p / (p.name + ext)).is_file() for ext in C_SUFFIXES)
    )
    count = 0
    for folder in dict.fromkeys(folders):
        if not folder.is_dir() or folder.is_symlink():
            continue
        for p in sorted(folder.iterdir()):
            if (
                p.suffix not in C_SUFFIXES
                or p.is_symlink()
                or not p.is_file()
                or p.name.startswith((".", "_", "test_"))
                or p.stem.endswith(("_test", "-test", "_unittest", "_benchmark", "_fuzzer"))
            ):
                continue
            count += 1
            if count > 256:
                raise ValueError(
                    "More than 256 C/C++ sources. Choose an entry file and --include its dependencies"
                )
            yield p


def select_sources(root, requested, hint):
    targets, helpers = {}, []
    for p in candidates(root):
        text = read_source(p)
        if MAIN.search(code(text)):
            name = p.stem
            if name == "main":
                name = root.name if p.parent in (root, root / "src") else p.parent.name
            targets.setdefault(name, []).append(p)
        elif text:
            helpers.append(p)
    if not targets:
        raise ValueError(
            "Expected a C/C++ main, Go command, go.mod or Cargo.toml. For Python, pass the entry .py file"
        )
    name = choose(targets, requested, hint, root.name)
    if len(targets[name]) > 1:
        raise ValueError(f"Multiple C/C++ entries named {name}. Pass the entry file directly")
    entry = targets[name][0]
    dirs = {root, root / "src"}
    if entry.parent.name not in ("examples", "tools", "cmd"):
        dirs.add(entry.parent)
    return name, entry, [p for p in helpers if p.parent in dirs]


def expand(includes):
    """A pattern is restricted to a single filename component in an explicit directory."""
    for item in includes:
        if "*" not in item.name:
            yield item
            continue
        if item.suffix not in C_SUFFIXES or "**" in item.name or item.parent.is_symlink():
            raise ValueError("Use a non-recursive --include pattern such as 'src/*.c'")
        matches = sorted(p for p in item.parent.glob(item.name) if not p.name.startswith("."))
        if not matches:
            raise ValueError(f"No C/C++ files matched --include {item}")
        yield from matches


def c_project(path, requested, hint, include, define):
    if not isinstance(define, (list, tuple)) or not all(
        isinstance(d, str) and DEFINE.fullmatch(d) for d in define
    ):
        raise ValueError(
            "Use --define NAME or --define NAME=VALUE with a simple identifier or number"
        )
    if path.is_dir():
        root = path
        name, entry, helpers = select_sources(root, requested, hint)
    else:
        if requested is not None:
            raise ValueError("Use --bin with a directory or --program to rename a command")
        root, name, entry, helpers = path.parent, path.stem, path, []
    sources, headers = [], []
    for file in expand(include):
        if file.is_symlink() or not file.exists():
            raise ValueError(f"Choose a local --include source or header directory: {file}")
        file = file.resolve()
        if file.is_dir():
            headers.append(file)
        elif file.is_file() and file.suffix in C_SUFFIXES:
            sources.append(file)
        else:
            raise ValueError("Use --include with a C/C++ source file or header search directory")
    sources = tuple(dict.fromkeys([entry, *(sources or helpers)]))
    if len(sources) > 256:
        raise ValueError("Choose at most 256 C/C++ sources or supply a prebuilt --wasm module")
    headers += [root, *(p.parent for p in sources)]
    if path.is_dir():
        headers += [root / "include", root / "src"]
    driver = "cc" if all(p.suffix == ".c" for p in sources) else "c++"
    dirs = tuple(p for p in dict.fromkeys(headers) if p.is_dir() and not p.is_symlink())
    return Project(
        driver, root, name, entry.relative_to(root).as_posix(), sources, dirs, tuple(define)
    )


# Literal getopt optstrings and conventional struct option initializers.
GETOPT = re.compile(r'\bgetopt(?:_long(?:_only)?)?\s*\(\s*\w+\s*,\s*\w+\s*,\s*"([-+:\w?]+)"')
LONG = re.compile(
    r"""{\s*"([\w-]+)"\s*,\s*(no_argument|required_argument|optional_argument|[012])\s*,"""
    r"""\s*(?:NULL|nullptr|0)\s*,\s*('[\w?]'|\w+)\s*}"""
)


def getopt_options(text, masked):
    from .helptext import parse_row

    short = {}
    for match in GETOPT.finditer(text):
        if masked.startswith("getopt", match.start()):
            for letter, colon in re.findall(r"([\w?])(:{0,2})", match[1]):
                short["-" + letter] = len(colon)
    if re.search(r"\bgetopt_long(?:_only)?\s*\(", masked):
        for match in LONG.finditer(text):
            if masked[match.start()] != "{":
                continue
            name, mode, value = match.groups()
            flag = "--" + name
            alias = "-" + value.strip("'")
            arity = {"no_argument": 0, "required_argument": 1, "optional_argument": 2}.get(mode)
            if arity is None:
                arity = int(mode)
            if value.startswith("'") and short.get(alias) == arity:
                flag = alias + ", " + flag
                del short[alias]
            yield parse_row(flag + ("", " VALUE", "[=VALUE]")[arity], "Options", "")
    for flag, arity in short.items():
        yield parse_row(flag + ("", " VALUE", "[VALUE]")[arity], "Options", "")


def literal_help(text):
    """Read adjacent string literals as a single usage block, never expand macros."""
    from .helptext import declarations

    escapes = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}
    lines = []
    for match in TOKENS.finditer(text):
        if not match[0].startswith('"'):
            continue
        literal = re.sub(r'\\([nrt"\\])', lambda m: escapes[m[1]], match[0][1:-1])
        if "\n" in literal or literal.lstrip().startswith("-") or literal.endswith(":"):
            lines.append(literal.rstrip("\n"))
    if not lines:
        return []
    help_text = "\n".join(lines)
    if not re.search(r"(?im)^\s*(?:usage\s*:|[\w -]*options\s*:)", help_text):
        return []
    # Crowded help columns sometimes leave a single space before the description.
    help_text = re.sub(r"(?m)^([ ]{0,7}--[\w-]+(?:=[A-Z_]+)?) (?=[A-Z][a-z]+ )", r"\1  ", help_text)
    options, conflicts = declarations(help_text)
    return [opt for opt in options if opt["flag"] not in conflicts]


def c_options(text, masked):
    """Prefer getopt for arity and public usage text for labels and headings."""
    options = literal_help(text)
    aliases = {name: opt for opt in options for name in opt["aliases"]}
    for item in getopt_options(text, masked):
        opt = next((aliases[a] for a in item["aliases"] if a in aliases), None)
        if opt is None:
            options.append(item)
            continue
        if len(item["aliases"]) > 1:
            opt.update(aliases=item["aliases"], flag=item["flag"])
        if item["arity"] != opt["arity"] or item.get("optional"):
            for key in ("arity", "optional", "join", "hint", "numeric"):
                opt.pop(key, None)
                if key in item:
                    opt[key] = item[key]
        if item.get("sensitive"):
            opt["sensitive"] = True
    # A family of feature switches can use a shared -f prefix. Only strip it
    # for a known UI label and never alter the actual option spelling.
    if sum(o["flag"].startswith("--f") for o in options) >= 4:
        from .tasks import WORDS

        for opt in options:
            if opt["flag"].startswith("--f") and opt["flag"][3:] in WORDS:
                opt["concept"] = opt["flag"][3:]
    return options


def write_slots(text, masked):
    """Only fixed argv indices passed to common output APIs. Never guess from the suffix."""
    found = set()
    for match in re.finditer(r"\bargv\s*\[\s*([1-9]\d?)\s*\]", masked):
        before = masked[max(0, match.start() - 100) : match.start()]
        if (
            re.search(r"\bfopen\s*\(\s*$", before)
            and re.match(r'\s*,\s*"[wa]', text[match.end() : match.end() + 30])
            or re.search(
                r"\b(?:(?:\w+_)?save_file\s*\([^()\n;]*|(?:\w+_write(?:_\w+)?|write_file)\s*\(\s*)$",
                before,
            )
            or re.search(
                r"\b(?:out|output|dest)(?:_?(?:file|path|name|filename))?\s*=\s*$", before, re.I
            )
        ):
            found.add(int(match[1]))
    return found


def inspect_c(project):
    text = read_source(project.sources[0])
    masked = code(text)
    warnings = []
    if not text:
        warnings.append("Entry unavailable or over 2 MiB. Use examples or --help-file.")
    if re.search(r"\b(?:fork|exec\w*|popen|system)\s*\(", masked):
        warnings.append("Browser WASI does not launch external programs.")
    if re.search(r"\b(?:chown|chmod|symlink|mmap|socket|pthread_create)\s*\(", masked):
        warnings.append(
            "Check OS calls for ownership, memory mapping, sockets or threads. WASI support is limited."
        )
    if re.search(r"\bclock\s*\(", masked):
        warnings.append("WASI emulates clock() with elapsed time, not process CPU time.")
    return c_options(text, masked), warnings, write_slots(text, masked)
