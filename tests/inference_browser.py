"""Opt-in WASI tests. See docs/inference.md and docs/source.md for the two input layouts."""

import argparse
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
BUILD = HERE / "build/inferred"
EXAMPLES = HERE / "examples/commands"
# Each row holds the actual command, the expected download, and whether it writes a file.
# No program-specific builder metadata, label lists or field overrides.
CASES = {
    "qrcode": (
        [],
        [
            ("qrcode -s 320 -o card 'https://example.org'", "card.png", True),
            ("qrcode -i -s 640 -o inverted 'https://example.org'", "inverted.png", True),
        ],
    ),
    "gojq": (
        ["stock.json", "extra.json"],
        [
            ("gojq -r '.[] | select(.stock < 10) | .name' stock.json", "output.txt", False),
            ("gojq --yaml-output 'sort_by(.price)' stock.json", "output.yaml", False),
            ("gojq -c 'map(.price) | add' stock.json", "output.txt", False),
            ("gojq -s 'add' stock.json extra.json", "output.txt", False),
        ],
    ),
    "tomlv": (
        ["store.toml"],
        [
            ("tomlv -json store.toml", "output.json", False),
            ("tomlv -types store.toml", "output.txt", False),
        ],
    ),
    "esbuild": (
        ["card.js", "card.css"],
        [
            (
                "esbuild card.js --minify --target=es2018 --format=esm --charset=utf8 --legal-comments=none --outfile=compact.js",
                "compact.js",
                True,
            ),
            ("esbuild card.css --minify --outfile=compact.css", "compact.css", True),
        ],
    ),
    "yq": (
        ["store.yaml"],
        [
            ("yq -o=json '.products' store.yaml", "output.json", False),
            ("yq -o=csv '.products' store.yaml", "output.csv", False),
            ("yq -o=tsv '.products' store.yaml", "output.tsv", False),
        ],
    ),
}


