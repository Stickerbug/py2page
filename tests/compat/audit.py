"""Independent review. Freeze the commands and these download checks before the first run."""

import hashlib
import json
import zipfile
from io import BytesIO
from xml.etree import ElementTree as ET

from cases import Case, exact, json_is, matches
from fixtures import document


def word(text):
    from docx import Document

    doc = Document()
    doc.add_paragraph(text)
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


def paragraphs(*expected):
    def check(_, data, log):
        with zipfile.ZipFile(BytesIO(data)) as z:
            xml = ET.fromstring(z.read("word/document.xml"))
            text = "".join(xml.itertext())
            return all(s in text for s in expected) and "{{" not in text

    return check


def citation_pdf(_, data, log):
    from pypdf import PdfReader

    pdf = PdfReader(BytesIO(data))
    return len(pdf.pages) == 1 and "Maple leaves" in pdf.pages[0].extract_text()


def image(_, data, log):
    from PIL import Image

    with Image.open(BytesIO(data)) as bitmap:
        bitmap.load()
        return bitmap.format == "PNG" and bitmap.size == (24, 8)


def distribution(_, data, log):
    with zipfile.ZipFile(BytesIO(data)) as z:
        return b"maple" in z.read("orchard/__init__.py") and b"Version: 1.4.2" in z.read(
            "orchard-1.4.2.dist-info/METADATA"
        )


def installed(order):
    return list(order)[:2] == ["name", "version"] and order["scripts"]["test"] == "node test.js"


def polygon():
    return {
        "type": "Feature",
        "properties": {"name": "Garden"},
        "geometry": {"type": "Polygon", "coordinates": [[[1, 1], [1, 4], [6, 4], [6, 1], [1, 1]]]},
    }


def api():
    return {
        "api.json": json.dumps(
            {
                "openapi": "3.0.3",
                "info": {"title": "Orchard", "version": "1.0.0"},
                "paths": {
                    "/trees": {
                        "get": {
                            "operationId": "listTrees",
                            "responses": {"200": {"description": "Found"}},
                        }
                    }
                },
                "components": {
                    "schemas": {
                        "Tree": {"type": "object", "properties": {"height": {"type": "integer"}}}
                    }
                },
            }
        )
    }


def audit():
    meta = {"pyproject.toml": '[project]\nname = "orchard"\nversion = "1.4.2"\n'}
    wheel = {**meta, "orchard/__init__.py": 'tree = "maple"\n'}
    migrations = {
        "alembic.ini": "[alembic]\nscript_location = grove\n",
        "grove/versions/plant.py": '"""Plant trees."""\nrevision = "bb12"\ndown_revision = None\n',
    }
    robot = """*** Test Cases ***
Price
    ${total}=    Evaluate    8 * 7
    Should Be Equal As Integers    ${total}    56
"""
    cff = """cff-version: 1.2.0
message: Please cite this software.
title: Forest inventory
authors:
  - family-names: Elm
    given-names: Kai
version: 2.2.0
date-released: '2024-02-01'
"""
    return {
        "pip": Case(
            {"payload.txt": "Chestnut\n"},
            ("payload.txt", hashlib.sha256(b"Chestnut\n").hexdigest()),
        ),
        "httpie": Case({}, json_is({"item": "birch", "qty": 4})),
        "awscli": Case(
            {}, lambda s, *_: {"TableName", "Key", "ConsistentRead"} <= json.loads(s).keys()
        ),
        "hatch": Case(meta, exact("1.4.2")),
        "hatchling": Case(wheel, distribution, "dist/orchard-1.4.2-py3-none-any.whl"),
        "robotframework": Case(
            {"trees.robot": robot}, ('name="Price"', 'status="PASS"', 'pass="1"'), "output.xml"
        ),
        "alembic": Case(migrations, ("bb12", "Plant trees", "head")),
        "proselint": Case(
            {"note.md": "This is very unique.\n"}, ("uncomparables", "very unique"), codes=(1,)
        ),
        "rst2ansi": Case(
            {"trail.rst": "Trails\n======\n\nA **pine** tree.\n"}, ("Trails", "pine", "tree.")
        ),
        "md2pdf": Case({"card.md": "# Maple leaves\n"}, citation_pdf, "card.pdf"),
        "fissix": Case({"old.py": "print 42\n"}, exact("print(42)"), "old.py"),
        "vtt-to-srt": Case(
            {"leaves.vtt": "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nOrange leaves\n"},
            ("00:00:01,000 --> 00:00:03,000", "Orange leaves"),
            "leaves.srt",
        ),
        "fiona": Case({"square.geojson": json.dumps(polygon())}, json_is([1, 1, 6, 4])),
        "docxcompose": Case(
            {"cover.docx": word("Canopy report"), "report.docx": word("Eight maples")},
            paragraphs("Canopy report", "Eight maples"),
            "merged.docx",
        ),
        "docxtpl": Case(
            {"card.docx": word("Box of {{ item }}"), "order.json": '{"item":"plums"}'},
            paragraphs("Box of plums"),
            "receipt.docx",
        ),
        "cfn-flip": Case(
            {"stack.yml": "Outputs:\n  Zone:\n    Value: !Ref AWS::Region\n"},
            json_is({"Outputs": {"Zone": {"Value": {"Ref": "AWS::Region"}}}}),
        ),
        "ansi2txt": Case({}, exact("Green leaf"), stdin="\x1b[32mGreen\x1b[0m leaf\n"),
        "fire": Case({}, exact("720")),
        "yte": Case({}, matches(r"count:\s+42\b"), stdin="count: ?6 * 7\n"),
        "geojson-rewind": Case(
            {"west.geojson": json.dumps(polygon())},
            lambda s, *_: (
                json.loads(s)["geometry"]["coordinates"][0]
                == [[1, 1], [6, 1], [6, 4], [1, 4], [1, 1]]
            ),
        ),
        "cmakelang": Case(
            {"CMakeLists.txt": "set(   FRUITS     apple banana )\n"},
            exact("set(FRUITS apple banana)"),
        ),
        "json-merge-patch": Case(
            {"record.json": '{"a":1,"b":2}', "patch.json": '{"a":null,"c":3}'},
            json_is({"b": 2, "c": 3}),
        ),
        "cffconvert": Case(
            {"CITATION.cff": cff},
            matches(r"(?i)@\w+\{.*Elm.*Forest.*inventory|@\w+\{.*Forest.*inventory.*Elm"),
        ),
        "astunparse": Case(
            {"test.py": "area=5*4\n"}, matches(r"test\.py.*area\s*=\s*\(?5\s*\*\s*4")
        ),
        "filetype": Case({"badge.png": document("png")}, ("badge.png", "image/png")),
        "pypinyin": Case({}, matches(r"yin\s+yue")),
        "typer": Case(
            {"greet.py": "def main(name: str):\n    print('Hi ' + name)\n"}, exact("Hi Lena")
        ),
        "sixer": Case(
            {"old.py": "for i in xrange(n):\n    print(i)\n"},
            lambda s, *_: "range(n)" in s and "xrange" not in s,
            "old.py",
        ),
        "openapi-python-client": Case(
            api(), ("_get_kwargs", "/trees"), "orchard_client/api/default/list_trees.py"
        ),
        "pyfiglet": Case({}, lambda s, *_: s.count("#") >= 20 and len(s.strip().splitlines()) >= 5),
    }


