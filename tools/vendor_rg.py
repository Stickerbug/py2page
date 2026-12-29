"""Maintainer-only packaging of an already compiled, audited ripgrep release.

Run with the build toolchain and cargo's offline sources still available.
No Rust compiler or downloads are needed to build a page from the wheel.
"""

import argparse
import hashlib
import html
import json
import re
import subprocess
from pathlib import Path

import zstandard

VERSION = "15.2.0"
VENDOR = Path(__file__).resolve().parents[1] / "src/py2page/vendor"


def rust_licenses(root):
    # Keep the full copyright inventory but store identical license bodies once.
    raw = (root / "COPYRIGHT-library.html").read_text("utf8")
    bodies = {}

    def link(m):
        text = html.unescape(m[1])
        return " [license " + str(bodies.setdefault(text, len(bodies) + 1)) + "] "

    indexed = re.sub(r"<pre>(.*?)</pre>", link, raw, flags=re.S)
    text = html.unescape(re.sub("<[^>]+>", "", indexed))
    yield re.sub(r"\n\s*\n", "\n", text)
    for body, i in bodies.items():
        yield f"[license {i}]\n{body}"
    for name in ("MIT", "Apache-2.0", "LLVM-exception"):
        yield (root / "licenses" / (name + ".txt")).read_text("utf8")


def notices(source, wasi):
    def cargo(args):
        return subprocess.check_output(
            ["cargo", *args, "--locked", "--offline"], cwd=source, text=True
        )

    deps = cargo(
        [
            "tree",
            "--target",
            "wasm32-wasip1",
            "--edges",
            "normal",
            "--prefix",
            "none",
            "--no-dedupe",
        ]
    )
    data = json.loads(
        cargo(["metadata", "--format-version", "1", "--filter-platform", "wasm32-wasip1"])
    )
    crates = {tuple(line.split()[:2]) for line in deps.splitlines()}
    assert ("ripgrep", "v" + VERSION) in crates
    yield "ripgrep " + VERSION + " · https://github.com/BurntSushi/ripgrep/tree/" + VERSION
    for row in data["packages"]:
        pair = row["name"], "v" + row["version"]
        if pair not in crates:
            continue
        crates.remove(pair)
        yield " ".join(pair)
        root = Path(row["manifest_path"]).parent
        if root.is_relative_to(source) and root != source:
            root = source
        license = root / "LICENSE-MIT"
        if not license.exists():
            license = root / "LICENSE"
        yield license.read_text("utf8")
        if (root / "LICENSE-WHATWG").is_file():
            yield (root / "LICENSE-WHATWG").read_text("utf8")
    if crates:
        raise ValueError(f"Missing crate metadata for {crates}")
    yield from wasi_licenses(wasi)


def wasi_licenses(wasi):
    yield "wasi-libc · https://github.com/WebAssembly/wasi-libc"
    for name in (
        "LICENSE",
        "LICENSE-APACHE",
        "LICENSE-APACHE-LLVM",
        "LICENSE-MIT",
        "libc-bottom-half_cloudlibc_LICENSE",
        "libc-top-half_musl_COPYRIGHT",
        "fts_musl-fts_COPYING",
    ):
        yield (wasi / name).read_text("utf8")
    sysroot = Path(subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip())
    yield from rust_licenses(sysroot / "share/doc/rust")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("wasi_licenses", type=Path)
    p.add_argument("help_text", type=Path)
    args = p.parse_args()
    source = args.source.resolve()
    wasm = (source / "target/wasm32-wasip1/release/rg.wasm").read_bytes()
    if not wasm.startswith(b"\0asm") or any(
        path in wasm for path in (b"/workspace/", b"/home/", b"/Users/")
    ):
        raise ValueError("Use a WASI command and remap build paths with rustc")
    help_text = args.help_text.read_bytes()
    if not help_text.startswith(("ripgrep " + VERSION).encode()):
        raise ValueError("Capture --help from the matching ripgrep release")
    body = "\n\n".join(notices(source, args.wasi_licenses)).encode()
    for kind, content in (("wasm", wasm), ("help", help_text), ("notices", body)):
        frame = zstandard.ZstdCompressor(level=18, write_checksum=True).compress(content)
        print(kind, hashlib.sha256(content).hexdigest(), len(frame))
        (VENDOR / f"rg-{VERSION}.{kind}.zst").write_bytes(frame)


if __name__ == "__main__":
    main()
