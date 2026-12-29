"""Generate browser apps using local or pinned WebAssembly distributions.

The builder only reads selected members. It never installs npm, invokes a
package's build scripts, or probes a command from an example.
"""

import hashlib
import io
import json
import shlex
import tarfile
from dataclasses import dataclass
from pathlib import PurePosixPath

from . import BRAND
from .analyze import safe_path, title
from .arguments import bind, label_tasks
from .assets import compact_asset, compact_frame, gzip_asset, notice_assets, sample_assets
from .build import ROOT, WEB, Prepared, explicit_files
from .filetools import FILE_TOOLS, prepare_file_tool
from .wasi_ports import WASI_PORTS, prepare_port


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
    "tesseract": Engine(
        "tesseract.js-core",
        "6.1.2",
        "1b5863e7d912de9fc639222a38ede7876b2344565f8ad8d9527b242b0d793e24",
        "tesseract-core-simd-lstm.js",
        "tesseract-core-simd-lstm.wasm",
        "LICENSE",
        ("emscripten", "tesseract"),
        "Tesseract 5.1 via the SIMD LSTM API and pinned tessdata_fast 4.1.0 language files.",
        (
            "Extract printed text from a photo or scan. A sharp, upright image works best.",
            "从照片或扫描件中提取印刷文字。清晰、方向端正的图片效果更好。",
        ),
        (("Read text", "提取文字", "tesseract receipt.png receipt"),),
        upstream="Tesseract 5.1.0-284-g9c08",
    ),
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
    "tailwindcss": Engine(
        "tailwindcss",
        "4.3.5",
        "3e30a765102ecded1dc1bf50d95de93d94ae0807f86cda155bb2aff4945ebb8b",
        "dist/lib.js",
        "",
        "LICENSE",
        (),
        "Official Tailwind CSS compiler. One stylesheet, bundled CSS imports and inline utility classes.",
        (
            "Compile one stylesheet. List utility classes with @source inline().",
            "编译一份样式表，用 @source inline() 指定要生成的工具类。",
        ),
        (("Compile CSS", "编译 CSS", "tailwindcss -i - -o styles.css"),),
    ),
    "mmdc": Engine(
        "mermaid",
        "12.2.0",
        "071914164d0f6d53e5c26a10a220230d4ae8d37ed0f2263fbf072266f0af3a0a",
        "dist/mermaid.min.js",
        "",
        "LICENSE",
        (),
        "Official Mermaid library. One diagram to a static SVG in an isolated browser frame.",
        (
            "Turn a Mermaid diagram into a downloadable SVG. All rendering happens on this device.",
            "把 Mermaid 图表转换为可下载的 SVG。渲染过程在本机完成。",
        ),
        (("Render diagram", "生成图表", "mmdc -i - -o diagram.svg -t default"),),
    ),
    "biome": Engine(
        "@biomejs/wasm-web",
        "2.6.12",
        "94e1a5cb900b61a6f80e2311b6ad3bf9e72222b6b085c60776d7ab394aa9c856",
        "biome_wasm.js",
        "biome_wasm_bg.wasm",
        "",
        (),
        "Official Biome Workspace API. Single-file format or lint, using JSON for diagnostics.",
        (
            "Format code or check for problems. Source files stay on this device.",
            "格式化代码或检查问题。源文件只在本机处理。",
        ),
        (
            ("Format", "格式化", "biome format --stdin-file-path=sample.ts --indent-style=space"),
            ("Lint", "检查代码", "biome lint --stdin-file-path=sample.ts"),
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
    "mmdc": "flowchart TD\n    A(Draft) --> B{Review}\n    B --> C(Revise)\n    C --> A\n    B --> D(Publish)\n",
    "tailwindcss": '@import "tailwindcss/theme" theme(reference);\n@import "tailwindcss/utilities";\n@source inline("flex items-center justify-between italic underline");\n\n.title {\n  @apply font-bold;\n}\n',
    "jq": '[\n  {"name":"Apricot","price":6,"stock":3},\n  {"name":"Lime","price":2,"stock":0},\n  {"name":"Pear","price":4,"stock":9}\n]\n',
    "ruff": "import os\n\ndef greet( name:str )->str:\n    return 'Hello, '+name\n\nprint( greet('Mina') )\n",
    "biome": "let total:number=0;\nfor(let i=0;i<5;i++){total+=i}\nconsole.log(total)\n",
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
BIOME_INPUT = opt("--stdin-file-path", "输入文件名", "text", fixed=True)
BIOME_TYPES = {
    "js",
    "mjs",
    "cjs",
    "ts",
    "cts",
    "mts",
    "jsx",
    "tsx",
    "css",
    "json",
    "jsonc",
    "graphql",
    "gql",
}
DOCUMENTS = {
    "tailwindcss": ({"css"}, "styles.css"),
    "mmdc": ({"mmd", "mermaid", "txt"}, "diagram.svg"),
}
DOCUMENT_PATHS = [
    opt("--input -i", "输入文件", "file", fixed=True),
    opt("--output -o", "输出文件", "output", fixed=True),
]
OPTIONS = {
    "tailwindcss": DOCUMENT_PATHS,
    "mmdc": [
        *DOCUMENT_PATHS,
        opt("--theme -t", "主题", ["default", "neutral", "dark", "forest"]),
        opt("--width -w", "画布宽度", "number", min=160, max=4096, step=1),
    ],
    "biome-format": [
        BIOME_INPUT,
        opt("--write", "保存到同名文件", fixed=True),
        opt("--indent-style", "缩进方式", ["tab", "space"]),
        opt("--indent-width", "缩进宽度", "number", min=1, max=24, step=1),
        opt("--line-width", "每行字符数", "number", min=1, max=320, step=1),
        opt("--line-ending", "行尾", ["lf", "crlf", "cr"]),
    ],
    "biome-lint": [BIOME_INPUT],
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
    if tool in DOCUMENTS and suffix not in DOCUMENTS[tool][0]:
        raise ValueError("Unsupported input format for " + tool)
    if tool == "biome" and suffix not in BIOME_TYPES:
        raise ValueError("Choose one JS, TS, JSX, TSX, CSS, JSON, JSONC or GraphQL file")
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
    elif tool == "biome":
        if not argv or argv[0] not in ("format", "lint"):
            raise ValueError("Use biome format or biome lint")
        action = argv.pop(0)
        scope = f"biome-{action}"
        fields.append(dict(kind="literal", key="command", value=action))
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
    if tool in DOCUMENTS:
        if positional:
            raise ValueError(f"Use {tool} -i FILE -o OUTPUT")
        inputs = [p for p in parts if p.get("flag") == "--input"]
        if inputs:
            source = inputs[0]["values"][0]
    named = source != "-"
    if named and tool not in DOCUMENTS:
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
        if tool in DOCUMENTS and flag in ("--input", "--output"):
            if p.get("join") == "":
                raise ValueError("Separate input and output options from the filename")
            if flag == "--output":
                if "stdout" in cfg:
                    raise ValueError("Use --output or --stdout, not both")
                dest = p["values"][0]
                if dest != "-":
                    output = safe_path(dest.removeprefix("./"))
                    if (
                        output == source.removeprefix("./")
                        or PurePosixPath(output).suffix.lower()
                        != PurePosixPath(DOCUMENTS[tool][1]).suffix
                    ):
                        raise ValueError(
                            "Choose a separate "
                            + PurePosixPath(DOCUMENTS[tool][1]).suffix
                            + " output file"
                        )
        if flag == "--outfile":
            if not named or "stdout" in cfg:
                raise ValueError("Use --outfile=FILE with a named input and no --stdout override")
            output = safe_path(p["values"][0].removeprefix("./"))
            if source.removeprefix("./") == output:
                raise ValueError("Choose a different output path")
    if tool == "biome":
        paths = [p["values"][0] for p in parts if p.get("flag") == "--stdin-file-path"]
        if named:
            if paths or (scope == "biome-format" and "--write" not in used):
                raise ValueError("Use biome format --write FILE or biome lint FILE")
            filename = source.removeprefix("./")
        else:
            if positional or not paths or "--write" in used:
                raise ValueError("Use --stdin-file-path=FILE with no other input or --write")
            filename = text_input(tool, paths[0], None, zh)["path"]
        output = PurePosixPath(filename).name if scope == "biome-format" else "diagnostics.json"
    suffix = {
        **{key: default for key, (_, default) in DOCUMENTS.items()},
        "biome-format": output,
        "biome-lint": output,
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
        if tool == "mmdc":
            editor["label"] = "图表源码" if zh else "Diagram source"
            if zh:
                editor["value"] = (
                    "flowchart TD\n    A(起草) --> B{审核}\n    B --> C(修改)\n    C --> A\n    B --> D(发布)\n"
                )
        if tool == "tailwindcss":
            editor["label"] = "样式表" if zh else "Stylesheet"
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
        if flag == "--theme":
            field["optionLabels"] = (
                {"default": "默认", "neutral": "黑白", "dark": "深色", "forest": "森林"}
                if zh
                else {k: k.capitalize() for k in dec["choices"]}
            )
        if flag == "--indent-style":
            field["optionLabels"] = (
                {"tab": "制表符", "space": "空格"} if zh else {"tab": "Tabs", "space": "Spaces"}
            )
        if tool in DOCUMENTS and flag == "--input":
            if named:
                field.update(text_input(tool, source, sample, zh))
            else:
                field.update(kind="literal", stream="input")
        if "cluster" in p:
            field["cluster"] = p["cluster"]
        if kind == "output":
            field["stream"] = "output"
        for name in ("choices", "min", "max", "step", "fixed"):
            if name in dec and not (name == "fixed" and kind == "file"):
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
    if tool in DOCUMENTS:
        entry["pairedStreams"] = True
    if tool == "biome":
        entry["filename"] = filename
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
    if tool == "tesseract":
        extra.discard("ocr_languages")
    if tool in WASI_PORTS:
        extra -= {"directory", "fields", "examples", "more_options"}
    if extra:
        raise ValueError(f"Unsupported for WebAssembly: {', '.join(sorted(extra))}")
    if (
        not local and tool not in ENGINES and tool not in WASI_PORTS and tool not in ("rg", "git")
    ) or mode not in (
        "offline",
        "compact",
    ):
        raise ValueError("Choose a supported --tool with --offline or --compact")
    language = cfg.get("language", "en")
    timeout = cfg.get("timeout", 120 if tool in ("ffmpeg", "pandoc") else 30)
    if language not in ("en", "zh") or type(timeout) is not int or not 1 <= timeout <= 600:
        raise ValueError("Use en or zh and a timeout of 1 to 600 seconds")
    zh = language == "zh"
    if tool in WASI_PORTS:
        return prepare_port(cfg, mode, examples, timeout)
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
        title=cfg.get("title", tool.title() if tool in ("ruff", "biome") else tool),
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
    if tool in DOCUMENTS:
        spec["engine"]["package"] = engine.package
        spec["engine"]["abi"] = "dom" if tool == "mmdc" else "library"
        spec["title"] = cfg.get("title", "Mermaid" if tool == "mmdc" else "Tailwind CSS")
        action = ("Render diagram", "生成图表") if tool == "mmdc" else ("Compile CSS", "编译 CSS")
        spec["action"] = cfg.get("action", action[zh])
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
        if engine.package == "tesseract.js-core":
            assets["module"] += b"\nexport default TesseractCore;\n"
        if engine.package == "tailwindcss":
            # The publisher ships a self-contained CommonJS entry. Expose
            # only the compiler and the package's four public CSS imports.
            styles = {
                name: member(name + ".css").decode("utf8")
                for name in ("index", "preflight", "theme", "utilities")
            }
            assets["module"] = (
                b"const module={exports:{}};\n"
                + assets["module"]
                + b"\nexport const compile=module.exports.compile, styles="
                + json.dumps(styles, ensure_ascii=False).encode()
                + b";\n"
            )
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
        # @biomejs/wasm-web omits LICENSE-MIT from the npm tarball. Include
        # the upstream text at gitHead 691c06857888c5107cf320e5441cf38f5b6ec0dc.
        notices = (
            (ROOT / "licenses" / "biome.txt").read_bytes()
            if engine.package == "@biomejs/wasm-web"
            else member(engine.license)
        )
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
    if tool == "tesseract":
        from .ocr import model_assets

        assets.update(model_assets(app.spec["engine"]["models"]))
        scripts[1:1] = ["raster.js", "ocr.js"]
    if tool in ("wasi", "javascript"):
        zip_script = "../vendor/fflate-0.8.2.js"
        digest = "ceb540ec2c5685fb44567599da3ff3f72647cfd18e8e20d1b407c954b03807f6"
        if hashlib.sha256((WEB / zip_script).read_bytes()).hexdigest() != digest:
            raise ValueError("ZIP library checksum mismatch")
        scripts[:0] = [zip_script, "wasi-files.js"]
        more.append("fflate")
    pack = gzip_asset
    frames = {}
    if mode == "compact":
        scripts[:0] = ["../vendor/fzstd-0.1.1.min.js", "compact.js"]
        more.append("fzstd")
        pack = compact_asset
        frames = app.core.get("frames", {})
    for n in more:
        base = "notices" if n in ("jq", "onig", "go", "browser-wasi", "fflate") else "licenses"
        notices[n] = (ROOT / base / f"{n}.txt").read_text("utf8")
    return dict(
        spec=app.spec,
        **({"renderer": (WEB / "mermaid-frame.js").read_text("utf8")} if tool == "mmdc" else {}),
        **({"sourceZip": app.core["sourceZip"]} if tool == "git" else {}),
        stdin=app.samples.get("stdin"),
        samples=sample_assets(app.samples.get("files", {})),
        sources={},
        pool={},
        remote={},
        notices=notice_assets(notices),
        worker=";\n".join((WEB / name).read_text("utf8") for name in scripts),
        assets={k: compact_frame(frames[k]) if k in frames else pack(v) for k, v in assets.items()},
    )
