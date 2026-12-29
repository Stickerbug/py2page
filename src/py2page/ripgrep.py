"""A versioned search profile using the same WASI runtime as local binaries."""

import hashlib
import shlex

import zstandard

from .arguments import bind
from .assets import encode, gzip_asset
from .build import ROOT
from .helptext import declarations
from .wasi import wasi_app

VERSION = "15.2.0"
HASHES = {
    "wasm": "dcbc21447b2aac1ce15e9bb103dcc811f4168b6d61ad6cc586c48a4a8829a854",
    "help": "537946d556964600879c6290f6d9efa4010e11872d6185f5ebf039f0cfc4e92b",
    "notices": "2a8ff835b3c535d7b7a790267bdb1dd0cddcf70eae5cf7aebf05ef113b21ad47",
}
DEMO = {
    "src/routes.py": "from pathlib import Path\n\n# TODO: add a route for the archive\nROOT = Path('public')\n",
    "src/theme.css": ":root {\n  /* TODO: check contrast in dark mode */\n  --link: #365bea;\n}\n",
    "docs/guide.md": "# Contributor guide\n\nTODO: include screenshots of the search page.\n\n## Releases\nTODO: document offline builds.\n",
    "docs/index.md": "# Local search\n\nTry changing the query to 'offline'.\n",
}
PRESETS = [
    ("Matching lines", "匹配行", "lines", "rg -n -H --sort path -F -e TODO ."),
    ("Files", "匹配文件", "paths", "rg -l --sort path -F -e TODO ."),
    ("Line counts", "逐文件计数", "counts", "rg -c -H --sort path -F -e TODO ."),
]
# Controls the single-threaded WASI CLI can use in a non-interactive worker.
# For custom examples, derive arity and aliases from the pinned release's help.
BLOCKED = {
    "--pre",
    "--pre-glob",
    "--search-zip",
    "--pcre2",
    "--pcre2-version",
    "--auto-hybrid-regex",
    "--mmap",
    "--threads",
    "--one-file-system",
    "--follow",
    "--hostname-bin",
    "--hyperlink-format",
    "--color",
    "--colors",
    "--heading",
    "--pretty",
    "--generate",
    "--debug",
    "--trace",
    "--version",
    "--help",
    "--type-list",
    "--file",
    "--engine",
    "--line-buffered",
    "--no-pcre2-unicode",
}
LABELS = {
    "--regexp": ("Search for", "搜索内容"),
    "--fixed-strings": ("Match literal text", "按原文匹配"),
    "--ignore-case": ("Ignore case", "忽略大小写"),
    "--word-regexp": ("Whole words", "只匹配完整单词"),
    "--glob": ("File pattern", "文件筛选"),
    "--hidden": ("Include hidden files", "包含隐藏文件"),
    "--no-ignore": ("Disable ignore rules", "忽略排除规则"),
    "--max-count": ("Maximum matches per file", "每个文件的匹配上限"),
    "--max-depth": ("Maximum depth", "最大目录深度"),
    "--context": ("Context lines", "上下文行数"),
    "--type": ("File type", "文件类型"),
}


def asset(kind):
    frame = (ROOT / "vendor" / f"rg-{VERSION}.{kind}.zst").read_bytes()
    raw = zstandard.ZstdDecompressor().decompress(frame, max_output_size=8 * 1024 * 1024)
    if hashlib.sha256(raw).hexdigest() != HASHES[kind]:
        raise ValueError(f"Unexpected ripgrep {kind} checksum")
    return raw


def normalize(example, options):
    tokens = shlex.split(example)
    if not tokens or tokens[0] != "rg":
        raise ValueError("Start each example with rg")
    parts = bind(tokens[1:], options)
    flags = {p["flag"] for p in parts if "flag" in p}
    bad = flags & BLOCKED
    if bad:
        raise ValueError("Unavailable in this search profile: " + ", ".join(sorted(bad)))
    paths = [p["value"] for p in parts if "value" in p]
    patterns = 0 if flags & {"--regexp", "--files"} else 1
    if len(paths) < patterns:
        raise ValueError("Provide a search pattern or --files")
    if len(paths) > patterns + 1:
        raise ValueError("Choose one folder per search")
    # Make the search pattern explicit. A positional "." or "src/" can be
    # a regex, including after "--". Keep flag values separate from paths.
    argv = ["rg"]
    for part in parts:
        if "flag" not in part:
            continue
        flag, values = part["spelling"], part["values"]
        if part["join"] is not None:
            argv.append(flag + part["join"] + values[0])
        else:
            argv.extend([flag, *values])
    if patterns:
        argv.extend(["-e", paths[0]])
    folder = paths[-1] if len(paths) > patterns else "."
    if folder not in (".", "@files") and not folder.endswith("/"):
        folder += "/"
    return shlex.join([*argv, folder])


