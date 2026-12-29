"""Read public npm tarballs as data. No npm install, lifecycle scripts or Git URLs."""

import base64
import gzip
import hashlib
import io
import json
import re
import tarfile
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from .packages import fetch

REGISTRY = "https://registry.npmjs.org/"
SEGMENT = r"[a-zA-Z0-9][a-zA-Z0-9._~-]*"
NAME = re.compile(rf"(?:@{SEGMENT}/)?{SEGMENT}")
SPEC = re.compile(rf"({NAME.pattern})(?:@(latest|\d+\.\d+\.\d+(?:-[\w.-]+)?(?:\+[\w.-]+)?))?")
SOURCE = {".js", ".mjs", ".cjs", ".ts", ".mts", ".cts", ".jsx", ".tsx"}
NOTICE = re.compile(r"^(?:licen[sc]e|copying|copyright|notice|authors)(?:[._-].*)?$", re.I)
MAX_TREE = 96 << 20
MAX_PACKAGES = 384
MAX_TAR = 48 << 20
DATA_TYPES = {
    ".css",
    ".styl",
    ".less",
    ".scss",
    ".sass",
    ".hbs",
    ".mustache",
    ".tmpl",
    ".tpl",
    ".ejs",
    ".pug",
    ".pegjs",
    ".txt",
    ".html",
    ".yaml",
    ".yml",
    ".toml",
    ".xml",
    ".json",
    ".csv",
    ".svg",
}


def parse_spec(value):
    match = SPEC.fullmatch(value) if isinstance(value, str) else None
    if not match or len(value) > 256:
        raise ValueError("Use --npm NAME or --npm NAME@X.Y.Z from the public npm registry")
    return match[1], match[2] or "latest"


def overrides(pins):
    """Direct additions and explicit npm aliases. Never infer registry names from JS."""
    if not isinstance(pins, (list, tuple)) or len(pins) > 64:
        raise ValueError("Use a list of up to 64 direct npm dependencies")
    result = {}
    for pin in pins:
        if not isinstance(pin, str):
            raise ValueError("Use --with NAME@X.Y.Z for JavaScript dependencies")
        if "@npm:" in pin:
            key, target = pin.split("@npm:", 1)
            if not NAME.fullmatch(key) or len(key) > 214:
                raise ValueError("Use --with NAME@npm:ALIAS@X.Y.Z")
            name, version = parse_spec(target)
            if version == "latest":
                raise ValueError("Select an exact version for an npm alias")
            req = "npm:" + name + "@" + version
        else:
            key, req = parse_spec(pin)
        if key in result:
            raise ValueError(f"Duplicate npm dependency: {key}")
        result[key] = req
    return result


def entries(data, root_name=None):
    """Never extract links or accept a path outside npm's package/ prefix."""
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
        raw = stream.read(MAX_TAR + 1)
    if len(raw) > MAX_TAR:
        raise ValueError("npm tarball expands beyond 48 MiB")
    seen = {}
    prefix = None
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
        for i, member in enumerate(tar):
            if i >= 8192:
                raise ValueError("Too many entries in npm archive")
            name = member.name.rstrip("/")
            # Some packers emit package/./dist. Only normalize internal dot
            # segments. Group aliases before handing paths to the staging tree.
            path = PurePosixPath(name)
            if prefix is None and path.parts:
                first = path.parts[0]
                # Older declaration packages use a directory such as "math v2.0".
                versioned = root_name and re.fullmatch(
                    re.escape(root_name) + r" v\d+\.\d+(?:\.\d+)?", first
                )
                if first in ("package", root_name) or versioned:
                    prefix = first
            if (
                not path.parts
                or path.parts[0] != prefix
                or ".." in path.parts
                or name.startswith("./")
                or name.endswith("/.")
                or "//" in name
                or re.search(r"[\\:\x00-\x1f]", name)
                or len(name) > 1024
                or name.count("/") >= 48
            ):
                raise ValueError(f"Unsafe npm path {name!r}")
            if member.isdir():
                if path in seen:
                    raise ValueError(f"Duplicate npm directory {name!r}")
                seen[path] = None
                continue
            if (
                len(path.parts) < 2
                or not member.isfile()
                or member.sparse
                or not 0 <= member.size <= MAX_TAR
            ):
                raise ValueError("Only plain files can be bundled from npm")
            content = tar.extractfile(member).read()
            digest = hashlib.sha256(content).digest()
            if path in seen:
                # A few npm archives contain both ./dist and dist. Coalesce
                # only that spelling difference when the payload is identical.
                other = seen[path]
                if not other or other[0] == name or other[1] != digest:
                    raise ValueError(f"Duplicate or conflicting npm path {name!r}")
                seen[path] = None
                continue
            seen[path] = name, digest
            yield path.relative_to(prefix), content


