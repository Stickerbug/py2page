"""Prospective tasks. Set the command, fixture, exit codes and acceptance check before first execution."""

import ast
import json
import re
from io import BytesIO
from xml.etree import ElementTree as ET

from cases import Case, exact, json_is, matches
from fixtures import document

MODEL = {
    "type": "object",
    "required": ["label"],
    "properties": {"label": {"type": "string"}, "quantity": {"type": "integer"}},
}
SCHEMA = json.dumps(
    {
        "openapi": "3.0.3",
        "info": {"title": "Orchard", "version": "1.0.0"},
        "paths": {},
        "components": {"schemas": {"Basket": MODEL}},
    }
)
SPDX = json.dumps(
    {
        "SPDXID": "SPDXRef-DOCUMENT",
        "spdxVersion": "SPDX-2.3",
        "creationInfo": {"created": "2025-06-05T10:18:00Z", "creators": ["Tool: Orchard"]},
        "name": "Orchard document",
        "dataLicense": "CC0-1.0",
        "documentNamespace": "https://example.invalid/docs/1351a375-8d1c-4e72-85e2-8814c0761fc4",
        "packages": [
            {
                "SPDXID": "SPDXRef-Plant",
                "name": "Garden",
                "versionInfo": "1.2.3",
                "downloadLocation": "NOASSERTION",
                "filesAnalyzed": False,
                "licenseConcluded": "MIT",
                "licenseDeclared": "MIT",
                "copyrightText": "NOASSERTION",
            }
        ],
        "documentDescribes": ["SPDXRef-Plant"],
    }
)
BOOK = """version: 1
project:
  title: Spring
  toc:
    - file: index.md
site:
  template: book-theme
"""
XSD = """<?xml version="1.0"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:complexType name="Basket">
    <xs:sequence>
      <xs:element name="fruit" type="xs:string"/>
      <xs:element name="weight" type="xs:int"/>
    </xs:sequence>
  </xs:complexType>
</xs:schema>"""
NEWS = """[tool.towncrier]
name = "Orchard"
directory = "changes"
filename = "NEWS.rst"
"""
SUITE = """<testsuite name="Basket" failures="1" errors="0" skipped="0" tests="3" time="0.01">
<testcase name="sum"/><testcase name="weight"/><testcase name="count"><failure message="count failed"/></testcase></testsuite>"""
ISSUE = json.dumps(
    [
        {
            "type": "warning",
            "module": "garden",
            "obj": "pick",
            "line": 2,
            "column": 4,
            "path": "garden.py",
            "endLine": 2,
            "endColumn": 9,
            "symbol": "unused-variable",
            "message": "Unused variable 'peach'",
            "message-id": "W0612",
        }
    ]
)
PYTHON = 'def harvest():\n    """\n    Pick apples.\n    """\n    return 7\n'


def annotated():
    from reportlab.pdfgen.canvas import Canvas

    data = BytesIO()
    canvas = Canvas(data, pagesize=(360, 220), invariant=True)
    canvas.drawString(20, 184, "Pick list")
    canvas.textAnnotation("Collect pink apples", Rect=(40, 142, 61, 167))
    canvas.showPage()
    canvas.save()
    return data.getvalue()


def pages(_, data, log):
    from pypdf import PdfReader

    pdf = PdfReader(BytesIO(data))
    return (
        len(pdf.pages) == 2
        and "Winter 2026" in pdf.pages[0].extract_text()
        and "Count" in pdf.pages[1].extract_text()
    )


def thumbnail(_, data, log):
    from PIL import Image

    with Image.open(BytesIO(data)) as img:
        img.load()
        return (
            img.format == "PNG" and img.size == (24, 8) and img.convert("L").getextrema()[0] < 255
        )


def generated_class(s, *_):
    return any(
        isinstance(c, ast.ClassDef)
        and c.name == "Basket"
        and {"fruit", "weight"}
        <= {
            n.target.id
            for n in c.body
            if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)
        }
        for c in ast.parse(s).body
    )


def tests_badge(s, data, _):
    root = ET.fromstring(data)
    return root.tag.endswith("svg") and "tests" in s.lower() and "2/3" in s


def resource(s, *_):
    return any(
        r["path"] == "orchard.csv" and [f["name"] for f in r["schema"]["fields"]] == ["item", "qty"]
        for r in json.loads(s)["resources"]
    )


