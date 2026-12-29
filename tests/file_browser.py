"""Opt-in offline file checks against system tools. See docs/files.md."""

import argparse
import csv
import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import wave
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/files"
WEB = ROOT / "src/py2page/web"
REPORT = {"offline": True, "protocol": "file:", "issues": [], "tools": {}}


def native(args, data=None):
    return subprocess.run(args, input=data, check=True, capture_output=True, timeout=45).stdout


def digest(data):
    return hashlib.sha256(data).hexdigest()


def tab(page, i):
    page.locator("#tabs button").nth(i).click()
    expect(page.locator("#save")).to_be_hidden()


def open_file(page, name, body):
    page.locator("input[name=source]").set_input_files(
        {"name": name, "mimeType": "application/octet-stream", "buffer": body}
    )
    expect(page.locator(".drop strong")).to_have_text(name)
    expect(page.locator("#save")).to_be_hidden()


def take(page, run=True):
    if run:
        page.locator("#run").click()
    page.wait_for_selector("#message:visible,#save:visible", timeout=135000)
    assert page.locator("#save").is_visible(), page.locator("#log").text_content()[:400]
    with page.expect_download() as event:
        page.locator("#save").click()
    name = event.value.suggested_filename
    data = event.value.path().read_bytes()
    client = page.evaluate("spec.name")
    REPORT["tools"][client]["downloads"].append(
        dict(name=name, bytes=len(data), sha256=digest(data))
    )
    print("download", client, name, len(data), flush=True)
    return data


def error(page):
    page.locator("#run").click()
    expect(page.locator("#message")).to_be_visible(timeout=135000)
    expect(page.locator("#save")).to_be_hidden()
    return page.locator("#log").text_content()


def sql(page, temp):
    data = take(page, False)
    with sqlite3.connect(":memory:") as db:
        db.deserialize(bytes(page.evaluate("Array.from(files.values().next().value.bytes)")))
        expected = list(
            db.execute("SELECT product, units, price, units * price FROM orders ORDER BY 4 DESC")
        )
    assert list(csv.reader(io.StringIO(data.decode())))[1:] == [
        [str(v) for v in row] for row in expected
    ]
    with sqlite3.connect(":memory:") as db:
        db.execute('CREATE TABLE "中文""表" (name TEXT, n INTEGER, amount REAL)')
        db.execute('INSERT INTO "中文""表" VALUES(?,?,?)', ('a,b"\n', 9007199254740993, None))
        db.commit()
        new = db.serialize()
    open_file(page, "实验.sqlite", new)
    assert "sqlite_schema" in page.locator("[name=sql]").input_value()
    schema = take(page)
    assert '中文"表' in list(csv.reader(io.StringIO(schema.decode())))[1]
    page.locator("#table-menu").select_option(index=1)
    rows = take(page, False)
    assert list(csv.reader(io.StringIO(rows.decode())))[1] == ['a,b"\n', "9007199254740993", ""]
    page.locator("[name=format]").select_option("json")
    assert json.loads(take(page)) == [dict(name='a,b"\n', n=9007199254740993, amount=None)]
    for query in ("DELETE FROM orders", "SELECT 1; SELECT 2", "SELECT * FROM missing"):
        page.locator("[name=sql]").fill(query)
        assert error(page)
    tab(page, 1)
    assert take(page) == schema
    open_file(page, "broken.db", b"fake")
    assert "SQLite" in error(page)


def picture(page, temp):
    def raw(data):
        return native(["magick", "-", "-depth", "8", "rgb:-"], data)

    source = (WEB / "coast.png").read_bytes()
    converted = take(page, False)
    assert native(["magick", "identify", "-format", "%w %h %m", "-"], converted) == b"720 294 WEBP"
    expect(page.locator("#details")).to_contain_text("720")
    page.locator("#compare").click()
    expect(page.locator("#details")).to_contain_text("960")
    page.locator("#compare").click()
    expect(page.locator("#details")).to_contain_text("720")
    tab(page, 1)
    gray = raw(take(page))
    assert len(gray) == 960 * 392 * 3 and gray[::3] == gray[1::3] == gray[2::3]
    tab(page, 2)
    rotated = raw(take(page))
    assert rotated == raw(native(["magick", WEB / "coast.png", "-rotate", "90", "png:-"]))
    assert len(rotated) == len(raw(source))
    tab(page, 0)
    open_file(page, "图片.webp", converted)
    page.locator('[name="-resize"]').fill("240")
    page.locator('[name="format"]').select_option("png")
    reduced = take(page)
    assert native(["magick", "identify", "-format", "%w %h %m", "-"], reduced) == b"240 98 PNG"
    open_file(page, "invalid.jpg", b"not a picture")
    assert "PNG" in error(page)


