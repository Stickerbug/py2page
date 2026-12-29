"""Build pinned, single-threaded Emscripten side modules with Zig's LLVM tools.

These helpers are for maintainers. They never run in a user's py2page build.
"""

import hashlib
import re
import shutil
import subprocess
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import zstandard

PACKAGE = Path(__file__).resolve().parents[1] / "src/py2page"
EMSCRIPTEN = "emscripten-5.0.3"
HEADERS = (
    "https://codeload.github.com/emscripten-core/emscripten/tar.gz/refs/tags/5.0.3",
    "b32ce4192bae12f15b06b1eec67b7ea6ac8ae809fc81230a43354c3c24251360",
)


def extract(repository, work, name, digest):
    """Copy regular files only, from a verified source archive."""
    source = repository / name
    if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected source archive digest for {name}")
    with tarfile.open(source) as archive:
        for member in archive:
            if not member.isfile():
                continue
            target = Path(member.name)
            if target.is_absolute() or ".." in target.parts:
                raise ValueError(f"Unexpected source path {member.name}")
            if name.startswith("emscripten-") and target.parts[1] not in ("system", "LICENSE"):
                continue
            dest = work / target
            dest.parent.mkdir(exist_ok=True, parents=True)
            with dest.open("xb") as output:
                shutil.copyfileobj(archive.extractfile(member), output)


def setup(zig, repository, work, *, cpp=False):
    if subprocess.check_output([zig, "version"]).strip() != b"0.16.0":
        raise ValueError("Use Zig 0.16.0")
    extract(repository, work, EMSCRIPTEN + ".tar.gz", HEADERS[1])
    # Follow Emscripten 5.0.3 tools/system_libs.py install_system_headers.
    root = work / EMSCRIPTEN / "system"
    dest = work / "include"
    for path in (
        "include",
        "lib/compiler-rt/include",
        "lib/libunwind/include",
        "lib/libc/musl/arch/generic",
        "lib/libc/musl/arch/emscripten",
        "lib/libc/musl/include",
    ):
        shutil.copytree(root / path, dest, dirs_exist_ok=True)
    if cpp:
        for path in ("lib/libcxx/include", "lib/libcxxabi/include"):
            shutil.copytree(root / path, dest / "c++/v1", dirs_exist_ok=True)
    (dest / "emscripten/version.h").write_text(
        "#define __EMSCRIPTEN_MAJOR__ 5\n#define __EMSCRIPTEN_MINOR__ 0\n#define __EMSCRIPTEN_TINY__ 3\n",
        encoding="utf8",
    )
    (work / "obj").mkdir()


def compile_library(zig, work, sources, flags, exports, soname, *, std="c++17"):
    """All symbols except the public entry points bind inside this one library."""

    def build(pair):
        i, file = pair
        obj = f"obj/{i:04d}.o"
        extra = []
        if file.suffix in {".cc", ".cpp", ".cxx"}:
            extra = [
                "-std=" + std,
                "-fexceptions",
                "-fcxx-exceptions",
                "-isystem",
                "include/c++/v1",
                "-fvisibility=hidden",
                "-fvisibility-inlines-hidden",
            ]
        args = [
            zig,
            "clang",
            "-target",
            "wasm32-unknown-emscripten",
            "-fvisibility=default",
            "-fPIC",
            "-Oz",
            "-ffunction-sections",
            "-fdata-sections",
            "-fno-ident",
            "-DNDEBUG",
            "-D_GNU_SOURCE",
            "-D_LARGEFILE64_SOURCE=1",
            "-fwasm-exceptions",
            "-mllvm",
            "-wasm-enable-sjlj",
            *extra,
            "-isystem",
            zig.parent / "lib/include",
            "-isystem",
            "include",
            "-idirafter",
            "include/compat",
            "-Iobj",
            *flags,
            "-c",
            file,
            "-o",
            obj,
        ]
        subprocess.run(args, cwd=work, check=True)
        return obj

    with ThreadPoolExecutor(4) as pool:
        objects = list(pool.map(build, enumerate(sources)))
    subprocess.run(
        [
            zig,
            "wasm-ld",
            "--no-entry",
            "--experimental-pic",
            "--shared",
            # Without the constructors a library can load but leave dispatch tables empty.
            "--export=__wasm_call_ctors",
            "--no-export-dynamic",
            "--Bsymbolic",
            *("--export-if-defined=" + name for name in sorted(exports)),
            "--strip-all",
            "--unresolved-symbols=import-dynamic",
            "--allow-undefined",
            *objects,
            "-o",
            soname,
        ],
        cwd=work,
        check=True,
    )
    return (work / soname).read_bytes()


def save(work, name, version, data, notices):
    licenses = [*notices, "Emscripten headers · " + HEADERS[0] + "\nSHA-256 " + HEADERS[1]]
    for file in ("LICENSE", "system/lib/libc/musl/COPYRIGHT"):
        licenses.append((work / EMSCRIPTEN / file).read_text(encoding="utf8"))
    (PACKAGE / "licenses" / (name + ".txt")).write_text(
        "\n\n".join(re.sub(r"[ \t]+$", "", s.strip(), flags=re.M) for s in licenses) + "\n",
        encoding="utf8",
    )
    archive = zstandard.ZstdCompressor(level=18).compress(data)
    (PACKAGE / "vendor" / f"{name}-{version}.wasm.zst").write_bytes(archive)
    print(name, version, hashlib.sha256(data).hexdigest(), len(data), len(archive))
