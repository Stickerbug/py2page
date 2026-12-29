"""Generate browser apps using local or pinned WebAssembly distributions.

The builder only reads selected members. It never installs npm, invokes a
package's build scripts, or probes a command from an example.
"""

import hashlib
import io
import shlex
import tarfile
from dataclasses import dataclass
from pathlib import PurePosixPath

from . import BRAND
from .analyze import safe_path, title
from .arguments import bind, label_tasks
from .assets import compact_asset, gzip_asset, notice_assets, sample_assets
from .build import ROOT, WEB, Prepared, explicit_files
from .filetools import FILE_TOOLS, prepare_file_tool


@dataclass(frozen=True)
class Engine:
    package: str
    version: str
    digest: str
    module: str
    wasm: str
    license: str
    notices: tuple[str, ...]
    note: str
    description: tuple[str, str]
    examples: tuple[tuple[str, str, str], ...]
    upstream: str = ""

    @property
    def url(self):
        name = self.package.rsplit("/", 1)[-1]
        return f"https://registry.npmjs.org/{self.package}/-/{name}-{self.version}.tgz"


ENGINES = {
    "magick": Engine(
        "@imagemagick/magick-wasm",
        "0.0.47",
        "46b03925fc4ecffb4cffe3691c3cfbc42ae3b92111ff27dd9ed8a54991601e42",
        "dist/index.js",
        "dist/x86/magick.wasm",
        "LICENSE",
        ("emscripten", "imagemagick"),
        "ImageMagick 7.1.2-37 Q8. The adapter applies the selected operations through the WASM API.",
        (
            "Resize, convert or rotate a trusted PNG, JPEG or WebP image.",
            "调整图片大小、转换格式或旋转图片。请选择来源可信的图片。",
        ),
        (
            ("Resize", "调整大小", "magick coast.png -resize 720x -quality 86 coast.webp"),
            ("Grayscale", "黑白照片", "magick coast.png -colorspace Gray coast-gray.png"),
            ("Rotate", "旋转图片", "magick coast.png -rotate 90 coast-rotated.png"),
        ),
        upstream="ImageMagick 7.1.2-37",
    ),
    "ffmpeg": Engine(
        "@ffmpeg/core",
        "0.13.0",
        "bd323200d47bfee231ccee538481890088c5b45a1826103069133cc3be4ae0d7",
        "dist/esm/ffmpeg-core.js",
        "dist/esm/ffmpeg-core.wasm",
        "LICENSE",
        ("emscripten", "ffmpeg", "gpl-2", "gpl-3"),
        "Single-thread FFmpeg CLI. Local files only. The loader instantiates an embedded WebAssembly module.",
        (
            "Save a frame, extract audio or trim a short video on this device.",
            "从本机视频中截取画面、提取音频或剪出短片。",
        ),
        (
            ("Save a frame", "截取画面", "ffmpeg -i scene.mp4 -ss 0.5 -frames:v 1 frame.png"),
            ("Extract audio", "提取音频", "ffmpeg -i scene.mp4 -vn -ar 44100 -ac 2 audio.wav"),
            ("Trim clip", "剪出短片", "ffmpeg -ss 0 -i scene.mp4 -t 3 -c copy clip.mp4"),
            (
                "Compress",
                "压缩视频",
                "ffmpeg -i scene.mp4 -vf scale=480:-2 -c:v libx264 -crf 28 -preset veryfast -c:a aac smaller.mp4",
            ),
        ),
        upstream="FFmpeg 9.0.2",
    ),
    "pandoc": Engine(
        "pandoc-wasm",
        "1.2.0",
        "854727ed0cf00ea47fd611019faa340a9fe730eb3cc786e0faa20b3a22c754c8",
        "src/core.js",
        "src/pandoc.wasm",
        "LICENSE",
        ("browser-wasi", "pandoc", "gpl-2"),
        "Pandoc 3.14 conversion API. The adapter links an embedded WASI shim and a precompiled module.",
        (
            "Convert Markdown, Word or HTML documents and preview the text.",
            "在 Markdown、Word 和 HTML 之间转换文档，预览正文。",
        ),
        (
            ("Markdown → Word", "Markdown 转 Word", "pandoc notes.md -o notes.docx"),
            ("Word → Markdown", "Word 转 Markdown", "pandoc notes.docx --wrap=none -o notes.md"),
            ("Markdown → HTML", "Markdown 转 HTML", "pandoc notes.md -s -o notes.html"),
        ),
        upstream="Pandoc 3.14",
    ),
    "sqlite3": Engine(
        "@sqlite.org/sqlite-wasm",
        "3.55.0-build1",
        "cb8a26df81c9f9673922d58c09af23454ca6c38a4f0910db09ce38d5f3c1cacb",
        "dist/sqlite3-bundler-friendly-CKJF5XEn.mjs",
        "dist/sqlite3.wasm",
        "LICENSE.md",
        ("emscripten",),
        "SQLite WASM API. One read-only query per run. CSV or JSON export. No shell dot commands.",
        (
            "Open a local SQLite database, run a query and download rows as CSV or JSON.",
            "打开本机 SQLite 数据库，查询并导出 CSV 或 JSON。",
        ),
        (
            (
                "Query",
                "查询数据",
                "sqlite3 -header -csv orders.db 'SELECT product, units, price,\n       units * price AS total\nFROM orders\nORDER BY total DESC;'",
            ),
            (
                "Tables",
                "查看表结构",
                "sqlite3 -header -csv orders.db \"SELECT name, type, sql\nFROM sqlite_schema\nWHERE type IN ('table', 'view')\nORDER BY name;\"",
            ),
        ),
        upstream="SQLite 3.55.0",
    ),
    "jq": Engine(
        "jq-wasm",
        "3.0.0-jq-1.8.2",
        "ef502068f5cb0ca5fd557550cc94a1aedf39143da89aea4182bcdf4640de9bd0",
        "dist/inline.mjs",
        "",
        "LICENSE",
        ("jq", "onig", "emscripten"),
        "Community Emscripten build of jq. The JS wrapper preserves stdout and stderr whitespace.",
        (
            "Query JSON with a filter. Try the sample or open a local file.",
            "用表达式查询 JSON。可以直接试用示例，或打开本地文件。",
        ),
        (
            ("Extract names", "提取名称", "jq -r '.[] | .name'"),
            ("Filter", "筛选", "jq -c 'map(select(.stock > 0))'"),
            ("Sort", "排序", "jq -S 'sort_by(.price)'"),
        ),
    ),
    "esbuild": Engine(
        "esbuild-wasm",
        "0.28.2",
        "61594de12ce998652be2aa0ab72dda54bfa49407fb37ee3464468a2aac306baa",
        "wasm_exec.js",
        "esbuild.wasm",
        "LICENSE.md",
        ("go",),
        "Official Go CLI in transform mode. One UTF-8 file or standard input.",
        (
            "Transform one source file. The output is shown as code and never executed.",
            "转换单个源文件。输出仅供预览和下载，页面不会执行代码。",
        ),
        (
            ("TypeScript", "TypeScript", "esbuild --loader=ts --minify"),
            ("JavaScript", "JavaScript", "esbuild --loader=js --target=es2019 --format=esm"),
            ("CSS", "CSS", "esbuild --loader=css --minify"),
        ),
    ),
    "ruff": Engine(
        "@astral-sh/ruff-wasm-web",
        "0.17.8",
        "e267e65682728b7d70c7f3faf98632f0ef78bc387a88f10822212cbe31617b48",
        "ruff_wasm.js",
        "ruff_wasm_bg.wasm",
        "LICENSE",
        (),
        "Official Rust Workspace API. Diagnostics use a simplified JSON schema, not CLI formatting.",
        (
            "Format Python or check it for problems. Your code stays on this device.",
            "格式化 Python 或检查代码问题。所有代码只在本机处理。",
        ),
        (
            ("Format", "格式化", "ruff format --line-length 88 -"),
            ("Check", "检查代码", "ruff check --select F,I -"),
        ),
    ),
}

