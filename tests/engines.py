"""Optional parity tests. Install the reference binaries documented in docs/cli.md."""

import hashlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BUILD = Path("build/engines").resolve()
BIN = {cmd: os.getenv(cmd.upper(), cmd) for cmd in ("jq", "esbuild", "ruff")}
OUT = {}


def download(page):
    expect(page.locator("#run")).to_be_enabled(timeout=30000)
    if not page.locator("#save").is_visible():
        raise AssertionError(page.locator("#log").text_content()[:800])
    with page.expect_download() as pending:
        page.locator("#save").click()
    return pending.value.suggested_filename, pending.value.path().read_bytes()


def compare(page, expected, run=True):
    argv = shlex.split(page.locator("#command").text_content())
    assert argv == shlex.split(expected), (argv, expected)
    stdin = page.locator("textarea[name=stdin]").input_value().encode()
    if run:
        page.locator("#run").click()
    name, out = download(page)
    cmd, *args = argv
    assert cmd in BIN
    check = argv[:2] == ["ruff", "check"]
    if cmd == "ruff":
        args.insert(1, "--isolated")
        if check:
            args[2:2] = ["--output-format", "json"]
    # Only fixed commands in this file reach a subprocess. Never run a help example.
    native = subprocess.run([BIN[cmd], *args], input=stdin, capture_output=True, timeout=15)
    assert native.returncode == page.evaluate("currentResult.rc"), (
        native.returncode,
        native.stderr[:200],
    )
    if check:
        keys = ("code", "message", "location", "end_location")
        normal = [{k: item[k] for k in keys} for item in json.loads(native.stdout)]
        assert json.loads(out) == normal and normal, (normal, out[:300])
    else:
        assert out == native.stdout, (out[:260], native.stdout[:260])
    OUT[cmd]["checks"].append(
        dict(
            command=expected,
            file=name,
            comparison="diagnostics" if check else "bytes",
            exit=native.returncode,
            sha256=hashlib.sha256(out).hexdigest(),
        )
    )
    print("matched", expected, name, len(out), flush=True)
    return out


def build(tool):
    path = BUILD / f"{tool}.html"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "py2page",
            "build",
            "--tool",
            tool,
            "--language",
            "zh",
            "--compact",
            "-o",
            str(path),
        ],
        check=True,
    )
    version = subprocess.check_output([BIN[tool], "--version"], text=True).strip()
    OUT[tool] = dict(native=version, bytes=path.stat().st_size, checks=[])
    return path


def file_operand(page, tool):
    """Compare a named input, replacement upload and on-disk result to the native CLI."""
    command, source, result, initial, replacement = {
        "esbuild": (
            "esbuild app.ts --minify --outfile=out.js",
            "app.ts",
            "out.js",
            "let n:number=42;console.log(n)",
            "console.log('冬' as string)",
        ),
        "ruff": ("ruff format demo.py", "demo.py", "demo.py", "x= 1+2\n", "print( 'hello' )\n"),
        "jq": (
            "jq -rc .city place.json",
            "place.json",
            "result.txt",
            '{"city":"Paris"}',
            '{"city":"Oslo"}',
        ),
    }[tool]
    path = BUILD / f"{tool}-file.html"
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / source
        file.write_text(initial, encoding="utf8")
        subprocess.run(
            [sys.executable, "-m", "py2page", "build", "-e", command, "-s", file, "-o", path],
            check=True,
        )
        page.goto(path.as_uri())
        for text in (initial, replacement):
            if text == replacement:
                upload = file.with_name("local" + file.suffix)
                upload.write_text(text, encoding="utf8")
                page.locator("input[type=file]").set_input_files(upload)
                page.get_by_text(upload.name, exact=True).first.wait_for()
                file.write_text(text, encoding="utf8")
            argv = shlex.split(command)
            assert page.evaluate("invocation(true).config.argv") == argv
            page.locator("#run").click()
            name, data = download(page)
            native = subprocess.run(
                [BIN[tool], *argv[1:]],
                cwd=tmp,
                check=True,
                capture_output=True,
                timeout=20,
            )
            expected = native.stdout if tool == "jq" else (Path(tmp) / result).read_bytes()
            download_name = upload.name if tool == "ruff" and text == replacement else result
            assert name == download_name and expected and data == expected, (name, expected, data)
            OUT[tool]["checks"].append(
                dict(
                    command=command,
                    file=name,
                    input="replacement" if text == replacement else "sample",
                    comparison="bytes",
                    exit=native.returncode,
                    sha256=hashlib.sha256(data).hexdigest(),
                )
            )
        print("matched file and replacement", command, flush=True)


