# Corporate Brain - submission notes (Agentic AI Hackathon 2.0, Track 5)

**Tagline:** The company that never forgets. Organizational memory for AI agents, built on Cognee, with its own build history from Entire.
All company data is fictional (a prayer-card photo shop and a tour agency).

## What to look at
1. **Cognee as the memory:** every answer, decision and customer profile is recalled from Cognee at runtime (graph + vectors, stored inside the project). No company rule is written in code; the prompts only say "decide from the recalled memory".
2. **Entire as development memory:** real checkpoints are remembered in a separate dataset; the app answers "why was it built this way?" and cites checkpoint IDs (`01M9XMVP64ZJY40MGRCBKY31WG` pinned storage, `01M9XN0J5XN6Q14XMSC0ASH4S8` restart_proof fix, `01M9XM9VJJ4JW4BTNEAG47HJ8M` brain.py, `01M9XMAHREAD7SW2NTVGV7ED9Y` agent.py).
3. **Decision -> action -> audit:** HOLD/REVIEW creates a real review ticket; a human must approve or reject (name recorded in `audit/audit.jsonl`).
4. **Persistence proof:** the page stores a note, restarts the server, and the new process recalls it (only shows PASSED after it really happened).

## Run it (2 minutes)
```powershell
pip install -r requirements.txt
copy .env.example .env     # add your own LLM key; never commit .env
python agent.py load       # demo company; add --tenant tours for the tour agency
python web.py              # http://127.0.0.1:8000
```
Stop `web.py` before using `python agent.py ...` (Cognee's graph database allows one process at a time).
CLI proof: `.\restart_proof.ps1 -Python .\.venv\Scripts\python.exe`

## 3-minute demo script (Prayer-card photo shop)
1. Dashboard: real counts from Cognee; "Prevented incidents" honestly says *Not measured yet*.
2. Decision Center: "Order A-2001: buyer is Malee, prayer card reads Somsri. Send the photo?" -> HOLD, policy + past incident + Malee's history, source cards, ticket created. Then "Order A-2002 ... reads Malee" -> ALLOW.
3. Action Center: enter a reviewer name, approve or reject -> audit log entry.
4. Customer Memory: Malee 360 (values fast replies over discounts, order system only, gift-order exception after written confirmation).
5. Learning: save feedback, compare the answer before/after.
6. Memory Persistence: Run restart test.
7. Development History: ask "Why is Cognee storage pinned inside the project?" -> answer + checkpoint ID.
(The "Demo Mode" page runs the same story, scene by scene.)

## Honest limits
Roles are a demo simulation (no login; any visitor can pick any person). Adding company data = put .md/.txt files in `company_files/<company>/` and press Sync (no PDF/Word, edited files need Rebuild).
No login/permissions (localhost only, isolation is per company dataset); tickets are local JSON files, not a real ticketing system; no Snyk scan, no automated test suite; "AI Agents" are role views over one shared memory (Strategy and Quality Control are planned, not built); prompt-injection defence is prompt-level only; Cognee entity names/types come from the LLM and can be duplicated; the persistence test and answers can take 30-90 s.
See README "What is real vs. not done" for what was run and when.