def outlook():
    return {
        "pip-licenses": Case(
            {},
            lambda s, *_: any(
                r["Name"].lower() == "pip-licenses" and r["Version"] == "6.0.2" and r["License"]
                for r in json.loads(s)
            ),
        ),
        "jupyter-book": Case(
            {"myst.yml": BOOK, "index.md": "# Plum harvest\n\nPick baskets in May.\n"},
            ("Plum harvest", "Pick baskets in May."),
            "_build/html/index.html",
        ),
        "myst-parser": Case(
            {"chapter.md": "# Tree care\n\n## Water balance\n\nBody text\n"},
            lambda s, *_: (
                'id="tree-care"' in s and 'id="water-balance"' in s and "Body text" not in s
            ),
            "anchors.html",
        ),
        "xsdata": Case({"orchard.xsd": XSD}, generated_class, "orchard.py"),
        "htmlmin2": Case(
            {"card.html": "<main>    <!-- drop note -->  <strong>Sweet plum</strong> </main>"},
            lambda s, *_: "<strong>Sweet plum</strong>" in s and "<!--" not in s and len(s) < 50,
            "small.html",
        ),
        "mkinit": Case(
            {"garden/__init__.py": "", "garden/fruit.py": "def pick_plum():\n    return 4\n"},
            ("fruit", "pick_plum", "__all__"),
            "garden/__init__.py",
        ),
        "towncrier": Case(
            {"pyproject.toml": NEWS, "changes/23.feature.rst": "Add a new fruit basket.\n"},
            ("1.3.0", "2026-03-04", "Add a new fruit basket", "23"),
        ),
        "imgp": Case({"icon.png": document("png")}, thumbnail, "icon.png"),
        "pypdf-cli": Case(
            {"first.pdf": document("pdf"), "second.pdf": document("table")}, pages, "joined.pdf"
        ),
        "textract": Case(
            {"receipt.docx": document("docx")}, ("Aurora", "Winter 2026"), "plain.txt"
        ),
        "ruamel.yaml.cmd": Case(
            {"trips.json": '{"name":"East","stops":17}'},
            matches(r"(?m)^name:\s*East\s*$.*^stops:\s*17\s*$"),
        ),
        "restructuredtext-lint": Case(
            {"broken.rst": "Intro\n=====\n\n.. not-a-directive:: pears\n"},
            lambda s, *_: any(
                d["line"] == 4 and "not-a-directive" in d["message"] and d["level"] >= 3
                for d in json.loads(s)
            ),
            codes=(2,),
        ),
        "pylint-json2html": Case(
            {"issues.json": ISSUE}, ("<html", "garden", "peach"), "report.html"
        ),
        "genbadge": Case({"suite.xml": SUITE}, tests_badge, "status.svg"),
        "pdfannots": Case({"notes.pdf": annotated()}, ("Collect pink apples",)),
        "pykwalify": Case(
            {
                "fruit.yaml": "quantity: 26\n",
                "schema.yaml": "type: map\nmapping:\n  quantity:\n    type: int\n    required: true\n",
            },
            ("validation.valid",),
        ),
        "art": Case(
            {},
            lambda s, *_: (
                len([line for line in s.splitlines() if line.strip()]) >= 4
                and all(c in s for c in "_|/")
                and max(map(len, s.splitlines())) > 12
            ),
        ),
        "datapackage": Case({"orchard.csv": "item,qty\nApple,3\nPlum,9\n"}, resource),
        "pysass": Case(
            {"trees.scss": "$gap: 4px;\n.tree { margin: $gap * 3; .leaf { width: 7px; } }\n"},
            matches(r"\.tree\{margin:12px;?\}\.tree \.leaf\{width:7px;?\}"),
            "trees.css",
        ),
        "deadcode": Case(
            {"basket.py": "def never_harvest():\n    return 31\n"},
            matches("(?i)(?:unused.*never_harvest|never_harvest.*unused)"),
            codes=(0, 1),
        ),
        "openapi2jsonschema": Case(
            {"catalog.json": SCHEMA},
            lambda s, *_: (
                json.loads(s)["additionalProperties"] is False
                and json.loads(s)["properties"] == MODEL["properties"]
            ),
            "schemas/basket.json",
        ),
        "pipfile-requirements": Case(
            {"Pipfile": '[packages]\nrequests="==2.31.0"\nclick="==8.1.7"\n'},
            ("requests==2.31.0", "click==8.1.7"),
        ),
        "format-json": Case(
            {"events.json": '{"z":7,"a":"pear"}'},
            lambda s, *_: (
                json.loads(s) == {"z": 7, "a": "pear"}
                and "\n" in s.strip()
                and s.index('"a"') < s.index('"z"')
            ),
            "events.json",
            codes=(1,),
        ),
        "pydocstringformatter": Case(
            {"orchard.py": PYTHON},
            lambda s, *_: (
                s != PYTHON
                and ast.get_docstring(ast.parse(s).body[0]) == "Pick apples."
                and "return 7" in s
            ),
            "orchard.py",
        ),
        "spdx-tools": Case(
            {"package.spdx.json": SPDX},
            ("SPDXVersion: SPDX-2.3", "PackageName: Garden", "PackageLicenseDeclared: MIT"),
            "package.spdx",
        ),
    }


