"""Package a freshly built xdiff.wasm with its relinkable, offline source."""

import hashlib
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import zstandard

VERSION = "2.56.1"
VENDOR = Path(__file__).resolve().parents[2] / "src/py2page/vendor"
HERE = Path(__file__).resolve().parent


def package(git, notices):
    binary = (HERE / "xdiff.wasm").read_bytes()
    stem = VENDOR / f"xdiff-{VERSION}"
    Path(f"{stem}.wasm.zst").write_bytes(zstandard.ZstdCompressor(level=18).compress(binary))
    sources = Path(f"{stem}.zip")
    with ZipFile(sources, "w") as z:

        def add(name, data):
            z.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)

        for file in sorted((git / "xdiff").iterdir()):
            if file.suffix in (".c", ".h"):
                add("xdiff/" + file.name, file.read_bytes())
        add("COPYING", (git / "COPYING").read_bytes())
        add("COPYING.LESSER", Path("/usr/share/common-licenses/LGPL-2.1").read_bytes())
        for file in sorted(notices.iterdir()):
            add("wasi/" + file.name, file.read_bytes())
        for name in ("bridge.c", "git-compat-util.h", "build.sh", "README.md"):
            add(name, (HERE / name).read_bytes())
        add("LICENSE", (HERE.parents[1] / "LICENSE").read_bytes())
    print("module", hashlib.sha256(binary).hexdigest())
    print("sources", hashlib.sha256(sources.read_bytes()).hexdigest())


if __name__ == "__main__":
    package(Path(sys.argv[1]), Path(sys.argv[2]))
