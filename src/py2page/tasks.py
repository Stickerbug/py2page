"""Derive task names and presentation hints. Keep argv in the original command order."""

import re
from collections import Counter
from pathlib import PurePosixPath

from .analyze import title

# Generic concepts reused across commands. Unknown labels stay in the CLI's vocabulary.
WORDS = {
    "format": ("Format", "格式"),
    "sky": ("Sky", "天空颜色"),
    "horizon": ("Horizon", "天际线颜色"),
    "seed": ("Seed", "随机种子"),
    "stars": ("Stars", "星空"),
    "reflection": ("Reflection", "水面倒影"),
    "permissive-atx-headers": ("Relaxed headings", "允许标题省略空格"),
    "permissive-url-autolinks": ("Link URLs", "自动链接网址"),
    "permissive-www-autolinks": ("Link WWW addresses", "自动链接 WWW 地址"),
    "permissive-email-autolinks": ("Link email addresses", "自动链接邮箱"),
    "permissive-autolinks": ("Automatic links", "自动识别链接"),
    "hard-soft-breaks": ("Preserve line breaks", "保留换行"),
    "no-indented-code": ("Disable indented code", "禁用缩进代码块"),
    "verbatim-entities": ("Keep character entities", "保留字符实体"),
    "full-html": ("Full HTML document", "完整 HTML 文档"),
    "html-title": ("Page title", "网页标题"),
    "xhtml": ("XHTML", "XHTML 格式"),
    "github": ("GitHub Markdown", "GitHub 语法"),
    "commonmark": ("CommonMark", "CommonMark 语法"),
    "tables": ("Tables", "表格"),
    "tasklists": ("Task lists", "任务列表"),
    "strikethrough": ("Strikethrough", "删除线"),
    "underline": ("Underline", "下划线"),
    "latex-math": ("LaTeX math", "LaTeX 公式"),
    "wiki-links": ("Wiki links", "Wiki 链接"),
    "no-html": ("Disable embedded HTML", "禁用内嵌 HTML"),
    "no-html-blocks": ("Disable HTML blocks", "禁用 HTML 块"),
    "no-html-spans": ("Disable inline HTML", "禁用行内 HTML"),
    "collapse-whitespace": ("Collapse whitespace", "合并空白"),
    "stat": ("Statistics", "统计信息"),
    "indent": ("Indent", "缩进空格数"),
    "slurp": ("Combine inputs", "合并输入"),
    "charset": ("Character set", "字符集"),
    "target": ("Target", "兼容目标"),
    "declaration": ("Type declarations", "类型声明"),
    "declarationMap": ("Declaration maps", "声明文件映射"),
    "sourceMap": ("Source maps", "源码映射"),
    "inlineSourceMap": ("Inline source maps", "内嵌源码映射"),
    "inlineSources": ("Inline source text", "内嵌源代码"),
    "removeComments": ("Remove comments", "移除注释"),
    "noEmit": ("Check only", "仅检查"),
    "noEmitOnError": ("Skip output on errors", "有错误时停止输出"),
    "emitDeclarationOnly": ("Declarations only", "仅输出声明文件"),
    "module": ("Module", "模块"),
    "strict": ("Strict mode", "严格模式"),
    "allowJs": ("Allow JavaScript", "接受 JavaScript"),
    "checkJs": ("Check JavaScript", "检查 JavaScript"),
    "skipLibCheck": ("Skip library checks", "跳过声明文件检查"),
    "isolatedModules": ("Isolated modules", "独立模块"),
    "esModuleInterop": ("ES module interop", "ES 模块互操作"),
    "legal-comments": ("License comments", "许可注释"),
    "invert": ("Invert", "反转颜色"),
    "query": ("Query", "查询表达式"),
    "regexp": ("Pattern", "搜索表达式"),
    "line-number": ("Line numbers", "匹配行号"),
    "files-with-matches": ("Matching files", "匹配文件"),
    "count": ("Count", "统计数量"),
    "ignore-case": ("Ignore case", "忽略大小写"),
    "minify": ("Minify", "压缩"),
    "pretty-print": ("Pretty print", "美化格式"),
    "compact-output": ("Compact output", "紧凑输出"),
    "raw-output": ("Raw output", "原文输出"),
    "yaml-output": ("YAML", "YAML"),
    "image-size": ("Image size", "图片尺寸"),
    "invert-black-and-white": ("Invert black and white", "反转黑白"),
    "types": ("Types", "数据类型"),
    "json": ("JSON", "JSON"),
    "bundle": ("Bundle", "合并依赖"),
    "to": ("Output format", "输出格式"),
    "output-format": ("Output format", "输出格式"),
    "from": ("Input format", "输入格式"),
    "shift": ("Shift later", "延后时间"),
    "shift-back": ("Shift earlier", "提前时间"),
    "print": ("Output template", "输出模板"),
    "quality": ("Quality", "质量"),
    "decompress": ("Decompress", "解压"),
    "compress": ("Compress", "压缩"),
    "no-copy-stat": ("Skip file attributes", "跳过文件属性"),
    "force": ("Overwrite existing file", "覆盖已有文件"),
    "title": ("Title", "标题"),
    "theme": ("Theme", "主题"),
    "page-size": ("Page size", "分页大小"),
    "metadata": ("Metadata", "元数据"),
    "sort": ("Sort", "排序"),
    "column": ("Column", "列名"),
    "group-by": ("Group by", "分组列"),
    "sort-by": ("Sort by", "排序列"),
    "equals": ("Equals", "匹配内容"),
    "order": ("Order", "顺序"),
    "filter": ("Filter", "筛选"),
    "summary": ("Summary", "汇总"),
    "convert": ("Convert", "转换"),
    "extract": ("Extract", "提取"),
    "limit": ("Limit", "数量上限"),
    "size": ("Size", "大小"),
    "scale": ("Scale", "缩放"),
    "width": ("Width", "宽度"),
    "height": ("Height", "高度"),
    "formats": ("Formats", "格式列表"),
    "language": ("Language", "语言"),
    "encoding": ("Encoding", "编码"),
    "delimiter": ("Delimiter", "分隔符"),
    "sheet": ("Sheet", "工作表"),
    "separator": ("Separator", "分隔符"),
    "sep": ("Separator", "分隔符"),
    "header": ("First row as headers", "首行作为表头"),
    "font": ("Font", "字体"),
    "style": ("Style", "样式"),
    "extension": ("Extension", "扩展"),
    "minimal": ("Brief output", "简洁输出"),
    "text": ("Text", "文本"),
    "content": ("Content", "内容"),
    "color": ("Color", "颜色"),
    "reverse": ("Reverse", "倒序"),
    "preview": ("Preview", "预览"),
    "export": ("Export", "导出"),
    "list": ("List", "列表"),
    "info": ("Info", "信息"),
}
TECHNICAL = re.compile(
    r"(?:^|-)(?:quiet|verbose|debug|log|warnings?|progress|config|threads|retries|timeout|cache|encoding|no-copy-stat)(?:-|$)"
)
TARGETS = ("format", "to", "output-format", "type", "mode", "style", "action")
TEMPLATE = re.compile(r"%\([^)]+\)[+#0-9. -]*[a-zA-Z]")


