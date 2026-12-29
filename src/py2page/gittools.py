"""Browser profiles for Git's two repository-independent xdiff operations."""

import hashlib
import io
import re
import shlex
from zipfile import ZipFile

import zstandard

from . import BRAND
from .assets import encode
from .build import WEB, Prepared, explicit_files
from .filefields import choice, control, guest_file, literal, number, take

VERSION = "2.56.1"
MODULE = "ea2263108bfd1567cfc4c4ee71913c00173d4fea5c3de3d19a3c0e529e836bcb"
SOURCE = "acf7a8ba46aaee54f48a696e82fb317bbbdde5123645071b5140bcd2995adcc0"
DEFAULTS = (
    "git diff --no-index -U3 -- before.txt after.txt",
    "git merge-file -p --diff3 before.txt base.txt after.txt",
)
ALGORITHMS = ("myers", "minimal", "patience", "histogram")


def resources():
    vendor = WEB.parent / "vendor"
    binary = zstandard.ZstdDecompressor().decompress(
        (vendor / f"xdiff-{VERSION}.wasm.zst").read_bytes()
    )
    source = (vendor / f"xdiff-{VERSION}.zip").read_bytes()
    if hashlib.sha256(binary).hexdigest() != MODULE or hashlib.sha256(source).hexdigest() != SOURCE:
        raise ValueError("Git xdiff checksum mismatch")
    with ZipFile(io.BytesIO(source)) as z:
        notices = {
            "LibXDiff (LGPL 2.1+)": z.read("COPYING.LESSER").decode(),
            "Eclipse Distribution License": z.read("xdiff/xhistogram.c").decode().split("*/")[0]
            + "*/",
            "WASI SDK": "\n".join(
                z.read(k).decode() for k in z.namelist() if k.startswith("wasi/")
            ),
        }
    return dict(assets={"wasm": binary}, sourceZip=encode(source), notices=notices)


def demo_files(zh):
    # One conflicting edit and one independent edit. Keep line numbers stable across languages.
    template = (
        "# 周末徒步\n\n集合时间：{}\n集合地点：{}\n\n## 随身物品\n\n- 水壶\n- 登山鞋\n{}"
        if zh
        else "# Weekend hike\n\nMeet at {}\nLocation: {}\n\n## Packing list\n\n- Water bottle\n- Hiking boots\n{}"
    )
    first, second, extra = (
        ("车站", "北门", "- 防晒霜\n") if zh else ("Station", "North gate", "- Sunscreen\n")
    )
    return {
        "before.txt": template.format("08:30", first, ""),
        "base.txt": template.format("09:00", first, ""),
        "after.txt": template.format("08:00", second, extra),
    }


