"""Write generated pages and optional distribution archives without replacing other files."""

import tempfile
import zipfile
from contextlib import ExitStack, contextmanager
from pathlib import Path

from . import STAMP

MARKER = STAMP.encode("ascii")


def check_target(path, protected):
    if path.is_symlink() or path.resolve() in protected:
        raise ValueError(f"Unsafe output path: {path}")
    if not path.exists():
        return
    if path.is_file():
        if path.suffix.lower() == ".html":
            with path.open("rb") as existing:
                if MARKER in existing.read(256):
                    return
        elif zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as archive:
                if archive.comment == MARKER:
                    return
    raise ValueError(f"Refusing to overwrite {path}. Use -o to choose another path.")


@contextmanager
def staged(path):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        scratch = Path(tmp.name)
    try:
        yield scratch
        scratch.replace(path)
    finally:
        scratch.unlink(missing_ok=True)


def write_page(path, page, samples, *, with_zip=False, extension=None):
    if path.suffix.lower() != ".html":
        raise ValueError("Choose a regular .html output path")
    archive = path.with_suffix(".zip")
    protected = {p.resolve() for p in samples}
    check_target(path, protected)
    if with_zip:
        check_target(archive, protected)

    supplement = path.with_name(path.stem + "-extension.zip")
    if extension:
        check_target(supplement, protected)

    path.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        tmp = stack.enter_context(staged(path))
        tmp.write_bytes(page.encode("utf8"))
        if with_zip:
            target = stack.enter_context(staged(archive))
            with zipfile.ZipFile(target, "w") as z:
                z.comment = MARKER
                z.writestr(zipfile.ZipInfo(path.name), tmp.read_bytes(), zipfile.ZIP_DEFLATED)
        if extension:
            target = stack.enter_context(staged(supplement))
            with zipfile.ZipFile(target, "w") as z:
                z.comment = MARKER
                for name, body in sorted(extension.items()):
                    z.writestr(zipfile.ZipInfo(name), body, zipfile.ZIP_DEFLATED)
    result = {"output": str(path), "bytes": path.stat().st_size}
    if extension:
        result["extension"] = {"archive": str(supplement), "bytes": supplement.stat().st_size}
    if with_zip:
        result.update(archive=str(archive), archive_bytes=archive.stat().st_size)
    return result
