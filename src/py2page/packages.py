"""Fetch immutable runtime assets and resolve compatible wheels without installing them."""

import ast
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
from dataclasses import dataclass
from email.parser import BytesParser
from functools import lru_cache
from http.client import IncompleteRead
from importlib.util import resolve_name
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

from packaging.specifiers import SpecifierSet
from packaging.tags import compatible_tags
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version

from . import ports
from .entrypoints import PARSER_SOURCE, declarations, sample_command, selected_source
from .runtimes import DEFAULT, RUNTIMES, for_target
from .runtimes import PYODIDE as PYODIDE
from .syntax import parse as parse_source

RUNTIME_SHA = DEFAULT.digest
CORE = DEFAULT.names
LIMIT = 96 * 1024 * 1024
MIRRORS = {"registry.npmjs.org", "pypi.org", "files.pythonhosted.org", "cdn.jsdelivr.net"}


def cache_dir():
    return Path(os.getenv("PY2PAGE_CACHE", Path.home() / ".cache" / "py2page"))


def fetch(url: str, digest: str | None = None) -> bytes:
    if urlsplit(url).scheme != "https" or urlsplit(url).hostname not in MIRRORS:
        raise ValueError(f"Unexpected download location {url}")
    cached_only = os.getenv("PY2PAGE_CACHE_ONLY") == "1"
    cache = cache_dir()
    if not cached_only:
        cache.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(url.encode()).hexdigest()
    path = cache / key
    if path.is_file():
        data = path.read_bytes()
        if digest and hashlib.sha256(data).hexdigest() == digest:
            return data
        if not digest and (cached_only or time.time() - path.stat().st_mtime < 86400):
            return data
        if cached_only:
            raise ValueError(f"Cached SHA-256 mismatch for {url}")
    if cached_only:
        raise ValueError(f"Not in the build cache: {url}. Unset PY2PAGE_CACHE_ONLY to fetch it.")
    for attempt in range(3):
        try:
            with urlopen(url, timeout=35) as response:
                data = response.read(LIMIT + 1)
                # HTTPResponse.read(n) can return early without IncompleteRead.
                # Retry a truncated transfer, never a complete digest mismatch.
                length = response.headers.get("Content-Length", "")
                if length.isdecimal() and len(data) <= LIMIT and len(data) < int(length):
                    raise URLError("Incomplete download")
            break
        except HTTPError as error:
            if error.code == 404:
                raise ValueError(f"Release or file not found at {url}") from error
            if error.code < 500 or attempt == 2:
                raise
        except (URLError, TimeoutError, IncompleteRead) as error:
            if attempt == 2:
                raise OSError(f"Could not download {url}: {error}") from error
        time.sleep(attempt + 1)
    if len(data) > LIMIT:
        raise ValueError("Download exceeds 96 MiB")
    if digest and hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"SHA-256 mismatch for {url}")
    with tempfile.NamedTemporaryFile(dir=cache, delete=False) as temp:
        temp.write(data)
    os.replace(temp.name, path)
    return data


def runtime(target=DEFAULT):
    # One unpacked distribution for repeated builds in a process. The bytes
    # are immutable, but callers may replace entries in their own manifest.
    return dict(_runtime(target))


@lru_cache(maxsize=1)
def _runtime(target):
    url = f"https://registry.npmjs.org/pyodide/-/pyodide-{target.version}.tgz"
    with tarfile.open(fileobj=io.BytesIO(fetch(url, target.digest)), mode="r:gz") as tar:
        core = {name: tar.extractfile("package/" + name).read() for name in target.names}
    if json.loads(core["pyodide-lock.json"])["info"]["python"] != target.python:
        raise ValueError("The pinned Pyodide archive has an unexpected Python version")
    return core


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


def coinstalled(wheels):
    """Keep split packages together when Pyodide supplies a pure parent.

    Regular packages with __init__.py do not search a second sys.path
    location for plugins. Reuse the exact locked wheel in the same virtual
    directory as its siblings. Let Pyodide install all native extensions.
    """
    pure = [w for w in wheels.values() if w.builtin and w.filename.endswith("-none-any.whl")]
    if not pure or all(w.builtin for w in wheels.values()):
        return set()

    def modules(w):
        with w.archive() as archive:
            return {
                item.filename
                for item in archive.infolist()
                if "/" in item.filename
                and item.filename.endswith(".py")
                and item.filename.partition("/")[0].isidentifier()
            }

    siblings = {path for w in wheels.values() if not w.builtin for path in modules(w)}
    roots = {p.partition("/")[0] for p in siblings}
    same = set()
    for w in pure:
        paths = modules(w)
        if not any(p.partition("/")[0] in roots for p in paths):
            continue
        if paths & siblings:
            raise ValueError(f"Conflicting Python modules in {w.name}: {min(paths & siblings)}")
        with w.archive() as archive:
            validate_archive(archive)
        same.add(w.name)
        siblings.update(paths)
    return same


