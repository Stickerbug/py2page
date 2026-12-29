"""Local pure or browser wheels and RECORD-verified commands. No host imports."""

import base64
import hashlib
import io
import re
import zipfile
from email.parser import BytesParser
from importlib import metadata
from pathlib import Path, PurePosixPath

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.tags import parse_tag
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version

from .packages import LIMIT, Wheel, validate_archive, wasm_wheel
from .runtimes import RUNTIMES
from .sample_tree import PRIVATE


def pure(metadata_bytes):
    meta = BytesParser().parsebytes(metadata_bytes, headersonly=True)
    tags = meta.get_all("Tag", [])
    if meta.get("Root-Is-Purelib", "").lower() != "true" or not any(
        tag.endswith("-none-any") and re.search(r"(?:^|\.)py3\d*(?:\.|-)", tag) for tag in tags
    ):
        raise ValueError("Expected a pure Python 3 wheel. Try --package for a Pyodide build.")


def as_wheel(name, version, filename, data, origin, *, browser_tags=None):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        validate_archive(z)
        names = [n for n in z.namelist() if n.count("/") == 1 and n.endswith(".dist-info/WHEEL")]
        if len(names) != 1:
            raise ValueError("Missing or ambiguous WHEEL metadata")
        definition = z.read(names[0])
        if browser_tags:
            declared = BytesParser().parsebytes(definition, headersonly=True).get_all("Tag", [])
            if not any(parse_tag(item) & browser_tags for item in declared):
                raise ValueError("WebAssembly wheel filename and WHEEL tags disagree")
        else:
            pure(definition)
        for member in z.namelist():
            if re.search(r"(?i)\.so(?:\.\d+)*$", member):
                if not browser_tags:
                    raise ValueError("A pure wheel cannot contain native libraries")
                with z.open(member) as fh:
                    if fh.read(8) != b"\0asm\x01\0\0\0":
                        raise ValueError("Expected a WebAssembly module in the browser wheel")
            elif member.lower().endswith((".dll", ".pyd", ".dylib", ".pth", ".egg-link")):
                raise ValueError("Cannot use platform files or import hooks. Try --package.")
    wheel = Wheel(
        name, str(version), filename, origin, hashlib.sha256(data).hexdigest(), False, data
    )
    wheel.metadata()
    return wheel


def local_wheel(path):
    if (
        not path.is_file()
        or path.is_symlink()
        or path.name.startswith(".")
        or path.stat().st_size > LIMIT
    ):
        raise ValueError("Expected a regular wheel of at most 96 MiB")
    name, version, _, tags = parse_wheel_filename(path.name)
    if all(
        t.interpreter.startswith(("py2", "py3")) and t.abi == "none" and t.platform == "any"
        for t in tags
    ) and any(t.interpreter.startswith("py3") for t in tags):
        return as_wheel(name, version, path.name, path.read_bytes(), "local wheel")
    if len(tags) != 1 or not browser_abis(path.name):
        raise ValueError("Use a pure Python 3 wheel or a wheel for a supported Pyodide ABI")
    return as_wheel(
        name, version, path.name, path.read_bytes(), "local browser wheel", browser_tags=tags
    )


def browser_abis(filename):
    return {
        key
        for key, target in RUNTIMES.items()
        if wasm_wheel([{"filename": filename}], target.python)
    }


