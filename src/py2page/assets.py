"""Represent one verified Pyodide distribution in three different delivery modes."""

import base64
import gzip
import hashlib
import io
import tempfile
import zipfile
from functools import lru_cache
from pathlib import Path

import zstandard as zstd

from .packages import CORE, PYODIDE, cache_dir, validate_archive
from .runtimes import DEFAULT

MODES = ("offline", "compact", "lite")
CDN = f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE}/full/"


def encode(data):
    return base64.b64encode(data).decode("ascii")


def gzip_asset(data):
    return {"codec": "gzip", "data": encode(gzip.compress(data, 6, mtime=0))}


def notice_assets(notices):
    """The component dialog expands long licenses on demand using gzip."""
    return {
        key: gzip_asset(value.encode("utf-8"))
        if isinstance(value, str) and len(value) > 4096
        else value
        for key, value in notices.items()
    }


def sample_assets(samples):
    """Keep tiny and already-compressed samples on the synchronous fast path."""
    result = {}
    for name, data in samples.items():
        result[name] = data
        if len(data) >= 8192:
            packed = gzip_asset(base64.b64decode(data, validate=True))
            if len(packed["data"]) * 10 < len(data) * 9:
                result[name] = packed
    return result


def stored_stdlib(data):
    """Keep every entry, but allow the outer compressor to see across module boundaries."""
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(buf, "w") as dst:
        for info in src.infolist():
            dst.writestr(info, src.read(info), compress_type=zipfile.ZIP_STORED)
    return buf.getvalue()


def compressed(data):
    """Reuse slow builds only if the cached bytes decompress to this exact input."""
    folder = cache_dir() / "compact-v1"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / hashlib.sha256(data).hexdigest()
    if path.is_file() and path.stat().st_size <= len(data) + 65536:
        try:
            frame = path.read_bytes()
            if zstd.frame_content_size(frame) == len(data):
                restored = zstd.ZstdDecompressor(max_window_size=32768).decompress(
                    frame, max_output_size=len(data), allow_extra_data=False
                )
                if restored == data:
                    return frame
        except zstd.ZstdError:
            pass
    frame = zstd.ZstdCompressor(level=18).compress(data)
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
        tmp.write(frame)
    tmp_path = Path(tmp.name)
    try:
        tmp_path.replace(path)
    finally:
        tmp_path.unlink(missing_ok=True)
    return frame


def compact_asset(data):
    return compact_frame(compressed(data))


def compact_frame(frame):
    # RFC 1924 Base85, with '<' replaced by '/' for script-safe embedding.
    # Chunk on four-byte boundaries so Python needn't allocate millions of objects at once.
    size = 128 * 1024
    text = b"".join(
        base64.b85encode(frame[i : i + size], pad=True) for i in range(0, len(frame), size)
    )
    return {
        "codec": "zstd",
        "pad": -len(frame) % 4,
        "data": text.replace(b"<", b"/").decode("ascii"),
    }


def wheel_asset(wheel, mode):
    """Cross-file compression in Compact builds, retaining every wheel member.

    Only our plain ZIP installer consumes repacked wheels. Pyodide's package
    loader must receive the original archive corresponding to the lockfile.
    """
    original = gzip_asset(wheel.data)
    if mode != "compact" or wheel.builtin or not 8192 <= len(wheel.data) <= 16 << 20:
        return original
    with wheel.archive() as src:
        validate_archive(src)
        if sum(member.file_size for member in src.infolist()) > 16 << 20:
            return original
    packed = compact_asset(stored_stdlib(wheel.data))
    return packed if len(packed["data"]) + 256 < len(original["data"]) else original


# Hash the original runtime archive and the uncompressed, reproducible cache.
# No code from a script, wheel or cache is executed by the builder.
STDLIB_SHA = "2bd3394a145bfbbe5bbc9d9d6ab9136abbb986c6fef6c142b3a2962227aa5c28"
STARTUP_SHA = "a5c173c50296998740be39cb2c38851bc68634a2358ddc51239349e1decf0af5"


def startup_stdlib(data):
    if hashlib.sha256(data).hexdigest() != STDLIB_SHA:
        raise ValueError("Fast start requires the pinned Python standard library")
    path = Path(__file__).parent / "vendor" / f"startup-{PYODIDE}.zst"
    try:
        frame = path.read_bytes()
        if not 0 < zstd.frame_content_size(frame) <= 8 << 20:
            raise ValueError("Invalid startup cache size")
        cache = zstd.ZstdDecompressor(max_window_size=8192).decompress(
            frame, max_output_size=8 << 20, allow_extra_data=False
        )
    except zstd.ZstdError as exc:
        raise ValueError("Cannot decompress the startup cache") from exc
    if hashlib.sha256(cache).hexdigest() != STARTUP_SHA:
        raise ValueError("Startup cache SHA-256 mismatch")
    buf = io.BytesIO(data)
    with zipfile.ZipFile(io.BytesIO(cache)) as src, zipfile.ZipFile(buf, "a") as dst:
        for item in src.infolist():
            dst.writestr(item, src.read(item))
    return buf.getvalue()


@lru_cache(maxsize=len(CORE))
def runtime_gzip(data):
    """Batch builders can share compressed runtime bytes. No app or sample is cached."""
    return gzip_asset(data)["data"]


def runtime_assets(core, mode, *, fast_start=False, target=DEFAULT):
    if mode not in MODES:
        raise ValueError("Mode must be offline, compact or lite")
    if fast_start:
        if mode == "lite":
            raise ValueError("Fast start requires --offline or --compact")
        core = {**core, "python_stdlib.zip": startup_stdlib(core["python_stdlib.zip"])}
    if mode == "lite":
        # No user-controlled names, hosts, or query strings in the network policy.
        remote = {
            name: {
                "url": target.cdn + name,
                "integrity": "sha256-" + encode(hashlib.sha256(core[name]).digest()),
                "bytes": len(core[name]),
            }
            for name in target.names
        }
        return {}, remote
    if mode == "compact":
        return {
            name: compact_asset(stored_stdlib(data) if name == "python_stdlib.zip" else data)
            for name, data in core.items()
        }, {}
    return {name: {"codec": "gzip", "data": runtime_gzip(data)} for name, data in core.items()}, {}
