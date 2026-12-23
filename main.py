"""Web routes. Pages are plain HTML forms, so everything works without JavaScript."""

import csv
import io
from contextlib import asynccontextmanager
from datetime import UTC
from pathlib import Path
from urllib.parse import quote, unquote

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from engine import clean, merge, rules, store

ROOT = Path(__file__).parent
MAX_BYTES = 4_000_000
SAMPLES = {
    "messy": "messy-properties.csv",
    "week-2": "week-2.csv",
    "bad": "broken-feed.csv",
}
STATUS_LABELS = {"ready": "Ready", "incomplete": "Usable, incomplete", "on_hold": "On hold", "excluded": "Rejected"}


@asynccontextmanager
async def lifespan(_):
    store.create_tables()
    yield


app = FastAPI(title="Groundtruth", lifespan=lifespan, docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "templates")


def show(value, field=None):
    if value is None or value == "":
        return "blank"
    if field in ("list_price", "arv_estimate", "repair_estimate", "rent_estimate_monthly") and isinstance(value, (int, float)):
        return f"${value:,.0f}"
    if field in ("sqft", "lot_sqft") and isinstance(value, (int, float)):
        return f"{value:,}"
    return str(value)


templates.env.filters["show"] = show
templates.env.filters["street"] = lambda key: key.split("|")[0].title()
templates.env.filters["utc"] = lambda moment: moment.astimezone(UTC).strftime("%b %d, %H:%M")
templates.env.globals.update(
    FIELDS=rules.FIELDS, LABELS=rules.LABELS, STATUS_LABELS=STATUS_LABELS, PROBLEMS=clean.PROBLEM_LABELS, public_id=merge.public_id)


def page(request, name, **context):
    message = request.query_params.get("message")
    return templates.TemplateResponse(request, name, {
        "actor": actor_name(request), "message": message, "failed": request.query_params.get("failed"), **context})


def actor_name(request):
    return unquote(request.cookies.get("reviewer", "")) or "Demo reviewer"


def go(path, message=None, failed=False):
    path, _, anchor = path.partition("#")
    if message:
        path += ("&" if "?" in path else "?") + "message=" + quote(message) + ("&failed=1" if failed else "")
    return RedirectResponse(path + (f"#{anchor}" if anchor else ""), status_code=303)


# Overview and imports

@app.get("/")
def overview(request: Request):
    with store.connect() as db:
        imports = store.list_imports(db)
        return page(request, "overview.html", imports=imports, counts=store.status_counts(db),
                    trends=store.source_trends(imports))


@app.post("/imports")
def upload(request: Request, file: UploadFile = File(...)):
    content = file.file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        return go("/", "The file is larger than 4 MB. Split it and import the parts.", failed=True)
    return run_import(request, Path(file.filename or "upload.csv").name, content)


@app.post("/imports/sample")
def import_sample(request: Request, name: str = Form(...)):
    if name not in SAMPLES:
        return go("/", "Unknown sample file.", failed=True)
    return run_import(request, SAMPLES[name], (ROOT / "data" / SAMPLES[name]).read_bytes())


def run_import(request, filename, content):
    try:
        with store.connect(write=True) as db:
            import_id = store.import_file(db, filename, content, actor_name(request))
    except (clean.BadFile, store.ActionError) as error:
        return go("/", str(error), failed=True)
    return go(f"/imports/{import_id}")


@app.get("/imports/{import_id}")
def import_report(request: Request, import_id: int):
    with store.connect() as db:
        imports = store.list_imports(db)
        current = next((item for item in imports if item["id"] == import_id), None)
        if not current:
            return not_found(request)
        # Compare sources with the files that came before this one.
        trends = store.source_trends([current, *[i for i in imports if i["id"] < import_id]])
        trends = [t for t in trends if t["source"] in current["summary"]["sources"]]
        return page(request, "import.html", item=current, report=store.problem_report(db, import_id),
                    counts=store.status_counts(db), trends=trends)


@app.post("/imports/{import_id}/status")
def change_import(request: Request, import_id: int, status: str = Form(...)):
    try:
        with store.connect(write=True) as db:
            store.set_import_status(db, import_id, status, actor_name(request))
    except store.ActionError as error:
        return go(f"/imports/{import_id}", str(error), failed=True)
    done = "rolled back. The clean data no longer uses it" if status == "rolled_back" else "is now live"
    return go(f"/imports/{import_id}", f"Import #{import_id} {done}.")


