"""Explicit public inputs for Python apps, kept separate from program sources."""

import json
import math
import re
from pathlib import Path

from .analyze import safe_path
from .assets import encode

# Directory expansion must not follow links or sweep build trees and credentials
# into a shareable page. Refuse suspicious content instead of silently losing it.
PRIVATE = re.compile(
    r"(^\.|^(?:__pycache__|node_modules|venv|env|site-packages|__pypackages__|"
    r"id_(?:rsa|ed25519|ecdsa)|credentials?|secrets?|cookies?|passwords?|tokens?)(?:[._-]|$)"
    r"|\.(?:pem|key|pfx|p12|kdbx|pyc)$)",
    re.I,
)
MAX_FILES = 1024
MAX_SIZE = 32 << 20


def _design_palette(raw):
    """Recognize a deliberately small, typed subset of public design tokens.

    Never accept arbitrary strings, duplicate fields or metadata in this exception.
    This applies only to explicitly named files, never a directory traversal.
    """

    def unique(entries):
        pairs = dict(entries)
        if len(pairs) != len(entries):
            raise ValueError("Duplicate field")
        return pairs

    def typed(node, depth=0):
        if depth > 8 or not isinstance(node, dict) or not node:
            return False
        for prefix in ("$", ""):
            if set(node) == {prefix + "type", prefix + "value"}:
                kind, value = node[prefix + "type"], node[prefix + "value"]
                if kind == "color" and isinstance(value, str):
                    return bool(
                        re.fullmatch(
                            r"#(?:[\da-fA-F]{3,4}|[\da-fA-F]{6}|[\da-fA-F]{8})", value, re.ASCII
                        )
                    )
                if kind == "dimension" and isinstance(value, str):
                    return bool(
                        re.fullmatch(r"-?\d{1,5}(?:\.\d{1,6})?(?:px|rem|em|%)", value, re.ASCII)
                    )
                return (
                    kind == "number"
                    and type(value) in (int, float)
                    and abs(value) < 1e6
                    and math.isfinite(value)
                )
        return all(
            re.fullmatch(r"[A-Za-z0-9_-]{1,48}", key)
            and not PRIVATE.search(key)
            and typed(item, depth + 1)
            for key, item in node.items()
        )

    try:
        return typed(json.loads(raw.decode("utf8"), object_pairs_hook=unique))
    except (ValueError, RecursionError):
        return False


def public_samples(paths):
    """Read only named files or directories. Never look up an argv path on the host."""
    samples = {}
    total = 0
    visits = 0

    def add(path, name):
        nonlocal total, visits
        visits += 1
        if visits > 4096 or name.count("/") > 11:
            raise ValueError("Sample folder has too many entries or is too deeply nested")
        safe_path(name)
        palette = name == "tokens.json" and path.is_file() and not path.is_symlink()
        if path.is_symlink() or (PRIVATE.search(path.name) and not palette):
            raise ValueError(f"Refusing linked, hidden or private sample: {path}")
        if path.is_dir():
            before = len(samples)
            for child in sorted(path.iterdir()):
                add(child, name + "/" + child.name)
            if len(samples) == before:
                raise ValueError(f"Empty sample folder: {path}")
            return
        if not path.is_file():
            raise ValueError(f"Expected a regular sample file: {path}")
        if name in samples:
            raise ValueError(f"Duplicate filename: {name}")
        size = path.stat().st_size
        total += size
        if size > 16 << 20:
            raise ValueError(f"{path} exceeds the 16 MiB limit")
        if total > MAX_SIZE or len(samples) >= MAX_FILES:
            raise ValueError("Samples exceed 1,024 files or 32 MiB")
        data = path.read_bytes()
        if palette and (size > 256000 or not _design_palette(data)):
            raise ValueError(f"Refusing linked, hidden or private sample: {path}")
        samples[name] = encode(data)

    for path in paths:
        add(path, path.name)
    return samples


def sample_name(value, samples):
    path = value.removeprefix("./")
    if path in samples:
        return path
    return Path(path).name if Path(path).name in samples else None


