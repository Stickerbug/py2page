"""Optional real package checks for parser and runner changes. Run from the repo root."""

import hashlib
import json
import os
import tempfile
from pathlib import Path

from browser import BUILD, EXAMPLES, download
from playwright.sync_api import sync_playwright
from task_browser import build

# The final two commands were reserved until the first parser changes were complete.
SAMPLES = {
    "sample.md": "# Preview\n\n|name|x|\n|--|--|\n|alpha|42|\n\n<i id='inert'>Hello</i>\n",
    "imports.py": "import sys\nimport os\n",
    "ascii.txt": "Some ASCII.\n",
    "letters.txt": "München São Paulo\n",
}
CASES = [
    ("exports", "tabulate==0.9.0", "", None),
    ("figlet", "pyfiglet==1.0.2", "pyfiglet hello -f small -w80", None),
    ("md", "Markdown==3.7", "markdown_py -f result.html -o html -x tables sample.md", "sample.md"),
    ("imports", "isort==5.13.2", "isort --profile black imports.py", "imports.py"),
    ("detect", "chardet==5.2.0", "chardetect --minimal ascii.txt", "ascii.txt"),
    ("latin", "Unidecode==1.3.8", "unidecode -e utf-8 letters.txt", "letters.txt"),
    ("pinyin", "pypinyin==0.53.0", "pypinyin -s NORMAL 北京", None),
]


def verify(name, filename, data, page):
    if name == "exports":
        assert b"A-1041" in data and b"A-1052" in data
        if filename == "orders.md":
            assert data.startswith(b"| Order") and page.locator("#canvas tr").count() == 13
            page.locator("#raw").click()
            assert "| Order" in page.locator("#canvas").inner_text()
            page.locator("#raw").click()
        elif filename == "orders.html":
            assert data.startswith(b"<table>") and data.count(b"<tr>") == 13
            assert page.locator("#canvas table").count() == 0
        elif filename == "orders.tex":
            assert data.startswith(b"\\begin{tabular}") and data.strip().endswith(b"\\end{tabular}")
        else:
            raise AssertionError(filename)
    elif name == "md":
        assert filename == "result.html" and b"<td>42</td>" in data
        assert b"id='inert'" in data and not page.locator("#inert").count()
    else:
        expected = {
            "imports": ("imports.py", b"import os\nimport sys\n"),
            "figlet": ("output.txt", b" _  _ _ \n| || (_)\n| __ | |\n|_||_|_|\n        \n\n"),
            "detect": ("output.txt", b"ascii\n"),
            "latin": ("output.txt", b"Munchen Sao Paulo\n"),
            "pinyin": ("output.txt", b"bei jing\n"),
        }
        assert (filename, data) == expected[name], (filename, data[:150])


def exercise(page, folder, name, package, command, sample):
    args = (
        ["--package", package, "-e", command]
        if command
        else ["-c", EXAMPLES / "tasks/exports.toml"]
    )
    if sample:
        path = folder / sample
        path.write_text(SAMPLES[sample], "utf8")
        args.extend(["-s", path])
    path, spec = build(name, "build", *args, "--compact", "--fast-start", "--zip")
    assert spec["fast_start"] and spec["mode"] == "compact"
    page.goto(path.as_uri())
    if name == "figlet":
        page.locator('input[name="arg1"]').fill("Hi")
    if name == "exports":
        assert [task["title"] for task in spec["tasks"]] == ["Markdown", "HTML", "LaTeX"]
        assert page.locator('[name="-1"]').is_checked()
        assert not page.locator('[name="-f"]').count()
    results = []
    for index, _ in enumerate(spec.get("tasks", [spec])):
        if index:
            page.locator("#tabs button").nth(index).click()
        argv = page.evaluate("invocation().config.argv")
        page.locator("#run").click()
        filename, data = download(page)
        verify(name, filename, data, page)
        results.append(dict(argv=argv, file=filename, sha256=hashlib.sha256(data).hexdigest()))
        if name == "exports":
            assert filename == ["orders.md", "orders.html", "orders.tex"][index]
            for width in (1366, 390, 320):
                page.set_viewport_size({"width": width, "height": 850})
                page.wait_for_function("document.documentElement.scrollWidth <= innerWidth")
                if index == 0 and width != 320:
                    page.mouse.move(0, 0)
                    page.screenshot(path=BUILD / f"exports-{width}.png", full_page=True)
            page.set_viewport_size({"width": 1366, "height": 850})
        print(f"PASS {package} → {filename}", flush=True)
    if name == "pinyin":
        page.locator('select[name="-s"]').select_option("FIRST_LETTER")
        page.locator('input[name="hans"]').fill("上海")
        page.locator("#run").click()
        assert download(page) == ("output.txt", b"s h\n")
    return dict(package=package, bytes=path.stat().st_size, results=results)


def main():
    BUILD.mkdir(exist_ok=True)
    issues = []
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROME"))
        context = browser.new_context(offline=True, accept_downloads=True)
        context.on(
            "request",
            lambda r: issues.append(r.url[:120]) if r.url.startswith(("http:", "https:")) else None,
        )
        report = dict(
            chromium=browser.version, offline=True, protocol="file:", cases={}, issues=issues
        )
        for case in CASES:
            page = context.new_page()
            page.on("pageerror", lambda e: issues.append(str(e)[:300]))
            report["cases"][case[0]] = exercise(page, Path(tmp), *case)
            page.close()
            assert not issues, issues
        browser.close()
        (BUILD / "commands.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", "utf8"
        )


if __name__ == "__main__":
    main()
