"""Check the Python project path, folder replacement, module invocation and raw file descriptors."""

import csv
import hashlib
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from browser import BUILD, EXAMPLES, download
from playwright.sync_api import expect, sync_playwright
from task_browser import build

from py2page.verify import downloads


def run(page):
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for(timeout=95000)
    assert page.locator("#save").is_visible(), page.locator("#log").text_content()
    return download(page)


def typescript_compiler(page, tmp):
    """Hashes from the same npm release of tsc for Linux x64, not from the browser."""
    source = tmp / "demo.ts"
    source.write_text("const answer: number = 42;\n", encoding="utf8")
    path, spec = build(
        "tsc-test",
        "build",
        "--tool",
        "tsc",
        "-e",
        "tsc --target es2022 demo.ts",
        "-e",
        "tsc --target es2022 --declaration --sourceMap demo.ts",
        "-s",
        source,
        "--compact",
        "--more-options",
        "--language",
        "zh",
    )
    assert spec["engine"]["version"] == "7.1.2"
    assert [t["title"] for t in spec["tasks"]] == ["标准", "类型声明"]
    page.goto(path.as_uri())
    assert run(page) == ("demo.js", b'"use strict";\nconst answer = 42;\n')
    page.get_by_role("tab").nth(1).click()
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for(timeout=95000)
    expected = {
        "demo.d.ts": "f6a9745f3e361959ca9f2efabd3ce00303190ae6bb9affe2f439666fb6377598",
        "demo.js": "eab325816f9647568dfc6c808e94f74a74e2ff36b99bbaa71119dec10d559d82",
        "demo.js.map": "517c980ea0d7cf52f0ab6c95b40f3b070186098df40d9183e8bea7c0a8f599cd",
    }
    data = downloads(page, list(expected))
    assert {k: hashlib.sha256(v).hexdigest() for k, v in data.items()} == expected

    page.get_by_role("tab").first.click()
    page.locator('select[name="--target"]').select_option("es2018")
    sample = page.locator('#form input[type="file"]').first
    sample.set_input_files(
        {
            "name": "other.ts",
            "mimeType": "text/plain",
            "buffer": b"const price = (x?: number) => x ?? 5;",
        }
    )
    expect(page.locator(".drop strong")).to_have_text("other.ts")
    _, compiled = run(page)
    assert b"price" in compiled and b"??" not in compiled and b"answer" not in compiled
    sample.set_input_files(
        {"name": "bad.ts", "mimeType": "text/plain", "buffer": b'const price: number = "price";'}
    )
    expect(page.locator(".drop strong")).to_have_text("bad.ts")
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for(timeout=95000)
    rc, names = page.evaluate("[currentResult.rc, currentResult.files.map(f => f.name)]")
    assert rc == 2 and set(names) == {"demo.js", "output.txt"}, (rc, names)
    failed = downloads(page, names)
    assert b"TS2322" in failed["output.txt"] and b"price" in failed["demo.js"]
    print("PASS tsc compiler, native equality, multiple emit files, target and type diagnostics")


def wasi_commands(page, tmp):
    source = tmp / "market list.csv"
    source.write_text('Fruit,Quantity\n"Pear, Anjou",15\nKiwi,42\n', encoding="utf8")
    path, spec = build("table", "build", "--tool", "csvtotable", "-s", source, "--compact")
    assert spec["engine"]["version"] == "3.2.0"
    page.goto(path.as_uri())
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for(timeout=95000)
    assert page.locator("#zip").is_visible(), page.locator("#log").text_content()
    expect(page.locator("#canvas tr")).to_have_count(3)
    expect(page.locator("#canvas td")).to_have_text(["Pear, Anjou", "15", "Kiwi", "42"])
    expect(page.locator("#canvas")).not_to_contain_text("Gruvbox")
    assert page.evaluate("""() => {
        const text = '<img src="x" onerror="alert(1)">';
        const data = '<script type="application/json">' +
          JSON.stringify({columns:["a"],data:[[text]]}) + '</script>';
        const html = '<h1>Rows</h1><table></table>';
        const view = documentView(html + data);
        return !view.querySelector("img,script") && view.querySelector("td").textContent === text &&
          !documentView(html + data + data).querySelector("td") &&
          !documentView(html + data.replace('"a"', '"a","b"')).querySelector("td") &&
          typeof notebookView === "undefined";
    }""")
    data = downloads(page, ["table.html", "output.txt"])
    # Only this test's own synthetic table is opened. The app treats downloaded
    # active content as data and never executes it inside its UI.
    table = tmp / "table.html"
    table.write_bytes(data["table.html"])
    page.goto(table.as_uri())
    rows = page.locator("table tbody tr")
    expect(rows).to_have_count(2)
    expect(page.locator("tbody")).to_contain_text("Pear, Anjou")
    page.get_by_placeholder("Search all columns").fill("Kiwi")
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text("42")

    path, spec = build("cleaner", "build", "--tool", "nb-clean", "--more-options", "--compact")
    assert spec["engine"]["version"] == "6.0.0"
    page.goto(path.as_uri())
    cell = dict(
        cell_type="code",
        execution_count=1,
        id="sum",
        metadata={},
        source=["print(3 + 4)"],
        outputs=[dict(name="stdout", output_type="stream", text="7\n")],
    )
    book = dict(nbformat=4, nbformat_minor=5, metadata={}, cells=[cell])
    page.locator("#form input[type=file]").set_input_files(
        {
            "name": "lab.ipynb",
            "mimeType": "application/x-ipynb+json",
            "buffer": json.dumps(book).encode(),
        }
    )
    expect(page.locator("#canvas .cell-count")).to_have_text("[1]")
    expect(page.locator("#canvas .cell-result")).to_have_text("7")
    name, data = run(page)
    expect(page.locator("#canvas .cell-code pre")).to_have_text("print(3 + 4)")
    expect(page.locator("#canvas .cell-result")).to_have_count(0)
    expect(page.locator("#canvas .book-info")).to_contain_text("0 outputs")
    page.locator("#raw").click()
    expect(page.locator("#canvas .code")).to_contain_text('"execution_count": null')
    page.locator("#raw").click()
    assert name == "lab.ipynb", name
    cleaned = json.loads(data)["cells"][0]
    assert not cleaned["outputs"] and cleaned["execution_count"] is None
    assert "".join(cleaned["source"]) == "print(3 + 4)"
    page.locator('[name="--preserve-cell-outputs"]').evaluate("el => el.click()")
    cell2 = json.loads(run(page)[1])["cells"][0]
    assert "".join(cell2["outputs"][0]["text"]) == "7\n"
    assert cell2["execution_count"] is None
    expect(page.locator("#canvas .cell-count")).to_have_text("[ ]")
    expect(page.locator("#canvas .cell-result")).to_have_text("7")
    assert page.evaluate("""() => {
        const cell = {cell_type:"code",source:"<script>x</script>",
          outputs:[{data:{"text/html":"<img src='x'>"}}]};
        const view = notebookView(JSON.stringify({nbformat:4, cells:Array(40).fill(cell)}));
        return !view.querySelector("img,script") && view.querySelectorAll("section").length === 32 &&
          view.textContent.includes("Partial preview") && !notebookView("bad data");
    }""")
    print("PASS WASI commands, offline table search, notebook cleanup and rerun")


