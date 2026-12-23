# Groundtruth

Turns messy property feeds into one list people can trust, and shows what was fixed, what was combined, and what a person still has to decide.

**Live URL:** https://groundtruth-beta-two.vercel.app
**Track:** 3, Messy Property Data
**Video walkthrough:** https://groundtruth-beta-two.vercel.app/walkthrough.mp4 (3:46)

## The problem

Five sources describe the same houses and disagree. Teams keep private spreadsheets because nobody can say where a number came from. The fix is not only cleaner data. It is data that can explain itself.

## What I built

1. Open the app and press **Messy file, 187 rows**, or upload any CSV.
2. The import page shows what arrived, what was fixed by rule, what was filled from another row, and what is still open.
3. **Review** lists the questions only a person should answer. The ones that block a property come first. Approve, enter a value, reject, merge or keep separate. Every decision can be undone.
4. **Properties** shows each house. Open one to see every value, its source, the rule that chose it, the original rows, and the history.
5. **Export clean data** downloads the result. Properties on hold are left out and gaps are named.

Then press **The next week** to see sources get better or worse, and **A broken feed** to see a bad file held away from the clean data.

Result on the seed file: 187 rows become 120 houses and 87 questions. 119 houses start on hold because each has a lookalike address. Answering those 29 questions frees them, except 7 that also need a price.

The video was recorded before possible duplicates were put on hold, so it shows more houses ready than the live app does. The reason for the change is in the [decision log](DECISION_LOG.md).

## Key decisions

Full version: [DECISION_LOG.md](DECISION_LOG.md)

1. Rows are the same house only if address, city and state match. The `id` column is ignored because 20 of its 91 values point at more than one address.
2. Matching attributes at different addresses are a question, never an automatic merge, and those houses are not exported until a person answers. The seed file has 120 addresses but only 30 sets of year built and lot size.
3. Imported rows are never edited. Clean data is rebuilt from rows plus decisions, which makes rollback and undo simple.

## Architecture

- FastAPI with server-rendered HTML forms. No frontend build.
- Postgres on Neon, app on Vercel.
- `engine/rules.py`: every threshold, source ranking and spelling list
- `engine/clean.py`: cleans one row, no database
- `engine/merge.py`: a pure function from rows and decisions to properties and questions
- `engine/store.py`: tables, imports, decisions, history
- `main.py`: routes

Expected cost at this scale: $0 on the free plans.

## Running locally

Needs Python 3.13 and a Postgres database.

```
git clone https://github.com/jamesmartin6/groundtruth.git && cd groundtruth
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
docker run -d --name groundtruth-db -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=groundtruth -p 5432:5432 postgres:17
export DATABASE_URL=postgresql://postgres:postgres@localhost:5432/groundtruth
uvicorn main:app --reload
```

Open http://localhost:8000. Tables are created on startup. `DATABASE_URL` is the only variable the app needs.

## Deploying

1. Push this repo to GitHub and import it at https://vercel.com/new.
2. In the Vercel project, open Storage and add a Neon Postgres database. This should add `DATABASE_URL` to the project.
3. Redeploy, then open `/health`. It should return `{"ok":true}`.

## Tests

```
python -m pytest
TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/test python -m pytest
python -m scripts.evaluate
```

The first command covers cleaning and merge rules. The second adds end-to-end tests: import, review, undo, rollback, held files, hostile input. It clears the database it is given, so use a separate one.

`scripts/evaluate.py` damages clean data in known ways and counts mistakes over 200 files:

| Damage | Correct | Sent to a person | Wrong and not flagged |
| --- | --- | --- | --- |
| Obvious (blanks, $12 prices, cut ZIPs, 45,000 sqft) | 97.40% | 2.60% | 0% |
| Plus believable errors (one extra bed, price 6% off) | 95.23% | 4.00% | 0.76% |

The damage is our own invention, so treat this as a regression check, not a promise about real feeds.

## AI usage

See [AI_LOG.md](AI_LOG.md). Transcript: [AI_TRANSCRIPT.md](AI_TRANSCRIPT.md). Prompt summary: [AI_HISTORY.md](AI_HISTORY.md)

## Known limitations

- No login. Anyone with the link can import, decide or clear the demo. The reviewer name is typed, not verified.
- A believable error from the only source for a house cannot be detected.
- When two sources disagree one against one on beds or baths, the more trusted one wins without a question.
- `listed_date` and `days_listed` contradict each other across the seed file. The app does not try to reconcile them.
- Fuzzy city matching covers five states. Other cities are kept as typed, with standard capital letters.
- Every action rebuilds everything. A 5,000 row import took about 2 seconds on a local database. Much larger data needs per-house rebuilds.
- The review page is not paginated.