TS = "export const weight = (x: number): number => x * 7;\n"
MOD = "export function collectPlums(qty: number): number { return qty*3 }\n"
DUPLICATE = """function basket(day, quantity) {
  const price = day > 5 ? 2 : 3;
  const weight = quantity * 50;
  const leftover = quantity * 25;
  return { price, weight, leftover };
}
console.log(basket(3, 10));
"""
AGENDA = "June: collect peaches and pears. August: cut apples.\n" * 75
TABLE = [{"fruit": "Pear", "qty": 42}, {"fruit": "Orange", "qty": 37}]
COVERAGE = {
    "fruit.js": {
        "path": "fruit.js",
        "statementMap": {
            "0": {"start": {"line": 1, "column": 0}, "end": {"line": 1, "column": 12}},
            "1": {"start": {"line": 2, "column": 0}, "end": {"line": 2, "column": 17}},
        },
        "fnMap": {},
        "branchMap": {},
        "s": {"0": 1, "1": 0},
        "f": {},
        "b": {},
    }
}
JSDOC = """/**
 * Calculate the mass of a basket.
 * @param {number} kilos - Basket weight.
 * @returns {number} Weight in grams.
 */
function grams(kilos) {return kilos * 1000}
module.exports = grams
"""
AVA = """const test=require('ava')
test('fruit total', t=>{t.is([6,7,5].reduce((x,y)=>x+y),18)})
"""


def decompress(_, data, log):
    import brotli

    # Bound expansion even for malformed guest output. Fixture size is known.
    raw = AGENDA.encode()
    reader = brotli.Decompressor()
    out = bytearray()
    for i in range(0, len(data), 32):
        out.extend(reader.process(data[i : i + 32], output_buffer_limit=len(raw) + 1))
        if len(out) > len(raw):
            return False
    return reader.is_finished() and out == raw


def diagram(_, data, log):
    root = ET.fromstring(data)
    paths = [node.get("d", "") for node in root.iter() if node.tag.endswith("path")]
    return (
        root.tag.endswith("svg")
        and root.get("width", "").startswith("165")
        and (
            sum(p.count("M") for p in paths) > 50
            or sum(node.tag.endswith("rect") for node in root.iter()) > 50
        )
    )


def printable(_, data, log):
    from pypdf import PdfReader

    pdf = PdfReader(BytesIO(data))
    return len(pdf.pages) == 1 and "Sweet" in pdf.pages[0].extract_text()


def modules(s, *_):
    return (
        "pears" in json.loads(s)["dependencies"] and "peaches" not in json.loads(s)["dependencies"]
    )