def word(text, zh):
    return WORDS.get(text, (title(text),) * 2)[int(zh)]


def key(field):
    return (
        field.get("concept", field.get("longFlag", field["key"]))
        .lstrip("-")
        .split(":")[0]
        .replace("_", "-")
    )


def hidden(f):
    return f["kind"] in ("literal", "output") or f.get("fixed")


def is_source(f):
    return f["kind"] in ("file", "folder", "stdin", "textarea") or (
        f["kind"] == "text"
        and (
            not f.get("flag")
            or key(f) in ("url", "input", "text", "content")
            or str(f["value"]).startswith(("https://", "http://"))
        )
    )


def editable_files(tasks):
    """Bring the document into the form when it is the main editable input."""
    text = {
        ".md",
        ".markdown",
        ".rst",
        ".txt",
        ".json",
        ".json5",
        ".yaml",
        ".yml",
        ".toml",
        ".html",
        ".htm",
        ".xml",
        ".css",
        ".less",
        ".scss",
        ".js",
        ".ts",
        ".py",
        ".sql",
    }
    any_files = False
    for task in tasks:
        primary = [f for f in task["fields"] if not hidden(f) and not f.get("advanced")]
        documents = [f for f in primary if f["kind"] == "file"]
        any_files |= any(f["kind"] == "file" for f in task["fields"])
        if len(documents) != 1 or len(primary) > 3:
            continue
        if any(f["kind"] in ("stdin", "folder", "textarea") for f in primary):
            continue
        field = documents[0]
        if PurePosixPath(field.get("path", "")).suffix.lower() in text:
            field["inline"] = True
    return any_files