def npm_audit():
    message = """<mjml><mj-body><mj-section><mj-column><mj-text>Peach harvest</mj-text></mj-column></mj-section></mj-body></mjml>"""
    user = {
        "title": "Customer",
        "type": "object",
        "required": ["price"],
        "properties": {"price": {"type": "number"}},
    }
    points = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"crop": "pear", "n": 8},
                "geometry": {"type": "Point", "coordinates": [3, 5]},
            }
        ],
    }
    package = {"scripts": {"test": "node test.js"}, "version": "1.3.0", "name": "orchard"}
    return {
        "ts-node": Case({"answer.ts": "const x: number=7;\nconsole.log(x*6);\n"}, exact("42")),
        "webpack-cli": Case(
            {"index.js": "console.log('Pear orchard')\n"},
            ("Pear orchard", "webpack"),
            "dist/bundle.js",
        ),
        "@11ty/eleventy": Case(
            {"pages/index.md": "# Oak Hill\n\nWinter map\n"},
            ("<h1>Oak Hill</h1>", "<p>Winter map</p>"),
            "site/index.html",
        ),
        "openapi-typescript": Case(api(), ("interface paths", "/trees", "listTrees"), "client.ts"),
        "json-schema-to-typescript": Case(
            {"user.json": json.dumps(user)}, ("interface Customer", "price: number"), "user.ts"
        ),
        "@apidevtools/swagger-cli": Case(
            api(),
            lambda s, *_: json.loads(s)["paths"]["/trees"]["get"]["operationId"] == "listTrees",
            "packed.json",
        ),
        "prettyjson": Case(
            {"invoice.json": '{"price":12,"item":"maple"}'}, ("price", "12", "maple")
        ),
        "sharp-cli": Case({"icon.png": document("png")}, image, "small.png"),
        "topojson-server": Case(
            {"park.geojson": json.dumps(polygon())},
            lambda s, *_: (
                json.loads(s)["type"] == "Topology"
                and len(json.loads(s)["arcs"]) > 0
                and "Garden" in s
            ),
        ),
        "mapshaper": Case(
            {"points.geojson": json.dumps(points)}, matches(r"crop,n\s+pear,8"), "points.csv"
        ),
        "@formatjs/cli": Case(
            {
                "messages.json": '{"title":{"defaultMessage":"Spring {year}","description":"Heading"}}'
            },
            json_is({"title": "Spring {year}"}),
            "compiled.json",
        ),
        "marked-man": Case(
            {"guide.md": "# tree(1) - Print trees\n\n## OPTIONS\n\nUse **birch**.\n"},
            (".TH", ".SH", "OPTIONS", "birch"),
        ),
        "cpy-cli": Case({"colors.txt": "lemon\n"}, exact("lemon"), "archive/colors.txt"),
        "vitest": Case(
            {
                "score.test.js": "import {test,expect} from 'vitest'\ntest('score',()=>expect(3+4).toBe(7))\n"
            },
            matches(r"(?i)score.test.js.*1 passed"),
        ),
        "mjml": Case(
            {"message.mjml": message},
            matches(r"(?i)<html.*<table.*Peach harvest.*</html>"),
            "message.html",
        ),
        "boxen-cli": Case({}, ("Birch", "─", "│")),
        "prettier-package-json": Case(
            {"package.json": json.dumps(package)}, lambda s, *_: installed(json.loads(s))
        ),
        "html-validate": Case(
            {
                "broken.html": "<!doctype html><html lang='en'><head><title>Trip</title></head><body><img src='one.png'></body></html>"
            },
            matches(r"(?i)(alt attribute|missing.*alt|wcag/h37|attribute.*alt)"),
            codes=(1,),
        ),
        "typescript-json-schema": Case(
            {"record.ts": "export interface Invoice { amount: number; }\n"},
            lambda s, *_: json.loads(s)["properties"]["amount"]["type"] == "number",
        ),
        "sass-migrator": Case(
            {"main.scss": "$size: 12px;\n$columns: 3;\n$unit: $size / $columns;\n"},
            ("sass:math", "math.div($size, $columns)"),
            "main.scss",
        ),
    }
