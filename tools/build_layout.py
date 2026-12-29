"""Rebuild the browser text layout library, in an isolated maintainer environment.

Use the archives in tools/layout/sources.json plus Zig 0.16, pkg-config, patch,
GCC, Meson 1.10.1, Ninja 1.13 and gperf 3.1. No network or target execution.
Only the static targets used by PangoFT2 are compiled, never host applications.
"""

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from build_ports import PYTHON_INCLUDE, XBUILD
from side_module import EMSCRIPTEN, extract, save, setup

ROOT = Path(__file__).resolve().parent / "layout"
INPUTS = json.loads((ROOT / "sources.json").read_text())
ZLIB = Path("zlib-1.3.dfsg+really1.3.2")
XML = Path("libexpat-R_2_7_1/expat/lib")
PCRE = Path("pcre2-10.45")
GLIB = Path("glib-2.84.4")
HB = Path("harfbuzz-10.2.0")
FT = Path("freetype-2.13.3")
PANGO = Path("pango-1.56.3")
FC = Path("fontconfig-2.15.0")
BIDI = Path("fribidi-1.0.16")

# With a loadable, dynamically linked side module, link-time probes accept
# arbitrary imports. Turn off the unavailable Unix APIs those probes assumed.
ABSENT = {
    GLIB: """CLOSE_RANGE COPY_FILE_RANGE ENDMNTENT FDWALK FREE_ALIGNED_SIZED FREE_SIZED
        GETAUXVAL GETFSENT GETFSSTAT GETVFSSTAT GETMNTENT_R HASMNTOPT INOTIFY_INIT1 ISSETUGID
        KEVENT KQUEUE LCHMOD PRLIMIT PTHREAD_GETAFFINITY_NP PTHREAD_GETNAME_NP
        PTHREAD_SETNAME_NP_WITH_TID SETMNTENT STATX SYSCTLBYNAME STRTOLL_L STRTOULL_L
        XATTR POSIX_SPAWN SPLICE EPOLL_CREATE1""",
    FC: "RANDOM_R GETPROGNAME GETEXECNAME _MKTEMP_S FSTATFS FSTATVFS POSIX_FADVISE MMAP",
}


def run(*args, cwd=None, **kwargs):
    subprocess.run(list(args), cwd=cwd, check=True, **kwargs)


def toolchain(work, zig):
    inc = work / "include"

    def tool(name, *args):
        target = work / name
        target.write_text("#!/bin/sh\nexec " + shlex.join([str(zig), *args]) + ' "$@"\n')
        target.chmod(0o700)

    base = [
        "-target",
        "wasm32-unknown-emscripten",
        "-isystem",
        str(zig.parent / "lib/include"),
        "-isystem",
        str(inc),
        "-idirafter",
        str(inc / "compat"),
        "-fPIC",
        "-ffunction-sections",
        "-fdata-sections",
        "-fno-ident",
        "-D_GNU_SOURCE",
        "-D_LARGEFILE64_SOURCE=1",
        "-fwasm-exceptions",
        "-mllvm",
        "-wasm-enable-sjlj",
        "-nostdlib",
        "-B" + str(work),
        f"-ffile-prefix-map={work}=/build",
        "-Wno-unused-command-line-argument",
        "-Wno-macro-redefined",
    ]
    tool("ar", "ar")
    tool("wasm-ld", "wasm-ld")
    tool("cc", "clang", *base)
    tool(
        "c++",
        "clang",
        "--driver-mode=g++",
        "-isystem",
        str(inc / "c++/v1"),
        *base,
        "-std=c++17",
        "-fexceptions",
        "-fcxx-exceptions",
    )
    (work / "pc").mkdir()
    (work / "cross.txt").write_text(f"""[binaries]
c='{work}/cc'
cpp='{work}/c++'
ar='{work}/ar'
pkg-config='pkg-config'
[host_machine]
system='emscripten'
cpu_family='wasm32'
cpu='wasm32'
endian='little'
[properties]
needs_exe_wrapper=true
pkg_config_libdir=['{work}/pc']
[built-in options]
c_args=['-Oz']
c_link_args=['-Wl,--no-entry','-Wl,--allow-undefined']
cpp_args=['-Oz']
cpp_link_args=['-Wl,--no-entry','-Wl,--allow-undefined']
""")


