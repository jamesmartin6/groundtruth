"""End to end against a real Postgres. Set TEST_DATABASE_URL to run. Its tables are cleared."""

import csv
import io
import os

import pytest
from fastapi.testclient import TestClient

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", URL)
    from main import app
    with TestClient(app) as client:
        client.post("/reset")
        yield client


def query(sql, args=()):
    from engine import store
    with store.connect() as db:
        return db.execute(sql, args).fetchall()


def sample(client, name="messy"):
    return client.post("/imports/sample", data={"name": name})


def exported(client):
    return list(csv.DictReader(io.StringIO(client.get("/export.csv").text)))


def keep_all_lookalikes_separate(client):
    for row in query("SELECT fingerprint FROM reviews WHERE kind = 'possible_duplicate'"):
        client.post(f"/review/{row['fingerprint']}", data={"action": "separate"})


def test_import_review_export(client):
    assert "187 rows became 120 houses" in sample(client).text
    assert len(exported(client)) == 1  # every other house has a lookalike nobody has checked
    keep_all_lookalikes_separate(client)
    before = exported(client)
    assert len(before) == 113 and all(row["list_price"] for row in before)

    ask = query("SELECT fingerprint, data FROM reviews WHERE blocking AND kind = 'missing' ORDER BY fingerprint")[0]
    page = client.post(f"/review/{ask['fingerprint']}", data={"action": "set", "typed": "$185,000", "note": "Called agent"})
    assert "Saved" in page.text
    after = {row["property_id"]: row for row in exported(client)}
    assert len(after) == 114
    changed = next(row for key, row in after.items() if key not in {r["property_id"] for r in before})
    assert changed["list_price"] == "185000"
    assert "Called agent" in client.get(f"/properties/{changed['property_id']}").text

    # Answering the same question twice changes nothing.
    assert "already answered" in client.post(f"/review/{ask['fingerprint']}", data={"action": "set", "typed": "1"}).text
    client.post(f"/decisions/{query('SELECT max(id) AS id FROM decisions')[0]['id']}/undo")
    assert len(exported(client)) == 113


def test_typed_values_follow_the_same_rules(client):
    sample(client)
    ask = query("SELECT fingerprint FROM reviews WHERE kind = 'missing' AND blocking LIMIT 1")[0]["fingerprint"]
    assert "must be a number" in client.post(f"/review/{ask}", data={"action": "set", "typed": "12"}).text
    assert "is needed" in client.post(f"/review/{ask}", data={"action": "unknown"}).text
    assert query("SELECT count(*) AS n FROM decisions")[0]["n"] == 0


def test_merge_then_undo(client):
    sample(client)
    ask = query("SELECT data FROM reviews WHERE kind = 'possible_duplicate' ORDER BY fingerprint LIMIT 1")[0]["data"]
    client.post(f"/review/{ask['fingerprint']}", data={"action": "merge", "members": ask["members"], "keep": ask["members"][0]})
    assert query("SELECT count(*) AS n FROM properties")[0]["n"] == 120 - len(ask["members"]) + 1
    client.post("/decisions/1/undo")
    assert query("SELECT count(*) AS n FROM properties")[0]["n"] == 120


def test_bad_feed_is_held_and_changes_nothing(client):
    sample(client)
    keep_all_lookalikes_separate(client)
    before = exported(client)
    assert "This file is held" in sample(client, "bad").text
    assert exported(client) == before


def test_rollback_restores_the_previous_data(client):
    sample(client)
    keep_all_lookalikes_separate(client)
    before = exported(client)
    sample(client, "week-2")
    assert exported(client) != before
    client.post("/imports/2/status", data={"status": "rolled_back"})
    assert exported(client) == before


def test_same_file_twice_and_wrong_file(client):
    sample(client)
    assert "already imported" in sample(client).text
    assert "Missing required columns" in client.post("/imports", files={"file": ("x.csv", b"a,b\n1,2\n")}).text


def test_hostile_text_is_harmless(client):
    text = b"address,city,state,list_price,source\n1 <script>x</script> St,Waco,TX,100000,=HYPERLINK(1)\n"
    page = client.post("/imports", files={"file": ("<b>.csv", text)}).text
    assert "<script>x" not in page and "<b>.csv" not in page
    assert exported(client)[0]["sources"].startswith("'=")


def test_property_page_lists_fields_in_reading_order_and_utc_time(client):
    sample(client)
    page = client.get(f"/properties/{query('SELECT id FROM properties LIMIT 1')[0]['id']}").text
    assert page.index("<td>Address</td>") < page.index("<td>ZIP</td>") < page.index("<td>Status</td>")
    now = query("SELECT to_char(created_at AT TIME ZONE 'UTC', 'Mon DD, HH24:MI') AS t FROM imports")[0]["t"]
    assert now in client.get("/").text


def test_every_page_loads(client):
    for path in ["/", "/review", "/properties", "/rules", "/health"]:
        assert client.get(path).status_code == 200
    sample(client)
    for row in query("SELECT id FROM properties"):
        assert client.get(f"/properties/{row['id']}").status_code == 200
    assert client.get("/properties/nope").status_code == 404
