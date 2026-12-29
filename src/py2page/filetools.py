"""Single-file command profiles using the existing form and argv model.

Only documented options enter the profile. Examples describe guest files, never
paths to read from the builder's working directory.
"""

import re
import shlex
from pathlib import Path

from . import BRAND
from .arguments import label_tasks
from .assets import encode
from .build import WEB, Prepared, explicit_files
from .docfields import DOC_FORMATS, document_fields
from .filefields import control, guest_file, literal
from .mediafields import media_fields

FILE_TOOLS = {
    "tesseract": ("Tesseract OCR", ("Extract text", "提取文字"), ".png,.jpg,.jpeg"),
    "magick": ("ImageMagick", ("Convert image", "处理图片"), ".png,.jpg,.jpeg,.webp"),
    "ffmpeg": (
        "FFmpeg",
        ("Process media", "开始处理"),
        ".mp4,.mov,.m4v,.webm,.mkv,.mp3,.wav,.m4a,.ogg,.flac",
    ),
    "pandoc": (
        "Pandoc",
        ("Convert document", "转换文档"),
        ".md,.markdown,.txt,.docx,.html,.htm,.rst,.odt,.tex",
    ),
    "sqlite3": ("SQLite", ("Run query", "运行查询"), ".db,.sqlite,.sqlite3,.db3"),
}
OUTPUT_TYPES = {
    "ffmpeg": {
        "png",
        "jpg",
        "webp",
        "mp4",
        "webm",
        "mkv",
        "mp3",
        "wav",
        "m4a",
        "flac",
        "ogg",
        "gif",
    },
    "magick": {"png", "jpg", "jpeg", "webp"},
    "pandoc": set(DOC_FORMATS),
}


def demo_database():
    import sqlite3

    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE orders (product TEXT, units INTEGER, price INTEGER)")
        db.executemany(
            "INSERT INTO orders VALUES (?, ?, ?)",
            [
                ("Travel journal", 18, 24),
                ("Map", 24, 8),
                ("Canvas bag", 11, 32),
                ("Postcard set", 14, 12),
                ("Pencil case", 7, 16),
                ("Water bottle", 9, 28),
            ],
        )
        db.commit()
        return db.serialize()
    finally:
        db.close()


def demo_files(tool):
    if tool == "sqlite3":
        return {"orders.db": demo_database()}
    names = {
        "tesseract": {"receipt.png": "receipt.png"},
        "magick": {"coast.png": "coast.png"},
        "ffmpeg": {"scene.mp4": "scene.mp4"},
        "pandoc": {"notes.md": "notes.md", "notes.docx": "notes.docx"},
    }[tool]
    return {name: (WEB / path).read_bytes() for name, path in names.items()}


def sql_fields(tokens, zh):
    mode, header = "csv", False
    while tokens and tokens[0].startswith("-"):
        option = tokens.pop(0)
        if option in ("-csv", "-json"):
            mode = option[1:]
        elif option in ("-header", "-headers"):
            header = True
        else:
            raise ValueError(f"Unsupported sqlite3 option {option}")
    if len(tokens) != 2 or not re.match(r"\s*(?:SELECT|WITH|EXPLAIN|VALUES)\b", tokens[1], re.I):
        raise ValueError("Use sqlite3 -header -csv data.db 'SELECT ...' with one SQL statement")
    src, query = tokens
    fields = []
    if header:
        fields.append(literal("-header"))
    fields.extend(
        [
            control(
                "format",
                "导出格式" if zh else "Export format",
                mode,
                "select",
                choices=["csv", "json"],
                prefix="-",
                suffix="",
                priority=2,
            ),
            dict(kind="file", key="source"),
            control("sql", "SQL 查询" if zh else "SQL query", query, "textarea", priority=1),
        ]
    )
    return src, fields


