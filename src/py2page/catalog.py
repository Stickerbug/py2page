"""A static option catalog and editable example argv, independent of Pyodide."""

import hashlib
import json
import re
import shlex
import sys
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from . import BRAND, STAMP, video
from .analyze import analyze, parts_from_example, title
from .assets import encode
from .build import WEB, explicit_files
from .packages import Wheel, fetch, select

SENSITIVE = re.compile(
    r"(?:password|passwd|token|secret|twofactor|cookies?|username|proxy|api-key|add-headers?)", re.I
)


def describe(arg):
    flag = arg["flag"]
    count = arg["nargs"]
    arity = 0 if arg["boolean"] else count if type(count) is int else 1
    if not 0 <= arity <= 64:
        raise ValueError(f"Unsupported argument count for {flag}")
    item = dict(
        flag=flag,
        aliases=arg["aliases"],
        label=title(flag),
        help=arg["help"].replace(
            "%default", str(arg["default"]) if arg["default"] is not None else "…"
        ),
        group=arg.get("group") or "Options",
        arity=arity,
    )
    if arg.get("metavar"):
        item["hint"] = str(arg["metavar"])
    if arg.get("choices"):
        item["choices"] = list(map(str, arg["choices"]))
    if arg["type"] in ("int", "float"):
        item["numeric"] = arg["type"]
    if arg.get("exclusive"):
        item["exclusive"] = arg["exclusive"]
    elif arg.get("action") in ("store_true", "store_false"):
        item["exclusive"] = "switch:" + arg["key"]
    if arg.get("action") in ("append", "count", "callback", "append_const") or re.search(
        r"\b(?:multiple times|more than once|can be repeated)\b", item["help"], re.I
    ):
        item["multiple"] = True
    if arity and any(SENSITIVE.search(a) for a in arg["aliases"]):
        item["sensitive"] = True
    return item


def task_for(argv, info, options, index, zh):
    command = next((t for t in argv if t in info.commands), None)
    parts = []
    for p in parts_from_example(argv, info.args, {}, info.commands):
        if p.get("parent"):
            parts[-1]["values"].append(p["value"])
        elif p.get("flag"):
            flag = p.get("dec", {}).get("flag")
            if flag not in options:
                raise ValueError(
                    f"No public declaration for {p['flag']}. Check the command spelling."
                )
            opt = options[flag]
            parts.append(
                dict(
                    flag=flag,
                    spelling=p["flag"],
                    values=[] if not opt["arity"] else [p["value"]],
                    join="=" if p.get("join") else "" if p.get("attached") else None,
                )
            )
        elif p.get("kind") == "literal":
            parts.append(dict(literal=p["value"]))
        else:
            parts.append(dict(value=p["value"], label=title(p["key"])))
    for p in parts:
        if "flag" not in p:
            continue
        opt = options[p["flag"]]
        if len(p["values"]) != opt["arity"]:
            raise ValueError(f"Wrong number of arguments for {p['flag']}")
        # Retain the argument's position, spelling and arity in the generated
        # form. Never serialize the supplied value, even for a multi-value flag.
        if opt.get("sensitive"):
            p["values"] = [""] * opt["arity"]
            p["redacted"] = True
    return dict(
        title=title(command) if command else ("任务 " if zh else "Task ") + str(index), parts=parts
    )


