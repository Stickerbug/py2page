"""A real loopback HTTP origin for file:// CORS and mock GitHub writes."""

import base64
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

BUILD = Path(__file__).resolve().parents[1] / "build/repositories"
READS = []
WRITES = []
OPTIONS = []
ISSUES = []


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, data):
        self.send_response(code)
        self.send_header("Access-Control-Allow-Origin", "null")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,PUT,PATCH,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "content-type,authorization")
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        if code != 204:
            self.wfile.write(json.dumps(data).encode())

    def do_OPTIONS(self):
        OPTIONS.append(self.path)
        self.reply(204, None)

    def do_GET(self):
        u = urlsplit(self.path)
        READS.append(self.path)
        items = [
            {
                "title": "<img src=x onerror=alert(1)>",
                "number": 3,
                "state": "open",
                "user": {"login": "local"},
            }
        ]
        if u.path == "/repos/local/project":
            data = {
                "full_name": "local/project",
                "stargazers_count": 120,
                "default_branch": "main",
                "language": "Go",
                "html_url": "https://github.com/local/project",
            }
        elif u.path.endswith("/contents/docs/old.txt"):
            data = {
                "sha": "a" * 40,
                "type": "file",
                "name": "old.txt",
                "size": 5,
                "encoding": "base64",
                "content": base64.b64encode(b"old\r\n").decode(),
            }
        elif u.path.endswith("/issues"):
            data = [*items, {"title": "Hidden PR", "pull_request": {}}]
        elif u.path.endswith("/actions/runs"):
            data = {"workflow_runs": [{"name": "Checks", "status": "completed"}]}
        elif u.path.endswith("/missing"):
            return self.reply(404, {"message": "Unknown repository"})
        else:
            data = items
        self.reply(200, data)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        WRITES.append(
            (
                self.command,
                self.path,
                body,
                self.headers.get("Authorization") == "Bearer simulated",
                "Cookie" in self.headers,
            )
        )
        if self.path.endswith("dispatches"):
            return self.reply(204, None)
        self.reply(201, {"ok": True, "received": body})

    do_PATCH = do_PUT = do_POST


def task(page, n, values):
    page.select_option("#task", str(n))
    for k, v in values.items():
        page.fill("#arg-" + k, v)


def submit(page, write=False, code=200):
    page.click("#send")
    if write:
        page.click("#confirm")
    expect(page.locator("#client .chip").filter(has_text="HTTP " + str(code))).to_be_visible(
        timeout=25000
    )


def build(name, args):
    path = BUILD / (name + ".html")
    subprocess.run(
        [sys.executable, "-m", "py2page", "build", *args, "--language", "zh", "-o", path],
        check=True,
    )
    return path.as_uri()


