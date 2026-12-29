"""Rebuild the precompiled browser wheels from verified upstream sources.

Run with --sources for the exact inputs. The ordinary py2page build does not
run this tool, invoke any package build hooks or need Zig.
"""

import argparse
import base64
import hashlib
import io
import re
import tempfile
import zipfile
from pathlib import Path

import build_re2
import zstandard
from side_module import EMSCRIPTEN, HEADERS, PACKAGE, compile_library, extract, setup

XBUILD = (
    "xbuildenv-314.0.8.tar.bz2",
    "4dc1904011077281827f607c59aa0547e08ad26f307a4c7ab7382d6c95ed3cd9",
)
ABI = "cp314-cp314-pyemscripten_2026_0_wasm32"
SOURCES = {
    "google_re2": (
        "1.1.20261208",
        "5698d1fd7936d13267d16234db874856c8b8ee85764b9537cfc7d4c09ef82951",
    ),
    "brotli": ("1.2.1", "02b2f7b5a83485efe448a44ddf7983def05c3bb1dcf917d4f7154070260e13de"),
    "pyinstrument": ("5.1.4", "131c424866d4aba7cf758a5f355cbb34eee6112f0f67cfb3d167e52c54874acb"),
    "pybcj": ("1.0.8", "6818270692912d47e81ccd777b7d0ed2ad3a19ef7aaead3735b38048c80bf368"),
    "inflate64": ("1.1.1", "cad470c94419125685272faff1916dfea5b08fb3955ca3ffe04bfcd7f84e4d6e"),
    "pyppmd": ("1.3.3", "c988577567e013445d32e1beeb4b9713bace51a418a7596d353ed139c906b18c"),
    "libsass": ("0.23.0", "6f209955ede26684e76912caf329f4ccb57e4a043fd77fe0e7348dd9574f1880"),
    "skia_pathops": ("0.9.2", "4b6d8459f6f4a69282cb26fca0c2bb0b321cc58a9bf9cc6579a52a391edc0319"),
    "turbohtml": ("1.18.2", "2f529bcc3236d7036783d87eddb1ad7fba3e66d62f063fd46cc67a60ac3d3d89"),
    "zopfli": ("0.4.3", "d3a50f91a13cea9bafe025de8fd87a005eb26de02a4f0c193127ddbf23ac8ebe"),
}
PYTHON_INCLUDE = "xbuildenv/pyodide-root/cpython/installs/python-3.14.2/include/python3.14"


def write_wheel(dist, files):
    metadata = dist + ".dist-info/"
    files[metadata + "WHEEL"] = (
        "Wheel-Version: 1.0\nGenerator: tools/build_ports.py\nRoot-Is-Purelib: false\nTag: "
        + ABI
        + "\n"
    ).encode()
    record = metadata + "RECORD"
    rows = []
    for name, data in sorted(files.items()):
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
        rows.append(f"{name},sha256={digest},{len(data)}\n")
    files[record] = ("".join(rows) + record + ",,\n").encode()
    binary = io.BytesIO()
    # Stored ZIP with fixed timestamps keeps its hash independent of zlib.
    with zipfile.ZipFile(binary, "w") as archive:
        for key, value in sorted(files.items()):
            info = zipfile.ZipInfo(key)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, value)
    data = binary.getvalue()
    frame = zstandard.ZstdCompressor(level=18).compress(data)
    filename = dist + "-" + ABI + ".whl"
    print(filename, hashlib.sha256(data).hexdigest(), len(data), len(frame), flush=True)
    (PACKAGE / "vendor" / (filename + ".zst")).write_bytes(frame)


def libsass(root, compile_port):
    src = root / "libsass"
    files = sorted(
        p
        for subdir in ("include", "src")
        for p in (src / subdir).rglob("*")
        if p.suffix in (".cpp", ".c")
    )
    assert len(files) == 66
    version = (root / ".libsass-upstream-version").read_text().strip()
    result = compile_port(
        "_sass",
        [root / "_sass.c", *files],
        [
            "-I" + str(src.relative_to(root.parent) / "include"),
            "-DPy_LIMITED_API",
            '-DLIBSASS_VERSION="' + version + '"',
        ],
        std="gnu++14",
    )
    content = {
        "_sass.so": result,
        "sass.py": (root / "sass.py").read_bytes(),
        "pysassc.py": (root / "pysassc.py").read_bytes(),
    }
    for p in (root / "sassutils").glob("*.py"):
        content[p.relative_to(root).as_posix()] = p.read_bytes()
    notices = [
        (root / "LICENSE").read_text(),
        (PACKAGE / "licenses/libsass.txt").read_text(),
        "sass2scss · Copyright (c) Marcel Greter · MIT",
        (src / "src/json.cpp").read_text().split("*/")[0] + "*/",
        (src / "src/utf8/checked.h").read_text().split("*/")[0] + "*/",
        "MurmurHash2 and libb64 are public domain.",
    ]
    return content, notices