SOURCE_ONLY = {
    "bars": (
        ["week.csv"],
        [
            (
                "bars week.csv --title 'Weekly orders' --color '#3659eb' --output chart.svg",
                "chart.svg",
                True,
            )
        ],
    ),
    "tomljson": (["store.toml"], [("tomljson store.toml", "result.json", False)]),
    "rg": (
        ["card.js"],
        [
            ("rg -n -e total .", "output.txt", False),
            ("rg -l -e total .", "output.txt", False),
            ("rg -c -e total .", "output.txt", False),
        ],
    ),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def build(root, name, path, source, help_file):
    samples, cases = (CASES | SOURCE_ONLY)[name]
    args = [
        sys.executable,
        "-m",
        "py2page",
        "build",
        "--compact",
        "--language",
        "zh",
        "--notice",
        root / "notices" / (name + ".txt"),
        "--json",
        "-o",
        path,
    ]
    if source:
        args += [
            EXAMPLES / "bars.rs" if name == "bars" else root / "source" / name,
            "--offline-build",
        ]
        if name == "rg":
            args.append("--trust-build")
        if name == "tomljson":
            args.extend(["--stdout", "result.json"])
    else:
        args.extend(["--wasm", root / "bin" / (name + ".wasm")])
    if help_file:
        args.extend(["--help-file", root / "help" / (name + ".txt")])
    for s in samples:
        args.extend(["--sample", EXAMPLES / s])
    for cmd, _, _ in cases:
        args.extend(["-e", cmd])
    spec = json.loads(subprocess.check_output(args))
    assert not spec["autorun"] and bool(spec.get("workspace")) == (name == "rg")
    if source:
        assert spec["compiler"]["compiled"] and spec["compiler"]["binary"] == name
        assert str(root) not in json.dumps(spec["compiler"])
    return spec


def test_page(browser, root, name, tmp, issues, reuse, source):
    path = tmp.parent / f"{name}.html"
    samples, cases = (CASES | SOURCE_ONLY)[name]
    print("testing", name, flush=True)
    help_file = name in (("gojq", "rg") if source else ("qrcode", "gojq"))
    if not reuse:
        spec = build(root, name, path, source, help_file)
    page = browser.new_page(
        offline=True, accept_downloads=True, viewport={"width": 1366, "height": 840}
    )
    page.on(
        "request",
        lambda r: issues.append(r.url[:180]) if r.url.startswith(("http:", "https:")) else None,
    )
    page.on("pageerror", lambda e: issues.append(str(e)[:200]))
    page.goto(path.as_uri(), timeout=90000)
    page.set_default_timeout(60000)
    for s in samples:
        shutil.copyfile(EXAMPLES / s, tmp / s)
    report = dict(
        bytes=path.stat().st_size,
        sha256=sha(path.read_bytes()),
        wasm_sha256=spec["engine"]["sha256"]
        if source
        else sha((root / "bin" / (name + ".wasm")).read_bytes()),
        help=help_file,
        tabs=page.locator("#tabs button").all_text_contents(),
        checks=[],
    )
    if source:
        report["compiler"] = spec["compiler"]
    assert len(set(report["tabs"])) == (len(cases) if len(cases) > 1 else 0), report
    print("tabs", report["tabs"], flush=True)
    if name == "esbuild":
        assert report["tabs"] == ["JS", "CSS"]
    if name == "yq":
        assert report["tabs"] == ["JSON", "CSV", "TSV"]
        assert page.locator('[name="-o"]').count() == 0
    if name == "rg":
        assert report["tabs"] == ["匹配行号", "匹配文件", "统计数量"]
    if name == "bars":
        expect(page.locator("#run")).to_contain_text("生成 SVG")

    def compare(cmd, filename, writes):
        # Run the hard-coded native fixture only, never output supplied by a page.
        expected = shlex.split(cmd)
        visible = shlex.split(page.locator("#command").text_content())
        assert visible == expected, (visible, expected)
        native = subprocess.run(
            [root / "bin" / name, *expected[1:]],
            check=True,
            cwd=tmp,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=35,
        )
        golden = (tmp / filename).read_bytes() if writes else native.stdout
        assert golden
        page.locator("#run").click()
        page.wait_for_selector("#message:visible,#save:visible", timeout=145000)
        assert page.locator("#save").is_visible(), page.locator("#log").text_content()[:600]
        assert page.evaluate("currentResult.rc") == native.returncode
        with page.expect_download() as d:
            page.locator("#save").click()
        content = d.value.path().read_bytes()
        assert d.value.suggested_filename == filename, (d.value.suggested_filename, filename)
        assert golden == content, (len(golden), len(content), golden[:120], content[:120])
        print("matched", name, filename, len(content), flush=True)
        report["checks"].append(
            dict(command=cmd, file=filename, bytes=len(content), sha256=sha(content))
        )
        return content

    for i, case in enumerate(cases):
        if i:
            if page.locator("#tabs").is_visible():
                page.locator("#tabs button").nth(i).click()
            else:
                page.locator("#task-picker").select_option(index=i)
            expect(page.locator("#save")).to_be_hidden()
        compare(*case)
        if i == (1 if name == "yq" else 0):
            page.mouse.move(2, 2)
            page.screenshot(path=tmp.parent / (name + ".png"), full_page=True)
            page.set_viewport_size({"width": 360, "height": 780})
            page.locator("#theme").click()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), name
            page.screenshot(path=tmp.parent / (name + "-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1366, "height": 840})
            page.locator("#theme").click()
        if name == "yq":
            assert page.locator("#canvas tr").count() == 7
        if name == "esbuild" and not i:
            assert page.locator("#extra .field").count() >= 1
        if name == "qrcode" and not i:
            page.locator('[name="-s"]').fill("256")
            page.locator('[name="arg1"]').fill("本机生成")
            png = compare("qrcode -s 256 -o card 本机生成", "card.png", True)
            assert int.from_bytes(png[16:20], "big") == 256
            page.locator("#reset").click()
    if name == "bars":
        page.locator('[name="--title"]').fill("订单 & 收入")
        page.locator('[data-color="#0b997e"]').click()
        body = compare(
            "bars week.csv --title '订单 & 收入' --color '#0b997e' --output chart.svg",
            "chart.svg",
            True,
        )
        assert b"&amp;" in body and b"#0b997e" in body
        expect(page.locator("#canvas img")).to_be_visible()
    if name == "yq":
        replacement = "products:\n  - {name: 新品, stock: 7}\n".encode()
        (tmp / "store.yaml").write_bytes(replacement)
        page.locator("input[type=file]").set_input_files(
            dict(name="替换.yaml", mimeType="text/yaml", buffer=replacement)
        )
        expect(page.locator("#save")).to_be_hidden()
        compare(*cases[2])
        page.locator("#tabs button").first.click()
        expect(page.locator(".drop strong")).to_have_text("替换.yaml")
        assert json.loads(compare(*cases[0])) == [{"name": "新品", "stock": 7}]
        page.locator("input[name=arg1]").fill(".[] | ]")
        page.locator("#run").click()
        expect(page.locator("#message")).to_be_visible(timeout=65000)
        expect(page.locator("#save")).to_be_hidden()
    assert not issues, issues
    page.close()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("programs", nargs="*")
    parser.add_argument("--reuse", action="store_true")
    parser.add_argument(
        "--source",
        action="store_true",
        help="Compile the reviewed sources in ROOT/source. This runs Cargo scripts for rg.",
    )
    args = parser.parse_args()
    if args.source and args.reuse:
        parser.error("--source always compiles the sources")
    suite = CASES | SOURCE_ONLY if args.source else CASES
    if set(args.programs) - suite.keys():
        parser.error("Choose programs from " + ", ".join(suite))
    folder_root = HERE / "build/compiled" if args.source else BUILD
    folder_root.mkdir(exist_ok=True, parents=True)
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=os.getenv("CHROME"))
        report = dict(
            offline=True,
            protocol="file:",
            chromium=b.version,
            comparison="bytes",
            issues=[],
            tools={},
        )
        for name in args.programs or suite:
            with tempfile.TemporaryDirectory(dir=folder_root) as folder:
                report["tools"][name] = test_page(
                    b,
                    args.root.resolve(),
                    name,
                    Path(folder),
                    report["issues"],
                    args.reuse,
                    args.source,
                )
        b.close()
    (folder_root / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    )


if __name__ == "__main__":
    main()