@app.post("/reset")
def reset_demo():
    with store.connect(write=True) as db:
        store.reset(db)
    return go("/", "Demo data cleared.")


# Review queue

@app.get("/review")
def review_queue(request: Request, kind: str | None = None):
    with store.connect() as db:
        everything = store.get_reviews(db)
        reviews = [r for r in everything if kind in (None, r["kind"])]
        keys = {key for review in reviews for key in review["members"]}
        properties = {item["key"]: item for item in store.get_properties(db, keys)}
        tabs = {name: sum(r["kind"] == name for r in everything) for name in ("conflict", "missing", "possible_duplicate")}
        return page(request, "review.html", reviews=reviews, properties=properties, kind=kind, tabs=tabs,
                    total=len(everything), recent=store.recent_decisions(db))


@app.post("/review/{fingerprint}")
def answer_review(
    request: Request, fingerprint: str, action: str = Form(...), value: str = Form(""), typed: str = Form(""),
    note: str = Form(""), members: list[str] = Form([]), keep: str = Form(""), kind: str = Form(""),
):
    back = "/review" + (f"?kind={quote(kind)}" if kind else "")
    if action not in ("set", "unknown", "exclude", "merge", "separate"):
        return go(back, "Unknown action.", failed=True)
    answer = {"set": typed.strip() or value, "merge": (members, keep)}.get(action)
    if action == "set" and not answer:
        return go(back + f"#{fingerprint}", "Enter a value first.", failed=True)
    try:
        with store.connect(write=True) as db:
            store.decide(db, fingerprint, "set" if action == "unknown" else action, actor_name(request), answer, note.strip()[:300])
    except store.ActionError as error:
        return go(back + f"#{fingerprint}", str(error), failed=True)
    return go(back, "Saved. You can undo it under Recent decisions.")


@app.post("/decisions/{decision_id}/undo")
def undo(request: Request, decision_id: int):
    try:
        with store.connect(write=True) as db:
            store.undo_decision(db, decision_id, actor_name(request))
    except store.ActionError as error:
        return go("/review", str(error), failed=True)
    return go("/review", "Undone. The question is back in the queue if it still applies.")


@app.post("/reviewer")
def set_reviewer(name: str = Form("")):
    response = go("/review")
    response.set_cookie("reviewer", quote(name.strip()[:60]), max_age=31_536_000, httponly=True, samesite="lax")
    return response


# Clean data

@app.get("/properties")
def property_list(request: Request, q: str = "", status: str = ""):
    with store.connect() as db:
        properties = store.get_properties(db)
    words = q.lower().split()
    found = [
        item for item in properties
        if (not status or item["status"] == status)
        and all(word in f"{item['key']} {item['values']['zip']}".lower() for word in words)
    ]
    return page(request, "properties.html", properties=found, total=len(properties), q=q, status=status)


@app.get("/properties/{public_id}")
def property_detail(request: Request, public_id: str):
    with store.connect() as db:
        detail = store.get_property(db, public_id)
    return page(request, "property.html", **detail) if detail else not_found(request)


@app.get("/export.csv")
def export():
    """Everything except properties on hold or rejected. Gaps are named, not hidden."""
    with store.connect() as db:
        properties = [p for p in store.get_properties(db) if p["status"] in ("ready", "incomplete")]
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["property_id", *rules.FIELDS, "trust_status", "missing_fields", "possible_duplicate", "sources", "source_rows"])
    for item in properties:
        values = item["values"]
        writer.writerow([safe_cell(cell) for cell in [
            item["id"], *[values[field] for field in rules.FIELDS], item["status"],
            "; ".join(field for field in rules.FIELDS if values[field] is None),
            "yes" if item["possible_duplicate"] else "no", "; ".join(item["sources"]), len(item["record_ids"]),
        ]])
    return Response(output.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="clean-properties.csv"'})


def safe_cell(value):
    """Stop spreadsheet apps from running imported text as a formula."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return "" if value is None else value


@app.get("/rules")
def rules_page(request: Request):
    return page(request, "rules.html", rules=rules)


@app.get("/health")
def health():
    with store.connect() as db:
        db.execute("SELECT 1")
    return {"ok": True}


def not_found(request):
    response = page(request, "missing.html")
    response.status_code = 404
    return response