def manifest(data):
    if len(data) > 1 << 20:
        raise ValueError("package.json exceeds 1 MiB")
    result = json.loads(data.decode("utf-8-sig"))
    if not isinstance(result, dict):
        raise ValueError("Expected a package.json object")
    return result


def dependencies(meta):
    """Only required runtime dependencies. Never use dev or build dependencies."""
    result = {}
    for key in ("peerDependencies", "dependencies"):
        records = meta.get(key, {})
        # Some old registries serialized an empty object as an empty list.
        if records == []:
            continue
        if not isinstance(records, dict):
            raise ValueError(f"Invalid {key} in package.json")
        for name, version in records.items():
            if name in meta.get("optionalDependencies", {}):
                continue
            if key == "peerDependencies" and meta.get("peerDependenciesMeta", {}).get(name, {}).get(
                "optional"
            ):
                continue
            if (
                not NAME.fullmatch(name)
                or len(name) > 214
                or not isinstance(version, str)
                or len(version) > 150
            ):
                raise ValueError("Expected named dependencies from the public npm registry")
            result[name] = version
    return result


def matching(version, requirement):
    try:
        from semantic_version import NpmSpec, Version
    except ImportError as exc:
        raise ValueError(
            "Install the js extra to resolve npm dependency ranges: pip install '.[js]'"
        ) from exc
    try:
        # npm allows whitespace after comparison operators, NpmSpec does not.
        allowed = NpmSpec(re.sub(r"([<>=~^])\s+(?=[v\d])", r"\1", requirement or "*"))
    except ValueError as exc:
        raise ValueError(f"Expected an npm version range, received {requirement!r}") from exc
    for label in version:
        try:
            candidate = Version(label)
        except ValueError:
            continue
        if candidate in allowed:
            yield candidate


def metadata(name, requirement):
    if not NAME.fullmatch(name):
        raise ValueError("Invalid npm name")
    if requirement == "latest" or SPEC.fullmatch("x@" + requirement):
        return json.loads(fetch(REGISTRY + name + "/" + requirement))
    # Reject URL, Git, local and workspace references before looking them up.
    list(matching([], requirement))
    package = json.loads(fetch(REGISTRY + name))
    versions = package.get("versions", {})
    choice = max(matching(versions, requirement), default=None)
    if choice is None:
        raise ValueError(f"No public npm version satisfies {name}@{requirement}")
    return versions[str(choice)]


def distribution(name, info):
    version = info.get("version", "")
    if name != info.get("name") or not SPEC.fullmatch(name + "@" + version) or version == "latest":
        raise ValueError("Unexpected npm package metadata")
    dist = info.get("dist", {})
    # Construct the immutable registry path here. Never follow URLs from a manifest.
    url = REGISTRY + name + "/-/" + name.split("/")[-1] + "-" + version + ".tgz"
    if dist.get("tarball") != url:
        raise ValueError(f"Unexpected registry location for {name}@{version}")
    signature = dist.get("integrity", "")
    if not re.fullmatch(r"sha512-[A-Za-z0-9+/]{86}==", signature):
        raise ValueError(f"Missing npm SHA-512 integrity for {name}@{version}")
    data = fetch(url)
    actual = "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode("ascii")
    if actual != signature:
        raise ValueError(f"npm SHA-512 mismatch for {name}@{version}")
    return data, signature


def source_file(path):
    # Executable bin scripts often have no extension.
    return path.suffix.lower() in SOURCE | {".json", ""} and not path.name.endswith(".d.ts")


