"""A conventional argparse script. Run it with Python or package the same commands."""

import argparse
import csv
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="Sort, filter and summarize a CSV file.")
    parser.add_argument("file", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    commands = parser.add_subparsers(required=True, dest="task")
    sort = commands.add_parser("sort", help="Order rows by a number or text column.")
    sort.add_argument("--column", required=True)
    sort.add_argument("--order", choices=["ascending", "descending"], default="ascending")
    select = commands.add_parser("filter", help="Keep rows that match a value, ignoring case.")
    select.add_argument("--column", required=True)
    select.add_argument("--equals", required=True)
    totals = commands.add_parser("summary", help="Add up a numeric column for each group.")
    totals.add_argument("--group-by", required=True)
    totals.add_argument("--column", required=True)

    args = parser.parse_args()
    with args.file.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        names = reader.fieldnames or []
        if not names or len(names) != len(set(names)) or "" in names:
            parser.error("Use a header with unique, non-empty column names.")
        for key in (args.column, getattr(args, "group_by", args.column)):
            if key not in names:
                parser.error(f"No column named {key!r}. Choose one of {', '.join(names)}.")
        rows = list(reader)
        if any(None in row or None in row.values() for row in rows):
            parser.error("Check for missing or extra cells in your CSV.")

    column = args.column
    if args.task == "sort":
        reverse = args.order == "descending"
        try:
            rows = sorted(rows, key=lambda r: Decimal(r[column]), reverse=reverse)
        except InvalidOperation:
            rows.sort(key=lambda r: r[column].casefold(), reverse=reverse)
    elif args.task == "filter":
        rows = [r for r in rows if r[column].casefold() == args.equals.casefold()]
    else:
        sums = defaultdict(Decimal)
        try:
            for row in rows:
                sums[row[args.group_by]] += Decimal(row[column])
        except InvalidOperation:
            parser.error(f"Choose a numeric column to add up. Check {column!r}.")
        names = [args.group_by, "Total " + column]
        rows = [dict(zip(names, pair)) for pair in sorted(sums.items())]

    with args.output.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=names)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
