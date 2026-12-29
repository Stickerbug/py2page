"""Maintainer tool. Extract byte-identical pure modules from pinned CPython archives.

Download the official source tarballs from the URLs in this file, then run
    python tools/stdlib_parts.py /path/to/downloads
No network, imports of upstream code, archive extraction to disk or installation.
"""

import hashlib
import io
import sys
import tarfile
import zipfile
from pathlib import Path

VENDOR = Path(__file__).resolve().parents[1] / "src/py2page/vendor"
# https://codeload.github.com/python/cpython/tar.gz/refs/tags/v{version}
PARTS = {
    "3.11.3": ("lib2to3", "065040198fde6fd7229b8c0538fc8b848824e35930e3904f46c9e90e9f0f1a3f"),
    "3.12.7": ("lib2to3", "0c4db8f00ab490bfb5a4b0d0e763319d017226b5521f97e851412342ff04d459"),
    "3.14.2": ("dbm", "452d758a660bf1faa31b0b5e39999721b6034421b1cb0a3a26223a344c4fa949"),
}


def extract(path, version, module, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"CPython source SHA-256 mismatch for {path}")
    root = f"cpython-{version}/"
    lib = root + "Lib/"
    files = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as source:
        for item in source:
            path = item.name
            if not item.isfile() or not path.startswith(lib + module + "/"):
                continue
            if "/tests/" in path or not path.endswith((".py", ".txt")):
                continue
            files[path.removeprefix(lib)] = source.extractfile(item).read()
        dist = f"cpython_{module}-{version}.dist-info/"
        files[dist + "LICENSE"] = source.extractfile(root + "LICENSE").read()
        files[dist + "METADATA"] = (
            f"Metadata-Version: 2.1\nName: cpython-{module}\nVersion: {version}\n"
        ).encode()
    if module + "/__init__.py" not in files:
        raise ValueError("Unexpected source layout")
    dest = VENDOR / f"cpython-{module}-{version}.zip"
    with zipfile.ZipFile(dest, "w") as output:
        for name, content in sorted(files.items()):
            output.writestr(zipfile.ZipInfo(name), content, zipfile.ZIP_DEFLATED)
    print(dest.name, len(files), hashlib.sha256(dest.read_bytes()).hexdigest())


if __name__ == "__main__":
    for version, (module, digest) in PARTS.items():
        extract(Path(sys.argv[1]) / f"cpython-{version}.tgz", version, module, digest)
