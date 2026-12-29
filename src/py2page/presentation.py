"""Describe file tasks using the same roles across Python, JavaScript and WASI apps."""

from pathlib import PurePosixPath

from .tasks import key

FORMATS = frozenset(
    "csv tsv json jsonl ndjson yaml yml toml xml html txt md ini properties "
    "png jpg jpeg webp gif bmp qoi svg pdf css js sql gz zip br".split()
)
# More formats are safe to use for copy than for guessing option arity.
DOCUMENT_TYPES = FORMATS | frozenset(
    "srt vtt ssa ass ttml docx xlsx pptx xls ods ndjson json5 mdx rst markdown ts tsx jsx "
    "jpeg heic ico avif mp3 ogg wav flac mp4 webm epub parquet geojson latex tex xml".split()
)


def declares_file(spec, suffix, mime):
    """Only use real file and output declarations when selecting optional viewers."""
    for task in spec.get("tasks", [spec]):
        if str(task.get("stdout", "")).lower().endswith(suffix):
            return True
        for field in task.get("fields", ()):
            if field["kind"] not in {"file", "output"}:
                continue
            accept = {v.strip().lower() for v in str(field.get("accept", "")).split(",")}
            if accept & {suffix, mime}:
                return True
            if any(
                str(field.get(k, "")).lower().endswith(suffix) for k in ("value", "path", "sample")
            ):
                return True
    return False


def describe(spec, tasks, cfg, sources, zh):
    """Use the input and output roles in the instructions, leaving custom copy intact."""
    # A script's own description and explicit overrides take precedence.
    if spec.get("description") and not spec.get("engine") and "description" not in cfg:
        cfg = {**cfg, "description": spec["description"]}
    kinds = {f["kind"] for t in tasks for f in t["fields"]}
    if not kinds.intersection({"file", "folder", "stdin"}) and "output" in kinds:
        for task in tasks:
            for f in task["fields"]:
                if (
                    f["kind"] == "text"
                    and not f.get("flag")
                    and f["key"] not in cfg.get("fields", {})
                    and str(f["value"]).startswith(("http://", "https://"))
                ):
                    f["label"] = "文字或网址" if zh else "Text or URL"
        spec["action"] = cfg.get("action") or ("生成文件" if zh else "Generate file")
        spec["description"] = cfg.get(
            "description",
            "输入内容，生成并下载文件。"
            if zh
            else "Enter your content, then generate and download a file.",
        )
    if not sources:
        return
    if all(any(key(f) == "query" for f in t["fields"]) for t in tasks):
        spec["action"] = cfg.get("action") or ("运行查询" if zh else "Run query")
    types = {PurePosixPath(f.get("path") or "").suffix[1:].upper() for f in sources}
    # A single input and a differently named export give useful instructions
    # without requiring a project-specific title or action in the config.
    if len(tasks) == 1 and len(sources) == 1:
        src = next(iter(types))
        if src == "JSON" and any(f.get("suggest") == "properties" for f in tasks[0]["fields"]):
            name = sources[0]["path"]
            spec["title"] = cfg.get(
                "title", spec["name"] + (" · 读取字段" if zh else " · Read properties")
            )
            spec["action"] = cfg.get("action") or ("读取字段" if zh else "Read properties")
            spec["description"] = cfg.get(
                "description",
                f"打开 {name}，选择要读取的字段。也可以输入字段名。"
                if zh
                else f"Open {name} and choose the properties to read, or type their names.",
            )
            return
        choosing = any(
            f["kind"] == "select"
            and key(f) in ("to", "output-format")
            and len(f.get("choices", [])) >= 2
            for f in tasks[0]["fields"]
        )
        if choosing and src.lower() in DOCUMENT_TYPES:
            spec["action"] = cfg.get("action") or ("转换文件" if zh else "Convert file")
            spec["description"] = cfg.get(
                "description",
                f"打开 {src} 文件，选择导出格式。"
                if zh
                else f"Open your {src} file and choose the output format.",
            )
        outputs = [f["value"] for f in tasks[0]["fields"] if f["kind"] == "output"]
        if not outputs and cfg.get("stdout"):
            outputs = [cfg["stdout"]]
        if len(outputs) == 1:
            dst = PurePosixPath(outputs[0]).suffix[1:].upper()
            if not choosing and src != dst and {src.lower(), dst.lower()} <= DOCUMENT_TYPES:
                if src == "MD":
                    src = "Markdown"
                spec["action"] = cfg.get("action") or (f"生成 {dst}" if zh else f"Create {dst}")
                spec["description"] = cfg.get(
                    "description",
                    f"选择 {src} 文件，预览并下载 {dst}。"
                    if zh
                    else f"Open your {src} file, preview the result and download the {dst}.",
                )
    formats = [t["title"] for t in tasks]
    if set(formats) == ({"压缩", "解压"} if zh else {"Compress", "Decompress"}):
        if not cfg.get("action"):
            for task in tasks:
                task["runLabel"] = task["title"] + ("文件" if zh else " file")
        spec["description"] = cfg.get(
            "description",
            "压缩文件并对比大小，或解压已有的压缩包。"
            if zh
            else "Compare file sizes after compression or switch to decompress a file.",
        )
    elif len(tasks) > 1 and all(" → " in name for name in formats):
        spec["description"] = cfg.get(
            "description",
            "选择转换方向，然后打开文件。"
            if zh
            else "Choose a conversion direction, then open a file.",
        )
        spec["action"] = cfg.get("action") or ("转换文件" if zh else "Convert file")
    if (
        "description" not in cfg
        and len(types) == 1
        and 2 <= len(tasks) <= 5
        and all(t["title"] == PurePosixPath(t["stdout"]).suffix[1:].upper() for t in tasks)
    ):
        source = types.pop()
        if source:
            spec["description"] = (
                f"选择 {source} 文件，导出为{'、'.join(formats)}。"
                if zh
                else f"Open your {source} file and export to {', '.join(formats[:-1])} or {formats[-1]}."
            )
