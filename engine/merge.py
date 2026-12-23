"""Turn cleaned rows plus human decisions into one record per house.

build() is a pure function: same rows and decisions in, same result out. Raw rows
are never edited, so rolling back an import or undoing a decision is just a rebuild.
"""

import hashlib
from collections import defaultdict
from difflib import SequenceMatcher
from itertools import combinations

from engine import rules
from engine.clean import is_rejected

HUMAN = "Human decision"


def property_key(clean):
    return "|".join([clean["address"], clean["city"], clean["state"]]).upper()


def public_id(key):
    return "H-" + hashlib.sha1(key.encode()).hexdigest()[:8]


def fingerprint(*parts):
    return hashlib.sha1(repr(parts).encode()).hexdigest()[:16]


def build(records, decisions):
    """records: dicts with id, import_id, row_no, clean, issues, key (None if rejected).
    decisions: active decisions, oldest first.
    Returns (properties by key, reviews by fingerprint).
    """
    aliases = merged_addresses(decisions)
    groups = defaultdict(list)
    for record in records:
        if not is_rejected(record["issues"]):
            groups[primary(record["key"], aliases)].append(record)

    field_decisions, excluded = {}, {}
    for decision in decisions:
        key = primary(decision["property_key"], aliases)
        if decision["action"] == "exclude":
            excluded[key] = decision
        elif decision["field"]:
            field_decisions[(key, decision["field"])] = decision

    properties, reviews = {}, {}
    for key, group in groups.items():
        item, asks = build_property(key, group, field_decisions)
        if key in excluded:
            item["status"], asks = "excluded", []
            item["excluded_reason"] = excluded[key]["note"] or "Rejected in review"
        properties[key] = item
        reviews.update({ask["fingerprint"]: ask for ask in asks})

    active = {key: item for key, item in properties.items() if item["status"] != "excluded"}
    for ask in possible_duplicates(active, decisions, aliases):
        reviews[ask["fingerprint"]] = ask
        for key in ask["members"]:
            properties[key]["possible_duplicate"] = True
            properties[key]["status"] = "on_hold"
    return properties, reviews


# Fields

def build_property(key, group, field_decisions):
    values, why, reviews = {}, {}, []
    for field in rules.FIELDS:
        if field in ("address", "city", "state"):
            # Use the primary address, not one that was merged into it.
            owner = next((r for r in group if r["key"] == key), group[0])
            values[field] = owner["clean"][field]
            why[field] = {"rule": "Used to match rows to this house", "source": None}
            continue
        result = resolve_field(field, group, field_decisions.get((key, field)))
        values[field] = result["value"]
        why[field] = {"rule": result["rule"], "source": result["source"]}
        if result["ask"]:
            reviews.append(make_review(key, field, result, group))

    if any(ask["blocking"] for ask in reviews):
        status = "on_hold"
    elif reviews:
        status = "incomplete"
    else:
        status = "ready"
    item = {
        "id": public_id(key), "key": key, "values": values, "why": why, "status": status,
        "record_ids": [record["id"] for record in group],
        "sources": sorted({record["clean"]["source"] for record in group}),
        "possible_duplicate": False,
    }
    return item, reviews


def resolve_field(field, group, decision):
    candidates = current_candidates(field, group)
    evidence = sorted({str(c["value"]) for c in candidates})

    if decision:
        same_evidence = decision["evidence"] == evidence
        if decision["value"] is None:
            if same_evidence:
                return answer(None, HUMAN, f"{decision['actor']} accepted this as unknown", candidates)
        elif same_evidence or field != "list_price":
            return answer(decision["value"], HUMAN, f"Set by {decision['actor']}", candidates)
        else:
            # Prices move. New evidence is compared with what the person chose.
            candidates = [{"value": decision["value"], "source": HUMAN, "rank": -1}, *candidates]

    if not candidates:
        ask = "missing" if field in rules.ASK_IF_MISSING else None
        return answer(None, None, "No source has a usable value", candidates, ask)

    best = candidates[0]
    distinct = {c["value"] for c in candidates}
    if len(distinct) == 1:
        sources = sorted({c["source"] for c in candidates})
        rule = "Only source with a usable value" if len(sources) == 1 else f"{len(sources)} sources agree"
        return answer(best["value"], best["source"], rule, candidates)

    rule = f"Sources disagree. {best['source']} is most trusted for this field"
    limit = rules.REVIEW_GAP.get(field)
    if field in rules.ASK_IF_MISSING and is_outvoted(best["value"], candidates):
        return answer(best["value"], best["source"], f"{rule}, but more sources say otherwise", candidates, "conflict")
    if field == "zip":
        return answer(best["value"], best["source"], rule, candidates, "conflict")
    if limit is not None:
        low, high = min(distinct), max(distinct)
        gap = (high - low) / low if low else 1
        if gap > limit:
            return answer(best["value"], best["source"], rule, candidates, "conflict")
        rule += f" and the gap is only {gap:.1%}"
    return answer(best["value"], best["source"], rule, candidates)


