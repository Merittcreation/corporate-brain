# Corporate Brain

> Your company should never make the same mistake twice.

Hackathon: Agentic AI Hackathon 2.0 (Agents With Memory: Cognee + Entire), Track 5 Company Brain.
All data in `data/` is **fictional sample data** (Lotus Gift Studio).

## Problem
A staff member once sent a customer's ceremony photo to the wrong buyer. The company wrote an
incident report and an SOP, but documents get forgotten. Corporate Brain keeps that history in
a memory that an agent **consults before acting**, so the same mistake is caught next time.

## Architecture
```
data/*.md ──load──► Cognee (remember: graph + vectors on disk, dataset "<tenant>_docs")
                                   │
order situation ──ask──► Cognee recall (chunks + graph context, scoped to the tenant dataset)
                                   │  recalled text only
                                   ▼
                       LLM (provider from .env) ──► ALLOW / HOLD + reason + sources
                                   │ HOLD
                                   ▼
                       tickets/*.json (local review ticket, gitignored)
```
- **Cognee is the heart.** `brain.py` is the only place that touches memory. The agent's LLM sees
  *only* what Cognee recalled plus the situation; no company rule is written in code or prompt.
  Remove Cognee (or forget the dataset) and `ask` has nothing to decide from and stops.
- **Tenant isolation** = separate Cognee datasets per tenant (`--tenant NAME`).
- **Dataset layout** (per tenant):
  - `<tenant>_docs`: company memory (SOPs, incidents, customer, meeting, decision and sales notes). Used by `ask` and `recall`.
  - `<tenant>_checkpoints`: build history, `data/checkpoint_<id>.md` (first line = Entire checkpoint ID). Used by `why`.
  - `load` routes by file name (`checkpoint_*` goes to the checkpoints dataset); `forget` clears both.
- **Why two datasets (experiment, run for real):** with the 4 checkpoint files loaded into the *same* dataset as the SOP/incident
  docs, the order decisions stayed correct (HOLD / ALLOW) but the "Memory sources" of both order decisions listed four
  `checkpoint_*.md` files, i.e. build history leaked into company-rule recall. With separate datasets the sources are clean again.
- **Self-explaining app:** `why` recalls from the checkpoints dataset, answers only from that text and prints only the checkpoint IDs that were recalled.
- **Persistence**: Cognee storage lives in `.cognee_system/` / `.data_storage/` (gitignored), so a new process reuses it.
- Each file is remembered with a `Source: <filename>` header; recall reports which files supported the answer.

## Run
```powershell
copy .env.example .env      # fill in your own LLM key (never commit .env)
pip install -r requirements.txt   # cognee; the anthropic provider also needs the `anthropic` package
python agent.py load
python agent.py ask "Order A-2001: buyer is Malee, prayer card reads Somsri. Send the photo?"
python agent.py recall "What did the weekly meeting on 1 Dec agree?"   # any company-memory question
python agent.py why "Why did we pin Cognee storage inside the project?"  # how was this app built? (cites checkpoint IDs)
python agent.py forget      # wipe the tenant's memory (both datasets)
python agent.py relations "Malee"                       # Relationship Memory
python agent.py feedback "Correction: ..."              # Feedback Memory (stored; later answers use it)
python agent.py goals "December"                        # Goal Memory
python agent.py load --tenant tours                     # second demo company: tour agency, loads data/tours/
python agent.py ask "Booking B-3002: traveller name is Nattaya, passport scan reads Nattayaporn Wong. Issue the flight ticket?" --tenant tours
python web.py               # the web app: http://127.0.0.1:8000 (company selector at the top)
```
**Important:** Cognee's embedded graph database is single-process. While `web.py` is running, `python agent.py ...` in another terminal cannot open it ("Could not set lock on file"). Stop the web server first, or use the web app.

Restart proof (forget, load, exit, then fresh processes answer from disk): `.\restart_proof.ps1`

Dev-only plumbing check, **no LLM, no decision, not the product**: `python agent.py ask "..." --dev-lexical`
(Cognee CHUNKS_LEXICAL keyword search).

Note: if you change the embedding model, delete `.cognee_system/` and `.data_storage/` first; Cognee refuses to mix vector sizes.

## Web app (enterprise shell)
`python web.py` serves `web_ui.html`: a left sidebar (Overview, Intelligence, Memory, Business, System) and a top bar (company selector, global search, server status, ticket bell).
Every number and answer comes from Cognee, the audit log or the ticket files; metrics that are not measured say "Not measured yet".