def vector_graphics(page, tmp):
    source = tmp / "print.svg"
    source.write_text("""<svg xmlns="http://www.w3.org/2000/svg" width="120" height="56">
    <defs><linearGradient id="sky"><stop offset="0" stop-color="red"/>
    <stop offset="1" stop-color="blue"/></linearGradient></defs>
    <rect x="4" width="112" height="20" fill="url(#sky)"/>
    <text x="4" y="46" font-size="22" fill="#231d28">Field</text></svg>""")
    path, spec = build(
        "drawing",
        "build",
        "--package",
        "cairosvg==2.9.1",
        "-e",
        "cairosvg print.svg -o print.png",
        "-s",
        source,
        "--compact",
    )
    assert spec["libraries"][0]["file"] == "libcairo.so.2"
    page.goto(path.as_uri())
    name, data = run(page)
    assert name == "print.png" and data.startswith(b"\x89PNG")
    # A missing Pixman constructor can produce a valid but completely blank PNG.
    result = page.evaluate(
        """async bytes => {
      const image = await createImageBitmap(new Blob([new Uint8Array(bytes)], {type:"image/png"}));
      const ctx = new OffscreenCanvas(image.width,image.height).getContext("2d");
      ctx.drawImage(image,0,0);
      const rgba=x=>Array.from(ctx.getImageData(x,9,1,1).data);
      const text=ctx.getImageData(0,25,120,31).data.filter((v,i)=>i%4===3 && v>128);
      return [image.width,image.height,rgba(1),rgba(8),rgba(112),text.length];
    }""",
        list(data),
    )
    w, h, clear, left, right, ink = result
    assert (w, h) == (120, 56) and clear[3] == 0
    assert left[0] > 230 and left[2] < 25 and right[2] > 230 and right[0] < 25, result
    assert 12 < ink < 800, result
    page.locator("input[type=file]").set_input_files(
        {"name": "bad.svg", "mimeType": "image/svg+xml", "buffer": b"<svg><g></svg>"}
    )
    page.locator("#run").click()
    page.locator("#message:visible").wait_for()
    assert "mismatched tag" in page.locator("#log").text_content()
    assert page.locator("#save").is_hidden()
    page.locator("#reset").click()
    assert run(page) == (name, data)
    print("PASS CairoSVG shared library, PNG gradient, transparency, text, invalid input and reset")


def print_documents(page, tmp):
    """Check downloaded PDF text and embedded fonts after input replacement."""
    from pypdf import PdfReader

    source = tmp / "article.html"
    source.write_text(
        '<!doctype html><meta charset="UTF-8"><h1>Winter</h1><b>试验 2026</b>'
        '<p style="letter-spacing:.6pt">Field notes <strong>2026</strong></p>'
        '<p style="break-before:page">L’été à Montréal</p>',
        encoding="utf8",
    )
    path, spec = build(
        "paged",
        "build",
        "--package",
        "weasyprint==70.0",
        "-e",
        "weasyprint article.html article.pdf",
        "-s",
        source,
        "--compact",
        "--fast-start",
    )
    assert len(spec["libraries"]) == 4
    page.goto(path.as_uri())
    name, pdf = run(page)
    assert name == "article.pdf" and spec["pdfPreview"]
    counter = page.locator(".pdf-bar span")
    expect(counter).to_have_text("1 / 2", timeout=18000)
    canvas = page.locator(".pdf-sheet canvas")
    # A non-blank raster, never an embed or navigable PDF document.
    assert canvas.evaluate("""el => {
      const data = el.getContext('2d').getImageData(0, 0, el.width, el.height).data;
      return data.some((v,i) => !(i % 4) && v < 160);
    }""")
    assert page.locator("#canvas iframe, #canvas embed, #canvas object").count() == 0
    page.get_by_label("Next page", exact=True).click()
    expect(counter).to_have_text("2 / 2")
    expect(page.get_by_label("Next page", exact=True)).to_be_disabled()
    page.get_by_text("Fit width", exact=True).click()
    assert page.locator(".pdf-sheet.wide").count() == 1
    page.get_by_label("Previous page", exact=True).click()
    expect(counter).to_have_text("1 / 2")
    pages = PdfReader(io.BytesIO(pdf)).pages
    assert len(pages) == 2
    title = pages[0].extract_text()
    assert "Winter" in title and "试验 2026" in title, title
    assert "Fieldnotes2026" in "".join(title.split()), title
    assert "L’été à Montréal" in pages[1].extract_text()
    fonts = pages[0]["/Resources"]["/Font"]
    assert any("Droid-Sans" in f.get("/BaseFont", "") for f in fonts.values())
    assert ".notdef" not in page.locator("#log").text_content()
    page.locator("input[type=file]").set_input_files(
        {"name": "article.html", "mimeType": "text/html", "buffer": b"<h1>August in Lima</h1>"}
    )
    name, pdf = run(page)
    pages = PdfReader(io.BytesIO(pdf)).pages
    assert len(pages) == 1 and pages[0].extract_text().strip() == "August in Lima"
    expect(counter).to_have_text("1 / 1", timeout=18000)
    print("PASS PDF preview, pagination, Latin and CJK glyphs, styles, input replacement")