def public_data(path):
    """Runtime data of the published command, never a local directory sweep."""
    if path.name in ("package.json", "package-lock.json", "tsconfig.json") or path.parts[
        0
    ].lower() in ("fixtures", "test", "tests", "examples", "docs", "coverage"):
        return False
    return path.suffix.lower() in DATA_TYPES or path.name.endswith(".d.ts")


def _download(name, requirement):
    info = metadata(name, requirement)
    version = info.get("version", "")
    if requirement != "latest" and not any(matching([version], requirement)):
        raise ValueError(f"Registry returned an unexpected version for {name}@{requirement}")
    data, signature = distribution(name, info)
    return version, data, signature


@dataclass
class Tree:
    """An isolated Node resolution tree. Reuse an ancestor only when its version matches."""

    root: object
    notices: dict = field(default_factory=dict)
    packages: list = field(default_factory=list)
    total: int = 0
    count: int = 0
    resources: list = field(default_factory=list)
    json_files: list = field(default_factory=list)
    json_refs: set = field(default_factory=set)
    data_refs: set = field(default_factory=set)
    published: bool = False

    def put(self, path, data):
        self.count += 1
        self.total += len(data)
        if self.count > 16000 or self.total > MAX_TREE:
            raise ValueError("JavaScript source tree exceeds 96 MiB or 16,000 files")
        if not path.is_relative_to(self.root) or ".." in path.parts:
            raise ValueError("Invalid JavaScript source path")
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open("xb") as out:
            out.write(data)

    def package(self, folder, name, requirement):
        if folder == self.root:
            self.published = True
        return self._stage(folder, name, _download(name, requirement))

    def _stage(self, folder, name, release):
        version, data, signature = release
        record = dict(name=name, version=version, integrity=signature)
        self.packages.append(record)
        notes = [f"{name}@{version}", REGISTRY + name + "/" + version, signature]
        declarations = []
        uses_library = False
        other_text = []
        suffixes = set()
        reads_files = False
        for path, content in entries(data, name.split("/")[-1]):
            # A published plugin may explicitly import its own .toolrc.json.
            # Stage it for static linking only. Never scan local dotfiles or
            # add unreferenced settings to the browser filesystem.
            if (
                len(path.parts) == 1
                and re.fullmatch(r"\.[\w-]+rc\.json", path.name)
                and len(content) <= 256000
            ):
                self.put(folder / path, content)
                continue
            if "node_modules" in path.parts or any(part.startswith(".") for part in path.parts):
                continue
            if NOTICE.fullmatch(path.name):
                notes.append(content.decode("utf-8", "replace"))
            else:
                wasm = path.suffix == ".wasm" and content.startswith(b"\0asm")
                resource = (
                    wasm
                    or path.suffix.lower() == ".flf"
                    or (folder == self.root and public_data(path))
                )
                # Some CLIs invoke a compiler as a dependency and read the
                # standard lib.*.d.ts files from disk during type checking.
                if folder != self.root and path.parent.name == "lib":
                    if re.fullmatch(r"lib(?:\.[\w-]+)*\.d\.ts", path.name):
                        declarations.append((path, content))
                    elif path.suffix == ".js" and b"getDefaultLibFile" in content:
                        uses_library = True
                if folder == self.root and path.suffix in SOURCE:
                    reads_files |= b"readFile" in content or b"createReadStream" in content
                    # A CLI may locate a dependency with require.resolve,
                    # then read a theme or template from the same distribution.
                    # Stage only named candidates. The linker must still prove
                    # the exact read path before putting it into the HTML.
                    if b"require.resolve" in content and b"readFile" in content:
                        for match in re.finditer(
                            rb"""['"/]([\w.-]{1,128}\.\w{1,8})['"]""", content
                        ):
                            self.data_refs.add(match[1].decode("ascii"))
                    # Some programs ship a directory of application-specific text
                    # templates. Only retain extensions named in a path expression.
                    for match in re.finditer(rb"""\+\s*['"](\.[a-zA-Z]\w{0,11})['"]""", content):
                        suffixes.add(match[1].decode("ascii"))
                if (
                    folder == self.root
                    and not resource
                    and not source_file(path)
                    and len(content) <= 65536
                    and b"\0" not in content
                    and path.parts[0] not in {"tests", "test", "docs", "examples", "fixtures"}
                ):
                    other_text.append((path, content))
                if (
                    resource
                    or source_file(path)
                    or (folder != self.root and path.name in self.data_refs and public_data(path))
                ):
                    self.put(folder / path, content)
                if resource:
                    self.resources.append((folder / path).relative_to(self.root).as_posix())
                elif path.suffix == ".json" and folder != self.root:
                    self.json_files.append((folder / path).relative_to(self.root).as_posix())
                if folder == self.root and source_file(path) and b"import-meta-resolve" in content:
                    # Runtime Node resolution needs the dependency manifests.
                    # This is restricted to published metadata in the tarballs.
                    self.json_refs.add("package.json")
                if source_file(path) and b"createRequire" in content:
                    # A createRequire() call is opaque to the linker. Retain
                    # public JSON modules referenced by name in such sources.
                    for match in re.finditer(rb"""['"]([-\w.@/]+\.json)['"]""", content):
                        self.json_refs.add(match[1].rsplit(b"/", 1)[-1].decode("ascii"))
        if reads_files:
            for path, content in other_text:
                if path.suffix in suffixes:
                    self.put(folder / path, content)
                    self.resources.append(path.as_posix())
        if uses_library:
            for path, content in declarations:
                self.put(folder / path, content)
                self.resources.append((folder / path).relative_to(self.root).as_posix())
        meta = manifest((folder / "package.json").read_bytes())
        if meta.get("name") != name or meta.get("version") != version:
            raise ValueError("npm package.json and registry metadata disagree")
        notes.insert(1, str(meta.get("license", "License not declared")))
        self.notices[name + "@" + version] = "\n\n".join(notes)
        return meta

    def install(self, root_meta, *, direct=None):
        """Match Node's ancestor search with nested installs for conflicting versions."""
        # Resolve siblings concurrently, but stage them in manifest order.
        # Only the main thread mutates the tree. Limit both network concurrency
        # and the number of downloaded archives awaiting extraction.
        with ThreadPoolExecutor(max_workers=4) as workers:
            self._install(root_meta, workers, direct or {})
        self.resources.extend(
            path for path in self.json_files if path.rsplit("/", 1)[-1] in self.json_refs
        )

    def _install(self, root_meta, workers, direct):
        pending = deque([(self.root, root_meta, [self.root])])
        installed = {}
        while pending:
            folder, meta, ancestors = pending.popleft()
            if len(ancestors) > 16:
                raise ValueError("npm dependency nesting exceeds 16 levels")
            siblings = []
            required = dependencies(meta)
            if folder == self.root:
                required.update(direct)
            for name, req in required.items():
                if req.startswith("npm:"):
                    alias, _, spec = req.removeprefix("npm:").rpartition("@")
                    if not NAME.fullmatch(alias):
                        raise ValueError(f"Unsupported npm alias {req!r}")
                else:
                    alias, spec = name, req
                existing = next(
                    (installed[(p, name)] for p in ancestors if (p, name) in installed), None
                )
                if (
                    existing
                    and existing[0] == alias
                    and (spec == "latest" or any(matching([existing[1]], spec)))
                ):
                    continue
                base = folder if existing else self.root
                siblings.append((base, name, alias, spec))
            if len(self.packages) + len(siblings) > MAX_PACKAGES:
                raise ValueError(f"More than {MAX_PACKAGES} npm packages")
            for start in range(0, len(siblings), 4):
                batch = siblings[start : start + 4]
                downloads = [workers.submit(_download, alias, spec) for _, _, alias, spec in batch]
                for (base, name, alias, _), job in zip(batch, downloads, strict=True):
                    child = base / "node_modules" / name
                    child_meta = self._stage(child, alias, job.result())
                    if folder == self.root:
                        self.packages[-1]["direct"] = True
                    if alias != name:
                        self.packages[-1]["alias"] = name
                    installed[(base, name)] = (alias, child_meta["version"])
                    pending.append(
                        (child, child_meta, [child, *ancestors[ancestors.index(base) :]])
                    )
