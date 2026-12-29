"""Emulate the legacy distutils build_py_2to3 step only inside the worker."""

import io
import json
import sys
import tokenize
from pathlib import Path


# A Python 2 text file returned 8-bit strings, often decoded explicitly.
# Represent each byte by a single code point until the script picks a codec.
# Bind this only in the converted script's globals. Never patch builtins, io,
# Python 3 packages, or explicit binary streams. It isn't a Python 2 VM.
class _ByteText(str):
    def decode(self, encoding="ascii", errors="strict"):
        return _Decoded(self.encode("latin-1").decode(encoding, errors))


class _Decoded(str):
    def encode(self, encoding="ascii", errors="strict"):
        return _ByteText(super().encode(encoding, errors).decode("latin-1"))


class _TextFile(io.TextIOWrapper):
    def read(self, *args):
        return _ByteText(super().read(*args))

    def readline(self, *args):
        return _ByteText(super().readline(*args))


def legacy_open(file, mode="r", buffering=-1, **kwargs):
    if "b" in mode or kwargs:
        return open(file, mode, buffering, **kwargs)
    raw_mode = mode.replace("U", "").replace("t", "") or "r"
    raw = open(file, raw_mode + "b", -1 if buffering == 1 else buffering)
    return _TextFile(
        raw,
        encoding="latin-1",
        newline=None if "U" in mode else "\n",
        line_buffering=buffering == 1,
    )


def convert_legacy_sources(payload):
    # The pinned runtime supplement is unpacked with the guest sources.
    # Keep the standard library first, before adding the guest site directory.
    root = Path("/pkgs")
    sys.path.append(str(root))
    try:
        from lib2to3.refactor import RefactoringTool, get_fixers_from_package

        tool = RefactoringTool(get_fixers_from_package("lib2to3.fixes"))
        for name in json.loads(payload):
            path = (root / name).resolve()
            if not path.is_relative_to(root) or path.suffix != ".py":
                raise ValueError("Invalid source conversion path")
            with tokenize.open(path) as f:
                source, encoding = f.read(), f.encoding
            tree = tool.refactor_string(source + "\n", str(path))
            if tree is None:
                raise ValueError(f"Cannot convert {name} from Python 2")
            if tree.was_changed:
                path.write_text(str(tree)[:-1], encoding=encoding)
    finally:
        sys.path.remove(str(root))
