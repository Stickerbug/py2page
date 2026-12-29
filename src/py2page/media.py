"""The browser media profile. No native subprocess, plugin, or arbitrary package."""

import re
import shlex
from urllib.parse import urlsplit

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from .build import prepare
from .media_examples import convert_examples
from .video import VERSION

WHEEL_SHA256 = "76b13e5485f34841bf10807be1103bb9d8e0551c0aef9aedbfd0e8eb69d9d974"


def matches(config, links=False):
    pkg = config.get("package")
    if not pkg or config.get("script") or canonicalize_name(Requirement(pkg).name) != "yt-dlp":
        return False
    if links or not ("example" in config or "examples" in config):
        return True
    # Explicit URL examples describe a media task even without a link policy.
    # Leave offline metadata tools on the generic Python path.
    examples = config.get("examples", config.get("example"))
    if isinstance(examples, str):
        examples = [examples]
    return (
        isinstance(examples, list)
        and bool(examples)
        and all(
            isinstance(ex, str) and any(word.startswith("https://") for word in shlex.split(ex))
            for ex in examples
        )
    )


def public_download_url(value):
    """A deliberately small URL subset for embedding in distributable files."""
    error = "Use a shareable HTTPS download URL with a DNS name and plain path only"
    if (
        not isinstance(value, str)
        or len(value) > 4096
        or not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?:/[a-zA-Z0-9./_~-]*)?", value)
    ):
        raise ValueError(error)
    url = urlsplit(value)
    host = url.hostname or ""
    labels = host.split(".")
    if (
        len(host) > 253
        or len(labels) < 2
        or not labels[-1].isalpha()
        or labels[-1] in {"local", "localhost", "internal", "home", "lan"}
        or any(
            not label or len(label) > 63 or label.startswith("-") or label.endswith("-")
            for label in labels
        )
        or any(part in (".", "..") for part in url.path.split("/"))
        or re.search(r"(^|\.)(youtube\.com|youtu\.be|youtube-nocookie\.com)$", host)
        or url.path.lower().endswith((".m3u8", ".mpd"))
    ):
        raise ValueError(error)
    return value


def media_origin(value):
    """Canonicalize one exact site for the CSP, URL checks and optional host grant."""
    site = urlsplit(public_download_url(value))
    if site.path not in ("", "/"):
        raise ValueError("Use one HTTPS origin without a path")
    return f"https://{site.hostname}"