def forwarded_module(source, module, function, *, package):
    """Follow one explicit re-export of the console callable inside its own wheel."""
    try:
        body = parse_source(source).body
    except (SyntaxError, ValueError, RecursionError):
        return
    for node in body:
        if not isinstance(node, ast.ImportFrom) or not node.module:
            continue
        if not any((item.asname or item.name) == function for item in node.names):
            continue
        try:
            target = resolve_name(
                "." * node.level + node.module, module if package else module.rpartition(".")[0]
            )
        except ImportError:
            continue
        if target.partition(".")[0] == module.partition(".")[0]:
            return target.replace(".", "/")


def console_scripts(archive):
    points = {}
    for name in archive.namelist():
        if name.count("/") == 1 and name.endswith(".dist-info/entry_points.txt"):
            ini = configparser.ConfigParser(interpolation=None)
            ini.optionxform = str
            ini.read_string(archive.read(name).decode())
            if "console_scripts" in ini:
                points.update(ini["console_scripts"])
    return points


@dataclass
class Wheel:
    name: str
    version: str
    filename: str
    url: str
    sha256: str
    builtin: bool
    data: bytes
    source_digest: str = ""
    python_only: bool = False
    requirements: tuple[str, ...] = ()
    conversions: tuple[str, ...] = ()
    port: bool = False
    platform_digest: str = ""

    def archive(self):
        return zipfile.ZipFile(io.BytesIO(self.data))

    def metadata(self):
        with self.archive() as z:
            validate_archive(z)
            names = [
                n for n in z.namelist() if n.count("/") == 1 and n.endswith(".dist-info/METADATA")
            ]
            if len(names) != 1:
                raise ValueError(f"Invalid metadata in {self.filename}")
            meta = BytesParser().parsebytes(z.read(names[0]), headersonly=True)
            if canonicalize_name(meta["Name"]) != self.name or Version(meta["Version"]) != Version(
                self.version
            ):
                raise ValueError(f"Metadata does not match {self.filename}")
            return meta

    def module_entry(self, module: str):
        """Only an actual module from the requested distribution may be targeted."""
        if not all(part.isidentifier() for part in module.split(".")):
            raise ValueError("Use a dotted Python module name")
        stem = module.replace(".", "/")
        with self.archive() as z:

            def read(name):
                if name in z.NameToInfo and z.getinfo(name).file_size <= 512000:
                    return z.read(name)

            for path in (stem + "/__main__.py", stem + ".py"):
                if path in z.namelist():
                    entry = dict(kind="module", target=module, command=module)
                    return entry, declarations(path, z.read(path), read)
        raise ValueError(f"Cannot find a runnable module {module!r} in {self.name}")

    def entry(self, command: str | None, *, samples=(), warnings=None):
        """Read entry points as data. Do not import the distribution on the build host."""
        with self.archive() as z:
            points = console_scripts(z)
            scripts = {
                n.rsplit("/", 1)[1]: n
                for n in z.namelist()
                if re.fullmatch(r"[^/]+\.data/scripts/[\w.+-]+", n)
            }
            modules = [
                n.split("/")[0]
                for n in z.namelist()
                if n.count("/") == 1 and n.endswith("/__main__.py")
            ]
            available = (
                ", ".join([*points, *scripts, *("python -m " + m for m in modules)])
                or "no console scripts"
            )
            if command and command not in points:
                script = scripts.get(command)
                if script:
                    return dict(kind="script", target="/pkgs/" + script, command=command), z.read(
                        script
                    )
                raise ValueError(f"Unknown command {command!r}. Available commands: {available}")
            if not command:
                command = next((k for k in points if canonicalize_name(k) == self.name), None)
                if not command and len(points) == 1:
                    command = next(iter(points))
                if not command and len(modules) == 1 and modules[0] in points:
                    # A distribution can add a namespace prefix to an otherwise
                    # identical console command and runnable module.
                    if self.name.endswith("-" + canonicalize_name(modules[0])):
                        command = modules[0]
            if not command and len(points) + len(scripts) > 1:
                if matched := sample_command([*points, *scripts], samples, self.name):
                    if warnings is not None:
                        warnings.append(
                            f"Selected {matched} for the supplied sample. Use --bin to change it."
                        )
                    return self.entry(matched)
            if not command:
                mod = self.name.replace("-", "_")
                if not points:
                    if mod in modules or len(modules) == 1:
                        return self.module_entry(mod if mod in modules else modules[0])
                    if len(scripts) == 1 or self.name in scripts:
                        return self.entry(
                            self.name if self.name in scripts else next(iter(scripts))
                        )
                raise ValueError(
                    f"Choose --bin or specify a command via --example. Available: {available}"
                )
            entry = points[command].split("[")[0].strip()
            module, _, func = entry.partition(":")
            if not func or not all(p.isidentifier() for p in (module + "." + func).split(".")):
                raise ValueError(f"Invalid console entry {entry!r}")
            base = module.replace(".", "/")
            root = module.split(".")[0]
            # Common CLI declaration modules often sit beside the console entry.
            candidates = [base + ".py", base + "/__init__.py"]
            for filename in tuple(candidates):
                if filename not in z.namelist() or z.getinfo(filename).file_size > 128000:
                    continue
                forwarded = forwarded_module(
                    z.read(filename), module, func, package=filename.endswith("/__init__.py")
                )
                if forwarded:
                    candidates.extend([forwarded + ".py", forwarded + "/__init__.py"])
            candidates.append(root + "/cli.py")
            for stem in ("options", "arguments", "cli_options"):
                filename = f"{root}/{stem}.py"
                if filename in z.namelist() and z.getinfo(filename).file_size <= 320000:
                    candidates.append(filename)
            sources = {
                n: selected_source(z.read(n), entry, points) if n in candidates[:2] else z.read(n)
                for n in dict.fromkeys(candidates)
                if n in z.NameToInfo and z.getinfo(n).file_size < 1500000
            }
            source = b"\n".join(sources.values())
            if source and not PARSER_SOURCE.search(source):

                def read(path):
                    if path in z.NameToInfo and z.getinfo(path).file_size <= 512000:
                        return z.read(path)

                for path in candidates[:2]:
                    if path in sources:
                        extra = declarations(
                            path, sources[path], read, func, parser_only=True, exclude=sources
                        )
                        if extra:
                            source += b"\n" + extra
                        break
            return dict(kind="console", target=entry, command=command), source


