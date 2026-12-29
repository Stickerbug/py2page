"""Only imported in a Pyodide worker. Use yt-dlp to select media in browser storage."""

import io
import json
import re
import sys

import media_io


def saved_formats(data):
    """Read metadata only. No markup rendering, URLs, secrets or arbitrary field values."""
    text = data.decode("utf-8-sig").lstrip()
    if text.startswith("{"):
        item = json.loads(text)
    else:
        marker = re.search(r"\bytInitialPlayerResponse\s*=\s*(?=\{)", text)
        if not marker:
            raise ValueError("No player metadata")
        item, _ = json.JSONDecoder().raw_decode(text, marker.end())
    if "streamingData" in item:
        streams = item["streamingData"]
        rows = streams.get("formats", []) + streams.get("adaptiveFormats", [])
    else:
        rows = item.get("formats", [])

    def number(value):
        return int(value) if re.fullmatch(r"[0-9]{1,15}", str(value)) else None

    result = []
    for row in rows[:100]:
        if not isinstance(row, dict):
            continue
        code = str(row.get("itag", row.get("format_id", "")))
        if not re.fullmatch(r"[a-zA-Z0-9._-]{1,32}", code):
            continue
        mime = str(row.get("mimeType", "")).partition(";")[0]
        ext = row.get("ext", mime.partition("/")[2])
        if ext == "mp4" and mime.startswith("audio/"):
            ext = "m4a"
        if ext not in ("mp4", "m4a", "webm", "opus", "3gp", "mkv", "mp3", "ogg"):
            continue
        kind = None
        if (
            mime.startswith("audio/")
            or row.get("vcodec") == "none"
            or ext in ("m4a", "opus", "mp3")
        ):
            kind = "audio"
        elif row.get("acodec") == "none" or ("audioQuality" not in row and "itag" in row):
            kind = "video"
        elif row.get("acodec") or row.get("audioQuality"):
            kind = "combined"
        result.append(
            dict(
                format_id=code,
                kind=kind,
                ext=ext,
                width=number(row.get("width")),
                height=number(row.get("height")),
                filesize=number(row.get("contentLength", row.get("filesize"))),
            )
        )
    if not result:
        raise ValueError("No saved formats")
    return result


def invoke(task):
    if task == "grid" and media_io.saved:
        print(json.dumps(saved_formats(media_io.saved.to_bytes()), indent=2))
        return
    # Only web pages and the sample need the full extractor.
    from yt_dlp import YoutubeDL
    from yt_dlp.extractor.generic import GenericIE
    from yt_dlp.extractor.genericembeds import HTML5MediaEmbedIE
    from yt_dlp.networking.common import RequestHandler, Response
    from yt_dlp.networking.exceptions import RequestError

    class BrowserRH(RequestHandler):
        _SUPPORTED_URL_SCHEMES = ("https",)

        def _send(self, request):
            if request.method != "GET" or request.data is not None:
                raise RequestError("This page supports read-only media requests")
            res = media_io.document(request.url)
            data = res.data.to_bytes()
            return Response(
                io.BytesIO(data),
                request.url,
                {"Content-Type": res.type, "Content-Length": str(len(data))},
            )

    class BrowserDL(YoutubeDL):
        def build_request_director(self, handlers, preferences=None):
            return super().build_request_director([BrowserRH])

    options = dict(
        outtmpl={"default": "media.%(ext)s"},
        format=sys.argv[1] if task == "video" else "best",
        quiet=True,
        no_warnings=True,
        noprogress=True,
        cachedir=False,
        retries=0,
        playlistend=1,
        noplaylist=True,
        fixup="never",
        js_runtimes={},
        remote_components=set(),
        writesubtitles=task == "captions",
        skip_download=task == "captions",
        subtitlesformat=sys.argv[2] if task == "captions" and len(sys.argv) > 2 else "vtt/srt",
        ignore_no_formats_error=False,
    )
    if task == "captions" and sys.argv[1] != "first":
        options["subtitleslangs"] = [sys.argv[1]]
    if media_io.youtube:
        # Only inspect the public HTML response. No additional clients, login,
        # scripts, challenges, API posts, or adaptive playback manifests.
        options.update(
            extractor_retries=0,
            extractor_args={
                "youtube": {
                    "player_client": ["web"],
                    "player_skip": ["js", "configs", "initial_data"],
                    "skip": ["dash", "hls", "translated_subs"],
                }
            },
        )
    with BrowserDL(options, auto_init=False) as dl:
        if media_io.youtube:
            from yt_dlp.extractor.youtube import YoutubeIE

            dl.add_info_extractor(YoutubeIE())
        else:
            dl.add_info_extractor(HTML5MediaEmbedIE())
            dl.add_info_extractor(GenericIE())
        item = dl.extract_info(media_io.url, download=False)
        if "entries" in item:
            item = next(iter(item["entries"]), None)
        if not item or item.get("protocol") not in {"https", "http"}:
            raise ValueError("Unsupported media stream")
        if task == "grid":
            formats = [
                {k: f.get(k) for k in ("format_id", "ext", "width", "height", "filesize")}
                for f in item["formats"][:100]
            ]
            print(json.dumps(formats, ensure_ascii=False, indent=2))
            return
        if task in {"video", "audio"}:
            if item.get("has_drm") or item.get("is_live") or item.get("requested_formats"):
                raise ValueError("Unsupported media stream")
            media_io.select(item["url"], "")
            return
        for lang, track in (item.get("requested_subtitles") or {}).items():
            if track.get("ext") in options["subtitlesformat"].split("/") and track.get("url"):
                media_io.select(track["url"], f"media.{lang}.{track['ext']}")
                return
        raise ValueError("No matching subtitles")
