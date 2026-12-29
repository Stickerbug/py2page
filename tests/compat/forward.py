"""Independent tasks for this candidate. No package-specific overrides or retries."""

import csv
import gzip
import json
from io import StringIO
from xml.etree import ElementTree as ET

from cases import Case, archive_contains, exact, json_is, matches
from challenge import wheel
from heldout import notebook


def join_notebooks(text, *_):
    cells = json.loads(text)["cells"]
    return ["".join(cell["source"]) for cell in cells] == ["print(23)", "print(77)"]


def badge(_, data, log):
    doc = ET.fromstring(data)
    values = set(s.strip() for s in doc.itertext())
    return doc.tag.endswith("svg") and {"orchard", "green"} <= values


def parquet(_, data, log):
    size = int.from_bytes(data[-8:-4], "little")
    footer = data[-size - 8 : -8]
    return (
        data[:4] == data[-4:] == b"PAR1"
        and 0 < size <= len(data) - 12
        and b"fruit" in footer
        and b"quantity" in footer
    )


def forward():
    gpx = """<gpx version="1.1" creator="Trail" xmlns="http://www.topografix.com/GPX/1/1">
      <trk><name>Oak ridge</name><trkseg>
        <trkpt lat="51.5" lon="-0.1"><ele>41</ele></trkpt>
        <trkpt lat="51.51" lon="-0.1"><ele>42</ele></trkpt>
      </trkseg></trk></gpx>"""
    paper = """<?xml version="1.0" encoding="utf-8"?>
<rfc version="3" category="info" ipr="trust200902" docName="draft-sample-shore-00">
<front><title>Tide Tables</title>
<author initials="A." surname="Finch" fullname="Alex Finch"><organization>Shore Lab</organization></author>
<date year="2025" month="February"/><abstract><t>A guide to the coast.</t></abstract></front>
<middle><section><name>Observations</name><t>Blue herons at dawn.</t></section></middle></rfc>"""
    return {
        "gpxpy": Case({"coast.gpx": gpx}, matches(r"(?i)(?=.*points[^\n]*2)(?=.*1\.11)")),
        "pybadges": Case({}, badge),
        "pdoc3": Case(
            {"garden.py": 'def plant(seed):\n    """Plant a seed in May."""\n    return seed\n'},
            ("Plant a seed in May", "plant", "garden"),
            "site/garden.html",
        ),
        "junit2html": Case(
            {
                "report.xml": '<testsuite name="Garden" tests="1" time="0.8"><testcase classname="Oak" name="bloom" time="0.8"/></testsuite>'
            },
            ("Oak", "bloom", "<html"),
            "tests.html",
        ),
        "wheel-inspect": Case(
            wheel(),
            lambda s, *_: all(
                k in json.dumps(json.loads(s)) for k in ("flower", "1.2", "py3-none-any")
            ),
        ),
        "rst-to-myst": Case(
            {"trail.rst": "The ridge\n=========\n\nWalk **north**.\n"},
            ("# The ridge", "**north**"),
            "trail.md",
        ),
        "flit": Case(
            {
                "pyproject.toml": '[build-system]\nrequires = ["flit_core >=3.9,<5"]\nbuild-backend = "flit_core.buildapi"\n[project]\nname = "shore"\nversion = "0.4.0"\nrequires-python = ">=3.10"\ndescription = "Local tides"\n',
                "shore.py": "TIDE = 3\n",
            },
            archive_contains("shore.py"),
            "dist/shore-0.4.0-py3-none-any.whl",
        ),
        "ijson": Case(
            {}, ("start_array", "orders.item, number, 41", "end_map"), stdin='{"orders":[3,41]}'
        ),
        "csv2parquet": Case(
            {"sales.csv": "fruit,quantity\npear,8\nplum,3\n"}, parquet, "sales.parquet"
        ),
        "json2xml": Case(
            {"city.json": '{"name":"Sendai","days":5}'},
            lambda _, data, log: (
                {"Sendai", "5"} <= {s.strip() for s in ET.fromstring(data).itertext()}
            ),
        ),
        "refurb": Case(
            {"demo.py": 'def report() -> None:\n    print("")\n'},
            ("FURB105", "print()"),
            codes=(1,),
        ),
        "ansible-lint": Case(
            {"play.yml": "---\n- hosts: all\n  tasks:\n    - debug:\n        msg: Hello\n"},
            lambda s, *_: any("name" in str(record.get("check_name")) for record in json.loads(s)),
            codes=(2,),
        ),
        "nbmerge": Case(
            {
                "first.ipynb": notebook(),
                "second.ipynb": notebook().replace("23", "77").replace("plot", "chart"),
            },
            join_notebooks,
        ),
        "black-macchiato": Case({}, exact("total = [1, 2, 3]"), stdin="total=[1,2,3]\n"),
        "xml2rfc": Case({"paper.xml": paper}, ("Tide Tables", "Blue herons at dawn."), "paper.txt"),
    }


