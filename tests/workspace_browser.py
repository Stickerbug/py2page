"""Offline WASI workspace checks. Optional path argument adds the Go examples."""

import hashlib
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from engines import download
from playwright.sync_api import expect, sync_playwright

from py2page.verify import observe

BUILD = Path("build/workspace").resolve()
DEMOS = Path("examples/wasi").resolve()
RG = os.environ.get("RG", "rg")
GO = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None
REPORT = {"offline": True, "protocol": "file:", "issues": [], "checks": []}


def file_hash(data):
    return hashlib.sha256(data).hexdigest()


def build(name, *args, env=None):
    page = BUILD / f"{name}.html"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "py2page",
            "build",
            *args,
            "--compact",
            "--language",
            "zh",
            "-o",
            page,
        ],
        check=True,
        env=env,
    )
    return page


def open_app(browser, path):
    page = browser.new_page(
        accept_downloads=True, offline=True, viewport={"width": 1366, "height": 768}
    )
    page.on(
        "request",
        lambda req: (
            REPORT["issues"].append(req.url[:120])
            if req.url.startswith(("http:", "https:"))
            else None
        ),
    )
    page.on("pageerror", lambda exc: REPORT["issues"].append(str(exc)[:160]))
    page.goto(path.as_uri())
    return page


def selected(page, folder, count):
    page.locator('input[name="directory"]').set_input_files(folder)
    expect(page.locator(".folder-drop .meta span")).to_contain_text(f"{count} 个文件")
    expect(page.locator("#save")).to_be_hidden()


def narrow(page, label):
    page.set_viewport_size({"width": 360, "height": 780})
    page.locator("#theme").click()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path=str(BUILD / (label + "-mobile.png")), full_page=True)


def tree(root, inputs):
    for rel, body in inputs.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)


def search(browser, folder):
    from py2page.ripgrep import DEMO

    page = open_app(browser, build("ripgrep", "--tool", "rg"))
    example = folder / "sample"
    tree(example, {p: v.encode() for p, v in DEMO.items()})
    base = ["--no-heading", "--color=never", "--no-mmap", "--threads=1"]
    run = page.locator("#run")

    def compare(root, args, auto=False, no_match=False):
        expected = [*base, *args]
        assert shlex.split(page.locator("#command").text_content()) == ["rg", *expected], (
            page.locator("#command").text_content()
        )
        native = subprocess.run(
            [RG, *expected],
            cwd=root,
            capture_output=True,
            timeout=10,
            env={**os.environ, "RIPGREP_CONFIG_PATH": ""},
        )
        if not auto:
            run.click()
        if no_match:
            expect(page.locator("#canvas")).to_contain_text("没有匹配项")
            expect(page.locator("#message")).to_be_hidden()
            expect(page.locator("#save")).to_be_hidden()
            body = b""
        else:
            _, body = download(page)
        assert body == native.stdout, (body[:300], native.stdout[:300], native.stderr[:160])
        assert native.returncode == page.evaluate("currentResult.rc") == int(no_match)
        REPORT["checks"].append(
            dict(
                tool="rg",
                argv=expected,
                rc=native.returncode,
                bytes=len(body),
                sha256=file_hash(body),
            )
        )
        print("ok", args, flush=True)
        return body

    lines = ["-n", "-H", "--sort", "path"]
    compare(example, [*lines, "-F", "-e", "TODO", "."], auto=True)
    assert page.locator(".match-group").count() == 3
    assert run.bounding_box()["y"] + run.bounding_box()["height"] <= 768
    page.screenshot(path=str(BUILD / "ripgrep.png"))
    page.locator("#about").click()
    page.locator("#content summary").first.click()
    expect(page.locator("#content details").first.locator("pre")).to_contain_text("wasi-libc")
    page.locator("#close").click()

    files = {
        "a/read me.txt": "TODo later\nTODO now\n".encode(),
        "b/read me.txt": "TODO 中文\n".encode(),
        "中文/说明.md": "TODO verify\n".encode(),
        "b/main.py": b"print(1)\n# TODO\n",
        "empty.txt": b"",
        "b/nothing.txt": b"no hits\n",
        "skip.md": b"TODO ignored\n",
        ".ignore": b"skip.md\n",
    }
    project = folder / "project"
    tree(project, files)
    selected(page, project, len(files))
    compare(project, [*lines, "-F", "-e", "TODO", "."])
    page.locator('[name="-e"]').fill("中文")
    compare(project, [*lines, "-F", "-e", "中文", "."])
    page.locator('[name="-e"]').fill("TODO")
    page.locator('[name="--ignore-case"]').check()
    page.locator('[name="--glob"]').fill("*.txt")
    filters = ["--glob", "*.txt", "--ignore-case"]
    compare(project, [*filters, *lines, "-F", "-e", "TODO", "."])
    page.locator("#tabs button").nth(1).click()
    compare(project, [*filters, "-l", "--sort", "path", "-F", "-e", "TODO", "."])
    page.locator("#tabs button").nth(2).click()
    compare(project, [*filters, "-c", "-H", "--sort", "path", "-F", "-e", "TODO", "."])
    page.locator("#tabs button").first.click()
    page.locator('[name="-F"]').check()
    page.locator('[name="-e"]').fill(r"to.o\s")
    compare(project, [*filters, *lines, "-e", r"to.o\s", "."])
    page.locator('[name="-e"]').fill("absent")
    compare(project, [*filters, *lines, "-e", "absent", "."], no_match=True)
    page.locator('[name="-e"]').fill("[")
    run.click()
    expect(page.locator("#message")).to_be_visible()
    expect(page.locator("#save")).to_be_hidden()
    assert "regex" in page.locator("#log").text_content().lower()
    page.locator("#reset").click()
    compare(example, [*lines, "-F", "-e", "TODO", "."])
    narrow(page, "ripgrep")
    if source := os.getenv("RG_SOURCE"):
        crates = Path(source).resolve() / "crates"
        count = sum(f.is_file() for f in crates.rglob("*"))
        selected(page, crates, count)
        page.locator('[name="-e"]').fill("pub fn ")
        page.locator('[name="--glob"]').fill("*.rs")
        full = compare(crates, ["--glob", "*.rs", *lines, "-F", "-e", "pub fn ", "."])
        matches = full.splitlines()
        assert len(matches) > 150 and page.locator(".match-line").count() == 150
        REPORT["checks"][-1].update(
            source="ripgrep/crates",
            inputs=count,
            matches=len(matches),
            matchedFiles=len({row.partition(b":")[0] for row in matches}),
        )
        print("ok", count, "files,", len(matches), "matches", flush=True)
    page.close()
    custom = open_app(browser, build("custom", "--tool", "rg", "-e", "rg -in TODO src/"))
    selected(custom, project, len(files))
    custom.locator("#run").click()
    _, data = download(custom)
    assert b"src/a/read me.txt:1:TODo" in data and b"src/b/main.py:2:# TODO" in data
    custom.close()


