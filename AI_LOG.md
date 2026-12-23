# AI Log

## Tools

Claude (Opus 5.6), used from the Claude side panel in Chrome with a cloud workspace. It read the brief, chose the track, profiled the data, designed the rules, and wrote the code, tests and first drafts of these documents.

## Three prompts that mattered

1. "use claude code to complete this challenge" (typo corrected). This one instruction produced the first full version. The AI made the track, stack and rule choices recorded in the decision log.
2. TODO
3. TODO

## Where the AI was wrong

- Its first conflict rule let the most trusted source win even when outvoted. All 68 tests passed. A separate script that damages clean data in known ways showed 1.40% of values were wrong with no warning. After the fix it was 0.76%.
- It stored properties as JSONB and assumed field order would survive. The property page came out scrambled. Found in a screenshot.
- It labelled local times as UTC. Found in a screenshot.
- The damage script itself crashed on its first run, because it tried to add to a value it had already turned into text.

## How the work was verified

- 70 automated tests, including end-to-end tests on a real Postgres database
- 200 generated files with a known answer key (`scripts/evaluate.py`)
- Export compared before and after a server restart, and before and after a rollback: identical
- A 5,000 row file
- Pages checked at desktop and phone width

TODO: what I checked by hand.

## What I did without AI

TODO

## Full history

TODO: link to the shared conversation.