def onnx_runtime(page, tmp):
    # Tiny, self-authored ONNX IR9/opset18 graph, no data files or downloaded model.
    # Inputs x,y float32[n,2]. Outputs x+y and (x+y)*y, checked with native ORT 1.32.0.
    script = tmp / "inference.py"
    script.write_text("""import base64, json
import numpy as np
import onnxruntime as ort
model=base64.b64decode('CAk6mgEKEAoBeAoBeRIDc3VtIgNBZGQKFQoDc3VtCgF5EgZzY2FsZWQiA011bBIQcm93LWNhbGN1bGF0aW9uc1oUCgF4Eg8KDQgBEgkKAxIBbgoCCAJaFAoBeRIPCg0IARIJCgMSAW4KAggCYhYKA3N1bRIPCg0IARIJCgMSAW4KAggCYhkKBnNjYWxlZBIPCg0IARIJCgMSAW4KAggCQgQKABAS')
s=ort.InferenceSession(model,providers=['CPUExecutionProvider'])
assert [(a.name,a.shape,a.type) for a in s.get_inputs()]==[('x',['n',2],'tensor(float)'),('y',['n',2],'tensor(float)')]
assert [v.name for v in s.get_outputs()]==['sum','scaled']
inputs={'x':np.array([[2,3],[7,-5]],dtype='float32'),'y':[[3,4],[-1,1.5]]}
both=s.run(None,inputs)
assert np.array_equal(s.run(['scaled'],inputs)[0],both[1])
try:s.run(None,dict(inputs,x=np.array([[1,2]],dtype='int32')))
except TypeError:pass
else:raise ValueError("Invalid dtype was accepted")
s.close()
print(json.dumps([v.tolist() for v in both]))
""")
    path, spec = build(
        "onnx-runtime", "build", script, "--onnx-runtime", "-e", "python inference.py", "--compact"
    )
    assert spec["onnxRuntime"] == "1.31.1" and len(spec["libraries"]) == 2
    page.goto(path.as_uri())
    actual = json.loads(run(page)[1])
    assert actual == [[[5.0, 7.0], [6.0, -3.5]], [[15.0, 28.0], [-6.0, -5.25]]], actual
    print("PASS ONNX Runtime Web vs native numeric predictions, repeated session and dtype checks")


def notebook_kernel(page, tmp):
    def notebook(*cells, language="python"):
        return json.dumps(
            {
                "nbformat": 4,
                "nbformat_minor": 5,
                "metadata": {
                    "kernelspec": {
                        "language": language,
                        "name": language + "3",
                        "display_name": language,
                    }
                },
                "cells": [
                    {
                        "id": f"cell-{i}",
                        "cell_type": "code",
                        "metadata": {},
                        "outputs": [],
                        "execution_count": None,
                        "source": [code],
                    }
                    for i, code in enumerate(cells)
                ],
            }
        )

    source = tmp / "table.ipynb"
    source.write_text(
        notebook(
            'value=9; print("café")',
            "import asyncio; await asyncio.sleep(0); value * 5",
            'from IPython.display import display, Markdown; display(Markdown("**Peaches**"))',
            'print("again",value+3)',
        ),
        encoding="utf8",
    )
    path, spec = build(
        "notebook",
        "build",
        "--package",
        "nbclient==0.11.0",
        "--notebook-kernel",
        "-e",
        "jupyter-execute --inplace table.ipynb",
        "-s",
        source,
        "--compact",
        "--fast-start",
    )
    assert spec["notebookKernel"] and spec["taskOnly"]
    page.goto(path.as_uri())
    assert page.locator("#code-warning").is_visible()
    name, data = run(page)
    assert name == "table.ipynb"
    cells = json.loads(data)["cells"]
    assert [c["execution_count"] for c in cells] == [1, 2, 3, 4]
    a, b, c, d = (cell["outputs"] for cell in cells)
    assert "".join(a[0]["text"]).strip() == "café", a
    assert b[0]["output_type"] == "execute_result" and b[0]["data"]["text/plain"] == ["45"], b
    assert c[0]["output_type"] == "display_data" and c[0]["data"]["text/markdown"] == [
        "**Peaches**"
    ], c
    assert "".join(d[0]["text"]).strip() == "again 12", d

    for body, message in [
        (notebook("value * 2"), "NameError"),
        (notebook('print("ignore")', language="julia"), "Only Python notebooks"),
    ]:
        page.locator("input[type=file]").set_input_files(
            {"name": "other.ipynb", "mimeType": "application/x-ipynb+json", "buffer": body.encode()}
        )
        page.locator("#run").click()
        page.locator("#message:visible").wait_for(timeout=70000)
        assert message in page.locator("#log").text_content(), page.locator("#log").text_content()[
            -1200:
        ]
        assert not page.locator("#save").is_visible()
    print(
        "PASS IPython cells, top-level await, displays, worker isolation and unsupported kernel rejection"
    )


