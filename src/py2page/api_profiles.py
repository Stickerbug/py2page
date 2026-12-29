"""Declarative JSON request profiles. Only typed values cross into request bodies."""

import re
import shlex

from .browserapps import repository_name

METHODS = ("GET", "POST", "PUT", "PATCH")
DEFAULTS = (
    "repo view",
    "issue list",
    "pr list",
    "release list",
    "run list",
    "repo list",
    "issue create",
    "pr create",
    "pr merge",
    "workflow run",
    "repo create",
    "file commit",
)
KEY = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}$")
SECRET = re.compile(r"(?i)password|token|authorization|secret|api[-_]?key|cookie|credential")
PATH = re.compile(r"[a-zA-Z0-9._/{\}-]+$")
REF = re.compile(r"\{([a-zA-Z][a-zA-Z0-9_-]*)\}")


def field(key, label, kind="text", value="", *, required=True, choices=None, **rules):
    result = dict(key=key, label=label, kind=kind, value=value, required=required, **rules)
    if choices is not None:
        result["choices"] = choices
    return result


def validate(task):
    path = task["path"]
    if (
        not isinstance(path, str)
        or not PATH.fullmatch(path)
        or any(not part or part in (".", "..") for part in path.split("/"))
        or "{" in REF.sub("", path)
        or "}" in REF.sub("", path)
    ):
        raise ValueError("Use a relative API path with simple {parameters}")
    if task["method"] not in METHODS:
        raise ValueError("Choose GET, POST, PUT or PATCH")
    if not isinstance(task["title"], str) or not task["title"]:
        raise ValueError("Name each API task")
    fields = task["fields"]
    keys = set()
    for f in fields:
        k = f["key"]
        if not isinstance(k, str) or not KEY.fullmatch(k) or SECRET.search(k) or k in keys:
            raise ValueError("Use unique, non-secret field names")
        keys.add(k)
        if f["kind"] == "select" and (not f.get("choices") or f["value"] not in f["choices"]):
            raise ValueError(f"Invalid choice for {k}")
        if f["kind"] == "number" and f["value"] != "":
            if not str(f["value"]).isdigit() or not f.get("min", 1) <= int(f["value"]) <= f.get(
                "max", 2**31 - 1
            ):
                raise ValueError(f"Invalid value for {k}")
        if k == "repo" and f["value"]:
            repository_name(f["value"])
        f["location"] = (
            "path" if k in REF.findall(path) else "query" if task["method"] == "GET" else "body"
        )
    if set(REF.findall(path)) - keys:
        raise ValueError("Declare fields for all path parameters")
    return task


def custom(request):
    if not isinstance(request, dict) or set(request) - {"title", "path", "method", "fields"}:
        raise ValueError("API requests accept title, path, method and fields")
    items = []
    for f in request.get("fields", []):
        if (
            not isinstance(f, dict)
            or not {"key", "label"} <= f.keys()
            or set(f) - {"key", "label", "kind", "value", "required", "choices"}
        ):
            raise ValueError("Invalid API field")
        if f.get("kind", "text") not in ("text", "textarea", "number", "select", "bool"):
            raise ValueError("Unsupported API field type")
        if not isinstance(f["label"], str) or not isinstance(f.get("required", True), bool):
            raise ValueError("Invalid API field properties")
        item = field(**f)
        if "choices" in item and (
            not isinstance(item["choices"], list)
            or any(not isinstance(v, str) for v in item["choices"])
        ):
            raise ValueError("Use string choices")
        if not isinstance(item["value"], (str, bool, int)):
            raise ValueError("Invalid API value")
        items.append(item)
    return validate(
        dict(
            title=request.get("title"),
            path=request.get("path"),
            method=request.get("method", "GET"),
            fields=items,
        )
    )