def folder_control(parts, samples, directory, *, multiple=False):
    """Bind one tree to its relative path, leaving the original argv intact.

    A documentation build may read a config and a subfolder without naming either.
    These auxiliary files are mounted in the working directory, never appended to argv.
    """
    roots = {s.split("/", 1)[0] for s in samples if "/" in s}
    if directory is not None and (not isinstance(directory, str) or not directory):
        raise ValueError("Expected a relative input directory")
    referenced = {f["sample"] for f in parts if f.get("sample")}
    candidates = []
    for f in parts:
        value = f.get("value")
        if (
            not isinstance(value, str)
            or not value
            or f["kind"] in ("output", "stdin")
            or f.get("sample")
        ):
            continue
        path = value.removeprefix("./").removesuffix("/")
        if (
            f.get("directory")
            or value == directory
            or value == "@files"
            or path in roots
            or (directory is None and not referenced and value in (".", "./"))
            or (
                directory is None
                and value.endswith("/")
                and "://" not in value
                and not f.get("flag")
            )
        ):
            candidates.append(f)
    if directory and not candidates and directory not in (".", "./"):
        raise ValueError("Use the --directory value in the example command")
    extra = samples.keys() - referenced
    if not candidates and directory is None:
        if not extra or multiple:
            return
        missing = [
            f.get("path")
            for f in parts
            if f["kind"] == "file" and not f.get("sample") and f.get("required")
        ]
        if missing:
            raise ValueError(f"Use the sample filename in the command: {sorted(extra)}")
    if any(f["value"] == "@files" for f in candidates) and len(candidates) > 1:
        raise ValueError("Use one @files placeholder per task")
    value = candidates[0]["value"] if len(candidates) == 1 else "."
    mount = (
        ""
        if value in (".", "./", "@files")
        else safe_path(value.removeprefix("./").removesuffix("/"))
    )
    if multiple and mount in roots:
        extra = {name for name in extra if name.startswith(mount + "/")}
    if (
        mount
        and any(n.startswith(mount + "/") for n in extra)
        and not all(n.startswith(mount + "/") for n in extra)
    ):
        mount = ""
    if value == "@files" and candidates[0].get("flag"):
        raise ValueError("Use @files as a positional placeholder")
    for f in candidates:
        f.update(kind="literal")
    prefix = ""
    if len(roots) == 1 and extra:
        root = next(iter(roots)) + "/"
        if all(n.startswith(root) for n in extra):
            if not referenced or mount:
                prefix = root
            elif not candidates and directory is None:
                # Match a future folder selection to its original position
                # beside the explicitly named file, e.g. config + src/.
                mount, prefix = root[:-1], root
    control = dict(
        key="$files",
        kind="folder",
        label="Source files",
        mount=mount,
        tree=sorted(extra),
        strip=prefix,
        value=value,
        implicit=True,
        expand=value == "@files",
    )
    if control["expand"]:
        parts[parts.index(candidates[0])] = control
    else:
        parts.insert(0, control)


def classify(parts, samples, overrides, directory, *, explicit):
    """Explicit samples and parser declarations outrank path heuristics."""
    roots = {s.split("/", 1)[0] for s in samples if "/" in s}
    # Output operands can precede the input (e.g. database, table, CSV).
    # A matching --sample is a stronger signal than argument order.
    source_stems = {
        Path(str(p["value"])).stem
        for p in parts
        if p.get("kind") != "output"
        and p.get("dec", {}).get("file_role") != "output"
        and sample_name(str(p["value"]), samples)
    }
    for p in parts:
        value = str(p["value"])
        dec = p.get("dec", {})
        name = dec.get("key", p["key"]).lower().lstrip("-").replace("-", "_")
        if p["key"] in overrides or p.get("kind") in ("bool", "output") or p.get("command"):
            continue
        if value and sample_name(value, samples) and dec.get("file_role") != "output":
            p["kind"] = "file"
            continue
        # A declared Path can point at an uploaded tree. Preserve its trailing
        # slash until folder_control binds it, before validating file names.
        if dec.get("file_role") != "output" and (
            value.removeprefix("./").removesuffix("/") in roots
            or (value.endswith("/") and "://" not in value and not p.get("flag"))
        ):
            p["directory"] = True
        if not p.get("flag") and name in (
            "directory",
            "folder",
            "dir",
            "input_directory",
            "input_dir",
            "srcdir",
            "source_dir",
        ):
            if not value:
                value = next(iter(roots)) if len(roots) == 1 else "input"
                p["value"] = value
            p["directory"] = True
        if (
            not explicit
            and dec.get("nargs") in ("+", "*")
            and not p.get("flag")
            and not value
            and name in ("files", "paths", "filenames", "inputs", "src")
        ):
            value = p["value"] = "@files"
        if not value:
            continue
        if value in (".", "./", "@files", directory) or p.get("directory"):
            p["kind"] = "literal"
            continue
        if p.get("kind") or dec.get("file_role") or not samples:
            continue
        path = Path(value)
        if not re.fullmatch(r"\.[a-zA-Z0-9]{1,12}", path.suffix):
            continue
        if p.get("flag"):
            if name in (
                "imagefile",
                "outputfile",
                "outputfilename",
                "outfile",
                "save_as",
                "output_file",
            ):
                p["kind"] = "output"
            continue
        # A positional destination may be declared as a generic Path or a
        # string. FileType("r") and explicit input names still take precedence.
        if (
            name not in {"input", "file", "files", "path", "paths", "filename", "input_file"}
            and not dec.get("choices")
            and source_stems
            and (
                path.stem in source_stems
                or name.startswith(("output_", "outfile_", "destination_", "out_file_"))
                or re.fullmatch(
                    r"(?:out(?:put)?|dest(?:ination)?|result|converted|export)(?:[-_]\w+|\d+)?",
                    path.stem.lower(),
                )
            )
        ):
            p["kind"] = "output"
