"""First-run tasks for unseen releases. No package-specific follow-ups."""

import ast
import csv
import json
import re
import zipfile
import zlib
from io import BytesIO, StringIO

from cases import Case, exact, json_is, matches
from fixtures import document

GPX = """<?xml version="1.0"?>
<gpx version="1.1" creator="Orchard" xmlns="http://www.topografix.com/GPX/1/1">
  <trk><name>Bluff walk</name><trkseg>
    <trkpt lat="38.62" lon="-9.18"><ele>22</ele><time>2024-02-17T13:00:00Z</time></trkpt>
    <trkpt lat="38.75" lon="-9.21"><ele>45</ele><time>2024-02-17T13:15:00Z</time></trkpt>
  </trkseg></trk>
</gpx>
"""
GARDEN = {"garden.json": '{"plots":[{"tree":"Cedar","baskets":12},{"tree":"Lime","baskets":19}]}'}
NOTEBOOK = {
    "rows.ipynb": json.dumps(
        {
            "nbformat": 4,
            "nbformat_minor": 5,
            "metadata": {
                "kernelspec": {"language": "python", "display_name": "Python 3", "name": "python3"}
            },
            "cells": [
                {
                    "cell_type": "code",
                    "id": "rows",
                    "metadata": {},
                    "execution_count": None,
                    "outputs": [],
                    "source": ["print(7 * 11)"],
                }
            ],
        }
    )
}

# A small, valid backend keeps the build task independent of external
# build-system packages. Invoked only by the CLI inside the offline worker.
BACKEND = """import base64, hashlib, zipfile
from pathlib import Path

def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    name="bluff-1.7-py3-none-any.whl"
    entries={
        "bluff.py":Path("bluff.py").read_bytes(),
        "bluff-1.7.dist-info/METADATA":b"Metadata-Version: 2.1\\nName: bluff\\nVersion: 1.7\\n",
        "bluff-1.7.dist-info/WHEEL":b"Wheel-Version: 1.0\\nGenerator: orchard\\nRoot-Is-Purelib: true\\nTag: py3-none-any\\n"
    }
    with zipfile.ZipFile(Path(wheel_directory)/name,"w") as z:
        rows=[]
        for path, data in entries.items():
            z.writestr(path,data)
            sha=base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
            rows.append(f"{path},sha256={sha},{len(data)}")
        record="bluff-1.7.dist-info/RECORD"
        z.writestr(record,"\\n".join([*rows,record+",,"])+"\\n")
    return name
"""
PROJECT = {
    "pyproject.toml": """[build-system]
requires = []
build-backend = "orchard"
backend-path = ["."]
[project]
name = "bluff"
version = "1.7"
description = "Planting distances"
requires-python = ">=3.11"
""",
    "orchard.py": BACKEND,
    "bluff.py": "def distance(): return 43\n",
}


def built(_, data, log):
    with zipfile.ZipFile(BytesIO(data)) as z:
        return z.read("bluff.py").decode() == PROJECT["bluff.py"] and b"Version: 1.7" in z.read(
            "bluff-1.7.dist-info/METADATA"
        )


def inventory(_, data, log):
    # Decompress the Sphinx v2 inventory with a fixed output limit.
    body = zlib.decompressobj().decompress(data.split(b"\n", 4)[4], 1 << 20)
    return b"grove.harvest py:function" in body


def track_csv(text, *_):
    rows = list(csv.DictReader(StringIO(text)))
    return [(float(r["lat"]), float(r["lon"]), int(float(r["ele"]))) for r in rows] == [
        (38.62, -9.18, 22),
        (38.75, -9.21, 45),
    ]


def executed(text, *_):
    cell = json.loads(text)["cells"][0]
    return cell["execution_count"] == 1 and "".join(cell["outputs"][0]["text"]).strip() == "77"