| Page | What it does (all real, no scripted results) |
|---|---|
| Dashboard | KPIs from Cognee + audit log, AI executive summary (on demand), recent decisions, risks, pending tickets, learning, goals, distribution, activity |
| Ask Corporate Brain | one chat box: recalls company memory (and build history when relevant), shows entities, procedures, previous decisions, next actions, missing information and clickable sources |
| Decision Center | ALLOW / HOLD / REVIEW report (order, issue, policy, similar incidents, customer history, exceptions, missing info, next step), source cards, review ticket, human approve / reject / request review (reviewer name required, audited) |
| Action Center | tickets by status, resolutions, audit log |
| Memory Center / Company Knowledge | search + type / source / date filters, side drawer with the document, entities mentioned, add a note (adds, never overwrites) |
| Knowledge Graph | most-connected entities first, search, type + relationship filters, zoom / fit / expand / focus / reset, legend, entity panel (connections, source docs, decisions, incidents) |
| Customer Memory | Customer 360 profile built from memory (purchases, preferences, incidents, policies, timeline, next actions) |
| Learning History | save feedback as observation / suggested change / approved knowledge, then compare the answer before and after |
| Goals & Performance | goal records + goal questions; no progress numbers are shown because none are collected |
| AI Agents | 4 working role views over the shared memory (only Operations acts: tickets), 2 planned modules marked as planned |
| Development History | Entire checkpoints remembered by Cognee (parsed) + live `entire checkpoint list` + `why` questions |
| Memory Persistence | stores a note, **restarts the server**, the new process recalls it on startup; PASSED is only shown after that really happened |
| Demo Mode | 8 scenes, each button calls the real app |

Audit and tickets are local files (`audit/audit.jsonl`, `tickets/`, both gitignored). Company isolation: every API call is scoped to the selected company
(datasets `<tenant>_docs` / `<tenant>_checkpoints`; tickets and audit records carry the tenant). Build history is a software-level dataset stored under `demo`.

