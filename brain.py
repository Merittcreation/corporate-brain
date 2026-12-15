"""Memory layer of Corporate Brain: a thin async wrapper around Cognee.

Everything the agent "knows" lives in Cognee (graph + vector store on disk).
Nothing about company rules is kept in this file or in agent.py.

Tenant isolation: every tenant gets its own Cognee datasets:
  "<tenant>_docs"        company memory (SOPs, incidents)   -> used by `ask`
  "<tenant>_checkpoints" build history (data/checkpoint_*)  -> used by `why`
They are kept apart because mixing them leaked build history into order decisions
(see README, experiment).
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
CHECKPOINT_ID_RE = re.compile(r"Checkpoint ID:\s*([0-9A-Z]{26})")


def dataset_name(tenant: str, kind: str = "docs") -> str:
    """One dataset per tenant and kind ("docs" or "checkpoints") = tenant isolation."""
    safe = re.sub(r"[^a-zA-Z0-9_]", "_", tenant)
    return f"{safe}_{kind}"


def tenant_data_dir(tenant: str) -> Path:
    """data/<tenant>/ if it exists (e.g. data/tours), else data/ (the default demo tenant)."""
    own = DATA_DIR / re.sub(r"[^a-zA-Z0-9_]", "_", tenant)
    return own if own.is_dir() else DATA_DIR


async def load(tenant: str, data_dir: Path | None = None) -> list[str]:
    """Remember every file in data/. checkpoint_*.md go to the tenant's checkpoints dataset,
    everything else to its docs dataset. Returns the file names loaded."""
    data_dir = data_dir or tenant_data_dir(tenant)
    loaded = []
    for path in sorted(data_dir.glob("*.md")):
        kind = "checkpoints" if path.name.startswith("checkpoint_") else "docs"
        text = f"Source: {path.name}\n\n{path.read_text(encoding='utf-8')}"
        await cognee.remember(text, dataset_name=dataset_name(tenant, kind))
        loaded.append(path.name)
    return loaded


async def recall(tenant: str, question: str, dev_lexical: bool = False, kind: str = "docs") -> dict:
    """Ask Cognee for memory relevant to `question`, scoped to the tenant's dataset.

    Returns {"texts": [...], "sources": [...]}. `sources` are the `Source:` file names
    found in the recalled text (the header added by load()).

    dev_lexical=True is a DEV-ONLY plumbing mode (CHUNKS_LEXICAL: plain keyword search over
    stored chunks, no LLM). It is not how the app is meant to run.
    """
    ds = [dataset_name(tenant, kind)]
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
    texts, sources, checkpoint_ids = [], [], []
    for r in results:
        text = getattr(r, "text", None) or str(r)
        if getattr(r, "source", None) == "system" or not text.strip():
            continue
        texts.append(text)
        for name in SOURCE_RE.findall(text):
            if name not in sources:
                sources.append(name)
        for cid in CHECKPOINT_ID_RE.findall(text):
            if cid not in checkpoint_ids:
                checkpoint_ids.append(cid)
    return {"texts": texts, "sources": sources, "checkpoint_ids": checkpoint_ids}


async def forget(tenant: str) -> dict:
    """Delete the tenant's datasets (data, graph nodes, vectors). Returns the names forgotten."""
    done = []
    for kind in ("docs", "checkpoints"):
        try:
            await cognee.forget(dataset=dataset_name(tenant, kind))
            done.append(dataset_name(tenant, kind))
        except Exception as e:  # dataset may not exist yet
            print(f"(skip {dataset_name(tenant, kind)}: {type(e).__name__})")
    return done


MEMORY_TYPES = ("relationship", "feedback", "goal", "decision", "episodic", "procedural", "semantic")


async def add_note(tenant: str, text: str, mtype: str) -> str:
    """Remember one new note (typed) into the tenant's docs dataset. Returns the note's source name."""
    if mtype not in MEMORY_TYPES:
        raise ValueError(f"memory type must be one of {', '.join(MEMORY_TYPES)}")
    from datetime import datetime, timezone

    name = f"note_{mtype}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}.md"
    body = f"Source: {name}\n\nMemory type: {mtype.capitalize()} Memory\n\n{text.strip()}\n"
    await cognee.remember(body, dataset_name=dataset_name(tenant))
    return name


async def list_memories(tenant: str) -> list[dict]:
    """Everything stored in the tenant's Cognee datasets (docs + checkpoints), read back from Cognee.

    Returns one dict per remembered item: dataset, source, title, memory_type, chars, text.
    """
    from urllib.parse import unquote, urlparse

    out = []
    datasets = {d.name: d for d in await cognee.datasets.list_datasets()}
    for kind in ("docs", "checkpoints"):
        ds = datasets.get(dataset_name(tenant, kind))
        if ds is None:
            continue
        for item in await cognee.datasets.list_data(ds.id):
            path = unquote(urlparse(item.raw_data_location).path).lstrip("/")
            try:
                text = Path(path).read_text(encoding="utf-8")
            except OSError:
                continue
            src = SOURCE_RE.search(text)
            title = next((l[2:].strip() for l in text.splitlines() if l.startswith("# ")), "")
            if not title:
                m = re.search(r"Topic:\s*(.+)", text)
                title = m.group(1).strip() if m else ""
            mt = re.search(r"Memory type:\s*(.+)", text)
            out.append(
                {
                    "dataset": ds.name,
                    "source": src.group(1) if src else item.name,
                    "title": title,
                    "memory_type": mt.group(1).strip() if mt else ("Build history" if kind == "checkpoints" else "Untyped"),
                    "chars": len(text),
                    "text": text,
                }
            )
    return sorted(out, key=lambda m: (m["dataset"], m["source"]))


STRUCTURAL_EDGES = {"made_from", "is_part_of", "contains", "summarizes", "is_a"}


async def graph(tenant: str) -> dict:
    """Knowledge graph Cognee built for the tenant: entities and the relationships between them.

    Read back from Cognee's graph store (per dataset). Structural edges (chunk/document/type links)
    are dropped; `category` comes from the entity's type node (is_a).
    """
    from cognee.context_global_variables import set_database_global_context_variables
    from cognee.infrastructure.databases.graph import get_graph_engine

    nodes_out, edges_out = {}, {}
    datasets = {d.name: d for d in await cognee.datasets.list_datasets()}
    for kind in ("docs", "checkpoints"):
        ds = datasets.get(dataset_name(tenant, kind))
        if ds is None:
            continue
        async with set_database_global_context_variables(ds.id, ds.owner_id):
            nodes, edges = await (await get_graph_engine()).get_graph_data()
        types = {nid: p.get("name") for nid, p in nodes if p.get("type") == "EntityType"}
        category = {s: types.get(t) for s, t, rel, _ in edges if rel == "is_a" and t in types}
        entity_ids = {nid for nid, p in nodes if p.get("type") == "Entity"}
        for nid, p in nodes:
            if nid in entity_ids:
                nodes_out[nid] = {
                    "id": nid,
                    "name": p.get("name", ""),
                    "description": p.get("description", ""),
                    "category": category.get(nid) or "other",
                    "dataset": ds.name,
                }
        for s, t, rel, _ in edges:
            if rel in STRUCTURAL_EDGES or s not in entity_ids or t not in entity_ids or s == t:
                continue
            edges_out[(s, t, rel)] = {"source": s, "target": t, "label": rel.replace("_", " ")}
    return {"nodes": list(nodes_out.values()), "edges": list(edges_out.values())}
