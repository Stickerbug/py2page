"""Local WASI Preview 1 commands with streams and an ephemeral filesystem."""

import hashlib
import re
from pathlib import PurePosixPath

from . import BRAND
from .analyze import INPUT, OUTPUT, resolve_fields, safe_path, title
from .build import ROOT, Prepared
from .helptext import declarations, usage_patterns, usage_roles
from .inference import (
    FORMATS,
    SUBCOMMANDS,
    add_switches,
    bindings,
    filename,
    flag_parts,
    output_format,
    positional,
)
from .presentation import describe
from .sample_tree import PRIVATE, public_samples
from .tasks import WORDS, editable_files, hidden, key, organize

SHIM_DIGEST = "0f65d08e29a8a9903f747b5bd8ef58cafc1766e6ff3106765f6af5f264155251"


def wasi_shim():
    shim = (ROOT / "vendor" / "browser-wasi-0.4.2.js").read_bytes()
    if hashlib.sha256(shim).hexdigest() != SHIM_DIGEST:
        raise ValueError("WASI host checksum mismatch")
    return shim


def read(path, limit):
    if (
        not path.is_file()
        or path.is_symlink()
        or path.name.startswith(".")
        or path.stat().st_size > limit * 1024 * 1024
    ):
        raise ValueError(f"Use a regular, non-hidden file up to {limit} MiB for {path.name}")
    return path.read_bytes()


def mount(value):
    """Resolve a guest path without looking it up on the build machine."""
    if not isinstance(value, str):
        raise ValueError("Use a relative WASI folder name")
    if value in (".", "./", "@files"):
        return ""
    path = value.removeprefix("./").removesuffix("/")
    if not re.fullmatch(r"[\w][\w. /-]*", path):
        raise ValueError("Use a relative WASI folder like 'src/' or '.'")
    return safe_path(path)


def folder_input(value, zh):
    return dict(
        kind="folder",
        key="folder",
        label="文件" if zh else "Files",
        value=value,
        mount=mount(value),
        expand=value == "@files",
        priority=0,
    )


def directory_option(part, opt, directory, sample_dirs):
    """A path can be a value of --src=pages as well as a positional operand."""
    if len(part["values"]) != 1:
        return False
    value = part["values"][0]
    name = opt["flag"].lstrip("-").replace("-", "_")
    if name in OUTPUT or opt.get("destination"):
        return False
    if directory is not None:
        return value == directory
    if value.removeprefix("./").removesuffix("/") in sample_dirs:
        return True
    if not value.endswith("/") or "://" in value:
        return False
    return name in INPUT | {"cwd", "dir", "directory", "input_dir", "source", "source_dir"}


def _names_conversion(command, source, destination):
    first, last = (PurePosixPath(p).suffix.lower()[1:] for p in (source, destination))
    return (
        first != last
        and {first, last} <= FORMATS
        and command.lower() in {first + sep + last for sep in ("-", "2", "-to-", "_to_")}
    )


