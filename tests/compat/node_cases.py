"""One bounded, file-based or stdin operation per pinned npm package."""

import json
import re
from xml.etree import ElementTree as ET

from cases import Case, exact, json_is, matches


def program(text, *_):
    node = json.loads(text)
    tree = node.get("program", node)
    return (
        tree["type"] == "Program"
        and tree["body"][0]["type"] == "VariableDeclaration"
        and (tree["body"][0]["declarations"][0]["id"]["name"] == "answer")
    )


def node_cases():
    md = {"demo.md": "# Offline\n\nThis is **local**.\n"}
    html = ("<h1>Offline</h1>", "<strong>local</strong>")
    script = {"answer.js": "const answer = 42;\n"}
    data = {"city": "Kyoto", "count": 7}
    yaml = "city: Kyoto\ncount: 7\n"
    compact = {"compact.json": '{"city":"Kyoto","count":7}\n'}
    theme = {"theme.css": ".box {  width: 16px; }\n"}
    rule = matches(r"\.box\s*\{\s*width:\s*16px;?\s*}")
    table = {"cities.csv": "city,count\nKyoto,7\nLima,5\n"}
    rows = [{"city": "Kyoto", "count": "7"}, {"city": "Lima", "count": "5"}]
    name = '{"name":"Birch"}\n'
    return {
        "js-yaml": Case({"city.yml": yaml}, json_is(data)),
        "marked": Case(md, html, "output.html"),
        "acorn": Case(script, program),
        "markdown-it": Case(md, html),
        "json5": Case({"config.json5": "{city:'Kyoto', count:7,}\n"}, json_is(data)),
        "he": Case({}, exact("A & B"), stdin="A &amp; B\n"),
        "html-minifier-terser": Case(
            {"page.html": "<p>Hello    world</p>\n"}, exact("<p>Hello world</p>")
        ),
        "terser": Case(script, exact("const answer=42;")),
        "uglify-js": Case(script, matches(r"^(?:const|let|var) answer=42;\s*$")),
        "@babel/parser": Case(script, program),
        "typescript": Case(
            {"demo.ts": "const answer: number = 42;\n"}, exact("const answer = 42;"), "demo.js"
        ),
        "prettier": Case(compact, lambda s, *_: json.loads(s) == data and '"count": 7' in s),
        "coffeescript": Case({"demo.coffee": "answer = 42\n"}, ("answer = 42;", "function")),
        "less": Case({"theme.less": "@n: 8px;\n.box { width: @n * 2; }\n"}, rule),
        "stylus": Case({"theme.styl": "n = 8px\n.box\n  width n * 2\n"}, rule),
        "sass": Case({"theme.scss": "$n: 8px;\n.box { width: $n * 2; }\n"}, rule),
        "clean-css-cli": Case(theme, exact(".box{width:16px}")),
        "csso-cli": Case(theme, exact(".box{width:16px}")),
        "svgo": Case(
            {
                "drawing.svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20"><!--remove me--><rect fill="#ff0000" x="5" width="8" height="10"/></svg>'
            },
            lambda s, *_: (
                ET.fromstring(s).tag.endswith("svg")
                and "remove me" not in s
                and ("red" in s or "#f00" in s)
            ),
            "small.svg",
        ),
        "strip-ansi-cli": Case({}, exact("green"), stdin="\x1b[32mgreen\x1b[0m\n"),
        "semver": Case({}, exact("1.2.3\n1.4.2")),
        "jsonlint": Case(compact, json_is(data)),
        "jsonrepair": Case({"damaged.json": "{city:'Kyoto',count:7,}\n"}, json_is(data)),
        "json2csv": Case(
            {"records.json": json.dumps(rows)}, matches(r"city.*count.*Kyoto.*7.*Lima.*5")
        ),
        "csvtojson": Case(table, json_is(rows)),
        "csv-parser": Case(
            table, lambda s, *_: [json.loads(line) for line in s.splitlines()] == rows
        ),
        "d3-dsv": Case(table, json_is(rows)),
        # This CLI writes a list of YAML documents, including a one-document input.
        "yaml": Case({}, json_is([data]), "output.json", stdin=yaml),
        "yamljs": Case({"city.yml": yaml}, json_is(data)),
        "toml-cli": Case({}, json_is(data), stdin='city = "Kyoto"\ncount = 7\n'),
        "uuid": Case(
            {}, matches(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\s*$")
        ),
        "nanoid": Case({}, lambda s, *_: bool(re.fullmatch(r"[A-Za-z0-9_-]{18}", s.strip()))),
        "qrcode": Case(
            {},
            lambda s, b, *_: b.startswith(b"\x89PNG") and b"IDAT" in b and b"IEND" in b,
            "code.png",
        ),
        "js-beautify": Case(
            {"compact.js": "function double(n){return n*2;}\n"},
            ("function double(n) {", "\n", "return n * 2;"),
        ),
        "handlebars": Case({"greeting.hbs": "Hello {{name}}!"}, ("Handlebars", "Hello ", "name")),
        "mustache": Case(
            {"data.json": name, "greeting.mustache": "Hello {{name}}!"}, exact("Hello Birch!")
        ),
        "ejs": Case(
            {"data.json": name, "greeting.ejs": "Hello <%= name %>!"}, exact("Hello Birch!")
        ),
        "turndown-cli": Case(
            {"doc.html": "<p>Hello <b>Birch</b></p>"}, exact("Hello **Birch**"), "doc.md"
        ),
        "htmlhint": Case(
            {"page.html": "<html><body><img src=x></body></html>"},
            ("page.html", "doctype-first"),
            "output.json",
            codes=(1,),
        ),
        "esprima": Case(script, program),
    }
