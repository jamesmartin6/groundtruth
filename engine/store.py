"""Postgres storage and the actions a user can take.

Imported rows are never edited. After every action the properties and the review
queue are rebuilt from rows plus decisions, and the differences go into history.
"""

import hashlib
import os
from collections import Counter
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from engine import clean, merge, rules

SCHEMA = """
CREATE TABLE IF NOT EXISTS imports (
    id SERIAL PRIMARY KEY,
    filename TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('live', 'held', 'rolled_back')),
    actor TEXT NOT NULL,
    summary JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS records (
    id SERIAL PRIMARY KEY,
    import_id INT NOT NULL REFERENCES imports(id) ON DELETE CASCADE,
    row_no INT NOT NULL,
    raw JSONB NOT NULL,
    clean JSONB NOT NULL,
    issues JSONB NOT NULL,
    key TEXT
);
CREATE INDEX IF NOT EXISTS records_import ON records(import_id);
CREATE TABLE IF NOT EXISTS decisions (
    id SERIAL PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('set', 'exclude', 'merge', 'separate')),
    property_key TEXT NOT NULL,
    field TEXT,
    value JSONB,
    evidence JSONB NOT NULL,
    members JSONB NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    actor TEXT NOT NULL,
    undone BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS properties (
    key TEXT PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL,
    data JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS reviews (
    fingerprint TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    blocking BOOLEAN NOT NULL,
    data JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS history (
    id SERIAL PRIMARY KEY,
    property_key TEXT NOT NULL,
    field TEXT NOT NULL,
    old_value JSONB,
    new_value JSONB,
    reason TEXT NOT NULL,
    actor TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS history_property ON history(property_key);
"""
WRITE_LOCK = 40417


class ActionError(ValueError):
    """The action no longer makes sense. The message is shown to the user."""


@contextmanager
def connect(write=False):
    """One transaction. Writers take turns so two rebuilds cannot interleave."""
    # prepare_threshold=None keeps this safe behind a connection pooler such as Neon's.
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row, prepare_threshold=None) as db:
        if write:
            db.execute("SELECT pg_advisory_xact_lock(%s)", [WRITE_LOCK])
        yield db


def create_tables():
    with connect(write=True) as db:
        db.execute(SCHEMA)


# Imports

def import_file(db, filename, content, actor, today=None):
    sha256 = hashlib.sha256(content).hexdigest()
    twin = db.execute("SELECT id, status FROM imports WHERE sha256 = %s AND status != 'rolled_back'", [sha256]).fetchone()
    if twin:
        raise ActionError(f"This exact file was already imported as import #{twin['id']}. Nothing changed.")

    rows = clean.read_csv(content)
    cleaned, date_order = clean.clean_rows(rows, today)
    held = clean.hold_reasons(cleaned)
    summary = {
        "rows": len(rows),
        "rejected": sum(clean.is_rejected(issues) for _, issues in cleaned),
        "sources": source_scores(cleaned),
        "date_order": date_order,
        "hold_reasons": held,
    }
    import_id = db.execute(
        "INSERT INTO imports (filename, sha256, status, actor, summary) VALUES (%s, %s, %s, %s, %s) RETURNING id",
        [filename, sha256, "held" if held else "live", actor, Jsonb(summary)],
    ).fetchone()["id"]
    with db.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO records (import_id, row_no, raw, clean, issues, key) VALUES (%s, %s, %s, %s, %s, %s)",
            [
                (import_id, number, Jsonb(raw), Jsonb(values), Jsonb(issues),
                 None if clean.is_rejected(issues) else merge.property_key(values))
                for number, (raw, (values, issues)) in enumerate(zip(rows, cleaned), start=2)
            ],
        )
    if not held:
        rebuild(db, f"Import #{import_id} ({filename})", actor)
    return import_id


def source_scores(cleaned):
    total, good = Counter(), Counter()
    for values, issues in cleaned:
        total[values["source"]] += 1
        good[values["source"]] += clean.arrived_clean(issues)
    return {source: {"rows": total[source], "clean": good[source]} for source in sorted(total)}


def set_import_status(db, import_id, new_status, actor):
    """Release a held file, roll back a live one, or restore a rolled back one."""
    row = db.execute("SELECT * FROM imports WHERE id = %s", [import_id]).fetchone()
    allowed = {("held", "live"), ("held", "rolled_back"), ("live", "rolled_back"), ("rolled_back", "live")}
    if not row or (row["status"], new_status) not in allowed:
        raise ActionError("That import cannot be changed this way.")
    if new_status == "live":
        twin = db.execute(
            "SELECT id FROM imports WHERE sha256 = %s AND status = 'live'", [row["sha256"]]).fetchone()
        if twin:
            raise ActionError(f"The same file is already live as import #{twin['id']}.")
    db.execute("UPDATE imports SET status = %s WHERE id = %s", [new_status, import_id])
    verb = "rolled back" if new_status == "rolled_back" else "made live"
    rebuild(db, f"Import #{import_id} {verb}", actor)