def fields_for(bound, lookup, cfg, samples, overrides, zh):
    """Resolve file slots before visual sorting, retaining individual argv tokens."""
    directory = cfg.get("directory")
    sample_dirs = {p.name for p in cfg.get("sample", []) if p.is_dir()}
    values = [p["value"] for p in bound if "value" in p]
    verb, destination = usage_roles(cfg.get("_usage", ()), cfg.get("_command", ""), values)
    # A dot next to an explicit filename is often a query, not a directory.
    named = any(filename(v, samples) for v in values)
    folders = [
        v
        for v in values
        if v == directory
        or v == "@files"
        or (directory is None and v.removeprefix("./").removesuffix("/") in sample_dirs)
        or (directory is None and (v == "." and not named or v.endswith("/") and "://" not in v))
    ]
    options = [
        p
        for p in bound
        if "flag" in p and directory_option(p, lookup[p["flag"]], directory, sample_dirs)
    ]
    if len(folders) + len(options) > 1:
        raise ValueError("Use one input folder or @files per example")
    folder = folders[0] if folders else options[0]["values"][0] if options else directory
    if options and folder == "@files":
        raise ValueError("Use @files as a positional placeholder")
    parts = []
    pos = 0
    for part in bound:
        if "flag" in part:
            option = lookup[part["flag"]]
            for field in flag_parts(part, option, folder=folder is not None):
                if options and part is options[0]:
                    # Keep the token and its exact join operator in argv. The
                    # folder widget mounts data but contributes no extra token.
                    if field["key"] in overrides:
                        raise ValueError("A directory option cannot be changed by a field override")
                    field["kind"] = "literal"
                parts.append(field)
        elif "literal" in part:
            parts.append(dict(kind="literal", value=part["literal"], key="--"))
        elif part["value"] == folder:
            parts.append(dict(kind="literal", key="folder", value=folder))
        else:
            pos += 1
            value = part["value"]
            subcommand = pos == 1 and (
                (verb and value not in samples)
                or value in cfg.get("_subcommands", ())
                or len(values) > 1
                and value in SUBCOMMANDS
                and value not in samples
            )
            # Keep an action following a known command out of the text inputs.
            nested = (
                pos == 2
                and len(values) > 2
                and values[0] in cfg.get("_subcommands", ())
                and value in {"add", "get", "list", "set", "show", "delete", "remove", "view"}
                and value not in samples
                and "arg2" not in overrides
            )
            field = positional(
                value, pos, samples, zh, command=subcommand or nested, folder=folder is not None
            )
            if (
                field.get("kind") == "file"
                and len(values) >= 3
                and pos == 3
                and values[0] in ("get", "set", "query")
                and parts
                and parts[0].get("command") == values[0]
                and values[1] in samples
                and values[1].lower().endswith((".json", ".json5", ".yaml", ".yml", ".toml"))
                and value not in samples
                and re.fullmatch(r"[A-Za-z_]\w*(?:\.\w+)+", value)
            ):
                field.update(
                    kind="text", concept="query", dec={"key": "键路径" if zh else "Key path"}
                )
            # With exactly two filenames, accept an unsupplied same-stem
            # destination only if the command itself describes that conversion.
            if (
                field.get("kind") == "file"
                and pos == len(values) == 2
                and PurePosixPath(value).name not in samples
                and values[0] in samples
                and PurePosixPath(values[0]).stem == PurePosixPath(value).stem
                and not any(p.get("kind") == "output" for p in parts)
                and _names_conversion(cfg.get("_command", ""), values[0], value)
            ):
                field["kind"] = "output"
            # argv[n] and positional n only coincide for plain positional examples.
            if (
                field.get("kind") == "file"
                and (
                    destination
                    and pos == len(values)
                    or pos in cfg.get("_output_slots", ())
                    and (len(values) == len(bound) or "npm" in cfg)
                    or pos in cfg.get("_written_args", ())
                    and len(values) == len(bound)
                )
                and PurePosixPath(value).name not in samples
            ):
                field["kind"] = "output"
            parts.append(field)

    fields = resolve_fields(
        parts,
        samples if folder is None else {},
        overrides,
        explicit=True,
        local=True,
        multiple=True,
    )
    if any(f.get("command") == "get" for f in fields):
        for field in fields:
            if (
                field["kind"] == "text"
                and field["key"].startswith("arg")
                and field["key"] not in overrides
            ):
                index = int(field["key"][3:]) - values.index("get") - 1
                if index > 0:
                    field["label"] = ("字段 " if zh else "Property ") + str(index)
                    field["suggest"] = "properties"
    if folder is not None:
        if "folder" in overrides or any(f["kind"] == "file" for f in fields):
            raise ValueError("Use named files or a folder in one task")
        if folders:
            index = next(i for i, f in enumerate(fields) if f["key"] == "folder")
            fields[index] = folder_input(folder, zh)
        elif options:
            fields.insert(0, dict(folder_input(folder, zh), implicit=True))
        else:
            fields.append(folder_input(folder, zh))
    paths = set()
    several = sum(f["kind"] == "file" for f in fields) > 1
    for f in fields:
        if f["kind"] == "file":
            path = f.get("path")
            if not path or path.startswith(("-", ".")) or path in paths:
                raise ValueError("Use distinct relative input filenames")
            paths.add(path)
            if f["value"].startswith("./"):
                f["relative"] = True
        if f["kind"] in ("literal", "output", "folder"):
            continue
        if f.get("longFlag") and len(f["longFlag"]) == 2 and len(f["label"]) == 1:
            f["label"] = f["flag"]
        if f["key"].startswith("arg") and f["kind"] == "text" and f["label"] == title(f["key"]):
            f["label"] = (
                ("输入文本" if zh else "Input text")
                if pos == 1
                else (("输入 " if zh else "Argument ") + f["key"][3:])
            )
        if f["kind"] == "file" and several:
            if not f.get("customLabel"):
                f["label"] = ("输入文件" if zh else "Input") + " · " + f["path"]

    return fields