def npm_forward():
    text = "Sunrise over the lake.\n" * 24
    code = "const twice = (n) => n * 2;\nconsole.log(twice(4));\n"
    geo = {"type": "Point", "coordinates": [9, 13]}
    return {
        "typedoc": Case(
            {
                "src.ts": "/** Count acorns. */\nexport function count(n:number):number{return n+1;}\n"
            },
            lambda s, *_: any(
                obj.get("name") == "count" and "acorns" in str(obj)
                for obj in json.loads(s)["children"]
            ),
            "api.json",
        ),
        "@commitlint/cli": Case(
            {
                "rules.json": '{"rules":{"header-max-length":[2,"always",8]}}',
                "change.txt": "chore: refresh data\n",
            },
            ("header-max-length", "8"),
            codes=(1,),
        ),
        "@stoplight/spectral-cli": Case(
            {
                "rules.yaml": "rules:\n  need-city:\n    description: Require a city\n    severity: error\n    given: '$'\n    then:\n      field: city\n      function: truthy\n",
                "api.json": '{"street":"Pier"}',
            },
            lambda s, *_: any(row.get("code") == "need-city" for row in json.loads(s)),
            codes=(1,),
        ),
        "@json2csv/cli": Case(
            {"stock.json": '[{"city":"Suva","days":2},{"city":"Troy","days":8}]'},
            lambda s, *_: (
                list(csv.reader(StringIO(s))) == [["city", "days"], ["Suva", "2"], ["Troy", "8"]]
            ),
            "result.csv",
        ),
        "babel-minify": Case(
            {"hello.js": code}, lambda s, *_: "console.log" in s and len(s) < len(code), "packed.js"
        ),
        "csscomb": Case(
            {
                "style.json": '{"color-case":"lower","color-shorthand":true}',
                "card.css": ".box { color: #AABBCC; }\n",
            },
            (".box", "#abc"),
            "card.css",
        ),
        "string-width-cli": Case({}, exact("6")),
        "jscodeshift": Case(
            {
                "rename.js": 'module.exports = (file) => file.source.replace("pear","apple");\n',
                "library.js": 'const fruit="pear";\n',
            },
            exact('const fruit="apple";'),
            "library.js",
        ),
        "topojson-client": Case(
            {},
            json_is({"type": "Feature", "properties": {}, "geometry": geo}),
            "trees.json",
            stdin=json.dumps({"type": "Topology", "objects": {"trees": geo}, "arcs": []}),
        ),
        "jsesc": Case({}, matches(r"(?i)Cr\\xE8me \\u2665")),
        "rehype-cli": Case(
            {"story.html": "<h1>Twilight</h1><p>A canoe\n"},
            ("<html", "<h1>Twilight</h1>", "</p>"),
            "page.html",
        ),
        "replace-in-file": Case({"colors.txt": "Violet bay\n"}, exact("Amber bay"), "colors.txt"),
        "gzip-size-cli": Case(
            {"text.txt": text},
            exact(str(len(gzip.compress(text.encode(), compresslevel=9, mtime=0)))),
        ),
        "@graphql-codegen/cli": Case(
            {
                "codegen.json": '{"schema":"trees.graphql","generates":{"types.ts":{"plugins":["typescript"]}}}',
                "trees.graphql": "type Query { label: String! }\n",
            },
            ("type Query", "label", "string"),
            "types.ts",
        ),
        "docco": Case(
            {"handbook.js": "// A cedar grove\nconst cedar = 17;\n"},
            ("A cedar grove", "cedar", "17"),
            "pages/handbook.html",
        ),
    }
