"""Reproduce the pinned WASI commands on a maintainer build machine only.

Compile in an isolated checkout. Cargo build scripts are executable code.
The installed builder only reads the resulting, hash-pinned resources.
"""

import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path

import zstandard
from build_rust_port import crates
from side_module import extract
from vendor_rg import VENDOR, wasi_licenses

DATA = Path(__file__).parent.resolve() / "commands"
SOURCES = {
    "nb-clean": (
        "nb-clean-6.0.0.crate",
        "https://static.crates.io/crates/nb-clean/nb-clean-6.0.0.crate",
        "1595a48ce43ba71357666012babc21b8c61754f098364a9a5ab611b10c213083",
    ),
    "csvtotable": (
        "csvtotable-3.2.0.tar.gz",
        "https://codeload.github.com/vividvilla/csvtotable/tar.gz/refs/tags/v3.2.0",
        "ddaf6b80a93792f641f69c4bece9203bb401c8ec08e2c9cbab8416971ea2e78b",
    ),
}


def build_notebook(args, source):
    work = source.parent
    deps = work / "vendor"
    for filename, digest, url in crates(source):
        if args.sources:
            print(filename, digest, url)
            continue
        extract(args.archives, deps, filename, digest)
        (deps / Path(filename).stem / ".cargo-checksum.json").write_text(
            json.dumps({"package": digest, "files": {}})
        )
    if args.sources:
        return
    if not args.wasi_licenses:
        raise ValueError("Use --wasi-licenses with the wasi-libc notices")
    if not subprocess.check_output(["rustc", "-V"]).startswith(b"rustc 1.101.0 "):
        raise ValueError("Use Rust 1.101.0")
    subprocess.run(
        ["patch", "-p1", "--fuzz=0", "-i", DATA / "nb-clean.patch"], cwd=source, check=True
    )
    home = work / "cargo"
    home.mkdir()
    (home / "config.toml").write_text(
        '[source.crates-io]\nreplace-with="vendor"\n[source.vendor]\ndirectory='
        + json.dumps(str(deps))
        + "\n"
    )
    env = dict(
        PATH=os.environ["PATH"],
        HOME=str(home),
        CARGO_HOME=str(home),
        CARGO_NET_OFFLINE="true",
        CARGO_TARGET_DIR=str(work / "target"),
        CARGO_ENCODED_RUSTFLAGS="\x1f".join(
            [
                f"--remap-path-prefix={work}=/build",
                "-Ccodegen-units=1",
                "-Copt-level=z",
                "-Cstrip=symbols",
            ]
        ),
    )
    common = ["--locked", "--offline", "--target", "wasm32-wasip1"]
    subprocess.run(["cargo", "build", "--release", *common], env=env, cwd=source, check=True)
    tree = subprocess.check_output(
        [
            "cargo",
            "tree",
            *common,
            "--edges",
            "normal,build",
            "--prefix",
            "none",
            "--format",
            "{p}@{l}",
        ],
        env=env,
        cwd=source,
        text=True,
    )
    notices = [
        "The WASI port uses upload paths inside a disposable filesystem without host links or permissions. See tools/commands/nb-clean.patch.",
        (source / "LICENSE").read_text(),
    ]
    for item in sorted({line.removesuffix(" (*)") for line in tree.splitlines()}):
        package, license = item.split("@")
        if package.startswith("nb-clean v6.0.0 ("):
            continue
        folder = deps / package.removesuffix(" (proc-macro)").replace(" v", "-")
        docs = sorted(
            p
            for p in folder.iterdir()
            if p.is_file()
            and p.name.upper() in {"LICENSE", "LICENSE-MIT", "LICENSE-UNICODE", "COPYING"}
        )
        if not docs:
            raise ValueError(f"Missing license for {package}")
        notices.append(f"{package} ({license})")
        notices.extend(f.read_text() for f in docs)
    notices.extend(wasi_licenses(args.wasi_licenses))
    return work / "target/wasm32-wasip1/release/nb-clean.wasm", notices


def frontend(args, table):
    lock = json.loads(re.sub(r",\s*([}\]])", r"\1", (table / "bun.lock").read_text()))
    for name, record in sorted(lock["packages"].items()):
        if name == "typescript":
            continue
        version = record[0].split("@")[1]
        filename = f"{name}-{version}.tgz"
        if args.sources:
            print(filename, record[-1], f"https://registry.npmjs.org/{name}/-/{filename}")
            continue
        archive = args.archives / filename
        digest = base64.b64encode(hashlib.sha512(archive.read_bytes()).digest()).decode()
        if record[-1] != "sha512-" + digest:
            raise ValueError("Mismatched " + name)
        root = table / "node_modules" / name
        with tarfile.open(archive) as bundle:
            for member in bundle:
                if not member.isfile():
                    continue
                relative = Path(member.name).relative_to("package")
                if ".." in relative.parts:
                    raise ValueError("Unexpected frontend source path")
                if (
                    relative.suffix not in (".js", ".json", ".css", ".mjs")
                    and relative.name != "License.txt"
                ):
                    continue
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as out:
                    out.write(bundle.extractfile(member).read())
        yield record[0] + "\n" + (root / "License.txt").read_text()


