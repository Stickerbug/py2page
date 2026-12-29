"""Select an optional, local, raster-only PDF preview. Never use the browser plug-in."""

import hashlib
from pathlib import Path

import zstandard

from .assets import gzip_asset, notice_assets

ROOT = Path(__file__).parent
VERSION = "6.5.438"
DIGESTS = {
    "pdf.min.mjs": "3a88402882cfa3e7e72c2c9b5149f52f0f88baf1c5b62aa11a41abdbc2072440",
    "pdf.worker.min.mjs": "1e64c8240e54735ec5913b37acd5134747799cb8c6bb3777c70adbc01232d2aa",
}


def wants_pdf(spec):
    """Only consider declared files, not arbitrary strings containing '.pdf'."""
    if spec.get("media") or spec.get("browserApp"):
        return False
    if "pdfPreview" in spec:
        return spec["pdfPreview"]
    if any(lib["name"] == "layout" for lib in spec.get("libraries", ())):
        return True
    for task in spec.get("tasks", [spec]):
        if str(task.get("stdout", "")).lower().endswith(".pdf"):
            return True
        for field in task.get("fields", ()):
            if field["kind"] not in {"file", "output"}:
                continue
            accept = {v.strip().lower() for v in str(field.get("accept", "")).split(",")}
            if accept & {".pdf", "application/pdf"}:
                return True
            if any(
                str(field.get(k, "")).lower().endswith(".pdf") for k in ("value", "path", "sample")
            ):
                return True
    return False


def configure(spec, report, choice):
    if choice is not None:
        if not isinstance(choice, bool):
            raise ValueError("pdf_preview must be true or false")
        if choice and (spec.get("media") or spec.get("browserApp")):
            raise ValueError("PDF previews require a file or text app")
        spec["pdfPreview"] = choice
    if choice is not None or wants_pdf(spec):
        spec["pdfPreview"] = report["pdfPreview"] = wants_pdf(spec)


def asset(name):
    path = ROOT / "vendor" / f"pdfjs-{VERSION}.{name}.zst"
    frame = path.read_bytes()
    if not 0 < zstandard.frame_content_size(frame) <= 2 << 20:
        raise ValueError("Unexpected PDF.js file size")
    raw = zstandard.ZstdDecompressor(max_window_size=2048).decompress(
        frame, max_output_size=2 << 20, allow_extra_data=False
    )
    if hashlib.sha256(raw).hexdigest() != DIGESTS[name]:
        raise ValueError("PDF.js checksum mismatch")
    return gzip_asset(raw)["data"]


def payload():
    notices = notice_assets({"PDF.js " + VERSION: (ROOT / "licenses/pdfjs.txt").read_text("utf8")})
    return dict(
        worker=(ROOT / "web/pdf-worker.js").read_text("utf8"),
        modules=[asset(name) for name in DIGESTS],
        notices=notices,
    )
