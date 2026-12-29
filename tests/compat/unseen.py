"""Release check. Register the inputs and acceptance criteria before building any of these apps."""

import json
import sqlite3
from xml.etree import ElementTree as ET

from audit import api
from cases import Case, exact, matches
from fixtures import document


def market(_, data, log):
    db = sqlite3.connect(":memory:")
    try:
        db.deserialize(data)
        db.execute("PRAGMA trusted_schema=off")
        db.execute("PRAGMA query_only=on")
        db.set_progress_handler(lambda: 1, 100_000)
        tables = db.execute("SELECT name FROM sqlite_schema WHERE type='table' LIMIT 16").fetchall()
        for (name,) in tables:
            table = '"' + name.replace('"', '""') + '"'
            if {r[1] for r in db.execute(f"PRAGMA table_info({table})")} >= {"fruit", "cost"}:
                rows = db.execute(f"SELECT fruit,cost FROM {table} ORDER BY fruit LIMIT 3")
                if list(rows) == [("Pear", 3), ("Plum", 7)]:
                    return True
        return False
    finally:
        db.close()


def raster(text, *_):
    doc = json.loads(text)
    return (doc["width"], doc["height"], doc["count"]) == (96, 32, 3)


def unseen():
    return {
        "unidecode": Case({"notes.txt": "Crème brûlée, Zürich\n"}, exact("Creme brulee, Zurich")),
        "rich": Case({"report.md": "# Bay\n\nA **blue** canoe.\n"}, ("Bay", "blue", "canoe.")),
        "jtbl": Case(
            {},
            ("Pear", "Plum", "fruit", "cost"),
            stdin='[{"fruit":"Pear","cost":3},{"fruit":"Plum","cost":7}]',
        ),
        "sqlitebiter": Case(
            {"prices.csv": "fruit,cost\nPear,3\nPlum,7\n"}, market, "market.sqlite"
        ),
        "pyang": Case(
            {
                "orchard.yang": """
module orchard {
  yang-version 1.1;
  namespace "urn:example:orchard";
  prefix orchard;
  container tree { leaf species { type string; } }
}
"""
            },
            ("module: orchard", "tree", "species", "string"),
        ),
        "xdoctest": Case(
            {
                "arithmetic.py": '''def twice(x):
    """
    Example:
        >>> twice(12)
        24
    """
    return x * 2
'''
            },
            matches(r"(?i)(1 passed|passed: 1|1 / 1 passed)"),
        ),
        "py2puml": Case(
            {
                "orchard/__init__.py": "",
                "orchard/models.py": """from dataclasses import dataclass

@dataclass
class Tree:
    species: str
    years: int
""",
            },
            ("@startuml", "Tree", "species", "years", "@enduml"),
        ),
        "snakefmt": Case(
            {
                "Snakefile": 'rule collect:\n    input: "oak.csv","pine.csv"\n    output: "report.csv"\n    shell: "join-trees {input} {output}"\n'
            },
            lambda s, *_: (
                "oak.csv" in s and "pine.csv" in s and "report.csv" in s and '","' not in s
            ),
            "Snakefile",
        ),
        "pyinstrument": Case(
            {"measure.py": "def total():\n    return sum(i*i for i in range(100000))\n\ntotal()\n"},
            lambda s, *_: "root_frame" in json.loads(s) and "measure.py" in s,
        ),
        "rasterio": Case({"icon.png": document("png")}, raster),
    }


def svg(text, *_):
    root = ET.fromstring(text)
    return root.tag.endswith("svg") and any(
        node.tag.endswith(("path", "circle")) for node in root.iter()
    )


def npm_unseen():
    point = {
        "type": "Feature",
        "properties": {"city": "Lima"},
        "geometry": {"type": "Point", "coordinates": [12, 23]},
    }
    style = {
        "source": ["tokens.json"],
        "platforms": {
            "css": {
                "transformGroup": "css",
                "buildPath": "dist/",
                "files": [{"destination": "theme.css", "format": "css/variables"}],
            }
        },
    }
    return {
        "rtlcss": Case(
            {"card.css": ".card { margin-left: 4px; text-align: left; }\n"},
            matches(r"margin-right:\s*4px.*text-align:\s*right"),
            "flipped.css",
        ),
        "buble": Case(
            {"calc.js": "const double = n => n * 2;\nconsole.log(double(6));\n"},
            lambda s, *_: "function" in s and "double" in s and "=>" not in s,
            "out.js",
        ),
        "jsdoc": Case(
            {
                "math.js": "/** Return the price including tax. */\nfunction cost(n) { return n * 1.2; }\n"
            },
            lambda s, *_: any(
                item.get("name") == "cost"
                and item.get("kind") == "function"
                and "tax" in item.get("description", "")
                for item in json.loads(s)
            ),
        ),
        "d3-geo-projection": Case(
            {"cities.geojson": json.dumps({"type": "FeatureCollection", "features": [point]})}, svg
        ),
        "style-dictionary": Case(
            {
                "config.json": json.dumps(style),
                "tokens.json": '{"color":{"bay":{"value":"#116688","type":"color"}}}',
            },
            lambda s, *_: "--color-bay" in s and "#116688" in s.lower(),
            "dist/theme.css",
        ),
        "@redocly/cli": Case(
            api(),
            lambda s, *_: json.loads(s)["paths"]["/trees"]["get"]["operationId"] == "listTrees",
            "joined.json",
        ),
        "@mermaid-js/mermaid-cli": Case(
            {"route.mmd": "flowchart LR\n    Dock --> Lighthouse\n"},
            lambda s, *_: svg(s) and "Dock" in s and "Lighthouse" in s,
            "route.svg",
        ),
        "diff2html-cli": Case(
            {},
            ("d2h-", "note.txt", "Peach", "Pear"),
            "review.html",
            stdin="""diff --git a/note.txt b/note.txt
index 4ffb842..6395ac3 100644
--- a/note.txt
+++ b/note.txt
@@ -1 +1 @@
-Peach
+Pear
""",
        ),
        "pretty-ms-cli": Case({}, exact("1h 1m 1s")),
        "tablemark-cli": Case(
            {},
            lambda s, *_: all(part in s for part in ["Lima", "Seoul", "|", "---"]),
            stdin='[{"city":"Lima","days":3},{"city":"Seoul","days":4}]',
        ),
    }