def is_outvoted(value, candidates):
    """True if some other value has more sources behind it than this one."""
    backers = defaultdict(set)
    for candidate in candidates:
        backers[candidate["value"]].add(candidate["source"])
    return any(len(sources) > len(backers[value]) for sources in backers.values())


def answer(value, source, rule, candidates, ask=None):
    return {"value": value, "source": source, "rule": rule, "candidates": candidates, "ask": ask}


def current_candidates(field, group):
    """Usable values, most trusted first. A source's newer import replaces its older one."""
    latest = {}
    for record in group:
        if record["clean"][field] is not None:
            source = record["clean"]["source"]
            latest[source] = max(latest.get(source, 0), record["import_id"])
    found = [
        record for record in group
        if record["clean"][field] is not None
        and record["import_id"] == latest[record["clean"]["source"]]
    ]
    # Same source twice in one file: the later listing date goes first.
    found.sort(key=lambda r: r["row_no"])
    found.sort(key=lambda r: r["clean"]["listed_date"] or "", reverse=True)
    found.sort(key=lambda r: rules.trust_rank(field, r["clean"]["source"]))
    return [
        {"value": r["clean"][field], "source": r["clean"]["source"], "rank": rules.trust_rank(field, r["clean"]["source"])}
        for r in found
    ]


# Questions for a person

def make_review(key, field, result, group):
    evidence = sorted({str(c["value"]) for c in result["candidates"] if c["source"] != HUMAN})
    blocking = field in rules.BLOCKING_FIELDS
    options = {}
    for candidate in result["candidates"]:
        options.setdefault(str(candidate["value"]), {"value": candidate["value"], "sources": []})
        if candidate["source"] not in options[str(candidate["value"])]["sources"]:
            options[str(candidate["value"])]["sources"].append(candidate["source"])
    removed = [
        {"value": item["before"], "source": record["clean"]["source"], "reason": item["reason"]}
        for record in group for item in record["issues"]
        if item["field"] == field and item["action"] == "flagged" and item["before"]
    ]
    label = rules.LABELS[field]
    if result["ask"] == "missing":
        reason = f"No source has a usable {label if label == 'ZIP' else label.lower()}."
    else:
        reason = f"Sources disagree on {label if label == 'ZIP' else label.lower()} in a way the rules cannot settle."
    return {
        "fingerprint": fingerprint(result["ask"], key, field, evidence),
        "kind": result["ask"], "property_key": key, "field": field, "blocking": blocking,
        "options": list(options.values()), "suggested": result["value"], "removed": removed,
        "evidence": evidence, "reason": reason, "members": [key],
    }


def possible_duplicates(properties, decisions, aliases):
    """Different addresses that could be one house. Never merged without a person."""
    links = defaultdict(set)
    reasons = {}
    by_twin, by_number = defaultdict(list), defaultdict(list)
    for key, item in properties.items():
        twin = tuple(item["values"][field] for field in rules.TWIN_FIELDS)
        if None not in twin:
            by_twin[twin].append(key)
        number = item["values"]["address"].split()[0]
        by_number[(number, item["values"]["city"], item["values"]["state"])].append(key)

    for keys in by_twin.values():
        for a, b in combinations(keys, 2):
            links[a].add(b), links[b].add(a)
            reasons[frozenset((a, b))] = "Same year built, lot size, estimated value and rent, but different addresses."
    for keys in by_number.values():
        for a, b in combinations(keys, 2):
            if similar_street(properties[a]["values"]["address"], properties[b]["values"]["address"]):
                links[a].add(b), links[b].add(a)
                reasons[frozenset((a, b))] = "Same house number on a street with nearly the same name."

    judged = [
        {primary(key, aliases) for key in decision["members"]}
        for decision in decisions if decision["action"] in ("merge", "separate")
    ]
    seen = set()
    for start in links:
        if start in seen:
            continue
        cluster, stack = set(), [start]
        while stack:
            key = stack.pop()
            if key not in cluster:
                cluster.add(key)
                stack.extend(links[key] - cluster)
        seen |= cluster
        if any(cluster <= group for group in judged):
            continue
        members = sorted(cluster, key=lambda k: (-len(properties[k]["record_ids"]), k))
        why = sorted({text for pair, text in reasons.items() if pair <= cluster})
        yield {
            "fingerprint": fingerprint("possible_duplicate", sorted(cluster)),
            "kind": "possible_duplicate", "property_key": members[0], "field": None, "blocking": True,
            "options": [], "suggested": None, "removed": [], "evidence": sorted(cluster),
            "reason": " ".join(why), "members": members,
        }


def similar_street(a, b):
    street_a, street_b = a.split(" ", 1)[1], b.split(" ", 1)[1]
    if (" Unit " in a) or (" Unit " in b):
        return False
    return SequenceMatcher(None, street_a.lower(), street_b.lower()).ratio() >= rules.STREET_SIMILARITY


def merged_addresses(decisions):
    aliases = {}
    for decision in decisions:
        if decision["action"] == "merge":
            target = primary(decision["property_key"], aliases)
            for key in decision["value"]:
                source = primary(key, aliases)
                if source != target:
                    aliases[source] = target
    return aliases


def primary(key, aliases):
    while key in aliases:
        key = aliases[key]
    return key