SOURCES = {
    "jq": '[\n  {"name":"Apricot","price":6,"stock":3},\n  {"name":"Lime","price":2,"stock":0},\n  {"name":"Pear","price":4,"stock":9}\n]\n',
    "ruff": "import os\n\ndef greet( name:str )->str:\n    return 'Hello, '+name\n\nprint( greet('Mina') )\n",
    "ts": 'type User = { name: string }\n\nexport const greet = (user: User) => {\n  return "Hello, " + user.name\n}\n',
    "js": 'export function greet(user) {\n  return "Hello, " + (user?.name ?? "guest");\n}\n',
    "css": ".card {\n  margin: 0px 0px 0px 0px;\n  padding: 12px 24px;\n  background: #ffffff;\n}\n",
    "json": '{"color":"teal","size":12}\n',
}


# Declaration data is restricted to options supported by each stdin adapter.
# Keep the form and the actual argv in sync even when an example uses an alias.
def opt(flags, zh, kind="bool", **meta):
    names = flags.split()
    if isinstance(kind, list):
        meta["choices"] = kind
        kind = "select"
    return dict(
        flag=names[0],
        aliases=names,
        kind=kind,
        zh=zh,
        arity=meta.pop("arity", 0 if kind == "bool" else 1),
        **meta,
    )


