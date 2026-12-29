"""Opt-in, single-user loopback service for a narrowly scoped yt-dlp adapter."""

import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import BRAND
from .build import WEB
from .catalog import installed_video, render_catalog
from .video import DEPENDENCIES, FFMPEG, NATIVE_RULES

BASE = [
    "--ignore-config",
    "--no-plugin-dirs",
    "--no-remote-components",
    "--no-cache-dir",
    "--no-colors",
    "--newline",
    "--no-playlist",
    "--no-overwrites",
    "--playlist-end",
    "1",
    "--output",
    "media.%(ext)s",
]
MAX_RUN = 3600
IDLE = 900
SAMPLE_FILES = {
    "/sample.html": "text/html; charset=utf-8",
    "/sample.mp4": "video/mp4",
    "/sample.vtt": "text/vtt; charset=utf-8",
}


def source_url(value, sample):
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 2048
        or any(c.isspace() for c in value)
    ):
        raise ValueError("Enter a YouTube video URL")
    if value == sample:
        return sample
    parsed = urlsplit(value)
    host = parsed.netloc.lower()
    identifier = ""
    if parsed.scheme == "https":
        if host == "youtu.be":
            identifier = parsed.path.removeprefix("/")
        elif host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
            if parsed.path == "/watch":
                identifier = parse_qs(parsed.query).get("v", [""])[0]
            elif parsed.path.startswith(("/shorts/", "/live/", "/embed/")):
                identifier = parsed.path.split("/", 2)[2]
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", identifier):
        raise ValueError("Use a single HTTPS YouTube watch, Shorts or youtu.be link")
    return "https://www.youtube.com/watch?v=" + identifier


def arguments(body, sample, ffmpeg):
    """Only accept a flat mapping of reviewed options and one URL. Never accept argv."""
    if (
        not isinstance(body, dict)
        or set(body) != {"url", "options"}
        or not isinstance(body["options"], dict)
    ):
        raise ValueError("Expected one URL and named options")
    url = source_url(body["url"], sample)
    flags = body["options"]
    args = BASE.copy()
    for flag, value in flags.items():
        if flag not in NATIVE_RULES:
            raise ValueError("Option unavailable in native mode")
        if flag in DEPENDENCIES and not any(parent in flags for parent in DEPENDENCIES[flag]):
            raise ValueError(f"Missing prerequisite for {flag}")
        if flag in FFMPEG and not ffmpeg:
            raise ValueError("Install FFmpeg and ffprobe to use this option")
        if "--no-" + flag[2:] in flags:
            raise ValueError(f"Conflicting switches for {flag}")
        rule = NATIVE_RULES[flag]
        if rule is None:
            if value is not True:
                raise ValueError("Switches require true")
            if flag not in BASE:
                args.append(flag)
        else:
            if (
                not isinstance(value, str)
                or len(value) > 160
                or not (value in rule if isinstance(rule, tuple) else rule.fullmatch(value))
            ):
                raise ValueError(f"Invalid value for {flag}")
            args.extend([flag, value])
    if not ffmpeg and flags.get("--format", "best") != "best":
        raise ValueError("Use Best single file or install FFmpeg and ffprobe")
    if shutil.which("node") and not shutil.which("deno"):
        args.extend(["--js-runtimes", "node"])
    return [*args, "--", url]


def executable():
    if getattr(sys, "frozen", False):
        return [sys.executable, "--worker"]
    return [sys.executable, "-I", "-m", "yt_dlp"]


def terminate(proc):
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                [
                    str(Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"),
                    "/F",
                    "/T",
                    "/PID",
                    str(proc.pid),
                ],
                timeout=5,
                capture_output=True,
                check=False,
            )
            if proc.poll() is None:
                proc.kill()
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, subprocess.TimeoutExpired):
        if proc.poll() is None:
            proc.kill()