def document(page, temp):
    docx = take(page, False)

    def text(blob):
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            assert z.testzip() is None
            root = ElementTree.fromstring(z.read("word/document.xml"))
            return " ".join(root.itertext())

    assert "Lighthouse" in text(docx)
    expect(page.locator(".page-text h1")).to_contain_text("weekend")
    expect(page.locator(".page-text table")).to_have_count(1)
    native_text = native(["pandoc", "-f", "docx", "-t", "plain"], docx)
    reference = native(["pandoc", "-f", "markdown", "-t", "plain", WEB / "notes.md"])
    for phrase in (b"A weekend by the sea", b"North cove", b"Water and a light jacket"):
        assert phrase in native_text and phrase in reference
    tab(page, 1)
    open_file(page, "roundtrip.docx", docx)
    md = take(page)
    assert b"weekend" in md and b"Lighthouse" in md
    tab(page, 2)
    untrusted = (
        "# 标题\n\n**Local**\n\n<script>window.badPreview=1</script>\n\n"
        '<img src="https://example.invalid/pixel" onerror="window.badPreview=2">\n'
    )
    open_file(page, "中文.md", untrusted.encode())
    html = take(page)
    assert b"badPreview" in html and b"<strong>Local</strong>" in html
    assert not page.evaluate("window.badPreview")
    assert page.locator("#canvas script,#canvas img,#canvas [onerror]").count() == 0
    expect(page.locator("#canvas")).to_contain_text("标题")
    tab(page, 0)
    expect(page.locator(".file-text")).to_have_value(untrusted)
    page.locator(".file-text").fill("# 标题\n\nEdited in the browser")
    updated = text(take(page))
    assert "标题" in updated and "Edited in the browser" in updated


