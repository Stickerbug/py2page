"""Rebuild the optional startup cache using only the pinned Pyodide interpreter."""

import argparse
import base64
import hashlib
import io
import os
import tempfile
import zipfile
from pathlib import Path

import zstandard
from playwright.sync_api import sync_playwright

from py2page.build import prepare, render_apps
from py2page.packages import PYODIDE

# This runs in Pyodide, never on the host interpreter. Capture the module set
# before importing any tooling. Standard zipimport checks these hashes at load.
COMPILE = """
import sys
paths = sorted({spec.origin for module in list(sys.modules.values())
                if (spec := getattr(module, "__spec__", None)) and spec.origin
                and spec.origin.startswith("/lib/python314.zip/")
                and spec.origin.endswith(".py")})
import importlib.util as util, importlib._bootstrap_external as external
import io, zipfile
out = io.BytesIO()
with zipfile.ZipFile("/lib/python314.zip") as src, zipfile.ZipFile(out, "w") as dst:
    for path in paths:
        key = path.split(".zip/", 1)[1]
        source = src.read(key)
        code = compile(source, path, "exec", dont_inherit=True, optimize=0)
        entry = external._code_to_hash_pyc(code, util.source_hash(source), checked=True)
        dst.writestr(zipfile.ZipInfo(key + "c"), entry)
out.getvalue()
"""


def generate(folder):
    script = folder / "empty.py"
    script.write_bytes(b"")
    app = prepare({"script": script})
    page = folder / "empty.html"
    page.write_text(render_apps([app], "offline"), "utf8")
    print("stdlib SHA-256", hashlib.sha256(app.core["python_stdlib.zip"]).hexdigest())
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME"))
        tab = browser.new_page(offline=True)
        tab.goto(page.as_uri())
        tab.evaluate("warm()")
        data = tab.workers[0] if tab.workers else tab.wait_for_event("worker")
        result = data.evaluate(
            """async source => {
                while (typeof ready === "undefined") await new Promise(resolve => setTimeout(resolve, 20));
                const { py, error } = await ready;
                if (error) throw error;
                const cache = py.runPython(source);
                const bytes = new Uint8Array(cache.toJs());
                cache.destroy();
                return await new Promise(resolve => {
                    const reader = new FileReader();
                    reader.onload = () => resolve(reader.result.split(",")[1]);
                    reader.readAsDataURL(new Blob([bytes]));
                });
            }""",
            COMPILE,
        )
        browser.close()
    return base64.b64decode(result, validate=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Replace the vendored cache")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        data = generate(Path(folder))
    path = Path(__file__).resolve().parents[1] / "src/py2page/vendor" / f"startup-{PYODIDE}.zst"
    with zipfile.ZipFile(io.BytesIO(data)) as cache:
        print("Modules", len(cache.namelist()), "cache SHA-256", hashlib.sha256(data).hexdigest())
    if args.write:
        path.write_bytes(zstandard.ZstdCompressor(level=18).compress(data))
    elif zstandard.decompress(path.read_bytes()) != data:
        raise SystemExit("Cache differs from local rebuild")


if __name__ == "__main__":
    main()
