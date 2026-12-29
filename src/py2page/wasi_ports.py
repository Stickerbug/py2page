"""Small registry of release-specific, offline WASI command builds.

The builder never runs a compiler for these tools. See tools/build_wasi_ports.py
for source builds, or tools/typescript_options.py for the published compiler.
"""

import hashlib
import io
import shlex
import tarfile
from dataclasses import dataclass

import zstandard as zstd

from .build import ROOT
from .helptext import declarations, usage_patterns
from .wasm_interface import check_interface


@dataclass(frozen=True)
class Command:
    version: str
    source: str
    source_sha256: str
    wasm: str
    help: str
    notices: str
    sample: str
    example: tuple[str, ...]
    description: tuple[str, str]
    # A published WASI build is fetched only for the corresponding tool.
    npm: str = ""
    member: str = ""
    native_failure: str = ""


WASI_PORTS = {
    "tsc": Command(
        "7.1.2",
        "https://registry.npmjs.org/@typescript/typescript-wasip1-wasm/-/typescript-wasip1-wasm-7.1.2.tgz",
        "fcd550f94e5b5a4a5b47b004b0620f5cdd8de4cb8fd2f1b028bb76b07bebcbcd",
        "7ced7522c4c085a939ae98c8ebc0c5ca4b182f05f56bf33eba8f71b797c7c8ed",
        "3a65653a861bdd2f102773297e357874bf369d07555a0c1e32171b2704260120",
        "b1f9442377fc5592f53c805597ac3a88977946f4f8f8449c22eef710cc9ba15f",
        "index.ts",
        ("--target", "es2022", "{input}"),
        (
            "Compile TypeScript to JavaScript. Check diagnostics and download the emitted files.",
            "把 TypeScript 编译为 JavaScript，查看类型错误并下载生成的文件。",
        ),
        npm="typescript",
        member="lib/tsc.wasm",
        native_failure="Unable to resolve @typescript/typescript-linux-wasm32",
    ),
    "nb-clean": Command(
        "6.0.0",
        "https://static.crates.io/crates/nb-clean/nb-clean-6.0.0.crate",
        "1595a48ce43ba71357666012babc21b8c61754f098364a9a5ab611b10c213083",
        "79f2c5bf24e0b2077fb05b3806373d009e07648c0dfc9e0d6a312a5b1a24d4cd",
        "b4578a40a276504bab181de44d964128d40e2bb244705c52c274ce6d28087bae",
        "41311492dd39baaa957fc14e744cd96f5e0a95085ba0c2ad94006a12977191c6",
        "notebook.ipynb",
        ("clean", "{input}"),
        (
            "Clean a local copy of a Jupyter notebook before sharing it.",
            "在本机清理 Jupyter 笔记本副本，再分享给他人。",
        ),
    ),
    "csvtotable": Command(
        "3.2.0",
        "https://codeload.github.com/vividvilla/csvtotable/tar.gz/refs/tags/v3.2.0",
        "ddaf6b80a93792f641f69c4bece9203bb401c8ec08e2c9cbab8416971ea2e78b",
        "07aac6af13a5f403a844abcde36c04497b83b9e4f2d7ea7e7200f082d04f52bb",
        "cfa63dc832544e3b395fca851a098e905508b345729d7686e54c71d4b7b54ed5",
        "a43e8dc446c8b230d808948e26f0b7f747cd657263078c02673e547f22354ce7",
        "table.csv",
        ("{input}", "table.html"),
        (
            "Turn a CSV into a searchable HTML table. Open downloaded pages only from trusted inputs.",
            "把 CSV 转成可搜索的 HTML 表格。请仅打开由可信数据生成的网页。",
        ),
    ),
}


def read_resource(name, port, kind):
    limit = (32 if kind == "wasm" else 2) << 20
    path = ROOT / "vendor" / f"{name}-{port.version}.{kind}.zst"
    if path.stat().st_size > limit:
        raise ValueError(f"Oversized {name} {kind} resource")
    frame = path.read_bytes()
    try:
        if not 0 < zstd.frame_content_size(frame) <= limit:
            raise ValueError(f"Unexpected {name} {kind} size")
        data = zstd.ZstdDecompressor(max_window_size=32768).decompress(
            frame, max_output_size=limit, allow_extra_data=False
        )
    except zstd.ZstdError as exc:
        raise ValueError(f"Invalid {name} {kind} resource") from exc
    if hashlib.sha256(data).hexdigest() != getattr(port, kind):
        raise ValueError(f"{name} {kind} checksum mismatch")
    return data, frame