def examples_for(cfg, examples, command):
    if "examples" in cfg:
        if "example" in cfg:
            raise ValueError("Choose example or examples, not both")
        examples = cfg["examples"]
    if not isinstance(examples, (list, tuple)) or len(examples) > 64:
        raise ValueError("Supply up to 64 examples")
    result = []
    for item in examples or [command]:
        if isinstance(item, str):
            item = {"command": item}
        if (
            not isinstance(item, dict)
            or item.keys() - {"name", "command", "stdout"}
            or not isinstance(item.get("command"), str)
            or not isinstance(item.get("name", ""), str)
            or not isinstance(item.get("stdout", ""), str)
        ):
            raise ValueError("Each example needs a command and optional name or stdout")
        result.append(item)
    return result


def plan_tasks(cfg, examples, command, options, warnings):
    language = cfg.get("language", "en")
    zh = language == "zh"
    overrides = cfg.get("fields", {})
    if not isinstance(overrides, dict):
        raise ValueError("Expected a fields table")
    samples = {p.name for p in cfg.get("sample", [])}
    items = examples_for(cfg, examples, command)
    paths = {
        key
        for key, field in overrides.items()
        if isinstance(field, dict) and field.get("kind") in ("output", "file")
    }
    cfg = dict(cfg, _command=command)
    groups = bindings(
        command, items, options, samples, "help_file" in cfg or "tool" in cfg, warnings, paths
    )
    tasks = []
    for i, ((bound, lookup), item) in enumerate(zip(groups, items, strict=True), 1):
        try:
            fields = fields_for(bound, lookup, cfg, samples, overrides, zh)
        except ValueError as exc:
            raise ValueError(f"Example {i}: {exc}") from exc
        stdout = item.get("stdout", cfg.get("stdout"))
        if not stdout:
            formats = [(f, fmt) for f in fields if (fmt := output_format(f))]
            if len(formats) == 1:
                f, fmt = formats[0]
                stdout = "output." + fmt
                f["stdoutFormat"] = sorted(FORMATS)
        tasks.append(
            dict(
                id=f"task-{i}",
                title=item.get("name", ""),
                description="",
                fields=fields,
                entry=dict(kind="engine", command=command),
                stdout=safe_path(stdout or "output.txt"),
            )
        )
    if not isinstance(cfg.get("more_options", False), bool):
        raise ValueError("more_options must be a boolean")
    if cfg.get("more_options"):
        add_switches(tasks, options, overrides, warnings)
    return tasks


def translated_group(group):
    group = re.sub(r" options$", "", group, flags=re.I)
    names = {
        "type checking": "类型检查",
        "language and environment": "语言与环境",
        "command-line": "命令行",
        "modules": "模块",
        "javascript support": "JavaScript 支持",
        "compiler diagnostics": "编译诊断",
        "editor support": "编辑器支持",
        "interop constraints": "模块互操作",
        "output formatting": "输出格式",
        "watch and build modes": "监听与构建模式",
        "projects": "项目",
        "emit": "输出",
        "general": "通用设置",
        "dialect": "语法",
        "extension": "扩展语法",
        "suppression": "禁用语法",
        "generator": "输出",
        "input": "输入",
        "output": "输出",
        "format": "格式",
    }
    if group.lower() in names:
        return names[group.lower()]
    prefix, _, end = group.rpartition(" ")
    return (prefix + " " + names[end.lower()]).strip() if end.lower() in names else group


