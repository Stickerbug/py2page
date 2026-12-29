"""Pandoc options, including the originally specified aliases and positions."""

from .filefields import choice, control, guest_file, literal, number, take

DOC_FORMATS = {
    "md": "markdown",
    "markdown": "markdown",
    "txt": "plain",
    "docx": "docx",
    "html": "html",
    "htm": "html",
    "rst": "rst",
    "odt": "odt",
    "tex": "latex",
}
READERS = {"markdown", "gfm", "html", "docx", "rst", "odt", "latex", "commonmark"}
WRITERS = READERS | {"plain", "html5"}


def document_fields(tokens, zh):
    flags = {
        "-f": "from",
        "--from": "from",
        "-r": "from",
        "--read": "from",
        "-t": "to",
        "-w": "to",
        "--to": "to",
        "--write": "to",
        "-o": "output",
        "--output": "output",
    }
    switches = {
        "--standalone": ("Standalone document", "独立文档"),
        "--toc": ("Table of contents", "生成目录"),
        "--number-sections": ("Number headings", "标题编号"),
        "--citeproc": ("Process citations", "处理引文"),
    }
    numbers = {
        "--toc-depth": ("Contents depth", "目录层级", 1, 6),
        "--columns": ("Column width", "每行字符数", 1, 10000),
        "--shift-heading-level-by": ("Shift headings by", "标题级别偏移", -5, 5),
    }
    aliases = {"-s": "--standalone", "-N": "--number-sections", "--table-of-contents": "--toc"}
    fields = []
    args = {}
    for_token = {}
    while tokens:
        token = tokens.pop(0)
        flag, eq, inline = token.partition("=")
        key = aliases.get(flag, flags.get(flag, flag))
        if key in args:
            raise ValueError(f"Repeated Pandoc option {key}")
        if flag in flags or flag in numbers or flag == "--wrap":
            value = inline if eq else take(tokens, flag)
            if not value or (eq and not flag.startswith("--")):
                raise ValueError(f"Use a separate value for {flag}")
            args[key] = value
            if flag in flags:
                fields.append(literal(token))
                if not eq:
                    fields.append(literal(value))
                continue
            if key == "--wrap":
                field = choice(
                    key, "换行方式" if zh else "Line wrapping", value, ["auto", "none", "preserve"]
                )
                field["join"] = bool(eq)
            else:
                en, cn, low, high = numbers[key]
                field = number(key, cn if zh else en, value, low, high, join=bool(eq))
        elif key in switches and not eq:
            args[key] = True
            field = control(key, switches[key][zh], True, "bool", flag=flag)
        elif token.startswith("-") or "source" in args:
            raise ValueError(f"Unsupported pandoc argument {token}")
        else:
            args["source"] = token
            fields.append(dict(kind="file", key="source"))
            continue
        fields.append(field)
        for_token[flag] = key[2:]
    if "source" not in args:
        raise ValueError("Add a document input such as notes.md")
    src = args["source"]
    fmt = args.get("to")
    out = args.get("output")
    if out is None:
        ext = {
            "gfm": "md",
            "markdown": "md",
            "commonmark": "md",
            "html5": "html",
            "plain": "txt",
            "latex": "tex",
        }.get(fmt, fmt or "html")
        out = "converted." + ext
    reader = args.get("from") or DOC_FORMATS.get(guest_file(src))
    if reader == "plain":
        reader = "markdown"
    writer = fmt or DOC_FORMATS.get(guest_file(out))
    if reader not in READERS or writer not in WRITERS:
        raise ValueError(
            "Unsupported document format. Use Markdown, Word, HTML, plain output, RST, ODT or LaTeX."
        )
    if DOC_FORMATS.get(guest_file(out)) != {
        "html5": "html",
        "gfm": "markdown",
        "commonmark": "markdown",
    }.get(writer, writer):
        raise ValueError("Match the output extension to the Pandoc format")
    if "--toc-depth" in args and "--toc" not in args:
        raise ValueError("--toc-depth needs --toc")
    if "--toc" in args and writer in {"html", "html5"} and "--standalone" not in args:
        raise ValueError("Use --standalone with --toc for an HTML document")
    for field in fields:
        key = field["key"]
        when = {}
        if key == "--toc-depth":
            when["--toc"] = True
        if key in ("--toc", "--toc-depth") and writer in {"html", "html5"}:
            when["--standalone"] = True
        if (
            key == "--columns"
            and "--wrap" in args
            and writer in {"plain", "markdown", "gfm", "commonmark", "rst"}
        ):
            if args["--wrap"] != "auto":
                raise ValueError("Use --wrap=auto with --columns for text output")
            when["--wrap"] = "auto"
        if when:
            field["when"] = when
        if len(for_token) > 3 and key in {
            "--number-sections",
            "--citeproc",
            "--shift-heading-level-by",
        }:
            field["advanced"] = True
            field["group"] = "文档结构" if zh else "Document structure"
    return src, out, fields, {"from": reader, "to": writer, "output-file": out}, for_token