def exercise(browser, tool):
    path = build(tool)
    page = browser.new_page(
        offline=True, accept_downloads=True, viewport={"width": 1320, "height": 920}
    )
    page.set_default_timeout(30000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "request",
        lambda req: (
            errors.append(req.url[:150]) if req.url.startswith(("https:", "http:")) else None
        ),
    )
    page.goto(path.as_uri())
    pick = page.locator("input[type=file]")

    def upload(name, text):
        pick.set_input_files(dict(name=name, mimeType="text/plain", buffer=text.encode()))
        expect(page.locator("textarea")).to_have_value(text)

    def tab(index):
        page.locator("#tabs button").nth(index).click()

    if tool == "jq":
        compare(page, "jq -r '.[] | .name'", False)
        upload("names.json", '[{"name":"  李  "},{"name":"Málaga"}]\n')
        assert compare(page, "jq -r '.[] | .name'").startswith("  李  \n".encode())
        page.locator("[name=filter]").fill("length")
        compare(page, "jq -r length")
        page.locator("textarea").fill("{")
        page.locator("#run").click()
        page.wait_for_selector("#message:visible")
        assert not page.locator("#save").is_visible()
        page.locator("#reset").click()
        tab(1)
        compare(page, "jq -c 'map(select(.stock > 0))'")
        tab(2)
        compare(page, "jq -S 'sort_by(.price)'")
        page.locator("[name=filter]").fill("def loop: loop; loop")
        page.evaluate(
            "document.querySelector('#run').click(); document.querySelector('#cancel').click()"
        )
        assert page.locator("#run").is_enabled() and not page.locator("#save").is_visible()
        page.locator("[name=filter]").fill("length")
        compare(page, "jq -S length")
    elif tool == "esbuild":
        compare(page, "esbuild --loader=ts --minify", False)
        page.screenshot(path=str(BUILD / "esbuild.png"))
        upload("colors.ts", 'const primary: string = "海"; console.log(primary)\n')
        compare(page, "esbuild --loader=ts --minify")
        tab(1)
        compare(page, "esbuild --loader=js --target=es2019 --format=esm")
        tab(2)
        compare(page, "esbuild --loader=css --minify")
    else:
        compare(page, "ruff format --line-length 88 -", False)
        upload("unicode.py", 'import os\nx="héllo";print(y)\n')
        page.locator('[name="--line-length"]').fill("52")
        compare(page, "ruff format --line-length 52 -")
        tab(1)
        compare(page, "ruff check --select F,I -")
    page.set_viewport_size({"width": 360, "height": 780})
    page.locator("#theme").click()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path=str(BUILD / f"{tool}-mobile.png"), full_page=True)
    if tool == "jq":
        # A custom, multi-value example plus explicit sample through the public CLI.
        command = """jq --arg who 'New York' -r '.[] | select(.city == $who) | .name'"""
        custom = BUILD / "query.html"
        fixture = BUILD / "cities.json"
        fixture.write_text('[{"name":"Ada","city":"New York"}]', encoding="utf8")
        subprocess.run(
            [
                sys.executable,
                "-m",
                "py2page",
                "build",
                "--tool",
                "jq",
                "-e",
                command,
                "-s",
                fixture,
                "-o",
                custom,
            ],
            check=True,
        )
        page.goto(custom.as_uri())
        assert compare(page, command) == b"Ada\n"
    file_operand(page, tool)
    assert not errors, errors[:4]
    page.close()


if __name__ == "__main__":
    BUILD.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME"))
        for tool in sys.argv[1:] or BIN:
            exercise(browser, tool)
        report = dict(chromium=browser.version, offline=True, requests=0, tools=OUT)
        (BUILD / "parity.json").write_text(json.dumps(report, indent=2) + "\n")
        browser.close()
