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
- **Tenant isolation** = one Cognee dataset per tenant (`<tenant>_docs`, `--tenant NAME`).
- **Persistence**: Cognee storage lives in `.cognee_system/` / `.data_storage/` (gitignored), so a new process reuses it.
- Each file is remembered with a `Source: <filename>` header; recall reports which files supported the answer.

## Run
```powershell
copy .env.example .env      # fill in your own LLM key (never commit .env)
pip install -r requirements.txt   # cognee; the anthropic provider also needs the `anthropic` package
python agent.py load
python agent.py ask "Order A-2001: buyer is Malee, prayer card reads Somsri. Send the photo?"
python agent.py forget      # wipe the tenant's memory
```
Restart proof (forget, load, exit, then fresh processes answer from disk): `.\restart_proof.ps1`

Dev-only plumbing check, **no LLM, no decision, not the product**: `python agent.py ask "..." --dev-lexical`
(Cognee CHUNKS_LEXICAL keyword search).

Note: if you change the embedding model, delete `.cognee_system/` and `.data_storage/` first; Cognee refuses to mix vector sizes.

## What is real vs. not done
**Run for real** (Anthropic LLM, local fastembed embeddings, fictional data), 2026-12-15:
- `load` remembered `incident_001.md` and `sop_004.md` into dataset `demo_docs`.
- Buyer Malee / card Somsri -> **HOLD**, sources incident_001.md + sop_004.md, ticket JSON written (title/description produced by the LLM from the recalled SOP).
- Buyer Malee / card Malee -> **ALLOW**, same sources, no ticket.
- Restart proof (`restart_proof.ps1`) **passed**: forget, load, process exits; two brand-new processes then answered HOLD (with ticket) and ALLOW from Cognee's on-disk storage alone.

**Not done:** real ticketing integration (tickets are local JSON), a UI, automatic re-ingest of changed files
(`forget` then `load`), automated tests, auth beyond Cognee defaults, only two sample documents.
