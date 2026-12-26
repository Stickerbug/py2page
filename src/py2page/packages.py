"""Fetch immutable runtime assets and resolve compatible wheels without installing them."""

import configparser
import hashlib
import io
import json
import os
import re
import tarfile
import tempfile
import time
import zipfile
from collections import deque
from dataclasses import dataclass
from email.parser import BytesParser
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version

PYODIDE = "314.0.8"
RUNTIME_SHA = "9a52704e0ae5b07aaacb8e4fed9f1658e8024694a078695ea45ac79dee4cefcb"
CORE = (
    "pyodide.mjs",
    "pyodide.asm.mjs",
    "pyodide.asm.wasm",
    "python_stdlib.zip",
    "pyodide-lock.json",
)
LIMIT = 96 * 1024 * 1024
MIRRORS = {"registry.npmjs.org", "pypi.org", "files.pythonhosted.org", "cdn.jsdelivr.net"}


def fetch(url: str, digest: str | None = None) -> bytes:
    if urlsplit(url).scheme != "https" or urlsplit(url).hostname not in MIRRORS:
        raise ValueError(f"Unexpected download location {url}")
    cache = Path(os.getenv("PY2PAGE_CACHE", Path.home() / ".cache" / "py2page"))
    cache.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(url.encode()).hexdigest()
    path = cache / key
    if path.is_file():
        data = path.read_bytes()
        if digest and hashlib.sha256(data).hexdigest() == digest:
            return data
        if not digest and time.time() - path.stat().st_mtime < 86400:
            return data
    for attempt in range(3):
        try:
            with urlopen(url, timeout=35) as response:
                data = response.read(LIMIT + 1)
            break
        except HTTPError as error:
            if error.code == 404:
                raise ValueError(f"Release or file not found at {url}") from error
            if error.code < 500 or attempt == 2:
                raise
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(attempt + 1)
    if len(data) > LIMIT:
        raise ValueError("Download exceeds 96 MiB")
    if digest and hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"SHA-256 mismatch for {url}")
    with tempfile.NamedTemporaryFile(dir=cache, delete=False) as temp:
        temp.write(data)
    os.replace(temp.name, path)
    return data


def runtime():
    url = f"https://registry.npmjs.org/pyodide/-/pyodide-{PYODIDE}.tgz"
    with tarfile.open(fileobj=io.BytesIO(fetch(url, RUNTIME_SHA)), mode="r:gz") as tar:
        return {name: tar.extractfile("package/" + name).read() for name in CORE}


def validate_archive(z: zipfile.ZipFile):
    members = z.infolist()
    if len(members) > 12000 or sum(x.file_size for x in members) > LIMIT * 3:
        raise ValueError("Wheel exceeds the unpacked size or file count limit")
    seen = set()
    for item in members:
        name = item.filename
        path = PurePosixPath(name)
        if (
            not name
            or "\\" in name
            or ":" in name
            or path.is_absolute()
            or ".." in path.parts
            or str(path) != name.rstrip("/")
            or name in seen
            or (item.external_attr >> 16) & 0o170000 == 0o120000
        ):
            raise ValueError(f"Unsafe wheel member {name!r}")
        seen.add(name)


@dataclass
class Wheel:
    name: str
    version: str
    filename: str
    url: str
    sha256: str
    builtin: bool
    data: bytes

    def archive(self):
        return zipfile.ZipFile(io.BytesIO(self.data))

    def metadata(self):
        with self.archive() as z:
            validate_archive(z)
            names = [n for n in z.namelist() if n.endswith(".dist-info/METADATA")]
            if len(names) != 1:
                raise ValueError(f"Invalid metadata in {self.filename}")
            meta = BytesParser().parsebytes(z.read(names[0]), headersonly=True)
            if canonicalize_name(meta["Name"]) != self.name or Version(meta["Version"]) != Version(
                self.version
            ):
                raise ValueError(f"Metadata does not match {self.filename}")
            return meta

    def entry(self, command: str | None):
        """Read entry points as data. Do not import the distribution on the build host."""
        with self.archive() as z:
            points = {}
            for n in z.namelist():
                if n.endswith(".dist-info/entry_points.txt"):
                    ini = configparser.ConfigParser(interpolation=None)
                    ini.optionxform = str
                    ini.read_string(z.read(n).decode())
                    points.update(ini["console_scripts"] if "console_scripts" in ini else {})
            if command and command not in points:
                script = next(
                    (n for n in z.namelist() if n.endswith(".data/scripts/" + command)), None
                )
                if script:
                    return dict(kind="script", target="/pkgs/" + script, command=command), z.read(
                        script
                    )
                raise ValueError(
                    f"Unknown command {command!r}. Available commands: {', '.join(points)}"
                )
            if not command:
                command = next((k for k in points if canonicalize_name(k) == self.name), None)
                if not command and len(points) == 1:
                    command = next(iter(points))
            if not command:
                mod = self.name.replace("-", "_")
                if not points and mod + "/__main__.py" in z.namelist():
                    return dict(kind="module", target=mod, command=mod), z.read(
                        mod + "/__main__.py"
                    )
                raise ValueError(
                    f"Specify the command via --example. Available: {', '.join(points) or 'no console scripts'}"
                )
            entry = points[command].split("[")[0].strip()
            module, _, func = entry.partition(":")
            if not func or not all(p.isidentifier() for p in (module + "." + func).split(".")):
                raise ValueError(f"Invalid console entry {entry!r}")
            base = module.replace(".", "/")
            candidates = [base + ".py", base + "/__init__.py", module.split(".")[0] + "/cli.py"]
            sources = [
                z.read(n)
                for n in dict.fromkeys(candidates)
                if n in z.namelist() and z.getinfo(n).file_size < 1500000
            ]
            return dict(kind="console", target=entry, command=command), b"\n".join(sources)


