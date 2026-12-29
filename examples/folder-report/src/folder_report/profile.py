import csv


def summarize(directory, delimiter):
    for path in sorted(directory.rglob("*")):
        if path.suffix.lower() != ".csv" or not path.is_file():
            continue
        with path.open(encoding="utf-8-sig", newline="") as stream:
            records = csv.reader(stream, delimiter=delimiter, strict=True)
            width = len(next(records, []))
            count = missing = irregular = 0
            for row in records:
                count += 1
                missing += sum(not value.strip() for value in row) + max(width - len(row), 0)
                irregular += len(row) != width
            name = path.relative_to(directory).as_posix()
            if name.startswith(("=", "+", "-", "@", "\t", "\r")):
                name = "'" + name
            yield dict(file=name, rows=count, columns=width, empty=missing, uneven=irregular)
