"""Order-sensitive ImageMagick and FFmpeg operations."""

import re

from .filefields import choice, control, literal, number, take


def media_fields(tool, tokens, zh):
    """Keep option order, including FFmpeg input seeking vs output seeking."""
    image = tool == "magick"
    fields = []
    source = None
    if image and (not tokens or tokens[0].startswith("-")):
        raise ValueError("Put the input image before the operations")
    toggles = (
        {
            "-flip": ("Flip vertically", "垂直翻转"),
            "-flop": ("Mirror horizontally", "水平翻转"),
            "-auto-orient": ("Auto orient", "自动校正方向"),
            "-negate": ("Invert colors", "反转颜色"),
            "-strip": ("Remove metadata", "移除元数据"),
        }
        if image
        else {
            "-an": ("Mute audio", "移除音频"),
            "-vn": ("Exclude video", "移除视频"),
            "-y": ("Replace output", "覆盖输出"),
            "-hide_banner": ("Hide banner", "隐藏版本信息"),
        }
    )
    ranges = (
        {
            "-quality": ("Quality", "图片质量", 1, 100),
            "-rotate": ("Rotation (°)", "旋转角度（°）", -360, 360),
        }
        if image
        else {
            "-ss": ("Start (seconds)", "开始位置（秒）", 0, 86400),
            "-t": ("Duration (seconds)", "片段时长（秒）", 0.001, 86400),
            "-to": ("End (seconds)", "结束位置（秒）", 0.001, 86400),
            "-r": ("Frames per second", "每秒帧数", 1, 120),
            "-crf": ("Quality (CRF)", "质量（CRF）", 0, 51),
            "-q:v": ("Image quality (lower is better)", "画质（越低越清晰）", 1, 31),
        }
    )
    choices = (
        {
            "-gravity": (
                "Anchor",
                "对齐位置",
                [
                    "northwest",
                    "north",
                    "northeast",
                    "west",
                    "center",
                    "east",
                    "southwest",
                    "south",
                    "southeast",
                ],
            ),
            "-colorspace": ("Color space", "色彩空间", ["Gray", "sRGB", "RGB"]),
        }
        if image
        else {
            "-pix_fmt": ("Pixel format", "像素格式", ["yuv420p", "yuv422p", "yuv444p"]),
            "-ar": (
                "Sample rate (Hz)",
                "采样率（Hz）",
                ["8000", "16000", "22050", "24000", "32000", "44100", "48000"],
            ),
            "-ac": ("Channels", "声道数", ["1", "2"]),
            "-c:v": ("Video codec", "视频编码", ["copy", "libx264", "libvpx-vp9", "mpeg4"]),
            "-c:a": (
                "Audio codec",
                "音频编码",
                ["copy", "aac", "libmp3lame", "pcm_s16le", "flac", "libopus"],
            ),
            "-preset": (
                "Encoding speed",
                "编码速度",
                [
                    "ultrafast",
                    "superfast",
                    "veryfast",
                    "faster",
                    "fast",
                    "medium",
                    "slow",
                    "slower",
                    "veryslow",
                ],
            ),
            "-b:a": (
                "Audio bitrate",
                "音频码率",
                ["64k", "96k", "128k", "160k", "192k", "256k", "320k"],
            ),
        }
    )
    while tokens:
        flag = tokens.pop(0)
        if (image and not flag.startswith("-")) or (not image and flag == "-i"):
            if source is not None:
                raise ValueError("Use one input per example")
            source = flag if image else take(tokens, flag)
            fields.append(dict(kind="file", key="source", flag=None if image else "-i"))
        elif flag in toggles:
            if flag in ("-vn", "-y", "-hide_banner"):
                fields.append(literal(flag))
            else:
                fields.append(control(flag, toggles[flag][zh], True, "bool", flag=flag))
        elif flag in ranges:
            en, cn, low, high = ranges[flag]
            fields.append(
                number(
                    flag,
                    cn if zh else en,
                    take(tokens, flag),
                    low,
                    high,
                    flag in ("-ss", "-t", "-to"),
                )
            )
        elif flag in choices:
            en, cn, values = choices[flag]
            value = take(tokens, flag)
            if flag == "-gravity" and value.lower() in values:
                values[values.index(value.lower())] = value
            item = choice(flag, cn if zh else en, value, values)
            if flag == "-gravity":
                labels = (
                    ["左上", "顶部", "右上", "左侧", "居中", "右侧", "左下", "底部", "右下"]
                    if zh
                    else [v.title() for v in values]
                )
                item["optionLabels"] = dict(zip(values, labels, strict=True))
            fields.append(item)
        elif image and flag == "-background":
            value = take(tokens, flag)
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                raise ValueError("Use a hex background such as '#336699'")
            fields.append(
                control(flag, "背景色" if zh else "Background", value, "color", flag=flag)
            )
        elif image and flag in ("-blur", "-sharpen"):
            m = re.fullmatch(r"0x(\d+(?:\.\d+)?)", take(tokens, flag))
            if not m:
                raise ValueError(f"Use {flag} 0xSIGMA")
            label = (
                ("模糊强度" if zh else "Blur sigma")
                if flag == "-blur"
                else ("锐化强度" if zh else "Sharpen sigma")
            )
            fields.append(number(flag, label, m[1], 0.1, 20, True, prefix="0x", suffix=""))
        elif image and flag in ("-resize", "-thumbnail", "-extent"):
            value = take(tokens, flag)
            m = re.fullmatch(r"(\d+)(x?)", value)
            dimensions = re.fullmatch(r"(\d{1,4})x(\d{1,4})([!><^]?)", value)
            if dimensions and (flag != "-extent" or not dimensions[3]):
                labels = (
                    (("画布宽度", "画布高度") if zh else ("Canvas width", "Canvas height"))
                    if flag == "-extent"
                    else (("目标宽度", "目标高度") if zh else ("Target width", "Target height"))
                )
                fields.extend(pair(flag, labels, dimensions[1], dimensions[2], "x", dimensions[3]))
            elif flag == "-extent":
                raise ValueError("Use -extent WIDTHxHEIGHT")
            elif m:
                fields.append(
                    number(
                        flag,
                        "宽度（像素）" if zh else "Width (px)",
                        m[1],
                        1,
                        8192,
                        prefix="",
                        suffix=m[2],
                    )
                )
            elif re.fullmatch(r"(?:x\d{1,4}|\d{1,3}%)[!><^]?", value):
                fields.append(control(flag, "目标尺寸" if zh else "Target size", value, flag=flag))
            else:
                raise ValueError("Use an image width, WxH or a percentage")
        elif not image and flag in ("-c", "-codec", "-frames:v", "-vframes", "-movflags"):
            value = take(tokens, flag)
            if (
                value
                != {
                    "-c": "copy",
                    "-codec": "copy",
                    "-frames:v": "1",
                    "-vframes": "1",
                    "-movflags": "+faststart",
                }[flag]
            ):
                raise ValueError(f"Unsupported {flag} value")
            fields.extend([literal(flag), literal(value)])
        elif not image and flag in ("-vf", "-af"):
            fields.extend(filters(flag, take(tokens, flag), zh))
        elif not image and flag == "-b:v":
            m = re.fullmatch(r"(\d+)([kM])", take(tokens, flag))
            if not m:
                raise ValueError("Use -b:v 800k or -b:v 2M")
            fields.append(
                number(
                    flag,
                    "视频码率" if zh else "Video bitrate",
                    m[1],
                    1,
                    50000 if m[2] == "k" else 50,
                    unit=m[2],
                )
            )
        elif not image and flag == "-map":
            value = take(tokens, flag)
            if not re.fullmatch(r"0(?::(?:[av](?::\d+)?|\d+))?\??", value):
                raise ValueError("Select streams from local input 0")
            fields.extend((literal(flag), literal(value)))
        else:
            raise ValueError(f"Unsupported {tool} argument {flag}")
    if not source:
        raise ValueError("Provide an input file")
    if image:
        link_dimensions(fields, zh)
        if len(fields) > 6:
            for f in fields:
                if f["key"] in {"-gravity", "-background", "-strip", "-auto-orient"}:
                    f["advanced"] = True
                    f["group"] = "画布和元数据" if zh else "Canvas and metadata"
    else:
        constrain_media(fields, zh)
    return source, fields