RUFF = [
    opt("--line-length", "每行字符数", "number", min=1, max=320, step=1),
    opt("--target-version", "目标版本", [f"py3{n}" for n in range(7, 16)]),
    opt("--preview", "启用预览规则"),
    opt("--isolated", "忽略本地配置", fixed=True),
]
OPTIONS = {
    "jq": [
        opt("--raw-output -r", "字符串去掉引号"),
        opt("--compact-output -c", "紧凑输出"),
        opt("--sort-keys -S", "按键名排序"),
        opt("--indent", "缩进空格数", "number", min=0, max=7, step=1),
        opt("--slurp -s", "将输入合并为数组"),
        opt("--raw-input -R", "逐行读取纯文本"),
        opt("--join-output -j", "拼接输出，不换行"),
        opt("--ascii-output -a", "转义非 ASCII 字符"),
        opt("--exit-status -e", "根据结果设置退出码"),
        opt("--tab", "用制表符缩进"),
        opt("--monochrome-output -M", "禁用颜色", fixed=True),
        opt("--null-input -n", "使用空输入"),
        opt("--arg", "字符串变量", "text", arity=2),
        opt("--argjson", "JSON 变量", "text", arity=2),
    ],
    "esbuild": [
        opt("--outfile", "输出文件", "output", fixed=True),
        opt("--loader", "输入语言", ["js", "ts", "jsx", "tsx", "css", "json", "text"]),
        opt("--target", "目标环境", "text"),
        opt("--format", "输出格式", ["esm", "cjs", "iife"]),
        opt("--minify", "压缩代码"),
        opt("--charset", "字符集", ["ascii", "utf8"]),
        opt("--legal-comments", "许可注释", ["inline", "none", "eof"]),
        opt("--minify-syntax", "简化语法"),
        opt("--minify-whitespace", "压缩空白"),
        opt("--minify-identifiers", "缩短标识符"),
        opt("--keep-names", "保留原始名称"),
        opt("--tree-shaking", "移除未使用代码", ["true", "false"]),
        opt("--jsx", "JSX 转换", ["automatic", "preserve", "transform"]),
    ],
    "format": RUFF,
    "check": [opt("--select", "启用规则", "text"), opt("--ignore", "忽略规则", "text"), *RUFF],
}


LOADERS = {
    "js": "js",
    "mjs": "js",
    "cjs": "js",
    "ts": "ts",
    "cts": "ts",
    "mts": "ts",
    "jsx": "jsx",
    "tsx": "tsx",
    "css": "css",
    "json": "json",
    "txt": "text",
}