def options(tokens, diff, zh):
    """Bind options in argv order. Absent controls emit nothing until edited."""
    fields = {}
    for key, en, cn, switches in (
        ("style", "Conflict style", "冲突标记", ("merge", "diff3", "zdiff3")),
        ("favor", "Conflicting lines", "冲突处理", ("manual", "ours", "theirs", "union")),
    ):
        if diff:
            break
        labels = {
            "merge": "标准" if zh else "Standard",
            "diff3": "含共同祖先" if zh else "Include base",
            "zdiff3": "精简三方对比" if zh else "Compact with base",
            "manual": "保留冲突标记" if zh else "Keep markers",
            "ours": "保留当前版本" if zh else "Keep ours",
            "theirs": "保留传入版本" if zh else "Keep theirs",
            "union": "保留双方" if zh else "Keep both",
        }
        fields[key] = control(
            key,
            cn if zh else en,
            switches[0],
            "select",
            choices=list(switches),
            tokens={s: "--" + s if i else "" for i, s in enumerate(switches)},
            optionLabels={s: labels[s] for s in switches},
        )
    if diff:
        fields["-U"] = number(
            "-U", "上下文行数" if zh else "Context lines", "3", 0, 9999, attached=True, omit="3"
        )
        whitespace = {
            "normal": "",
            "all": "-w",
            "change": "-b",
            "trailing": "--ignore-space-at-eol",
            "cr": "--ignore-cr-at-eol",
        }
        fields["space"] = control(
            "space",
            "空白字符" if zh else "Whitespace",
            "normal",
            "select",
            choices=list(whitespace),
            tokens=whitespace,
            optionLabels=dict(
                zip(
                    whitespace,
                    (
                        ["全部比较", "忽略所有空白", "忽略空白数量", "忽略行尾空白", "忽略行尾回车"]
                        if zh
                        else [
                            "Compare all",
                            "Ignore all spaces",
                            "Ignore amount",
                            "Ignore trailing spaces",
                            "Ignore trailing CR",
                        ]
                    ),
                    strict=True,
                )
            ),
        )
        fields["--inter-hunk-context"] = number(
            "--inter-hunk-context",
            "合并间隔行数" if zh else "Join hunks within",
            "0",
            0,
            9999,
            join=True,
            omit="0",
            advanced=True,
        )
        for flag, en, cn in (
            ("--ignore-blank-lines", "Ignore blank lines", "忽略空行"),
            ("--no-prefix", "Omit path prefixes", "移除路径前缀"),
            ("--full-index", "Full object IDs", "完整对象编号"),
            ("--no-indent-heuristic", "Disable indent heuristic", "禁用缩进优化"),
        ):
            fields[flag] = dict(
                key=flag, label=cn if zh else en, flag=flag, kind="bool", value=False, advanced=True
            )
    else:
        fields["--marker-size"] = number(
            "--marker-size",
            "标记长度" if zh else "Marker size",
            "7",
            1,
            80,
            join=True,
            omit="7",
            advanced=True,
        )
        for key in ("style", "--marker-size"):
            fields[key]["when"] = {"favor": "manual"}
    algo = "--diff-algorithm"
    fields[algo] = choice(algo, "差异算法" if zh else "Algorithm", "myers", ALGORITHMS)
    fields[algo].update(
        join=True, omit="myers", advanced=True, optionLabels={k: k.title() for k in ALGORITHMS}
    )
    if diff:
        for key, f in fields.items():
            if f.get("advanced"):
                output = key in ("--full-index", "--no-prefix")
                f["group"] = (
                    ("补丁格式" if zh else "Patch format")
                    if output
                    else ("比较规则" if zh else "Comparison")
                )
    result = []
    marker = False
    seen = set()
    while tokens:
        token = tokens.pop(0)
        if token == "--" and not tokens:
            marker = True
            break
        if token in (
            ("--no-index", "-p", "--patch") if diff else ("-p", "--stdout", "-q", "--quiet")
        ):
            result.append(literal(token))
            seen.add(token)
            continue
        key, eq, value = token.partition("=")
        if diff and re.fullmatch(r"-U\d+", token):
            key, value = "-U", token[2:]
        if key == "--unified":
            key = "-U"
        if key in fields and fields[key]["kind"] == "number":
            f = fields.pop(key)
            attached = key == "-U" and bool(value) and not eq
            if eq and token.startswith("-U"):
                raise ValueError("Use -U3 or --unified=3")
            value = value if value or eq else take(tokens, key)
            number(key, f["label"], value, f["min"], f["max"])
            f.update(
                value=value,
                flag=key if attached else token.split("=")[0],
                attached=attached,
                join=bool(eq),
            )
            f.pop("omit")
        elif key == algo and key in fields:
            f = fields.pop(key)
            value = value if eq else take(tokens, key)
            if value not in ALGORITHMS:
                raise ValueError("Use myers, minimal, patience or histogram")
            f.update(value=value, join=bool(eq))
            f.pop("omit")
        elif diff and token in ("--minimal", "--histogram", "--patience") and algo in fields:
            f = fields.pop(algo)
            f.update(
                value=token[2:], tokens={k: "--" + k if k != "myers" else "" for k in ALGORITHMS}
            )
        elif token in fields and fields[token]["kind"] == "bool":
            f = fields.pop(token)
            f["value"] = True
        else:
            alias = {"--ignore-all-space": "-w", "--ignore-space-change": "-b"}.get(token, token)
            match = next(
                (
                    (k, v)
                    for k, field in fields.items()
                    for v, switch in field.get("tokens", {}).items()
                    if switch and switch == alias
                ),
                None,
            )
            if not match:
                raise ValueError(f"Unsupported or conflicting Git option: {token}")
            key, value = match
            f = fields.pop(key)
            f["value"] = value
            f["tokens"][value] = token
        result.append(f)
    if diff and "--no-index" not in seen:
        raise ValueError("Use git diff --no-index with two local files")
    if (
        not diff
        and "favor" not in fields
        and ("style" not in fields or "--marker-size" not in fields)
    ):
        raise ValueError("Use conflict markers or a resolution strategy separately")
    return [*result, *fields.values(), *([literal("--")] if marker else [])]