def html_documents(page, tmp):
    source = tmp / "article.html"
    source.write_text(
        "<article><h1>Street markets</h1><p>July: <b>桃</b> &amp; plums.</p></article>",
        encoding="utf8",
    )
    path, spec = build(
        "html-documents",
        "build",
        "--package",
        "turbohtml==1.18.2",
        "-e",
        "turbohtml to-markdown article.html -o article.md",
        "-e",
        "turbohtml to-text article.html -o article.txt",
        "-s",
        source,
        "--compact",
    )
    assert any(w["name"] == "turbohtml" and w.get("browserPort") for w in spec["packages"])
    page.goto(path.as_uri())
    name, data = run(page)
    text = data.decode()
    assert name == "article.md" and "# Street markets" in text and "<strong>桃</strong>" in text, (
        text
    )
    page.get_by_role("tab").last.click()
    name, data = run(page)
    text = data.decode()
    assert name == "article.txt" and "July: 桃 & plums." in text and "**" not in text, text
    print("PASS original turbohtml CLI, HTML to Unicode Markdown and plain text")


def archive_tools(page, tmp):
    code = tmp / "compress.py"
    code.write_text("""from pathlib import Path
import brotli, pyppmd, py7zr
raw=Path("data.bin").read_bytes()
assert brotli.decompress(brotli.compress(raw))==raw
try:
    pyppmd.Ppmd7Decoder(6,1<<20).decode(b"hello",10)
except NotImplementedError as error:
    assert "native threads" in str(error)
else:
    raise AssertionError("PPMd stream decoding unsupported")
with py7zr.SevenZipFile("bundle.7z","w") as z:
    z.write("data.bin","parts/data.bin")
with py7zr.SevenZipFile("bundle.7z","r") as z:
    z.extractall("readback")
p=Path("readback/parts/data.bin")
assert p.read_bytes()==raw
p.unlink()
""")
    data = tmp / "data.bin"
    data.write_bytes(bytes(range(256)) * 100)
    path, spec = build(
        "archive-roundtrip",
        "build",
        code,
        "--with",
        "py7zr==1.1.5",
        "-e",
        "python compress.py data.bin",
        "-s",
        data,
        "--task-only",
        "--compact",
    )
    assert {"pyppmd", "pybcj", "brotli", "inflate64"} <= {
        p["name"] for p in spec["packages"] if p.get("browserPort")
    }
    page.goto(path.as_uri())
    name, archive = run(page)
    assert (
        name == "bundle.7z"
        and archive.startswith(b"7z\xbc\xaf")
        and len(archive) < len(data.read_bytes())
    )
    print("PASS 7z binary round trip, Brotli and explicit unsupported PPMd decoding")


def inferred_options(page, tmp):
    """Saved help and static usage text must affect real downloads."""
    path, spec = build(
        "words",
        "build",
        "--package",
        "num2words==0.5.14",
        "-e",
        "num2words 42",
        "--more-options",
        "--compact",
    )
    assert {f["key"] for f in spec["fields"]} >= {"--lang", "number"}
    page.goto(path.as_uri())
    assert run(page)[1].strip() == b"forty-two"
    page.locator("#advanced > summary").click()
    page.locator('[name="--lang"]').fill("fr")
    assert run(page)[1].strip() == b"quarante-deux"

    script = tmp / "basket.py"
    script.write_text(
        "import argparse\np=argparse.ArgumentParser()\n"
        "p.add_argument('fruit')\n"
        "p.add_argument('--'+''.join(['co','unt']), type=int, default=1)\n"
        "args=p.parse_args()\nprint(' '.join([args.fruit]*args.count))\n"
    )
    help_file = tmp / "usage.txt"
    help_file.write_text("Options:\n  --count INT  How many pieces of fruit\n")
    path, spec = build(
        "basket",
        "build",
        script,
        "-e",
        "basket.py pear",
        "--help-file",
        help_file,
        "--more-options",
        "--compact",
    )
    assert any(f["kind"] == "number" and f["key"] == "--count" for f in spec["fields"])
    page.goto(path.as_uri())
    page.locator("#advanced > summary").click()
    page.locator('[name="--count"]').fill("3")
    assert run(page)[1] == b"pear pear pear\n"
    print("PASS literal docopt help and supplementary options on a dynamic Python CLI")


def markdown_command(page, tmp):
    """Fastcore dispatches on the top-level console frame and uses real Rust extensions."""
    note = tmp / "chapter.md"
    note.write_text("# A notebook\n\n## Fruit prices\n\n* Blueberry\n* Pear\n")
    path, spec = build(
        "markdown-command",
        "build",
        "--package",
        "mdhtml==0.2.5",
        "--bin",
        "md2html",
        "-e",
        "md2html chapter.md --out report.html --hl off --toc",
        "-s",
        note,
        "--more-options",
        "--compact",
    )
    assert spec["entry"]["kind"] == "console"
    options = {item["key"]: item for item in spec["fields"]}
    assert options["--hl"]["choices"] == ["spans", "api", "off"]
    assert options["--fragment"]["advanced"] and options["--no-auto-ids"]["advanced"]
    page.goto(path.as_uri())
    expect(page.locator('select[name="--hl"]')).to_have_value("off")
    name, data = run(page)
    assert name == "report.html" and b"Blueberry" in data and b"Fruit prices" in data
    page.locator(
        'input[type=file][name="file"], #form input[type=file]:not([multiple])'
    ).first.set_input_files(
        {"name": "new.md", "mimeType": "text/markdown", "buffer": b"# Garden\n\nPear tree"}
    )
    expect(page.locator(".drop strong")).to_have_text("new.md")
    page.locator("#advanced > summary").click()
    page.locator('[name="--fragment"]').check()
    _, new = run(page)
    assert b"Pear tree" in new and b"Blueberry" not in new
    assert b"<html" in data.lower() and b"<html" not in new.lower()
    print("PASS packaged Markdown command, console frame, inferred options and file replacement")


