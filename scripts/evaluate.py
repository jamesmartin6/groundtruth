"""Damage clean data in known ways, run the engine, and count what it gets wrong.

The seed file has no answer key, so this makes one. The number that matters most is
"wrong and not flagged": a bad value that reaches the export with nobody warned.
Run: python -m scripts.evaluate
"""

import csv
import random
from collections import Counter
from datetime import date
from pathlib import Path

from engine import clean, merge, rules

DATA = Path(__file__).parent.parent / "data" / "properties.csv"
SOURCES = ["county_records", "Partner Feed", "agent spreadsheet", "manual entry", "LEGACY"]
CHECKED = ["zip", "beds", "baths", "sqft", "list_price"]


def damage(row, rng, subtle):
    """Obvious damage is visible in the row itself. Subtle damage looks like a real value."""
    row = dict(row)
    if subtle and rng.random() < 0.1:
        field = rng.choice(["beds", "sqft", "list_price"])
        change = {"beds": lambda v: v + 1, "sqft": lambda v: v + 90, "list_price": lambda v: round(v * 1.06, -3)}[field]
        row[field] = str(int(change(float(row[field]))))
    if rng.random() < 0.4:
        row["city"] = rng.choice([row["city"].upper(), f" {row['city'].lower()} ", row["city"].replace("City", "Cty")])
    if rng.random() < 0.4:
        row["address"] = rng.choice([row["address"].upper(), row["address"].replace(" St", " Street").replace(" Ave", " Avenue")])
    if rng.random() < 0.2:
        row["zip"] = rng.choice(["", row["zip"][:4], row["zip"] + "-1234"])
    if rng.random() < 0.2:
        row["list_price"] = rng.choice(["12", "9999999", f"${float(row['list_price']):,.2f}", str(float(row["list_price"]) / 10)])
    if rng.random() < 0.2:
        row["sqft"] = rng.choice(["", "120", "45000", f"{int(row['sqft']):,} sq ft"])
    if rng.random() < 0.15:
        row[rng.choice(["beds", "baths"])] = ""
    return row


def run(seed, subtle):
    rng = random.Random(seed)
    truth, rows, owners = {}, [], []
    for house in csv.DictReader(DATA.open()):
        base, _ = clean.clean_row({**house, "listed_date": "2026-06-20"}, {}, date(2026, 12, 22))
        key = merge.property_key(base)
        truth[key] = base
        for source in rng.sample(SOURCES, rng.randint(1, 5)):
            rows.append(damage({**house, "source": source, "listed_date": "2026-06-20"}, rng, subtle))
            owners.append(key)

    cleaned, _ = clean.clean_rows(rows, date(2026, 12, 22))
    records = [
        {"id": n, "import_id": 1, "row_no": n, "clean": values, "issues": issues, "key": merge.property_key(values)}
        for n, (values, issues) in enumerate(cleaned)
    ]
    properties, reviews = merge.build(records, [])
    asked = {(r["property_key"], r["field"]) for r in reviews.values()}

    score = Counter(rows=len(rows))
    score["rows on the wrong house"] = sum(r["key"] != owner for r, owner in zip(records, owners))
    for key, item in properties.items():
        for field in CHECKED:
            if key not in truth:
                continue
            value = item["values"][field]
            if value == truth[key][field]:
                score["correct"] += 1
            elif (key, field) in asked:
                score["sent to a person"] += 1
            else:
                score["wrong and not flagged"] += 1
                sources = {r["clean"]["source"] for r in records if r["key"] == key and r["clean"][field] is not None}
                score["  of those, only one source had a value" if len(sources) == 1 else "  of those, sources disagreed"] += 1
    return score


def main():
    for name, subtle in [("Obvious damage only", False), ("With believable errors too", True)]:
        total = sum((run(seed, subtle) for seed in range(200)), Counter())
        values = total["correct"] + total["sent to a person"] + total["wrong and not flagged"]
        print(f"{name}: 200 files, {total['rows']:,} rows, {values:,} checked values")
        for label in ["correct", "sent to a person", "wrong and not flagged",
                      "  of those, only one source had a value", "  of those, sources disagreed"]:
            print(f"  {label}: {total[label]:,} ({total[label] / values:.2%})")
        print(f"  rows on the wrong house: {total['rows on the wrong house']}")


if __name__ == "__main__":
    main()