def preset(task, others, counts, zh):
    """Choose a short distinguishing label, never raw URLs or long template values."""
    fields = task["fields"]
    command = next((f.get("command") for f in fields if f.get("command")), None)
    if not command:
        command = next(
            (
                f["value"]
                for f in fields
                if f["kind"] == "literal" and not f.get("flag") and f["value"] not in ("-", "--")
            ),
            None,
        )
    if command and counts[("command", command)] == 1:
        return word(command, zh)
    if all(task["entry"]["command"] != o["entry"]["command"] for o in others):
        return title(task["entry"]["command"])

    # Same command, different ways to supply the data. Prefer these concrete
    # choices to a short option like "-w" or an uninformative task number.
    def input_mode(item):
        kinds = {f["kind"] for f in item["fields"] if f["kind"] in ("file", "folder", "stdin")}
        if len(kinds) != 1:
            return None
        if "folder" in kinds:
            return "batch" if any(f.get("expand") for f in item["fields"]) else "folder"
        return next(iter(kinds))

    mode = input_mode(task)
    modes = [input_mode(other) for other in others]
    if mode and all(modes) and mode not in modes:
        return {
            "folder": ("Folder", "文件夹"),
            "batch": ("Multiple files", "多个文件"),
            "file": ("File", "文件"),
            "stdin": ("Paste text", "粘贴文本"),
        }[mode][zh]
    # A mode switch such as --list-formats can define the whole task.
    unique = [
        f
        for f in fields
        if f.get("flag")
        and not hidden(f)
        and not is_source(f)
        and counts[f["key"]] == 1
        and not TECHNICAL.search(key(f))
    ]
    for f in unique:
        if key(f) in TARGETS:
            continue
        if f["kind"] == "bool" and key(f).startswith(("list-", "show-", "get-", "print-", "dump-")):
            if not any(f["key"] in other.get("when", {}) for other in fields):
                f["fixed"] = True
        return f.get("label") or word(key(f), zh)
    for f in fields:
        value = str(f.get("value", ""))
        if (
            key(f) == "to"
            and counts[f["key"]] == len(others) + 1
            and len(fields) < max(len(o["fields"]) for o in others)
        ):
            return "转换格式" if zh else "Convert format"
        if f.get("prefix"):
            return "筛选格式" if zh else "Filter formats"
        if key(f) in TARGETS and counts[(f["key"], value)] == 1:
            if re.fullmatch(r"[A-Za-z][\w-]{0,19}", value) and len(value) > 1:
                label = (
                    value.upper() if key(f) in ("to", "format", "output-format") else title(value)
                )
                return f"{word(command, zh)} · {label}" if command else label
            if counts[f["key"]] == 1:
                return word(key(f), zh)
    for f in fields:
        value = str(f.get("value", ""))
        if f["kind"] == "output":
            suffix = PurePosixPath(value).suffix[1:]
            if suffix and counts[("extension", suffix)] == 1:
                return suffix.upper()
        if TEMPLATE.search(value):
            column = re.search(r"%\(([\w-]+)\.[:.]", value)
            if column:
                return word(column[1], zh)
            if re.search(r"%\(\.?\{", value):
                return word("metadata", zh)
            return "文本摘要" if zh else "Text summary"
    for f in fields:
        value = str(f.get("value", ""))
        if (
            f.get("flag")
            and not hidden(f)
            and not is_source(f)
            and f["kind"] in ("select", "number", "color", "text")
            and counts[(f["key"], value)] == 1
            and not re.search(r"pass|secret|key|token|cookie|auth", key(f), re.I)
            and re.fullmatch(r"[#\w.+-]{1,20}", value)
        ):
            return f"{f['label']} · {value}{f.get('unit', '')}"
    if command:
        return word(command, zh)
    for f in fields:
        if f["kind"] == "output" and counts[(f["key"], str(f["value"]))] == 1:
            return title(PurePosixPath(f["value"]).stem)
    return "任务" if zh else "Task"