def native_ports(page, tmp):
    """One real task per ABI in the same interpreter, including a repeat."""
    script = tmp / "graphics.py"
    script.write_text("""import sass, pathops, zlib, zopfli.zlib, zopfli.png, struct, binascii, re2
match = re2.search(r'(?P<fruit>[梨桃]+) ([0-9]+)', '北方 🍊 梨桃 76')
assert match['fruit'] == '梨桃' and match[2] == '76' and match.span(1) == (5,7)
try:
    re2.compile('[unclosed')
except re2.error:
    pass
else:
    raise AssertionError("malformed regex parsed")
try:
    sass.compile(string='div { color:')
except sass.CompileError:
    pass
else:
    raise AssertionError("malformed Sass parsed")
css = sass.compile(string='$s: 3px; .stem { width: 4 * $s; }', output_style='compressed')
assert css.strip()=='.stem{width:12px}', css
def square(x):
    p = pathops.Path()
    p.moveTo(x, 0)
    p.lineTo(x+10, 0)
    p.lineTo(x+10, 10)
    p.lineTo(x, 10)
    p.close()
    return p
a,b = square(0), square(7)
assert pathops.op(a,b,pathops.PathOp.INTERSECTION).area == 30
assert pathops.op(a,b,pathops.PathOp.UNION).area == 170
assert zlib.decompress(zopfli.zlib.compress(css.encode())).decode() == css
def chunk(key,b):
    return struct.pack('>I',len(b))+key+b+struct.pack('>I',binascii.crc32(key+b))
png = (bytes.fromhex('89504e470d0a1a0a')+
       chunk(b'IHDR',struct.pack('>IIBBBBB',40,40,8,2,0,0,0))+
       chunk(b'IDAT',zlib.compress((bytes(1)+b'RGB'*40)*40,0))+chunk(b'IEND',b''))
optimized = zopfli.png.optimize(png)
assert optimized.startswith(png[:16]) and len(optimized) < len(png)//2
open('card.png','wb').write(optimized)
""")
    path, spec = build(
        "ports",
        "build",
        script,
        "--with",
        "libsass==0.23.0",
        "--with",
        "skia-pathops==0.9.2",
        "--with",
        "zopfli==0.4.3",
        "--with",
        "google-re2==1.1.20261208",
        "--compact",
    )
    assert {d["name"] for d in spec["packages"] if d.get("browserPort")} == {
        "libsass",
        "skia-pathops",
        "zopfli",
        "google-re2",
    }
    page.goto(path.as_uri())
    name, data = run(page)
    assert name == "card.png"
    assert page.evaluate(
        """async bytes=>{
        const image = await createImageBitmap(new Blob([new Uint8Array(bytes)],{type:"image/png"}));
        const ctx = new OffscreenCanvas(40,40).getContext("2d");
        ctx.drawImage(image,0,0);
        return Array.from(ctx.getImageData(39,39,1,1).data);
    }""",
        list(data),
    ) == [82, 71, 66, 255]
    assert run(page) == (name, data)
    print(
        "PASS RE2 Unicode, Sass diagnostics, pathops union and intersection, zlib round trip and PNG pixels"
    )


def browser_wheel(page, tmp):
    """A locally supplied extension must select its exact ABI, even off the default target."""
    from py2page.packages import fetch, runtime
    from py2page.runtimes import RUNTIMES

    target = RUNTIMES["3.13"]
    entry = json.loads(runtime(target)["pyodide-lock.json"])["packages"]["ujson"]
    wheel = tmp / entry["file_name"]
    wheel.write_bytes(fetch(target.cdn + entry["file_name"], entry["sha256"]))
    script = tmp / "local_json.py"
    script.write_text("""import ujson
assert ujson.__file__.startswith('/pkgs/') and ujson.__file__.endswith('.so')
print(ujson.dumps({"total":sum(ujson.loads("[9, 16, 25]"))}))
""")
    path, spec = build("local-wheel", "build", script, "--wheel", wheel, "--compact")
    assert spec["python"] == target.python
    package = next(p for p in spec["packages"] if p["name"] == "ujson")
    assert (
        not package["builtin"]
        and package["sha256"] == entry["sha256"]
        and str(tmp) not in str(package)
    )
    page.goto(path.as_uri())
    assert run(page) == ("output.txt", b'{"total":50}\n')
    print("PASS local binary wheel, automatic ABI, import and real JSON conversion")


def script_imports(page, tmp):
    package = tmp / "pricing"
    package.mkdir()
    main = tmp / "price.py"
    main.write_text("from pricing.cli import main\nmain()\n")
    (package / "__init__.py").write_text("")
    (package / "cli.py").write_text("""from argparse import ArgumentParser
from .formula import total

def main():
    parser = ArgumentParser()
    parser.add_argument('--units', type=int, default=4)
    print(total(parser.parse_args().units))
""")
    (package / "formula.py").write_text("""from pathlib import Path

def total(units):
    return int(Path(__file__).with_name('price.txt').read_text()) * units
""")
    price = package / "price.txt"
    price.write_text("7")
    (package / "unrelated.py").write_text("raise AssertionError('not in the import graph')")
    path, spec = build("sibling-imports", "build", main, "--include", price, "--compact")
    assert spec["localImports"] == ["pricing/__init__.py", "pricing/cli.py", "pricing/formula.py"]
    page.goto(path.as_uri())
    assert run(page) == ("output.txt", b"28\n")
    page.locator('[name="--units"]').fill("6")
    assert run(page) == ("output.txt", b"42\n")
    print("PASS script → package → relative import, resource and inferred argument")