def frontier():
    location = {"filename": "grove.py", "lineno": 1}
    api = {
        "name": "grove",
        "location": location,
        "docstring": None,
        "members": [
            {
                "name": "Lime",
                "location": location,
                "docstring": None,
                "type": "indirection",
                "target": "fruit.Lime",
            }
        ],
    }
    story = """<html><head><title>The western orchard</title></head><body>
      <nav>Back to index</nav><article><h1>The western orchard</h1>
      <p>Wind swept across the limestone cliffs, past the wooden gate, and into the orchard.
      The gardeners were gathering the last of the Seville oranges before the morning rain.</p>
      <p>The old path led them back to the coast. By dusk, crates of fruit lined the stone wall.</p>
      </article></body></html>"""
    return {
        "geomet": Case(
            {"harbor.wkt": "POINT (-9.18 38.62)\n"},
            json_is({"type": "Point", "coordinates": [-9.18, 38.62]}),
        ),
        "gpxcsv": Case({"hike.gpx": GPX}, track_csv, "track.csv"),
        "climage": Case(
            {"seal.png": document("png")},
            lambda s, *_: s.count("\x1b[") >= 10 and ("▀" in s or "▄" in s),
        ),
        "inscriptis": Case(
            {"article.html": story},
            lambda s, *_: "Seville oranges" in s and "limestone cliffs" in s and "<p>" not in s,
            "article.txt",
        ),
        "readability-lxml": Case(
            {"story.html": story},
            lambda s, *_: (
                "Seville oranges" in s and "crates of fruit" in s and "Back to index" not in s
            ),
        ),
        "python-jsonpath": Case(GARDEN, json_is(["Cedar", "Lime"]), "names.json"),
        "jello": Case(GARDEN, exact("31")),
        "csv2table": Case(
            {"harvest.csv": "fruit,qty\nLime,19\n"},
            matches(r"\|\s*fruit\s*\|\s*qty\s*\|.*\+==.*\|\s*Lime\s*\|\s*19\s*\|"),
        ),
        "goodtables": Case(
            {"harvest.csv": "fruit,,tree\nLime,19,west\n"},
            lambda s, *_: json.loads(s)["valid"] is False and "blank-header" in s,
            codes=(1,),
        ),
        "nbclient": Case(NOTEBOOK, executed, "rows.ipynb"),
        "pydoctor": Case(
            {"grove.py": 'def harvest():\n    """Collect the fruit."""\n    return 42\n'},
            inventory,
            "site/objects.inv",
        ),
        "docstrfmt": Case(
            {"notes.rst": "Olive grove\n====================\n\nLeaning    trees.\n"},
            matches(r"Olive grove\n={11}\n\nLeaning trees\."),
            "notes.rst",
        ),
        "pyroma": Case(PROJECT, matches(r"Found bluff.*Final rating: \d+/10"), codes=(0, 2)),
        "nox": Case(
            {
                "noxfile.py": 'import nox\n@nox.session\ndef gather(session):\n    """Harvest oranges."""\n    session.log("gathering")\n'
            },
            ("gather", "Harvest oranges"),
        ),
        "doit": Case(
            {
                "dodo.py": 'def task_harvest():\n    """Gather fruit."""\n    return {"actions": [lambda: True]}\n'
            },
            ("harvest", "Gather fruit"),
        ),
        "build": Case(PROJECT, built, "dist/bluff-1.7-py3-none-any.whl"),
        "docspec": Case({"api.json": json.dumps(api)}, ("module grove", "indirection Lime")),
        "pprintpp": Case(
            {},
            lambda s, *_: (
                ast.literal_eval(s) == {"grove": ["cedar", "pine"], "total": 17} and ", " in s
            ),
            stdin="{'grove':['cedar','pine'],'total':17}\n",
        ),
        "sqlvalidator": Case(
            {"sales.py": 'def report():\n    return "select tree, baskets from sales"\n'},
            matches(r"SELECT\s+tree,\s+baskets\s+FROM\s+sales"),
            "sales.py",
        ),
        "pyment": Case(
            {"baskets.py": "def weigh(fruit, grams):\n    return (fruit, grams)\n"},
            (":param fruit:", ":param grams:", "return (fruit, grams)"),
            "baskets.py",
        ),
        "mccabe": Case(
            {"price.py": "def quote(size):\n    if size > 3:\n        return 30\n    return 12\n"},
            matches(r"quote.*\s2\s*$"),
        ),
        "hypothesis": Case({}, ("from hypothesis import", "@given", "json.loads(")),
        "simplejson": Case(
            {"event.json": '{"rows":[4,7],"name":"Lime"}'},
            lambda s, *_: json.loads(s) == {"rows": [4, 7], "name": "Lime"} and s.count("\n") >= 4,
        ),
        "pipdeptree": Case(
            {},
            lambda s, *_: (
                isinstance(json.loads(s), list) and '"pipdeptree"' in s.lower() and "4.2.23" in s
            ),
        ),
        "ipynb-py-convert": Case(
            NOTEBOOK, lambda s, *_: "print(7 * 11)" in s and "nbformat" not in s, "rows.py"
        ),
    }


