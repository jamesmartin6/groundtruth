"""Build the two extra demo files from the seed data. Run: python -m scripts.make_samples

week-2.csv       the following week: some prices moved, legacy got better, partner got worse
broken-feed.csv  a feed whose columns slipped, to show that a bad file is held
"""

import csv
import random
from pathlib import Path

DATA = Path(__file__).parent.parent / "data"


def main():
    rng = random.Random(2)
    clean = list(csv.DictReader((DATA / "properties.csv").open()))
    columns = list(csv.DictReader((DATA / "messy-properties.csv").open()).fieldnames)

    week_2 = []
    for number, house in enumerate(clean, start=1):
        for source in rng.sample(["Partner Feed", "LEGACY", "county_records"], 2):
            row = {**house, "record_id": f"W{len(week_2) + 1:04}", "source": source, "listed_date": "2026-12-14"}
            if number % 6 == 0:
                row["list_price"] = round(float(house["list_price"]) * 0.92, -3)
            if source == "Partner Feed" and rng.random() < 0.6:
                row[rng.choice(["beds", "zip", "sqft"])] = ""
            week_2.append(row)
    write("week-2.csv", columns, week_2)

    broken = []
    for house in clean:
        row = {**house, "record_id": "", "source": "Partner Feed", "listed_date": "2026-12-20"}
        row["address"], row["city"], row["list_price"] = house["city"], house["zip"], house["address"]
        broken.append(row)
    write("broken-feed.csv", columns, broken)


def write(name, columns, rows):
    with (DATA / name).open("w", newline="") as file:
        writer = csv.DictWriter(file, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