def catalog(
    source,
    command,
    *,
    language="en",
    examples=(),
    version="",
    is_video=False,
    wheel=None,
    module="",
    symbol="",
    script=False,
):
    zh = language == "zh"
    info = analyze(source, local=script, wheel=wheel, module=module, symbol=symbol, catalog=True)
    presets = is_video and not examples
    if presets:
        examples = [f"{command} {args} {video.SAMPLE_URL}" for _, _, args in video.PRESETS]
    if len(examples) > 64:
        raise ValueError("Supply at most 64 commands")
    tasks = []
    for index, example in enumerate(examples or [command], 1):
        argv = shlex.split(example)
        if script and argv and re.fullmatch(r"python(?:3(?:\.\d+)?)?", Path(argv[0]).name):
            argv.pop(0)
        if not argv or Path(argv.pop(0)).name != command:
            raise ValueError(f"Start each example with {command}")
        if any(x in ("|", "||", "&&", ";", ">", ">>", "<") for x in argv):
            raise ValueError("Use a single example without shell operators")
        scoped = next((x for x in argv if x in info.commands), None)
        options = {}
        for a in info.args:
            if not a["flag"] or (a.get("command") and a["command"] != scoped):
                continue
            opt = describe(a)
            if is_video:
                video.decorate(opt, zh)
            options[opt["flag"]] = opt
        if not options:
            raise ValueError("No public options were found in the entry source")
        task = task_for(argv, info, options, index, zh)
        if not examples:
            task["parts"] = [
                dict(value="", label=title(a["key"]))
                for a in info.args
                if not a["flag"] and not a.get("command") and a["required"]
            ]
        if is_video:
            for part in task["parts"]:
                if "value" in part:
                    part.update(label="视频链接" if zh else "Video URL", url=True)
                    if presets:
                        part["value"] = ""
        if presets:
            task.update(
                title=video.PRESETS[index - 1][int(zh)],
                icon=("video", "audio", "captions", "list")[index - 1],
            )
        task["options"] = sorted(options.values(), key=lambda o: o.get("rank", 0))
        tasks.append(task)
    if is_video:
        links = [[p for p in task["parts"] if p.get("url")] for task in tasks]
        if all(len(row) == 1 for row in links) and len({row[0]["value"] for row in links}) == 1:
            for row in links:
                row[0]["sharedUrl"] = True
        if not presets and len(tasks) > 1:
            for item in tasks:
                flags = {p.get("flag") for p in item["parts"]}
                for i, family in enumerate(
                    (
                        {"--format", "--merge-output-format"},
                        {"--extract-audio"},
                        {"--write-subs", "--write-auto-subs"},
                        {"--list-formats"},
                    )
                ):
                    if flags & family:
                        item.update(
                            title=video.PRESETS[i][int(zh)],
                            icon=("video", "audio", "captions", "list")[i],
                        )
            for i, item in enumerate(tasks, 1):
                if sum(t["title"] == item["title"] for t in tasks) > 1:
                    item["title"] += f" {i}"
    first = tasks[0]["options"]
    if all(t["options"] == first for t in tasks):
        for task in tasks:
            del task["options"]
    return dict(
        schema=1,
        mode="command",
        brand=BRAND,
        language=language,
        program=["python", command] if script else [command],
        title=command,
        version=version,
        video=is_video,
        options=first,
        tasks=tasks,
    )


def make_catalog(args):
    if any(getattr(args, k, None) for k in ("help_file", "program", "notice")):
        from .helptext import from_file

        return from_file(args)
    if bool(args.script) == bool(args.package):
        raise ValueError("Provide a script or --package NAME")
    kw = dict(language=args.language, examples=args.example)
    if args.script:
        explicit_files([args.script], sources=True)
        return catalog(args.script.read_bytes(), args.script.name, script=True, **kw)
    req = Requirement(args.package)
    if req.url or req.marker or req.extras:
        raise ValueError("Use a plain package name and optional version constraint")
    version, filename, url, sha, builtin = select(req, {}, sys.version.split()[0], True)
    name = canonicalize_name(req.name)
    wheel = Wheel(name, version, filename, url, sha, builtin, fetch(url, sha))
    wheel.metadata()
    first = shlex.split(args.example[0]) if args.example else []
    entry, source = wheel.entry(first[0] if first else None)
    spec = catalog(
        source,
        entry["command"],
        version=version,
        wheel=wheel,
        module=entry["target"].partition(":")[0],
        symbol=entry["target"].partition(":")[2],
        is_video=name == "yt-dlp",
        **kw,
    )
    spec["package"] = dict(name=name, version=version, url=url, sha256=sha)
    return spec


def installed_video(language):
    try:
        dist = metadata.distribution("yt-dlp")
    except metadata.PackageNotFoundError as exc:
        raise ValueError(
            'Install the native extra first: python -m pip install ".[native]"'
        ) from exc
    source = dist.locate_file("yt_dlp/options.py").read_bytes()
    return catalog(source, "yt-dlp", version=dist.version, language=language, is_video=True)


def render_catalog(spec):
    def read(name):
        return (WEB / name).read_text("utf8")

    style = (read("style.css") + read("studio.css")).replace(
        "__FONT__", encode((WEB / "inter.woff2").read_bytes())
    )
    scripts = ["common.js", "studio.js", "command.js"]
    if spec["mode"] == "native":
        scripts.append("native.js")
    script = "\n".join(read(name) for name in scripts)
    notices = {
        n: (WEB.parent / "licenses" / f"{n}.txt").read_text("utf8") for n in ("inter", "py2page")
    }
    if "license" in spec:
        notices[spec["title"] + " · license"] = spec["license"]
        spec = {k: v for k, v in spec.items() if k != "license"}
    spec = dict(spec, notices=notices)
    digest = encode(hashlib.sha256(script.encode("utf8")).digest())
    payload = json.dumps(spec, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return (
        read("studio.html")
        .replace("__STAMP__", STAMP)
        .replace("__CSP__", digest)
        .replace("__CONNECT__", "'self'" if spec["mode"] == "native" else "'none'")
        .replace("__STYLE__", style)
        .replace("__UI__", script)
        .replace("__DATA__", payload)
    )