# Decisions

def decide(db, fingerprint, action, actor, value=None, note=""):
    """Record a human answer to one review. action: set, exclude, merge or separate."""
    row = db.execute("SELECT data FROM reviews WHERE fingerprint = %s", [fingerprint]).fetchone()
    if not row:
        raise ActionError("That question was already answered, or newer data replaced it.")
    review = row["data"]
    is_duplicate = review["kind"] == "possible_duplicate"
    if (action in ("merge", "separate")) != is_duplicate:
        raise ActionError("That action does not fit this question.")

    target = review["property_key"]
    if action == "set":
        value = check_value(db, review, value)
    elif action == "merge":
        merged, target = value
        if target not in review["members"] or not set(merged) <= set(review["members"]):
            raise ActionError("Pick addresses from this group.")
        value = [key for key in merged if key != target]
        if not value:
            raise ActionError("Tick at least two addresses to merge.")
    else:
        value = None

    db.execute(
        "INSERT INTO decisions (fingerprint, action, property_key, field, value, evidence, members, note, actor)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [fingerprint, action, target, review["field"] if action == "set" else None, Jsonb(value),
         Jsonb(review["evidence"]), Jsonb(review["members"]), note, actor],
    )
    rebuild(db, "Review decision" + (f": {note}" if note else ""), actor)


def check_value(db, review, text):
    """Typed values go through the same rules as imported ones. Blank means unknown."""
    text = (text or "").strip()
    field = review["field"]
    if not text:
        if review["blocking"]:
            raise ActionError(f"{rules.LABELS[field]} is needed. Enter a value, or reject the property.")
        return None
    if field == "zip":
        state = db.execute(
            "SELECT data FROM properties WHERE key = %s", [review["property_key"]]).fetchone()["data"]["values"]["state"]
        value, problem = clean.clean_zip(text, state)
        if problem:
            raise ActionError(problem + ".")
        return value
    value = clean.parse_number(text)
    low, high = rules.LIMITS[field]
    if value is None or not low <= value <= high:
        raise ActionError(f"{rules.LABELS[field]} must be a number from {low:,} to {high:,}.")
    return value


def undo_decision(db, decision_id, actor):
    changed = db.execute(
        "UPDATE decisions SET undone = true WHERE id = %s AND NOT undone RETURNING id", [decision_id]).fetchone()
    if not changed:
        raise ActionError("That decision was already undone.")
    rebuild(db, f"Decision #{decision_id} undone", actor)


# Rebuild

def rebuild(db, cause, actor):
    records = db.execute(
        "SELECT r.* FROM records r JOIN imports i ON i.id = r.import_id WHERE i.status = 'live' ORDER BY r.id"
    ).fetchall()
    decisions = db.execute("SELECT * FROM decisions WHERE NOT undone ORDER BY id").fetchall()
    old = {row["key"]: row["data"] for row in db.execute("SELECT key, data FROM properties")}
    new, reviews = merge.build(records, decisions)

    changes = list(history_changes(old, new, merge.merged_addresses(decisions), cause))
    with db.cursor() as cursor:
        cursor.execute("DELETE FROM properties")
        cursor.execute("DELETE FROM reviews")
        cursor.executemany(
            "INSERT INTO properties (key, id, status, data) VALUES (%s, %s, %s, %s)",
            [(key, item["id"], item["status"], Jsonb(item)) for key, item in new.items()])
        cursor.executemany(
            "INSERT INTO reviews (fingerprint, kind, blocking, data) VALUES (%s, %s, %s, %s)",
            [(ask["fingerprint"], ask["kind"], ask["blocking"], Jsonb(ask)) for ask in reviews.values()])
        cursor.executemany(
            "INSERT INTO history (property_key, field, old_value, new_value, reason, actor) VALUES (%s, %s, %s, %s, %s, %s)",
            [(key, field, Jsonb(before), Jsonb(after), reason, actor) for key, field, before, after, reason in changes])


def history_changes(old, new, aliases, cause):
    """Yield (property key, field, before, after, reason) for everything that differs."""
    for key, item in new.items():
        if key not in old:
            count = len(item["record_ids"])
            yield key, "record", None, "created", f"{cause}. Built from {count} row{'s' if count != 1 else ''}"
            continue
        for field, after in item["values"].items():
            before = old[key]["values"].get(field)
            if before != after:
                yield key, field, before, after, f"{cause}. {item['why'][field]['rule']}"
        if len(old[key]["record_ids"]) != len(item["record_ids"]):
            yield key, "source rows", len(old[key]["record_ids"]), len(item["record_ids"]), cause
        if old[key]["status"] != item["status"]:
            yield key, "trust status", old[key]["status"], item["status"], cause
    for key in old.keys() - new.keys():
        target = merge.primary(key, aliases)
        if target != key:
            yield key, "record", "separate", "merged", f"{cause}. Merged into {target.split('|')[0].title()}"
        else:
            yield key, "record", "present", "removed", cause


# Reading