def check(browser, site):
    url = build("gh-local", ["--tool", "gh", "--api-base", site])
    page = browser.new_page(viewport={"width": 1366, "height": 810})
    page.on("pageerror", lambda e: ISSUES.append(str(e)))
    page.on(
        "request",
        lambda r: (
            ISSUES.append(r.url[:150])
            if r.url.startswith("http") and not r.url.startswith(site + "/")
            else None
        ),
    )
    page.goto(url)
    assert not READS and not WRITES
    repo = {"repo": "local/project"}
    task(page, 0, repo)
    submit(page)
    expect(page.locator(".api-results")).to_contain_text("120")
    with page.expect_download() as event:
        page.click("#save-json")
    assert json.loads(event.value.path().read_text())["full_name"] == "local/project"
    task(page, 1, {"per_page": "12"})
    submit(page)
    expect(page.locator("#response")).to_contain_text("<img")
    assert "Hidden PR" not in page.locator("#response").text_content()
    assert not page.locator("#response img").count()
    assert parse_qs(urlsplit(READS[-1]).query) == {"state": ["open"], "per_page": ["12"]}
    for i in (2, 3, 4, 5):
        task(page, i, {"owner": "local"} if i == 5 else {})
        submit(page)
    task(page, 6, {**repo, "title": "One", "body": "first"})
    page.locator("#access summary").click()
    page.fill("#api-token", "simulated")
    page.click("#send")
    expect(page.locator("#modal")).to_contain_text("local/project/issues")
    assert "simulated" not in page.locator("#modal").inner_text()
    page.click("#cancel-confirm")
    assert not WRITES
    submit(page, True, 201)
    assert WRITES[-1] == (
        "POST",
        "/repos/local/project/issues",
        {"title": "One", "body": "first"},
        True,
        False,
    )
    expect(page.locator("#api-token")).to_have_value("")
    task(page, 7, {"title": "Review", "head": "web"})
    submit(page, True, 201)
    assert WRITES[-1][2] == {"head": "web", "base": "main", "title": "Review"}
    task(page, 8, {"number": "7"})
    submit(page, True, 201)
    assert WRITES[-1][0:2] == ("PUT", "/repos/local/project/pulls/7/merge")
    task(page, 9, {"workflow": "build.yml"})
    submit(page, True, 204)
    task(page, 10, {"name": "test-project"})
    submit(page, True, 201)
    assert WRITES[-1][2]["private"] is True
    task(page, 11, {**repo, "path": "docs/example file.txt", "message": "First file"})
    page.set_input_files(
        "#arg-content", {"name": "data.txt", "mimeType": "text/plain", "buffer": b"demo bytes\n"}
    )
    submit(page, True, 201)
    assert WRITES[-1][0:2] == ("PUT", "/repos/local/project/contents/docs/example%20file.txt")
    assert base64.b64decode(WRITES[-1][2]["content"]) == b"demo bytes\n"
    page.set_input_files("#arg-content", [])
    page.fill("#arg-path", "docs/old.txt")
    page.fill("#arg-branch", "feature")
    page.click("#lookup-file")
    expect(page.locator("#file-editor")).to_have_value("old\n")
    expect(page.locator("#arg-sha")).to_have_value("a" * 40)
    assert READS[-1].endswith("old.txt?ref=feature")
    page.fill("#file-editor", "new\n")
    submit(page, True, 201)
    assert base64.b64decode(WRITES[-1][2]["content"]) == b"new\r\n"
    assert WRITES[-1][2]["sha"] == "a" * 40
    page.fill("#arg-path", "docs/another.txt")
    expect(page.locator("#arg-sha")).to_have_value("")
    expect(page.locator("#file-editor")).to_be_hidden()
    assert all(not w[3] and not w[4] for w in WRITES[1:])
    task(page, 0, {"repo": "local/missing"})
    page.click("#send")
    expect(page.locator(".problem")).to_contain_text("404")
    task(page, 1, repo)
    submit(page)
    page.set_viewport_size({"width": 360, "height": 810})
    page.click("#theme")
    assert page.evaluate("document.body.scrollWidth<=innerWidth")
    page.screenshot(path=BUILD / "gh-mobile.png", full_page=True)
    page.goto(
        build(
            "gh-examples",
            [
                "--api-base",
                site,
                "-e",
                "gh issue list -R local/project --limit 7",
                "-e",
                "gh api repos/local/project/pulls -X POST -f title=Example",
            ],
        )
    )
    submit(page)
    assert READS[-1].endswith("per_page=7")
    task(page, 1, {})
    submit(page, True, 201)
    assert WRITES[-1][:3] == ("POST", "/repos/local/project/pulls", {"title": "Example"})
    config = BUILD / "custom.toml"
    config.write_text(f'''tool="api"
api_base="{site}"
[[requests]]
title="Update"
method="PATCH"
path="items/{{item}}"
fields=[{{key="item",label="Name",value="first item"}},{{key="count",label="Count",value=3,kind="number"}}]
''')
    page.goto(build("custom", ["--config", config]))
    submit(page, True, 201)
    assert WRITES[-1][:3] == ("PATCH", "/items/first%20item", {"count": 3})
    assert OPTIONS and not ISSUES, ISSUES
    page.close()


def main():
    BUILD.mkdir(exist_ok=True, parents=True)
    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server, sync_playwright() as pw:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            browser = pw.chromium.launch(executable_path=os.getenv("CHROME"))
            check(browser, "http://127.0.0.1:" + str(server.server_port))
            report = dict(
                chromium=browser.version,
                origin="loopback simulation only",
                protocol="file:",
                profiles=12,
                reads=READS,
                writes=[dict(method=w[0], path=w[1]) for w in WRITES],
                preflights=OPTIONS,
                issues=ISSUES,
            )
            (BUILD / "api.json").write_text(json.dumps(report, indent=2) + "\n")
            print("ok", len(READS), "reads", len(WRITES), "writes")
            browser.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
