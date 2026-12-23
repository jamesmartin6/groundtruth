from datetime import date
from pathlib import Path

import pytest

from engine import clean, merge
from scripts import evaluate
from tests.test_clean import GOOD, TODAY


def record(number, import_id=1, **changes):
    values, issues = clean.clean_row({**GOOD, **changes}, {}, TODAY)
    return {"id": number, "import_id": import_id, "row_no": number, "clean": values, "issues": issues,
            "key": merge.property_key(values)}


def decision(action, key, field=None, value=None, evidence=(), members=()):
    return {"action": action, "property_key": key, "field": field, "value": value, "evidence": list(evidence),
            "members": list(members), "actor": "Priya", "note": ""}


def only(properties):
    assert len(properties) == 1
    return next(iter(properties.values()))


def test_same_house_is_found_despite_spelling_and_different_ids():
    properties, reviews = merge.build([
        record(1, id="P001", address="10 OAK STREET", city="dallas "), record(2, id="P999", source="Partner Feed")], [])
    assert only(properties)["status"] == "ready"
    assert reviews == {}


def test_one_id_on_two_addresses_is_two_houses():
    properties, _ = merge.build([
        record(1, id="P001"), record(2, id="P001", address="99 Elm Ct", year_built="1950", lot_sqft="9000")], [])
    assert len(properties) == 2


def test_bad_value_is_filled_from_another_source():
    properties, reviews = merge.build([record(1, list_price="12"), record(2, source="LEGACY")], [])
    item = only(properties)
    assert item["values"]["list_price"] == 150000
    assert item["why"]["list_price"]["source"] == "Legacy System"
    assert reviews == {}


def test_missing_price_blocks_but_missing_beds_does_not():
    assert only(merge.build([record(1, list_price="9999999")], [])[0])["status"] == "on_hold"
    assert only(merge.build([record(1, beds="")], [])[0])["status"] == "incomplete"


def test_winner_depends_on_the_field():
    item = only(merge.build([
        record(1, beds="3", list_price="150000", source="county_records"),
        record(2, beds="4", list_price="153000", source="Partner Feed")], [])[0])
    assert item["values"]["beds"] == 3
    assert item["values"]["list_price"] == 153000


def test_trusted_source_that_is_outvoted_goes_to_a_person():
    county, partner = record(1, beds="4"), record(2, source="Partner Feed")
    assert merge.build([county, partner], [])[1] == {}
    _, reviews = merge.build([county, partner, record(3, source="LEGACY")], [])
    assert [(r["kind"], r["field"]) for r in reviews.values()] == [("conflict", "beds")]


@pytest.mark.parametrize("other, asks", [("154500", 0), ("154600", 1)])
def test_price_gap_limit(other, asks):
    _, reviews = merge.build([record(1), record(2, list_price=other, source="Partner Feed")], [])
    assert len(reviews) == asks


def test_newer_import_replaces_the_same_source_only():
    same = [record(1), record(2, import_id=2, list_price="120000")]
    assert only(merge.build(same, [])[0])["values"]["list_price"] == 120000
    other = [record(1), record(2, import_id=2, list_price="120000", source="LEGACY")]
    assert len(merge.build(other, [])[1]) == 1


def test_human_price_holds_until_new_evidence_arrives():
    rows = [record(1), record(2, list_price="180000", source="Partner Feed")]
    review = next(iter(merge.build(rows, [])[1].values()))
    choice = decision("set", review["property_key"], "list_price", 160000, review["evidence"])
    properties, reviews = merge.build(rows, [choice])
    assert only(properties)["values"]["list_price"] == 160000
    assert reviews == {}
    rows.append(record(3, import_id=2, list_price="140000", source="Partner Feed"))
    assert len(merge.build(rows, [choice])[1]) == 1


def test_accepted_unknown_is_replaced_when_a_value_arrives():
    rows = [record(1, beds="")]
    choice = decision("set", rows[0]["key"], "beds", None, [])
    assert only(merge.build(rows, [choice])[0])["status"] == "ready"
    rows.append(record(2, source="LEGACY"))
    assert only(merge.build(rows, [choice])[0])["values"]["beds"] == 3


def test_twin_addresses_are_asked_about_and_never_merged():
    rows = [record(1), record(2, address="99 Elm Ct")]
    properties, reviews = merge.build(rows, [])
    assert len(properties) == 2
    assert [r["kind"] for r in reviews.values()] == ["possible_duplicate"]


def test_possible_duplicates_are_on_hold_until_a_person_answers():
    rows = [record(1), record(2, address="99 Elm Ct"), record(3, address="5 Fir Rd", lot_sqft="9999")]
    a, b, c = (r["key"] for r in rows)
    properties, _ = merge.build(rows, [])
    assert [properties[k]["status"] for k in (a, b, c)] == ["on_hold", "on_hold", "ready"]
    properties, _ = merge.build(rows, [decision("separate", a, members=[a, b])])
    assert [properties[k]["status"] for k in (a, b, c)] == ["ready", "ready", "ready"]


def test_merge_separate_and_partial_merge():
    rows = [record(1), record(2, address="99 Elm Ct"), record(3, address="55 Ash Ln")]
    a, b, c = (r["key"] for r in rows)
    merged = decision("merge", a, value=[b], members=[a, b, c])
    properties, reviews = merge.build(rows, [merged])
    assert set(properties) == {a, c} and reviews == {}
    assert properties[a]["values"]["address"] == "10 Oak St"
    assert len(merge.build(rows, [decision("separate", a, members=[a, b, c])])[0]) == 3
    rows.append(record(4, address="77 Fir Rd"))
    assert len(merge.build(rows, [merged])[1]) == 1


def test_excluded_property_asks_nothing():
    rows = [record(1, list_price="")]
    properties, reviews = merge.build(rows, [decision("exclude", rows[0]["key"])])
    assert only(properties)["status"] == "excluded" and reviews == {}


def test_result_does_not_depend_on_row_order():
    rows = [record(1), record(2, address="99 Elm Ct"), record(3, list_price="120000", source="LEGACY")]
    forward, backward = merge.build(rows, []), merge.build(rows[::-1], [])
    assert set(forward[1]) == set(backward[1])
    assert {k: v["values"] for k, v in forward[0].items()} == {k: v["values"] for k, v in backward[0].items()}


def test_seed_file():
    rows = clean.read_csv((Path(__file__).parent.parent / "data" / "messy-properties.csv").read_bytes())
    cleaned, _ = clean.clean_rows(rows, date(2026, 12, 22))
    assert clean.hold_reasons(cleaned) == []
    records = [{"id": n, "import_id": 1, "row_no": n, "clean": v, "issues": i, "key": merge.property_key(v)}
               for n, (v, i) in enumerate(cleaned)]
    properties, _ = merge.build(records, [])
    assert len(rows) == 187 and len(properties) == 120
    for item in properties.values():
        price = item["values"]["list_price"]
        assert price is None or 50_000 < price < 500_000


def test_obvious_damage_never_reaches_the_export_unflagged():
    for seed in range(30):
        score = evaluate.run(seed, subtle=False)
        assert score["wrong and not flagged"] == 0
        assert score["rows on the wrong house"] == 0
