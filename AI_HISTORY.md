# AI interaction record

Tool: Claude (Opus 5.6), one conversation, December 22, 2026. Times are US Eastern. Prompts are quoted as typed. The responses are summaries written by the AI, not a raw export. A longer transcript is in [AI_TRANSCRIPT.md](AI_TRANSCRIPT.md).

| Time | Prompt | What the AI did |
| --- | --- | --- |
| 19:07 | "use claude code to comolete this challenge" | Read the brief, chose Track 3, profiled the data, built the app, tests and documents, and ran it on a local Postgres. Asked before publishing anything. |
| 19:32 | "yes" | Created the public GitHub repo. Stopped because GitHub was not linked and Vercel was signed out. |
| 21:48 | "github connected and vercel logged in" | Tried to push. GitHub refused because the Claude GitHub App was not installed. Asked before installing it. |
| 21:49 | "yes" | Selected this repo only and started the install. Stopped at GitHub's email verification. |
| 21:52 | "i verified the email, u can takeover" | Pushed the code, installed the Vercel GitHub App for this repo only, and started the deploy. Stopped at Vercel's email code. |
| 21:58 | "i already did the verify" | Found the first deploy failing without a database. Opened Neon setup and stopped at its terms. |
| 23:19 | "I pressed accept and create." | Created and connected the free database, redeployed, tested the live site, updated the documents. |
| 23:31 | "finish everyhting for me" | Completed the AI log and this record, and drafted the video script and submission message. |
| 23:53 to 01:05 | Seven short questions about the chat link, the README table, the video rules and the script | Explained how to share the chat and wrote the video script, then revised it for one tab and a longer length. |
| 01:19 | "here is the vidoe, add it to the github and tell me what else u need for the githb to be reafy to submit" | Compressed James's recording, cropped out the browser tab strip, and added it to the repo. |
| 02:05 | "just add thing ti the reop that show my judgement" | Asked James four questions about the rules. Built his decision to hold possible duplicates, and recorded his answers and reasons in the decision log. |

## Turning points in the build

1. Profiling showed 120 addresses but only 30 sets of year built and lot size, and 20 ids that point at more than one address. Matching was limited to the address, and lookalikes became questions.
2. A script that damages clean data found 1.40% of values wrong with no warning. The conflict rule was changed so an outvoted source goes to a person. The rate fell to 0.76%.
3. Screenshots showed scrambled fields and local times labelled UTC. Both were fixed and tested.
4. James overruled the rule that exported possible duplicates with a warning. They now stay on hold until checked.
