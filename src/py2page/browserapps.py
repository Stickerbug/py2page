"""Browser Git and declarative HTTPS clients. Never run the supplied command."""

import gzip
import hashlib
import json
import re
import shlex
from importlib.metadata import version
from urllib.parse import urlsplit

from . import BRAND
from .assets import encode
from .build import ROOT, WEB, Prepared, app_template, content_policy, embed_data

LIBRARIES = {
    "buffer-6.0.3.js": "6807def2972aa21b4f2716da6c68181073a11bac154d30ea971b31a6297a045e",
    "isomorphic-git-1.45.16.js": "c11c031ceeb43d14e37e3e210bba619a2db3db7814ffef4ba689e775ff735345",
    "fflate-full-0.8.2.js": "c3b34f2e9f5e74d4d7d64e01cac7a0c01954c6c406414d42185c7b53d6875ddf",
}
GIT_LOCAL = ("init", "status", "add", "commit", "log", "branch", "checkout", "merge")
GIT_REMOTE = ("clone", "fetch", "pull", "push")


def origin(value):
    """Only a single explicit site. Loopback HTTP is useful for local development."""
    if not isinstance(value, str) or not re.fullmatch(r"https?://[a-zA-Z0-9.-]+(?::\d+)?/?", value):
        raise ValueError("Specify one HTTPS origin without a path, credentials or query")
    url = urlsplit(value)
    if url.port == 0 or any(
        not re.fullmatch(r"[A-Za-z0-9][-A-Za-z0-9]*", label) for label in url.hostname.split(".")
    ):
        raise ValueError("Invalid host")
    if url.scheme != "https" and url.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("Use HTTPS outside loopback")
    return value.rstrip("/").lower()


def repository_name(value):
    if not re.fullmatch(r"[A-Za-z0-9_-][\w.-]*/[\w-][\w.-]*", value, re.ASCII):
        raise ValueError("Use OWNER/REPOSITORY")
    return value.removesuffix(".git")


def git_defaults(cfg, examples):
    preset = {}
    target = cfg.get("git_origin")
    for example in examples:
        match shlex.split(example):
            case ["git", "init", "-b" | "--initial-branch", name]:
                preset["branch"] = name
            case ["git", "commit", "-m" | "--message", message]:
                preset["message"] = message
            case ["git", "clone", url]:
                parsed = urlsplit(url)
                if parsed.query or parsed.fragment or not url.endswith(".git"):
                    raise ValueError("Use git clone https://host/owner/repository.git")
                site = origin(f"{parsed.scheme}://{parsed.netloc}")
                if target and site != origin(target):
                    raise ValueError("Git commands must share one origin")
                target = site
                preset["repo"] = repository_name(parsed.path.removeprefix("/"))
            case ["git", "fetch" | "pull" | "push", "origin", name]:
                preset["remoteBranch"] = name
            case ["git", "branch", name] | ["git", "checkout", "-b", name]:
                preset["newBranch"] = name
            case ["git", "add", "."] | ["git", "log", "--oneline"]:
                pass
            case ["git", action] if action in (*GIT_LOCAL, *GIT_REMOTE):
                pass
            case _:
                raise ValueError("Unsupported repository example. See docs/repository.md")
    if cfg.get("git_extension") and not target:
        target = "https://github.com"
    if not target and any(shlex.split(ex)[1] in GIT_REMOTE for ex in examples):
        raise ValueError(
            "Set --git-origin https://HOST or --git-extension for remote Git operations"
        )
    for field in ("branch", "remoteBranch", "newBranch"):
        if field in preset and (
            not re.fullmatch(r"[\w][\w./-]{0,119}", preset[field], re.ASCII)
            or ".." in preset[field]
            or preset[field] == "HEAD"
            or any(
                not s or s.startswith(".") or s.endswith((".", ".lock"))
                for s in preset[field].split("/")
            )
        ):
            raise ValueError("Use a simple branch name")
    return origin(target) if target else "", preset


def github_defaults(examples):
    """Select a repository and branch. Never turn a clone example into a build-time request."""
    commands = []
    project = None
    for example in examples:
        match shlex.split(example):
            case ["gh", "repo", "clone", repo, *options]:
                if options:
                    match options:
                        case ["--", "-b" | "--branch", branch]:
                            commands.append(shlex.join(["git", "pull", "origin", branch]))
                        case _:
                            raise ValueError("Use gh repo clone OWNER/REPO [-- --branch BRANCH]")
                name = repository_name(repo.removeprefix("https://github.com/").removesuffix("/"))
            case ["git", "clone", url] if url.startswith("https://github.com/"):
                name = repository_name(url.removeprefix("https://github.com/").removesuffix("/"))
            case [
                "git",
                "pull" | "push" | "fetch" | "commit" | "add" | "status" | "log",
                *_,
            ]:
                commands.append(example)
                continue
            case _:
                raise ValueError("Use gh repo clone OWNER/REPO or a GitHub clone example")
        if project and project != name:
            raise ValueError("Use one GitHub repository per workspace")
        project = name
    if project:
        commands.append(f"git clone https://github.com/{project}.git")
    _, preset = git_defaults({"git_origin": "https://github.com"}, commands)
    return preset


