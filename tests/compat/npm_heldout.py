"""Thirty new independent package tasks with fixed inputs and content expectations."""

import json

from cases import Case, exact, json_is, matches


def package_order(text, *_):
    return list(json.loads(text)) == ["name", "version", "description"]


def npm_heldout():
    pair = {"before.json": '{"count":2}\n', "after.json": '{"count":5}\n'}
    city = {"city.json": '{"city":"Seoul","count":5}\n'}
    code = {"math.js": "const answer = 6 * 7;\n"}
    bad_md = {"note.md": "#Heading\n\nA line\n"}
    typo = {"note.txt": "A purple sentence with blargflorpzz.\n"}
    rows = [{"city": "Seoul", "n": "2"}, {"city": "Oslo", "n": "5"}]
    return {
        "json-diff": Case(pair, matches(r"count.*2.*count.*5"), codes=(1,)),
        "json2yaml": Case(city, matches(r"city:\s*['\"]?Seoul.*count:\s*5")),
        "yaml2json": Case(
            {"city.yml": "city: Seoul\ncount: 5\n"}, json_is({"city": "Seoul", "count": 5})
        ),
        "ndjson-cli": Case(
            pair,
            lambda s, *_: (
                [json.loads(row) for row in s.splitlines()] == [{"count": 2}, {"count": 5}]
            ),
        ),
        "csv2json": Case({"table.csv": "city,n\nSeoul,2\nOslo,5\n"}, json_is(rows)),
        "base64-url-cli": Case({}, exact("T3JjaGFyZA")),
        "punycode-cli": Case({}, exact("xn--bcher-kva.example"), stdin="bücher.example"),
        "chalk-cli": Case({}, exact("Maple"), stdin="Maple\n"),
        "pino-pretty": Case(
            {}, ("INFO", "Oak grows"), stdin='{"level":30,"msg":"Oak grows","time":1672531200000}\n'
        ),
        "figlet-cli": Case(
            {},
            lambda s, *_: len(s.splitlines()) >= 4 and s.count("_") >= 4 and "/" in s and "\\" in s,
        ),
        "sort-package-json": Case(
            {"package.json": '{"description":"A garden","version":"1.0.0","name":"garden"}\n'},
            package_order,
            "package.json",
        ),
        "tree-cli": Case({"oak.txt": "Tree\n", "pine.txt": "Tree\n"}, ("oak.txt", "pine.txt")),
        "coffee-script": Case(
            {"math.coffee": "square = (n) -> n * n\n"}, ("square", "function", "n * n")
        ),
        "livescript": Case({"math.ls": "square = (n) -> n * n\n"}, ("square", "function", "n * n")),
        "postcss-cli": Case(
            {"colors.css": "a { color: #abcdef; }\n"}, ("a {", "color: #abcdef"), "result.css"
        ),
        "@babel/cli": Case(code, matches(r"answer\s*=\s*6\s*\*\s*7"), "compiled.js"),
        "@shikijs/cli": Case(code, lambda s, *_: "answer" in s and "\033[" in s and "7" in s),
        "eslint": Case({"suspect.js": "debugger;\n"}, ("suspect.js", "no-debugger"), codes=(1,)),
        "ajv-cli": Case(
            {"schema.json": '{"type":"object","required":["city"]}', "bad.json": '{"x":1}'},
            ("bad.json", "invalid", "city"),
            codes=(1,),
        ),
        "jshint": Case(
            {"suspect.js": "var n = 42\n"}, ("suspect.js", "Missing semicolon"), codes=(2,)
        ),
        "remark-cli": Case(
            {"note.md": "Title\n=====\n\n**Maple**\n"}, matches(r"# Title\s+\*\*Maple\*\*")
        ),
        "stylelint": Case(
            {"stylelint.json": '{"rules":{"block-no-empty":true}}', "colors.css": "a {}\n"},
            ("colors.css", "block-no-empty"),
            codes=(2,),
        ),
        "cspell": Case(typo, ("note.txt", "blargflorpzz"), codes=(1,)),
        "markdownlint-cli": Case(bad_md, ("note.md", "MD018"), codes=(1,)),
        "markdownlint-cli2": Case(
            bad_md, lambda s, _, log: "note.md" in s + log and "MD018" in s + log, codes=(1,)
        ),
        "pug-cli": Case(
            {"page.pug": "h1 Garden\np Hello!\n"}, ("<h1>Garden</h1>", "<p>Hello!</p>"), "page.html"
        ),
        "nunjucks-cli": Case(
            {"page.tpl": "<h1>{{ city }}</h1>", **city}, exact("<h1>Seoul</h1>"), "page.html"
        ),
        "esbuild": Case(
            {"app.ts": "const answer: number = 42;\n"}, exact("const answer=42;"), "compiled.js"
        ),
        "madge": Case(
            {"main.js": "require('./dep');", "dep.js": "module.exports = 42;"},
            json_is({"main.js": ["dep.js"], "dep.js": []}),
            "output.json",
        ),
        "shx": Case({"first.txt": "Tea\n", "second.txt": "Water\n"}, exact("Tea\nWater")),
    }