def text_input(tool, filename, sample, zh):
    """Keep the visible file operand in argv. Its bytes travel on the engine's stdin."""
    name = safe_path(filename.removeprefix("./"))
    path = PurePosixPath(name)
    suffix = path.suffix.lower().lstrip(".")
    if tool == "esbuild" and suffix not in LOADERS:
        raise ValueError("Use one JS, TS, JSX, TSX, CSS, JSON or TXT source file")
    if tool == "ruff" and suffix not in ("py", "pyw"):
        raise ValueError("Use one Python source file or '-' for stdin")
    if sample and sample != path.name:
        raise ValueError(f"Use the sample filename {sample} in the command")
    field = dict(
        key="source",
        kind="file",
        label="源文件" if zh else "Source file",
        required=True,
        priority=0,
        path=name,
        relative=name != filename,
        stream="input",
        share="source-" + name,
        allowEmpty=True,
    )
    if tool != "jq":
        field["accept"] = "." + suffix
    if sample:
        field["sample"] = sample
    return field


def task(tool, example, index, label, sample, cfg):

    zh = cfg.get("language") == "zh"
    argv = shlex.split(example)
    if not argv or argv.pop(0) != tool:
        raise ValueError(f"Start each example with {tool}")
    scope = tool
    fields = []
    if tool == "ruff":
        if not argv or argv[0] not in ("format", "check"):
            raise ValueError("Use ruff format or ruff check with '-' for stdin")
        scope = argv.pop(0)
        fields.append(dict(kind="literal", key="command", value=scope))
    definitions = {o["flag"]: o for o in OPTIONS[scope]}
    parts = bind(argv, definitions.values())
    positional = [p for p in parts if "value" in p]
    if any("literal" in p for p in parts):
        raise ValueError("Omit '--' in WebAssembly examples")
    if tool == "jq":
        if not positional or not positional[0]["value"]:
            raise ValueError("Use jq [options] FILTER [FILE]")
        positional.pop(0)["filter"] = True
    if len(positional) > 1:
        raise ValueError("Supply one input file per task")
    source = positional[0]["value"] if positional else "-"
    if positional and tool == "esbuild" and source == "-":
        raise ValueError("Omit the filename for esbuild stdin")
    named = source != "-"
    if named:
        positional[0]["field"] = text_input(tool, source, sample, zh)
    used = set()
    loader = (
        LOADERS[PurePosixPath(source).suffix.lower()[1:]] if named and tool == "esbuild" else "js"
    )
    output = None
    for p in parts:
        if "flag" not in p:
            continue
        flag = p["flag"]
        if flag in used and flag not in ("--arg", "--argjson"):
            raise ValueError(f"Repeated option {flag} is not supported in this app")
        used.add(flag)
        if flag == "--loader":
            if named:
                raise ValueError("esbuild --loader=VALUE reads stdin. Omit it for named files")
            loader = p["values"][0]
        if flag == "--outfile":
            if not named or "stdout" in cfg:
                raise ValueError("Use --outfile=FILE with a named input and no --stdout override")
            output = safe_path(p["values"][0].removeprefix("./"))
            if source.removeprefix("./") == output:
                raise ValueError("Choose a different output path")
    suffix = {
        "jq": "result.txt",
        "format": "formatted.py",
        "check": "diagnostics.json",
        "esbuild": "output.css" if loader == "css" else "output.js",
    }[scope]
    if not named:
        editor = dict(
            kind="stdin",
            key="stdin",
            label="输入" if zh else "Input",
            value="" if sample else SOURCES.get(tool, SOURCES.get(loader, SOURCES["js"])),
            priority=0,
            share="source" if tool != "esbuild" else "source-" + loader,
        )
        if sample:
            editor["sample"] = sample
        fields.append(editor)
    elif scope == "format":
        output = PurePosixPath(source).name
    # Keep optional switches before the filter/terminator. Only controls chosen
    # in an example are prominent and enabled by default.
    advanced_parts = []
    for flag, definition in definitions.items():
        if named and flag == "--loader":
            continue
        if flag not in used and not definition.get("fixed") and definition["arity"] < 2:
            advanced_parts.append(
                dict(flag=flag, spelling=flag, values=[""] * definition["arity"], advanced=True)
            )
    first = next((i for i, p in enumerate(parts) if "value" in p), len(parts))
    parts[first:first] = advanced_parts
    for p in parts:
        if p.get("filter"):
            fields.append(
                dict(
                    key="filter",
                    label="查询表达式" if zh else "Filter",
                    kind="text",
                    value=p["value"],
                    required=True,
                    priority=0,
                    stream="query",
                )
            )
            continue
        if "value" in p:
            fields.append(
                p.get("field", dict(kind="literal", key="stdin-marker", value="-", stream="input"))
            )
            continue
        flag = p["flag"]
        dec = definitions[flag]
        advanced = p.get("advanced", False)
        if tool == "esbuild" and dec["arity"] and not advanced and p["join"] != "=":
            raise ValueError(f"Use {flag}=VALUE")
        if tool == "ruff" and p.get("join") == "":
            raise ValueError(f"Use {flag} VALUE")
        kind = dec["kind"]
        value = p["values"][0] if dec["arity"] else not advanced
        if kind == "select" and not advanced and value not in dec["choices"]:
            raise ValueError(f"Unknown {flag} value. Choose from {', '.join(dec['choices'])}")
        if (
            kind == "number"
            and not advanced
            and (not value.isdigit() or not dec["min"] <= int(value) <= dec["max"])
        ):
            raise ValueError(f"{flag} accepts {dec['min']} to {dec['max']}")
        field = dict(
            key=flag,
            flag=p["spelling"],
            kind=kind,
            label=dec["zh"] if zh else title(flag),
            value=value,
            advanced=advanced,
            required=bool(dec["arity"] and not advanced),
            join=tool == "esbuild" or p.get("join") == "=",
        )
        if "cluster" in p:
            field["cluster"] = p["cluster"]
        if kind == "output":
            field["stream"] = "output"
        for name in ("choices", "min", "max", "step", "fixed"):
            if name in dec:
                field[name] = dec[name]
        if dec["arity"] == 2:
            field["label"] += " · " + ("名称" if zh else "Name")
            fields.append(field)
            fields.append(
                dict(
                    key=flag + "-value",
                    kind="text",
                    label="变量值" if zh else "Value",
                    value=p["values"][1],
                    required=True,
                )
            )
        else:
            fields.append(field)
    if tool == "ruff" and not positional:
        fields.append(dict(kind="literal", key="stdin-marker", value="-"))
    entry = dict(kind="engine", command=tool, autoName="stdout" not in cfg and not output)
    if named and tool == "esbuild":
        entry["loader"] = loader
    return dict(
        id=f"task-{index}",
        title=label,
        description="",
        entry=entry,
        fields=fields,
        stdout=safe_path(cfg.get("stdout", output or suffix)),
    )


