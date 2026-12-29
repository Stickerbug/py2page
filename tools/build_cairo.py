"""Rebuild the optional libcairo.so.2 for the Pyodide 2026 ABI.

Supply Zig 0.16.0 and a folder containing the five original tarballs. Run with
--sources to list the download URLs and required filenames. No project build
scripts are evaluated. All object files live in a fresh temporary folder.
"""

import argparse
import re
import tempfile
from pathlib import Path

from side_module import EMSCRIPTEN, HEADERS, compile_library, extract, save, setup

BASE = "https://deb.debian.org/debian/pool/main/"
ARCHIVES = (
    (
        "c/cairo/cairo_1.18.6.orig.tar.xz",
        "1c767308174337a74694da0f3ec069c271452163a1ef4540964c50c301f157d4",
    ),
    (
        "p/pixman/pixman_0.46.4.orig.tar.gz",
        "d09c44ebc3bd5bee7021c79f922fe8fb2fb57f7320f55e97ff9914d2346a591c",
    ),
    (
        "libp/libpng1.6/libpng1.6_1.6.59.orig.tar.gz",
        "2540302a1844ad2b2b501977abecfa850f265f97b78f065a712ab4074a89f5b5",
    ),
    (
        "z/zlib/zlib_1.3.dfsg+really1.3.2.orig.tar.gz",
        "7b6903eb019983987b7112eccf90f1703f1c6c0e0cede36564bf611d19ca579d",
    ),
)
CAIRO = Path("cairo-1.18.6/src")
PIX = Path("pixman-0.46.4/pixman")
PNG = Path("libpng-1.6.59")
ZLIB = Path("zlib-1.3.dfsg+really1.3.2")


def define(names):
    return "".join("#define " + name + " 1\n" for name in names.split())


def configure(work):
    def write(name, text):
        (work / "obj" / name).write_text(text, encoding="utf8")

    write("pnglibconf.h", (work / PNG / "scripts/pnglibconf.h.prebuilt").read_text())
    write(
        "pixman-config.h",
        '#define PACKAGE "pixman"\n#define PACKAGE_VERSION "0.46.4"\n'
        + define("""PIXMAN_NO_TLS HAVE_POSIX_MEMALIGN HAVE_FENV_H HAVE_GETTIMEOFDAY
            HAVE_STDINT_H HAVE_STDLIB_H HAVE_UNISTD_H TOOLCHAIN_SUPPORTS_ATTRIBUTE_CONSTRUCTOR
            HAVE_BUILTIN_CLZ"""),
    )
    version = (work / PIX / "pixman-version.h.in").read_text()
    for key, value in zip(("MAJOR", "MINOR", "MICRO"), ("0", "46", "4"), strict=True):
        version = version.replace("@PIXMAN_VERSION_" + key + "@", value)
    write("pixman-version.h", version)
    write(
        "config.h",
        "#define SIZEOF_VOID_P 4\n#define SIZEOF_INT 4\n#define SIZEOF_LONG 4\n#define SIZEOF_LONG_LONG 8\n"
        + define("""HAVE_STDINT_H HAVE_INTTYPES_H HAVE_UINT64_T HAVE_STRNDUP HAVE_UNISTD_H
            HAVE_STDLIB_H HAVE_SYS_TYPES_H HAVE_FCNTL_H HAVE_STAT HAVE_DIRENT_H HAVE_SYS_STAT_H
            HAVE_TIME_H HAVE_SYS_TIME_H HAVE_STDIO_H HAVE_STRING_H HAVE_STRINGS_H HAVE_CTIME_R
            HAVE_ZLIB HAVE_PNG HAVE_ZLIB_H HAVE_SNPRINTF HAVE_VSNPRINTF HAVE_C11_ATOMIC_PRIMITIVES
            CAIRO_NO_MUTEX HAVE_GCC_VECTOR_EXTENSIONS HAVE_STDARG_H HAVE_GETPAGESIZE HAVE_ISATTY
            HAVE_BUILTIN_PREFETCH HAVE_BYTESWAP_H HAVE_GETTIMEOFDAY"""),
    )
    write(
        "cairo-features.h",
        define("""CAIRO_FEATURES_H CAIRO_HAS_PNG_FUNCTIONS CAIRO_HAS_MIME_SURFACE
        CAIRO_HAS_IMAGE_SURFACE CAIRO_HAS_RECORDING_SURFACE CAIRO_HAS_USER_FONT
        CAIRO_HAS_PS_SURFACE CAIRO_HAS_PDF_SURFACE CAIRO_HAS_SVG_SURFACE CAIRO_HAS_TEE_SURFACE"""),
    )