def file_task(tool, example, label, index, zh, samples, *, models=None, defaults=False):
    tokens = shlex.split(example)
    if not tokens or tokens.pop(0) != tool:
        raise ValueError(f"Start the example with {tool}")
    if any("\0" in t for t in tokens):
        raise ValueError("Invalid command argument")
    entry = dict(kind="engine", command=tool)
    if tool == "tesseract":
        from .ocr import fields as ocr_fields

        src, out, fields = ocr_fields(tokens, models, zh, demo=defaults)
    elif tool == "sqlite3":
        src, fields = sql_fields(tokens, zh)
        out = "results.csv"
    else:
        if tool == "pandoc":
            src, out, fields, entry["document"], entry["options"] = document_fields(tokens, zh)
        else:
            if len(tokens) < 2:
                raise ValueError("Specify input and output filenames")
            out = tokens.pop()
            src, fields = media_fields(tool, tokens, zh)
        suffix = guest_file(out)
        if suffix not in OUTPUT_TYPES[tool] or src == out:
            raise ValueError("Use a distinct output filename in a supported format")
        if tool == "magick":
            fields.append(
                control(
                    "format",
                    "输出格式" if zh else "Output format",
                    suffix,
                    "select",
                    choices=["webp", "png", "jpeg" if suffix == "jpeg" else "jpg"],
                    prefix=out[: -len(suffix)],
                    suffix="",
                    priority=2,
                )
            )
        elif tool != "pandoc":
            fields.append(dict(kind="output", key="output", value=out))
    ext = guest_file(src)
    accept = FILE_TOOLS[tool][2]
    if "." + ext not in accept.split(","):
        raise ValueError(f"Unsupported input. Choose {accept}")
    if tool == "pandoc":
        accept = {
            "md": ".md,.markdown,.txt",
            "markdown": ".md,.markdown,.txt",
            "html": ".html,.htm",
        }.get(ext, "." + ext)
    matched = [name for name in samples if Path(name).suffix.lower() in accept.split(",")]
    sample = src if src in matched else matched[0] if len(matched) == 1 else None
    item = next(f for f in fields if f["kind"] == "file")
    item.update(
        path=src,
        required=True,
        priority=0,
        accept=accept,
        share="file:" + accept,
        label="输入文件" if zh else "Source file",
    )
    if tool == "pandoc" and ext in {"md", "markdown", "txt", "rst", "tex"}:
        item["inline"] = True
    if sample:
        item["sample"] = sample
    return dict(
        id=f"task-{index}", title=label, description="", fields=fields, entry=entry, stdout=out
    )


