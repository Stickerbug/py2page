"""Prospective tasks fixed before running the frozen generator.

These are deliberately mixed: local files, compiler wrappers, full project
directories, missing executables and diagnostic exits. No follow-up settings.
"""

import ast
import json
import re
import sqlite3
import tomllib
from contextlib import closing
from io import BytesIO
from xml.etree import ElementTree

from cases import Case, exact, json_is
from challenge import archive
from heldout import notebook, stripped


def local_wheel():
    # A complete, local dependency, so pip-compile never needs a registry.
    base = "flower-1.2.dist-info/"
    files = {
        "flower/__init__.py": '__version__ = "1.2"\n',
        base + "METADATA": "Metadata-Version: 2.1\nName: flower\nVersion: 1.2\n",
        base
        + "WHEEL": "Wheel-Version: 1.0\nGenerator: example (1.0)\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    files[base + "RECORD"] = "".join(f"{key},,\n" for key in [*files, base + "RECORD"])
    return archive(files)


def sign():
    from PIL import Image, ImageDraw

    img = Image.new("L", (136, 34), 255)
    ImageDraw.Draw(img).text((13, 10), "ORCHARD 42", fill=0)
    out = BytesIO()
    img.resize((816, 204), Image.Resampling.LANCZOS).save(out, "PNG")
    return out.getvalue()


def coverage():
    # Synthetic Coverage.py schema 7. The low bits 0b110 mark lines 1 and 2 hit.
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE coverage_schema(version INTEGER);
            CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE file(id INTEGER PRIMARY KEY, path TEXT UNIQUE);
            CREATE TABLE context(id INTEGER PRIMARY KEY, context TEXT UNIQUE);
            CREATE TABLE line_bits(file_id INTEGER, context_id INTEGER, numbits BLOB);
            CREATE TABLE arc(file_id INTEGER, context_id INTEGER, fromno INTEGER, tono INTEGER);
            CREATE TABLE tracer(file_id INTEGER PRIMARY KEY, tracer TEXT);
            INSERT INTO coverage_schema VALUES (7);
            INSERT INTO meta VALUES ('has_arcs','0'), ('version','7.13.4');
            INSERT INTO file VALUES (1,'maths.py');
            INSERT INTO context VALUES (1,'');
            INSERT INTO line_bits VALUES (1,1,X'06');
        """)
        return db.serialize()


def badge(s, *_):
    svg = ElementTree.fromstring(s)
    text = "".join(svg.itertext())
    return svg.tag.endswith("svg") and "coverage" in text.lower() and "100%" in text


def documented(s, *_):
    func = ast.parse(s).body[0]
    doc = ast.get_docstring(func) or ""
    return (
        func.name == "cost"
        and "quantity" in doc
        and "price" in doc
        and isinstance(func.body[-1], ast.Return)
    )


def reserve():
    return {
        "uv": Case(
            {}, lambda s, *_: tomllib.loads(s)["project"]["name"] == "orchard", "pyproject.toml"
        ),
        "pip-tools": Case(
            {"requirements.in": "flower>=1\n", "wheels/flower-1.2-py3-none-any.whl": local_wheel()},
            lambda s, *_: "flower==1.2" in s.splitlines(),
            "requirements.txt",
        ),
        "bandit": Case(
            {"garden.py": "def count(apples):\n    assert apples > 0\n    return apples\n"},
            lambda s, *_: (
                [(r["test_id"], r["line_number"]) for r in json.loads(s)["results"]]
                == [("B101", 2)]
            ),
            "findings.json",
            codes=(1,),
        ),
        "pytesseract": Case({"sign.png": sign()}, exact("ORCHARD 42")),
        "pyment": Case(
            {"formula.py": "def cost(quantity, price):\n    return quantity * price\n"},
            documented,
            "formula.py",
        ),
        "zimports": Case(
            {"basket.py": "import sys\nfrom math import sqrt\n\nprint(sqrt(25))\n"},
            lambda s, *_: ast.unparse(ast.parse(s)) == "from math import sqrt\nprint(sqrt(25))",
        ),
        "autoflake8": Case(
            {"bill.py": "import os\n\nprint(5 * 7)\n"}, exact("print(5 * 7)"), "bill.py", codes=(1,)
        ),
        "nbdev": Case({"season.ipynb": notebook()}, stripped, "season.ipynb"),
        "bokeh": Case(
            {
                "chart.py": "from bokeh.io import curdoc\nfrom bokeh.plotting import figure\n"
                "p = figure(title='Fruit prices')\np.scatter([1, 2], [9, 16])\ncurdoc().add_root(p)\n"
            },
            lambda s, *_: bool(json.loads(s)) and "Fruit prices" in s and "Scatter" in s,
            "chart.json",
        ),
        "coverage-badge": Case(
            {
                "maths.py": "def double(n):\n    return n * 2\n",
                "counts.sqlite": coverage(),
                "pyproject.toml": '[tool.coverage.run]\ndata_file = "counts.sqlite"\nrelative_files = true\n',
            },
            badge,
            "coverage.svg",
        ),
    }


def v8_files():
    source = "console.log(12)\n"
    report = {
        "result": [
            {
                "scriptId": "88",
                "url": "file:///work/tally.js",
                "functions": [
                    {
                        "functionName": "",
                        "ranges": [{"startOffset": 0, "endOffset": len(source), "count": 1}],
                        "isBlockCoverage": True,
                    }
                ],
            }
        ],
    }
    return {"tally.js": source, "coverage/coverage-111-1700000000000-0.json": json.dumps(report)}


def npm_reserve():
    manifest = {"name": "orchard-kit", "version": "1.4.2"}
    return {
        "npm": Case({"package.json": json.dumps(manifest)}, json_is(manifest)),
        "c8": Case(
            v8_files(),
            lambda s, *_: any(
                "tally.js" in row and row.count("100") >= 3 for row in s.splitlines()
            ),
        ),
        "tsc-alias": Case(
            {
                "tsconfig.json": json.dumps(
                    dict(
                        compilerOptions=dict(
                            baseUrl=".",
                            outDir="dist",
                            rootDir="src",
                            paths={"@lib/*": ["src/lib/*"]},
                        )
                    )
                ),
                "src/lib/rate.ts": "export const rate = 12\n",
                "src/main.ts": 'import {rate} from "@lib/rate"\nconsole.log(rate)\n',
                "dist/lib/rate.js": "exports.rate = 12;\n",
                "dist/main.js": 'const {rate} = require("@lib/rate");\nconsole.log(rate);\n',
            },
            lambda s, *_: "@lib" not in s and "./lib/rate" in s and "console.log(rate)" in s,
            "dist/main.js",
        ),
        "ts-standard": Case(
            {
                "tsconfig.json": '{"compilerOptions":{"target":"ES2020","strict":true},"include":["*.ts"]}',
                "amount.ts": "const double=(n:number):number=>n*2;\nconsole.log(double(4));\n",
            },
            lambda s, *_: (
                "(n: number): number => n * 2" in s
                and "console.log(double(4))" in s
                and ";" not in s
            ),
            "amount.ts",
        ),
        "@typespec/compiler": Case(
            {"basket.tsp": "model Basket{apples:int32;label:string;}"},
            lambda s, *_: (
                "model Basket {" in s and "\n  apples: int32;" in s and "\n  label: string;" in s
            ),
            "basket.tsp",
        ),
        "@unocss/cli": Case(
            {"index.html": '<div class="flex font-bold">Pears</div>\n'},
            lambda s, *_: all(
                re.search(p, s)
                for p in (
                    r"\.flex\s*\{[^}]*display:\s*flex",
                    r"\.font-bold\s*\{[^}]*font-weight:\s*700",
                )
            ),
            "utility.css",
        ),
        "npm-package-json-lint": Case(
            {
                "package.json": json.dumps(manifest),
                "style.json": '{"rules":{"require-description":"error"}}',
            },
            ("require-description", "package.json"),
            codes=(2,),
        ),
        "cssnano-cli": Case(
            {"label.css": "/* Label */\n.label { color: #ff0000; padding: 0px 0px; }\n"},
            lambda s, *_: (
                ".label{" in s and "padding:0" in s and "color:red" in s and "/*" not in s
            ),
            "packed.css",
        ),
        "@vscode/vsce": Case(
            {
                "package.json": json.dumps(
                    dict(
                        **manifest,
                        publisher="orchard",
                        engines={"vscode": "^1.90.0"},
                        main="./extension.js",
                        displayName="Orchard",
                        description="Count apples",
                        activationEvents=["onStartupFinished"],
                    )
                ),
                "extension.js": "exports.activate = () => {};\n",
                "README.md": "# Orchard\n\nCount apples.\n",
            },
            ("package.json", "extension.js", "README.md"),
        ),
        "google-closure-compiler": Case(
            {"total.js": "const total = 7 * 6;\nconsole.log(total);\n"},
            lambda s, *_: (
                re.fullmatch(r"const total=42;console\.log\(total\);", s.strip()) is not None
            ),
            "small.js",
        ),
    }
