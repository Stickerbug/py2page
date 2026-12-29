"""Exercise real page controls against Git, including a disposable smart HTTP remote."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from git_origin import git_origin
from playwright.sync_api import expect, sync_playwright

BUILD = Path(__file__).resolve().parents[1] / "build/repositories"
RESULT = {"issues": [], "checks": []}
ENV = {
    **os.environ,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.org",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.org",
}


def git(folder, *args):
    return subprocess.check_output(["git", *args], cwd=folder, env=ENV, timeout=45).decode().strip()


def build(name, *args):
    path = BUILD / (name + ".html")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "py2page",
            "build",
            "--tool",
            "git-repo",
            "--compact",
            "--language",
            "zh",
            "-o",
            path,
            *args,
        ],
        check=True,
    )
    return path


def wait(page):
    page.wait_for_selector("#client:not([inert]) #restore", timeout=60000)
    return page.locator(".client-feedback").text_content()


def click(page, key, expected=True):
    page.locator("#" + key).click()
    feedback = wait(page)
    if expected:
        assert not page.locator(".problem:visible").count(), feedback
    return feedback


def commit(page, title):
    click(page, "commit")
    page.fill("#commit-message", title)
    page.fill("#author", "Browser Tester")
    page.fill("#email", "browser@example.org")
    click(page, "submit-commit")
    expect(page.locator("#tab-history")).to_have_attribute("aria-pressed", "true")
    return page.evaluate("snapshot.head")


def edit(page, path, text):
    click(page, "new-file")
    page.fill("#edit-path", path)
    page.fill("#edit-content", text)
    click(page, "save-file")
    click(page, "stage-all")


def save(page, folder, name):
    with page.expect_download() as info:
        click(page, "export")
    file = folder / (name + ".zip")
    info.value.save_as(file)
    dest = folder / name
    with ZipFile(file) as z:
        assert z.testzip() is None
        for path in z.namelist():
            assert not path.startswith("/") and ".." not in path.split("/")
        z.extractall(dest)
    git(dest, "fsck", "--full")
    return file, dest


def workspace(browser, temp):
    html = build("workspace")
    RESULT["offline_html"] = {
        "bytes": html.stat().st_size,
        "sha256": hashlib.sha256(html.read_bytes()).hexdigest(),
    }
    page = browser.new_page(offline=True, viewport={"width": 1366, "height": 810})
    page.on("pageerror", lambda e: RESULT["issues"].append(str(e)[:180]))
    page.on(
        "request",
        lambda req: RESULT["issues"].append(req.url[:75]) if req.url.startswith("http") else None,
    )
    page.goto(html.as_uri())
    wait(page)
    assert page.locator(".client-diff .plus").count() == 2
    page.screenshot(path=BUILD / "repo.png")
    page.locator('.file-item input[aria-label="README.md"]').click()
    wait(page)
    rev = commit(page, "Change departure")
    archive, first = save(page, temp, "first")
    assert git(first, "rev-parse", "HEAD") == rev
    assert "08:30" in git(first, "show", "HEAD:README.md")
    assert git(first, "status", "--porcelain") == "?? notes.txt"
    RESULT["checks"].append("only selected file committed, object ID, status and git fsck")
    click(page, "init")
    click(page, "confirm")
    assert not page.evaluate("snapshot.head")
    with page.expect_file_chooser() as chooser:
        click(page, "restore")
    chooser.value.set_files(archive)
    click(page, "confirm")
    assert page.evaluate("snapshot.head") == rev
    RESULT["checks"].append("init, export and re-open ZIP")
    click(page, "stage-all")
    commit(page, "Include notes")
    click(page, "tab-branches")
    click(page, "new-branch")
    page.fill("#branch-name", "feature")
    click(page, "create-branch")
    click(page, "tab-files")
    edit(page, "notes/feature.md", "web branch\n")
    feature = commit(page, "Feature file")
    click(page, "tab-branches")
    page.locator(".commit-row").filter(has_text="main").get_by_text("切换").click()
    wait(page)
    assert page.evaluate("snapshot.branch") == "main"
    click(page, "tab-files")
    edit(page, "main.md", "main branch\n")
    base = commit(page, "Other branch")
    click(page, "tab-branches")
    page.locator(".commit-row").filter(has_text="feature").get_by_text("合并").click()
    click(page, "submit-commit")
    _, merged = save(page, temp, "merged")
    assert git(merged, "rev-parse", "HEAD^1") == base
    assert git(merged, "rev-parse", "HEAD^2") == feature
    assert (merged / "notes/feature.md").read_text() == "web branch\n"
    assert not git(merged, "status", "--porcelain")
    RESULT["checks"].append(
        "checkout and non-fast-forward merge, both parents, files and clean index"
    )
    click(page, "tab-files")
    page.set_viewport_size({"width": 360, "height": 800})
    click(page, "theme")
    page.screenshot(path=BUILD / "mobile.png", full_page=True)
    assert page.evaluate("document.body.scrollWidth<=innerWidth")
    RESULT["checks"].append("360 px layout")
    tree = temp / "example"
    (tree / "nested").mkdir(parents=True)
    (tree / "nested/sample.txt").write_text("local")
    (tree / ".env").write_text("excluded")
    with page.expect_file_chooser() as chooser:
        click(page, "folder")
    chooser.value.set_files(tree)
    click(page, "confirm")
    _, imported = save(page, temp, "directory")
    assert (imported / "nested/sample.txt").read_text() == "local"
    assert not (imported / ".env").exists()
    RESULT["checks"].append("working tree import with nested paths and excluded .env")
    assert not RESULT["issues"]
    page.close()


def remote(browser, temp):
    repo = temp / "local/project.git"
    git(temp, "init", "-b", "main", "--bare", str(repo))
    work = temp / "reference"
    git(temp, "init", "-b", "main", str(work))
    git(work, "remote", "add", "origin", str(repo))

    def publish(i):
        (work / "story.txt").write_text(f"revision {i}\n")
        git(work, "add", ".")
        git(work, "commit", "-m", f"native {i}")
        git(work, "push", "-q", "origin", "main")
        return git(work, "rev-parse", "HEAD")

    initial = publish(1)
    with git_origin(temp) as (site, log):
        html = build("connected", "-e", f"git clone {site}/local/project.git", "--git-extension")
        page = browser.new_page()
        page.on("pageerror", lambda e: RESULT["issues"].append(str(e)[:180]))
        page.goto(html.as_uri())
        wait(page)
        assert not log
        click(page, "tab-remote")
        expect(page.locator("#remote-repo")).to_have_value("local/project")
        RESULT["checks"].append("clone example fills repository before any network request")
        click(page, "git-clone")
        click(page, "confirm")
        assert page.evaluate("snapshot.head") == initial
        RESULT["checks"].append("clone from native git http-backend")
        new = publish(2)
        click(page, "tab-remote")
        click(page, "git-fetch")
        assert page.evaluate("snapshot.head") == initial
        assert page.evaluate("snapshot.remoteRefs.some(r=>r.oid=== '" + new + "')")
        click(page, "git-pull")
        assert page.evaluate("snapshot.head") == new
        RESULT["checks"].append("fetch updates tracking ref only, pull fast forwards")
        click(page, "tab-files")
        edit(page, "browser.txt", "Uploaded via git-receive-pack\n")
        revision = commit(page, "From the browser")
        click(page, "tab-remote")
        before = len(log)
        click(page, "git-push")
        click(page, "cancel-confirm")
        assert len(log) == before
        click(page, "git-push")
        click(page, "confirm")
        assert git(repo, "rev-parse", "main") == revision
        assert git(repo, "show", "main:browser.txt") == "Uploaded via git-receive-pack"
        git(repo, "fsck", "--full")
        RESULT["checks"].append(
            "cancel sends nothing, push updates native repository and fsck passes"
        )
        git(work, "pull", "-q", "--ff-only", "origin", "main")
        divergent = publish(3)
        click(page, "tab-files")
        edit(page, "parallel.md", "diverged\n")
        local = commit(page, "Local only")
        click(page, "tab-remote")
        click(page, "git-push")
        click(page, "confirm", False)
        expect(page.locator(".problem")).to_be_visible()
        assert git(repo, "rev-parse", "main") == divergent
        click(page, "git-pull", False)
        expect(page.locator(".problem")).to_be_visible()
        assert page.evaluate("snapshot.head") == local
        RESULT["checks"].append("non-fast-forward push and pull rejected, both heads preserved")
        RESULT["requests"] = log
        assert any(op == "OPTIONS" for op, _ in log)
        assert not RESULT["issues"]
        page.close()


def permission_fixture(browser, temp):
    """Exercise the exact packaged UI with simulated permission decisions on localhost."""
    root = temp / "fixture"
    git(temp, "init", "-b", "main", "--bare", str(root / "local/project.git"))
    assets = {}
    with git_origin(root, cors=False, assets=assets) as (site, log):
        html = build("permissions", "--git-origin", site, "--git-extension")
        with ZipFile(html.with_name("permissions-extension.zip")) as z:
            manifest = json.loads(z.read("manifest.json"))
            assert manifest["optional_host_permissions"] == ["http://127.0.0.1/*"]
            assert not {"host_permissions", "permissions", "content_scripts"} & manifest.keys()
            for key in ("index.html", "app.js", "worker.js"):
                assets[key] = z.read(key)
        page = browser.new_page()
        page.on("pageerror", lambda e: RESULT["issues"].append(str(e)[:180]))
        page.goto(html.as_uri())
        wait(page)
        page.fill("#remote-repo", "local/project")
        msg = click(page, "git-fetch", False)
        assert "跨域" in msg and not any(method == "POST" for method, _ in log), msg
        RESULT["checks"].append("file page reports missing server CORS without POST")
        page.close()
        log.clear()
        page = browser.new_page()
        page.on("pageerror", lambda e: RESULT["issues"].append(str(e)[:180]))
        # The managed test machine disallows unpacked extensions. This uses
        # localhost static assets only, with no real browser permissions.
        page.add_init_script("""
        window.allowed=false;
        Object.defineProperty(window.chrome??={},'permissions',{value:{
            request:async options=>{window.requested=options.origins;return window.allowed},
            remove:async options=>{window.allowed=false;return true}
        }});
        """)
        page.goto(site + "/index.html")
        wait(page)
        page.fill("#remote-repo", "local/project")
        click(page, "git-fetch", False)
        expect(page.locator(".problem")).to_be_visible()
        assert not log and page.evaluate("window.requested") == ["http://127.0.0.1/*"]
        page.evaluate("window.allowed=true")
        click(page, "git-fetch", False)
        assert log and log[0][1].startswith("/local/project.git/info/refs?")
        click(page, "revoke")
        assert not page.evaluate("window.allowed")
        assert not RESULT["issues"]
        RESULT["checks"].append(
            "packaged extension assets with simulated grant, denial and revoke on same-origin fixture"
        )
        page.close()


def main():
    BUILD.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME"))
        RESULT["chromium"] = browser.version
        for case in (workspace, remote, permission_fixture):
            if not sys.argv[1:] or case.__name__ in sys.argv[1:]:
                case(browser, Path(folder))
                print("passed", case.__name__, flush=True)
        browser.close()
    if not sys.argv[1:]:
        (BUILD / "report.json").write_text(json.dumps(RESULT, indent=2) + "\n")


if __name__ == "__main__":
    main()
