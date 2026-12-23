"""Clean one row at a time. No database, no other rows, no guessing.

Each problem becomes an issue with one of three outcomes:
  fixed    - the meaning was clear, only the format was wrong
  flagged  - the value was missing or not believable, so it was removed
  rejected - the row cannot be tied to a house, so it is kept out
"""

import csv
import io
import re
from collections import Counter
from datetime import date
from difflib import SequenceMatcher

from engine import rules

PROBLEM_LABELS = {
    "format": "Inconsistent format or spelling",
    "missing": "Missing value",
    "implausible": "Impossible or suspicious number",
    "unreadable": "Unreadable value",
    "bad_zip": "Incomplete or wrong ZIP",
    "ambiguous_date": "Ambiguous date",
    "future_date": "Date in the future",
    "no_address": "No usable address",
}


class BadFile(ValueError):
    """The file as a whole cannot be read. The message is shown to the user."""


def issue(field, code, action, before, after, reason):
    return {"field": field, "code": code, "action": action,
            "before": before, "after": after, "reason": reason}


# Reading the file

def read_csv(content):
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252", errors="replace")
    if "\x00" in text:
        raise BadFile("This is not a CSV file. Export it as CSV and try again.")
    try:
        lines = list(csv.reader(io.StringIO(text)))
    except csv.Error as error:
        raise BadFile(f"The CSV could not be read: {error}") from error
    lines = [line for line in lines if any(cell.strip() for cell in line)]
    if len(lines) < 2:
        raise BadFile("The file has no data rows.")
    if len(lines) - 1 > rules.MAX_ROWS:
        raise BadFile(f"The file has more than {rules.MAX_ROWS:,} rows. Split it and import the parts.")

    headers = [canonical_header(cell) for cell in lines[0]]
    missing = [name for name in rules.REQUIRED_COLUMNS if name not in headers]
    if missing:
        raise BadFile("Missing required columns: " + ", ".join(missing) + ". Nothing was imported.")
    repeated = [name for name, count in Counter(headers).items() if name and count > 1]
    if repeated:
        raise BadFile("These columns appear twice: " + ", ".join(repeated) + ". Nothing was imported.")

    rows = []
    for line in lines[1:]:
        padded = line + [""] * (len(headers) - len(line))
        rows.append(dict(zip(headers, padded)))
    return rows


def canonical_header(text):
    name = re.sub(r"[^a-z0-9]+", "_", text.strip().lower()).strip("_")
    return rules.HEADER_ALIASES.get(name, name)


# Dates

def infer_date_order(rows):
    """Learn from the file whether 03-04-2026 is 3 April or March 4.

    A date like 27-05-2026 can only be day first. If every provable date with the
    same separator agrees, the ambiguous ones follow. If the evidence conflicts,
    or there is none, the answer for that separator is None.
    """
    evidence = {"-": Counter(), "/": Counter()}
    for row in rows:
        match = re.fullmatch(r"(\d{1,2})([-/])(\d{1,2})\2\d{4}", (row.get("listed_date") or "").strip())
        if not match:
            continue
        first, separator, second = int(match[1]), match[2], int(match[3])
        if first > 12 >= second:
            evidence[separator]["day"] += 1
        elif second > 12 >= first:
            evidence[separator]["month"] += 1
    return {sep: next(iter(seen)) if len(seen) == 1 else None for sep, seen in evidence.items()}