def controls(task, zh, preset):
    fields = task["fields"]
    fixed = ["--no-heading", "--color=never", "--no-mmap", "--threads=1"]
    toggles = ["--ignore-case", "--word-regexp", "--hidden", "--no-ignore"]
    optional = ["--glob", "--max-count", "--max-depth"]
    flags = set()
    for f in fields:
        key = f.get("longFlag")
        if key is None:
            continue
        flags.add(key)
        if key == "--files":
            f["fixed"] = True
        if preset and key in (
            "--line-number",
            "--with-filename",
            "--files-with-matches",
            "--count",
            "--sort",
        ):
            f["fixed"] = True
        # Presets fix flags after binding. Their leading tokens must never
        # send the query or the primary search controls to Advanced.
        if key in ("--regexp", "--glob", "--ignore-case", "--fixed-strings"):
            f["advanced"] = False
        if key in LABELS:
            f["label"] = LABELS[key][zh]
        f.pop("help", None)
        if key == "--regexp":
            f.update(query=True, priority=0)
            if preset:
                f["share"] = "query"
        elif key == "--glob":
            f["required"] = False
        elif key == "--fixed-strings":
            if preset:
                f.update(
                    label="正则表达式" if zh else "Regular expression",
                    inverted=True,
                    value=False,
                    priority=1,
                )
            else:
                f["help"] = (
                    "关闭后使用正则表达式。" if zh else "Turn off to use a regular expression."
                )
        if preset and key == "--fixed-strings":
            f["share"] = key
    if "--files" not in flags and "--fixed-strings" not in flags:
        toggles.insert(0, "--fixed-strings")
    extras = []
    for key in [*optional, *toggles]:
        if key in flags or (
            "--files" in flags and key in ("--max-count", "--ignore-case", "--word-regexp")
        ):
            continue
        kind = "bool" if key in toggles else "text" if key == "--glob" else "number"
        field = dict(
            key=key,
            flag=key,
            kind=kind,
            value=False if kind == "bool" else "",
            label=LABELS[key][zh],
            advanced=key not in ("--glob", "--ignore-case"),
            priority=1 if key == "--ignore-case" else 2,
        )
        if preset:
            field["share"] = key
        if kind == "number":
            field.update(min=0, step=1)
        if key == "--glob":
            field.update(placeholder="*.py")
        extras.append(field)
    # Preserve '--' and all positional tokens by prepending additional flags.
    fields[:0] = [dict(kind="literal", key=s, value=s) for s in fixed] + extras
    task["entry"] = dict(task["entry"], noMatch=True)
    if preset:
        en, cn, preview, _ = preset
        task["title"] = cn if zh else en
        task["entry"]["preview"] = preview


def prepare_rg(cfg, mode, examples, timeout):
    zh = cfg.get("language") == "zh"
    if cfg.get("stdin"):
        raise ValueError("rg searches selected files. Omit --stdin")
    options, _ = declarations(asset("help").decode("utf8"))
    commands = [normalize(ex, options) for ex in examples] or [p[-1] for p in PRESETS]
    args = {
        "title": "ripgrep",
        "description": "在本机搜索文件内容，支持关键词和正则表达式。"
        if zh
        else "Search a local folder by text or regular expression.",
        "action": "搜索" if zh else "Search",
        "stdout": "matches.txt",
        **cfg,
    }
    app = wasi_app(
        args,
        mode,
        commands,
        timeout,
        "rg",
        asset("wasm"),
        f"https://github.com/BurntSushi/ripgrep/tree/{VERSION}",
        options,
        {"ripgrep · Rust · wasi-libc": gzip_asset(asset("notices"))},
        [],
    )
    spec = app.spec
    spec["engine"].update(
        version=VERSION, note="WASI Preview 1 · single thread · Rust regex engine"
    )
    for i, task in enumerate(spec.get("tasks", [spec])):
        controls(task, zh, None if examples else PRESETS[i])
    if "tasks" in spec:
        spec["entry"] = spec["tasks"][0]["entry"]
    if not cfg.get("sample") and not examples:
        app.samples["files"] = {p: encode(s.encode()) for p, s in DEMO.items()}
        spec.update(autorun=True, samples=list(DEMO))
    return app