def video(page, temp):
    def streams(data):
        f = temp / "result.mp4"
        f.write_bytes(data)
        meta = json.loads(
            native(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", f])
        )
        return meta["streams"], float(meta["format"]["duration"])

    def pixels(data):
        return native(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                "pipe:0",
                "-frames:v",
                "1",
                "-pix_fmt",
                "rgb24",
                "-f",
                "rawvideo",
                "-",
            ],
            data,
        )

    frame = take(page, False)
    control = native(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            WEB / "scene.mp4",
            "-ss",
            "0.5",
            "-frames:v",
            "1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    rgb = pixels(frame)
    assert len(rgb) == len(control) == 640 * 360 * 3
    error_per_channel = sum(abs(a - b) for a, b in zip(rgb, control)) / len(rgb)
    assert error_per_channel < 2, error_per_channel
    REPORT["tools"]["ffmpeg"]["mean_absolute_channel_error"] = round(error_per_channel, 4)
    page.locator('[name="-ss"]').fill("2")
    assert pixels(take(page)) != rgb
    tab(page, 1)
    page.locator('[name="-ar"]').select_option("16000")
    page.locator('[name="-ac"]').select_option("1")
    audio = take(page)
    with wave.open(io.BytesIO(audio), "rb") as data:
        assert (data.getframerate(), data.getnchannels()) == (16000, 1)
        assert abs(data.getnframes() / 16000 - 6) < 0.1
        assert len(set(data.readframes(1000))) > 1
    expect(page.locator("#canvas audio")).to_have_count(1)
    tab(page, 2)
    clip = take(page)
    tracks, duration = streams(clip)
    assert len(tracks) == 2 and 2.9 < duration < 3.3, duration
    tab(page, 3)
    open_file(page, "clip.mp4", clip)
    page.locator("#run").click()
    page.locator("#cancel").click()
    expect(page.locator("#save")).to_be_hidden()
    compressed = take(page)
    tracks, duration = streams(compressed)
    assert any(t.get("width") == 480 and t.get("height") == 270 for t in tracks)
    assert 2.9 < duration < 3.5 and len(compressed) < len(clip)
    expect(page.locator("#canvas video")).to_have_count(1)
    tab(page, 0)
    page.locator('[name="-ss"]').fill("100")
    assert error(page)


def ocr(page, temp):
    from pypdf import PdfReader

    fixtures = ROOT / "examples/documents/ocr"
    # English receipt and single Chinese line were checked against the native CLI
    # using the same tessdata_fast 4.1.0 files. No host Tesseract is needed here.
    receipt = take(page, False)
    assert receipt.decode() == "ORCHARD MARKET\n\nApples 4.80\nGreen tea 7.20\n\nTotal 12.00\n"
    expect(page.locator(".drop img")).to_be_visible()
    page.get_by_role("button", name="查看原图").click()
    expect(page.locator("#dialog img")).to_be_visible()
    page.locator("#close").click()
    lang = page.locator('[name="-l"]')
    mode = page.locator('[name="--psm"]')
    fmt = page.locator("[name=format]")
    open_file(page, "note.png", (fixtures / "note.png").read_bytes())
    lang.select_option("chi_sim")
    mode.select_option("7")
    assert take(page).decode() == "离线文字识别 2026\n"
    open_file(page, "postcard.jpg", (fixtures / "postcard.jpg").read_bytes())
    lang.select_option("eng")
    assert take(page) == b"Postcard 728\n"
    fmt.select_option("tsv")
    words = list(csv.DictReader(io.StringIO(take(page).decode()), delimiter="\t"))
    assert [r["text"] for r in words if r["level"] == "5"] == ["Postcard", "728"]
    fmt.select_option("makebox")
    assert take(page).startswith(b"P ")
    fmt.select_option("hocr")
    assert b"ocr_page" in take(page)
    assert not page.locator("#canvas .ocr_page").count()
    fmt.select_option("pdf")
    pdf = PdfReader(io.BytesIO(take(page)))
    assert len(pdf.pages) == 1 and "Postcard728" in "".join(pdf.pages[0].extract_text().split())
    expect(page.locator(".pdf-sheet canvas")).to_be_visible(timeout=15000)
    open_file(page, "corrupt.png", b"not an image")
    assert "PNG" in error(page)
    oversized = bytearray((fixtures / "note.png").read_bytes())
    oversized[16:20] = (20000).to_bytes(4, "big")
    open_file(page, "huge.png", bytes(oversized))
    assert "megapixels" in error(page)
    open_file(page, "postcard.jpg", (fixtures / "postcard.jpg").read_bytes())
    fmt.select_option("txt")
    assert take(page) == b"Postcard 728\n"


CASES = {"sqlite3": sql, "magick": picture, "pandoc": document, "ffmpeg": video, "tesseract": ocr}


def check(browser, tool, args, temp):
    path = BUILD / (tool + ".html")
    if not args.reuse:
        subprocess.run(
            [
                sys.executable,
                "-m",
                "py2page",
                "build",
                "--tool",
                tool,
                *(
                    ["--ocr-language", "eng", "--ocr-language", "chi_sim", "--pdf-preview"]
                    if tool == "tesseract"
                    else []
                ),
                "--compact",
                "--language",
                "zh",
                "-o",
                path,
            ],
            check=True,
        )
    REPORT["tools"][tool] = {
        "bytes": path.stat().st_size,
        "sha256": digest(path.read_bytes()),
        "downloads": [],
    }
    page = browser.new_page(
        offline=True, accept_downloads=True, viewport={"width": 1366, "height": 768}
    )
    page.on("pageerror", lambda e: REPORT["issues"].append(str(e)[:180]))
    page.on(
        "request",
        lambda req: (
            REPORT["issues"].append(req.url[:120])
            if req.url.startswith(("http:", "https:"))
            else None
        ),
    )
    page.goto(path.as_uri(), timeout=95000)
    page.wait_for_selector("#save:visible,#message:visible", timeout=135000)
    expect(page.locator("#save")).to_be_visible()
    engine = page.evaluate("spec.engine")
    REPORT["tools"][tool]["engine"] = engine
    expect(page.locator("#attribution")).to_have_text(engine["label"])
    page.locator("#about").click()
    expect(page.locator("#dialog")).to_contain_text(engine["package"] + " " + engine["version"])
    if tool == "magick":
        # The package ships a large NOTICE. Make sure the in-page copy decompresses.
        notice = page.locator("#dialog details").filter(has_text=engine["package"]).first
        notice.locator("summary").click()
        expect(notice.locator("pre")).to_contain_text("ImageMagick 7.1.2-37")
    page.locator("#close").click()
    page.mouse.move(1, 1)
    for selector in ("#run", "#save"):
        rect = page.locator(selector).bounding_box()
        assert rect["y"] + rect["height"] <= 768, (tool, selector, rect)
    page.screenshot(path=BUILD / (tool + ".png"))
    page.set_viewport_size({"width": 360, "height": 780})
    page.locator("#theme").click()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.screenshot(path=BUILD / (tool + "-mobile.png"), full_page=True)
    page.set_viewport_size({"width": 1366, "height": 768})
    CASES[tool](page, temp)
    page.close()
    assert not REPORT["issues"], REPORT["issues"]
    print("ok", tool, flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--reuse", action="store_true", help="Exercise existing HTML in build/files")
    cli.add_argument("tools", nargs="*")
    args = cli.parse_args()
    BUILD.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=BUILD) as folder, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME"))
        REPORT["chromium"] = browser.version
        REPORT["sqlite"] = sqlite3.sqlite_version
        for tool in args.tools or CASES:
            check(browser, tool, args, Path(folder))
        browser.close()
    (BUILD / "report.json").write_text(json.dumps(REPORT, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
