"""Filter a small inventory without editing its YAML source."""

import argparse
import csv
from pathlib import Path

import yaml

parser = argparse.ArgumentParser(description="List products with fewer units than your threshold.")
parser.add_argument("inventory", type=Path)
parser.add_argument(
    "--threshold", type=int, default=12, help="Show products below this stock level"
)
args = parser.parse_args()
items = yaml.safe_load(args.inventory.read_text(encoding="utf8"))["products"]
with open("restock.csv", "w", newline="", encoding="utf8") as stream:
    writer = csv.writer(stream)
    writer.writerow(["Product", "Category", "In stock", "To order"])
    for item in sorted(items, key=lambda row: row["stock"]):
        if item["stock"] < args.threshold:
            writer.writerow(
                [item["name"], item["category"], item["stock"], args.threshold - item["stock"]]
            )