def link_dimensions(fields, zh):
    """Recognize the common scale-to-cover followed by a centered crop."""
    dims = [f for f in fields if f.get("pair")]
    if [f["key"] for f in dims] != ["-resize", "-resize.height", "-extent", "-extent.height"]:
        return
    width, height, canvas_w, canvas_h = dims
    if (
        height["suffix"] != "^"
        or width["value"] != canvas_w["value"]
        or height["value"] != canvas_h["value"]
    ):
        return
    # Keep separate overrides for users who need a smaller or larger canvas.
    group = "画布和元数据" if zh else "Canvas and metadata"
    settings = dict(advanced=True, group=group)
    switch = "custom-canvas"
    fields.insert(
        fields.index(canvas_w),
        dict(
            key=switch,
            kind="bool",
            value=False,
            uiOnly=True,
            label="单独设置画布尺寸" if zh else "Set canvas size separately",
            **settings,
        ),
    )
    for original, target in ((width, canvas_w), (height, canvas_h)):
        target.update(**settings, pair=False, follow=original["key"], when={switch: True})


def pair(flag, labels, w, h, separator, suffix):
    width = number(flag, labels[0], w, 1, 8192, pair=True)
    height = number(
        flag, labels[1], h, 1, 8192, pair=True, appendValue=True, prefix=separator, suffix=suffix
    )
    height["key"] += ".height"
    return width, height


