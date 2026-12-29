"""Entry point for the optional platform-specific executable."""

import multiprocessing
import os
import sys


def main():
    multiprocessing.freeze_support()
    # Launch system browsers and media tools with the original library paths.
    if getattr(sys, "frozen", False):
        if "LD_LIBRARY_PATH_ORIG" in os.environ:
            os.environ["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH_ORIG"]
        else:
            os.environ.pop("LD_LIBRARY_PATH", None)
    if sys.argv[1:2] == ["--worker"]:
        import yt_dlp

        return yt_dlp.main(sys.argv[2:])
    from py2page.cli import main as cli

    language = [] if "--language" in sys.argv else ["--language", "zh"]
    return cli(["native", "yt-dlp", *language, *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(main())