def profile(config, links, *, session=False):
    """Emit ordinary task fields and an isolated source picker for this adapter."""
    config = config.copy()
    download = public_download_url(config.pop("download_url")) if "download_url" in config else None
    origin = None
    if "media_origin" in config:
        if not session:
            raise ValueError("--media-origin requires --media-session")
        origin = media_origin(config.pop("media_origin"))
    # A path can only be applied to the preset site or the session origin.
    # Do not copy arbitrary URLs, redirect parameters or sign-in tokens into an app.
    sign_in = config.pop("sign_in_path", "/")
    if (
        not isinstance(sign_in, str)
        or len(sign_in) > 1024
        or not re.fullmatch(r"/[a-zA-Z0-9./_~-]*", sign_in)
        or "//" in sign_in
        or any(part in (".", "..") for part in sign_in.split("/"))
    ):
        raise ValueError("Use a plain --sign-in-path such as /login without a host or query")
    examples = config.pop("examples", config.pop("example", None))
    if isinstance(examples, str):
        examples = [examples]
    req = Requirement(config["package"])
    if req.url or req.extras or req.marker or not req.specifier.contains(VERSION):
        raise ValueError(f"The browser media profile requires yt-dlp=={VERSION}")
    allowed = {"package", "language", "title", "description", "timeout", "fast_start"}
    if config.keys() - allowed:
        raise ValueError("Use an explicit example for custom fields, files or dependencies")
    zh = config.get("language") == "zh"

    def t(en, cn):
        return cn if zh else en

    app = prepare(
        dict(
            config,
            package=f"yt-dlp=={VERSION}",
            example="yt-dlp --format best",
            timeout=config.get("timeout", 600),
        )
    )
    if set(app.wheels) != {"yt-dlp"} or app.wheels["yt-dlp"].sha256 != WHEEL_SHA256:
        raise ValueError("Unexpected yt-dlp wheel for the browser media adapter")

    def menu(key, label, items, share):
        return dict(
            key=key,
            label=label,
            kind="select",
            choices=list(items),
            value=next(iter(items)),
            optionLabels=items,
            share=share,
            required=True,
        )

    quality = menu(
        "--format",
        t("Quality", "视频画质"),
        {
            "best": t("Best available", "可用的最高画质"),
            **{
                f"best[height<={h}]": t(f"Up to {h}p", f"最高 {h}p")
                for h in (2160, 1080, 720, 480, 360)
            },
        },
        "quality",
    )
    language = menu(
        "--sub-langs",
        t("Language", "字幕语言"),
        {
            "first": t("Default track", "默认语言"),
            "zh-Hans": t("Simplified Chinese", "简体中文"),
            "zh-Hant": t("Traditional Chinese", "繁体中文"),
            "zh": t("Chinese", "中文"),
            "en": t("English", "英语"),
            "ja": t("Japanese", "日语"),
            "fr": t("French", "法语"),
            "es": t("Spanish", "西班牙语"),
        },
        "language",
    )

    def task(key, label, action, fields, filename="media.txt"):
        return dict(
            id="task-" + key,
            icon=key,
            title=label,
            action=action,
            description="",
            fields=fields,
            stdout=filename,
            entry=dict(kind="media", command="yt-dlp", target=key),
        )

    sound = menu(
        "sound",
        t("Audio track", "音轨"),
        {
            "original": t("Keep original", "保留原声"),
            "silent": t("Remove audio", "移除音轨"),
            "replace": t("Use another track", "合并其他音轨"),
        },
        "sound",
    )
    extra = dict(
        kind="file",
        key="soundFile",
        customLabel=True,
        label=t("Audio file", "音频文件"),
        accept=".m4a,.mp4,.weba,.webm",
        required=True,
        when={"sound": "replace"},
        priority=2,
    )
    tasks = [
        task("video", t("Video", "视频"), t("Prepare video", "生成视频"), [quality, sound, extra]),
        task("audio", t("Audio", "音频"), t("Extract audio", "提取音频"), []),
        task("captions", t("Subtitles", "字幕"), t("Save subtitles", "提取字幕"), [language]),
        task("grid", t("Formats", "格式列表"), t("List formats", "查看格式"), [], "formats.json"),
    ]
    if examples is not None:
        tasks, count = convert_examples(
            app.wheels["yt-dlp"], examples, tasks, config.get("language", "en"), t
        )
    app.spec.update(
        schema=2,
        name="yt-dlp",
        media=dict(links=links or session, session=session),
        tasks=tasks,
        fields=tasks[0]["fields"],
        entry=tasks[0]["entry"],
        stdout=tasks[0]["stdout"],
        title=config.get("title") or t("Media tools", "视频工具"),
        description=config.get("description")
        or t(
            "Save a video, extract its audio or inspect the available formats in your browser.",
            "在浏览器中保存视频、提取音轨或查看可用格式。",
        ),
        warnings=(
            [
                t(
                    "Preview needs CORS. Direct site downloads depend on the website. Live YouTube downloads are unverified.",
                    "页内预览需要允许跨域读取。网站下载由来源站点决定，未验证真实 YouTube 下载。",
                )
            ]
            if links
            else []
        ),
    )
    if sign_in != "/":
        app.spec["media"]["signInPath"] = sign_in
    if download:
        first = tasks[0]
        if first["entry"]["target"] != "video" or first["fields"][0]["value"] != "best":
            raise ValueError("--download-url requires an original video task first")
        app.spec["media"]["downloadURL"] = download
        app.spec["warnings"].append(
            t(
                "The download address is visible to everyone who receives the file.",
                "收到文件的每个人都能看到预填的下载地址。",
            )
        )
    if origin:
        app.spec["media"]["origin"] = origin
        app.spec["warnings"] = [
            t(
                f"Host over HTTPS. {origin} must allow the app's origin, credentials and X-Media-Session via CORS. Each run starts anonymous.",
                f"请用 HTTPS 托管网页。{origin} 需通过 CORS 允许网页来源、凭据及 X-Media-Session 请求头。每次默认匿名运行。",
            )
        ]
    elif session:
        app.spec["warnings"] = [
            t(
                "Session links require hosting on the same HTTPS origin as the media. Each run is anonymous unless you opt in.",
                "本站链接仅可在与媒体同源的 HTTPS 网页中使用。每次默认匿名运行。",
            )
        ]
    if examples is not None:
        app.spec["media"]["declaredOptions"] = count
        if not links and not session:
            app.spec["warnings"].append(
                t(
                    "This build uses local files and the sample. Add --media-links for HTTPS inputs.",
                    "此页仅使用本地文件和样片。可用 --media-links 启用 HTTPS 输入。",
                )
            )
        for task in tasks:
            missing = [
                b["spelling"]
                for b in task["bindings"]
                if b["status"] not in ("applied", "overridden", "permission")
            ]
            if any(b["status"] == "permission" for b in task["bindings"]):
                app.spec["warnings"].append(
                    task["title"]
                    + t(
                        " · Folder options require a directory picker and a separate save action.",
                        " · 目录选项需在生成结果后点击保存并授权文件夹。",
                    )
                )
            if missing:
                app.spec["warnings"].append(
                    task["title"]
                    + t(" · Not applied in the browser · ", " · 浏览器未应用 · ")
                    + ", ".join(dict.fromkeys(missing))
                )
    return app
