"""A separate first-run evaluation. Change a fixture only with a recorded reason."""

import json
import re
import wave
from io import BytesIO

from cases import Case, exact, json_is, matches
from fixtures import document


def clip():
    buf = BytesIO()
    with wave.open(buf, "wb") as audio:
        audio.setparams((1, 2, 8000, 0, "NONE", ""))
        audio.writeframes(bytes(16000))
    return buf.getvalue()


def image_pdf(_, data, logs):
    from pypdf import PdfReader

    pdf = PdfReader(BytesIO(data))
    return len(pdf.pages) == 1 and any(im.image.size == (60, 40) for im in pdf.pages[0].images)


def notebook():
    return json.dumps(
        dict(
            nbformat=4,
            nbformat_minor=5,
            metadata={},
            cells=[
                dict(
                    cell_type="code",
                    execution_count=1,
                    id="plot",
                    metadata={},
                    source=["print(23)"],
                    outputs=[dict(name="stdout", output_type="stream", text="23\n")],
                )
            ],
        )
    )


def stripped(s, *_):
    cell = json.loads(s)["cells"][0]
    return (
        cell["outputs"] == []
        and cell["execution_count"] is None
        and "print(23)" in "".join(cell["source"])
    )


def heldout():
    md = {"note.md": "# Pines\n\nA **quiet** walk.\n\n## Route map\n"}
    py = {"app.py": "def double(n):\n    return n * 2\n"}
    schema = '{"type":"object","title":"Station","properties":{"station":{"type":"integer"}}}'
    return {
        "docutils": Case(
            {"page.rst": "Pines\n=====\n\nThe **quiet** trail.\n"},
            ("Pines", "<strong>quiet</strong>"),
            "page.html",
        ),
        "marko": Case(md, ("<h1>Pines</h1>", "<strong>quiet</strong>")),
        "mistletoe": Case(md, ("<h1>Pines</h1>", "<strong>quiet</strong>")),
        "md-toc": Case(md, ("[Pines](#pines)", "[Route map](#route-map)")),
        "pylatexenc": Case({"brief.tex": r"A \textbf{quiet} trail"}, exact("A quiet trail")),
        "cssbeautifier": Case(
            {"main.css": "h1{color:red;margin:0;}"},
            matches(r"h1 *\{\s*\n\s*color: red;\s*\n\s*margin: 0;"),
        ),
        "lesscpy": Case({"main.less": "@ink: #123456;\nh1 { color: @ink; }\n"}, ("h1", "#123456")),
        "xmlformatter": Case(
            {"catalog.xml": "<store><city>Paris</city></store>"},
            matches(r"<store>\s*\n\s*<city>Paris</city>"),
        ),
        "jsonschema": Case(
            {"album.json": '{"station":"Park"}', "schema.json": schema},
            ("Park", "integer"),
            codes=(1,),
        ),
        "jmespath": Case(
            {"catalog.json": '{"items":[{"title":"Lakes"},{"title":"Rivers"}]}'},
            json_is(["Lakes", "Rivers"]),
        ),
        "csv2md": Case(
            {"stock.csv": "product,qty\nOolong,3\n"}, ("product", "qty", "|", "---", "Oolong", "3")
        ),
        "xlsx2html": Case(
            {"sheet.xlsx": document("xlsx")}, ("<table", "试验,一", "beta"), "sheet.html"
        ),
        "csv-diff": Case(
            {"a.csv": "id,name\n1,Ken\n", "b.csv": "id,name\n1,Ada\n"},
            lambda s, *_: json.loads(s)["changed"][0]["changes"]["name"] == ["Ken", "Ada"],
        ),
        "shandy-sqlfmt": Case(
            {"query.sql": "select   a,b from sales where b=5\n"},
            matches(r"(?i)select a, b from sales where b = 5"),
            "query.sql",
        ),
        "yamale": Case(
            {"schema.yml": "year: int()\n", "config.yml": "year: 'park'\n"},
            ("year", "park", "int"),
            codes=(1,),
        ),
        "yamlpath": Case({"shop.yaml": "store:\n  name: Pine\n"}, exact("Pine")),
        "hjson": Case({"inventory.hjson": "{\n  // stock\n  qty: 42\n}\n"}, json_is({"qty": 42})),
        "chevron": Case(
            {"data.json": '{"name":"Lena"}', "body.mustache": "Hello {{name}}!"},
            exact("Hello Lena!"),
        ),
        "python-dotenv": Case({"public.env": "CITY=Lyon\n"}, json_is({"CITY": "Lyon"})),
        "pre-commit-hooks": Case(
            {"notes.txt": "Line\n\n\n"}, lambda s, *_: s == "Line\n", "notes.txt", (1,)
        ),
        "interrogate": Case(py, ("app.py", "0%", "FAILED"), codes=(1,)),
        "add-trailing-comma": Case(
            {"app.py": "values = [\n    1,\n    2\n]\n"}, ("    2,\n]",), "app.py", (1,)
        ),
        "reorder-python-imports": Case(
            {"app.py": "import sys, os\n"}, exact("import os\nimport sys"), "app.py", (1,)
        ),
        "python-minifier": Case(
            {"app.py": "# remove me\nprint( 6 + 7 )\n"}, matches(r"^print\((?:6\+7|13)\)\s*$")
        ),
        "vermin": Case(
            {"app.py": 'print(f"Hello {name}")\n'}, ("Minimum required versions", "3.6")
        ),
        "astpretty": Case(py, ("FunctionDef", "double", "Mult")),
        "blacken-docs": Case(
            {"tutorial.md": "Try this\n\n'''python\nx=1+2\n'''\n".replace("'''", chr(96) * 3)},
            ("x = 1 + 2", "Try this"),
            "tutorial.md",
            (1,),
        ),
        "nbstripout": Case({"demo.ipynb": notebook()}, stripped, "demo.ipynb"),
        "validate-pyproject": Case(
            {"pyproject.toml": '[project]\nname = 42\nversion = "0.1"\n'},
            lambda text, _, log: (
                "Invalid file: pyproject.toml" in text
                and "project.name" in log
                and "must be string" in log
            ),
            codes=(1,),
        ),
        "tox-ini-fmt": Case(
            {"tox.ini": "[tox]\nenvlist=py311,py312\n"},
            ("py311", "py312", "env_list ="),
            "tox.ini",
            (1,),
        ),
        "termgraph": Case({"stats.dat": "Olive,1\nLemon,3\n"}, ("Olive", "Lemon", "1", "3")),
        "cowsay": Case({}, ("Aurora", "\\", "^")),
        "asciidoc": Case(
            {"manual.adoc": "= Pines\n\nA *quiet* walk.\n"},
            ("Pines", "<strong>quiet</strong>"),
            "manual.html",
        ),
        "mutagen": Case({"tune.wav": clip()}, ("8000 Hz", "1.00 seconds", "audio/wav")),
        "img2pdf": Case({"shot.jpg": document("jpg")}, image_pdf, "photo.pdf"),
        "num2words": Case({}, exact("forty-two")),
        "opencc-python-reimplemented": Case(
            {"simplified.txt": "汉语转换测试"}, exact("漢語轉換測試"), "traditional.txt"
        ),
        "faker": Case({}, lambda s, *_: len(re.findall(r"(?m)^[\w+.-]+@[\w.-]+\.[a-z]+$", s)) == 3),
        "semver": Case({}, exact("1.5.0")),
        "icdiff": Case(
            {"left.txt": "apple\n", "right.txt": "orange\n"}, ("apple", "orange"), codes=(0, 1)
        ),
        "ansible-core": Case(
            {"servers.ini": "[lab]\nnode17\n"},
            lambda s, *_: json.loads(s)["lab"]["hosts"] == ["node17"],
        ),
        "rdflib": Case(
            {"demo.ttl": '@prefix s: <https://example.org/> .\ns:park s:city "Oslo" .\n'},
            ('<https://example.org/park> <https://example.org/city> "Oslo"',),
        ),
        "mercantile": Case(
            {},
            lambda s, *_: (
                len(json.loads(s)) == 3 and all(isinstance(n, int) for n in json.loads(s))
            ),
        ),
        "jsonschema2md": Case(
            {"schema.json": schema}, ("Station", "station", "integer"), "docs.md"
        ),
        "lizard": Case(py, ("double", "app.py", "CCN")),
        "glom": Case({}, matches('^"?Seoul"?\\s*$')),
        "pygount": Case(py, ("Python", "1", "2")),
        "hy": Case({"demo.hy": "(print (* 7 6))\n"}, exact("42")),
        "sphinx-lint": Case(
            {"page.rst": "Title\n=====\n\nTrailing spaces.   \n"},
            ("page.rst", "trailing"),
            codes=(1,),
        ),
        "j2cli": Case(
            {"page.j2": "Welcome {{user}}!", "data.json": '{"user":"Maya"}'}, exact("Welcome Maya!")
        ),
        "tqdm": Case({}, exact("Oslo\nParis"), stdin="Oslo\nParis\n"),
        "openapi-spec-validator": Case(
            {"api.yaml": "openapi: 3.0.0\ninfo:\n  title: Weather\n  version: '1'\npaths: {}\n"},
            ("OK",),
        ),
    }