def git_task(example, index, zh, samples):
    argv = shlex.split(example)
    if len(argv) < 2 or argv[0] != "git" or argv[1] not in ("diff", "merge-file"):
        raise ValueError("Choose git diff --no-index or git merge-file")
    diff = argv[1] == "diff"
    labels = (
        [("Original", "原文件"), ("Revised", "新文件")]
        if diff
        else [("Ours", "当前版本"), ("Common base", "共同祖先"), ("Theirs", "传入版本")]
    )
    paths = argv[-len(labels) :]
    if len(argv) < len(labels) + 2 or len(set(paths)) != len(labels):
        raise ValueError("Give each input file a distinct name")
    fields = [literal(argv[1]), *options(argv[2 : -len(labels)], diff, zh)]
    for i, (path, label) in enumerate(zip(paths, labels, strict=True)):
        guest_file(path)
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,159}", path):
            raise ValueError("Use simple ASCII filenames for Git inputs")
        f = dict(
            kind="file",
            key=f"input{i}",
            label=label[zh],
            customLabel=True,
            path=path,
            share="file:" + path,
            priority=0,
            required=True,
            allowEmpty=True,
        )
        if path in samples:
            f["sample"] = path
        fields.append(f)
    for field in fields:
        if field["key"] in ("-U", "space", "favor", "style"):
            field["pair"] = True
    title = (
        ("比较文件" if zh else "Compare files")
        if diff
        else ("三方合并" if zh else "Three-way merge")
    )
    return dict(
        id=f"task-{index}",
        title=title,
        description="",
        fields=fields,
        entry=dict(kind="engine", command="git", operation=argv[1], language="zh" if zh else "en"),
        runLabel=title,
        stdout="changes.patch" if diff else "merged.txt",
    )


def prepare_git(cfg, mode, examples, timeout):
    if cfg.get("stdin") or "stdout" in cfg:
        raise ValueError("Specify Git input filenames in each example")
    zh = cfg.get("language") == "zh"
    demo = not examples and not cfg.get("sample")
    samples = (
        {k: encode(v.encode()) for k, v in demo_files(zh).items()}
        if demo
        else explicit_files(cfg.get("sample", []))
    )
    tasks = [git_task(ex, i, zh, samples) for i, ex in enumerate(examples or DEFAULTS, 1)]
    if set(samples) - {f.get("sample") for task in tasks for f in task["fields"]}:
        raise ValueError("Git samples must match the filenames in the example")
    titles = [task["title"] for task in tasks]
    for i, task in enumerate(tasks):
        if titles.count(task["title"]) > 1:
            task["title"] += " " + str(titles[: i + 1].count(task["title"]))
        if "action" in cfg:
            task["runLabel"] = cfg["action"]
    spec = dict(
        schema=2,
        mode=mode,
        brand=BRAND,
        name="git",
        fileTool=True,
        inputLimit=4,
        language="zh" if zh else "en",
        sources=[],
        packages=[],
        title=cfg.get("title", "Git"),
        description=cfg.get(
            "description",
            "在本地处理 UTF-8 文本文件，每个文件最大 4 MiB。"
            if zh
            else "Work with UTF-8 text files locally, up to 4 MiB each.",
        ),
        action=tasks[0]["runLabel"],
        timeout=timeout,
        engine=dict(
            label="Git xdiff " + VERSION,
            package="Git xdiff",
            version=VERSION,
            url=f"https://github.com/git/git/tree/v{VERSION}/xdiff",
            sha256=MODULE,
            abi="xdiff",
            note="Git's xdiff library with a browser adapter. Source and relinking instructions below.",
        ),
        autorun=demo,
        samples=list(samples),
        warnings=[],
        **{k: tasks[0][k] for k in ("fields", "entry", "stdout")},
    )
    if len(tasks) > 1:
        spec["tasks"] = tasks
    return Prepared(spec, {}, {"files": samples}, resources(), {})