def local_requirements(paths, existing, package):
    """Preselect an ABI and supply exact pins to the ordinary dependency resolver.

    A local file is deliberate input, never a hint to replace an incompatible
    release or use a host binary. All edges still obey their version constraints.
    """
    if not isinstance(paths, (tuple, list)) or len(paths) > 32:
        raise ValueError("Pass a list of at most 32 local wheel paths")
    pins = []
    size = sum(len(w.data) for w in existing.values())
    for path in paths:
        wheel = local_wheel(path)
        if (
            wheel.name in existing
            or package
            and canonicalize_name(Requirement(package).name) == wheel.name
        ):
            raise ValueError(
                f"Duplicate wheel for {wheel.name}. Use a positional wheel as the main program."
            )
        size += len(wheel.data)
        if size > LIMIT:
            raise ValueError("Combined local wheels exceed 96 MiB")
        existing[wheel.name] = wheel
        pins.append(f"{wheel.name}=={wheel.version}")
    compatible = set(RUNTIMES)
    native = False
    for wheel in existing.values():
        allowed = SpecifierSet(wheel.metadata().get("Requires-Python", ""))
        compatible = {v for v in compatible if allowed.contains(RUNTIMES[v].python)}
        if wheel.url == "local browser wheel":
            compatible &= browser_abis(wheel.filename)
            native = True
    if not compatible:
        raise ValueError("The local wheels require incompatible browser Python versions or ABIs")
    return pins, compatible, native


def installed(command):
    if not isinstance(command, str) or not re.fullmatch(r"[\w][\w.+-]*", command):
        raise ValueError("Pass the installed console command, not a path")
    points = tuple(metadata.entry_points(group="console_scripts", name=command))
    if not points:
        raise ValueError(
            f"Cannot find {command!r} in the builder's Python environment. Try --package."
        )
    if len(points) != 1:
        raise ValueError("Several distributions provide this command. Pass a .whl file instead.")
    dist = points[0].dist
    if dist is None:
        raise ValueError("Missing installed distribution metadata")
    return installed_files(dist)


def installed_files(dist):
    name = canonicalize_name(dist.metadata["Name"], validate=True)
    version = Version(dist.version)
    filename = f"{name}-{version}-installed.zip"
    root = Path(dist.locate_file("")).resolve()
    entries = dist.files
    if not entries or len(entries) > 24000:
        raise ValueError("Missing or oversized RECORD. Provide a pure .whl file.")
    packed = io.BytesIO()
    total = 0
    with zipfile.ZipFile(packed, "w") as archive:
        for item in sorted(entries, key=str):
            path = PurePosixPath(item)
            if path.is_absolute() or ".." in path.parts:
                # Installed console launchers commonly live in ../../../bin and
                # contain the builder's interpreter path. Never copy them.
                continue
            if not path.parts or "__pycache__" in path.parts or path.suffix in (".pyc", ".pyo"):
                continue
            if path.parts[0].endswith(".dist-info"):
                if len(path.parts) < 2:
                    continue
                if path.name not in (
                    "METADATA",
                    "WHEEL",
                    "entry_points.txt",
                    "top_level.txt",
                ) and not (re.match(r"licen[cs]es?|notice|copying|copyright", path.parts[1], re.I)):
                    continue
            if path.suffix in (".pth", ".egg-link", ".so", ".pyd", ".dll", ".dylib"):
                raise ValueError(
                    "Native or editable installation. Use --package or a pure Python wheel."
                )
            if not item.hash or item.hash.mode != "sha256" or item.size is None:
                raise ValueError(
                    f"Missing SHA-256 in {name}'s installed RECORD. Pass a wheel instead."
                )
            current = root
            for part in path.parts:
                current = current / part
                if (
                    current.is_symlink()
                    or part.startswith(".")
                    or (PRIVATE.search(part) and not part.endswith(".py"))
                ):
                    raise ValueError("Refusing a linked or private path from an installed package")
            if (
                not current.is_file()
                or current.stat().st_size != item.size
                or not current.resolve().is_relative_to(root)
            ):
                raise ValueError(
                    f"Installed files differ from {name}'s RECORD. Pass a clean wheel."
                )
            total += item.size
            if total > LIMIT:
                raise ValueError("Installed project exceeds 96 MiB")
            data = current.read_bytes()
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
            if digest != item.hash.value:
                raise ValueError(
                    f"SHA-256 mismatch in {name}'s installed files. Reinstall or pass a clean wheel."
                )
            archive.writestr(zipfile.ZipInfo(str(path)), data, compress_type=zipfile.ZIP_DEFLATED)
    return as_wheel(name, version, filename, packed.getvalue(), "installed distribution")