def inferred_apps(page):
    path, spec = build(
        "restock",
        "build",
        EXAMPLES / "restock.py",
        "-s",
        EXAMPLES / "commands" / "store.yaml",
        "--fast-start",
        "--timeout",
        "120",
    )
    assert spec["inferredDependencies"] == {"yaml": "pyyaml"}
    page.goto(path.as_uri())
    page.locator('[name="--threshold"]').fill("8")
    name, data = run(page)
    assert name == "restock.csv"
    assert list(csv.reader(io.StringIO(data.decode())))[1:] == [["Canvas bag", "Travel", "7", "1"]]

    # Build an unannotated script without a sample, requirements file or form overrides.
    path, spec = build(
        "thumbnail",
        "build",
        EXAMPLES / "thumbnail.py",
        "--fast-start",
        "--timeout",
        "120",
    )
    assert spec["inferredDependencies"] == {"PIL": "pillow"}
    page.goto(path.as_uri())
    page.locator("#form input[type=file]").set_input_files(BUILD / "folder-report-1300.png")
    page.get_by_text("folder-report-1300.png", exact=True).first.wait_for()
    page.locator('[name="--size"]').fill("150")
    page.locator('[name="--format"]').select_option("PNG")
    name, data = run(page)
    assert name == "thumbnail.png" and data.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = struct.unpack(">II", data[16:24])
    assert width == 150 and 0 < height < width
    page.locator("#compare").click()
    expect(page.locator("#canvas img")).to_have_js_property("naturalWidth", 1300)
    page.locator("#compare").click()
    expect(page.locator("#canvas img")).to_have_js_property("naturalWidth", 150)
    print("PASS locked imports, YAML filtering and image comparison")


def folder_app(page, tmp):
    source = EXAMPLES / "folder-report"
    path, spec = build(
        "folder-report", "build", "-c", source / "page.toml", "--compact", "--fast-start", "--zip"
    )
    assert "folder_report/columns.json" in spec["sources"]
    assert "folder_report/profile.py" in spec["sources"]
    assert "folder_report/__main__.py" not in spec["sources"]
    page.goto(path.as_uri())
    assert page.locator("[name='--format']").count() == 0
    assert page.locator(".file-row").count() == 2
    name, result = run(page)
    assert name == "summary.csv"
    rows = list(csv.DictReader(io.StringIO(result.decode())))
    assert [(r["file"], r["rows"], r["empty"], r["uneven"]) for r in rows] == [
        ("coast/market.csv", "4", "1", "1"),
        ("north.csv", "3", "1", "0"),
    ]
    for width in (1300, 390, 320):
        page.set_viewport_size({"width": width, "height": 830})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=BUILD / f"folder-report-{width}.png", full_page=True)
    page.set_viewport_size({"width": 1200, "height": 830})
    replacement = tmp / "new"
    (replacement / "east").mkdir(parents=True)
    (replacement / "east" / "test.csv").write_text("name;stock\nCedar;42\n")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "py2page",
            "verify",
            path,
            "--task",
            "all",
            "--input",
            replacement,
            "--expect",
            "east/test.csv",
        ],
        check=True,
        capture_output=True,
    )
    page.locator("input[name=directory]").set_input_files(str(replacement))
    page.get_by_text("east/test.csv", exact=True).wait_for()
    page.get_by_role("tab").nth(1).click()
    page.locator("[name='--delimiter']").select_option("semicolon")
    name, result = run(page)
    assert name == "summary.json"
    assert json.loads(result) == [dict(file="east/test.csv", rows=1, columns=2, empty=0, uneven=0)]
    page.locator("#reset").click()
    assert page.locator(".file-row").count() == 2
    assert not page.get_by_text("east/test.csv", exact=True).count()


def uri_app(page, tmp):
    script = tmp / "source.py"
    script.write_text(
        "from pathlib import Path\nimport sys\nurl=sys.argv[1]\nprint(url, Path(url.removeprefix('sqlite:///')).read_text())\n"
    )
    sample = tmp / "shop.sqlite"
    sample.write_text("spring")
    path, _ = build(
        "uri-input",
        "build",
        script,
        "-s",
        sample,
        "-e",
        "python source.py sqlite:///shop.sqlite",
        "--fast-start",
    )
    page.goto(path.as_uri())
    assert run(page)[1].strip() == b"sqlite:///shop.sqlite spring"
    page.locator("input[type=file]").set_input_files(
        {"name": "notes.sqlite", "mimeType": "application/octet-stream", "buffer": b"winter"}
    )
    page.get_by_text("notes.sqlite", exact=True).first.wait_for()
    # A named sample reserves a stable path for the program, even after replacement.
    assert run(page)[1].strip() == b"sqlite:///shop.sqlite winter"


def adaptive_build(tmp):
    script = tmp / "jobs.py"
    script.write_text("""import sys
from threading import Thread
if sys.argv[1] == "run":
    job = Thread(target=lambda: print("result B"))
    job.start()
    job.join()
else:
    print("result A")
""")
    args = [
        "build",
        script,
        "-e",
        "python jobs.py show",
        "-e",
        "python jobs.py run",
        "--fast-start",
        "--adapt",
    ]
    path, spec = build("jobs", *args, "--expect", "result")
    assert spec["adaptation"]["attempts"] == 2
    assert spec["adaptation"]["changes"][0]["flag"] == "--serial-threads"
    assert len(spec["verification"]["tasks"]) == 2
    before = path.read_bytes()
    failed = subprocess.run(
        [sys.executable, "-m", "py2page", *args, "--expect", "result A", "-o", path],
        capture_output=True,
    )
    assert failed.returncode and b"Task 2" in failed.stderr, failed.stderr
    assert path.read_bytes() == before
    script.write_text("""import argparse
p = argparse.ArgumentParser()
p.add_argument("filename")
with open(p.parse_args().filename, "rU") as f:
    print(f.read().upper())
""")
    example = tmp / "spring.txt"
    example.write_bytes(b"apple\r\npear")
    _, demo = build(
        "sample-only",
        "build",
        script,
        "--sample",
        example,
        "--adapt",
        "--expect",
        "APPLE",
        "--fast-start",
    )
    assert demo["adaptation"]["changes"][0]["flag"] == "--task-only"
    assert demo["verification"]["status"] == "verified"
    print(
        "PASS automatic recovery checks sample-only builds, both tasks and protects an existing page"
    )


