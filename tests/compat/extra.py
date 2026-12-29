"""Independent projects for development and regression checks."""

import json
import zipfile
from io import BytesIO

from cases import Case, archive_contains, exact, matches, pdf_text, signature
from heldout import clip


def odt():
    file = BytesIO()
    with zipfile.ZipFile(file, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        z.writestr(
            "META-INF/manifest.xml",
            """<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0">
        <manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.text"/>
        <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>
        </manifest:manifest>""",
        )
        z.writestr(
            "content.xml",
            """<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">
        <office:body><office:text><text:p>Winter road</text:p></office:text></office:body></office:document-content>""",
        )
    return file.getvalue()


def extra():
    md = {"page.md": "# North\n\n**Winter** 2026\n"}
    html = {"page.html": "<h1>North</h1><p><strong>Winter</strong> 2026</p>"}
    rst = "North\n=====\n\n**Winter** 2026\n"
    data = {"data.json": '{"city":"Tokyo","count":4}'}
    table = {"sales.csv": "item,qty\ntea,8\nmint,4\n"}
    vue = {"page.j2": "Visit {{ city }}", **data}
    return {
        "commonmark": Case(md, ("<h1>North</h1>", "<strong>Winter</strong>")),
        "markdownify": Case(html, ("North", "**Winter** 2026")),
        "mistune": Case(md, ("<h1>North</h1>", "<strong>Winter</strong>")),
        "readme-renderer": Case({"README.rst": rst}, ("North", "<strong>Winter</strong>")),
        "rst2pdf": Case({"page.rst": rst}, pdf_text, "page.pdf"),
        "rst2html5": Case({"page.rst": rst}, ("North", "<strong>Winter</strong>")),
        "rstfmt": Case(
            {"page.rst": "North\n==========\n\n\n\nWinter 2026\n"},
            exact("#######\n North\n#######\n\nWinter 2026"),
            "page.rst",
        ),
        "latex2mathml": Case({}, ("<math", "<msup>", "<mi>x</mi>", "<mn>2</mn>")),
        "htmlmin": Case(
            {"page.html": "<ol>   <li>  tea   and   mint  </li>  </ol>\n"},
            lambda s, *_: "tea and mint" in s and "   " not in s,
        ),
        "jsmin": Case({"demo.js": "// annotation\nvar x = 1 + 2;\n"}, exact("var x=1+2;")),
        "xmlschema": Case(
            {
                "schema.xsd": '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"><xs:element name="value" type="xs:int"/></xs:schema>',
                "demo.xml": "<value>42</value>",
            },
            lambda s, *_: json.loads(s) in (42, {"value": 42}),
            "demo.json",
        ),
        "xmldiff": Case(
            {
                "old.xml": "<shop><count>1</count></shop>",
                "new.xml": "<shop><count>42</count></shop>",
            },
            ("count", "42", "update"),
        ),
        "jsonpath-ng": Case({"books.json": '{"book":{"title":"Tundra"}}'}, ("Tundra",)),
        "csvtotable": Case(table, ("<table", "mint", "qty"), "sales.html"),
        "rows": Case(table, lambda s, *_: json.loads(s)[1]["item"] == "mint", "sales.json"),
        "sqlglot": Case({}, ("SELECT", "FROM", "sales", "\n")),
        "pyaml": Case(data, ("city: Tokyo", "count: 4")),
        "yamlfix": Case({"data.yaml": "list:   [1,2]\n"}, ("list:", "1, 2"), "data.yaml"),
        "toml-cli": Case({"data.toml": '[store]\ncity = "Osaka"\n'}, exact("Osaka")),
        "djhtml": Case(
            {"page.html": "<div>\n<p>Tokyo</p>\n</div>\n"},
            matches(r"\n +<p>Tokyo</p>"),
            "page.html",
            (0, 1),
        ),
        "jinja-cli": Case(vue, exact("Visit Tokyo")),
        "pystache": Case({"page.mustache": "Visit {{city}}", **data}, exact("Visit Tokyo")),
        "pydoclint": Case(
            {"demo.py": 'def greet(city):\n    """Say hello."""\n    print(city)\n'},
            ("DOC101", "greet"),
            codes=(1,),
        ),
        "pyink": Case({"demo.py": "x= 13+ 4\n"}, exact("x = 13 + 4"), "demo.py"),
        "usort": Case(
            {"demo.py": "import sys\nimport os\n"}, exact("import os\nimport sys"), "demo.py"
        ),
        "flynt": Case(
            {"demo.py": 'print("Hello {}".format(user))\n'},
            matches("print\\(f['\\\"]Hello \\{user\\}"),
            "demo.py",
            (0, 1),
        ),
        "pyan3": Case(
            {"demo.py": "def one():\n    return 1\n\ndef double():\n    return 2*one()\n"},
            ("digraph", "double", "one", "->"),
        ),
        "tryceratops": Case(
            {"demo.py": "try:\n    run()\nexcept Exception as err:\n    raise err\n"},
            ("TRY201",),
            codes=(1,),
        ),
        "future": Case({"demo.py": 'print "hello"\n'}, ('print("hello")',), "demo.py"),
        "ini2toml": Case({"demo.ini": "[station]\nname = Lake\n"}, ("[station]", "name", "Lake")),
        "pyproject-fmt": Case(
            {"pyproject.toml": '[project]\nname="Tea"\nversion="1.0.0"\n'},
            ("name =", "version ="),
            "pyproject.toml",
            (0, 1),
        ),
        "ansi2html": Case({}, ("<span", "Quiet", "</span>"), stdin="\x1b[31mQuiet\x1b[0m\n"),
        "doc8": Case(
            {"page.rst": "North\n=====\n\nExtra spaces   \n"}, ("D002", "page.rst"), codes=(1,)
        ),
        "srt-to-vtt": Case(
            {"demo.srt": "1\n00:00:01,000 --> 00:00:02,000\nAurora\n\n"},
            ("WEBVTT", "00:00:01.000", "Aurora"),
            "demo.vtt",
        ),
        "tinytag": Case({"tune.wav": clip()}, ("8000", "duration", "1.0")),
        "odfpy": Case({"doc.odt": odt()}, ("Winter road",)),
        "wordcloud": Case(
            {"note.txt": "river lake lake water blue forest green sun green green"},
            signature(b"\x89PNG\r\n\x1a\n"),
            "cloud.png",
        ),
        "titlecase": Case(
            {}, exact("The Long and Winding Road"), stdin="the long and winding road\n"
        ),
        "bump2version": Case(
            {"version.txt": "release 1.2.3\n"}, exact("release 1.2.4"), "version.txt"
        ),
        "deepdiff": Case(
            {"one.json": '{"cnt":3}', "two.json": '{"cnt":4}'},
            ("cnt", "values_changed", "old_value", "new_value"),
        ),
        "pint": Case({}, matches(r"1 kilometer\s*=\s*1[,.]?000(?:\.0+)?\s+(?:m|meter)\s*$")),
        "roman": Case({}, exact("XLII")),
        "yesqa": Case({"demo.py": "print(42)  # noqa\n"}, exact("print(42)"), "demo.py", (0, 1)),
        "jsonpointer": Case({"people.json": '{"team":["Elle","Jun"]}'}, matches(r'"?Jun"?')),
        "odfdo": Case(table, archive_contains("content.xml"), "sales.ods"),
        "nose2": Case(
            {
                "test_math.py": "import unittest\nclass Check(unittest.TestCase):\n    def test_six(self):\n        self.assertEqual(6*7,42)\n"
            },
            ("test_six", "Ran 1 test", "OK"),
        ),
        "dotenv-linter": Case(
            {"public.env": "CITY=Oslo\nCITY=Tokyo\n"}, ("CITY", "duplicate"), codes=(1,)
        ),
        "xmljson": Case(
            {"demo.xml": "<store><title>Pines</title></store>"},
            lambda s, *_: json.loads(s) == {"title": "Pines"},
        ),
        "csvtomd": Case(table, ("item", "qty", "---", "mint", "8")),
        "csvw": Case(table, ("item", "qty", "sales.csv")),
    }
