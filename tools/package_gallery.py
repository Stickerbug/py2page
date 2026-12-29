"""Make a navigable offline ZIP from reviewed gallery outputs and verification records."""

import argparse
import base64
import hashlib
import json
import re
import shlex
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
COLLECTIONS = ("mixed", "text-tools", "web-tools", "toolbox")


def read(folder, name):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.(?:html|json)", name):
        raise ValueError(f"Unexpected gallery filename: {name}")
    path = folder / name
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Expected a regular file: {path}")
    return path.read_bytes()


def app(folder, record, collection=""):
    name = record["file"]
    body = read(folder, name)
    if (
        not name.endswith(".html")
        or len(body) != record["bytes"]
        or hashlib.sha256(body).hexdigest() != record["sha256"]
    ):
        raise ValueError(f"Page differs from its tested build: {name}")
    # Read declarative metadata only. Do not evaluate page scripts or embed user data.
    data = json.loads(body.split(b'id="bundle">', 1)[1].split(b"</script>", 1)[0])
    result = record["verification"]
    groups = result["tools"] if collection else [result]
    tasks = [task for group in groups for task in group["tasks"]]
    if not tasks or any(
        not item["offline"] or item["requests"] or item["status"] not in ("verified", "executed")
        for item in [result, *groups, *tasks]
    ):
        raise ValueError(f"Incomplete offline checks for {name}")
    if not all(t["files"] and all(f["sha256"] for f in t["files"]) for t in tasks):
        raise ValueError(f"Missing download evidence for {name}")
    command = record["command"]
    info = dict(
        file=name,
        size=len(body),
        tasks=len(tasks),
        command=shlex.join(command) if isinstance(command, list) else command,
    )
    if collection:
        return dict(**info, group=collection, tools=[t["spec"]["title"] for t in data["catalog"]])
    spec = data["spec"]
    engine = spec.get("engine", {})
    aliases = [spec["name"], *engine.get("commands", []), *spec.get("samples", [])]
    return dict(
        **info,
        title=spec["title"],
        program=engine.get("package") or spec["name"],
        aliases=aliases,
        language=spec["language"],
        description=spec.get("description", ""),
    )


def generate(folder, *, report=False):
    files = ["gallery.json"]
    records = json.loads(read(folder, files[0]))
    apps = [app(folder, row) for row in records]
    collections, previews = [], {}
    for group in COLLECTIONS:
        for lang in ("en", "zh"):
            key = f"{group}-{lang}"
            if not (folder / (key + ".json")).exists():
                continue
            files.append(key + ".json")
            entry = app(folder, json.loads(read(folder, files[-1])), group)
            if entry["file"] != key + ".html":
                raise ValueError(f"Incorrect metadata for {key}")
            collections.append(dict(**entry, language=lang))
            demo = ("convert" if lang == "en" else "convert-zh") if group == "text-tools" else key
            raw = (ROOT / "docs" / "cli" / (demo + ".png")).read_bytes()
            previews[key] = "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
    files.extend(item["file"] for item in apps + collections)
    if report:
        read(folder, "compatibility.html")
        files.append("compatibility.html")
    if len(files) != len(set(files)) or "index.html" in files or not apps:
        raise ValueError("Expected a nonempty gallery with unique page names")
    content = dict(apps=apps, sets=collections, previews=previews, report=report)
    template = Path(__file__).with_name("gallery.tpl").read_text("utf8")
    font = (ROOT / "src/py2page/web/inter.woff2").read_bytes()
    page = template.replace("__FONT__", base64.b64encode(font).decode("ascii")).replace(
        "__DATA__",
        json.dumps(content, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c"),
    )
    target = folder / "index.html"
    if target.is_symlink() or (
        target.exists()
        and not target.read_bytes().startswith(b"<!doctype html>\n<!-- py2page gallery -->")
    ):
        raise ValueError("Refusing to overwrite an unrelated index.html")
    target.write_text(page, "utf8")
    return ["index.html", *files]


def package(folder, files, target):
    if target.suffix != ".zip" or target.is_symlink() or target.exists():
        raise ValueError("Choose a new .zip path")
    with ZipFile(target, "x", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for name in files:
            archive.writestr(name, read(folder, name))
        archive.write(ROOT / "LICENSE", "LICENSE")
        archive.write(ROOT / "src/py2page/licenses/inter.txt", "INTER-LICENSE.txt")
    with ZipFile(target) as archive:
        if archive.testzip() or any(archive.read(n) != read(folder, n) for n in files):
            raise ValueError("Gallery verification failed")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, help="Output of build_gallery.py")
    cli.add_argument("--include-report", action="store_true", help="Include compatibility.html")
    cli.add_argument("--zip", type=Path, help="Write a new archive with just the verified files")
    args = cli.parse_args()
    files = generate(args.folder, report=args.include_report)
    print(args.folder / "index.html")
    if args.zip:
        package(args.folder, files, args.zip)
        print(f"Verified {args.zip} ({args.zip.stat().st_size:,} bytes)")