def prepare_tool(cfg, mode, *, source_options=None, output_slots=()):
    local = "wasm" in cfg or source_options is not None
    tool = cfg.get("tool")
    examples = cfg.get("example", [])
    if isinstance(examples, str):
        examples = [examples]
    if tool == "git":
        repo = cfg.keys() & {"git_origin", "git_extension"} or any(
            len(parts := shlex.split(ex)) > 1 and parts[1] not in ("diff", "merge-file")
            for ex in examples
        )
    if tool in ("git-repo", "github", "gh", "api") or (tool == "git" and repo):
        from .browserapps import prepare_browser

        return prepare_browser(cfg, mode, examples)
    if tool == "sqlite":
        tool = "sqlite3"
    extra = set(cfg) - {
        "tool",
        "language",
        "title",
        "description",
        "action",
        "example",
        "sample",
        "stdin",
        "stdout",
        "timeout",
    }
    if local:
        extra -= {
            "wasm",
            "program",
            "help_file",
            "notice",
            "directory",
            "fields",
            "examples",
            "more_options",
        }
        if "tool" in cfg:
            raise ValueError("Choose --wasm or --tool")
    if extra:
        raise ValueError(f"Unsupported for WebAssembly: {', '.join(sorted(extra))}")
    if (not local and tool not in ENGINES and tool not in ("rg", "git")) or mode not in (
        "offline",
        "compact",
    ):
        raise ValueError("Choose a supported --tool with --offline or --compact")
    language = cfg.get("language", "en")
    timeout = cfg.get("timeout", 120 if tool in ("ffmpeg", "pandoc") else 30)
    if language not in ("en", "zh") or type(timeout) is not int or not 1 <= timeout <= 600:
        raise ValueError("Use en or zh and a timeout of 1 to 600 seconds")
    zh = language == "zh"
    if tool in FILE_TOOLS:
        return prepare_file_tool(tool, ENGINES[tool], cfg, mode, examples, timeout)
    if tool == "git":
        from .gittools import prepare_git

        return prepare_git(cfg, mode, examples, timeout)
    if tool == "rg":
        from .ripgrep import prepare_rg

        return prepare_rg(cfg, mode, examples, timeout)
    if local:
        from .wasi import prepare_wasi

        if output_slots:
            cfg = dict(cfg, _output_slots=output_slots)
        return prepare_wasi(cfg, mode, examples, timeout, source_options)
    samples = cfg.get("sample", [])
    if len(samples) > 1:
        raise ValueError("Supply a single UTF-8 sample for stdin")
    sample = None
    files = {}
    if samples:
        if samples[0].stat().st_size > 1024**2:
            raise ValueError("Keep the public sample below 1 MiB")
        files = explicit_files(samples)
        if "\0" in samples[0].read_text("utf8"):
            raise ValueError("Choose a UTF-8 text sample without NUL bytes")
        sample = samples[0].name
    engine = ENGINES[tool]
    if examples:
        items = [(("任务 " if zh else "Task ") + str(i + 1), ex) for i, ex in enumerate(examples)]
    else:
        items = [(row[zh], row[2]) for row in engine.examples]
    tasks = [task(tool, example, i, label, sample, cfg) for i, (label, example) in enumerate(items)]
    if examples:
        label_tasks(tasks)
    spec = dict(
        schema=2,
        mode=mode,
        brand=BRAND,
        name=tool,
        language=language,
        description=cfg.get("description", engine.description[zh]),
        title=cfg.get("title", "Ruff" if tool == "ruff" else tool),
        action=cfg.get("action"),
        timeout=timeout,
        inputLimit=1,
        engine=dict(version=engine.version, url=engine.url, sha256=engine.digest, note=engine.note),
        autorun=not (examples or samples),
        sources=[],
        packages=[],
        samples=[p.name for p in samples],
        warnings=[],
    )
    for k in ("entry", "fields", "stdout"):
        spec[k] = tasks[0][k]
    if len(tasks) > 1:
        spec["tasks"] = tasks
    return Prepared(spec, {}, {"files": files}, {}, {})