def zip_files(page):
    expect(page.locator("#run")).to_be_enabled(timeout=30000)
    if page.locator("#zip").is_hidden():
        raise AssertionError(
            page.locator("#log").text_content()[:220]
            or page.locator("#canvas").text_content()[:220]
        )
    with page.expect_download() as event:
        page.locator("#zip").click()
    with zipfile.ZipFile(io.BytesIO(event.value.path().read_bytes())) as z:
        assert z.testzip() is None
        return {p: z.read(p) for p in z.namelist()}


def formatter(browser, folder, name):
    go = name == "gofmt"
    ext = "go" if go else "sh"
    binary = GO / ("go/bin/gofmt" if go else "gopath/bin/shfmt")
    wasm = GO / ("gofmt.wasm" if go else "gopath/bin/wasip1_wasm/shfmt")
    notice = GO / ("go/LICENSE" if go else "shfmt-notices.txt")
    args = ["-s"] if go else ["-i", "2"]
    helpfile = BUILD / (name + ".txt")
    helpdata = subprocess.run([binary, "-h"], capture_output=True, timeout=10)
    helpfile.write_bytes(helpdata.stdout or helpdata.stderr)
    sample = DEMOS / ("greet.go" if go else "hello.sh")
    other = DEMOS / ("second." + ext)
    command = " ".join([name, *args, "-w", "src/" if go else "@files"])
    page = open_app(
        browser,
        build(
            name,
            "--wasm",
            wasm,
            "--help-file",
            helpfile,
            "--notice",
            notice,
            "-e",
            command,
            "-s",
            sample,
            "-s",
            other,
            "--title",
            name,
            "--action",
            "批量格式化",
        ),
    )
    page.locator("#run").click()
    assert len(zip_files(page)) == 2

    def native(data):
        return subprocess.run(
            [binary, *args], input=data, capture_output=True, check=True, timeout=10
        ).stdout

    inputs = {
        "a/main." + ext: sample.read_bytes(),
        "中文/main." + ext: other.read_bytes(),
        "clean." + ext: native(sample.read_bytes()),
    }
    root = folder / name
    tree(root, inputs)
    selected(page, root, 3)
    page.locator("#run").click()
    files = zip_files(page)
    prefix = "src/" if go else ""
    expected = {prefix + p: native(v) for p, v in inputs.items() if not p.startswith("clean.")}
    assert files == expected, (files, expected)
    for path, data in inputs.items():
        assert (root / path).read_bytes() == data
    page.locator("#filelist").select_option(index=1)
    _, item = download(page)
    assert item == list(expected.values())[1]
    REPORT["checks"].append(dict(tool=name, files={k: file_hash(v) for k, v in files.items()}))
    print("ok", name, list(files), flush=True)
    narrow(page, name)
    page.close()


