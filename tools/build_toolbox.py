"""Build a bilingual pair of offline toolboxes and compare every download to its standalone app."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PAGES = (
    "javascript/convert/page",
    "subtitles",
    "spreadsheet",
    "tasks/table",
    "sql",
    "javascript/markdown",
    "palette",
)
BUILTINS = ("jq", "sqlite3", "rg")


def build(output, args):
    command = [*args, "--compact", "--zip", "--verify", "--task", "all"]
    result = subprocess.run(
        [sys.executable, "-m", "py2page", *command, "--json", "-o", output],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise ValueError(result.stdout[-500:] or result.stderr[-500:])
    spec = json.loads(result.stdout)
    test = spec["verification"]
    if not test["offline"] or test["requests"]:
        raise ValueError("Unexpected network activity")
    with ZipFile(spec["archive"]) as z:
        if z.namelist() != [output.name] or z.read(output.name) != output.read_bytes():
            raise ValueError("Compressed HTML differs from the tested page")
    print(f"{output.name}: {spec['bytes']:,} bytes", flush=True)
    return dict(
        file=output.name,
        command=["py2page", *command, "-o", output.name],
        bytes=spec["bytes"],
        archiveBytes=spec["archive_bytes"],
        sha256=hashlib.sha256(output.read_bytes()).hexdigest(),
        verification=test,
    )


def signature(tasks):
    return [(task["exit_code"], {f["path"]: f["sha256"] for f in task["files"]}) for task in tasks]


def measure(folder, language, *, text_only=False, web=False):
    suffix = ".zh" if language == "zh" else ""
    pages = [item for item in PAGES if item.startswith("javascript/")] if text_only else PAGES
    builtins = ("jq",) if text_only else BUILTINS
    configs = ["examples/" + key + ("" if key == PAGES[0] else suffix) + ".toml" for key in pages]
    name = ("text-tools-" if text_only else "toolbox-") + language
    if web:
        name = "web-tools-" + language
        configs = []
        builtins = ("mmdc", "tailwindcss", "biome")
    builtin_flags = [item for tool in builtins for item in ("--tool", tool)]
    shared = ["--language", language]
    standalone = []
    (folder / name).mkdir(parents=True, exist_ok=True)
    for item in configs:
        path = Path(item)
        key = path.parent.name if path.stem == "page" else path.stem
        flags = [] if "javascript/" in item else ["--fast-start"]
        standalone.append(
            build(folder / name / (key + ".html"), ["build", "-c", item, *flags, *shared])
        )
    for tool in builtins:
        standalone.append(
            build(folder / name / (tool + ".html"), ["build", "--tool", tool, *shared])
        )
    startup = [] if text_only or web else ["--fast-start"]
    page = build(
        folder / (name + ".html"),
        ["bundle", *configs, *builtin_flags, *shared, *startup],
    )
    total = 0
    for entry, item in zip(page["verification"]["tools"], standalone, strict=True):
        if signature(entry["tasks"]) != signature(item["verification"]["tasks"]):
            raise ValueError("Output differs from the standalone page: " + entry["tool"])
        item.pop("verification")
        total += len(entry["tasks"])
    before = sum(item["bytes"] for item in standalone)
    page.update(standalone=standalone, separateBytes=before, matchedTasks=total)
    (folder / (name + ".json")).write_text(
        json.dumps(page, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
    )
    print(f"{total} matching tasks · separate {before:,} · combined {page['bytes']:,}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--language", choices=("en", "zh"), action="append")
    parser.add_argument("--out", type=Path, default=ROOT / "build/toolboxes")
    preset = parser.add_mutually_exclusive_group()
    preset.add_argument("--web", action="store_true", help="Build Mermaid, Tailwind CSS and Biome")
    preset.add_argument(
        "--text-only", action="store_true", help="Build YAML/JSON, Markdown and jq without Python"
    )
    args = parser.parse_args()
    for lang in args.language or ("en", "zh"):
        measure(args.out.resolve(), lang, text_only=args.text_only, web=args.web)