def resources(engine):
    from .packages import fetch

    archive = fetch(engine.url, engine.digest)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:

        def member(name):
            item = tar.getmember("package/" + name)
            if not item.isfile() or item.size > 64 * 1024**2:
                raise ValueError("Invalid runtime asset")
            return tar.extractfile(item).read()

        assets = {"module": member(engine.module)}
        if engine.wasm:
            assets["wasm"] = member(engine.wasm)
        if engine.package == "@ffmpeg/core":
            # The pinned Emscripten build only supports fetching a URL. Supply
            # the already compiled module without relaxing connect-src.
            target = b"wasmBinaryFile??=findWasmBinary();var result=await instantiateAsync(wasmBinary,wasmBinaryFile,info);"
            if assets["module"].count(target) != 1:
                raise ValueError("Unexpected FFmpeg loader")
            assets["module"] = assets["module"].replace(
                target,
                b"var result={instance:await WebAssembly.instantiate(Module.embedded,info)};",
            )
        elif engine.package == "pandoc-wasm":
            from .wasi import wasi_shim

            assets["shim"] = wasi_shim()
            header, split, body = assets["module"].partition(b'from "@bjorn3/browser_wasi_shim"')
            if not split or not header.endswith(b"} ") or body.count(b".then(({instance}) =>") != 1:
                raise ValueError("Unexpected Pandoc loader")
            # Link the official wrapper to this worker's local WASI host.
            imports = header[header.index(b"import {") + 7 :].strip()
            body = body.replace(
                b"createPandocInstance(wasmBinary) {",
                b"createPandocInstance(wasmBinary, shim) { const " + imports + b" = shim;",
            )
            assets["module"] = body.replace(b".then(({instance}) =>", b".then((instance) =>")
        if engine.package == "jq-wasm":
            # The stock wrapper trims leading spaces and the final LF even in
            # raw mode. Change only its two output conversions, never the wasm.
            for sink in (b"stdoutSink", b"stderrSink"):
                target = sink + b".toString().trim()"
                if assets["module"].count(target) != 1:
                    raise ValueError("Unexpected jq wrapper")
                assets["module"] = assets["module"].replace(target, sink + b".toString()")
        notices = member(engine.license)
        if engine.package == "@imagemagick/magick-wasm":
            notices += b"\n\n" + member("NOTICE")
        return assets, notices.decode("utf8")