def base_libraries(work):
    obj = work / "obj"
    # Entropy comes from the browser through Emscripten's /dev/urandom.
    (obj / "expat_config.h").write_text("""#define BYTEORDER 1234
#define HAVE_MEMMOVE 1
#define HAVE_STDINT_H 1
#define HAVE_SYS_TYPES_H 1
#define HAVE_SYS_STAT_H 1
#define HAVE_UNISTD_H 1
#define XML_DEV_URANDOM 1
#define XML_CONTEXT_BYTES 1024
#define XML_GE 1
#define XML_DTD 1
#define XML_NS 1
""")
    for filename in ("config.h", "pcre2.h"):
        file = work / PCRE / "src" / filename
        shutil.copyfile(str(file) + ".generic", file)
    shutil.copyfile(work / PCRE / "src/pcre2_chartables.c.dist", obj / "pcre2_chartables.c")
    manifest = (
        (work / PCRE / "Makefile.am")
        .read_text()
        .split("\nCOMMON_SOURCES = ", 1)[1]
        .split("\n\n")[0]
    )
    pcre = [PCRE / s for s in re.findall(r"src/\w+\.c\b", manifest)]
    pcre.append(Path("obj/pcre2_chartables.c"))
    zlib = [
        ZLIB / (n + ".c")
        for n in "adler32 compress crc32 deflate infback inffast inflate inftrees trees uncompr zutil".split()
    ]
    xml = [XML / (n + ".c") for n in ("xmlparse", "xmlrole", "xmltok")]

    def compile_file(src):
        dest = obj / (src.stem + ".o")
        run(
            work / "cc",
            "-Oz",
            "-c",
            src,
            "-Iobj",
            "-DNDEBUG",
            "-I" + str(include),
            *flags,
            "-o",
            dest,
            cwd=work,
        )
        return dest

    # libffi is already provided by Pyodide. Only its matching headers are needed.
    for name, lib, version, include, sources, flags in [
        ("libffi", "ffi", "3.4.4", Path(PYTHON_INCLUDE), [], []),
        ("zlib", "z", "1.3.2", ZLIB, zlib, []),
        ("expat", "expat", "2.7.1", XML, xml, []),
        (
            "libpcre2-8",
            "pcre2-8",
            "10.45",
            PCRE / "src",
            pcre,
            [
                "-DPCRE2_CODE_UNIT_WIDTH=8",
                "-DSUPPORT_PCRE2_8",
                "-DSUPPORT_UNICODE",
                "-DHAVE_CONFIG_H",
            ],
        ),
    ]:
        with ThreadPoolExecutor(3) as pool:
            objects = list(pool.map(compile_file, sources))
        run(work / "ar", "rcs", obj / f"lib{lib}.a", *objects, cwd=work)
        (work / "pc" / (name + ".pc")).write_text(
            f"Name: {name}\nDescription: {name}\nVersion: {version}\n"
            f"Cflags: -I{work / include}\nLibs: -L{obj} -l{lib}\n"
        )


def meson(work, folder, options, targets, pc_names):
    build = work / ("b-" + folder.name.split("-")[0])
    run(
        "meson",
        "setup",
        "--cross-file",
        work / "cross.txt",
        "--prefix=/usr",
        "--libdir=lib",
        "--buildtype=plain",
        "-Ddefault_library=static",
        "-Dauto_features=disabled",
        "--wrap-mode=nodownload",
        "-Db_ndebug=true",
        build,
        folder,
        *options,
        cwd=work,
    )
    if folder in ABSENT:
        conf = build / "config.h"
        absent = "|".join(ABSENT[folder].split())
        conf.write_text(re.sub(rf"(?m)^#define HAVE_({absent}) .*\n", "", conf.read_text()))
    run("ninja", "-C", build, "-j3", *targets, cwd=work)
    for name in pc_names.split():
        pc = build / "meson-uninstalled" / f"{name}-uninstalled.pc"
        (work / "pc" / (name + ".pc")).write_text(pc.read_text().replace(" -pthread", ""))
    if folder == GLIB:
        os.environ["PATH"] = str(build / "gobject") + os.pathsep + os.environ["PATH"]
    return [build / t for t in targets]


