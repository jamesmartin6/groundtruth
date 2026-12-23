# AI Log

## Tools

Claude (Opus 5.6), used from the Claude side panel in Chrome with a cloud workspace. It read the brief, chose the track, profiled the data, designed the rules, and wrote the code, tests and first drafts of these documents.

## Three prompts that mattered

There was one product prompt. The others were approvals and handoffs, so this section is shorter than the template expects.

1. "use claude code to comolete this challenge". It produced the first full version. The AI made the track, stack and rule choices recorded in the decision log.
2. "yes", in reply to a request to create the public repo, deploy to Vercel and add a free Neon database. It moved the project from local to live.
3. "yes", in reply to a request to install the Claude and Vercel GitHub Apps with access to this repo only. It let the AI push code and Vercel deploy it.

## Where the AI was wrong

- Its first conflict rule let the most trusted source win even when outvoted. All 68 tests passed. A separate script that damages clean data in known ways showed 1.40% of values were wrong with no warning. After the fix it was 0.76%.
- It stored properties as JSONB and assumed field order would survive. The property page came out scrambled. Found in a screenshot.
- It labelled local times as UTC. Found in a screenshot.
- The damage script itself crashed on its first run, because it tried to add to a value it had already turned into text.

## How the work was verified

- 71 automated tests, including end-to-end tests on a real Postgres database
- 200 generated files with a known answer key (`scripts/evaluate.py`)
- Export compared before and after a server restart, and before and after a rollback: identical
- A 5,000 row file
- Pages checked at desktop and phone width

- On the live URL: import, one review decision, export, a redeploy, the decision still present afterwards, then undo

The AI ran all of these checks. No manual check by James is recorded here yet.

## What I did without AI

James reviewed three of the AI's rules. He kept two and overruled one: possible duplicates are no longer exported until a person has checked them. His reasons are in the [decision log](DECISION_LOG.md).

He also chose the challenge, created and verified the accounts, approved the repo, deployment and app access, accepted the Neon terms, and recorded the video walkthrough. The AI did the rest: the first design, the code, the tests and the written drafts, including the video script.

## Full history

Transcript: [AI_TRANSCRIPT.md](AI_TRANSCRIPT.md). It has the prompts and replies, with tool steps left out and some long passages summarized.

[AI_HISTORY.md](AI_HISTORY.md) is a shorter summary written by the AI.