def published_command(port):
    """Read a pinned publisher build. Its outer digest is checked before decompression."""
    from .packages import fetch

    data = fetch(port.source, port.source_sha256)
    limits = {port.member: 64 << 20, "LICENSE": 1 << 20, "NOTICE.txt": 1 << 20}
    files = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz") as archive:
        for item in archive:
            path = item.name.removeprefix("package/")
            if path in limits:
                if not item.isfile() or path in files or not 0 < item.size <= limits[path]:
                    raise ValueError(f"Invalid published WASI resource: {path}")
                files[path] = archive.extractfile(item).read()
    if files.keys() != limits.keys():
        raise ValueError("Incomplete published WASI distribution")
    wasm = files[port.member]
    notices = files["LICENSE"] + b"\n\n" + files["NOTICE.txt"]
    for value, digest in ((wasm, port.wasm), (notices, port.notices)):
        if hashlib.sha256(value).hexdigest() != digest:
            raise ValueError("Published WASI resource checksum mismatch")
    return wasm, notices.decode("utf8")


def prepare_port(cfg, mode, examples, timeout):
    from .wasi import examples_for, wasi_app

    name = cfg["tool"]
    port = WASI_PORTS[name]
    help_text = read_resource(name, port, "help")[0].decode("utf8")
    options, ambiguous = declarations(help_text)
    warnings = ["Ambiguous declarations: " + ", ".join(ambiguous)] if ambiguous else []
    cfg = dict(cfg, _usage=usage_patterns(help_text))
    zh = cfg.get("language") == "zh"
    cfg.setdefault("description", port.description[zh])
    if not examples and "examples" not in cfg:
        samples = cfg.get("sample")
        sample = samples[0].name if samples else port.sample
        parts = [sample if item == "{input}" else item for item in port.example]
        examples = [shlex.join([name, *parts])]
    if name == "tsc":
        cfg.setdefault("title", "TypeScript")
        cfg.setdefault("action", "编译" if zh else "Compile")
        for option in options:
            if option["arity"] == 0:
                option.update(booleanOperand=True, suggestions=["true", "false"])
            if option["flag"] in ("--outDir", "--outFile", "--declarationDir", "--tsBuildInfoFile"):
                option["destination"] = True
            if option["flag"] in ("--init", "--build", "--all", "--clean", "--force", "--dry"):
                option["explicitOnly"] = True
    if name == "nb-clean":
        cfg["_subcommands"] = ("clean", "check")
    for item in examples_for(cfg, examples, name):
        words = shlex.split(item["command"])[1:]
        if name == "tsc" and any(w.lower() in ("--watch", "-w", "--lsp", "--api") for w in words):
            raise ValueError(
                "Use a one-shot tsc compile. Watch mode and server processes cannot run in this page."
            )
        if name == "nb-clean" and words[:1] in (["add-filter"], ["remove-filter"]):
            raise ValueError("Git filters require a local repository. Use nb-clean clean or check.")
        if name == "csvtotable" and any(
            word.partition("=")[0] in ("--serve", "-s") for word in words
        ):
            raise ValueError("A browser cannot run a local server. Supply an output HTML filename.")
    if port.member:
        blob, license_text = published_command(port)
        frame = None
    else:
        blob, frame = read_resource(name, port, "wasm")
        license_text = read_resource(name, port, "notices")[0].decode("utf8")
    check_interface(blob)
    notices = {name: license_text}
    if len(blob) > 12 << 20 and "timeout" not in cfg:
        timeout = 120
    app = wasi_app(
        cfg, mode, examples, timeout, name, blob, port.source, options, notices, warnings
    )
    engine = app.spec["engine"]
    engine.update(
        version=port.version,
        sourceSha256=port.source_sha256,
        note=("Upstream WASI Preview 1 · " if port.member else "Recompiled for WASI Preview 1 · ")
        + engine["note"],
    )
    if mode == "compact" and frame is not None:
        app.core["frames"] = {"wasm": frame}
    return app