def present(tasks, overrides, zh):
    """Prefer paired export formats to incidental differences in options."""
    named = {t["id"] for t in tasks if t["title"]}
    suffixes = [
        [PurePosixPath(f["value"]).suffix[1:].lower() for f in t["fields"] if f["kind"] == "output"]
        for t in tasks
    ]
    if (
        len(tasks) > 1
        and all(len(row) == 1 and row[0] in FORMATS for row in suffixes)
        and len({row[0] for row in suffixes}) == len(tasks)
    ):
        inputs = [
            [
                PurePosixPath(f["path"]).suffix[1:].lower()
                for f in task["fields"]
                if f["kind"] == "file"
            ]
            for task in tasks
        ]
        inverse = len(tasks) == 2 and inputs == suffixes[::-1]
        archives = {"br", "gz", "zip"}
        for task, (ext,), source in zip(tasks, suffixes, inputs, strict=True):
            if task["title"]:
                continue
            label = ext.upper()
            if inverse:
                if ext in archives and source[0] not in archives:
                    label = "压缩" if zh else "Compress"
                elif source[0] in archives and ext not in archives:
                    label = "解压" if zh else "Decompress"
                else:
                    label = source[0].upper() + " → " + ext.upper()
            task["title"] = label
    for task in tasks:
        files = [f for f in task["fields"] if f["kind"] == "file"]
        targets = [f["value"] for f in task["fields"] if f["kind"] == "output"]
        if len(files) == len(targets) == 1:
            src, dest = files[0], PurePosixPath(targets[0])
            # An appending compressor preserves the extension of the chosen input.
            if (
                dest.suffix in (".br", ".gz", ".zip", ".xz", ".bz2", ".zst")
                and dest.stem == PurePosixPath(src["path"]).name
                and "accept" not in overrides.get(src["key"], {})
            ):
                src.pop("accept", None)
    organize(tasks, overrides, "zh" if zh else "en")
    modes = set()
    for task in tasks:
        fields = task["fields"]
        for f in fields:
            if hidden(f):
                continue
            if zh and key(f) in WORDS and "help" not in overrides.get(f["key"], {}):
                f["compactHelp"] = True
            if (
                key(f) == "quality"
                and "compression level" in f.get("help", "").lower()
                and "label" not in overrides.get(f["key"], {})
            ):
                f["label"] = "压缩级别" if zh else "Compression level"
                f["compactHelp"] = True
                if "min" in f and "max" in f:
                    f["displayUnit"] = f"{f['min']}–{f['max']}"
            if f["key"] in overrides:
                continue
            if (
                key(f) == "target"
                and f.get("choices")
                and all(re.fullmatch(r"es(?:\d+|next)", item) for item in f["choices"])
            ):
                f["optionLabels"] = {item: item.upper() for item in f["choices"]}
            if f["kind"] in ("file", "folder"):
                f["priority"] = -1
            if f["kind"] == "number" and re.search(r"\b(?:pixels?|px)\b", f.get("help", ""), re.I):
                f["displayUnit"] = "像素" if zh else "px"
            if zh and f.get("group"):
                f["group"] = translated_group(f["group"])
            if (
                len(tasks) > 1
                and task["id"] not in named
                and f["kind"] == "bool"
                and f["label"] == task["title"]
                and f["value"]
                and not f.get("exclusive")
                and not f.get("when")
                and not any(f["key"] in other.get("when", {}) for other in fields)
            ):
                f["fixed"] = True
                modes.add(task["id"])
    if len(tasks) == 2 and len(modes) == 1:
        base = next(t for t in tasks if t["id"] not in modes)
        if base["id"] not in named and (
            " · " in base["title"] or re.fullmatch(r"(?:Task|任务) \d+", base["title"])
        ):
            base["title"] = "标准" if zh else "Standard"


def prepare_wasi(cfg, mode, examples, timeout, source_options=None):
    path = cfg.get("wasm")
    command = cfg["program"] if "program" in cfg else path.stem
    if not isinstance(command, str) or not re.fullmatch(r"[\w][\w.+-]*", command):
        raise ValueError("Choose a simple --program NAME")
    # Source builds validate the form before invoking any compiler.
    blob = read(path, 32) if path is not None else None
    # Never instantiate a caller-supplied module on the builder. Check the
    # actual imports and exports using the browser's WebAssembly API at run time.
    if blob and "timeout" not in cfg and len(blob) >= 12 * 1024**2:
        timeout = 120
    options = source_options or []
    warnings = []
    notices = {}
    if "notice" in cfg:
        notices[command + " · license"] = read(cfg["notice"], 1).decode("utf8")
    else:
        warnings.append("Check redistribution rights. Pass --notice FILE to include a license.")
    if "help_file" in cfg:
        help_text = read(cfg["help_file"], 2).decode("utf8")
        options, ambiguous = declarations(help_text)
        cfg = dict(cfg, _usage=usage_patterns(help_text))
        if ambiguous:
            warnings.append("Ambiguous declarations: " + ", ".join(ambiguous))
    if "notice" in cfg or "help_file" in cfg:
        warnings.append("The specified help and notices should contain only public text.")
    return wasi_app(
        cfg,
        mode,
        examples,
        timeout,
        command,
        blob,
        path.name if path else command + ".wasm",
        options,
        notices,
        warnings,
    )


