"""Presentation hints for yt-dlp. Only NATIVE_RULES can authorize a local argument."""

import re

VERSION = "2026.12.12"
SAMPLE_URL = "https://example.invalid/video"


def capped(height):
    return f"bv*[height<={height}]+ba/b[height<={height}]"


# Examples exercise the same parser as user-specified commands.
PRESETS = [
    ("Video", "视频", "--format bv*+ba/b --merge-output-format mp4"),
    ("Audio", "音频", "--extract-audio --audio-format mp3 --audio-quality 192K"),
    ("Subtitles", "字幕", "--skip-download --write-subs --sub-langs en --sub-format vtt"),
    ("List formats", "查看格式", "--list-formats"),
]

GROUPS = {
    "Video Format Options": "视频画质与格式",
    "Subtitle Options": "字幕",
    "Post-Processing Options": "后期处理",
    "Download Options": "下载设置",
    "Video Selection": "视频筛选",
    "Thumbnail Options": "封面",
    "Filesystem Options": "文件与路径",
    "Verbosity and Simulation Options": "日志与模拟运行",
    "Network Options": "网络",
    "General Options": "常规",
    "Authentication Options": "身份验证",
    "Extractor Options": "提取器",
    "SponsorBlock Options": "SponsorBlock",
    "Geo-restriction": "地区限制",
    "Internet Shortcut Options": "网络快捷方式",
    "Workarounds": "兼容设置",
}

LABELS = {
    "--format": ("Video quality", "视频画质"),
    "--merge-output-format": ("Merge format", "合并格式"),
    "--extract-audio": ("Extract audio", "提取音频"),
    "--audio-format": ("Audio format", "音频格式"),
    "--audio-quality": ("Audio quality", "音频质量"),
    "--skip-download": ("Skip the video file", "跳过视频文件"),
    "--write-subs": ("Save subtitles", "保存字幕"),
    "--write-auto-subs": ("Auto-generated subtitles", "自动生成的字幕"),
    "--sub-format": ("Subtitle format", "字幕格式"),
    "--sub-langs": ("Languages", "字幕语言"),
    "--embed-subs": ("Embed subtitles", "嵌入字幕"),
    "--embed-thumbnail": ("Embed thumbnail", "嵌入封面"),
    "--embed-metadata": ("Embed metadata", "嵌入元数据"),
    "--list-formats": ("List available formats", "列出可用的视频格式"),
    "--list-subs": ("List available subtitles", "列出可用字幕"),
    "--write-thumbnail": ("Save thumbnail", "另存封面"),
    "--no-playlist": ("Single video", "仅下载单个视频"),
    "--yes-playlist": ("Include playlist", "下载播放列表"),
    "--limit-rate": ("Bandwidth limit", "限速"),
    "--concurrent-fragments": ("Parallel fragments", "并发分片"),
    "--retries": ("Retries", "重试次数"),
    "--output": ("Filename template", "文件名模板"),
    "--paths": ("Paths", "输出目录"),
    "--cookies-from-browser": ("Browser cookies", "浏览器 Cookie"),
    "--exec": ("Run a command", "执行命令"),
    "--replace-in-metadata": ("Replace metadata", "替换元数据"),
    "--print-to-file": ("Print to file", "输出到文件"),
}

# Only one locally validated value or no value. Nothing here accepts a program,
# filename, script, host, authentication material or arbitrary network option.
NATIVE_RULES = {
    **dict.fromkeys(
        "--no-playlist --list-formats --list-subs --extract-audio --write-subs "
        "--write-auto-subs --skip-download --write-thumbnail --embed-thumbnail "
        "--embed-metadata --embed-subs --embed-chapters --prefer-free-formats "
        "--restrict-filenames --no-part --keep-video --no-keep-video "
        "--no-embed-thumbnail --no-embed-metadata --no-embed-subs --no-embed-chapters".split()
    ),
    "--format": ("bv*+ba/b", *(capped(h) for h in (2160, 1440, 1080, 720, 480, 360)), "best"),
    "--merge-output-format": ("mp4", "mkv", "webm", "mov"),
    "--audio-format": ("best", "mp3", "m4a", "flac", "opus", "wav", "aac", "vorbis"),
    "--audio-quality": re.compile(r"(?:[0-9]|10|[1-9][0-9]{1,2}[Kk])"),
    "--sub-langs": re.compile(
        r"[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{1,8}){0,2}(?:,[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{1,8}){0,2}){0,5}"
    ),
    "--sub-format": ("vtt", "srt", "ass", "best", "srt/vtt/best"),
    "--convert-subs": ("vtt", "srt", "ass", "lrc"),
    "--remux-video": ("mp4", "mkv", "webm", "mov"),
    "--concurrent-fragments": re.compile(r"(?:[1-9]|1[0-6])"),
    "--limit-rate": re.compile(r"[1-9][0-9]{0,5}[KMkm]?"),
    "--retries": re.compile(r"(?:[0-9]|10)"),
    "--fragment-retries": re.compile(r"(?:[0-9]|10)"),
    "--socket-timeout": re.compile(r"(?:[1-9]|[1-9][0-9]|1[01][0-9]|120)"),
}
SUBS = ["--write-subs", "--write-auto-subs", "--embed-subs"]
DEPENDENCIES = {
    "--audio-format": ["--extract-audio"],
    "--audio-quality": ["--extract-audio"],
    "--sub-langs": SUBS,
    "--sub-format": SUBS,
    "--convert-subs": SUBS,
}
FFMPEG = {
    "--extract-audio",
    "--convert-subs",
    "--embed-subs",
    "--embed-thumbnail",
    "--embed-metadata",
    "--embed-chapters",
    "--remux-video",
}


def decorate(option, zh):
    flag = option["flag"]
    group = option["group"]
    if flag in LABELS:
        option["label"] = LABELS[flag][int(zh)]
    if zh:
        option["group"] = GROUPS.get(group, group)
    option["rank"] = list(GROUPS).index(group) if group in GROUPS else 99
    if flag in DEPENDENCIES:
        option["requires"] = DEPENDENCIES[flag]
    if flag in {
        "--help",
        "--version",
        "--list-extractors",
        "--extractor-descriptions",
        "--list-impersonate-targets",
        "--list-js-runtimes",
    }:
        option["standalone"] = True
    if flag == "--update" and not option["help"]:
        option["help"] = "Check for updates"
    if flag not in NATIVE_RULES:
        return
    rule = NATIVE_RULES[flag]
    if option["arity"] != int(rule is not None):
        return
    option["native"] = True
    if isinstance(rule, tuple):
        option["suggestions"] = list(rule)
    if flag == "--format":
        labels = (
            [
                "最佳画质",
                "4K · 2160p",
                "1440p",
                "1080p",
                "720p",
                "480p",
                "360p",
                "单文件 · 最佳画质",
            ]
            if zh
            else [
                "Best available",
                "4K · 2160p",
                "1440p",
                "1080p",
                "720p",
                "480p",
                "360p",
                "Best single file",
            ]
        )
        option["names"] = dict(zip(rule, labels))
    elif flag == "--audio-quality":
        option["suggestions"] = ["320K", "256K", "192K", "128K", "96K", "0"]
    elif flag == "--sub-langs":
        option["suggestions"] = ["en", "zh-Hans", "zh-Hant", "en,zh-Hans", "ja", "es", "fr", "de"]
    elif flag in ("--merge-output-format", "--audio-format", "--sub-format"):
        option["names"] = {x: x.upper() for x in rule}
    if isinstance(rule, re.Pattern):
        option["pattern"] = rule.pattern
    if flag in FFMPEG:
        option["ffmpeg"] = True