class Jobs:
    """One child at a time. Bounded logs, no general file server or shell."""

    def __init__(self, folder, sample):
        self.folder = folder
        self.sample = sample
        self.ffmpeg = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
        self.lock = threading.Lock()
        self.proc = None
        self.result = dict(state="idle")
        self.closed = False

    def status(self):
        with self.lock:
            return dict(self.result, folder=str(self.folder))

    def start(self, body):
        args = arguments(body, self.sample, self.ffmpeg)
        with self.lock:
            if self.proc or self.closed:
                raise ValueError("A job is already running or the session has closed")
            self.folder.mkdir(parents=True, exist_ok=True)
            work = Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"), dir=self.folder))
            self.proc = subprocess.Popen(
                [*executable(), *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                cwd=work,
                start_new_session=os.name != "nt",
                shell=False,
            )
            self.result = dict(state="running", directory=str(work), log="", files=[])
            threading.Thread(target=self.collect, args=(self.proc, work), daemon=True).start()

    def collect(self, proc, work):
        timer = threading.Timer(MAX_RUN, self.stop, args=(proc, "timeout"))
        timer.daemon = True
        timer.start()
        try:
            with proc.stdout as stream:
                while chunk := stream.read1(4096):
                    text = chunk.decode("utf8", "replace").replace("\r", "\n")
                    with self.lock:
                        self.result["log"] = (self.result["log"] + text)[-16000:]
            code = proc.wait()
            files = [
                p.name
                for p in sorted(work.iterdir())
                if p.is_file()
                and not p.is_symlink()
                and not p.name.endswith((".part", ".ytdl", ".temp"))
            ][:100]
            with self.lock:
                if self.result["state"] == "running":
                    self.result.update(
                        state="done" if code == 0 else "failed", exit=code, files=files
                    )
        except OSError as exc:
            terminate(proc)
            with self.lock:
                self.result.update(state="failed", log=str(exc))
        finally:
            timer.cancel()
            with self.lock:
                self.proc = None

    def stop(self, target=None, state="cancelled", *, close=False):
        with self.lock:
            self.closed |= close
            if (
                self.proc
                and (target is None or self.proc is target)
                and self.result["state"] == "running"
            ):
                terminate(self.proc)
                self.result.update(state=state)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, data=b"", mime="text/plain"):
        self.send_response(status)
        for name, value in {
            "Content-Type": mime,
            "Content-Length": str(len(data)),
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "Cross-Origin-Resource-Policy": "same-origin",
            "Cross-Origin-Opener-Policy": "same-origin",
            "X-Content-Type-Options": "nosniff",
        }.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def local(self):
        return self.headers.get_all("Host") == [self.server.host]

    def do_GET(self):
        if not self.local():
            return self.reply(403)
        if self.path == "/":
            return self.reply(200, self.server.page, "text/html; charset=utf-8")
        if mime := SAMPLE_FILES.get(self.path):
            return self.reply(200, (WEB / self.path[1:]).read_bytes(), mime)
        self.reply(204 if self.path == "/favicon.ico" else 404)

    do_HEAD = do_GET

    def do_POST(self):
        server = self.server
        if (
            not self.local()
            or self.headers.get_all("Origin") != [server.origin]
            or self.headers.get_content_type() != "application/json"
            or not secrets.compare_digest(
                self.headers.get("Authorization", "").encode(), server.auth
            )
            or self.headers.get("Transfer-Encoding")
        ):
            return self.reply(403)
        try:
            size = int(self.headers["Content-Length"] or "0")
            if not 1 <= size <= 16384:
                raise ValueError("Invalid request length")
            body = json.loads(self.rfile.read(size))
            server.last = time.monotonic()
            if self.path == "/run":
                server.jobs.start(body)
            elif self.path == "/cancel":
                server.jobs.stop()
            elif self.path == "/quit":
                server.jobs.stop(close=True)
            elif self.path != "/status":
                return self.reply(404)
            self.reply(200, json.dumps(server.jobs.status()).encode(), "application/json")
            if self.path == "/quit":
                server.closing = True
        except (ValueError, OSError, RecursionError) as exc:
            self.reply(400, json.dumps({"error": str(exc)[:240]}).encode(), "application/json")


class Server(ThreadingHTTPServer):
    allow_reuse_address = False

    def __init__(self, spec, folder):
        super().__init__(("127.0.0.1", 0), Handler)
        self.timeout = 0.5
        self.host = "127.0.0.1:" + str(self.server_port)
        self.origin = "http://" + self.host
        self.jobs = Jobs(folder, self.origin + "/sample.html")
        token = secrets.token_urlsafe(32)
        self.auth = ("Bearer " + token).encode()
        self.url = self.origin + "/#" + token
        self.last = time.monotonic()
        self.closing = False
        self.page = render_catalog(
            dict(
                spec,
                mode="native",
                ffmpeg=self.jobs.ffmpeg,
                javascript=bool(shutil.which("deno") or shutil.which("node")),
            )
        ).encode("utf8")

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(10)
        return sock, addr

    def run(self):
        try:
            while not self.closing and (self.jobs.proc or time.monotonic() - self.last < IDLE):
                self.handle_request()
        except KeyboardInterrupt:
            pass
        finally:
            self.jobs.stop(close=True)


def serve(language="en", folder=None, launch=True):
    spec = installed_video(language)
    folder = (folder or Path.home() / "Downloads" / BRAND).expanduser().resolve()
    with Server(spec, folder) as server:
        print("Private local session. Do not share the link. Ctrl+C to stop.", flush=True)
        print(server.url, flush=True)
        if launch:
            webbrowser.open(server.url)
        server.run()
    return 0
