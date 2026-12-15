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
COMPANY_DIR = ROOT / "company_files"  # drop folder: company_files/<company>/ (gitignored)
SUPPORTED = (".md", ".txt")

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


def _safe(tenant: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]", "_", tenant)


def tenant_data_dir(tenant: str) -> Path:
    """company_files/<tenant>/ (drop folder), else data/<tenant>/ (built-in demos), else data/ (default demo)."""
    for base in (COMPANY_DIR, DATA_DIR):
        own = base / _safe(tenant)
        if own.is_dir():
            return own
    return DATA_DIR


BUILTIN_COMPANIES = {"demo": "Prayer-card photo shop", "tours": "Sabai Journeys (tour company)"}
RESERVED = set(BUILTIN_COMPANIES)


def _registry_path() -> Path:
    return COMPANY_DIR / "companies.json"


def companies() -> dict:
    """slug -> display name: the two built-in demos plus companies added from the web page."""
    import json

    reg = {}
    if _registry_path().exists():
        try:
            reg = json.loads(_registry_path().read_text(encoding="utf-8"))
        except ValueError:
            reg = {}
    return {**BUILTIN_COMPANIES, **reg}


def add_company(name: str) -> dict:
    """Register a company and create its drop folder company_files/<slug>/."""
    import json

    name = " ".join(name.split())[:60]
    if len(name) < 2:
        raise ValueError("company name is too short")
    existing = companies()
    if name.lower() in {v.lower() for v in existing.values()}:
        raise ValueError("a company with this name already exists")
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:30]
    if not slug or not slug[0].isalpha():
        slug = f"co_{slug}" if slug else f"co_{len(existing) + 1}"
    while slug in existing or slug in RESERVED:
        slug += "_2"
    COMPANY_DIR.mkdir(exist_ok=True)
    (COMPANY_DIR / slug).mkdir(exist_ok=True)
    reg = {k: v for k, v in existing.items() if k not in BUILTIN_COMPANIES}
    reg[slug] = name
    _registry_path().write_text(json.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"slug": slug, "name": name, "folder": str((COMPANY_DIR / slug).relative_to(ROOT))}


def src_name(path: Path) -> str:
    """The name used in the `Source:` header (kept to characters SOURCE_RE can read back)."""
    return re.sub(r"[^\w.\-]", "_", path.name)


def _file_hash(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _state() -> dict:
    import json

    p = COMPANY_DIR / ".sync_state.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except ValueError:
        return {}


def _record(tenant: str, paths: list[Path], reset: bool = False) -> None:
    import json

    st = _state()
    cur = {} if reset else st.get(tenant, {})
    for p in paths:
        cur[src_name(p)] = _file_hash(p)
    st[tenant] = cur
    COMPANY_DIR.mkdir(exist_ok=True)
    (COMPANY_DIR / ".sync_state.json").write_text(json.dumps(st, indent=1), encoding="utf-8")


async def _remember_file(tenant: str, path: Path) -> None:
    kind = "checkpoints" if path.name.startswith("checkpoint_") else "docs"
    text = f"Source: {src_name(path)}\n\n{path.read_text(encoding='utf-8')}"
    await cognee.remember(text, dataset_name=dataset_name(tenant, kind))


def _folder_files(d: Path) -> list[Path]:
    return sorted(p for p in d.iterdir() if p.is_file() and not p.name.startswith("."))


async def load(tenant: str, data_dir: Path | None = None) -> list[str]:
    """Remember every .md / .txt file in the company's folder. checkpoint_*.md go to the tenant's checkpoints
    dataset, everything else to its docs dataset. Returns the file names loaded."""
    data_dir = data_dir or tenant_data_dir(tenant)
    paths = [p for p in _folder_files(data_dir) if p.suffix.lower() in SUPPORTED]
    for p in paths:
        await _remember_file(tenant, p)
    _record(tenant, paths)
    return [p.name for p in paths]


async def sync_status(tenant: str) -> list[dict]:
    """Per file in the company's folder: new (not in Cognee yet), synced, changed (edited after loading) or unsupported."""
    d = tenant_data_dir(tenant)
    loaded = {m["source"] for m in await list_memories(tenant)}
    st = _state().get(tenant, {})
    rows = []
    for p in _folder_files(d):
        n = src_name(p)
        if p.suffix.lower() not in SUPPORTED:
            state = "unsupported"
        elif n not in loaded:
            state = "new"
        elif n in st and st[n] != _file_hash(p):
            state = "changed"
        else:
            state = "synced"
        rows.append({"name": p.name, "state": state, "kb": round(p.stat().st_size / 1024, 1)})
    return rows


async def sync(tenant: str, rebuild: bool = False) -> dict:
    """Pull files from the company's folder into Cognee. Default: only NEW files (nothing is duplicated).
    Edited files are reported as `changed` (Cognee cannot replace one record yet: use rebuild).
    rebuild=True forgets the company's memory (including notes saved in the app) and reloads the folder."""
    d = tenant_data_dir(tenant)
    if rebuild:
        await forget(tenant)
        names = await load(tenant)
        _record(tenant, [p for p in _folder_files(d) if p.suffix.lower() in SUPPORTED], reset=True)
        return {"rebuilt": True, "loaded": names, "added": names, "changed": [], "unsupported": [], "unchanged": 0}
    rows = await sync_status(tenant)
    paths = {src_name(p): p for p in _folder_files(d)}
    added = [r["name"] for r in rows if r["state"] == "new"]
    for r in rows:
        if r["state"] == "new":
            await _remember_file(tenant, paths[src_name(Path(r["name"]))])
    _record(tenant, [p for n, p in paths.items() if p.suffix.lower() in SUPPORTED and (n not in _state().get(tenant, {}) or Path(p).name in added)])
    return {"rebuilt": False, "added": added, "changed": [r["name"] for r in rows if r["state"] == "changed"],
            "unsupported": [r["name"] for r in rows if r["state"] == "unsupported"], "unchanged": sum(r["state"] == "synced" for r in rows)}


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