def build_table(args, source):
    table = source / "table"
    notices = [
        (source / "LICENSE").read_text(),
        (table / "LICENSE").read_text(),
        *frontend(args, table),
    ]
    if args.sources:
        print("Use go mod download in the verified csvtotable source root to populate GOMODCACHE.")
        return
    if subprocess.check_output(["go", "env", "GOVERSION"]).strip() != b"go1.27.5":
        raise ValueError("Use Go 1.27.5")
    if subprocess.check_output([args.esbuild, "--version"]).strip() != b"0.28.2":
        raise ValueError("Use esbuild 0.28.2")
    subprocess.run(
        [
            args.esbuild,
            "src/global.ts",
            "--bundle",
            "--minify",
            "--format=iife",
            "--outfile=dist/csvtotable-table.min.js",
        ],
        check=True,
        cwd=table,
    )
    env = dict(
        os.environ,
        GOENV="off",
        GOWORK="off",
        GOTOOLCHAIN="local",
        GOFLAGS="",
        GOOS="wasip1",
        GOARCH="wasm",
        CGO_ENABLED="0",
        GOPROXY="off",
    )

    def go(*cmd):
        return subprocess.check_output(["go", *cmd], cwd=source, env=env, text=True)

    go("mod", "verify")
    notices.append((Path(go("env", "GOROOT").strip()) / "LICENSE").read_text())
    packages = go(
        "list",
        "-mod=readonly",
        "-deps",
        "-f",
        "{{with .Module}}{{if not .Main}}{{.Path}}@{{.Version}} {{.Dir}}{{end}}{{end}}",
        ".",
    )
    for line in sorted(set(packages.splitlines()) - {""}):
        name, folder = line.split(" ", 1)
        docs = sorted(
            p
            for p in Path(folder).iterdir()
            if p.name.upper().startswith(("LICENSE", "NOTICE")) and p.is_file()
        )
        if not docs:
            raise ValueError(f"Missing license for {name}")
        notices.append(name)
        notices.extend(p.read_text() for p in docs)
    output = source.parent / "csvtotable.wasm"
    go(
        "build",
        "-buildvcs=false",
        "-mod=readonly",
        "-trimpath",
        "-ldflags=-s -w -buildid= -X main.version=3.2.0",
        "-o",
        output,
        ".",
    )
    return output, notices


def package(args, name):
    archive, url, digest = SOURCES[name]
    stem = archive.removesuffix(".crate").removesuffix(".tar.gz")
    if args.sources:
        print(archive, digest, url)
        if not (args.archives / archive).is_file():
            return
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        extract(args.archives, root, archive, digest)
        builder = build_notebook if name == "nb-clean" else build_table
        result = builder(args, root / stem)
        if args.sources:
            return
        output, notices = result
        wasm = output.read_bytes()
        if not wasm.startswith(b"\0asm") or str(root).encode() in wasm or b"/workspace/" in wasm:
            raise ValueError("Invalid or non-portable WASI command")
        notices[:0] = [
            stem,
            url,
            "Source SHA-256 " + digest,
            "Built for WASI Preview 1. See tools/build_wasi_ports.py.",
        ]
        for key, data in [
            ("wasm", wasm),
            ("help", (DATA / (name + ".help")).read_bytes()),
            ("notices", "\n\n".join(notices).encode()),
        ]:
            frame = zstandard.ZstdCompressor(level=18, write_checksum=True).compress(data)
            print(stem, key, len(data), len(frame), hashlib.sha256(data).hexdigest(), flush=True)
            (args.output / (stem + "." + key + ".zst")).write_bytes(frame)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path)
    parser.add_argument("--only", choices=SOURCES)
    parser.add_argument("--sources", action="store_true")
    parser.add_argument("--output", type=Path, default=VENDOR)
    parser.add_argument("--wasi-licenses", type=Path)
    parser.add_argument("--esbuild", default="esbuild")
    args = parser.parse_args()
    for name in [args.only] if args.only else SOURCES:
        package(args, name)


if __name__ == "__main__":
    main()
