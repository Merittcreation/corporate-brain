"""Memory layer of Corporate Brain: a thin async wrapper around Cognee.

Everything the agent "knows" lives in Cognee (graph + vector store on disk).
Nothing about company rules is kept in this file or in agent.py.

Tenant isolation: every tenant gets its own Cognee dataset, "<tenant>_docs".
"""
from __future__ import annotations

import os
import re
from pathlib import Path

ROOT = Path(__file__).parent
DATA_DIR = ROOT / "data"

# Load .env (LLM_PROVIDER / LLM_API_KEY ...) before cognee is imported. The file is never printed.
try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:  # python-dotenv ships with cognee; this is just a guard
    pass

# Pin storage inside the project BEFORE cognee is imported (it reads these at import time).
os.environ.setdefault("SYSTEM_ROOT_DIRECTORY", str(ROOT / ".cognee_system"))
os.environ.setdefault("DATA_ROOT_DIRECTORY", str(ROOT / ".data_storage"))

import cognee  # noqa: E402
from cognee import SearchType  # noqa: E402

# Keep Cognee's databases inside the project so they survive process restarts
# and are easy to find (and are gitignored).
cognee.config.system_root_directory(str(ROOT / ".cognee_system"))
cognee.config.data_root_directory(str(ROOT / ".data_storage"))

SOURCE_RE = re.compile(r"Source:\s*([\w.\-]+\.\w+)")


def dataset_name(tenant: str) -> str:
    """One dataset per tenant = tenant isolation."""
    safe = re.sub(r"[^a-zA-Z0-9_]", "_", tenant)
    return f"{safe}_docs"


async def load(tenant: str, data_dir: Path = DATA_DIR) -> list[str]:
    """Remember every file in data/ into the tenant's dataset. Returns the file names loaded."""
    loaded = []
    for path in sorted(data_dir.glob("*.md")):
        text = f"Source: {path.name}\n\n{path.read_text(encoding='utf-8')}"
        await cognee.remember(text, dataset_name=dataset_name(tenant))
        loaded.append(path.name)
    return loaded


async def recall(tenant: str, question: str, dev_lexical: bool = False) -> dict:
    """Ask Cognee for memory relevant to `question`, scoped to the tenant's dataset.

    Returns {"texts": [...], "sources": [...]}. `sources` are the `Source:` file names
    found in the recalled text (the header added by load()).

    dev_lexical=True is a DEV-ONLY plumbing mode (CHUNKS_LEXICAL: plain keyword search over
    stored chunks, no LLM). It is not how the app is meant to run.
    """
    ds = [dataset_name(tenant)]
    if dev_lexical:
        results = await cognee.recall(question, query_type=SearchType.CHUNKS_LEXICAL, datasets=ds)
    else:
        # Two reads of the same Cognee memory: raw chunks (carry the Source header) and the
        # graph context built around them. only_context => no answer is generated here; the
        # agent's LLM decides, from this text only.
        results = await cognee.recall(question, query_type=SearchType.CHUNKS, datasets=ds)
        results += await cognee.recall(
            question, query_type=SearchType.GRAPH_COMPLETION, datasets=ds, only_context=True
        )
    texts, sources = [], []
    for r in results:
        text = getattr(r, "text", None) or str(r)
        if getattr(r, "source", None) == "system" or not text.strip():
            continue
        texts.append(text)
        for name in SOURCE_RE.findall(text):
            if name not in sources:
                sources.append(name)
    return {"texts": texts, "sources": sources}


async def forget(tenant: str) -> dict:
    """Delete the tenant's whole dataset (data, graph nodes, vectors)."""
    return await cognee.forget(dataset=dataset_name(tenant))
