Checkpoint ID: 01M9XMAHREAD7SW2NTVGV7ED9Y
Topic: why agent.py decides only from recalled memory (commit "Add agent.py CLI: load / ask / forget")

What was tried: agent.py was written as the command-line entry point with load, ask and forget, plus a --tenant option (default "demo").
Decision: the `ask` command recalls memory from Cognee at runtime and gives the LLM only the recalled text plus the order situation. The LLM is called through Cognee's own configured provider (LLMGateway structured output) and must return ALLOW or HOLD, a reason, and for HOLD a review-ticket title and description.
Decision: the system prompt contains no company knowledge. It only says to decide from the provided memory, and to choose HOLD and say so if the memory does not cover the situation. A search of agent.py and brain.py for the words "mismatch" found nothing.
What changed: agent.py was added, and .gitignore was updated so that the local tickets folder (where HOLD decisions write a review ticket JSON file) is not committed.
