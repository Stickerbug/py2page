"""Turn successful public fixtures into editable starter projects for the offline report."""

import base64
import json
import re
import shlex
import tomllib
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from run import load_suite


def slug(row):
    family = "npm" if row["suite"].startswith("npm") else "python"
    package = re.sub(r"[^A-Za-z0-9._-]+", "-", row["package"].lstrip("@"))
    suffix = "-" + row["suite"] if row.get("repeatOf") else ""
    return family + "-" + package + suffix


def toml(value):
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{toml(k)} = {toml(v)}" for k, v in value.items()) + " }"
    return json.dumps(value, ensure_ascii=False)


def config(row, paths):
    direct = row["status"] == "direct"
    options = {} if direct else row["settings"]
    run = row["first"] if direct else row["followup"]
    package = row["package"]
    version = options.get("version", row["version"])
    if "tool" in options:
        cfg = {"tool": options["tool"]}
    elif row["suite"].startswith("npm"):
        cfg = {"npm": options.get("npm", f"{package}@{version}")}
    else:
        cfg = {"package": f"{package}=={version}", "fast_start": True}
    cfg["example"] = options.get("example", row["command"])
    if paths:
        cfg["sample"] = sorted({"samples/" + name.split("/", 1)[0] for name in paths})
    cfg["stdin"] = options.get("stdin", row["stdin"])
    cfg["timeout"] = 180
    cfg.update(
        {k: v for k, v in options.items() if k not in ("adapt", "example", "version", "stdin")}
    )
    # A repeat build doesn't need Playwright to rediscover a verified adjustment.
    for flag in run.get("applied", []):
        key, *values = shlex.split(flag)
        if key in ("--tool", "--npm") and len(values) == 1 and run.get("replacement"):
            for name in ("npm", "package", "fast_start"):
                cfg.pop(name, None)
            cfg[key[2:]] = values[0]
        elif key in ("--with", "--helper-tool") and len(values) == 1:
            cfg.setdefault("dependencies" if key == "--with" else "helper_tools", []).extend(values)
        elif key.startswith("--output-arg=") and not values:
            cfg.setdefault("fields", {})[key.split("=", 1)[1]] = {"kind": "output"}
        elif key == "--deps-as-of" and len(values) == 1:
            cfg["deps_as_of"] = values[0]
        elif key == "--python" and len(values) == 1:
            cfg["python"] = values[0]
        elif (
            key
            in ("--helpers", "--task-only", "--serial-threads", "--serial-pool", "--onnx-runtime")
            and not values
        ):
            cfg[key[2:].replace("-", "_")] = True
        else:
            raise ValueError(f"Unknown adjustment {flag}")
    body = "".join(f"{k} = {toml(v)}\n" for k, v in cfg.items())
    if tomllib.loads(body) != cfg:
        raise ValueError("Invalid starter configuration")
    return body


def project(row, case, release):
    if row["status"] == "failed":
        raise ValueError("No verified starter")
    if sorted(case.inputs) != row["files"] or bool(case.stdin) != row["stdin"]:
        raise ValueError("The public fixtures changed")
    samples = dict(case.inputs)
    if case.stdin:
        if samples:
            raise ValueError("Cannot infer a mixed stdin and file sample")
        samples["standard-input.txt"] = case.stdin
    cfg = config(row, samples)
    result = row["first"] if row["status"] == "direct" else row["followup"]
    readme = [
        f"py2page {release}  /  {row['package']}",
        "",
        "From the source checkout install the builder with Python 3.11+.",
        '  python -m pip install ".[js]"' if "npm =" in cfg else "  python -m pip install .",
    ]
    if "npm =" in cfg:
        readme.append("JavaScript builds also require Node.js 20+ on the builder.")
    readme += [
        "",
        "Review page.toml and the sample files. Run this in the extracted folder.",
        "  py2page build -c page.toml -o app.html",
        "",
        "The first build downloads public dependencies. Open app.html in Chrome or Edge.",
        "The sample is embedded. Edit page.toml to customize the app.",
        f"The recorded run produced {result['output']} with exit code {result['rc']}.",
        "This is one example. Results can change with dependencies and inputs.",
        "",
        "Review licenses before redistribution. Only run code and HTML you trust.",
        "All arguments, sources and bundled samples are visible to the recipient.",
        "",
        "安装构建工具后，在解压的目录中运行上面的构建命令，再双击 app.html。",
        "可修改 page.toml 或替换示例文件。请勿打包私密信息。分发前请检查许可证。",
    ]
    if "js_codegen = true" in cfg:
        readme += [
            "",
            "This example permits dynamic JavaScript. Only use trusted inputs.",
            "此示例允许动态执行 JavaScript。仅使用可信输入。",
        ]
    return {
        "page.toml": cfg,
        "README.txt": "\n".join(readme) + "\n",
        **{"samples/" + name: value for name, value in samples.items()},
    }


def archive(files):
    target = BytesIO()
    with ZipFile(target, "w") as z:
        for name, data in files.items():
            path = PurePosixPath(name)
            if (
                path.is_absolute()
                or ".." in path.parts
                or str(path) != name
                or "\\" in name
                or ":" in name
                or "\0" in name
            ):
                raise ValueError(f"Invalid archive path {name!r}")
            z.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
    return target.getvalue()


def index(report):
    """Keep all project-specific pins and expected outputs outside the builder."""
    rows = []
    for row in report["tasks"]:
        if row["status"] == "failed":
            continue
        direct = row["status"] == "direct"
        settings = {} if direct else row["settings"]
        run = row["first"] if direct else row["followup"]
        rows.append(
            dict(
                id=slug(row),
                package=row["package"],
                version=settings.get("version", row["version"]),
                command=settings.get("example", row["command"]),
                status=row["status"],
                exitCode=run["rc"],
                output=run["output"],
                **({"jsCodegen": True} if settings.get("js_codegen") else {}),
            )
        )
    return sorted(rows, key=lambda item: (item["package"], item["id"]))


def starters(report, bundle=None):
    """Package generated fixtures only. Never read a path from browser logs or a working tree."""
    output = {}
    complete = {}
    fixtures = {}
    for row in report["tasks"]:
        if row["status"] == "failed":
            continue
        suite, package = row["suite"], row["package"]
        if suite not in fixtures:
            fixtures[suite] = load_suite(suite)[1]
        name = slug(row)
        if name in output:
            raise ValueError(f"Duplicate slug {name}")
        kit = project(row, fixtures[suite][package], report["version"])
        files = {f"{name}/{k}": v for k, v in kit.items()}
        encoded = base64.b64encode(archive(files)).decode("ascii")
        output[name] = encoded
        complete.update(files)
    if bundle:
        bundle.parent.mkdir(parents=True, exist_ok=True)
        complete["index.json"] = json.dumps(index(report), ensure_ascii=False, indent=2) + "\n"
        bundle.write_bytes(archive(complete))
    return output