def github_profile(command, zh):
    def t(en, cn):
        return cn if zh else en

    repo = field("repo", t("Repository", "仓库"), "repo")
    limit = field("per_page", t("Max results", "最多显示"), "number", "30", min=1, max=100)
    state = field("state", t("State", "状态"), "select", "open", choices=["open", "closed", "all"])
    title = field("title", t("Title", "标题"))
    body = field("body", t("Description", "说明"), "textarea", required=False)
    base = field("base", t("Base branch", "目标分支"), value="main")
    branch = field("branch", t("Branch", "分支"), required=False)
    profiles = {
        "repo view": (t("Repository", "仓库概览"), "GET", "repos/{repo}", [repo]),
        "repo list": (
            t("Public repositories", "公开仓库"),
            "GET",
            "users/{owner}/repos",
            [field("owner", t("Owner", "用户名")), limit],
        ),
        "repo create": (
            t("Create repository", "新建仓库"),
            "POST",
            "user/repos",
            [
                field("name", t("Name", "仓库名")),
                field("description", t("Description", "说明"), required=False),
                field("private", t("Private", "私有仓库"), "bool", True),
            ],
        ),
        "issue list": (t("Issues", "议题列表"), "GET", "repos/{repo}/issues", [repo, state, limit]),
        "issue create": (
            t("New issue", "新建议题"),
            "POST",
            "repos/{repo}/issues",
            [repo, title, body],
        ),
        "pr list": (
            t("Pull requests", "拉取请求"),
            "GET",
            "repos/{repo}/pulls",
            [repo, state, limit],
        ),
        "pr create": (
            t("Open pull request", "创建拉取请求"),
            "POST",
            "repos/{repo}/pulls",
            [repo, field("head", t("Head branch", "来源分支")), base, title, body],
        ),
        "pr merge": (
            t("Merge pull request", "合并拉取请求"),
            "PUT",
            "repos/{repo}/pulls/{number}/merge",
            [
                repo,
                field("number", t("Pull request number", "拉取请求编号"), "number"),
                field(
                    "merge_method",
                    t("Method", "合并方式"),
                    "select",
                    "merge",
                    choices=["merge", "squash", "rebase"],
                ),
                field("sha", t("Expected head SHA", "预期提交 SHA"), required=False),
            ],
        ),
        "release list": (t("Releases", "发行版"), "GET", "repos/{repo}/releases", [repo, limit]),
        "run list": (
            t("Workflow runs", "运行记录"),
            "GET",
            "repos/{repo}/actions/runs",
            [repo, branch, limit],
        ),
        "workflow run": (
            t("Run workflow", "运行工作流"),
            "POST",
            "repos/{repo}/actions/workflows/{workflow}/dispatches",
            [
                repo,
                field("workflow", t("Workflow filename or ID", "工作流文件名或 ID")),
                field("ref", t("Branch or tag", "分支或标签"), value="main"),
            ],
        ),
        "file commit": (
            t("Commit a file", "提交文件"),
            "PUT",
            "repos/{repo}/contents/{path}",
            [
                repo,
                field("path", t("Target path", "目标路径"), "path"),
                field("content", t("Local file · up to 4 MiB", "本机文件 · 最大 4 MiB"), "file"),
                field("message", t("Commit message", "提交信息")),
                branch,
                field(
                    "sha",
                    t(
                        "Existing blob SHA · required to replace",
                        "已有文件的 blob SHA · 覆盖时必填",
                    ),
                    required=False,
                ),
            ],
        ),
    }
    if command not in profiles:
        raise ValueError(
            "Unsupported gh command. Choose "
            + ", ".join(c for c in DEFAULTS if c != "file commit")
            + " or gh api PATH"
        )
    label, method, path, fields = profiles[command]
    return dict(
        title=label,
        command="gh " + command if command != "file commit" else "gh api · Contents",
        method=method,
        path=path,
        fields=fields,
    )


