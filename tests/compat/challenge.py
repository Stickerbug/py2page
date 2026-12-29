"""Additional Python tasks selected before their first packaging attempt."""

import json
import zipfile
from io import BytesIO

from cases import Case, exact, matches
from fixtures import document
from heldout import notebook, stripped
from npm_challenge import ICON


def archive(files):
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, value in files.items():
            z.writestr(zipfile.ZipInfo(name), value)
    return buf.getvalue()


def wheel():
    prefix = "flower-1.2.dist-info/"
    parts = {
        "flower/__init__.py": '__version__ = "1.2"\n',
        prefix + "METADATA": "Metadata-Version: 2.1\nName: flower\nVersion: 1.2\n",
        prefix + "WHEEL": "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    parts[prefix + "RECORD"] = "".join(n + ",,\n" for n in [*parts, prefix + "RECORD"])
    return {"flower-1.2-py3-none-any.whl": archive(parts)}


def book():
    return archive(
        {
            "mimetype": "application/epub+zip",
            "META-INF/container.xml": '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
            "book.opf": '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Ocean</dc:title><dc:language>en</dc:language><dc:identifier id="id">urn:isbn:123</dc:identifier></metadata><manifest><item href="intro.xhtml" id="start" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="start"/></spine></package>',
            "intro.xhtml": '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Ocean</title></head><body><p>The quiet harbor.</p></body></html>',
        }
    )


def challenge():
    import xlwt

    stream = BytesIO()
    workbook = xlwt.Workbook()
    workbook.add_sheet("Ocean").write(0, 0, "Maps")
    workbook.save(stream)
    movie = {"movie.srt": "1\n00:00:01,000 --> 00:00:04,000\nQuiet harbor\n\n"}
    unused = {"module.py": "import math\n\nprint(42)\n"}
    spec = {"openapi": "3.0.3", "info": {"title": "Demo", "version": "1.0.0"}, "paths": {}}
    return {
        "cssutils": Case({"theme.css": "p{color:red}\n"}, matches(r"color:\s*red")),
        "rcssmin": Case({}, exact("p{color:red}"), stdin="/* header */ p { color: red; }"),
        "rjsmin": Case({}, exact("var x=42;"), stdin="// header\nvar x = 42;\n"),
        "sqlacodegen": Case(
            {"winter.sqlite": document("db")}, ("Table(", "winter", "Column(", "id")
        ),
        "cookiecutter": Case(
            {
                "template/cookiecutter.json": '{"city":"Oslo"}',
                "template/{{cookiecutter.city}}/note.txt": "Visit {{cookiecutter.city}}\n",
            },
            exact("Visit Oslo"),
            "Oslo/note.txt",
        ),
        "darglint2": Case(
            {"module.py": 'def double(num):\n    """Double a number."""\n    return num * 2\n'},
            ("DAR101", "num"),
            codes=(1,),
        ),
        "griffe": Case(
            {"module.py": "def double(num):\n    return num * 2\n"}, ('"double"', '"num"')
        ),
        "pylama": Case(
            unused, matches(r"(?i)module\.py.*(unused|never used|imported but unused)"), codes=(1,)
        ),
        "unimport": Case(unused, exact("print(42)"), "module.py"),
        "xenon": Case(
            {
                "module.py": "def total(x):\n"
                + "".join(f"    if x == {i}:\n        return x\n" for i in range(8))
                + "    return -1\n"
            },
            ("average complexity is ranked B",),
            codes=(1,),
        ),
        "nbqa": Case(
            {"report.ipynb": notebook().replace("print(23)", "print( 23 )")},
            lambda s, *_: "print(23)" in "".join(json.loads(s)["cells"][0]["source"]),
            "report.ipynb",
        ),
        "pkginfo": Case(wheel(), ("flower",)),
        "check-wheel-contents": Case(wheel(), ("flower-1.2-py3-none-any.whl", "OK")),
        "pysrt": Case(movie, ("00:00:03,000 --> 00:00:06,000", "Quiet harbor")),
        "ttconv": Case(movie, ("WEBVTT", "00:00:01.000", "Quiet harbor"), "movie.vtt"),
        "picosvg": Case(
            {
                "icon.svg": ICON.replace(
                    '<path d="M1 1h8v8H1Z"/>', '<rect x="1" y="1" width="8" height="8"/>'
                )
            },
            lambda s, *_: "<path" in s and "<rect" not in s and "16 16" in s,
        ),
        "epub2txt": Case({"story.epub": book()}, ("The quiet harbor.",), "story.txt"),
        "jieba": Case({"story.txt": "我爱北京天安门\n"}, ("北京/天安门",)),
        "zhconv": Case({}, exact("艺术与科学"), stdin="藝術與科學\n"),
        "ydiff": Case(
            {
                "change.diff": "--- a/note.txt\n+++ b/note.txt\n@@ -1 +1 @@\n-Old road\n+New bridge\n"
            },
            ("Old road", "New bridge"),
        ),
        "prance": Case({"spec.json": json.dumps(spec)}, matches(r"(?i)validates|valid!|valid\.")),
        "tldextract": Case({"suffixes.dat": "com\nuk\nco.uk\n"}, exact("store example co.uk")),
        "pyshacl": Case(
            {
                "rules.ttl": "@prefix sh: <http://www.w3.org/ns/shacl#> .\n<urn:Person> a sh:NodeShape ; sh:targetNode <urn:Amy> ; sh:property [ sh:path <urn:name> ; sh:minCount 1 ] .",
                "data.ttl": '<urn:Amy> <urn:city> "Paris" .',
            },
            ("Conforms: False", "urn:name", "urn:Amy"),
            codes=(1,),
        ),
        "json-schema-for-humans": Case(
            {
                "schema.json": '{"title":"Harbor","type":"object","properties":{"waves":{"type":"integer"}}}'
            },
            ("Harbor", "waves", "integer"),
            "schema.html",
        ),
        "nbdime": Case(
            {
                "before.ipynb": notebook(),
                "after.ipynb": notebook().replace("print(23)", "print(82)"),
            },
            ("print(23)", "print(82)"),
        ),
        "nb-clean": Case({"report.ipynb": notebook()}, stripped, "report.ipynb"),
        "rst2txt": Case(
            {"intro.rst": "Travel\n======\n\nA **quiet** harbor.\n"},
            exact("Travel\n^^^^^^\n\nA **quiet** harbor."),
        ),
        "html5print": Case(
            {},
            matches(r"<body>\s*\n +<p>Harbor</p>"),
            stdin="<html><body><p>Harbor</p></body></html>",
        ),
        "xlrd": Case({"demo.xls": stream.getvalue()}, ("Ocean",)),
        "icalendar": Case(
            {
                "events.ics": "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nSUMMARY:Park tour\r\nDTSTART:20260301T100000Z\r\nDTEND:20260301T110000Z\r\nUID:park-4\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
            },
            ("Park tour", "2026"),
        ),
    }