def skia_pathops(root, compile_port):
    src = root / "src"
    sk = src / "cpp/skia-builder/skia"
    base = sk.relative_to(root.parent)
    flags = [
        "-I" + str(base),
        "-I" + str(base / "src"),
        "-DSK_SUPPORT_UNSPANNED_APIS=1",
        "-DPy_LIMITED_API=0x030A0000",
        "-DSK_RELEASE",
        "-DSK_DISABLE_TRACING",
        "-DSK_DISABLE_EFFECT_DESERIALIZATION=1",
    ]
    # Path operations and their geometry dependencies only. No font, GPU,
    # network, display or image codecs are needed for the pathops binding.
    parts = """pathops/* core/SkPath* core/SkContour* core/SkStroke* core/SkPaint*
    core/SkRef* core/SkPoint* core/SkRect* core/SkM44 core/SkIDChangeListener
    core/SkString* utils/SkDashPath core/SkMatrix* core/SkGeometry core/SkMath*
    core/SkRegion* core/SkRRect core/SkLineClipper core/SkEdgeClipper core/SkCubic*
    base/* ports/SkMemory_malloc ports/SkDebug_stdio utils/SkParsePath effects/SkDashPathEffect"""
    sources = [src / "python/pathops/_pathops.cpp"]
    for part in parts.split():
        sources += sorted((sk / "src").glob(part + ".cpp"))
    files = list(dict.fromkeys(sources))
    assert len(files) == 101
    result = compile_port("_pathops", files, flags)
    content = {"pathops/_pathops.so": result}
    for p in (src / "python/pathops").glob("*.py"):
        content[p.relative_to(src / "python").as_posix()] = p.read_bytes()
    return content, [(root / "LICENSE").read_text(), (sk / "LICENSE").read_text()]


def zopfli(root, compile_port):
    files = re.findall(
        r'"((?:zopfli/src/|src/)[\w/]+\.(?:c|cc|cpp))"', (root / "setup.py").read_text()
    )
    files = [root / p for p in dict.fromkeys(files)]
    assert len(files) == 16
    result = compile_port("zopfli", files, ["-DPy_LIMITED_API=0x030a0000"])
    content = {"zopfli/zopfli.so": result}
    for p in (root / "src/zopfli").glob("*.py"):
        content[p.relative_to(root / "src").as_posix()] = p.read_bytes()
    lode = root / "zopfli/src/zopflipng/lodepng/lodepng.cpp"
    return content, [(root / "COPYING").read_text(), lode.read_text().split("*/")[0] + "*/"]


def python_files(folder):
    return {
        p.relative_to(folder.parent).as_posix(): p.read_bytes()
        for p in folder.rglob("*")
        if p.is_file() and p.suffix in (".py", ".pyi", ".typed") and "cffi" not in p.parts
    }


def pyinstrument(root, compile_port):
    src = root / "pyinstrument"
    content = python_files(src)
    for file in (src / "renderers/html_resources").glob("app.*"):
        content[file.relative_to(root).as_posix()] = file.read_bytes()
    content["pyinstrument/low_level/stat_profile.so"] = compile_port(
        "stat_profile", sorted((src / "low_level").glob("*.c")), []
    )
    content[root.name + ".dist-info/entry_points.txt"] = (
        b"[console_scripts]\npyinstrument=pyinstrument.__main__:main\n"
    )
    return content, [(root / "LICENSE").read_text()]


def brotli(root, compile_port):
    sources = [
        root / p for p in re.findall(r'"((?:python|c)/[^"]+\.c)"', (root / "setup.py").read_text())
    ]
    assert len(sources) == 36
    lib = compile_port("_brotli", sources, ["-I" + root.name + "/c/include"])
    return {"_brotli.so": lib, "brotli.py": (root / "python/brotli.py").read_bytes()}, [
        (root / "LICENSE").read_text()
    ]


def turbohtml(root, compile_port):
    src = root / "src/turbohtml"
    manifest = (root / "meson.build").read_text().split("py.extension_module(", 1)[1]
    sources = [root / p for p in re.findall(r"'(src/turbohtml/_c/[\w/]+\.c)'", manifest)]
    if not 70 <= len(sources) <= 85:
        raise ValueError("Unexpected turbohtml source list")
    # This pinned release calls th_stack_floor even on non-POSIX targets.
    # Use the low end of the actual downward-growing WebAssembly stack.
    (root.parent / "obj/stack_wasm.h").write_text(
        "#include <emscripten/stack.h>\n#define TH_STACK_FLOOR 1\n"
        "static inline uintptr_t th_stack_floor(void) {\n"
        "  return emscripten_stack_get_end() + 64 * 1024;\n}\n"
    )
    content = python_files(src)
    content["turbohtml/_html.so"] = compile_port(
        "_html",
        sources,
        [
            "-DTH_FORCE_SCALAR",
            "-include",
            "obj/stack_wasm.h",
            "-I" + root.name + "/src/turbohtml/_c",
        ],
    )
    content[root.name + ".dist-info/entry_points.txt"] = (
        b"[console_scripts]\nturbohtml=turbohtml.__main__:main\n"
    )
    return content, [
        path.read_text()
        for path in [root / "LICENSE", *sorted((root / "licenses").glob("LICENSE*"))]
    ]


