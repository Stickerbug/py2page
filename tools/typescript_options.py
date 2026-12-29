"""Normalize TypeScript's compiler help into a reviewed WASI option sheet.

Run on the maintainers' pinned --all capture and matching upstream declaration
file only. No target code is executed. The generated page includes Microsoft's
Apache-2.0 license and the complete upstream NOTICE from the WASI distribution.
"""

import argparse
import hashlib
import re
from pathlib import Path

import zstandard

ROOT = Path(__file__).resolve().parents[1]
HELP = "9f233f0147e3f2166aceef5ee2efa75187a700095696754a17e4641ba3d4ece2"
DECLARATIONS = "b9c0543e63355cd67b44b47779177b6223801ebe5527950246c90d2c6ef8b98d"


def verified(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected input: {path.name}")
    return data.decode("utf8")


def sheet(help_text, source):
    # Keep the outer flag type for List declarations with a nested element type.
    kinds = dict(
        re.findall(
            r'\n\t\tName:\s+"(\w+)",\n\t\tKind:\s+CommandLineOptionType(\w+),',
            source,
        )
    )
    kinds["build"] = "Boolean"
    seen = set()
    yield "TypeScript 7.1.2 compiler options, adapted from tsc --all"
    for block in re.split(r"\n\n+", help_text):
        if block.startswith("### "):
            yield ""
            yield block[4:].strip() + ":"
            continue
        if not block.startswith("--"):
            continue
        names, *lines = block.splitlines()
        flag, *aliases = names.split(", ")
        # An offline page runs once. Watchers, plugins and profilers need a
        # different host. Build-only short aliases may overlap compile flags.
        if flag in seen or flag in {
            "--watch",
            "--runExternalCode",
            "--plugins",
            "--generateCpuProfile",
            "--pprofDir",
        }:
            continue
        key = flag.removeprefix("--")
        kind = kinds[key]
        names = [flag, *(alias for alias in aliases if alias not in seen)]
        seen.update(names)
        spelling = ", ".join(names)
        if kind != "Boolean":
            hint = "INT" if kind == "Number" else "FILE" if key == "project" else "VALUE"
            spelling += " " + hint
        description = lines[0].strip()
        for detail in lines:
            if detail.startswith("one of: "):
                values = re.split(r", |/", detail.removeprefix("one of: "))
                description += " [possible values: " + ", ".join(values) + "]"
        yield "  " + spelling + "  " + description


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("help", type=Path, help="unmodified UTF-8 output of tsc --all")
    parser.add_argument(
        "declarations", type=Path, help="tsc/internal/tsoptions/declarations_generated.go"
    )
    args = parser.parse_args()
    content = "\n".join(sheet(verified(args.help, HELP), verified(args.declarations, DECLARATIONS)))
    data = (content + "\n").encode()
    frame = zstandard.ZstdCompressor(level=18, write_checksum=True).compress(data)
    (ROOT / "tools/commands/tsc.help").write_bytes(data)
    (ROOT / "src/py2page/vendor/tsc-7.1.2.help.zst").write_bytes(frame)
    print("Help SHA-256", hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    main()
