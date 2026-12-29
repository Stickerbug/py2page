"""Build trusted native Linux reference commands from the unpacked C starter."""

import argparse
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Reviewed, unpacked docs/try/c-starter.zip")
    root = parser.parse_args().root.resolve()
    src, out = root / "source", root / "bin"
    out.mkdir(exist_ok=True)

    def compile_tool(name, cwd, *args, cc="cc"):
        print("Compiling", name, flush=True)
        subprocess.run([cc, "-O2", *args, "-o", out / name], cwd=cwd, check=True)

    compile_tool("horizon", HERE, "examples/commands/horizon.c")
    compile_tool(
        "md2html",
        src / "md4c",
        "-Isrc",
        "-DMD_VERSION_MAJOR=0",
        "-DMD_VERSION_MINOR=5",
        "-DMD_VERSION_RELEASE=2",
        "src/md4c.c",
        "src/md4c-html.c",
        "src/entity.c",
        "md2html/cmdline.c",
        "md2html/md2html.c",
    )
    brotli = src / "brotli/c"
    sources = [
        p for folder in ["common", "dec", "enc"] for p in sorted((brotli / folder).glob("*.c"))
    ]
    compile_tool("brotli", brotli, "-Iinclude", "tools/brotli.c", *sources, "-lm")
    compile_tool("qoiconv", src / "qoi", "qoiconv.c", "-lm")
    png = src / "lodepng"
    compile_tool("lodepng.o", png, "-c", "lodepng.cpp", cc="c++")
    for example in ("example_bmp2png", "example_png2bmp", "example_gzip", "example_reencode"):
        compile_tool(
            example, png, "-I.", "examples/" + example + ".cpp", out / "lodepng.o", cc="c++"
        )


if __name__ == "__main__":
    main()