def inventory(browser, folder):
    page = open_app(
        browser,
        build(
            "inventory",
            DEMOS / "inventory.go",
            "--offline-build",
            "-e",
            "inventory input/",
            "--notice",
            GO / "go/LICENSE",
            "--stdout",
            "summary.txt",
            "-s",
            DEMOS / "hello.sh",
            "-s",
            DEMOS / "greet.go",
            env={**os.environ, "PATH": str(GO / "go/bin") + os.pathsep + os.environ["PATH"]},
        ),
    )
    binary = bytes(range(256)) * 32
    page.locator('[name="files"]').set_input_files(
        [
            {"name": "sample.bin", "buffer": binary, "mimeType": "application/octet-stream"},
            {"name": "空.txt", "buffer": b"", "mimeType": "text/plain"},
        ]
    )
    page.locator("#run").click()
    files = zip_files(page)
    assert files["result/copies/sample.bin"] == binary and files["result/copies/空.txt"] == b""
    assert files["summary.txt"] == b"2 files\n"
    assert "Copied 2 files" in page.locator("#log").text_content()
    assert json.loads(files["result/manifest.json"]) == [
        {"path": "sample.bin", "bytes": len(binary)},
        {"path": "空.txt", "bytes": 0},
    ]
    REPORT["checks"].append(
        dict(tool="inventory", files={k: file_hash(v) for k, v in files.items()})
    )
    duplicate = {"name": "same.dat", "buffer": b"x", "mimeType": "text/plain"}
    page.locator('[name="files"]').set_input_files([duplicate, duplicate])
    expect(page.locator("#message")).to_contain_text("文件重名")
    expect(page.locator("#zip")).to_be_hidden()
    print("ok binary, empty, generated outputs, logs, duplicate paths", flush=True)
    page.close()


def mixed_inputs(browser, folder):
    src = folder / "src"
    sample = folder / "start.go"
    tree(src, {"pack/demo.go": (DEMOS / "greet.go").read_bytes()})
    sample.write_bytes((DEMOS / "second.go").read_bytes())
    path = build(
        "gofmt-mixed",
        "--wasm",
        GO / "gofmt.wasm",
        "--notice",
        GO / "go/LICENSE",
        "-e",
        "gofmt -w src/",
        "-e",
        "gofmt start.go",
        "-e",
        "gofmt",
        "-s",
        src,
        "-s",
        sample,
    )
    page = open_app(browser, path)
    assert [s.strip() for s in page.get_by_role("tab").all_text_contents()] == [
        "文件夹",
        "文件",
        "粘贴文本",
    ]
    page.close()
    cases = [
        (1, {}, src / "pack/demo.go"),
        (2, {}, sample),
        (3, {"stdin": sample.read_text()}, sample),
        (1, {"inputs": [src]}, src / "pack/demo.go"),
        (2, {"inputs": [src / "pack/demo.go"]}, src / "pack/demo.go"),
    ]
    for task, overrides, reference in cases:
        record = {}
        results, _ = observe(browser, path, record, task=task, **overrides)
        expected = subprocess.check_output([GO / "go/bin/gofmt"], input=reference.read_bytes())
        assert record["requests"] == record["rc"] == 0, record
        assert list(results.values()) == [expected], (record, results)
        if task == 1:
            assert "src/pack/demo.go" in results, results
        REPORT["checks"].append(
            dict(tool="gofmt", task=task, argv=record["argv"], digest=file_hash(expected))
        )
    print("ok gofmt mixed tasks, nested folder, single file, stdin and replacements", flush=True)


if __name__ == "__main__":
    BUILD.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME"))
        REPORT["chromium"] = browser.version
        REPORT["reference"] = subprocess.check_output([RG, "--version"], text=True).splitlines()[0]
        search(browser, folder)
        if GO:
            REPORT["go"] = subprocess.check_output([GO / "go/bin/go", "version"], text=True).strip()
            REPORT["shfmt"] = subprocess.check_output(
                [GO / "gopath/bin/shfmt", "--version"], text=True
            ).strip()
            for tool in ("gofmt", "shfmt"):
                formatter(browser, folder, tool)
            inventory(browser, folder)
            mixed_inputs(browser, folder)
        browser.close()
    assert not REPORT["issues"], REPORT["issues"]
    (BUILD / "report.json").write_text(json.dumps(REPORT, ensure_ascii=False, indent=2) + "\n")