def universal(meta, python):
    for file in meta["urls"]:
        if file["yanked"] or not file["filename"].endswith(".whl"):
            continue
        if not SpecifierSet(file.get("requires_python") or "").contains(python):
            continue
        tags = parse_wheel_filename(file["filename"])[3]
        if any(
            tag.abi == "none" and tag.platform == "any" and tag.interpreter in ("py3", "py314")
            for tag in tags
        ):
            return file


def select(req, index, python, main):
    name = canonicalize_name(req.name)
    native = index.get(name)
    if native and (
        not req.specifier.contains(native["version"]) or not native["file_name"].endswith(".whl")
    ):
        native = None
    # Prefer PyPI for the requested CLI. Pyodide builds may omit console entry points.
    if main or not native:
        root = f"https://pypi.org/pypi/{name}"
        meta = json.loads(fetch(root + "/json"))
        version = meta["info"]["version"]
        if not req.specifier.contains(version):
            choices = [v for v in req.specifier.filter(meta["releases"]) if meta["releases"][v]]
            if not choices:
                raise ValueError(f"No matching release for {req}")
            version = max(choices, key=Version)
            meta = json.loads(fetch(f"{root}/{version}/json"))
        file = universal(meta, python)
        if file:
            return version, file["filename"], file["url"], file["digests"]["sha256"], False
    if native:
        filename = native["file_name"]
        url = f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE}/full/{filename}"
        return native["version"], filename, url, native["sha256"], True
    raise ValueError(
        f"{req} has no compatible pure wheel or Pyodide build for Python {python}. Try pinning another release."
    )


def resolve(requirements: list[str], lock: dict) -> dict[str, Wheel]:
    python, index = lock["info"]["python"], lock["packages"]
    env = dict(
        python_version=".".join(python.split(".")[:2]),
        python_full_version=python,
        implementation_version=python,
        implementation_name="cpython",
        os_name="posix",
        sys_platform="emscripten",
        platform_system="Emscripten",
        platform_machine="wasm32",
        platform_release="",
        platform_version="",
        platform_python_implementation="CPython",
    )
    queue = deque((Requirement(r), True) for r in requirements)
    wheels, extras = {}, {}
    total = 0
    while queue:
        req, main = queue.popleft()
        if req.url:
            raise ValueError("Only named package requirements from PyPI are supported")
        name = canonicalize_name(req.name)
        if req.marker and not req.marker.evaluate({**env, "extra": ""}):
            continue
        if name not in wheels:
            if len(wheels) >= 64:
                raise ValueError("More than 64 dependencies")
            v, filename, url, sha, builtin = select(req, index, python, main)
            if not re.fullmatch(r"[\w.+-]+\.whl", filename):
                raise ValueError("Unexpected wheel filename")
            data = fetch(url, sha)
            total += len(data)
            if total > LIMIT:
                raise ValueError("Combined wheels exceed 96 MiB")
            wheels[name] = Wheel(name, v, filename, url, sha, builtin, data)
        wheel = wheels[name]
        if not req.specifier.contains(wheel.version):
            raise ValueError(
                f"{req} conflicts with {name}=={wheel.version}. Pin a compatible version with --with."
            )
        if name in extras and req.extras <= extras[name]:
            continue
        extras.setdefault(name, set()).update(req.extras)
        meta = wheel.metadata()
        if not SpecifierSet(meta.get("Requires-Python", "")).contains(python):
            raise ValueError(
                f"{name} requires Python {meta['Requires-Python']}, the runtime uses {python}"
            )
        dependencies = (
            index[name]["depends"] if wheel.builtin else meta.get_all("Requires-Dist", [])
        )
        for dep in dependencies:
            child = Requirement(dep)
            if not child.marker or any(
                child.marker.evaluate({**env, "extra": x}) for x in ["", *req.extras]
            ):
                child.marker = None
                queue.append((child, False))
    return wheels