def conditions(fields):
    """Recognize a positive feature switch followed by its qualified options."""
    by_key = {f["key"]: f for f in fields if not hidden(f)}
    switches = {}
    for flag, f in by_key.items():
        if f["kind"] == "bool" and f["value"] and not key(f).startswith(("no-", "disable-")):
            feature = re.sub(r"^(enable|with|write|extract|include|use)-", "", key(f))
            if len(feature) >= 3:
                switches[feature.rstrip("s")] = flag
    for f in by_key.values():
        if "when" not in f and f.get("flag") and f["kind"] not in ("bool", "file"):
            prefix = key(f).split("-")[0].rstrip("s")
            if "-" in key(f) and prefix in switches:
                f["when"] = {switches[prefix]: True}
        if "when" in f:
            rule = f["when"]
            if not isinstance(rule, dict) or not rule:
                raise ValueError(f"Expected a table of field values in when for {f['key']}")
            for parent, value in rule.items():
                source = by_key.get(parent)
                if not source or source.get("when") or source is f or source["kind"] == "file":
                    raise ValueError(f"Invalid or nested condition on {parent} for {f['key']}")
                if not isinstance(value, (str, bool, int, float)):
                    raise ValueError(f"Invalid condition value for {parent}")
                if source["kind"] == "bool" and not isinstance(value, bool):
                    raise ValueError(f"Expected true or false for {parent}")


def layout(fields, overrides, zh, multiple):
    # The UI uses the separate order hint. Rearranging argv can change a CLI's meaning.
    visible = [f for f in fields if not hidden(f)]
    for f in visible:
        name = key(f)
        custom = overrides.get(f["key"], {})
        value = str(f.get("value", ""))
        if "label" not in custom:
            if value.startswith(("https://", "http://")):
                f["label"] = "网址" if zh else "URL"
            elif (
                name == "arg1"
                and f["kind"] == "text"
                and not f.get("flag")
                and f["label"] == title(f["key"])
            ):
                f["label"] = "输入文本" if zh else "Input text"
            elif name in WORDS and (
                multiple or zh or f.get("extra") or name in ("print", "sep", "header")
            ):
                f["label"] = word(name, zh)
            elif f.get("flag") and "-" in name and f["label"].count(" ") == 0:
                f["label"] = title(name)
        # Keep a single numeric constraint editable, preserving the surrounding
        # selector exactly, e.g. best[height<=720]. Never evaluate expressions.
        match = re.fullmatch(r"([\w*-]+\[([\w-]+)(<=|>=))([1-9]\d{0,7})\]", value)
        if name in TARGETS and match and f["kind"] == "text" and not custom:
            prefix, attribute, op, number = match.groups()
            label = word(attribute, zh)
            suffix = (
                ("上限" if op == "<=" else "下限") if zh else (" (max)" if op == "<=" else " (min)")
            )
            f.update(
                kind="number",
                value=number,
                step=1,
                min=1,
                prefix=prefix,
                suffix="]",
                label=label + suffix,
            )
        if (
            name in ("column", "group-by", "sort-by", "value-column", "key-column")
            and f["kind"] == "text"
            and not custom
        ):
            f["suggest"] = "columns"
        if name in ("sep", "separator", "delimiter") and f["kind"] == "text" and not custom:
            f["suggest"] = "separator"
        if f.get("extra"):
            priority = 6
        elif is_source(f):
            priority = 0
        elif f.get("suggest"):
            priority = 1
        elif TECHNICAL.search(name) or TEMPLATE.search(value):
            priority = 5
        elif name in TARGETS:
            priority = 1
        elif f["kind"] in ("select", "number", "color"):
            priority = 2
        elif f["kind"] == "bool":
            priority = 4
        else:
            priority = 3
        if f.get("extra") and "advanced" not in custom:
            f["advanced"] = True
        if multiple or len(visible) > 4 or priority == 0:
            f["priority"] = priority
    if multiple or len(visible) > 4:
        for i, f in enumerate(sorted(visible, key=lambda f: f["priority"])):
            if "advanced" not in overrides.get(f["key"], {}):
                f["advanced"] = f["priority"] > 0 and (i >= 4 or f["priority"] >= 5)
    conditions(fields)
    for f in visible:
        for parent in f.get("when", {}):
            controller = next(item for item in visible if item["key"] == parent)
            if controller.get("advanced"):
                f["advanced"] = True
            f["priority"] = max(f.get("priority", 1), controller.get("priority", 1) + 0.25)