def universal(meta, python):
    major, minor, *_ = python.split(".")
    interpreters = {f"py{major}", *(f"py{major}{n}" for n in range(int(minor) + 1))}
    for file in meta["urls"]:
        if file.get("yanked") or not file["filename"].endswith(".whl"):
            continue
        if not SpecifierSet(file.get("requires_python") or "").contains(python):
            continue
        tags = parse_wheel_filename(file["filename"])[3]
        if any(
            tag.abi == "none" and tag.platform == "any" and tag.interpreter in interpreters
            for tag in tags
        ):
            return file


def wasm_wheel(files, python):
    """PyPI may publish a matching WebAssembly wheel outside the Pyodide lock.

    Match CPython extensions to the exact ABI. A ctypes library may be
    independent of the interpreter ABI while still requiring a particular
    Emscripten build. Never accept a host or generic WASI platform.
    """
    target = for_target(python)
    major, minor, *_ = python.split(".")
    if not target.python.startswith(f"{major}.{minor}."):
        return
    abi = f"cp{major}{minor}"
    independent = None
    for file in files:
        filename = file["filename"]
        if file.get("yanked") or not filename.endswith(".whl") or target.platform not in filename:
            continue
        if not SpecifierSet(file.get("requires_python") or "").contains(python):
            continue
        tags = parse_wheel_filename(filename)[3]
        if any(t.abi == t.interpreter == abi and t.platform == target.platform for t in tags):
            return file
        if independent is None:
            independent = {
                tag
                for tag in compatible_tags(
                    (int(major), int(minor)), interpreter=abi, platforms=[target.platform]
                )
                if tag.platform == target.platform and tag.abi == "none"
            }
        if independent.intersection(tags):
            return file


@dataclass(frozen=True)
class OptionalSources:
    """One source archive to inspect after exhausting browser wheels."""

    release: tuple
    python_only: bool


