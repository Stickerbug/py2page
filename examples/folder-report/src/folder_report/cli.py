import argparse
import csv
import json
import sys
from importlib.resources import files
from pathlib import Path

from .profile import summarize


def main():
    parser = argparse.ArgumentParser(
        description="Check rows, columns and empty cells across CSV files."
    )
    parser.add_argument("directory", type=Path)
    parser.add_argument("--format", choices=["csv", "json"], default="csv")
    parser.add_argument("--delimiter", choices=["comma", "semicolon", "tab"], default="comma")
    args = parser.parse_args()
    delimiter = {"comma": ",", "semicolon": ";", "tab": "\t"}[args.delimiter]
    rows = list(summarize(args.directory, delimiter))
    if not rows:
        parser.error("No .csv files found in this folder.")
    if args.format == "json":
        json.dump(rows, sys.stdout, indent=2, ensure_ascii=False)
    else:
        columns = json.loads(files("folder_report").joinpath("columns.json").read_text())
        writer = csv.DictWriter(sys.stdout, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
