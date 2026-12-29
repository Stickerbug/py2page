"""Additional npm tasks selected before their first packaging attempt."""

from cases import Case, exact, json_is, matches

ICON = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M1 1h8v8H1Z"/></svg>'


def npm_challenge():
    source = {"greet.ts": "const count:number=42\nconsole.log(count)\n"}
    html = {"welcome.html": "<style>p {color:red}</style><!--omit--><p>Paper   maps</p>\n"}
    return {
        "mocha": Case(
            {"demo.test.js": "it('adds two',()=>{if(2+3!==5) throw Error('bad')});\n"},
            ("adds two", "1 passing"),
        ),
        "tape": Case(
            {"demo.test.js": "require('tape')('adds two', t=>{t.equal(2+3,5);t.end()});\n"},
            ("adds two", "ok 1", "# pass"),
        ),
        "jest": Case(
            {
                "settings.json": '{"testEnvironment":"node"}',
                "demo.test.js": "test('adds two',()=>expect(2+3).toBe(5))\n",
            },
            matches(r"Tests:\s+1 passed"),
        ),
        "@swc/cli": Case(
            source, lambda s, *_: "42" in s and "console.log" in s and ":number" not in s
        ),
        "@biomejs/biome": Case(source, ("count: number = 42", "console.log(count)"), "greet.ts"),
        "rollup": Case(
            {"entry.js": "export const city = 'Oslo';\n"}, ("Oslo", "export", "city"), "batch.js"
        ),
        "browserify": Case(
            {
                "entry.js": "const city=require('./city');console.log(city);",
                "city.js": "module.exports='Oslo';",
            },
            ("Oslo", "console.log", "require"),
            "batch.js",
        ),
        "uglifycss": Case(
            {"theme.css": "/* theme */\np { padding: 4px; }\n"}, exact("p{padding:4px}")
        ),
        "juice": Case(
            html, matches(r'<p style="[^"]*color:\s*red[^"]*">Paper\s+maps</p>'), "styled.html"
        ),
        "@html-to/text-cli": Case(
            {}, exact("Paper maps"), stdin="<p>Paper <strong>maps</strong></p>"
        ),
        "strip-json-comments-cli": Case(
            {"draft.json": '// City\n{"name":"Oslo"}\n'}, json_is({"name": "Oslo"})
        ),
        "xml-js": Case(
            {"menu.xml": "<book><title>Bridges</title></book>"},
            json_is({"book": {"title": {"_text": "Bridges"}}}),
        ),
        "ts-json-schema-generator": Case(
            {"contract.ts": "export interface Book { title: string; pages: number; }\n"},
            ('"Book"', '"pages"', '"number"', '"title"', '"string"'),
        ),
        "json": Case({"menu.json": '{"dish":"ramen","cost":12}'}, exact("ramen")),
        "pretty-bytes-cli": Case({}, exact("1.34 kB")),
        "strip-indent-cli": Case(
            {}, lambda s, *_: s.rstrip("\n") == "alpha\n  beta", stdin="  alpha\n    beta\n"
        ),
        "html-minifier": Case(html, lambda s, *_: "<p>Paper maps</p>" in s and "omit" not in s),
        "asciidoctor": Case(
            {"chapter.adoc": "= Travel notes\n\nA *green* river.\n"},
            ("Travel notes", "<strong>green</strong>", "river"),
            "chapter.html",
        ),
        "sql-formatter": Case(
            {"query.sql": "SELECT id,name FROM items WHERE id=8;"},
            matches(r"SELECT\s+id,\s+name\s*\nFROM\s+items\s*\nWHERE\s+id\s*=\s*8;"),
        ),
        "@svgr/cli": Case({"icon.svg": ICON}, ("SvgIcon", "<svg", "<path", "export default")),
    }
