"""Small registry of release-specific, offline WASI command builds.

The builder never runs a compiler for these tools. See tools/build_wasi_ports.py
for verified inputs, the complete build recipe and bundled license collection.
"""

import hashlib
import shlex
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


WASI_PORTS = {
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
    if name == "nb-clean":
        cfg["_subcommands"] = ("clean", "check")
    for item in examples_for(cfg, examples, name):
        words = shlex.split(item["command"])[1:]
        if name == "nb-clean" and words[:1] in (["add-filter"], ["remove-filter"]):
            raise ValueError("Git filters require a local repository. Use nb-clean clean or check.")
        if name == "csvtotable" and any(
            word.partition("=")[0] in ("--serve", "-s") for word in words
        ):
            raise ValueError("A browser cannot run a local server. Supply an output HTML filename.")
    blob, frame = read_resource(name, port, "wasm")
    check_interface(blob)
    notices = {name: read_resource(name, port, "notices")[0].decode("utf8")}
    if len(blob) > 12 << 20 and "timeout" not in cfg:
        timeout = 120
    app = wasi_app(
        cfg, mode, examples, timeout, name, blob, port.source, options, notices, warnings
    )
    engine = app.spec["engine"]
    engine.update(
        version=port.version,
        sourceSha256=port.source_sha256,
        note="Recompiled for WASI Preview 1 · " + engine["note"],
    )
    if mode == "compact":
        app.core["frames"] = {"wasm": frame}
    return app
