Checkpoint ID: 01M9XMVP64ZJY40MGRCBKY31WG
Topic: why Cognee storage is pinned inside the project (commit "Pin Cognee storage via env vars before import")

What was tried: the first real load and ask, once the LLM key and local fastembed embeddings (BAAI/bge-small-en-v1.5, 384 dimensions) were configured.
What went wrong: both runs ended with an EmbeddingDimensionMismatchError. A dataset named demo_docs left over from the earlier killed load had been embedded with a different 1024-dimension model, and it collided with the 384-dimension model.
What was learned: the cognee.config.* calls in brain.py ran after Cognee had already opened its default database inside the Python package folder, so they took effect too late and the stale data was being read from there.
What changed: brain.py now sets the SYSTEM_ROOT_DIRECTORY and DATA_ROOT_DIRECTORY environment variables before importing cognee, so all memory lives inside the project (.cognee_system and .data_storage, both gitignored). Only those gitignored folders were wiped; after that a fresh load of both files succeeded.
Consequence: if the embedding model is changed, those two folders must be deleted first, because Cognee refuses to mix vector sizes.