def raw_app(page, tmp):
    code = tmp / "demo"
    code.mkdir()
    (code / "__init__.py").write_text("")
    (code / "__main__.py").write_text(
        "import os,sys\nfrom .data import encode\n"
        "stream=sys.stdin.detach()\n"
        "os.write(sys.stdout.fileno(),encode(os.read(stream.fileno(),128)))\n"
        "os.write(2,b'local log')\n"
        "os._exit(0)\n"
        "raise RuntimeError('unreachable')\n"
    )
    (code / "data.py").write_text("def encode(b): return b.upper() + b'\\x00\\xff'\n")
    (tmp / "discard.py").write_text("raise RuntimeError('do not bundle me')")
    sample = tmp / "note.txt"
    sample.write_text("Seed")
    path, spec = build(
        "module-io", "build", tmp, "-e", "python -m demo", "--stdin", "-s", sample, "--fast-start"
    )
    assert spec["entry"]["kind"] == "module" and "discard.py" not in spec["sources"]
    page.goto(path.as_uri())
    editor = page.locator("textarea[name=stdin]")
    assert editor.input_value() == "Seed"
    page.locator("input[name=stdinSource]").set_input_files(
        dict(name="tree.txt", mimeType="text/plain", buffer=b"Birch")
    )
    expect(page.locator("textarea[name=stdin]")).to_have_value("Birch")
    assert run(page) == ("output.txt", b"BIRCH\x00\xff")
    assert "local log" in page.locator("#log").text_content()
    assert page.locator("#command").text_content() == "python -m demo"


def streams_and_pools(page, tmp):
    src = tmp / "work.py"
    src.write_text("""import os,sys
import multiprocessing.pool as mp
from multiprocessing.dummy import Pool
from pathlib import Path
values=[]
with Pool(2,initializer=values.append,initargs=(4,)) as batch:
    job=batch.map_async(abs,[-1,-2],callback=values.extend)
    assert job.ready() and job.successful() and job.get()==[1,2]
    assert values==[4,1,2]
    assert batch.starmap(pow,[(2,3),(3,2)])==[8,9]
    assert list(batch.imap_unordered(str,range(3)))==["0","1","2"]
    errors=[]
    bad=batch.apply_async(int,("NaN",),error_callback=errors.append)
    assert not bad.successful() and len(errors)==1
    try: bad.get()
    except ValueError: pass
    else: raise AssertionError("missing pool error")
batch.join()
assert mp.Pool is not mp.ThreadPool
Path(".reports").mkdir()
Path(".reports/tmp").write_text("hidden")
print("input")
os.write(2,b"warning\\n")
print("result")
sys.exit(2)
""")
    path, spec = build(
        "streams",
        "build",
        src,
        "-e",
        "python work.py",
        "--serial-threads",
        "--fast-start",
        "--merge-stderr",
        "--exit-code",
        "0,2",
        "--verify",
        "--expect",
        "input\nwarning\nresult",
        "--expect-file",
        "output.txt",
    )
    assert spec["verification"]["exit_code"] == 2
    page.goto(path.as_uri())
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for()
    assert page.locator("#zip").is_visible(), page.locator("#log").text_content()
    assert downloads(page, ["output.txt", ".reports/tmp"]) == {
        "output.txt": b"input\nwarning\nresult\n",
        ".reports/tmp": b"hidden",
    }
    print("PASS serial thread pools, merged descriptors, hidden files and diagnostic status")


def child_app(page, tmp):
    parent, child = tmp / "parent.py", tmp / "child.py"
    parent.write_text(
        """import sys, subprocess, os, errno
from pathlib import Path
assert os.environ["REPORT_UNIT"] == "ft"
try:
    os.openpty()
except OSError as err:
    assert err.errno == errno.ENOSYS, err
else:
    raise RuntimeError("Unexpected PTY")
Path("/work/upload.py").write_text("raise ValueError('must not run')")
Path("erase").write_bytes(b"old")
Path("edit").write_bytes(b"start")
for args, opts, error in [
    (["missing"], {}, FileNotFoundError),
    (["missing"], {"env":{"MODE":"quiet"}}, FileNotFoundError),
    (["echo"], {"shell": True}, ValueError),
    (["python", "-c", "print(2)"], {}, ValueError),
    (["python","/work/upload.py"],{},ValueError),
    (["python","/src/../work/upload.py"],{},ValueError),
]:
    try:
        subprocess.run(args, **opts)
    except error:
        pass
    else:
        raise RuntimeError("Unexpected child")
Path("upload.py").unlink()
import tempfile
with tempfile.TemporaryDirectory() as tmp:
    scratch=Path(tmp)
    (scratch/"state").write_text("first")
    subprocess.run([sys.executable,"/src/child.py","job"],cwd=tmp,check=True)
    assert (scratch/"state").read_text()=="first/nested"
    assert (scratch/"more/data").read_text()=="ok"
payload = "abc樹".encode() + bytes([0,255])
Path("nest").mkdir()
subprocess.run(["python", "-m", "child", "relative"], cwd="nest",
               env={"ONLY_CHILD": "fresh"}, check=True)
assert "ONLY_CHILD" not in os.environ and Path("nest/note").read_text() == "ok"
Path("nest/note").unlink()
reply = subprocess.run([sys.executable, "-m", "child", "a b"], input=payload,
                       capture_output=True, check=True)
assert reply.stdout == payload * 2, reply
assert reply.stderr == b"warning", reply
assert not Path("erase").exists()
assert Path("edit").read_bytes() == b"start+end"
assert Path("out/test.bin").read_bytes() == payload
"""
    )
    child.write_text(
        """import sys, os
from pathlib import Path
if sys.argv[1:]==["job"]:
    assert Path.cwd().is_relative_to("/__job")
    Path("state").write_text(Path("state").read_text()+"/nested")
    Path("more").mkdir()
    Path("more/data").write_text("ok")
    sys.exit()
if sys.argv[1:] == ["relative"]:
    assert Path.cwd() == Path("/work/nest") and "REPORT_UNIT" not in os.environ
    assert os.environ["ONLY_CHILD"] == "fresh"
    Path("note").write_text("ok")
    sys.exit()
assert sys.argv[1:] == ["a b"]
assert os.environ["REPORT_UNIT"] == "ft"
with open("edit", "rU") as handle:
    assert handle.read() == "start"
data = sys.stdin.buffer.read()
os.write(1, data * 2)
os.write(2, b"warning")
Path("erase").unlink()
with open("edit", "ab") as f:
    f.write(b"+end")
Path("out").mkdir()
Path("out/test.bin").write_bytes(data)
"""
    )
    path, spec = build(
        "helpers",
        "build",
        parent,
        "--include",
        child,
        "--fast-start",
        "--timeout",
        "150",
        "--task-only",
        "-e",
        "python parent.py",
        "--public-env",
        "REPORT_UNIT=ft",
    )
    assert "child" in spec["helpers"]["modules"]
    page.goto(path.as_uri())
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for(timeout=165000)
    assert page.locator("#zip").is_visible(), page.locator("#log").text_content()
    assert downloads(page, ["edit", "out/test.bin"]) == {
        "edit": b"start+end",
        "out/test.bin": "abc樹".encode() + b"\x00\xff",
    }