def parse_example(example, zh):
    tokens = shlex.split(example)
    if len(tokens) < 3 or tokens.pop(0) != "gh":
        raise ValueError("Expected a gh example")
    if tokens[0] == "api":
        return parse_endpoint(tokens[1:])
    command = " ".join(tokens[:2])
    if command == "file commit":
        raise ValueError("For the Contents API use the built-in --tool gh page")
    task = github_profile(command, zh)
    options = {
        "-R": "repo",
        "--repo": "repo",
        "--state": "state",
        "-s": "state",
        "--limit": "per_page",
        "-L": "per_page",
        "--title": "title",
        "-t": "title",
        "-b": "body",
        "--body": "body",
        "--head": "head",
        "-H": "head",
        "--base": "base",
        "-B": "base",
        "--branch": "branch",
        "--ref": "ref",
        "--description": "description",
        "-d": "description",
        "--match-head-commit": "sha",
    }
    position = {
        "repo view": "repo",
        "repo list": "owner",
        "repo create": "name",
        "pr merge": "number",
        "workflow run": "workflow",
    }
    values = {f["key"]: f for f in task["fields"]}
    seen = set()
    tokens = tokens[2:]
    while tokens:
        arg = tokens.pop(0)
        k, sep, v = arg.partition("=")
        if k in options:
            key = options[k]
            if not sep:
                if not tokens:
                    raise ValueError("Missing value for " + k)
                v = tokens.pop(0)
        elif arg in ("--rebase", "--squash", "--merge"):
            key, v = "merge_method", arg[2:]
        elif arg in ("--private", "--public"):
            key, v = "private", arg == "--private"
        elif not arg.startswith("-"):
            key, v = position.get(command), arg
        else:
            raise ValueError("Unsupported gh option " + k)
        if key not in values or key in seen:
            raise ValueError("Unsupported or duplicate gh option " + k)
        seen.add(key)
        values[key]["value"] = v
    return validate(task)


def parse_endpoint(tokens):
    method = None
    path = None
    params = {}
    while tokens:
        arg = tokens.pop(0)
        if arg in ("-X", "--method") and tokens:
            method = tokens.pop(0).upper()
        elif arg in ("-f", "--raw-field", "-F", "--field") and tokens:
            key, sep, value = tokens.pop(0).partition("=")
            if not sep or key in params or value.startswith("@"):
                raise ValueError("Use unique literal key=value API fields")
            kind = "text"
            if arg in ("-F", "--field"):
                if value in ("true", "false"):
                    kind, value = "bool", value == "true"
                elif value.isdigit():
                    kind = "number"
                elif value == "null":
                    raise ValueError("Null API fields are not supported")
            params[key] = field(key, key, kind, value)
        elif not arg.startswith("-") and path is None:
            path = arg.removeprefix("/")
        else:
            raise ValueError("Use gh api PATH [-X METHOD] [-f name=value]")
    if not path or REF.findall(path):
        raise ValueError("Use a literal gh api path")
    if path.startswith("repos/") and len(parts := path.split("/")) >= 3:
        repo = repository_name("/".join(parts[1:3]))
        path = "/".join(["repos", "{repo}", *parts[3:]])
        if "repo" in params:
            raise ValueError("Duplicate repo field")
        params = {"repo": field("repo", "Repository", "repo", repo), **params}
    return validate(
        dict(
            title="API · " + path,
            command="gh api",
            path=path,
            method=method or ("POST" if any(k != "repo" for k in params) else "GET"),
            fields=list(params.values()),
        )
    )


def api_tasks(tool, examples, requests, zh):
    if tool == "api":
        if examples or not isinstance(requests, list) or not requests:
            raise ValueError("Use --config with api_base and [[requests]]")
        tasks = [custom(r) for r in requests]
    else:
        if requests is not None:
            raise ValueError("Use --tool api for [[requests]]")
        tasks = [parse_example(ex, zh) for ex in examples] or [
            validate(github_profile(c, zh)) for c in DEFAULTS
        ]
    if len(tasks) > 60:
        raise ValueError("Use at most 60 API tasks")
    titles = [task["title"] for task in tasks]
    for i, task in enumerate(tasks):
        if titles.count(task["title"]) > 1:
            task["title"] += " · " + str(titles[: i + 1].count(task["title"]))
    return tasks
