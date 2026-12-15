Checkpoint ID: 01M9XM9VJJ4JW4BTNEAG47HJ8M
Topic: why brain.py wraps Cognee the way it does (commit "Add brain.py: Cognee wrapper with per-tenant datasets (load/recall/forget)")

What was tried: brain.py was written as a thin async wrapper around Cognee with three functions, load(tenant), recall(tenant, question) and forget(tenant). Every file in data/ is remembered with a "Source: <filename>" header so that recalled text can be traced back to a file.
Decision: tenant isolation is one Cognee dataset per tenant, named "<tenant>_docs". No company rule lives in brain.py or agent.py; all knowledge lives in Cognee.
Design detail: recall reads Cognee twice, once as raw chunks (which carry the Source header) and once as graph context (GRAPH_COMPLETION with only_context, so no answer is generated at that step). A keyword-only mode (CHUNKS_LEXICAL, no LLM) exists for dev plumbing tests only.
What was learned: the first real load, started before an API key existed, began downloading a roughly 750 MB local model (GLiNER) and was killed. Only incident_001.md had been indexed by then.
What changed: files brain.py, requirements.txt (cognee) and .env.example were added.