def parse_date(text, date_order):
    """Return (date or None, problem code or None)."""
    match = re.fullmatch(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", text)
    if match:
        year, month, day = (int(part) for part in match.groups())
        return make_date(year, month, day)
    match = re.fullmatch(r"(\d{1,2})([-/])(\d{1,2})\2(\d{4})", text)
    if not match:
        return None, "unreadable"
    first, second, year = int(match[1]), int(match[3]), int(match[4])
    if first == second or second > 12:
        return make_date(year, first, second)
    if first > 12:
        return make_date(year, second, first)
    order = date_order.get(match[2])
    if order is None:
        return None, "ambiguous_date"
    return make_date(year, second, first) if order == "day" else make_date(year, first, second)


def make_date(year, month, day):
    try:
        return date(year, month, day), None
    except ValueError:
        return None, "unreadable"


# Text

def clean_address(text):
    """Return a standard address, or None if there is no house number and street."""
    text = re.sub(r"[.,]", " ", text)
    text = re.sub(r"\b(?:apartment|apt|unit|suite|ste)\b\s*#?\s*|#\s*", " Unit ", text, flags=re.I)
    words = text.split()
    unit = []
    if "Unit" in words:
        split = words.index("Unit")
        words, unit = words[:split], ["Unit", *[word.upper() for word in words[split + 1:]]]
    if len(words) < 2 or not re.fullmatch(r"\d+[A-Za-z]?", words[0]) or not re.search(r"[A-Za-z]", words[1]):
        return None

    street = [word.capitalize() if not word[0].isdigit() else word.lower() for word in words[1:]]
    last = street[-1].lower()
    if len(street) > 1 and last in rules.STREET_SUFFIXES:
        street[-1] = rules.STREET_SUFFIXES[last]
    if len(street) > 2 and street[0].lower() in {**rules.DIRECTIONS, **{v.lower(): v for v in rules.DIRECTIONS.values()}}:
        street[0] = rules.DIRECTIONS.get(street[0].lower(), street[0].upper())
    return " ".join([words[0].upper(), *street, *unit])


def clean_city(text, state):
    name = " ".join(text.replace(".", " ").split()).lower()
    name = re.sub(r"^ft\b", "fort", name)
    name = re.sub(r"^st\b", "saint", name)
    known = rules.CITIES.get(state, [])
    scored = [(SequenceMatcher(None, name, city.lower()).ratio(), city) for city in known]
    if scored and max(scored)[0] >= rules.CITY_SIMILARITY:
        return max(scored)[1]
    return name.title()


def clean_state(text):
    text = " ".join(text.replace(".", "").split())
    if text.upper() in rules.STATE_NAMES.values():
        return text.upper()
    return rules.STATE_NAMES.get(text.lower())


def clean_zip(text, state):
    """Return (zip or None, reason if it could not be used)."""
    text = re.sub(r"\.0$", "", text)
    match = re.fullmatch(r"(\d{5})(?:-?\d{4})?", text)
    if match:
        if zip_fits_state(match[1], state):
            return match[1], None
        return None, f"{match[1]} is not a {state} ZIP"
    if re.fullmatch(r"\d{4}", text):
        # Spreadsheets drop leading zeros, but only some states have them.
        padded = "0" + text
        if state in rules.ZIP_PREFIXES and zip_fits_state(padded, state):
            return padded, None
        return None, f"{text} has only 4 digits"
    return None, f"{text} is not a ZIP"


def zip_fits_state(code, state):
    ranges = rules.ZIP_PREFIXES.get(state)
    return ranges is None or any(low <= int(code[:3]) <= high for low, high in ranges)


def parse_number(text):
    match = re.fullmatch(r"(-?)\$?\s*(-?[\d,]*\.?\d+)\s*(k?)\s*(?:sq\.?\s*ft\.?|sqft|sf)?", text.strip(), re.I)
    if not match:
        return None
    value = float(match[2].replace(",", ""))
    if match[1]:
        value = -value
    if match[3]:
        value *= 1000
    return int(value) if value.is_integer() else value


def clean_source(text):
    name = " ".join(re.sub(r"[_-]+", " ", text).split())
    return rules.SOURCES.get(name.lower(), name.title()) or "Unknown Source"


# One row

def clean_row(raw, date_order, today):
    """Return (clean values, issues). Rejected rows have an issue with action 'rejected'."""
    text = {name: (raw.get(name) or "").strip() for name in [*rules.FIELDS, "source"]}
    clean, issues = dict.fromkeys(rules.FIELDS), []

    def keep(field, value):
        clean[field] = value
        before = raw.get(field) or ""
        if before != str(value) and parse_plain(before) != value:
            issues.append(issue(field, "format", "fixed", before, value, "Same value, standard format"))

    def flag(field, code, reason):
        issues.append(issue(field, code, "flagged", raw.get(field) or "", None, reason))

    clean["source"] = clean_source(text["source"])

    state = clean_state(text["state"])
    address = clean_address(text["address"])
    if not address:
        issues.append(issue("address", "no_address", "rejected", text["address"], None, "No house number and street"))
    if not text["city"] or not state:
        issues.append(issue("city", "no_address", "rejected", f"{text['city']} {text['state']}".strip(), None,
                            "City or state is missing or not recognised"))
    if any(item["action"] == "rejected" for item in issues):
        return clean, issues
    keep("address", address)
    keep("state", state)
    keep("city", clean_city(text["city"], state))

    if not text["zip"]:
        flag("zip", "missing", "ZIP is blank")
    else:
        code, problem = clean_zip(text["zip"], state)
        keep("zip", code) if code else flag("zip", "bad_zip", problem)

    for field, options in [("property_type", rules.PROPERTY_TYPES), ("status", rules.STATUSES)]:
        name = " ".join(re.sub(r"[_-]+", " ", text[field]).split()).lower()
        if not name:
            flag(field, "missing", f"{rules.LABELS[field]} is blank")
        elif name in options:
            keep(field, options[name])
        else:
            flag(field, "unreadable", f"'{text[field]}' is not a known value")

    for field, (low, high) in rules.LIMITS.items():
        if not text[field]:
            flag(field, "missing", f"{rules.LABELS[field]} is blank")
            continue
        value = parse_number(text[field])
        if value is None:
            flag(field, "unreadable", f"'{text[field]}' is not a number")
        elif not low <= value <= high:
            flag(field, "implausible", f"{value:,} is outside {low:,} to {high:,}")
        else:
            keep(field, value)

    price, arv = clean["list_price"], clean["arv_estimate"]
    if price and arv and not rules.PRICE_TO_ARV[0] <= price / arv <= rules.PRICE_TO_ARV[1]:
        clean["list_price"] = None
        issues[:] = [item for item in issues if item["field"] != "list_price"]
        flag("list_price", "implausible", f"{price:,} does not fit an estimated value of {arv:,}")

    if not text["listed_date"]:
        flag("listed_date", "missing", "Listed date is blank")
    else:
        listed, problem = parse_date(text["listed_date"], date_order)
        if problem:
            flag("listed_date", problem, "Could be read two ways" if problem == "ambiguous_date" else "Not a date")
        elif listed > today:
            flag("listed_date", "future_date", f"{listed} has not happened yet")
        else:
            keep("listed_date", listed.isoformat())
    return clean, issues


def parse_plain(text):
    """A bare number such as 3 or 2.50 is not a format problem."""
    try:
        return float(text)
    except ValueError:
        return None


def clean_rows(rows, today=None):
    """Clean a whole file. Returns (list of (clean, issues), date order)."""
    date_order = infer_date_order(rows)
    today = today or date.today()
    return [clean_row(row, date_order, today) for row in rows], date_order


def hold_reasons(cleaned):
    """Why this file should wait for a person before it touches the clean data."""
    total = len(cleaned)
    rejected = sum(is_rejected(issues) for _, issues in cleaned)
    no_price = sum(clean["list_price"] is None for clean, issues in cleaned if not is_rejected(issues))
    reasons = []
    if rejected / total > rules.HOLD_IF_REJECTED_SHARE:
        reasons.append(f"{rejected} of {total} rows have no usable address")
    if no_price / total > rules.HOLD_IF_NO_PRICE_SHARE:
        reasons.append(f"{no_price} of {total} rows have no believable price")
    return reasons


def is_rejected(issues):
    return any(item["action"] == "rejected" for item in issues)


def arrived_clean(issues):
    """True if every value was present and believable. Format fixes do not count against a source."""
    return all(item["action"] == "fixed" for item in issues)