def build(zig, repo, work):
    os.environ.update(PKG_CONFIG_PATH="", SOURCE_DATE_EPOCH="1700000000")
    setup(zig, repo, work, cpp=True)
    for filename, meta in INPUTS.items():
        if filename != EMSCRIPTEN + ".tar.gz":
            extract(repo, work, filename, meta["sha256"])
    assert INPUTS[XBUILD[0]]["sha256"] == XBUILD[1]
    run("patch", "-p1", "--fuzz=0", "--batch", "-i", ROOT / "wasm.patch", cwd=work)
    toolchain(work, zig)
    base_libraries(work)
    ft = meson(work, FT, ["-Dzlib=system", "-Dtests=disabled"], ["libfreetype.a"], "freetype2")
    bidi = meson(
        work,
        BIDI,
        ["-Ddocs=false", "-Dbin=false", "-Dtests=false"],
        ["lib/libfribidi.a"],
        "fribidi",
    )
    glib = meson(
        work,
        GLIB,
        ["-Dtests=false", "-Dinstalled_tests=false", "-Doss_fuzz=disabled"],
        [
            "gio/libgio-2.0.a.p/glistmodel.c.o",
            "gobject/libgobject-2.0.a",
            "glib/libglib-2.0.a",
            "gio/libgio-2.0.a.p/gmarshal-internal.c.o",
            "gio/libgio-2.0.a.p/gioerror.c.o",
        ],
        "glib-2.0 gobject-2.0 gio-2.0 gmodule-no-export-2.0",
    )
    fc = meson(
        work,
        FC,
        [
            "-Ddoc=disabled",
            "-Dtests=disabled",
            "-Dtools=disabled",
            "-Dcache-build=disabled",
            "-Ddefault-fonts-dirs=/usr/share/fonts",
        ],
        ["src/libfontconfig.a"],
        "fontconfig",
    )
    hb = meson(
        work,
        HB,
        ["-Dfreetype=enabled", "-Dglib=enabled", "-Dexperimental_api=true"],
        ["src/libharfbuzz.a", "src/libharfbuzz-subset.a"],
        "harfbuzz",
    )
    pango = meson(
        work,
        PANGO,
        [
            "-Dbuild-testsuite=false",
            "-Dbuild-examples=false",
            "-Dfontconfig=enabled",
            "-Dfreetype=enabled",
            "-Dcairo=disabled",
        ],
        ["pango/libpangoft2-1.0.a", "pango/libpango-1.0.a"],
        "",
    )
    names = (ROOT / "exports.txt").read_text().split()
    run(
        zig,
        "wasm-ld",
        "--no-entry",
        "--experimental-pic",
        "--shared",
        "--export=__wasm_call_ctors",
        "--no-export-dynamic",
        "--Bsymbolic",
        *("--export=" + n for n in names),
        "--strip-all",
        "--unresolved-symbols=import-dynamic",
        "--allow-undefined",
        *pango,
        *hb,
        *glib,
        *fc,
        *bidi,
        *ft,
        "obj/libpcre2-8.a",
        "obj/libexpat.a",
        "obj/libz.a",
        "-o",
        "layout.so",
        cwd=work,
    )
    data = (work / "layout.so").read_bytes()
    if str(work).encode() in data:
        raise ValueError("Unexpected embedded build directory")
    notices = [
        "PangoFT2 1.56.3, GLib 2.84.4 and FriBidi 1.0.16 · LGPL-2.1-or-later.\n"
        "The loadable module combines the components below. Changes for WebAssembly "
        "on 2026-12-29 run font matching synchronously and correct callback signatures. "
        "No system font or desktop backend is used. You may replace the module and reverse "
        "engineer for debugging modifications. No warranty. Source and build instructions in "
        "docs/ports.md, tools/build_layout.py and tools/layout/.",
        (ROOT / "sources.json").read_text(),
        (ROOT / "wasm.patch").read_text(),
    ]
    for f in (
        GLIB / "LICENSES/LGPL-2.1-or-later.txt",
        PANGO / "COPYING",
        BIDI / "COPYING",
        BIDI / "AUTHORS",
        FT / "LICENSE.TXT",
        FT / "docs/FTL.TXT",
        FC / "COPYING",
        HB / "COPYING",
        HB / "AUTHORS",
        PCRE / "LICENCE.md",
        XML.parent / "COPYING",
        ZLIB / "LICENSE",
        Path(EMSCRIPTEN) / "system/lib/libcxx/LICENSE.TXT",
        Path(EMSCRIPTEN) / "system/lib/libcxxabi/LICENSE.TXT",
    ):
        notices.append(f"{f}\n" + (work / f).read_text())
    save(work, "layout", "1.56.3", data, notices)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zig", type=Path)
    parser.add_argument("repository", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        build(args.zig.resolve(), args.repository.resolve(), Path(tmp).resolve())