def archive_codecs(root, compile_port):
    name = root.name.split("-")[0]
    package, paths, inc, extension, licenses = {
        "pybcj": ("bcj", "ext", "ext", "_bcj", ("LICENSE",)),
        "inflate64": (
            "inflate64",
            "lib ext",
            "lib ext",
            "_inflate64",
            ("COPYING", "docs/LICENSES.txt"),
        ),
        "pyppmd": (
            "pyppmd",
            "ext lib/buffer lib/ppmd",
            "lib/ppmd lib/buffer",
            "c/_ppmd",
            ("LICENSE", "docs/license_notices.rst"),
        ),
    }[name]
    notices = [(root / path).read_text() for path in licenses]
    src = root / "src"
    if name == "pyppmd":
        # Ppmd_thread_decode waits unconditionally even if pthread_create
        # fails. Do not let a PPMd stream deadlock a single-threaded worker.
        binding = src / "ext/_ppmdmodule.c"
        text = binding.read_text()
        for version in ("7", "8"):
            marker = f"Ppmd{version}Decoder_decode(Ppmd{version}Decoder *self,  PyObject *args, PyObject *kwargs) {{"
            assert text.count(marker) == 1
            text = text.replace(
                marker,
                marker
                + '\n    PyErr_SetString(PyExc_NotImplementedError, "PPMd decoding requires native threads");\n    return NULL;',
            )
        binding.write_text(text)
        notices.append(
            "2026-12-29: Ppmd7Decoder_decode and Ppmd8Decoder_decode in src/ext/_ppmdmodule.c now raise NotImplementedError before starting native threads. See tools/build_ports.py."
        )
    sources = [p for part in paths.split() for p in sorted((src / part).glob("*.c"))]
    flags = ["-I" + root.name + "/src/" + part for part in inc.split()]
    content = python_files(src / package)
    content[package + "/" + extension + ".so"] = compile_port(Path(extension).name, sources, flags)
    return content, notices


def build(zig, repository, work, ports):
    setup(zig, repository, work, cpp=True)
    extract(repository, work, *XBUILD)

    def compile_port(name, sources, flags, *, std="c++17"):
        binary = compile_library(
            zig,
            work,
            [p.relative_to(work) for p in sources],
            ["-I" + PYTHON_INCLUDE, *flags],
            ["PyInit_" + name],
            name + ".so",
            std=std,
        )
        if ("PyInit_" + name).encode() not in binary:
            raise ValueError("Missing extension initializer")
        return binary

    for package in ports:
        version, digest = SOURCES[package]
        dist = package + "-" + version
        extract(repository, work, dist + ".tar.gz", digest)
        root = work / dist
        builder = {
            "google_re2": lambda root, compile_port: build_re2.extension(
                repository, root, compile_port
            ),
            "libsass": libsass,
            "skia_pathops": skia_pathops,
            "zopfli": zopfli,
            "pyinstrument": pyinstrument,
            "brotli": brotli,
            "turbohtml": turbohtml,
            "inflate64": archive_codecs,
            "pybcj": archive_codecs,
            "pyppmd": archive_codecs,
        }[package]
        files, notices = builder(root, compile_port)
        info = dist + ".dist-info/"
        files[info + "METADATA"] = (root / "PKG-INFO").read_bytes()
        for path in root.rglob("*.egg-info/entry_points.txt"):
            files[info + "entry_points.txt"] = path.read_bytes()
        notices.insert(
            0,
            f"{dist} · https://pypi.org/project/{package}/{version}/\nSHA-256 {digest}\nRebuilt for the {ABI} target. See tools/build_ports.py.",
        )
        for name in ("libcxx", "libcxxabi"):
            text = (work / EMSCRIPTEN / "system/lib" / name / "LICENSE.TXT").read_text()
            if text not in notices:
                notices.append(text)
        files[info + "LICENSE.txt"] = "\n\n".join(notices).encode()
        write_wheel(dist, files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", action="store_true")
    parser.add_argument("zig", nargs="?", type=Path)
    parser.add_argument("repository", nargs="?", type=Path)
    parser.add_argument("ports", nargs="*")
    args = parser.parse_args()
    if args.sources:
        print(EMSCRIPTEN + ".tar.gz", HEADERS[0])
        print(
            XBUILD[0], "https://github.com/pyodide/pyodide/releases/download/314.0.8/" + XBUILD[0]
        )
        for source, (url, digest) in build_re2.INPUTS.items():
            print(source + ".tar.gz", url, digest)
        for name, (version, digest) in SOURCES.items():
            print(f"{name}-{version}.tar.gz https://pypi.org/project/{name}/{version}/#files")
    elif not args.zig or not args.repository or set(args.ports) - SOURCES.keys():
        parser.error("provide ZIG, REPOSITORY and optional port names")
    else:
        with tempfile.TemporaryDirectory() as tmp:
            build(
                args.zig.resolve(),
                args.repository.resolve(),
                Path(tmp),
                args.ports or list(SOURCES),
            )
