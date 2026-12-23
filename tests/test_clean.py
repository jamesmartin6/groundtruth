from datetime import date

import pytest

from engine import clean

TODAY = date(2026, 12, 22)
GOOD = {
    "address": "10 Oak St", "city": "Dallas", "state": "TX", "zip": "75236", "property_type": "Duplex",
    "beds": "3", "baths": "2", "sqft": "1500", "year_built": "1980", "lot_sqft": "6000", "list_price": "150000",
    "arv_estimate": "220000", "repair_estimate": "20000", "rent_estimate_monthly": "1500", "days_listed": "10",
    "status": "Active", "listed_date": "2026-05-01", "source": "county_records",
}


def row(**changes):
    return clean.clean_row({**GOOD, **changes}, {"-": None, "/": None}, TODAY)


def test_good_row_has_no_issues():
    values, issues = row()
    assert issues == []
    assert values["list_price"] == 150000
    assert values["source"] == "County Records"


@pytest.mark.parametrize("text, expected", [
    ("10 OAK STREET", "10 Oak St"), (" 10  oak st. ", "10 Oak St"), ("10 North Oak Avenue", "10 N Oak Ave"),
    ("10 Oak St Apt 4b", "10 Oak St Unit 4B"), ("10 Oak St #4B", "10 Oak St Unit 4B"),
    ("12b 5TH AVE", "12B 5th Ave"), ("Oak St", None), ("Dallas", None), ("", None),
])
def test_addresses(text, expected):
    assert clean.clean_address(text) == expected


@pytest.mark.parametrize("text, state, expected", [
    ("Kansas Cty", "MO", "Kansas City"), ("Ft Worth", "TX", "Fort Worth"), ("HOUSTON ", "TX", "Houston"),
    ("St. Louis", "MO", "Saint Louis"), ("Waco", "TX", "Waco"),
])
def test_cities(text, state, expected):
    assert clean.clean_city(text, state) == expected


@pytest.mark.parametrize("text, state, expected", [
    ("75236", "TX", "75236"), ("75236-9363", "TX", "75236"),
    ("7523", "TX", None),       # cut short: 07523 is not in Texas
    ("7030", "NJ", "07030"),    # dropped leading zero: 07030 is in New Jersey
    ("30301", "TX", None),      # real ZIP, wrong state
    ("abc", "TX", None),
])
def test_zips(text, state, expected):
    assert clean.clean_zip(text, state)[0] == expected


@pytest.mark.parametrize("text, expected", [
    ("$144,000.0", 144000), ("2,630 sqft", 2630), ("250k", 250000), ("2.5", 2.5), ("-5", -5), ("n/a", None), ("", None),
])
def test_numbers(text, expected):
    assert clean.parse_number(text) == expected


@pytest.mark.parametrize("price", ["12", "1200", "9999999", "0", "-150000", "15000"])
def test_unbelievable_prices_are_removed_not_kept(price):
    values, issues = row(list_price=price)
    assert values["list_price"] is None
    assert [i["code"] for i in issues] == ["implausible"]


def test_missing_zip_is_flagged_but_missing_address_is_rejected():
    assert row(zip="")[1][0]["action"] == "flagged"
    assert clean.is_rejected(row(address="")[1])
    assert clean.is_rejected(row(state="ZZ")[1])


def test_date_order_is_learned_per_separator():
    rows = [{"listed_date": d} for d in ["27-05-2026", "03-04-2026", "5/27/2026", "3/4/2026"]]
    order = clean.infer_date_order(rows)
    assert order == {"-": "day", "/": "month"}
    assert clean.parse_date("03-04-2026", order)[0] == date(2026, 4, 3)
    assert clean.parse_date("3/4/2026", order)[0] == date(2026, 3, 4)


def test_conflicting_or_missing_date_evidence_is_not_guessed():
    order = clean.infer_date_order([{"listed_date": "27-05-2026"}, {"listed_date": "05-27-2026"}])
    assert order["-"] is None
    assert clean.parse_date("03-04-2026", order) == (None, "ambiguous_date")
    assert clean.parse_date("27-05-2026", order)[0] == date(2026, 5, 27)
    assert clean.parse_date("04-04-2026", order)[0] == date(2026, 4, 4)


def test_future_and_impossible_dates():
    assert row(listed_date="2026-12-26")[1][0]["code"] == "future_date"
    assert row(listed_date="2026-02-30")[1][0]["code"] == "unreadable"


def test_unseen_headers_and_short_rows_are_understood():
    rows = clean.read_csv("\ufeffStreet Address,City,State,Zip Code,Price,Data Source\n1 Oak St,Waco,TX,76701,90000\n".encode())
    assert rows == [{"address": "1 Oak St", "city": "Waco", "state": "TX", "zip": "76701", "list_price": "90000", "source": ""}]


@pytest.mark.parametrize("content, message", [
    (b"a,b\n1,2\n", "Missing required columns"), (b"", "no data rows"), (b"PK\x03\x04\x00\x00\n1", "not a CSV"),
    (b"address,street,city,state,price,source\n1,2,3,4,5,6\n", "appear twice"),
])
def test_unusable_files_explain_themselves(content, message):
    with pytest.raises(clean.BadFile, match=message):
        clean.read_csv(content)


def test_formatting_does_not_count_against_a_source():
    assert clean.arrived_clean(row(list_price="$150,000.00")[1])
    assert not clean.arrived_clean(row(beds="")[1])