@dataclass(frozen=True)
class LegacyScripts:
    """An opt-in fallback for pure script-only Python 2 distributions."""

    release: tuple


def legacy_script_paths(data):
    # Do not treat arbitrary Python 2 packages as Python 3-compatible.
    # Permit only small plain scripts, never extension modules, startup files,
    # packages, custom installation data or implicit dependency upgrades.
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        validate_archive(z)
        paths = []
        for item in z.infolist():
            name = item.filename
            if item.is_dir() or re.fullmatch(r"[\w.-]+\.dist-info/[^/]+", name):
                continue
            if (
                not re.fullmatch(r"[\w.-]+\.data/scripts/[\w.-]+\.py", name)
                or item.file_size > 256000
            ):
                return ()
            paths.append(name)
        if len(paths) > 8:
            return ()
        return tuple(sorted(paths))


def upload_day(file):
    """UTC date in the PyPI release index. Never fall back to the host clock."""
    stamp = file.get("upload_time_iso_8601") or file.get("upload_time")
    if isinstance(stamp, str) and re.match(r"^\d{4}-\d{2}-\d{2}T", stamp):
        return stamp[:10]


def uploaded_by(file, day):
    value = upload_day(file)
    return bool(value and value <= day)


def matching_releases(req, *, as_of=None):
    name = canonicalize_name(req.name)
    meta = json.loads(fetch(f"https://pypi.org/pypi/{name}/json"))
    releases = meta.get("releases", {})
    if as_of:
        # Compare the upload date of each file, not the first release date.
        # A wheel can be published after its sdist, even under the same label.
        releases = {
            label: [f for f in files if uploaded_by(f, as_of)] for label, files in releases.items()
        }
    choices = []
    for label, files in releases.items():
        if not files:
            continue
        try:
            version = Version(label)
        except ValueError:
            continue
        if req.specifier.contains(version, prereleases=req.specifier.prereleases or False):
            choices.append((version, label))
    return releases, sorted(choices, reverse=True)[:80]


def release_runtime(req):
    """Prefer a browser ABI for the requested release before considering older pins."""
    if req.url or req.marker:
        return DEFAULT, None
    releases, choices = matching_releases(req)
    for _, label in choices:
        files = [f for f in releases[label] if not f.get("yanked")]
        if not files:
            continue
        for target in RUNTIMES.values():
            if universal({"urls": files}, target.python) or wasm_wheel(files, target.python):
                return target, label
        # If no supported ABI has a wheel, the lock or static importable
        # sources can still provide it. Honor their declared Python range.
        archives = [f for f in files if f.get("packagetype") == "sdist"]
        for target in RUNTIMES.values():
            if any(
                SpecifierSet(f.get("requires_python") or "").contains(target.python)
                for f in archives
            ):
                return target, label
        return DEFAULT, label
    return DEFAULT, None


