"""Extract the exact two minified PDF.js modules without running any install scripts."""

import argparse
import base64
import hashlib
import tarfile
from pathlib import Path

import zstandard

from py2page.pdf_preview import DIGESTS, VERSION

ROOT = Path(__file__).resolve().parents[1] / "src/py2page"
SRI = "vg8Pw1x+AFKy4AMDvhuWl5cOYV8d698UoEANoFFhc79hqXDnZQqnOXoxw3HG907WHOg1JYOvLhP756boddFxpA=="


def extract(source):
    if hashlib.sha512(source.read_bytes()).digest() != base64.b64decode(SRI):
        raise ValueError("Expected the pinned pdfjs-dist tarball")
    with tarfile.open(source) as archive:
        for name, digest in DIGESTS.items():
            data = archive.extractfile("package/build/" + name).read()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Invalid digest for {name}")
            path = ROOT / "vendor" / f"pdfjs-{VERSION}.{name}.zst"
            path.write_bytes(zstandard.ZstdCompressor(level=18).compress(data))
        license = archive.extractfile("package/LICENSE").read().decode("utf8")
        notice = (
            f"PDF.js {VERSION} · Copyright Mozilla Foundation\n"
            "https://github.com/mozilla/pdf.js\n"
            f"https://registry.npmjs.org/pdfjs-dist/-/pdfjs-dist-{VERSION}.tgz\n"
            f"Integrity sha512-{SRI}\n"
            "Unmodified minified display and worker modules, stored compressed.\n\n"
        )
        (ROOT / "licenses/pdfjs.txt").write_text(notice + license.rstrip() + "\n", encoding="utf8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path, help=f"pdfjs-dist-{VERSION}.tgz from npm")
    extract(cli.parse_args().source)
