"""Pin the publisher's WebAssembly build of ONNX Runtime. Never fetch a model."""

import hashlib
import io
import tarfile
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from .assets import compact_asset, gzip_asset, notice_assets
from .packages import fetch

NAME = "onnxruntime-web"
VERSION = "1.31.1"
DIGEST = "bdccdb9fbb9ab537247c0c734e9b1d2b1b338b4f2a09faa58f0dc1cfa27c312c"
URL = f"https://registry.npmjs.org/{NAME}/-/{NAME}-{VERSION}.tgz"
FILES = {
    "ort.wasm.bundle.min.mjs": "51bd7168175767324ab0acfcfc4ca94a096a3826e3ebac9ccc4f195eb865f8dd",
    "ort-wasm-simd-threaded.wasm": "4b884c203b0fa48d057be3332c65513ff85aa3c5bddd6946acc0fab7ecda001d",
}


def validate(wheels, target):
    if "onnxruntime" in wheels:
        raise ValueError("A packaged ONNX Runtime is already present")
    for wheel in wheels.values():
        for line in wheel.metadata().get_all("Requires-Dist", []):
            if "onnxruntime" not in line.lower():
                continue
            requirement = Requirement(line)
            if canonicalize_name(requirement.name) != "onnxruntime":
                continue
            if requirement.marker and not requirement.marker.evaluate(
                {
                    "python_version": ".".join(target.python.split(".")[:2]),
                    "python_full_version": target.python,
                    "sys_platform": "emscripten",
                    "platform_machine": "wasm32",
                }
            ):
                continue
            if requirement.url or requirement.extras or not requirement.specifier.contains(VERSION):
                raise ValueError(f"ONNX Runtime Web {VERSION} does not match {requirement}")
    return [
        {"name": NAME, "version": VERSION, "file": name, "sha256": digest, "url": URL}
        for name, digest in FILES.items()
    ]


def pack(mode, pool):
    if all(digest in pool for digest in FILES.values()):
        return
    notes = Path(__file__).parent / "licenses/onnxruntime-web.txt"
    notices = notice_assets({NAME + " " + VERSION: notes.read_text(encoding="utf-8")})
    encode = compact_asset if mode == "compact" else gzip_asset
    found = {}
    with tarfile.open(fileobj=io.BytesIO(fetch(URL, DIGEST)), mode="r:gz") as archive:
        for item in archive:
            name = item.name.removeprefix("package/dist/")
            if name not in FILES or item.name != "package/dist/" + name:
                continue
            if not item.isfile() or name in found or not 0 < item.size <= 20 << 20:
                raise ValueError("Invalid ONNX Runtime Web archive member")
            raw = archive.extractfile(item).read()
            if hashlib.sha256(raw).hexdigest() != FILES[name]:
                raise ValueError("ONNX Runtime Web integrity check failed")
            found[name] = {"asset": encode(raw), "notices": notices if not found else {}}
    if found.keys() != FILES.keys():
        raise ValueError("Incomplete ONNX Runtime Web archive")
    pool.update({FILES[key]: value for key, value in found.items()})