## Companies, folders and roles
- **Add a company:** the "＋" button (or Companies & folders page) creates `company_files/<company>/` on this computer and registers the company. Its memory is its own pair of Cognee datasets.
- **Drop folder:** put `.md` / `.txt` files in that folder and press **Sync new files**. Only new files are read (no duplicates); edited files are reported as `changed` and need **Rebuild** (forgets that company's memory, including notes saved in the app, then reloads the folder). PDF/Word are skipped. Built-in demos keep reading `data/` and `data/tours/`.
  Run for real: a bakery folder with a `.md`, a `.txt` and a `.pdf` -> 2 added, 1 skipped, a second sync added nothing, questions were answered from the files, and the photo-shop company answered "nothing about him".
- **Roles (simulation, not security):** `Acting as` (top bar) picks a person; each role (admin / manager / staff / viewer, editable in Settings) lists the pages it may open plus `approve` and `manage`. The server enforces the chosen role on every API call (tested: viewer cannot open Settings or ask for decisions, staff cannot approve or add companies). There is **no login**: anyone who opens the page can pick any person, and roles are shared by all companies.

## What is real vs. not done
**Run for real** (Anthropic LLM, local fastembed embeddings, fictional data), 2026-12-15:
- Order flow (earlier run, 2 docs): Malee / Somsri -> **HOLD** with ticket; Malee / Malee -> **ALLOW**; restart proof **passed**.
- Mixed-dataset experiment (see above): decisions unchanged, sources polluted -> separate `_checkpoints` dataset.
- After the split, with 6 files: `restart_proof.ps1` **passed** (HOLD + ALLOW from fresh processes, sources only incident_001.md + sop_004.md).
- After adding 4 more fictional docs (10 files): `forget`, `load`, then in fresh processes: `recall` answered a customer question and a meeting question from memory with sources;
  `ask` still gave HOLD (Malee / Somsri; the customer note about an old gift-order exception did not change it) and ALLOW (Malee / Malee);
  `why "Which checkpoint shows the restart_proof fix?"` -> `01M9XN0J5XN6Q14XMSC0ASH4S8`; `why "Why did we pin Cognee storage inside the project?"` -> `01M9XMVP64ZJY40MGRCBKY31WG`.
- Web page (`web.py`): order check, recall, relationship, feedback and goal boxes were each clicked in a real browser against the loaded memory and answered
  (the feedback note saved from the page was later recalled by `recall` and cited by `ask`). The demo-company switch was also tested in the browser: sample texts change, the Memory browser shows 10 items for the photo shop and 15 for the tour company, and Order check on `tours` returned HOLD for a passport-name mismatch.
- Second demo company `tours` (fictional tour agency "Sabai Journeys", 15 files in `data/tours/`: SOP, incident, customers, employees, supplier, product sheets, campaign results, handover note, survey, meeting, decision, loaded with `--tenant tours`): passport name matching ticket -> **ALLOW**;
  traveller "Nattaya" vs passport "Nattayaporn Wong" -> **HOLD** with ticket; `recall` of the 5 Dec meeting answered correctly; `relations "Nattaya"` returned connections.
  **Tenant isolation checked:** asking `tours` about Malee and `demo` about Nattaya both answered "I do not know".
- Scenario tests on `tours` (10 files incl. handover note, campaign results, launch history), fresh processes, `recall`:
  a successor to the leaving ops lead got SOP #210 steps plus the handover tips (airline portal, "never copy a name from chat");
  "sales have dropped" got an answer built from past campaign results (written itineraries beat discounts and paid ads) and the trust dip after Incident #101, and it said the memory has no figures on the current drop;
  "launch a new tour" returned the recorded lesson from three past launches; "where did we make a ticketing mistake" returned Incident #101 and the rules that followed.
  Not tested: a real CEO-change scenario, and per-person / per-department permissions (isolation is per tenant only).
- `restart_proof.ps1` passed again after all code changes (HOLD + ALLOW from fresh processes).
- **Memory browser** (top of the web page, `GET /api/memories?tenant=`): lists everything stored in Cognee for the selected company (read back from Cognee's dataset records, not from the `data/` folder), with memory type counts and the full text on click.
- **Relationship dashboard** (web page, `GET /api/graph?tenant=`): the knowledge graph Cognee built (read back from its graph store, structural chunk/document edges removed):
  entities coloured by type, relationship lines, search, type filter, click an entity for its description and every connection. Checked in a real browser:
  tours = 106 entities / 160 relationships, photo shop = 109 / 138; clicking "nattaya" showed her sister, mother, Incident #101, the Osaka hotel upgrade, tours and contact preferences.
  Limits: the layout is a simple built-in force layout (no zoom/drag), entity types come from the LLM so there are many small types (44 for the photo shop, because it also holds build-history entities),
  and entity names can be duplicated in slightly different spellings.
- Bug found and fixed while testing: the first version of the tenant switch referenced a removed input and threw a JS error; the second consistency check also caught that two of my own sample docs disagreed on a group size (Cognee's answer pointed it out), which was corrected.
- Quality notes: `relations` and `goals` answers come from only a few sample documents, so they are short; the LLM's `goals` answer for `demo` included some extra inference beyond the notes, which was not checked line by line.

**Memory types** shown by the sample data (header `Memory type:` in each file): procedural (SOP), episodic (incident, meeting),
decision, relationship (customer), semantic and feedback (sales notes), goal (meeting). The type is only a label in the text today; there is no per-type logic.

**Enterprise shell run for real** (2026-12-15, real browser, real LLM): Decision Center HOLD report for Malee / Somsri with a ticket; ALLOW for Malee / Malee; Ask answering from documents (build history clearly labelled) and saying the tour company's memory has nothing about Malee; Customer 360 for Malee; Learning before/after compare; knowledge graph focus on Malee; all 16 pages load with no console errors; the tour company shows 0 tickets and only its own memories; human actions are refused without a reviewer name, for another company's ticket, and for a path outside `tickets/`.
Bugs found on the way: the cross-company ticket check ran after the ticket had been changed (now checked first). The first persistence test (a second process while the server was open) failed because of the database lock, so the test was rebuilt as a server restart; it then **passed** (process 42904 -> 62208, new session id, phrase recalled).
Not run: Snyk (not installed), an automated test suite, a security review beyond the checks above, a real phone (only a narrow browser pane), dark mode (not built). Not supported: removing a single memory record, sending customer confirmations.

**Not done:** real ticketing integration (tickets are local JSON), auth (the web page only listens on 127.0.0.1),
automatic re-ingest of changed files (`forget` then `load`), automated tests, only a handful of sample documents,
the web page was only exercised on one machine, checkpoint excerpts are written by hand from `entire checkpoint explain` (not auto-generated), no separate Customer/Sales/Finance "brains":
those are future dataset ideas, not built. The checkpoints dataset covers 4 of the project's checkpoints.