def git_queries(page, tmp):
    script = tmp / "inspect_tree.py"
    script.write_text("""import os, sys, subprocess, tempfile, threading
from dulwich.repo import Repo
from pathlib import Path

def git(*args, **kw):
    return subprocess.run(["git", *args], capture_output=True, **kw)

outer = threading.current_thread()
captured = []
job = threading.Thread(target=lambda: captured.append(threading.current_thread()),daemon=True)
job.start()
job.join()
assert captured == [job] and threading.current_thread() is outer
assert git("rev-parse","--show-toplevel").returncode == 128
assert git("hash-object","--stdin",input=b"hello\\n",check=True).stdout.strip() == b"ce013625030ba8dba906f756967f9e9ca394464a"
with tempfile.TemporaryDirectory(dir=".") as folder:
    path = Path(folder).resolve()
    with Repo.init(str(path), default_branch=b"orchard"):
        pass
    assert git("rev-parse","--show-toplevel",cwd=path,check=True).stdout.strip() == bytes(path)
    assert git("-C",folder,"symbolic-ref","--short","HEAD",check=True).stdout == b"orchard\\n"
    assert git("push","origin","HEAD",cwd=path).returncode == 129
print("checked")
""")
    path, spec = build(
        "local-repository-query",
        "build",
        script,
        "--helper-tool",
        "git",
        "--serial-threads",
        "-e",
        "python inspect_tree.py",
        "--timeout",
        "170",
    )
    assert spec["helpers"]["tools"]["git"]["kind"] == "git"
    page.goto(path.as_uri())
    assert run(page) == ("output.txt", b"checked\n")
    print(
        "PASS local Git queries, missing repository, unsupported operations and serial job identity"
    )


def independent_jobs(page, root):
    script = root / "batch.py"
    script.write_text("""
import multiprocessing as mp
init=[]
with mp.Pool(3, initializer=init.append, initargs=("seed",)) as jobs:
    assert init==["seed"]
    assert jobs.apply_async(sum,([3,4],)).get()==7
    with mp.Lock():
        print(*jobs.map(abs, [-1,-4,-9]))
    try:
        mp.Pool(maxtasksperchild=3)
    except ValueError:
        pass
    else:
        raise AssertionError("worker recycling unsupported")
""")
    path, spec = build(
        "jobs", "build", script, "-e", "python batch.py", "--serial-pool", "--fast-start"
    )
    assert spec.get("serialPool") and "serialThreads" not in spec
    page.goto(path.as_uri())
    assert run(page) == ("output.txt", b"1 4 9\n")
    print("PASS explicit independent jobs, locks, callbacks and pool limits")


def main():
    BUILD.mkdir(exist_ok=True)
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        page = browser.new_page(
            accept_downloads=True, offline=True, viewport={"width": 1300, "height": 830}
        )
        issues = []
        page.on("pageerror", lambda exc: issues.append(str(exc)))
        page.on(
            "request",
            lambda req: issues.append(req.url) if req.url.startswith(("http:", "https:")) else None,
        )
        folder_app(page, Path(tmp))
        uri_app(page, Path(tmp))
        adaptive_build(Path(tmp))
        inferred_apps(page)
        raw_app(page, Path(tmp))
        streams_and_pools(page, Path(tmp))
        independent_jobs(page, Path(tmp))
        child_app(page, Path(tmp))
        git_queries(page, Path(tmp))
        script_imports(page, Path(tmp))
        browser_wheel(page, Path(tmp))
        vector_graphics(page, Path(tmp))
        native_ports(page, Path(tmp))
        inferred_options(page, Path(tmp))
        markdown_command(page, Path(tmp))
        wasi_commands(page, Path(tmp))
        typescript_compiler(page, Path(tmp))
        print_documents(page, Path(tmp))
        onnx_runtime(page, Path(tmp))
        notebook_kernel(page, Path(tmp))
        html_documents(page, Path(tmp))
        archive_tools(page, Path(tmp))
        assert not issues, issues
        print(
            "Project, folder, module, raw I/O and child commands passed in Chromium",
            browser.version,
        )
        browser.close()


if __name__ == "__main__":
    main()