def candidates(
    req,
    index,
    python,
    *,
    main,
    locked=False,
    source=True,
    optional_sources=False,
    legacy_scripts=False,
    as_of=None,
):
    """Yield compatible releases without downloading any unselected artifacts."""
    name = canonicalize_name(req.name)
    native = index.get(name)
    if native and (
        not req.specifier.contains(native["version"])
        or not (
            native["file_name"].endswith(".whl")
            or (locked and native.get("package_type") == "shared_library")
            or (
                native.get("package_type") == "cpython_module"
                and native["file_name"].endswith(".zip")
            )
        )
    ):
        native = None
    if native:
        filename = native["file_name"]
        build = (
            native["version"],
            filename,
            for_target(python).cdn + filename,
            native["sha256"],
            True,
        )
        if native.get("package_type") == "cpython_module":
            yield build
            return
        if not main or locked:
            yield build
    if locked:
        return
    releases, choices = matching_releases(req, as_of=as_of)
    yielded = 0
    fallback = None
    pair = None
    legacy = None
    for i, (_, label) in enumerate(choices):
        files = releases[label]
        if i == 0 and main and legacy_scripts and source and not native and len(files) == 1:
            single = files[0]
            if (
                not single.get("yanked")
                and single["filename"].endswith("-py2-none-any.whl")
                and single.get("size", LIMIT) <= 1 << 20
                and SpecifierSet(single.get("requires_python") or "").contains(python)
            ):
                legacy = LegacyScripts(
                    (label, single["filename"], single["url"], single["digests"]["sha256"], False)
                )
        wheel = universal({"urls": files}, python) or wasm_wheel(files, python)
        if wheel:
            yield label, wheel["filename"], wheel["url"], wheel["digests"]["sha256"], False
            yielded += 1
        elif source and (port := ports.available(name, label, files, python)):
            yield port
            yielded += 1
        elif optional_sources and not i and not native:
            pair = ports.portable_pair(label, files, python)
        if native and main and not i:
            yield build
        # A dependency's latest source archive can exceed the offline budget.
        # In task-only mode look for the newest small, compatible release with
        # a statically identifiable Python implementation. Probe just one.
        if (
            (not i or (optional_sources and not fallback and not yielded))
            and not wheel
            and source
            and not native
        ):
            source_file = next(
                (
                    f
                    for f in files
                    if f["filename"].endswith((".tar.gz", ".zip"))
                    and not f.get("yanked")
                    and f.get("packagetype") == "sdist"
                    and SpecifierSet(f.get("requires_python") or "").contains(python)
                ),
                None,
            )
            if source_file:
                release = (
                    label,
                    source_file["filename"],
                    source_file["url"],
                    source_file["digests"]["sha256"],
                    False,
                )
                if not i and not any(f["filename"].endswith(".whl") for f in files):
                    yield release
                    return
                # Some packages publish a platform-tagged wheel solely for a
                # build step such as translations. Look for an importable CLI
                # in a small source archive, never execute its backend.
                if (main or optional_sources) and source_file.get("size", LIMIT) <= 12 << 20:
                    fallback = OptionalSources(release, python_only=optional_sources)
        # Permit one more generation of transitive releases when a set of
        # plugins moved together to a newer, incompatible host API. There is
        # also a global backtracking budget in Resolver.
        if yielded >= (5 if main else 10):
            return
    if native and main and not choices:
        yield build
    if pair and not yielded:
        yield pair
    if fallback and not yielded:
        yield fallback
    elif legacy and not yielded:
        yield legacy


def unavailable(req, python):
    return f"{req} has no compatible pure Python archive, WebAssembly wheel or Pyodide build for Python {python}. Check the version or try a different --python target."


def select(req, index, python, main):
    """Wheel-only lookup used by the command catalog."""
    result = next(candidates(req, index, python, main=main, source=False), None)
    if result is None:
        raise ValueError(unavailable(req, python))
    return result


class SourceLimit(ValueError):
    """A verified source archive exceeds a static packaging budget."""

    def __init__(self, name, version, reason):
        super().__init__(f"Cannot use {name} source without a build step: {reason}")
        self.package = name
        self.version = version


def acquire(name, item):
    if isinstance(item, ports.PlatformPair):
        return ports.compare_platforms(name, item)
    if isinstance(item, tuple) and isinstance(item[0], ports.Port):
        return item[0].load(name, item[1])
    probe = isinstance(item, OptionalSources)
    partial = probe and item.python_only
    version, filename, url, sha, builtin = (
        item.release if probe or isinstance(item, LegacyScripts) else item
    )
    if not re.fullmatch(r"[\w.+-]+\.(whl|zip|tar\.gz)", filename):
        raise ValueError("Unexpected package filename")
    data = fetch(url, sha)
    source_digest = ""
    hints = []
    conversions = []
    if isinstance(item, LegacyScripts):
        conversions = legacy_script_paths(data)
        if not conversions:
            return None
    if not builtin and not filename.endswith(".whl"):
        from .sdist import ArchiveLimit, repack

        try:
            data = repack(
                data,
                name,
                version,
                python_only=partial,
                probe=probe,
                hints=hints,
                conversions=conversions,
            )
            if data is None:
                return None
        except ArchiveLimit as exc:
            raise SourceLimit(name, version, exc) from exc
        except ValueError as exc:
            raise ValueError(f"Cannot use {name} source without a build step: {exc}") from exc
        source_digest = sha
        sha = hashlib.sha256(data).hexdigest()
        filename = f"{name}-{version}-sources.zip"
    return Wheel(
        name,
        version,
        filename,
        url,
        sha,
        builtin,
        data,
        source_digest,
        partial,
        tuple(hints),
        tuple(conversions),
    )


def resolve(
    requirements,
    lock,
    *,
    hints=None,
    omitted=None,
    local=None,
    skipped_hints=None,
    pinned=(),
    deps_as_of=None,
):
    from .resolver import Resolver

    return Resolver(lock, hints, omitted, deps_as_of=deps_as_of).resolve(
        requirements, local, skipped_hints, pinned
    )
