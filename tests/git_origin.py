"""A disposable smart HTTP origin for interoperability tests only. No application proxy."""

import os
import subprocess
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


@contextmanager
def git_origin(root, *, cors=True, assets=None):
    log = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def headers_for_test(self):
            if cors:
                self.send_header("Access-Control-Allow-Origin", "null")
                self.send_header(
                    "Access-Control-Allow-Headers", "authorization,content-type,git-protocol"
                )
                self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
            self.end_headers()

        def do_OPTIONS(self):
            log.append(("OPTIONS", self.path))
            self.send_response(204)
            self.headers_for_test()

        def do_GET(self):
            if assets and self.path in ("/index.html", "/app.js", "/worker.js"):
                self.send_response(200)
                self.send_header(
                    "Content-Type",
                    "text/html" if self.path.endswith(".html") else "text/javascript",
                )
                self.end_headers()
                self.wfile.write(assets[self.path[1:]])
                return
            log.append((self.command, self.path))
            endpoint = urlsplit(self.path)
            if endpoint.path not in {
                "/local/project.git/" + s
                for s in ("info/refs", "git-upload-pack", "git-receive-pack")
            }:
                return self.send_error(404)
            n = int(self.headers.get("content-length", 0))
            if n > 32 << 20 or n < 0:
                return self.send_error(413)
            env = dict(
                PATH=os.environ["PATH"],
                GIT_PROJECT_ROOT=str(root),
                GIT_HTTP_EXPORT_ALL="1",
                REMOTE_USER="local-test",
                REMOTE_ADDR="127.0.0.1",
                GIT_CONFIG_NOSYSTEM="1",
                REQUEST_METHOD=self.command,
                PATH_INFO=endpoint.path,
                QUERY_STRING=endpoint.query,
                CONTENT_TYPE=self.headers.get("Content-Type", ""),
                CONTENT_LENGTH=str(n),
            )
            reply = subprocess.run(
                ["git", "http-backend"],
                env=env,
                input=self.rfile.read(n),
                capture_output=True,
                check=True,
                timeout=20,
            )
            raw, body = reply.stdout.split(b"\r\n\r\n", 1)
            headers = dict(line.split(": ", 1) for line in raw.decode().splitlines())
            self.send_response(int(headers.pop("Status", "200").split()[0]))
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.headers_for_test()
            self.wfile.write(body)

        do_POST = do_GET

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", log
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
