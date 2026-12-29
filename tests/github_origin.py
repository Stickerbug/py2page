"""A loopback Git Data API backed by native Git. No network outside the test machine."""

import base64
import json
import subprocess
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from repository_browser import ENV


class Origin:
    """Materialize blobs, trees and commits so tests can inspect real object IDs."""

    def __init__(self, path):
        self.path = path
        self.requests = []
        self.reject_tree = self.rewrite = self.truncated = self.corrupt = False
        self.cancel = threading.Event()
        self.delay = threading.Event()
        path.mkdir()
        self.git("init", "-b", "main")
        (path / "README.md").write_bytes(b"First version\r\n")
        (path / "run.sh").write_bytes(b"#!/bin/sh\necho 1\n")
        (path / "run.sh").chmod(0o755)
        (path / "notes").mkdir()
        (path / "notes/old.txt").write_text("archive\n")
        (path / "untouched.txt").write_text("Do not overwrite\n")
        self.git("add", ".")
        self.git("commit", "-m", "Source")

    def git(self, *args, data=None, raw=False, index=False):
        env = dict(ENV)
        if index:
            env["GIT_INDEX_FILE"] = str(self.path / ".git/api-index")
        result = subprocess.check_output(
            ["git", *args], cwd=self.path, input=data, env=env, timeout=20
        )
        return result if raw else result.decode().strip()

    def tip(self, branch="main"):
        return self.git("rev-parse", "refs/heads/" + branch)

    def tree(self, sha):
        entries = []
        for row in self.git("ls-tree", "-l", "-rtz", sha, raw=True).split(b"\0"):
            if not row:
                continue
            metadata, path = row.decode().split("\t", 1)
            mode, kind, oid, size = metadata.split()
            item = dict(mode=mode, type=kind, sha=oid, path=path)
            if size != "-":
                item["size"] = int(size)
            entries.append(item)
        return dict(sha=sha, tree=entries, truncated=self.truncated)

    def update_tree(self, body):
        self.git("read-tree", body["base_tree"], index=True)
        for entry in body["tree"]:
            path = entry["path"]
            if entry["sha"] is None:
                self.git("update-index", "--force-remove", "--", path, index=True)
            else:
                self.git(
                    "update-index",
                    "--add",
                    "--cacheinfo",
                    entry["mode"],
                    entry["sha"],
                    path,
                    index=True,
                )
        if self.reject_tree:
            self.git("update-index", "--force-remove", "--", "untouched.txt", index=True)
        return self.git("write-tree", index=True)

    def advance(self, path="README.md", content=b"Updated remotely\n"):
        old = self.tip()
        tree = self.git("rev-parse", old + "^{tree}")
        blob = self.git("hash-object", "-w", "--stdin", data=content)
        newtree = self.update_tree(
            {"base_tree": tree, "tree": [dict(mode="100644", path=path, sha=blob)]}
        )
        commit = self.git("commit-tree", newtree, "-p", old, "-m", "Other writer")
        self.git("update-ref", "refs/heads/main", commit, old)
        return commit

    def dispatch(self, method, path, body):
        rest, _, oid = path.rpartition("/")
        if method == "GET":
            if not path:
                return 200, {"default_branch": "main"}
            if path.startswith("/git/ref/heads/"):
                branch = path.removeprefix("/git/ref/heads/")
                return 200, dict(
                    ref="refs/heads/" + branch, object=dict(type="commit", sha=self.tip(branch))
                )
            if rest == "/git/commits":
                return 200, dict(sha=oid, tree=dict(sha=self.git("rev-parse", oid + "^{tree}")))
            if rest == "/git/trees":
                return 200, self.tree(oid)
            if rest == "/git/blobs":
                if self.delay.is_set():
                    self.cancel.wait(5)
                data = self.git("cat-file", "blob", oid, raw=True)
                if self.corrupt:
                    data = b"x" * len(data)
                return 200, dict(
                    sha=oid, encoding="base64", content=base64.b64encode(data).decode()
                )
        if method == "POST":
            if path == "/git/blobs":
                assert body["encoding"] == "base64"
                blob = self.git(
                    "hash-object",
                    "-w",
                    "--stdin",
                    data=base64.b64decode(body["content"], validate=True),
                )
                return 201, dict(sha=blob)
            if path == "/git/trees":
                return 201, dict(sha=self.update_tree(body))
            if path == "/git/commits":
                assert len(body["parents"]) == 1
                parent = body["parents"][0]
                revision = self.git(
                    "commit-tree", body["tree"], "-p", parent, "-m", body["message"]
                )
                return 201, dict(
                    sha=revision, parents=[dict(sha=parent)], tree=dict(sha=body["tree"])
                )
            if path == "/git/refs":
                ref = body["ref"]
                assert ref.startswith("refs/heads/")
                self.git("update-ref", ref, body["sha"], "0" * 40)
                return 201, dict(ref=ref, object=dict(sha=body["sha"]))
        if method == "PATCH" and path.startswith("/git/refs/heads/"):
            assert body["force"] is False
            branch = path.removeprefix("/git/refs/heads/")
            if self.rewrite:
                self.advance()
            old = self.tip(branch)
            if self.git("rev-parse", body["sha"] + "^") != old:
                return 422, dict(message="Not a fast forward")
            self.git("update-ref", "refs/heads/" + branch, body["sha"], old)
            return 200, dict(ref="refs/heads/" + branch, object=dict(sha=body["sha"]))
        return 404, {}


@contextmanager
def github_origin(path):
    fixture = Origin(path)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def respond(self):
            method = self.command
            path = unquote(urlsplit(self.path).path)
            body = json.loads(
                self.rfile.read(int(self.headers.get("content-length", "0"))) or b"{}"
            )
            assert path.startswith("/repos/local/project") and "Cookie" not in self.headers
            route = path.removeprefix("/repos/local/project")
            fixture.requests.append((method, route))
            if method == "OPTIONS":
                status, data = 204, None
            elif method != "GET" and self.headers.get("Authorization") != "Bearer simulated":
                status, data = 401, {}
            else:
                status, data = fixture.dispatch(method, route, body)
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "null")
            self.send_header("Access-Control-Allow-Methods", "GET,POST,PATCH,OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "authorization,content-type")
            self.end_headers()
            if data is not None:
                try:
                    self.wfile.write(json.dumps(data).encode())
                except (BrokenPipeError, ConnectionResetError):
                    pass

        do_GET = do_POST = do_PATCH = do_OPTIONS = respond

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}", fixture
    finally:
        fixture.cancel.set()
        httpd.shutdown()
        httpd.server_close()
        thread.join()