def wasi_app(cfg, mode, examples, timeout, command, blob, origin, options, notices, warnings):
    if blob is not None and not blob.startswith(b"\0asm\1\0\0\0"):
        raise ValueError("Expected a core .wasm module. Build for WASI Preview 1")
    engine = dict(
        version="WASI Preview 1",
        url=origin,
        sha256=hashlib.sha256(blob).hexdigest() if blob is not None else None,
        abi="wasi_snapshot_preview1",
        note="@bjorn3/browser_wasi_shim 0.4.2 · stdin, stdout, stderr",
    )
    core = {"assets": {"module": wasi_shim(), "wasm": blob}, "notices": notices}
    app = command_app(cfg, mode, examples, timeout, command, options, warnings, engine, core)
    if app.spec.get("workspace") or app.spec.get("fileTool"):
        engine["note"] += " · in-memory filesystem"
    return app


def command_app(
    cfg, mode, examples, timeout, command, options, warnings, engine, core, *, tasks=None
):
    """One argv, task and workspace model for Wasm and JavaScript commands."""
    language = cfg.get("language", "en")
    zh = language == "zh"
    if tasks is None:
        tasks = plan_tasks(cfg, examples, command, options, warnings)
    unknown = cfg.get("fields", {}).keys() - {f["key"] for t in tasks for f in t["fields"]}
    if unknown:
        raise ValueError(f"Unknown fields: {sorted(unknown)}")
    folders = [f for t in tasks for f in t["fields"] if f["kind"] == "folder"]
    sources = [f for t in tasks for f in t["fields"] if f["kind"] == "file"]
    samples = cfg.get("sample", [])
    sample = None
    embedded = {}
    # A manifest is an editable file in the working directory, even when
    # the command reads it by convention and has no explicit filename.
    if (
        engine.get("abi") == "javascript"
        and not (sources or folders or cfg.get("stdin"))
        and len(samples) == 1
        and samples[0].is_file()
        and samples[0].name in {"package.json", "tsconfig.json", "jsconfig.json"}
    ):
        name = samples[0].name
        for task in tasks:
            field = dict(
                key="manifest",
                kind="file",
                value=name,
                sample=name,
                path=name,
                required=True,
                implicit=True,
                accept=".json",
                label=name,
            )
            task["fields"].insert(0, field)
            sources.append(field)
        warnings.append(
            f"Mounted {name} as a project file without changing argv. Use --stdin for a text stream."
        )
    # A command can implicitly read siblings in its working directory, e.g.
    # imports from a main module. Keep explicit sample paths off argv.
    sibling_samples = {p.name for p in samples} - {f.get("sample") for f in sources}
    # A filter may consume a configuration file via argv and text via the
    # pipe. Only classify an unambiguous, explicitly requested text sample.
    if (
        cfg.get("stdin")
        and not folders
        and len(tasks) == 1
        and sources
        and all(f.get("sample") for f in sources)
        and len(sibling_samples) == 1
        and sum(p.name in sibling_samples for p in samples) == 1
    ):
        pipe = next(p for p in samples if p.name in sibling_samples)
        if pipe.is_file() and not pipe.is_symlink() and not PRIVATE.search(pipe.name):
            sample = read(pipe, 1).decode("utf8")
            samples = [p for p in samples if p != pipe]
            sibling_samples.clear()
    if (
        not folders
        and len(tasks) == 1
        and sibling_samples
        and (
            (sources and all(f.get("sample") for f in sources))
            or (
                not sources
                and (
                    cfg.get("stdin") is False
                    or samples[0].is_dir()
                    or (
                        engine.get("abi") == "javascript"
                        and len(samples) > 1
                        and not cfg.get("stdin")
                    )
                )
            )
        )
    ):
        sidecars = dict(folder_input(".", zh), implicit=True)
        tasks[0]["fields"].insert(0, sidecars)
        folders.append(sidecars)
    # A single sample with explicit stdin can fill the editor even when
    # another, unmatched path may need a file upload (or an --adapt probe).
    stdin_only = (
        cfg.get("stdin")
        and not folders
        and len(samples) == 1
        and samples[0].is_file()
        and not any(f.get("sample") for f in sources)
    )
    if (folders or sources) and not stdin_only:
        embedded = public_samples(samples)
        if folders and embedded:
            # Match the browser's directory picker: selecting one directory
            # mounts its contents under the guest path, without a second prefix.
            roots = {p.name for p in samples if p.is_dir()}
            separate = (
                {f.get("sample") for f in sources}
                if roots or any(f.get("implicit") for f in folders)
                else set()
            )
            for field in folders:
                base = field["mount"]
                tree = sorted(embedded.keys() - separate)
                if base in roots:
                    subtree = [n for n in tree if n.startswith(base + "/")]
                    if len(tasks) == 1 and len(subtree) < len(tree):
                        # A named data directory may refer to siblings (sources,
                        # configs or other subfolders). Mount the project root
                        # without changing the directory operand in argv.
                        field.update(mount="", projectFolder=base)
                    else:
                        tree = subtree
                prefix = tree[0].split("/")[0] + "/" if tree else ""
                strip = prefix if all(n.startswith(prefix) for n in tree) else ""
                # A named config plus a single extra sample directory form a
                # project. Keep that directory beside the config, including
                # when the user replaces it via the browser's folder picker.
                if strip and not base and field.get("implicit") and separate:
                    field["mount"] = strip[:-1]
                field.update(tree=tree, strip=strip)
        if not folders:
            unused = embedded.keys() - {f.get("sample") for f in sources}
            if unused:
                raise ValueError(
                    f"Match --sample names to the example input filenames: {sorted(unused)}"
                )
    elif samples:
        if len(samples) > 1:
            raise ValueError("Name the files in your example or use a folder argument")
        if samples[0].is_symlink() or PRIVATE.search(samples[0].name):
            raise ValueError("Use a public sample for standard input")
        sample = read(samples[0], 1).decode("utf8")
    for task in tasks:
        fields = task["fields"]
        workspace = any(f["kind"] == "folder" for f in fields)
        named = any(f["kind"] == "file" for f in fields)
        has_positional = any(f["key"].startswith("arg") and not hidden(f) for f in fields)
        # A payload plus an output path is often a generator. Keep a real
        # filter's stdin editor, and let --stdin force it alongside named files.
        needs_input = (
            not workspace
            and not named
            and (
                sample is not None
                or not has_positional
                or not any(f["kind"] == "output" for f in fields)
            )
        )
        reads_input = task.pop("_readsStdin", True)
        if cfg.get(
            "stdin", (needs_input and reads_input) or any(f.get("stdinName") for f in fields)
        ):
            fields.insert(
                0,
                dict(
                    kind="stdin",
                    key="stdin",
                    label="输入" if zh else "Input",
                    value="",
                    share="source",
                ),
            )
    present(tasks, cfg.get("fields", {}), zh)
    entry = tasks[0]["entry"]
    stdout = tasks[0]["stdout"]
    spec = dict(
        schema=2,
        name=command,
        language=language,
        mode=mode,
        engine=engine,
        brand=BRAND,
        entry=entry,
        stdout=stdout,
        title=cfg.get("title", command),
        description=cfg.get(
            "description",
            "输入文本或打开文件，在本机运行。"
            if zh
            else "Enter text or open a file to run locally.",
        ),
        fields=tasks[0]["fields"],
        sources=[],
        packages=[],
        samples=sorted(embedded) if embedded else [p.name for p in samples],
        warnings=warnings,
        action=cfg.get("action"),
        timeout=timeout,
        autorun=False,
    )
    if len(tasks) > 1:
        spec["tasks"] = tasks
    if editable_files(tasks):
        spec["fileTool"] = True
        if "description" not in cfg:
            spec["description"] = (
                "选择本机文件，处理完成后下载结果。"
                if zh
                else "Choose a local file, run the tool and download the result."
            )
    if folders:
        spec["workspace"] = True
        if "description" not in cfg:
            spec["description"] = (
                "选择文件或文件夹处理副本。原文件不会被改写。"
                if zh
                else "Choose files or a folder. Your original files stay unchanged."
            )
    if "tool" not in cfg:
        describe(spec, tasks, cfg, sources, zh)
        if folders and any(not any(f["kind"] == "folder" for f in t["fields"]) for t in tasks):
            spec["description"] = cfg.get(
                "description",
                "选择处理方式，输入或打开文件后在本机运行。"
                if zh
                else "Choose a task, add your input and run it on this device.",
            )
    return Prepared(spec, {}, {"stdin": sample, "files": embedded}, core, {})