def schema(text, *_):
    data = json.loads(text)
    return (
        data["openapi"].startswith("3.0.")
        and data["paths"]["/fruit"]["get"]["responses"]["200"]["description"] == "Fresh picks"
    )


def stock(text, *_):
    rows = json.loads(text)["grove"]["fruit"]
    return [(row["name"], int(row["qty"])) for row in rows] == [("Cedar", 12), ("Lime", 19)]


def map_line(text, *_):
    line = json.loads(text)["features"][0]["geometry"]
    return line["type"] == "LineString" and [p[:2] for p in line["coordinates"]] == [
        [-9.18, 38.62],
        [-9.21, 38.75],
    ]


def topology(text, *_):
    shape = json.loads(text)
    return shape["type"] == "Topology" and shape["arcs"] == [[[0, 0], [2, 2], [4, 0]]]


def sheet(text, *_):
    return list(csv.reader(StringIO(text.lstrip("\ufeff")))) == [
        ["name", "count"],
        ["试验,一", "12"],
        ["beta", "8"],
    ]


def terminal_qr(text, *_):
    pixels = [re.findall(r"\x1b\[(4[07])m", s) for s in text.splitlines()]
    rows = [p for p in pixels if len(p) >= 23]
    # Version 1 plus its one-module margin and three finder squares.
    return (
        len(rows) == 23
        and all(len(row) == 23 for row in rows)
        and rows[1][1:8] == rows[1][-8:-1] == rows[-2][1:8] == ["40"] * 7
        and rows[2][1:8] == ["40", *(["47"] * 5), "40"]
    )


