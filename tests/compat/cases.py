"""Test-only content checks. No project names or callbacks enter the generator."""

import csv
import json
import re
import sqlite3
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO, StringIO
from xml.etree import ElementTree as ET

from fixtures import document


@dataclass
class Case:
    inputs: dict[str, str | bytes]
    expect: tuple[str, ...] | Callable
    output: str = ""
    codes: tuple[int, ...] = (0,)
    stdin: str = ""

    def check(self, data: bytes, logs: str) -> bool:
        text = data.decode("utf-8", "replace")
        if isinstance(self.expect, tuple):
            return bool(self.expect) and all(part in text for part in self.expect)
        return self.expect(text, data, logs)


def exact(value):
    return lambda s, *_: s.strip() == value


def json_is(value):
    return lambda s, *_: json.loads(s) == value


def matches(pattern):
    return lambda s, *_: bool(re.search(pattern, s, flags=re.DOTALL))


def signature(value):
    return lambda _, data, logs: data.startswith(value)


def archive_contains(path):
    def test(_, data, logs):
        with zipfile.ZipFile(BytesIO(data)) as z:
            return any(n.endswith(path) and z.getinfo(n).file_size > 0 for n in z.namelist())

    return test


def sql_rows(_, data, logs):
    db = sqlite3.connect(":memory:")
    try:
        db.execute("PRAGMA trusted_schema = OFF")
        db.deserialize(data)
        db.set_progress_handler(lambda: 1, 100_000)
        return db.execute("SELECT name FROM demo ORDER BY n LIMIT 3").fetchall() == [
            ("Winter",),
            ("Spring",),
        ]
    finally:
        db.close()


def svg_code(_, data, logs):
    root = ET.fromstring(data)
    return root.tag.endswith("svg") and any(
        node.tag.endswith("path") and len(node.get("d", "")) > 100 for node in root.iter()
    )


def png_code(_, data, logs):
    from PIL import Image

    with Image.open(BytesIO(data)) as im:
        return (
            im.format == "PNG"
            and 100 < im.width == im.height < 4096
            and im.convert("L").getextrema() == (0, 255)
        )


def red_png(_, data, logs):
    from PIL import Image

    with Image.open(BytesIO(data)) as im:
        return (
            im.format == "PNG"
            and im.size == (60, 40)
            and im.convert("RGB").getpixel((30, 20)) == (255, 0, 0)
        )


def pdf_text(_, data, logs):
    from pypdf import PdfReader

    doc = PdfReader(BytesIO(data))
    return len(doc.pages) == 1 and all(t in doc.pages[0].extract_text() for t in ("Winter", "2026"))


