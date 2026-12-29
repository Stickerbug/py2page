"""Rebuild the optional browser codec with Zig 0.16.0 and the Brotli 1.2.1 PyPI sdist.

    python tools/build_brotli.py /path/to/zig /path/to/brotli-1.2.1.tar.gz

The application builder and browser do not need either input. No package hooks run.
"""

import argparse
import hashlib
import subprocess
import tarfile
import tempfile
from pathlib import Path

import zstandard

SOURCE = "02b2f7b5a83485efe448a44ddf7983def05c3bb1dcf917d4f7154070260e13de"
PACKAGE = Path(__file__).resolve().parents[1] / "src/py2page"
WASI = (
    "LICENSE",
    "LICENSE-MIT",
    "LICENSE-APACHE",
    "LICENSE-APACHE-LLVM",
    "libc-top-half/musl/COPYRIGHT",
    "libc-bottom-half/cloudlibc/LICENSE",
)
EXPORTS = (
    "malloc",
    "free",
    "BrotliEncoderMaxCompressedSize",
    "BrotliEncoderCompress",
    "BrotliDecoderDecompress",
)


def build(zig, source, root):
    if hashlib.sha256(source.read_bytes()).hexdigest() != SOURCE:
        raise ValueError("Expected the Brotli 1.2.1 source archive from PyPI")
    if subprocess.check_output([zig, "version"]).strip() != b"0.16.0":
        raise ValueError("Use Zig 0.16.0")
    with tarfile.open(source) as archive:
        for member in archive:
            path = Path(member.name).relative_to("brotli-1.2.1")
            if not member.isfile() or ".." in path.parts or path.is_absolute():
                continue
            if path == Path("LICENSE") or (
                path.parts[0] == "c" and path.suffix in {".c", ".h", ".inc"}
            ):
                target = root / path
                target.parent.mkdir(exist_ok=True, parents=True)
                target.write_bytes(archive.extractfile(member).read())
    output = root / "brotli.wasm"
    subprocess.run(
        [
            zig,
            "cc",
            "-target",
            "wasm32-wasi",
            "-Oz",
            "-fno-ident",
            "-DNDEBUG",
            "-DBROTLI_BUILD_PORTABLE",
            "-Ic/include",
            "-mexec-model=reactor",
            "-Wl,--strip-all",
            "-Wl,--max-memory=268435456",
            "-Wl,-z,stack-size=1048576",
            *("-Wl,--export=" + n for n in EXPORTS),
            *(
                str(p.relative_to(root))
                for name in ("common", "enc", "dec")
                for p in sorted((root / "c" / name).glob("*.c"))
            ),
            "-o",
            output,
        ],
        cwd=root,
        check=True,
    )
    data = output.read_bytes()
    toolchain = zig.parent
    notices = [
        "Brotli 1.2.1 · https://github.com/google/brotli",
        (root / "LICENSE").read_text(encoding="utf8"),
        "Zig 0.16.0 · WASI libc · LLVM runtime libraries",
    ]
    for path in [toolchain / "LICENSE", *(toolchain / "lib/libc/wasi" / name for name in WASI)]:
        notices.append(
            f"{path.relative_to(toolchain).as_posix()}\n{path.read_text(encoding='utf8')}"
        )
    (PACKAGE / "licenses/brotli.txt").write_text("\n\n".join(notices), encoding="utf8")
    bundle = zstandard.ZstdCompressor(level=18).compress(data)
    (PACKAGE / "vendor/brotli-1.2.1.wasm.zst").write_bytes(bundle)
    print(hashlib.sha256(data).hexdigest(), len(bundle))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zig", type=Path)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        build(args.zig.resolve(), args.source, Path(work))