def npm_frontier():
    xml = """<grove><fruit><name>Cedar</name><qty>12</qty></fruit><fruit><name>Lime</name><qty>19</qty></fruit></grove>"""
    stock_file = {"stock.xml": xml}
    swagger = {
        "swagger": "2.0",
        "info": {"title": "Grove", "version": "1.0.0"},
        "paths": {"/fruit": {"get": {"responses": {"200": {"description": "Fresh picks"}}}}},
    }
    ridge = {
        "type": "Topology",
        "objects": {"ridge": {"type": "LineString", "arcs": [0]}},
        "arcs": [[[0, 0], [1, 1], [2, 2], [3, 1], [4, 0]]],
    }
    return {
        "tsx": Case(
            {
                "weigh.ts": 'const kg: number[] = [7, 19, 5];\nconsole.log("Total",kg.reduce((a,b)=>a+b,0));\n'
            },
            exact("Total 31"),
        ),
        "sucrase": Case(
            {"lib/harvest.ts": "export const harvest: number = 24;\n"},
            lambda s, *_: "exports.harvest" in s and "24" in s and ": number" not in s,
            "out/harvest.js",
        ),
        "@vercel/ncc": Case(
            {
                "launch.js": "console.log(require('./fruit'));\n",
                "fruit.js": 'module.exports="Lime harvest";\n',
            },
            lambda s, *_: (
                "Lime harvest" in s and "console.log" in s and "require('./fruit')" not in s
            ),
            "dist/index.js",
        ),
        "pyright": Case(
            {"price.py": 'price: int = "seventeen"\n'},
            lambda s, *_: any(
                e["severity"] == "error"
                and "int" in e["message"]
                and e["range"]["start"]["line"] == 0
                for e in json.loads(s)["generalDiagnostics"]
            ),
            codes=(1,),
        ),
        "typescript-to-lua": Case(
            {"math.ts": "export function triple(n: number): number { return n * 3; }\n"},
            matches(r"function [\w.]*triple\(.*?n\).*?return n \* 3\s*end"),
            "lua/math.lua",
        ),
        "yaml-lint": Case(
            {"bad.yaml": "fruit: [Cedar,\n"}, ("YAML Lint failed", "bad.yaml"), codes=(1,)
        ),
        "xml2json-cli": Case(stock_file, stock, "inventory.json"),
        "xlsx": Case({"harvest.xlsx": document("xlsx")}, sheet),
        "bibtex-tidy": Case(
            {"refs.bib": "@book{olive,title={Olive Trees},author={Grove, Ada},year={2024}}\n"},
            matches(r"(?i)@book\{olive,\s*\n.*title\s*=\s*\{Olive Trees\}.*2024"),
            "tidy.bib",
        ),
        "graphql-schema-linter": Case(
            {"orchard.graphql": "type Query {\n  baskets: Int!\n}\n"},
            lambda s, *_: (
                bool(json.loads(s)) and "baskets" in s and "fields-have-descriptions" in s
            ),
            codes=(1,),
        ),
        "swagger2openapi": Case({"orchard.json": json.dumps(swagger)}, schema, "api.json"),
        "svelte-check": Case(
            {"Grove.svelte": "<h2>Oranges</h2>\n{#if true}<p>unclosed</p>\n"},
            ("Grove.svelte", "ERROR", "if"),
            codes=(1,),
        ),
        "nunjucks": Case(
            {"fruit.njk": "<p>Harvest: {{ fruit }}</p>\n"},
            ("Grove", "nunjucksPrecompiled", "Harvest:", "fruit"),
        ),
        "esformatter": Case(
            {"sum.js": "function sum(a,b){return a+b;}\n"},
            matches(r"sum\(a, b\)\s*\{\s*\n\s+return a \+ b;"),
        ),
        "posthtml-cli": Case(
            {"card.html": "<section><strong>Pink grapefruit</strong></section>"},
            ("<section>", "<strong>Pink grapefruit</strong>", "</section>"),
            "out.html",
        ),
        "cleaver": Case(
            {"talk.md": "title: Grove log\n\n--\n\n# Harvest day\n\n--\n\n## Thirty crates\n"},
            ("<html", "Harvest day", "Thirty crates", "slide"),
            "talk.html",
        ),
        "@marp-team/marp-cli": Case(
            {"orchard.md": "# Orchard walk\n\n---\n\n## Cedar hill\n"},
            ("<html", "Orchard walk", "Cedar hill", "<section"),
            "slides.html",
        ),
        "topojson-simplify": Case({"ridge.json": json.dumps(ridge)}, topology),
        "@tmcw/togeojson-cli": Case({"hike.gpx": GPX}, map_line),
        "xslt3": Case(
            {
                **stock_file,
                "fruit.xsl": """<xsl:stylesheet version="3.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
            <xsl:output method="text"/><xsl:template match="/"><xsl:value-of select="grove/fruit/name" separator=" | "/></xsl:template></xsl:stylesheet>""",
            },
            exact("Cedar | Lime"),
            "names.txt",
        ),
        "qrcode-terminal": Case({}, terminal_qr, stdin="Cedar\n"),
        "@unocss/cli": Case(
            {"card.html": '<div class="flex items-center italic">Bluff</div>'},
            matches(
                r"(?s)(?=.*display:\s*flex)(?=.*align-items:\s*center)(?=.*font-style:\s*italic)"
            ),
            "card.css",
        ),
        "jsonpath-plus": Case(
            GARDEN, matches(r"""^\s*\[\s*["']Cedar["'],\s*["']Lime["']\s*\]\s*$""")
        ),
        "fast-xml-parser": Case(stock_file, stock, "catalog.json"),
        "json-refs": Case(
            {"grove.json": '{"fruit":{"name":"Lime"},"pick":{"$ref":"#/fruit"}}'},
            json_is({"fruit": {"name": "Lime"}, "pick": {"name": "Lime"}}),
        ),
    }