def prepare_file_tool(tool, engine, cfg, mode, examples, timeout):
    if cfg.get("stdin") or "stdout" in cfg:
        raise ValueError("Use filenames in the example instead of --stdin or --stdout")
    zh = cfg.get("language") == "zh"
    title, action, _ = FILE_TOOLS[tool]
    paths = cfg.get("sample", [])
    demo = not examples and not paths
    samples = {k: encode(v) for k, v in demo_files(tool).items()} if demo else explicit_files(paths)
    items = [(f"任务 {i}" if zh else f"Task {i}", ex) for i, ex in enumerate(examples, 1)] or [
        (row[zh], row[2]) for row in engine.examples
    ]
    models = None
    if tool == "tesseract":
        from .ocr import languages

        models = languages(cfg, examples)
    tasks = [
        file_task(tool, ex, label, i, zh, samples, models=models, defaults=not examples)
        for i, (label, ex) in enumerate(items, 1)
    ]
    if examples:
        label_tasks(tasks)
        if tool not in ("sqlite3", "tesseract"):
            name_operations(tasks, zh)
    used = {field.get("sample") for t in tasks for field in t["fields"]}
    if set(samples) - used:
        raise ValueError("Choose samples matching the input filename or supported file type")
    description = engine.description[zh]
    if examples and tool not in ("sqlite3", "tesseract"):
        description = {
            "magick": (
                "Edit an image locally and preview the result.",
                "在本机处理图片并预览效果。",
            ),
            "ffmpeg": (
                "Process a local video or audio file and preview the result.",
                "在本机处理视频或音频并预览效果。",
            ),
            "pandoc": (
                "Convert documents locally and preview the result.",
                "在本机转换文档并预览内容。",
            ),
        }[tool][zh]
    spec = dict(
        schema=2,
        mode=mode,
        brand=BRAND,
        name=tool,
        fileTool=True,
        language="zh" if zh else "en",
        sources=[],
        packages=[],
        description=cfg.get("description", description),
        title=cfg.get("title", title),
        action=cfg.get("action", action[zh]),
        timeout=timeout,
        engine=dict(
            label=engine.upstream,
            package=engine.package,
            version=engine.version,
            url=engine.url,
            sha256=engine.digest,
            note=engine.note,
        ),
        autorun=demo,
        samples=list(samples),
        warnings=[],
    )
    if models:
        spec["engine"]["models"] = models
    if tool in ("ffmpeg", "pandoc", "magick"):
        spec["warnings"].append(
            "Review bundled licenses and corresponding source requirements before redistribution. See docs/files.md."
        )
    if tool == "ffmpeg" and not examples:
        tasks[2]["description"] = (
            "快速剪辑从邻近关键帧开始，实际时长可能略有偏差。"
            if zh
            else "Fast cuts start at a nearby keyframe. Duration may vary slightly."
        )
    if tool == "sqlite3" and not examples:
        spec["schemaQuery"] = next(f["value"] for f in tasks[1]["fields"] if f["key"] == "sql")
        if not demo:
            next(f for f in tasks[0]["fields"] if f["key"] == "sql")["value"] = spec["schemaQuery"]
    for k in ("entry", "fields", "stdout"):
        spec[k] = tasks[0][k]
    if len(tasks) > 1:
        spec["tasks"] = tasks
    return Prepared(spec, {}, {"files": samples}, {}, {})


def name_operations(tasks, zh):
    """Prefer distinguishing actions for examples with the same output type."""
    actions = {
        "-frames:v": ("Save a frame", "截取画面"),
        "-vframes": ("Save a frame", "截取画面"),
        "-vn": ("Extract audio", "提取音频"),
        "-an": ("Mute video", "静音视频"),
        "-vf": ("Filter video", "视频滤镜"),
        "-af": ("Adjust audio", "调整音频"),
        "-crf": ("Compress video", "压缩视频"),
        "-t": ("Trim clip", "剪辑片段"),
        "-to": ("Trim clip", "剪辑片段"),
        "-extent": ("Fit canvas", "调整画布"),
        "-thumbnail": ("Thumbnail", "生成缩略图"),
        "-negate": ("Invert colors", "反转颜色"),
        "-rotate": ("Rotate", "旋转图片"),
        "-blur": ("Blur", "模糊图片"),
        "-sharpen": ("Sharpen", "锐化图片"),
        "-resize": ("Resize", "调整尺寸"),
        "-colorspace": ("Color space", "转换色彩"),
        "--toc": ("With contents", "生成目录"),
        "--shift-heading-level-by": ("Shift headings", "调整标题"),
        "--number-sections": ("Number sections", "章节编号"),
        "--standalone": ("Full document", "独立文档"),
        "--columns": ("Wrap text", "文本换行"),
    }
    formats = [Path(t["stdout"]).suffix[1:].upper() for t in tasks]
    operations = [{f["key"] for f in t["fields"] if f.get("value") is not False} for t in tasks]
    for task, fmt, keys in zip(tasks, formats, operations, strict=True):
        if formats.count(fmt) == 1:
            task["title"] = fmt
            if len(set(formats)) == len(formats):
                continue
        for key, label in actions.items():
            if key in keys and sum(key in ks for ks in operations) == 1:
                task["title"] = label[zh]
                break
