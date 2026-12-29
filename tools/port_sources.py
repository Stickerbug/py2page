"""Export the corresponding sources for the browser's text and archive libraries.

Build infrastructure only. All inputs are verified by hash and archived without
extraction. No tools from downloaded archives are executed by this command.
"""

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from build_cairo import ARCHIVES
from build_layout import INPUTS
from build_ports import SOURCES
from side_module import PACKAGE

ROOT = PACKAGE.parents[1]
ARCHIVE_CODECS = ("inflate64", "pybcj", "pyppmd")


def make_archive(roots, output):
    recipes = [
        "LICENSE",
        "docs/ports.md",
        "tools/build_cairo.py",
        "tools/build_layout.py",
        "tools/build_ports.py",
        "tools/build_re2.py",
        "tools/side_module.py",
        "tools/port_sources.py",
        "tools/layout/exports.txt",
        "tools/layout/wasm.patch",
        "tools/layout/sources.json",
        "src/py2page/licenses/libsass.txt",
    ]
    inputs = {p: item["sha256"] for p, item in INPUTS.items()}
    inputs.update({Path(url).name: digest for url, digest in ARCHIVES})
    for name in ARCHIVE_CODECS:
        version, digest = SOURCES[name]
        inputs[f"{name}-{version}.tar.gz"] = digest
    paths = {f: ROOT / f for f in recipes}
    for name, digest in inputs.items():
        path = next((root / name for root in roots if (root / name).is_file()), None)
        if not path or path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Missing archive or SHA-256 mismatch: {name}")
        paths[f"sources/{name}"] = path

    hashes = {}
    with ZipFile(output, "w", compression=ZIP_STORED) as z:
        for name, path in sorted(paths.items()):
            data = path.read_bytes()
            hashes[name] = hashlib.sha256(data).hexdigest()
            if name.startswith("sources/") and hashes[name] != inputs[path.name]:
                raise ValueError(f"Input changed: {name}")
            z.writestr(ZipInfo(name), data)
        z.writestr(ZipInfo("sha256.json"), json.dumps(hashes, indent=2) + "\n")
        z.writestr(
            ZipInfo("README.txt"),
            """Corresponding source for the dynamically loaded layout, Cairo and archive libraries.
The original archives are in sources/. The exact WebAssembly adjustments are in tools/.
See docs/ports.md for versions, licenses, font sources and build instructions.

Create the output directory src/py2page/vendor/ first. From the extracted directory run
    python tools/build_layout.py /path/to/zig sources
    python tools/build_cairo.py /path/to/zig sources
    python tools/build_ports.py /path/to/zig sources pybcj inflate64 pyppmd

For replacements, use an editable checkout of the matching py2page release and update
its library hashes or supply --wheel for replacement Python extensions. Retain source
and license notices. This archive does not contain the compiler or build environment.
""",
        )
    print(f"{len(paths)} files plus instructions and checksums in {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", type=Path, nargs="+")
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()
    make_archive(args.roots, args.output)