def prepare_browser(cfg, mode, examples):
    tool = cfg["tool"]
    github = tool == "github" or (
        tool == "gh" and any(shlex.split(s)[:3] == ["gh", "repo", "clone"] for s in examples)
    )
    repo = github or tool in ("git", "git-repo")
    options = {"git_origin", "git_extension"} if repo else {"api_base", "requests"}
    extra = (
        set(cfg)
        - {"tool", "example", "title", "language", "description", "timeout"}
        - ({"api_base"} if github else options)
    )
    if extra or mode not in ("compact", "offline"):
        raise ValueError(f"Unsupported for {tool}: {', '.join(sorted(extra)) or mode}")
    timeout = cfg.get("timeout", 90 if repo else 45)
    if type(timeout) is not int or not 1 <= timeout <= 600:
        raise ValueError("Set a timeout of 1 to 600 seconds")
    language = cfg.get("language", "en")
    if language not in ("en", "zh"):
        raise ValueError("Use en or zh")
    zh = language == "zh"
    if github:
        site = origin(cfg.get("api_base", "https://api.github.com"))
        preset = github_defaults(examples)
        kind = "repository"
        title = "GitHub 工作区" if zh else "GitHub workspace"
        name = "github"
        tasks = [
            dict(title=action, fields=[])
            for action in (
                "GitHub files",
                "git status",
                "git add",
                "git commit",
                "git log",
                "Check branch",
                "Refresh files",
                "Publish one commit",
            )
        ]
    elif repo:
        site, preset = git_defaults(cfg, examples)
        kind = "repository"
        title = "Git 工作区" if zh else "Git workspace"
        actions = list(GIT_LOCAL) + (list(GIT_REMOTE) if site else [])
        tasks = [dict(title="git " + name, fields=[]) for name in actions]
        name = "git-repo"
    else:
        site = origin(
            cfg.get("api_base", "https://api.github.com") if tool == "gh" else cfg.get("api_base")
        )
        kind = "api"
        name = tool
        title = "GitHub CLI" if tool == "gh" else "HTTP API"
        from .api_profiles import api_tasks

        tasks = api_tasks(tool, examples, cfg.get("requests"), zh)
        preset = {}
    spec = dict(
        schema=2,
        brand=BRAND,
        name=name,
        mode=mode,
        language=language,
        browserApp=kind,
        timeout=timeout,
        origin=site,
        title=cfg.get("title", title),
        description=cfg.get("description", ""),
        tasks=tasks,
        preset=preset,
        samples=[],
        warnings=[],
        packages=[],
        demo=repo and not examples and not site,
    )
    if github:
        spec["github"] = {"maxPaths": 32, "fileBytes": 4 * 1024**2, "totalBytes": 8 * 1024**2}
    if cfg.get("git_extension"):
        spec["extension"] = {"origin": site}
    return Prepared(spec, {}, {}, {}, {})


def page(app, *, extension=False):
    spec = app.spec

    def read(name):
        return (WEB / name).read_text("utf8")

    cloud = spec.get("github")
    style = read("style.css") + read("client.css") + (read("github.css") if cloud else "")
    policy = spec["origin"] or "'none'"
    template, split, _ = app_template(policy, style, extension=extension, wasm=False).partition(
        '<main class="wrap">'
    )
    if not split:
        raise ValueError("Missing page shell")
    template += '<main class="wrap" id="client"></main><dialog id="modal"></dialog><script id="payload" type="application/json">__DATA__</script>__PROGRAM__</body></html>'
    template = template.replace("<title>Offline app</title>", f"<title>{BRAND}</title>")
    data = dict(
        spec=spec,
        extension=extension,
        notices={
            k: (ROOT / "licenses" / (k + ".txt")).read_text("utf8") for k in ("inter", "py2page")
        },
    )
    ui = read("common.js") + "\n" + read("client.js")
    worker = None
    if spec["browserApp"] == "repository":
        libs = []
        for filename, digest in LIBRARIES.items():
            raw = (ROOT / "vendor" / filename).read_bytes()
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError(f"Checksum mismatch for {filename}")
            libs.append(raw.decode("utf8").split("//# sourceMappingURL=")[0])
        for k in ("isomorphic-git", "fflate"):
            data["notices"][k] = (ROOT / "notices" / (k + ".txt")).read_text("utf8")
        scripts = ["repo-fs.js"]
        if spec["origin"]:
            scripts.append("repo-github.js" if cloud else "repo-http.js")
        scripts.append("repo-worker.js")
        worker = ";\n".join(
            [
                *libs,
                "const gitOrigin=" + json.dumps(spec["origin"]),
                "const githubLimits=" + json.dumps(cloud),
                "const gitTimeout=" + str(spec["timeout"] * 1000),
                *(read(s) for s in scripts),
            ]
        )
        if not extension:
            data["worker"] = encode(gzip.compress(worker.encode(), compresslevel=9, mtime=0))
        if spec["origin"]:
            ui += "\n" + read("github-view.js" if cloud else "repo-http-view.js")
        ui += "\n" + read("repository.js")
    else:
        ui += "\n" + read("api-client.js")
    if extension:
        return template, ui, data, worker
    return embed_data(template.replace("__PROGRAM__", f"<script>{ui}</script>"), data)


def git_extension(app):
    template, ui, data, worker = page(app, extension=True)
    site = app.spec["origin"]
    manifest = dict(
        manifest_version=3,
        name=app.spec["title"],
        version=version(BRAND),
        action={"default_title": app.spec["title"]},
        background={"service_worker": "launch.js"},
        optional_host_permissions=[urlsplit(site).scheme + "://" + urlsplit(site).hostname + "/*"],
        content_security_policy={
            "extension_pages": content_policy(site, extension=True, wasm=False)
        },
    )
    return {
        "manifest.json": json.dumps(manifest, indent=2, ensure_ascii=False),
        "launch.js": (WEB / "extension-launch.js").read_text("utf8"),
        "index.html": embed_data(
            template.replace("__PROGRAM__", '<script src="app.js"></script>'), data
        ),
        "app.js": ui,
        "worker.js": worker,
    }