def npm_outlook():
    return {
        "esbuild-runner": Case(
            {
                "harvest.ts": 'const fruits: string[] = ["pear","kiwi"];\nconsole.log(fruits.join(" & "));\n'
            },
            exact("pear & kiwi"),
        ),
        "jake": Case(
            {
                "Jakefile.js": 'task("harvest", () => require("node:fs").writeFileSync("sum.txt",String(13*7)))\n'
            },
            exact("91"),
            "sum.txt",
        ),
        "tslint": Case(
            {
                "checks.json": '{"rules":{"no-console":[true,"log"]}}',
                "source.ts": 'console.log("Apple")\n',
            },
            ("source.ts", "console"),
            codes=(2,),
        ),
        "pkgroll": Case(
            {
                "package.json": '{"name":"groves","version":"1.0.0","type":"module","exports":"./dist/index.js"}',
                "src/index.ts": MOD,
            },
            lambda s, *_: (
                "collectPlums" in s and ": number" not in s and bool(re.search(r"\*\s*3", s))
            ),
            "dist/index.js",
        ),
        "minify": Case(
            {"theme.css": ".grove {   padding:  13px;   margin:  21px;   }\n"},
            matches(r"\.grove\{padding:13px;margin:21px;?\}"),
        ),
        "brotli-cli": Case({"report.txt": AGENDA}, decompress, "report.txt.br"),
        "autoprefixer": Case(
            {"package.json": '{"browserslist":["ie 10"]}'},
            matches(r"(?i)(?:IE|Internet Explorer)\s*:?\s*10.*(?:flex|grid).*ms"),
        ),
        "depcheck": Case(
            {
                "package.json": '{"name":"tree","version":"1.0.0","dependencies":{"peaches":"1","pears":"1"}}',
                "index.js": "require('peaches')\n",
            },
            modules,
            "output.json",
            codes=(0, 1),
        ),
        "dependency-cruiser": Case(
            {"src/app.js": "const p=require('./pears')\n", "src/pears.js": "module.exports=7\n"},
            matches(r'(?m)app\.js".*?->.*?pears\.js'),
            "graph.dot",
        ),
        "jscpd": Case(
            {"src/east.js": DUPLICATE, "src/west.js": DUPLICATE},
            lambda s, *_: (
                len(json.loads(s)["duplicates"]) >= 1 and "east.js" in s and "west.js" in s
            ),
            "results/jscpd-report.json",
        ),
        "sloc": Case(
            {"fruit.js": "// compute weight\nconst weight = 5;\nconsole.log(weight);\n"},
            lambda s, *_: (
                bool(json.loads(s))
                and bool(re.search(r'"source"\s*:\s*2\b', s))
                and bool(re.search(r'"comment"\s*:\s*1\b', s))
            ),
            "output.json",
        ),
        "ts-prune": Case(
            {
                "tsconfig.json": '{"include":["src/*.ts"]}',
                "src/basket.ts": TS + "export const used=15;\n",
                "src/index.ts": 'import {used} from "./basket";\nconsole.log(used);\n',
            },
            lambda s, *_: "basket.ts" in s and "weight" in s and " - used" not in s,
        ),
        "markdown-table-cli": Case(
            {},
            matches(r"\|\s*fruit\s*\|\s*qty\s*\|.*\|\s*Pear\s*\|\s*42.*\|\s*Orange\s*\|\s*37"),
            stdin=json.dumps(TABLE),
        ),
        "jsonlint-mod": Case(
            {"tree.json": '{"weight":[3,5],"fruit":"pear"}'},
            lambda s, *_: (
                json.loads(s) == {"weight": [3, 5], "fruit": "pear"} and "\n" in s.strip()
            ),
        ),
        "json-merge-cli": Case(
            {"base.json": '{"tree":"plum","count":8}'},
            json_is({"tree": "peach", "count": 8}),
            "joined.json",
        ),
        "openapi-typescript-codegen": Case(
            {"catalog.json": SCHEMA},
            ("Basket", "label: string", "quantity?: number"),
            "generated/models/Basket.ts",
        ),
        "yaml-cli": Case({"order.yaml": "shop:\n  price: 239\n"}, exact("239")),
        "html-pdf": Case(
            {"guide.html": "<html><body><h1>Sweet Pears</h1></body></html>"}, printable, "guide.pdf"
        ),
        "qrcode-svg": Case({}, diagram, "code.svg"),
        "es-check": Case(
            {"modern.js": "const f = amount => amount + 5;\n"},
            matches(r"(?i)(?:modern\.js.*(?:unexpected|error)|error.*modern\.js)"),
            codes=(1,),
        ),
        "nyc": Case(
            {
                "data/sample.json": json.dumps(COVERAGE),
                "fruit.js": "let count=2;\nconsole.log(count);\n",
            },
            matches(r"fruit.js\s*\|\s*50(?:\.0+)?\s*\|"),
        ),
        "ava": Case(
            {"fruit.test.cjs": AVA},
            lambda s, *_: (
                bool(re.search(r"(?m)^ok\s+\d+\s+.*fruit total", s)) and "not ok" not in s
            ),
        ),
        "sql-lint": Case(
            {"prune.sql": "DELETE FROM stale_items;\n"},
            ("prune.sql", "missing-where", "WHERE"),
            codes=(0, 1),
        ),
        "resume-cli": Case(
            {"resume.json": '{"basics":{"name":"Sky Chen","email":"bad-address"}}'},
            ("basics.email", "bad-address", "email"),
            codes=(1,),
        ),
        "jsdoc-to-markdown": Case(
            {"multiply.js": JSDOC},
            ("grams", "Calculate the mass of a basket.", "kilos", "Weight in grams."),
        ),
    }