def sources(work):
    def meson(base, name, end):
        text = (work / base / "meson.build").read_text().split(name, 1)[1].split(end, 1)[0]
        return [base / s for s in re.findall(r"'([\w-]+\.c)'", text)]

    files = [
        ZLIB / (name + ".c")
        for name in (
            "adler32 compress crc32 deflate infback inffast inflate inftrees trees uncompr zutil"
        ).split()
    ]
    files.extend(
        p.relative_to(work) for p in sorted((work / PNG).glob("png*.c")) if p.name != "pngtest.c"
    )
    files.extend(meson(PIX, "pixman_files = files(", ")"))
    files.extend(meson(CAIRO, "cairo_sources = [", "]"))
    files.extend(
        CAIRO / ("cairo-" + s + ".c")
        for s in "png pdf-surface pdf-interchange svg-surface ps-surface tee-surface".split()
    )
    assert len(files) == 181
    return files


def build(zig, repo, work):
    setup(zig, repo, work)
    notices = [
        "Cairo 1.18.6 · MPL 1.1 · https://cairographics.org/",
        "The Cairo source code is unmodified. The original sources for this single-threaded "
        "WebAssembly library and its dependencies are available at the URLs below. "
        "The build recipe and configuration are in tools/build_cairo.py and tools/side_module.py. "
        "Cairo is distributed under MPL 1.1 without warranty. Preserve access to the corresponding source when redistributing.",
    ]
    for path, digest in ARCHIVES:
        extract(repo, work, Path(path).name, digest)
        notices.append(BASE + path + "\nSHA-256 " + digest)
    configure(work)
    headers = ["cairo.h", "cairo-pdf.h", "cairo-ps.h", "cairo-tee.h", "cairo-svg.h"]
    symbols = set(
        re.findall(
            r"\b(cairo_\w+)\s*\(", "\n".join((work / CAIRO / p).read_text() for p in headers)
        )
    )
    flags = [
        "-DHAVE_CONFIG_H",
        "-Wno-enum-conversion",
        *("-I" + str(p) for p in (ZLIB, PNG, PIX, CAIRO)),
    ]
    data = compile_library(zig, work, sources(work), flags, symbols, "libcairo.so.2")
    for path in (
        CAIRO.parent / "COPYING",
        CAIRO.parent / "COPYING-MPL-1.1",
        CAIRO.parent / "AUTHORS",
        PIX.parent / "COPYING",
        PNG / "LICENSE",
        ZLIB / "LICENSE",
    ):
        notices.append(f"{path}\n" + (work / path).read_text(encoding="utf8"))
    save(work, "cairo", "1.18.6", data, notices)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", action="store_true")
    parser.add_argument("zig", nargs="?", type=Path)
    parser.add_argument("repository", nargs="?", type=Path)
    args = parser.parse_args()
    if args.sources:
        print(EMSCRIPTEN + ".tar.gz", HEADERS[0])
        for archive, _ in ARCHIVES:
            print(Path(archive).name, BASE + archive)
    elif not args.zig or not args.repository:
        parser.error("provide ZIG and REPOSITORY")
    else:
        with tempfile.TemporaryDirectory() as root:
            build(args.zig.resolve(), args.repository.resolve(), Path(root))
