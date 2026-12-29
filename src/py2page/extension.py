"""An optional Manifest V3 package for one fixed public-media site."""

import json
from importlib.metadata import version

from . import BRAND
from .build import ROOT, WEB, content_policy, embed_data, page_parts
from .media import WHEEL_SHA256, media_origin


def package_extension(app, site):
    """Share the pinned media app's controls, without granting arbitrary Python site access."""
    origin = media_origin(site)
    if (
        app.spec.get("media") != {"links": False, "session": False}
        or set(app.wheels) != {"yt-dlp"}
        or app.wheels["yt-dlp"].sha256 != WHEEL_SHA256
        or app.sources
    ):
        raise ValueError("Extensions require the unmodified offline media profile")
    manifest = {
        "manifest_version": 3,
        "name": f"{BRAND} · " + ("视频工具" if app.spec["language"] == "zh" else "Media tools"),
        "version": version("py2page"),
        "description": "Process local files and public media from one optional HTTPS site.",
        "icons": {"128": "icon.png"},
        "action": {"default_title": app.spec["title"][:64], "default_icon": "icon.png"},
        "background": {"service_worker": "launch.js"},
        "optional_host_permissions": [origin + "/*"],
        "content_security_policy": {"extension_pages": content_policy(origin, extension=True)},
    }
    media = dict(links=True, origin=origin, extension=True, session=False)
    local = app._replace(spec=dict(app.spec, media=media))
    template, ui, data = page_parts([local], app.spec["mode"])
    template = template.replace("__PROGRAM__", '<script src="app.js"></script>')

    # Keep all JavaScript in static package files. The JSON only carries data,
    # including the WASM image, Python package and licenses.
    files = {
        "manifest.json": json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        "icon.png": (WEB / "extension.png").read_bytes(),
        "launch.js": (WEB / "extension-launch.js").read_bytes(),
        "app.js": ui,
        "worker.js": data.pop("worker"),
        "mediabunny.mjs": (ROOT / "vendor" / "mediabunny-1.66.8.js").read_bytes(),
    }
    for name in ("pyodide.mjs", "pyodide.asm.mjs"):
        files[name] = app.core[name]
        del data["assets"][name]
    files["index.html"] = embed_data(template, data)
    return files
