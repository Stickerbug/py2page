"""Build the shareable gallery from a checkout. Only invokes py2page on public samples."""

import argparse
import hashlib
import json
import shlex
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
# Each record names an ordinary CLI build and text the downloaded file must contain.
PAGES = {
    "convert": ("demo --convert --zip", "days"),
    "convert-zh": ("demo --convert --language zh --zip", "days"),
    "mermaid": ("build --tool mmdc --expect-file diagram.svg --zip", "Review"),
    "mermaid-zh": ("build --tool mmdc --language zh --expect-file diagram.svg --zip", "审核"),
    "tailwind-zh": (
        "build --tool tailwindcss --language zh --expect-file styles.css --zip",
        "text-decoration-line: underline",
    ),
    "xml-zh": (
        "build -c examples/javascript/xml/page.toml --expect-file inventory.json --zip",
        "青柠",
    ),
    "markdown": (
        "build -c examples/javascript/markdown.zh.toml --expect-file notes.html --zip",
        "<h1>A morning by the sea</h1>",
    ),
    "transpile": (
        "build -c examples/javascript/transpile/page.toml --language zh --action 编译代码 --expect-file compiled.js",
        "console.log",
    ),
    "typescript-zh": (
        "build --tool tsc -e 'tsc --target es2022 order.ts' -e 'tsc --target es2022 --declaration --sourceMap order.ts' -s examples/javascript/order.ts --language zh --more-options --expect-file order.js",
        "console.log(subtotal(basket))",
    ),
    "amounts": (
        "build examples/javascript/amounts.ts -e 'node amounts.ts shipments.json -o totals.json' -s examples/javascript/shipments.json --expect-file totals.json",
        '"crates": 12',
    ),
    "folder-report": ("build -c examples/folder-report/page.toml --zip", "coast/market.csv"),
    "query-yaml": ("build -c examples/helpers/yq.zh.toml --adapt", "Chestnut"),
    "restock": (
        "build examples/restock.py -s examples/commands/store.yaml --language zh --title 补货清单 --description 按库存阈值筛选需要补货的商品，导出CSV清单。 --action 生成清单 --expect-file restock.csv --zip",
        "Canvas bag",
    ),
    "subtitles": ("build -c examples/subtitles.zh.toml", "00:00:02.000"),
    "spreadsheet": ("build -c examples/spreadsheet.toml --expect-file inventory.csv", "NB-036"),
    "sql": ("build -c examples/sql.toml --expect-file formatted.sql", "SELECT"),
    "qr": ("build -c examples/qr.toml --expect-file qr.svg", "<path"),
    "black": (
        "build -c examples/black.toml --expect-file snippet.py",
        "def scale(items, factor=2):",
    ),
    "table": ("demo --tasks", "West"),
    "table-zh": ("demo --tasks --language zh", "West"),
    "books-zh": (
        "build -c examples/documents/books.toml --expect-file books.html --zip",
        "山径观察",
    ),
    "ocr-zh": (
        "build -c examples/documents/ocr/page.toml --expect-file text.txt --zip",
        "请带上一本喜欢的书",
    ),
    "clean-zh": (
        "build -c examples/documents/clean.toml --expect-file demo.ipynb --zip",
        "print(sum(pages))",
    ),
    "print-zh": (
        "build -c examples/documents/page.toml --expect-file notes.pdf --zip",
        "%PDF-",
    ),
    "palette": ("demo --zip", "<svg"),
    "palette-zh": ("demo --language zh", "<svg"),
}
NON_PYTHON = {
    "convert",
    "convert-zh",
    "markdown",
    "transpile",
    "typescript-zh",
    "amounts",
    "mermaid",
    "mermaid-zh",
    "tailwind-zh",
    "xml-zh",
    "books-zh",
    "clean-zh",
    "ocr-zh",
}


def build(name, folder):
    recipe, expected = PAGES[name]
    args = shlex.split(recipe)
    if name not in NON_PYTHON:
        args.append("--fast-start")
    if "--adapt" not in args:
        args.append("--verify")
    args.extend(["--compact", "--task", "all", "--expect", expected])
    target = folder / (name + ".html")
    result = subprocess.run(
        [sys.executable, "-m", "py2page", *args, "--json", "-o", target],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        check=False,
    )
    details = json.loads(result.stdout)
    if result.returncode:
        raise ValueError(f"{name}: {details['error']}")
    evidence = details["verification"]
    data = target.read_bytes()
    if not evidence["offline"] or evidence["requests"] or evidence["status"] != "verified":
        raise ValueError(f"{name} lacks a verified offline download")
    if archive := details.get("archive"):
        with ZipFile(archive) as z:
            if z.namelist() != [target.name] or z.read(target.name) != data:
                raise ValueError(f"Archive mismatch for {name}")
    return {
        "file": target.name,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "command": shlex.join(["py2page", *args, "-o", target.name]),
        "verification": evidence,
        **({"adaptation": details["adaptation"]} if "adaptation" in details else {}),
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("pages", nargs="*", help="One or more of " + ", ".join(PAGES))
    cli.add_argument("--out", type=Path, default=ROOT / "build" / "gallery")
    args = cli.parse_args()
    if unknown := set(args.pages) - PAGES.keys():
        cli.error("Unknown pages " + ", ".join(sorted(unknown)))
    folder = args.out.resolve()
    folder.mkdir(exist_ok=True, parents=True)
    summary = []
    for name in dict.fromkeys(args.pages or PAGES):
        evidence = build(name, folder)
        print(f"PASS {name} ({evidence['bytes']:,} bytes)", flush=True)
        summary.append(evidence)
    output = folder / ("selected.json" if args.pages else "gallery.json")
    output.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
