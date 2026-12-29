"""Build the optional one-file native launcher on the target operating system."""

import os
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path

root = Path(__file__).resolve().parents[1]
src = root / "src" / "py2page"


def main():
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--noconfirm",
        "--name",
        "py2page-video",
        "--specpath",
        "build/frozen",
        "--workpath",
        f"build/frozen/{sys.implementation.cache_tag}",
        "--distpath",
        "dist",
        "--copy-metadata",
        "yt-dlp",
        "--copy-metadata",
        "yt-dlp-ejs",
        "--paths",
        str(src.parent),
    ]
    for path, dest in (
        (src / "web", "py2page/web"),
        (src / "licenses", "py2page/licenses"),
        (distribution("yt-dlp").locate_file("yt_dlp/options.py"), "yt_dlp"),
    ):
        args.extend(["--add-data", f"{path}{os.pathsep}{dest}"])
    subprocess.run([*args, str(root / "tools/native_app.py")], cwd=root, check=True)


if __name__ == "__main__":
    main()
