"""Build reviewed C and C++ fixtures and compare offline downloads with native output."""

import argparse
import gzip
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parents[1]
BUILD = HERE / "build/c"
CASES = {
    "horizon": (
        "山间日落",
        [],
        [
            (
                "horizon --sky '#233875' --horizon '#ff9863' --seed 42 -rs -o landscape.bmp",
                "landscape.bmp",
            )
        ],
    ),
    "md2html": (
        "Markdown 转 HTML",
        ["journal.md"],
        [("md2html -f --github --html-title=岛屿手记 -o journal.html journal.md", "journal.html")],
    ),
    "brotli": (
        "Brotli 压缩与解压",
        ["journal.md", "journal.md.br"],
        [
            ("brotli -n -q 5 -o journal.md.br journal.md", "journal.md.br"),
            ("brotli -dn -o journal.md journal.md.br", "journal.md"),
        ],
    ),
    "qoiconv": (
        "QOI 与 PNG 互转",
        ["dusk.png", "dusk.qoi"],
        [
            ("qoiconv dusk.png result.qoi", "result.qoi"),
            ("qoiconv dusk.qoi result.png", "result.png"),
        ],
    ),
    "example_bmp2png": (
        "BMP 转 PNG",
        ["dusk.bmp"],
        [("example_bmp2png dusk.bmp dusk.png", "dusk.png")],
    ),
    "example_png2bmp": (
        "PNG 转 BMP",
        ["dusk.png"],
        [("example_png2bmp dusk.png dusk.bmp", "dusk.bmp")],
    ),
    "example_reencode": (
        "重新编码 PNG",
        ["dusk.png"],
        [("example_reencode dusk.png new.png", "new.png")],
    ),
    "example_gzip": ("Gzip 压缩", ["journal.md"], [("example_gzip journal.md", "journal.md.gz")]),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def build(root, name, output):
    src = root / "source"
    title, samples, tasks = CASES[name]
    if name == "horizon":
        args = [
            "-c",
            HERE / "examples/commands/horizon.toml",
            "--action",
            "生成壁纸",
            "--description",
            "选择天空和天际线的颜色，换个随机种子试试不同的山形。",
        ]
    elif name == "md2html":
        args = [src / "md4c", "--more-options"]
        for d in ["MD_VERSION_MAJOR=0", "MD_VERSION_MINOR=5", "MD_VERSION_RELEASE=2"]:
            args += ["--define", d]
    elif name == "brotli":
        tree = src / "brotli/c"
        args = [
            tree / "tools/brotli.c",
            "-c",
            HERE / "examples/commands/archive.toml",
            "--include",
            HERE / "examples/commands/wasi-compat",
            "--include",
            tree / "include",
        ]
        for subdir in ["common", "dec", "enc"]:
            args += ["--include", tree / subdir / "*.c"]
    elif name == "qoiconv":
        args = [src / "qoi/qoiconv.c"]
    else:
        args = [src / "lodepng"]
    if name != "horizon":
        for command, _ in tasks:
            args += ["-e", command]
    for sample in samples:
        args += ["-s", root / "samples" / sample]
    args += [
        "--language",
        "zh",
        "--title",
        title,
        "--compact",
        "--notice",
        root / "notices" / (name + ".txt"),
        "--json",
        "-o",
        output,
    ]
    result = subprocess.run(
        [sys.executable, "-m", "py2page", "build", *args], capture_output=True, text=True
    )
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    output.with_suffix(".json").write_text(result.stdout, encoding="utf8")
    print("built", name, output.stat().st_size, flush=True)
    return json.loads(result.stdout)


def run_case(browser, root, name, output, spec, tmp):
    _, samples, tasks = CASES[name]
    for sample in samples:
        shutil.copyfile(root / "samples" / sample, tmp / sample)
    issues = []
    page = browser.new_page(
        offline=True, accept_downloads=True, viewport={"width": 1330, "height": 848}
    )
    page.set_default_timeout(15000)
    page.on(
        "request",
        lambda r: issues.append(r.url[:120]) if r.url.startswith(("http:", "https:")) else None,
    )
    page.on("pageerror", lambda e: issues.append(str(e)[:200]))
    page.goto(output.as_uri())
    expect(page.locator("#run")).to_be_enabled(timeout=30000)
    checks = []

    def compare(cmd, filename, download_name=None):
        argv = shlex.split(cmd)
        actual = shlex.split(page.locator("#command").text_content())
        assert actual == argv, (actual, argv)
        for sample in samples:
            if sample != filename and not (tmp / sample).exists():
                shutil.copyfile(root / "samples" / sample, tmp / sample)
        golden = tmp / filename
        if golden.exists():
            golden.unlink()
        subprocess.run(
            [root / "bin" / name, *argv[1:]], cwd=tmp, check=True, timeout=25, capture_output=True
        )
        expected = golden.read_bytes()
        page.locator("#run").click()
        page.wait_for_selector("#message:visible,#save:visible", timeout=45000)
        assert page.locator("#save").is_visible(), page.locator("#log").text_content()[:500]
        assert page.evaluate("currentResult.rc") == 0
        with page.expect_download() as item:
            page.locator("#save").click()
        body = item.value.path().read_bytes()
        assert item.value.suggested_filename == (download_name or filename), (
            item.value.suggested_filename,
            filename,
        )
        assert body == expected and body, (len(expected), len(body), expected[:40], body[:40])
        if filename.endswith(".gz"):
            assert gzip.decompress(body) == (tmp / "journal.md").read_bytes()
        print("matched", name, filename, len(body), flush=True)
        checks.append(
            dict(command=cmd, file=item.value.suggested_filename, bytes=len(body), sha256=sha(body))
        )

    for i, (cmd, filename) in enumerate(tasks):
        if i:
            page.locator("#tabs button").nth(i).click()
            expect(page.locator("#save")).to_be_hidden()
        compare(cmd, filename)
        if name == "md2html":
            expect(page.locator("#canvas table")).to_be_visible()
        if filename.endswith((".gz", ".br")):
            expect(page.locator("#canvas .size-row")).to_have_count(2)
        if name == "brotli":
            assert page.locator("#tabs button").all_text_contents() == ["压缩", "解压"]
        if name in (
            "horizon",
            "example_bmp2png",
            "example_png2bmp",
            "example_reencode",
        ) or filename.endswith(".png"):
            page.wait_for_function("document.querySelector('#canvas img')?.naturalWidth === 960")
        page.mouse.move(1, 1)
        page.screenshot(path=BUILD / f"{name}-{i}.png", full_page=True)
        page.set_viewport_size({"width": 360, "height": 780})
        page.locator("#theme").click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=BUILD / f"{name}-{i}-mobile.png", full_page=True)
        page.locator("#theme").click()
        page.set_viewport_size({"width": 1330, "height": 848})
    if name == "horizon":
        page.locator('[name="--seed"]').fill("123")
        page.locator('[name="-r"]').uncheck()
        compare(tasks[0][0].replace("42 -rs", "123 -s"), tasks[0][1])
    if name == "md2html":
        pages = page.locator("#advanced")
        pages.locator("summary").first.click()
        page.locator("#find-options").fill("fno-html")
        page.locator('[name="--fno-html"]').check()
        page.screenshot(path=BUILD / "md-options.png", full_page=True)
        pages.locator("summary").first.click()
        content = (
            b'# More\n\n<script>window.badPreview=1</script>\n<img src="https://trap.invalid/x">\n'
        )
        (tmp / "journal.md").write_bytes(content)
        page.locator("input[type=file]").set_input_files(
            dict(name="other.md", mimeType="text/markdown", buffer=content)
        )
        expect(page.locator("#save")).to_be_hidden()
        compare(
            tasks[0][0].replace(" journal.md", " --fno-html journal.md"), tasks[0][1], "other.html"
        )
        assert not page.evaluate("window.badPreview")
        expect(page.locator("#canvas script,#canvas img")).to_have_count(0)
    if name == "brotli":
        page.locator("#tabs button").first.click()
        data = b"item,price\npen,4\n" * 300
        (tmp / "journal.md").write_bytes(data)
        upload = page.locator("input[type=file]")
        upload.set_input_files(dict(name="order.csv", mimeType="text/csv", buffer=data))
        expect(page.locator(".drop strong")).to_have_text("order.csv")
        page.locator('[name="-q"]').fill("8")
        compare(tasks[0][0].replace("-q 5", "-q 8"), tasks[0][1], "order.csv.br")
        packed = (tmp / "journal.md.br").read_bytes()
        page.locator("#tabs button").nth(1).click()
        upload.set_input_files(
            dict(name="order.csv.br", mimeType="application/octet-stream", buffer=packed)
        )
        expect(page.locator(".drop strong")).to_have_text("order.csv.br")
        compare(*tasks[1], "order.csv")
        assert (tmp / "journal.md").read_bytes() == data
        upload.set_input_files(
            dict(name="invalid.br", mimeType="application/octet-stream", buffer=b"invalid data")
        )
        expect(page.locator(".drop strong")).to_have_text("invalid.br")
        expect(page.locator("#save")).to_be_hidden()
        page.locator("#run").click()
        expect(page.locator("#message")).to_be_visible()
        assert page.evaluate("currentResult?.rc !== 0")
        expect(page.locator("#reset")).to_be_enabled()
    if name == "example_bmp2png":
        page.locator("#compare").click()
        page.wait_for_function("document.querySelector('#canvas img')?.naturalWidth === 960")
        expect(page.locator("#compare")).to_have_attribute("aria-pressed", "true")
        page.locator("#compare").click()
        page.locator("#reset").click()
        expect(page.locator(".drop strong")).to_have_text("dusk.bmp")
        compare(*tasks[0])
    assert not issues, issues
    page.close()
    return dict(
        bytes=output.stat().st_size,
        sha256=sha(output.read_bytes()),
        wasm_sha256=spec["engine"]["sha256"],
        compiler=spec["compiler"],
        checks=checks,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("programs", nargs="*")
    parser.add_argument("--reuse", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    BUILD.mkdir(parents=True, exist_ok=True)
    report = {"offline": True, "tools": {}}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME"))
        report["chromium"] = browser.version
        for name in args.programs or CASES:
            output = BUILD / (name + ".html")
            spec = (
                json.loads(output.with_suffix(".json").read_text())
                if args.reuse
                else build(root, name, output)
            )
            with tempfile.TemporaryDirectory() as tmp:
                report["tools"][name] = run_case(browser, root, name, output, spec, Path(tmp))
        browser.close()
    (BUILD / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", "utf8"
    )


if __name__ == "__main__":
    main()
