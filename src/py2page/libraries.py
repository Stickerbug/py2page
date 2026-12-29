"""Pinned Emscripten shared objects for packages using the system library ABI.

These are dependencies of the original Python bindings. Never substitute a
different program or accept an arbitrary library name from a guest invocation.
"""

import base64
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import zstandard

from .assets import compact_asset, gzip_asset, notice_assets

ROOT = Path(__file__).parent


@dataclass(frozen=True)
class Library:
    name: str
    version: str
    file: str
    sha256: str
    platform: str
    note: str

    def record(self):
        return dict(name=self.name, version=self.version, file=self.file, sha256=self.sha256)

    def payload(self, mode):
        font = self.file.endswith(".ttf")
        suffix = ".ttf" if font else ".wasm"
        path = ROOT / "vendor" / f"{self.name}-{self.version}{suffix}.zst"
        packed = path.read_bytes()
        if not 0 < zstandard.frame_content_size(packed) <= 8 << 20:
            raise ValueError(f"Invalid shared library size for {self.name}")
        raw = zstandard.ZstdDecompressor(max_window_size=8192).decompress(
            packed, max_output_size=8 << 20, allow_extra_data=False
        )
        if hashlib.sha256(raw).hexdigest() != self.sha256:
            raise ValueError(f"Shared library integrity check failed for {self.name}")
        license_name = "dejavu" if self.name.startswith("DejaVuSans") else self.name
        notice = (ROOT / "licenses" / f"{license_name}.txt").read_text(encoding="utf8")
        return dict(
            asset=(compact_asset if mode == "compact" else gzip_asset)(raw),
            notices=notice_assets({f"{license_name} {self.version}": notice}),
        )


LIBRARIES = {
    "cairocffi": Library(
        "cairo",
        "1.18.6",
        "libcairo.so.2",
        "b8889436e211a448be0fc9e148d056e3f8dfe16978d424777ed67cc7c55714f9",
        "pyemscripten_2026_0_wasm32",
        "Cairo uses its built-in vector font. System fonts, complex text shaping and display servers are unavailable.",
    ),
    "weasyprint": Library(
        "layout",
        "1.56.3",
        "liblayout.so",
        "c9f2c884c055da93754764126e866a93d7fdd47a3ccbdb93f5faac9900b415c8",
        "pyemscripten_2026_0_wasm32",
        "PDF text uses bundled DejaVu Sans regular and bold. Check glyph coverage, fonts and page breaks. See docs/ports.md before redistributing.",
    ),
}

FONTS = tuple(
    Library(name, "2.37", name + ".ttf", digest, LIBRARIES["weasyprint"].platform, "")
    for name, digest in (
        ("DejaVuSans", "57f73e11f51999432bf7ab22ce55b6f945d5eca1bf824404cfa9ec2e3718c84e"),
        ("DejaVuSans-Bold", "a4c5bc453ca281d90ea079e596da7ae0dfeb5777497c29ec254e76d97ff6f890"),
    )
)


EAST_ASIAN = Library(
    "DroidSansFallbackFull",
    "8.1.0r7",
    "DroidSansFallbackFull.ttf",
    "acb6440a713d880a13a21b468ba7cd43f5a2b2934972e51be791c880730777b8",
    LIBRARIES["weasyprint"].platform,
    "",
)


def needs_fallback(samples, language):
    if language == "zh":
        return True
    for value in (samples or {}).values():
        # Scan a bounded UTF-8 prefix. Invalid binary data is not text.
        try:
            prefix = base64.b64decode(value[:65536], validate=True)
            text = prefix.decode("utf8")
        except UnicodeDecodeError as exc:
            if exc.reason != "unexpected end of data":
                continue
            text = prefix[: exc.start].decode("utf8")
        if re.search(r"[\u3000-\u30ff\u3400-\u9fff\uf900-\ufaff]", text):
            return True
    return False


def select(wheels, target, warnings, *, samples=None, language="en", cjk_font=None):
    if cjk_font is not None and (not isinstance(cjk_font, bool) or "weasyprint" not in wheels):
        raise ValueError("Use --cjk-font only for a project with WeasyPrint")
    selected = []
    for package, library in LIBRARIES.items():
        if package not in wheels:
            continue
        if library.platform != target.platform:
            warnings.append(f"Bundled {library.name} requires the {library.platform} ABI.")
            continue
        warnings.append(library.note)
        selected.append(library.record())
        if library.name == "layout":
            selected.extend(font.record() for font in FONTS)
            if cjk_font is True or cjk_font is None and needs_fallback(samples, language):
                selected.append(EAST_ASIAN.record())
    return selected


def pack(items, mode, pool):
    for item in items:
        key = item["sha256"]
        if item["name"] == "onnxruntime-web":
            from . import onnx

            onnx.pack(mode, pool)
            continue
        if key not in pool:
            library = next(
                lib for lib in (*LIBRARIES.values(), *FONTS, EAST_ASIAN) if lib.record() == item
            )
            pool[key] = library.payload(mode)
