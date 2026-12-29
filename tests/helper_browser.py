"""Test Python → packaged jq and WASI via the actual offline page, without a host service."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from browser import BUILD
from playwright.sync_api import sync_playwright
from task_browser import build

from py2page.verify import observe

GO = b'package main\nfunc main(){println("hello")}\n'

# No host executable or shell is passed through. The guest deliberately uses PATH
# lookup, manually closed pipes, redirected files and nonzero child exit codes.
SCRIPT = r"""
import subprocess as sp
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Thread

data = []
with ThreadPoolExecutor(max_workers=2, initializer=data.append, initargs=("start",)) as pool:
    assert list(pool.map(str.upper, ["cat","dog"])) == ["CAT", "DOG"]
    err = pool.submit(int, "false")
    assert isinstance(err.exception(), ValueError)

def stream():
    child.stdin.write('{"name": "樹"}')
    child.stdin.close()
    data.append(child.stdout.read())

with sp.Popen([shutil.which("jq"), "-r", ".name"], stdin=sp.PIPE, stdout=sp.PIPE, text=True) as child:
    task = Thread(target=stream)
    task.start()
    task.join()
    assert not task.is_alive()
    assert child.wait() == 0

assert data == ["start", "樹\n"], data
assert sp.run(["jq", "."], input=b"{", capture_output=True).returncode != 0
Path("lookup.json").write_text('{"city":"Paris"}')
assert sp.check_output(["jq", "-r", "--arg", "key","city", ".[$key]", "lookup.json"]) == b"Paris\n"
Path("lookup.json").unlink()
source = Path("main.go")
stdin = sp.check_output(["gofmt"], input=source.read_bytes())
p = sp.run(["gofmt", "-w", source], capture_output=True, check=True)
assert p.stdout == p.stderr == b""
assert source.read_bytes() == stdin

script = Path("picked.py")
script.write_text("import os\nimport abc\n\ndef f(x,y):return x+y\n")
config = Path("checks.toml")
config.write_text('[lint]\nselect=["F401"]\n')
def ruff(*args, **kw):
    return sp.run(["ruff",*args],capture_output=True,text=True,**kw)

result=ruff("check","--config",config,script)
assert result.returncode==1 and "F401" in result.stdout, result
assert ruff("check","--fix",script).returncode==2
assert ruff("format","--check",script).returncode==1
assert ruff("check","--config",config,"--fix","--unsafe-fixes",script).returncode==0
assert ruff("format","--config","line-length=60",".").returncode==0
assert script.read_text().strip()=="def f(x, y):\n    return x + y",script.read_text()
assert ruff("format","--check",script).returncode==0
assert ruff("format","-",input="a=1").stdout=="a = 1\n"
assert ruff("format","--config","/not/a/real/path.toml",script).returncode==2
script.unlink()
config.unlink()
"""


OCR = """
from pathlib import Path
import subprocess
import sys

from PIL import Image
import pytesseract as ocr

path = sys.argv[1]
assert ocr.get_languages() == ["eng"]
assert ocr.get_tesseract_version().major == 5
data = ocr.image_to_data(path,config="--psm 7",output_type=ocr.Output.DICT)
assert data["text"][-2:] == ["Postcard", "728"], data
with Image.open(path) as img:
    assert ocr.image_to_string(img, config="--psm 7").strip() == "Postcard 728"
    text, tsv, hocr, box, pdf = ocr.run_and_get_multiple_output(
        img, extensions=["txt", "tsv", "hocr", "box", "pdf"]
    )
    assert "Postcard" in text and "Postcard" in tsv and b"ocr_page" in hocr
    assert box.startswith("P ") and pdf.startswith(b"%PDF-")
answer = subprocess.check_output(
    ["tesseract","stdin","stdout","--psm","7","-c","tessedit_char_whitelist=0123456789"],
    input=Path(path).read_bytes(),
)
assert answer.strip() == b"728", answer
for opt, reason in [
    (["-l", "fra"], b"Missing language"),
    (["--psm", "0"], b"page segmentation"),
    (["--tessdata-dir", "/"], b"Unsupported"),
]:
    failed = subprocess.run(["tesseract", path, "out", *opt], capture_output=True)
    assert failed.returncode and reason in failed.stderr, failed.stderr
assert list(Path(".").iterdir()) == [Path(path)]
print("Postcard 728")
"""


def ocr(browser, root):
    script = root / "scan.py"
    script.write_text(OCR, encoding="utf-8")
    sample = Path(__file__).resolve().parents[1] / "examples/documents/ocr/postcard.jpg"
    page, spec = build(
        "ocr-helper",
        "build",
        script,
        "-s",
        sample,
        "-e",
        "python scan.py postcard.jpg",
        "--helper-tool",
        "tesseract",
        "--with",
        "pytesseract==0.3.13",
        "--compact",
        "--timeout",
        "120",
    )
    assert list(spec["helpers"]["tools"]["tesseract"]["models"]) == ["eng"]
    result = {}
    files, log = observe(browser, page, result, inputs=[sample])
    assert result["requests"] == result["rc"] == 0, (result, log)
    assert files == {"output.txt": b"Postcard 728\n"}, files
    print("PASS pytesseract image, scratch files, OCR outputs, stdin and invalid options")


def main():
    BUILD.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        root = Path(tmp)
        script = root / "format.py"
        script.write_text(SCRIPT, encoding="utf-8")
        go = root / "main.go"
        go.write_bytes(GO)
        if len(sys.argv) > 1:
            wasm = Path(sys.argv[1]).resolve()
        else:
            wasm = root / "gofmt.wasm"
            subprocess.run(
                ["go", "build", "-o", wasm, "cmd/gofmt"],
                check=True,
                env=dict(os.environ, GOOS="wasip1", GOARCH="wasm", GOTOOLCHAIN="local"),
            )
        page, spec = build(
            "packaged-tools",
            "build",
            script,
            "-s",
            go,
            "-e",
            "python format.py main.go",
            "--helper-tool",
            "jq",
            "--helper-tool",
            "ruff",
            "--helper-wasm",
            wasm,
            "--serial-threads",
            "--compact",
            "--fast-start",
            "--timeout",
            "120",
        )
        tools = spec["helpers"]["tools"]
        assert tools["jq"]["kind"] == "builtin" and tools["gofmt"]["kind"] == "wasi"
        assert tools["ruff"]["kind"] == "builtin"
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        result = {}
        try:
            files, log = observe(browser, page, result)
            assert result["requests"] == result["rc"] == 0, (result, log)
            assert files == {"main.go": subprocess.check_output(["gofmt"], input=GO)}, files
            print(
                "PASS Ruff fixes and formatting, jq, serial jobs and WASI gofmt parity",
                browser.version,
            )
            ocr(browser, root)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