def filters(flag, value, zh):
    """Edit numeric filter parameters without making filter syntax executable input."""
    settings = []
    for token in value.split(","):
        name, _, arg = token.partition("=")
        prefix = ("," if settings else "") + name + "="
        if flag == "-vf" and name == "scale" and (m := re.fullmatch(r"(\d+):(-[12])", arg)):
            f = number(
                flag,
                "宽度（像素）" if zh else "Width (px)",
                m[1],
                1,
                4096,
                prefix=prefix,
                suffix=":" + m[2],
            )
        elif flag == "-vf" and name == "fps":
            f = number(
                flag, "帧率" if zh else "Frame rate", arg, 1, 120, True, prefix=prefix, suffix=""
            )
        elif flag == "-af" and name == "volume":
            f = number(
                flag,
                "音量倍数" if zh else "Volume multiplier",
                arg,
                0,
                10,
                True,
                prefix=prefix,
                suffix="",
            )
        else:
            raise ValueError("Use -vf scale=WIDTH:-2,fps=RATE or -af volume=FACTOR")
        if any(s["filter"] == name for s in settings):
            raise ValueError("Use each filter once")
        f["filter"] = name
        if settings:
            f.update(appendValue=True, key=flag + "." + name)
        settings.append(f)
    if len(settings) == 2:
        for f in settings:
            f["pair"] = True
    return settings


def constrain_media(fields, zh):
    # Input positions are meaningful to FFmpeg. Never sort the underlying argv.
    source = next(i for i, f in enumerate(fields) if f["kind"] == "file")
    for block in (fields[:source], fields[source + 1 :]):
        keys = [f["key"] for f in block if f["kind"] != "literal"]
        if "-t" in keys and "-to" in keys:
            raise ValueError("Choose duration (-t) or end time (-to) for each FFmpeg input/output")
        if len(keys) != len(set(keys)):
            raise ValueError("Use each media option once per input or output")
    video = {"-vf", "-crf", "-preset", "-pix_fmt", "-r", "-b:v", "-q:v"}
    audio = {"-af", "-ar", "-ac", "-b:a"}
    by_key = {f["key"]: f for f in fields}
    keys = by_key.keys()
    if not keys & {"-an", "-vn"} and "-c:v" in keys and "-c:a" in keys:
        mute = dict(
            key="-an",
            flag="-an",
            label="移除音频" if zh else "Mute audio",
            kind="bool",
            value=False,
            advanced=True,
            group="音频编码" if zh else "Audio encoding",
        )
        fields.append(mute)
        by_key["-an"] = mute
    if "-an" in keys and "-vn" in keys:
        raise ValueError("Cannot remove both video and audio")
    if "-vn" in keys and keys & (video | {"-c:v"}):
        raise ValueError("Video options conflict with -vn")
    if keys & {"-c", "-codec"} and keys & (video | audio | {"-c:a", "-c:v"}):
        raise ValueError("Stream copy conflicts with filtering or encoding")
    if {"-crf", "-b:v"} <= keys:
        raise ValueError("Choose a single quality or bitrate target")
    for i, f in enumerate(fields):
        flag = f.get("flag")
        if not flag:
            continue
        if flag in {"-ss", "-t", "-to"}:
            if i < source and any(x.get("flag") == flag for x in fields[source + 1 :]):
                f.update(key=flag + ".input", label=("输入 · " if zh else "Input · ") + f["label"])
            if keys & {"-ss"} and keys & {"-t", "-to"}:
                f["pair"] = True
            continue
        if flag in video | audio | {"-c:v", "-c:a"}:
            is_audio = flag in audio | {"-c:a"}
            codec = "-c:a" if is_audio else "-c:v"
            conditions = {}
            if is_audio and "-an" in keys:
                conditions["-an"] = False
            if flag != codec and codec in keys:
                available = [c for c in by_key[codec]["choices"] if c != "copy"]
                if flag == "-preset":
                    available = ["libx264"]
                if flag == "-crf":
                    available = ["libx264", "libvpx-vp9"]
                conditions[codec] = available
            for key, valid in conditions.items():
                if by_key[key]["value"] not in (valid if isinstance(valid, list) else [valid]):
                    raise ValueError(f"{flag} conflicts with {key}")
            if conditions:
                f["when"] = conditions
            if len(fields) > 5 and flag in {
                "-preset",
                "-c:v",
                "-c:a",
                "-pix_fmt",
                "-b:a",
                "-ar",
                "-ac",
                "-b:v",
            }:
                f["advanced"] = True
                f["group"] = (
                    ("音频编码" if zh else "Audio encoding")
                    if is_audio
                    else ("视频编码" if zh else "Video encoding")
                )