def study():
    """98 local tasks from the 100-project study. The other two need HTTP services."""
    md = {"demo.md": "# Aurora\n\nThe **Winter** park.\n"}
    article = (
        "<html><head><title>Winter</title></head><body><article><h1>Aurora</h1>"
        "<p>The Winter park is a public garden in the city. It was designed in 1987 "
        "and remains open every day in December. Visitors can take a walk along the "
        "river, explore the trails and have lunch on the grass.</p></article></body></html>"
    )
    html = "<h1>Winter</h1><p><strong>试验</strong> 2026</p>"
    svg = {
        "demo.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="60" height="40"><!--extra--><rect width="60" height="40" fill="red"/></svg>'
    }
    table = {"demo.csv": "name,n\nWinter,4\nSpring,9\n"}
    pdf = {"demo.pdf": document("pdf")}
    word = {"demo.docx": document("docx")}
    src = {"demo.py": "x=  1+2\n"}
    unused = {"demo.py": "import sys\n\nprint(42)\n"}
    func = {"demo.py": "def winter():\n    return 42\n"}
    bom = {"demo.txt": "你好，世界。Winter!\n".encode("utf-8-sig")}
    nb = dict(
        cells=[
            dict(
                cell_type="markdown",
                id="winter",
                metadata={},
                source=md["demo.md"].splitlines(True),
            )
        ],
        nbformat=4,
        nbformat_minor=5,
        metadata={},
    )

    def encoding(s, *_):
        return "utf8" in re.sub("[-_]", "", s.lower())

    def spreadsheet(s, *_):
        return list(csv.reader(StringIO(s))) == [
            ["name", "count"],
            ["试验,一", "12"],
            ["beta", "8"],
        ]

    return {
        "black": Case(src, exact("x = 1 + 2"), "demo.py"),
        "isort": Case(
            {"demo.py": "import sys\nimport os\n"}, exact("import os\nimport sys"), "demo.py"
        ),
        "pygments": Case(src, ("<span", "highlight", ">x<"), "demo.html"),
        "csvkit": Case({"demo.csv": "name,n\nWinter,1\n春天,2\n"}, exact("name\nWinter\n春天")),
        "sqlparse": Case(
            {"demo.sql": "select id,name from t where id=7;"},
            ("SELECT", "FROM", "WHERE", "id", "7", "\n"),
            "out.sql",
        ),
        "flake8": Case({"demo.py": "import sys\n"}, ("F401", "sys"), codes=(1,)),
        "mkdocs": Case(
            {
                "mkdocs.yml": "site_name: Winter Docs\n",
                "docs/index.md": "# A test\n\nWinter 2026\n",
            },
            ("Winter 2026", "Winter Docs"),
            "site/index.html",
        ),
        "qrcode": Case({}, png_code, "demo.png"),
        "pysubs2": Case(
            {"demo.srt": "1\n00:00:01,000 --> 00:00:02,500\n你好 Winter\n\n"},
            ("WEBVTT", "00:00:02.000 --> 00:00:03.500", "你好 Winter"),
            "demo.vtt",
        ),
        "segno": Case({}, svg_code, "demo.svg"),
        "xlsx2csv": Case({"demo.xlsx": document("xlsx")}, spreadsheet, "demo.csv"),
        "pdf2docx": Case(pdf, archive_contains("word/document.xml"), "demo.docx"),
        "ruff": Case(src, exact("x = 1 + 2"), "demo.py"),
        "markdown": Case(
            {"demo.md": "# Winter\n\n**试验** 2026\n"},
            ("<h1>Winter</h1>", "<strong>试验</strong>"),
            "demo.html",
        ),
        "html2text": Case({"demo.html": html}, ("# Winter", "**试验**")),
        "autopep8": Case({"demo.py": "x=  1 + 2\n"}, exact("x = 1 + 2"), "demo.py"),
        "cairosvg": Case(svg, red_png, "demo.png"),
        "weasyprint": Case(
            {"demo.html": '<!DOCTYPE html><meta charset="utf-8">' + html}, pdf_text, "demo.pdf"
        ),
        "markdown-it-py": Case(md, ("<h1>Aurora</h1>", "<strong>Winter</strong>")),
        "markdown2": Case(md, ("<h1>Aurora</h1>", "<strong>Winter</strong>")),
        "mdformat": Case(
            {"demo.md": "#     Aurora\n\n\n\nWinter   \n"},
            lambda s, *_: s == "# Aurora\n\nWinter\n",
            "demo.md",
        ),
        "pymarkdownlnt": Case({"demo.md": "#Winter\n"}, ("MD018",), codes=(1, 0)),
        "markitdown": Case({"demo.html": article}, ("Aurora", "1987")),
        "trafilatura": Case({}, lambda s, *_: "1987" in s and "<html" not in s, stdin=article),
        "jinja2-cli": Case(
            {"demo.j2": "Hello {{ season }}!", "data.json": '{"season":"Winter"}'},
            ("Hello Winter!",),
        ),
        "mako": Case({"demo.mako": "Winter ${2025 + 1}"}, ("Winter 2026",)),
        "pelican": Case(
            {"content/demo.md": "Title: Winter\nDate: 2026-12-01\nSlug: winter\n\nAurora park"},
            ("Aurora park",),
            "site/winter.html",
        ),
        "sphinx": Case(
            {
                "docs/conf.py": "project='Winter'\n",
                "docs/index.rst": "Aurora\n======\n\nWinter park\n",
            },
            ("Aurora", "Winter park"),
            "build/index.html",
        ),
        "pdoc": Case(
            {
                "demo.py": '"""Aurora park."""\n\ndef winter():\n    """The Winter garden."""\n    pass\n'
            },
            ("Aurora park", "winter"),
            "docs/demo.html",
        ),
        "jupytext": Case(
            {"demo.py": '# %%\nprint("Winter")\n'},
            lambda s, *_: "Winter" in str(json.loads(s)["cells"]),
            "demo.ipynb",
        ),
        "nbconvert": Case({"demo.ipynb": json.dumps(nb)}, ("# Aurora", "**Winter**"), "demo.md"),
        "djlint": Case(
            {"demo.html": "<div><p>Winter</p></div>\n"},
            lambda s, *_: "Winter" in s and s.strip().count("\n") >= 2,
            "demo.html",
            (0, 1),
        ),
        "jsbeautifier": Case(
            {"demo.js": "function f(){return 42;}"},
            lambda s, *_: "return 42;" in s and s.strip().count("\n") == 2,
        ),
        "rstcheck": Case(
            {"demo.rst": "Winter season\n=====\n"},
            lambda s, *_: "underline too short" in s.lower(),
            codes=(1, 0),
        ),
        "grip": Case(md, ("Aurora", "Winter"), "out.html"),
        "django": Case({}, ("winter.settings", "execute_from_command_line"), "winter/manage.py"),
        "babel": Case(
            {"demo.py": "print(_('Winter park'))\n"}, ('msgid "Winter park"',), "demo.pot"
        ),
        "rich-cli": Case(
            md, lambda s, *_: "Aurora" in s and "Winter" in s and "**Winter**" not in s
        ),
        "yamllint": Case(
            {"demo.yaml": "---\nname: Winter\nname: Spring\n"}, ("key-duplicates",), codes=(1,)
        ),
        "yq": Case({"demo.yaml": "name: Winter\n"}, json_is("Winter")),
        "toml-sort": Case({"demo.toml": "[z]\nx=1\n[a]\nx=2\n"}, matches(r"\[a\].*\[z\]")),
        "check-jsonschema": Case(
            {"schema.json": '{"type":"integer"}', "demo.json": '"Winter"'}, ("integer",), codes=(1,)
        ),
        "json5": Case(
            {"demo.json5": "{name:'Winter',n:42,}"},
            lambda s, *_: "Winter" in s and "42" in s and "\n" in s.strip(),
        ),
        "jsondiff": Case({"a.json": '{"x":1}', "b.json": '{"x":4}'}, json_is({"x": 4})),
        "jsonpatch": Case(
            {"a.json": '{"x":1}', "patch.json": '[{"op":"replace","path":"/x","value":4}]'},
            json_is({"x": 4}),
        ),
        "jc": Case({}, lambda s, *_: json.loads(s)[1]["name"] == "Spring", stdin=table["demo.csv"]),
        "frictionless": Case(table, ("name", "integer")),
        "visidata": Case(table, ("Winter\t4", "Spring\t9"), "out.tsv"),
        "sqlite-utils": Case(table, sql_rows, "out.db"),
        "csvs-to-sqlite": Case(table, sql_rows, "out.db"),
        "datasette": Case({"demo.db": document("db")}, ("winter", "count")),
        "sqlfluff": Case({"demo.sql": "SELECT a from t;\n"}, ("CP01",), codes=(1,)),
        "datamodel-code-generator": Case(
            {"demo.json": '{"season":"Winter","number":42}'},
            ("class Model", "season: str", "number: int"),
            "model.py",
        ),
        "chardet": Case(bom, encoding),
        "charset-normalizer": Case(bom, encoding),
        "ftfy": Case({"demo.txt": "FranÃ§ais\n"}, exact("Français")),
        "python-slugify": Case({}, exact("winter-cafe-2026")),
        "csv2ofx": Case(
            {
                "demo.csv": "Account,Date,Amount,Reference,Description,Notes,Num,Row\n"
                "Checking,2026-12-01,10.00,Sale,Winter,Market,100,1\n"
            },
            ("<OFX>", "Winter", "10.00"),
        ),
        "pyflakes": Case(unused, ("sys", "unused"), codes=(1,)),
        "pycodestyle": Case({"demo.py": "x=1\n"}, ("E225",), codes=(1,)),
        "pylint": Case(unused, ("W0611",), codes=(4,)),
        "mypy": Case({"demo.py": "x: int = 'Winter'\n"}, ("Incompatible types",), codes=(1,)),
        "yapf": Case(src, exact("x = 1 + 2")),
        "pyupgrade": Case(
            {"demo.py": "from typing import List\nx: List[int] = []\n"},
            ("x: list[int]",),
            "demo.py",
            (0, 1),
        ),
        "autoflake": Case(unused, exact("print(42)"), "demo.py"),
        "vulture": Case(func, ("unused function", "winter"), codes=(1, 3)),
        "radon": Case(
            {"demo.py": "def winter(n):\n    if n:\n        return 42\n    return 1\n"},
            ("winter", "(2)"),
        ),
        "pydocstyle": Case(func, ("D100", "D103"), codes=(1,)),
        "docformatter": Case(
            {"demo.py": 'def winter():\n    """return value"""\n    return 1\n'},
            ("Return value.",),
            "demo.py",
            (0, 3),
        ),
        "pycln": Case(unused, exact("print(42)"), "demo.py"),
        "pytest": Case(
            {"test_demo.py": "def test_winter():\n    assert 6 * 7 == 42\n"}, ("1 passed",)
        ),
        "coverage": Case(
            {"demo.py": "print(42)\n"},
            lambda s, d, logs: d.startswith(b"SQLite format") and "42" in logs,
            ".coverage",
        ),
        "shiv": Case(
            {"app/winter.py": "def main():\n    print(42)\n"},
            archive_contains("winter.py"),
            "winter.pyz",
        ),
        "wheel": Case(
            {
                "pkg/winter.py": "answer=42\n",
                "pkg/winter-1.0.dist-info/WHEEL": "Wheel-Version: 1.0\nGenerator: study\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
                "pkg/winter-1.0.dist-info/METADATA": "Metadata-Version: 2.1\nName: winter\nVersion: 1.0\n",
            },
            archive_contains("winter.py"),
            "winter-1.0-py3-none-any.whl",
        ),
        "codespell": Case(
            {"demo.txt": "This is a seperate test.\n"}, ("seperate", "separate"), codes=(65, 1)
        ),
        "pre-commit": Case(
            {"demo.yaml": "repos: invalid\n"},
            matches(r"File demo\.yaml.*At key: repos.*Expected (?:array|list) but got 'str'"),
            codes=(1,),
        ),
        "deptry": Case(
            {
                "demo.py": "import requests\n",
                "pyproject.toml": '[project]\nname="winter"\nversion="1"\ndependencies=[]\n',
            },
            ("DEP001", "requests"),
            codes=(1,),
        ),
        "pydeps": Case({"demo.py": "import winter\n", "winter.py": "x=42\n"}, ("winter",)),
        "ocrmypdf": Case(pdf, lambda s, d, logs: d.startswith(b"%PDF") and len(d) > 550, "out.pdf"),
        "pdfplumber": Case(pdf, ("Winter 2026",)),
        "pdfminer.six": Case(pdf, ("Winter 2026",)),
        "pymupdf": Case(pdf, ("Winter 2026",), "demo.txt"),
        "pdfly": Case(pdf, ("Winter 2026",)),
        "pypdfium2": Case(pdf, ("Winter 2026",)),
        "camelot-py": Case(
            {"demo.pdf": document("table")}, ("Winter", "42"), "result-page-1-table-1.csv"
        ),
        "fonttools": Case({"demo.ttf": document("ttf")}, ("WinterLab", "<namerecord"), "demo.ttx"),
        "scour": Case(svg, lambda s, *_: "<svg" in s and "extra" not in s, "out.svg"),
        "svglib": Case(svg, lambda s, d, logs: d.startswith(b"%PDF") and b"%%EOF" in d, "demo.pdf"),
        "python-barcode": Case(
            {}, lambda s, *_: "<svg" in s and s.count("<rect") > 12, "barcode.svg"
        ),
        "exifread": Case({"demo.jpg": document("jpg")}, ("WinterLab",)),
        "py7zr": Case({"demo.txt": "Winter"}, signature(b"7z\xbc\xaf"), "out.7z"),
        "webvtt-py": Case(
            {"demo.vtt": "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nWinter\n"},
            ("00:00:03.000", "00:00:04.000", "Winter"),
            "result.vtt",
        ),
        "srt": Case(
            {}, ("00:00:02,000", "Winter"), stdin="1\n00:00:01,000 --> 00:00:02,500\nWinter\n\n"
        ),
        "mammoth": Case(word, ("<h1>Aurora</h1>", "Winter 2026"), "demo.html"),
        "docx2txt": Case(word, ("Aurora", "Winter 2026")),
        "asciinema": Case(
            {"demo.cast": '{"version":2,"width":80,"height":24}\n[0.01,"o","Winter 2026"]\n'},
            ("Winter 2026",),
        ),
        "pix2tex": Case({"demo.png": document("png")}, lambda s, *_: "x+2" in s.replace(" ", "")),
        "pptx2md": Case({"demo.pptx": document("pptx")}, ("Winter 2026",), "out.md"),
    }
