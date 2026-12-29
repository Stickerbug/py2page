"""Bind a wheel's public CLI declarations to the operations the browser implements."""

import re
from collections import Counter
from copy import deepcopy
from urllib.parse import urlsplit

from .catalog import catalog


def _select(field, value, label):
    if value not in field["choices"]:
        field["choices"].append(value)
        field["optionLabels"][value] = label
    field["value"] = value


def _apply(task, flag, values, translate):
    """Return how the option was bound. Never pass unknown argv to the worker."""
    target = task["entry"]["target"]
    if flag in {"--list-formats", "--extract-audio", "--no-playlist"}:
        return "applied"
    if flag in {"--write-subs", "--skip-download"}:
        return "applied" if target == "captions" else "combination"
    if flag in {"--format", "--sub-langs"}:
        field = next((f for f in task["fields"] if f["key"] == flag), None)
        if not field:
            return "combination"
        value = values[0]
        if flag == "--format":
            match = re.fullmatch(r"(?:b|best)(?:\[height<=([1-9]\d{0,4})\])?", value)
            if not match:
                return "value"
            if height := match[1]:
                _select(
                    field,
                    f"best[height<={height}]",
                    translate(f"Up to {height}p", f"最高 {height}p"),
                )
            else:
                field["value"] = "best"
        elif value == "first" or re.fullmatch(r"[a-zA-Z]{2,3}(?:[-_][a-zA-Z0-9]{1,8}){0,3}", value):
            _select(field, value, value)
        else:
            return "value"
        return "applied"
    if flag == "--sub-format":
        if target != "captions":
            return "combination"
        choices = {
            "vtt/srt": translate("Prefer VTT", "优先 VTT"),
            "srt/vtt": translate("Prefer SRT", "优先 SRT"),
            "vtt": "VTT",
            "srt": "SRT",
        }
        if values[0] not in choices:
            return "value"
        task["fields"].append(
            dict(
                key=flag,
                label=translate("Subtitle format", "字幕格式"),
                kind="select",
                choices=list(choices),
                optionLabels=choices,
                value=values[0],
                required=True,
            )
        )
        return "applied"
    if flag == "--audio-format":
        if target != "audio":
            return "combination"
        return "applied" if values[0] == "best" else "value"
    if flag in {"--paths", "--no-overwrites"}:
        if target == "grid":
            return "combination"
        if flag == "--no-overwrites":
            task["noOverwrites"] = True
        else:
            # Portable, relative destinations only. The user selects the root at save time.
            dest = values[0].removeprefix("home:").replace("\\", "/")
            parts = [] if dest == "." else dest.removeprefix("./").split("/")
            if len(parts) > 6 or any(
                not re.fullmatch(r"[\w][\w .()-]{0,63}", p) or p.endswith((".", " ")) for p in parts
            ):
                return "value"
            task["folder"] = parts
        return "permission"
    if flag == "--output":
        if target == "grid":
            return "combination"
        # A basename stays independent of any user-selected destination.
        match = re.fullmatch(
            r"([\w][\w .()-]{0,89})\.(?:%\(ext\)s|mp4|webm|m4a|weba|srt|vtt)", values[0]
        )
        if not match or match[1].endswith((".", " ")):
            return "value"
        task["fields"].append(
            dict(
                key=flag,
                kind="text",
                label=translate("Output name", "输出文件名"),
                value=match[1],
                required=True,
                help=translate(
                    "Processed files use the actual format extension. The website chooses its own filenames.",
                    "处理后自动添加实际扩展名。通过网站下载时由网站命名。",
                ),
            )
        )
        return "applied"
    return "unavailable"


def _task(parts, templates, translate):
    sources = [p["value"] for p in parts if p.get("url")]
    if len(sources) != 1 or any(p.get("literal", "--") != "--" for p in parts):
        raise ValueError("Each media example needs one HTTPS URL")
    source = urlsplit(sources[0])
    if source.scheme != "https" or not source.hostname or source.username or source.password:
        raise ValueError("Expected an HTTPS media URL without credentials")
    switches = [p for p in parts if "flag" in p]
    last = {p["flag"]: i for i, p in enumerate(switches)}
    if "--extract-audio" in last and "--list-formats" in last:
        raise ValueError("Use separate examples for audio and format listing")
    if "--list-formats" in last:
        key = "grid"
    elif "--extract-audio" in last:
        key = "audio"
    elif "--skip-download" in last and "--write-subs" in last:
        key = "captions"
    else:
        key = "video"
    task = deepcopy(templates[key])
    bindings = []
    for index, part in enumerate(switches):
        flag = part["flag"]
        if (
            flag
            in {"--format", "--sub-langs", "--sub-format", "--audio-format", "--output", "--paths"}
            and index != last[flag]
        ):
            status = "overridden"
        else:
            status = _apply(task, flag, part["values"], translate)
        bindings.append(dict(flag=flag, spelling=part["spelling"], status=status))
    task["bindings"] = bindings
    return task


def convert_examples(wheel, examples, templates, language, translate):
    """Analyze the pinned wheel as data. Serialize only task controls and option names."""
    if (
        not isinstance(examples, list)
        or not examples
        or any(not isinstance(e, str) for e in examples)
    ):
        raise ValueError("Provide a list of media commands")
    entry, source = wheel.entry("yt-dlp")
    model = catalog(
        source,
        entry["command"],
        wheel=wheel,
        module=entry["target"].partition(":")[0],
        examples=examples,
        language=language,
        is_video=True,
    )
    base = {task["entry"]["target"]: task for task in templates}
    tasks = [_task(item["parts"], base, translate) for item in model["tasks"]]
    repeated = Counter(t["id"] for t in tasks)

    # Prefer the distinguishing quality or language over a numbered tab.
    def preset_title(task):
        for field in task["fields"]:
            if field["key"] in ("--format", "--sub-langs"):
                value = field["value"]
                if value == "best":
                    return translate("Best quality", "最佳画质")
                return field["optionLabels"][value]
        return ""

    names = Counter(preset_title(t) for t in tasks)
    counts = Counter()
    for task in tasks:
        name = task["id"]
        if repeated[name] > 1:
            counts[name] += 1
            task["id"] = f"{name}-{counts[name]}"
            label = preset_title(task)
            if label and names[label] == 1:
                task["title"] = label
            else:
                task["title"] += f" {counts[name]}"
            # Different examples can have different defaults for the same field.
            for field in task["fields"]:
                field.pop("share", None)
    return tasks, len(model["options"])
