"""Exercise the GitHub workspace in Chromium. All requests must stay on loopback."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from github_origin import github_origin
from playwright.sync_api import expect, sync_playwright
from repository_browser import click, commit, edit, git, save, wait

BUILD = Path(__file__).resolve().parents[1] / "build/github"
checks = []


def passed(name):
    print("passed", name, flush=True)
    checks.append(name)


def build(site):
    html = BUILD / "github.html"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "py2page",
            "build",
            "--compact",
            "--language",
            "zh",
            "-e",
            "gh repo clone local/project",
            "--api-base",
            site,
            "-o",
            html,
        ],
        check=True,
    )
    return html


def select(page, path):
    page.locator(".file-item button").filter(has_text=path).click()
    page.wait_for_function(
        "path => !active && document.querySelector('.panel-head + .client-diff')?.previousElementSibling?.innerText.includes(path)",
        arg=path,
    )


def replace(page, path, content):
    select(page, path)
    click(page, "edit")
    page.fill("#edit-content", content)
    click(page, "save-file")


def publish(page, *, branch="", success=True, cancel=False):
    page.fill("#remote-token", "simulated")
    page.select_option("#gh-target", "new" if branch else "current")
    if branch:
        page.fill("#gh-new-branch", branch)
    click(page, "gh-publish")
    expect(page.locator("#modal")).to_contain_text("local/project")
    assert "simulated" not in page.locator("#modal").inner_text()
    if cancel:
        click(page, "cancel-confirm")
        return
    message = click(page, "confirm", success)
    assert page.input_value("#remote-token") == ""
    if not success:
        expect(page.locator(".problem")).to_be_visible()
        print("observed", message)
    return message


def exercise(page, site, fixture, folder):
    html = build(site)
    page.goto(html.as_uri())
    wait(page)
    expect(page.locator("#remote-repo")).to_have_value("local/project")
    assert not fixture.requests
    page.fill("#remote-repo", "https://github.com/local/project.git")
    fixture.truncated = True
    assert "目录树" in click(page, "gh-list", False)
    fixture.truncated = False
    click(page, "gh-list")
    page.get_by_role("checkbox", name="untouched.txt").uncheck()
    fixture.corrupt = True
    assert "对象 ID" in click(page, "gh-open", False)
    fixture.corrupt = False
    fixture.delay.set()
    with page.expect_request("**/git/blobs/*"):
        page.click("#gh-open")
    page.click("#stop-request")
    assert "停止" in wait(page)
    fixture.delay.clear()
    fixture.cancel.set()
    assert page.locator("#gh-open").is_visible()
    click(page, "gh-open")
    assert page.evaluate("snapshot.files.length") == 3
    assert not page.evaluate("snapshot.github.all")
    passed("No requests on open, reject truncated trees and corrupt blobs, cancel then retry")

    # Commit twice offline, leave an uncommitted edit, and restore on a blank page.
    page.context.set_offline(True)
    count = len(fixture.requests)
    initial = fixture.tip()
    replace(page, "README.md", "Reviewed locally\n")
    replace(page, "run.sh", "#!/bin/sh\necho 2\n")
    select(page, "notes/old.txt")
    click(page, "delete")
    click(page, "confirm")
    click(page, "stage-all")
    commit(page, "Refresh installation")
    click(page, "tab-files")
    with page.expect_file_chooser() as chooser:
        click(page, "upload")
    chooser.value.set_files(
        {"name": "sample.bin", "mimeType": "application/octet-stream", "buffer": b"\0\xff\x01"}
    )
    wait(page)
    edit(page, "notes/新 文件.md", "Extra notes\n")
    local = commit(page, "Add two files")
    click(page, "tab-files")
    replace(page, "README.md", "Uncommitted local changes\n")
    archive, tree = save(page, folder, "saved")
    assert git(tree, "rev-parse", "HEAD") == local
    with ZipFile(archive) as z:
        assert "simulated" not in z.read(".git/py2page-github.json").decode()
        assert z.getinfo("run.sh").external_attr >> 16 == 0o100755
    page.reload()
    wait(page)
    with page.expect_file_chooser() as chooser:
        click(page, "restore")
    chooser.value.set_files(archive)
    click(page, "confirm")
    assert page.evaluate("snapshot.head") == local
    assert page.evaluate("snapshot.github.changes.length") == 5
    assert page.evaluate("dirty(snapshot).map(f=>f.path)") == ["README.md"]
    assert len(fixture.requests) == count
    passed(
        "Two offline commits and a ZIP round trip preserve pending edits, executable files and the remote anchor"
    )
    click(page, "tab-remote")
    page.locator(".gh-changes button").filter(has_text="README.md").click()
    expect(page.locator(".gh-diff .plus")).to_contain_text("Reviewed locally")
    expect(page.locator(".gh-diff")).not_to_contain_text("Uncommitted")
    page.keyboard.press("Escape")
    page.locator(".gh-changes button").filter(has_text="notes/old.txt").click()
    expect(page.locator(".gh-diff .minus")).to_contain_text("archive")
    page.keyboard.press("Escape")
    assert len(fixture.requests) == count
    passed("Offline review shows committed versions and deletions, excluding later edits")
    page.context.set_offline(False)
    page.fill("#gh-message", "One change from the browser")
    page.screenshot(path=BUILD / "review.png", full_page=True)
    publish(page, cancel=True)
    assert len(fixture.requests) == count
    fixture.reject_tree = True
    assert "预期之外" in publish(page, success=False)
    assert fixture.tip() == initial
    fixture.reject_tree = False
    assert "GitHub" in publish(page)
    published = fixture.tip()
    assert published != initial and fixture.git("rev-parse", "main^") == initial
    assert fixture.git("log", "-1", "--format=%s", published) == "One change from the browser"
    assert fixture.git("show", "main:README.md", raw=True) == b"Reviewed locally\r\n"
    assert fixture.git("show", "main:run.sh") == "#!/bin/sh\necho 2"
    assert fixture.git("ls-tree", "main", "run.sh").startswith("100755")
    assert fixture.git("show", "main:untouched.txt") == "Do not overwrite"
    assert fixture.git("show", "main:sample.bin", raw=True) == b"\0\xff\x01"
    assert fixture.git("show", "main:notes/新 文件.md") == "Extra notes"
    assert not fixture.git("ls-tree", "main", "notes/old.txt")
    assert page.evaluate("snapshot.github.base") == published
    assert not page.evaluate("snapshot.github.changes")
    assert page.locator("#gh-pull").is_disabled()
    passed(
        "Cancel sends nothing. Unexpected server tree refused. One native commit contains only the five reviewed changes"
    )

    # Return the working tree to its committed state, then refresh one changed blob.
    click(page, "tab-files")
    replace(page, "README.md", "Reviewed locally\n")
    click(page, "tab-remote")
    next_sha = fixture.advance()
    assert next_sha[:10] in click(page, "gh-check")
    assert page.evaluate("snapshot.github.base") == published
    start = len(fixture.requests)
    click(page, "gh-pull")
    assert page.evaluate("snapshot.github.base") == next_sha
    assert (
        len(
            [
                p
                for method, p in fixture.requests[start:]
                if method == "GET" and p.startswith("/git/blobs/")
            ]
        )
        == 1
    )
    _, refreshed = save(page, folder, "refreshed")
    assert (refreshed / "README.md").read_bytes() == b"Updated remotely\n"
    assert not (refreshed / "untouched.txt").exists()
    passed("Check leaves the snapshot alone, refresh downloads only the changed selected blob")
    click(page, "tab-files")
    edit(page, "notes/feature.txt", "Local revision\n")
    commit(page, "Feature")
    click(page, "gh-ready")
    fixture.rewrite = True
    assert "拒绝" in publish(page, success=False)
    fixture.rewrite = False
    other = fixture.tip()
    assert other != next_sha
    count = len(fixture.requests)
    assert "远端已更新" in publish(page, success=False)
    assert all(method in ("OPTIONS", "GET") for method, _ in fixture.requests[count:])
    assert page.evaluate("snapshot.github.base") == next_sha
    publish(page, branch="feature/safe")
    assert fixture.tip() == other
    assert fixture.git("rev-parse", "feature/safe^") == next_sha
    assert fixture.git("show", "feature/safe:notes/feature.txt") == "Local revision"
    assert page.evaluate("snapshot.github.branch") == "feature/safe"
    passed(
        "Concurrent writer wins. Stale publication rejected before uploading. New branch preserves both versions"
    )
    click(page, "tab-files")
    edit(page, "untouched.txt", "This path already exists remotely")
    commit(page, "Path collision")
    click(page, "gh-ready")
    count = len(fixture.requests)
    assert "同名" in publish(page, success=False)
    assert all(method in ("OPTIONS", "GET") for method, _ in fixture.requests[count:])
    assert fixture.git("show", "feature/safe:untouched.txt") == "Do not overwrite"
    click(page, "tab-files")
    select(page, "untouched.txt")
    click(page, "rename")
    page.fill("#rename-path", "notes/local-copy.txt")
    click(page, "save-rename")
    click(page, "stage-all")
    commit(page, "Move local file")
    click(page, "gh-ready")
    assert page.evaluate("snapshot.github.changes.map(f=>f.path)") == ["notes/local-copy.txt"]
    publish(page)
    assert fixture.git("show", "feature/safe:untouched.txt") == "Do not overwrite"
    assert (
        fixture.git("show", "feature/safe:notes/local-copy.txt")
        == "This path already exists remotely"
    )
    fixture.git("fsck", "--full")
    page.set_viewport_size(dict(width=360, height=780))
    page.click("#theme")
    page.screenshot(path=BUILD / "mobile.png", full_page=True)
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert any(method == "OPTIONS" for method, _ in fixture.requests)
    passed(
        "Unselected path protected, renamed local copy committed. Native git fsck, CORS preflights and 360 px dark layout"
    )


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        folder = Path(tmp)
        with github_origin(folder / "repository") as (site, fixture):
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROME"))
            page = browser.new_page(viewport=dict(width=1366, height=810))
            issues = []
            page.on("pageerror", lambda error: issues.append(str(error)))
            page.on(
                "request",
                lambda r: (
                    issues.append(r.url[:120])
                    if r.url.startswith("http") and not r.url.startswith(site + "/")
                    else None
                ),
            )
            try:
                exercise(page, site, fixture, folder)
            except Exception:
                print("page errors", issues)
                print(page.locator("body").inner_text()[:650])
                raise
            assert not issues
            (BUILD / "report.json").write_text(
                json.dumps(
                    dict(
                        chromium=browser.version,
                        origin="loopback only, Git Data API fixture using native Git",
                        checks=checks,
                        issues=issues,
                    ),
                    indent=2,
                )
                + "\n"
            )
            browser.close()


if __name__ == "__main__":
    main()