def engine_data(app, mode):
    more = ["inter", "py2page"]
    if app.spec["engine"].get("abi") == "wasi_snapshot_preview1":
        tool = "wasi"
        assets = app.core["assets"]
        notices = app.core["notices"]
        more.append("browser-wasi")
    elif app.spec["engine"].get("abi") == "javascript":
        tool = "javascript"
        assets = app.core["assets"]
        notices = dict(app.core["notices"])
    elif app.spec["engine"].get("abi") == "xdiff":
        tool = "git"
        assets = app.core["assets"]
        notices = dict(app.core["notices"])
    else:
        tool = app.spec["name"]
        engine = ENGINES[tool]
        assets, license = resources(engine)
        notices = {engine.package: license}
        if tool == "pandoc":
            notices[engine.package] = license.replace("X.Y.Z", "3.14")
        more.extend(engine.notices)
    scripts = ["worker-common.js", "engine-" + tool + ".js", "engine-worker.js"]
    if tool in ("wasi", "javascript"):
        zip_script = "../vendor/fflate-0.8.2.js"
        digest = "ceb540ec2c5685fb44567599da3ff3f72647cfd18e8e20d1b407c954b03807f6"
        if hashlib.sha256((WEB / zip_script).read_bytes()).hexdigest() != digest:
            raise ValueError("ZIP library checksum mismatch")
        scripts[:0] = [zip_script, "wasi-files.js"]
        more.append("fflate")
    pack = gzip_asset
    if mode == "compact":
        scripts[:0] = ["../vendor/fzstd-0.1.1.min.js", "compact.js"]
        more.append("fzstd")
        pack = compact_asset
    for n in more:
        base = "notices" if n in ("jq", "onig", "go", "browser-wasi", "fflate") else "licenses"
        notices[n] = (ROOT / base / f"{n}.txt").read_text("utf8")
    return dict(
        spec=app.spec,
        **({"sourceZip": app.core["sourceZip"]} if tool == "git" else {}),
        stdin=app.samples.get("stdin"),
        samples=sample_assets(app.samples.get("files", {})),
        sources={},
        pool={},
        remote={},
        notices=notice_assets(notices),
        worker=";\n".join((WEB / name).read_text("utf8") for name in scripts),
        assets={k: pack(v) for k, v in assets.items()},
    )