def list_imports(db):
    return db.execute("SELECT * FROM imports ORDER BY id DESC").fetchall()


def status_counts(db):
    counts = Counter({row["status"]: row["n"] for row in db.execute(
        "SELECT status, count(*) AS n FROM properties GROUP BY status")})
    reviews = db.execute(
        "SELECT count(*) AS total, count(*) FILTER (WHERE blocking) AS blocking FROM reviews").fetchone()
    return {"ready": counts["ready"], "incomplete": counts["incomplete"], "on_hold": counts["on_hold"],
            "excluded": counts["excluded"], "total": sum(counts.values()), **{f"reviews_{k}": v for k, v in reviews.items()}}


def source_trends(imports):
    """Latest arrival quality per source, compared with that source's previous file.
    imports: newest first."""
    trends = {}
    for item in imports:
        if item["status"] == "rolled_back":
            continue
        for source, score in item["summary"]["sources"].items():
            share = score["clean"] / score["rows"]
            entry = trends.setdefault(source, {"source": source, "rows": score["rows"], "share": share, "change": None})
            if entry["change"] is None and entry.get("seen"):
                entry["change"] = entry["share"] - share
            entry["seen"] = True
    return sorted(trends.values(), key=lambda entry: entry["share"])


def problem_report(db, import_id):
    """What an import contained, and where each problem stands now."""
    records = db.execute("SELECT * FROM records WHERE import_id = %s ORDER BY row_no", [import_id]).fetchall()
    decisions = db.execute("SELECT * FROM decisions WHERE NOT undone ORDER BY id").fetchall()
    aliases = merge.merged_addresses(decisions)
    properties = {row["key"]: row["data"] for row in db.execute("SELECT key, data FROM properties")}
    open_asks = {(r["data"]["property_key"], r["data"]["field"]) for r in db.execute("SELECT data FROM reviews")}

    table = {}
    for record in records:
        for item in record["issues"]:
            line = table.setdefault(item["code"], Counter())
            line["found"] += 1
            key = merge.primary(record["key"], aliases) if record["key"] else None
            line[outcome(item, properties.get(key), key, open_asks)] += 1
    houses = {merge.primary(r["key"], aliases) for r in records if r["key"]}
    return {
        "problems": sorted(table.items(), key=lambda pair: -pair[1]["found"]),
        "houses": len(houses),
        "duplicate_rows": sum(1 for r in records if r["key"]) - len(houses),
        "rejected": [r for r in records if clean.is_rejected(r["issues"])],
        "changes": [(r, item) for r in records for item in r["issues"]],
    }


def outcome(item, prop, key, open_asks):
    if item["action"] == "fixed":
        return "fixed"
    if item["action"] == "rejected" or prop is None:
        return "kept_out"
    if (key, item["field"]) in open_asks:
        return "open"
    source = prop["why"][item["field"]]["source"]
    if source == merge.HUMAN:
        return "decided"
    return "filled" if source else "blank"


def get_reviews(db, kind=None):
    rows = db.execute("SELECT data FROM reviews WHERE %s::text IS NULL OR kind = %s", [kind, kind]).fetchall()
    order = {"conflict": 0, "missing": 1, "possible_duplicate": 2}
    fields = {field: n for n, field in enumerate(rules.ASK_IF_MISSING)}
    reviews = [row["data"] for row in rows]
    reviews.sort(key=lambda r: (not r["blocking"], order[r["kind"]], fields.get(r["field"], 9), r["property_key"]))
    return reviews


def get_properties(db, keys=None):
    if keys is None:
        rows = db.execute("SELECT data FROM properties ORDER BY key").fetchall()
    else:
        rows = db.execute("SELECT data FROM properties WHERE key = ANY(%s)", [list(keys)]).fetchall()
    return [row["data"] for row in rows]


def get_property(db, public_id):
    row = db.execute("SELECT data FROM properties WHERE id = %s", [public_id]).fetchone()
    if not row:
        return None
    item = row["data"]
    rows = db.execute(
        "SELECT r.*, i.filename FROM records r JOIN imports i ON i.id = r.import_id WHERE r.id = ANY(%s) ORDER BY r.id",
        [item["record_ids"]]).fetchall()
    keys = list({item["key"], *[r["key"] for r in rows]})
    history = db.execute("SELECT * FROM history WHERE property_key = ANY(%s) ORDER BY id DESC", [keys]).fetchall()
    decisions = db.execute(
        "SELECT * FROM decisions WHERE NOT undone AND (property_key = ANY(%s) OR members ?| %s) ORDER BY id DESC",
        [keys, keys]).fetchall()
    return {"item": item, "rows": rows, "history": history, "decisions": decisions}


def recent_decisions(db, limit=10):
    return db.execute("SELECT * FROM decisions WHERE NOT undone ORDER BY id DESC LIMIT %s", [limit]).fetchall()


def reset(db):
    db.execute("TRUNCATE imports, records, decisions, properties, reviews, history RESTART IDENTITY")