def stdout_presets(tasks, overrides):
    """When each example exports a different format, the tab is the format control."""
    if len(tasks) < 2:
        return
    fields = []
    for task in tasks:
        choices = [f for f in task["fields"] if f.get("stdoutFormat")]
        if len(choices) != 1 or choices[0]["key"] in overrides:
            return
        fields.append(choices[0])
    extensions = [PurePosixPath(t["stdout"]).suffix[1:] for t in tasks]
    if len(set(extensions)) != len(tasks) or any(not s for s in extensions):
        return
    for task, f, ext in zip(tasks, fields, extensions, strict=True):
        task["title"] = task.get("title") or ext.upper()
        task["icon"] = "grid" if ext in ("csv", "tsv") else "code"
        f["fixed"] = True
        f.pop("stdoutFormat")


def format_presets(tasks, overrides):
    """When tabs select an export format, keep each format and filename together."""
    if len(tasks) < 2 or len({t["entry"]["command"] for t in tasks}) != 1:
        return
    pairs = []
    for task in tasks:
        fields = task["fields"]
        formats = [
            f
            for f in fields
            if f.get("flag")
            and key(f) in ("format", "output-format", "to")
            and f["kind"] in ("text", "select")
            and re.fullmatch(r"[a-zA-Z][\w-]{0,20}", f["value"])
        ]
        outputs = [f for f in fields if f["kind"] == "output"]
        if len(formats) != 1 or len(outputs) > 1:
            return
        fmt = formats[0]
        destination = outputs[0]["value"] if outputs else task["stdout"]
        suffix = PurePosixPath(destination).suffix[1:].lower()
        if not outputs and fmt["value"].lower() != suffix:
            return
        if not suffix or fmt["key"] in overrides or any(f.get("when") for f in fields):
            return
        pairs.append((fmt, suffix))
    if (
        len({key(f) for f, _ in pairs}) != 1
        or len({f["value"] for f, _ in pairs}) < len(tasks)
        or len({suffix for _, suffix in pairs}) < len(tasks)
    ):
        return
    labels = {"md": "Markdown", "tex": "LaTeX", "rst": "reStructuredText"}
    for task, (fmt, suffix) in zip(tasks, pairs):
        fmt["fixed"] = True
        task["title"] = task.get("title") or labels.get(suffix, suffix.upper())
        task["icon"] = {"md": "grid", "html": "code", "tex": "math"}.get(suffix, "file")


def organize(tasks, overrides, language):
    """Only share the same logical input. Settings and results stay task-local."""
    zh = language == "zh"
    multi = len(tasks) > 1
    format_presets(tasks, overrides)
    stdout_presets(tasks, overrides)
    counts = Counter()
    sources = Counter()
    for task in tasks:
        for f in task["fields"]:
            counts[f["key"]] += 1
            counts[(f["key"], str(f.get("value", "")))] += 1
            if f.get("command") or f["kind"] == "literal":
                counts[("command", f["value"])] += 1
            if f["kind"] == "output":
                counts[("extension", PurePosixPath(f["value"]).suffix[1:])] += 1
            if is_source(f):
                sources[source_id(f)] += 1
        layout(task["fields"], overrides, zh, multi)
    if not multi:
        return
    labels = set()
    slots = {identity: str(i) for i, identity in enumerate(sources)}
    for index, task in enumerate(tasks, 1):
        others = [o for o in tasks if o is not task]
        base = task.get("title") or preset(task, others, counts, zh)
        label = base
        counter = 1
        if base in ("Task", "任务"):
            label = f"{base} {index}"
        while label in labels:
            counter += 1
            label = f"{base} {counter}"
        labels.add(label)
        task.update(id=f"task-{index}", title=label)
        concepts = [f.get("command") or key(f) for f in task["fields"]]
        icons = {
            "shift": "later",
            "shift-back": "earlier",
            "sort": "sort",
            "filter": "filter",
            "summary": "chart",
            "list": "grid",
            "to": "swap",
            "format": "filter",
        }
        task["icon"] = task.get("icon") or next(
            (icons[k] for k in concepts if k in icons),
            "grid" if label == word("formats", zh) else "file",
        )
        for f in task["fields"]:
            if is_source(f) and sources[source_id(f)] > 1:
                f["share"] = slots[source_id(f)]


def source_id(field):
    if field["kind"] == "file" and field.get("path"):
        return ("file", field["path"], field.get("accept"))
    return (field["kind"], field["key"], str(field.get("value", "")), field.get("accept"))
