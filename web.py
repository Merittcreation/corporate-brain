"""Tiny local web page for Corporate Brain (standard library only, no extra dependencies).

  python web.py            then open http://127.0.0.1:8000

Pages: overview, ask, AI agents (roles), memory center (list + knowledge graph), action center (tickets),
goals, learning, development history, settings. UI lives in web_ui.html.
All answers come from Cognee via agent.py; this file holds no company rules or answers.
It only listens on 127.0.0.1.
"""
from __future__ import annotations

import asyncio
import json
import random
import re
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer

import access
import agent
import brain


class _Tenants:
    """Live view of the registered companies (built-in demos + companies added from the page)."""

    def __contains__(self, k):
        return k in brain.companies()

    def items(self):
        return brain.companies().items()

    def __iter__(self):
        return iter(brain.companies())


TENANTS = _Tenants()
LOOP = asyncio.new_event_loop()  # one loop for every request, so Cognee's connections are reused

UI_FILE = Path(__file__).parent / "web_ui.html"  # the page itself; read on every request so edits show on reload


def run_recall(text: str, tenant: str) -> dict:
    answer, sources = LOOP.run_until_complete(agent.answer_from_memory(tenant, text))
    return {"answer": answer, "sources": sources}


def run_relations(text: str, tenant: str) -> dict:
    rows, sources = LOOP.run_until_complete(agent.relations(tenant, text))
    return {"rows": [r.model_dump() for r in rows], "sources": sources}


def run_goals(text: str, tenant: str) -> dict:
    answer, sources = LOOP.run_until_complete(agent.goals(tenant, text))
    return {"answer": answer, "sources": sources}


def run_agent(text: str, tenant: str, role: str = "founder") -> dict:
    answer, sources = LOOP.run_until_complete(agent.agent_answer(tenant, role, text))
    return {"answer": answer, "sources": sources}


def run_why(text: str, tenant: str) -> dict:
    answer, ids = LOOP.run_until_complete(agent.why(tenant, text))
    return {"answer": answer, "checkpoint_ids": ids}


SESSION_ID = uuid.uuid4().hex[:8]  # changes every time the server starts
MAX_TEXT = 2000
PERSIST_FILE = agent.AUDIT_DIR / "persistence.json"
_GRAPH_CACHE: dict = {}


def run_ask(text: str, tenant: str) -> dict:
    decision, mem = LOOP.run_until_complete(agent.ask(tenant, text))
    decision_id = "D-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:4]
    ticket = ""
    if decision.decision in ("HOLD", "REVIEW"):
        ticket = agent.write_ticket(decision, text, mem["sources"], tenant)
    agent.audit("decision", tenant, decision_id=decision_id, situation=text, decision=decision.decision,
                reason=decision.reason, sources=mem["sources"], ticket=ticket, report=decision.model_dump())
    return {**decision.model_dump(), "decision_id": decision_id, "sources": mem["sources"], "ticket": ticket}


def run_action(text: str, tenant: str, body: dict) -> dict:
    action = body.get("action", "")
    reviewer = (body.get("reviewer") or "").strip()[:60]
    note = (body.get("note") or "").strip()[:300]
    if action == "create_ticket":  # manual ticket for a decision that did not create one
        rec = next((r for r in agent.read_audit(tenant) if r.get("decision_id") == body.get("decision_id")), None)
        if not rec:
            raise ValueError("decision not found for this company")
        d = agent.Decision(**rec["report"])
        d.ticket_title = d.ticket_title or f"Review: {rec['situation'][:60]}"
        ticket = agent.write_ticket(d, rec["situation"], rec["sources"], tenant)
        agent.audit("ticket_created", tenant, decision_id=rec["decision_id"], ticket=ticket, reviewer=reviewer or "(not given)")
        return {"ticket": ticket}
    if not reviewer:
        raise ValueError("enter the reviewer's name first: a human must own this action")
    t = agent.resolve_ticket(body.get("file", ""), action, reviewer, note, tenant)
    return {"status": t["status"], "resolution": t["resolution"]}


def run_save_feedback(text: str, tenant: str, body: dict) -> dict:
    import brain

    kind = body.get("kind", "observation")
    label = {"observation": "Observation (reported by staff, not verified)",
             "suggestion": "Suggested policy change (NOT approved)",
             "approved": "Approved knowledge (confirmed by management)"}.get(kind)
    if label is None:
        raise ValueError("unknown feedback kind")
    saved = LOOP.run_until_complete(brain.add_note(tenant, f"Status: {label}\n\n{text}", "feedback"))
    agent.audit("feedback_saved", tenant, source=saved, kind=kind, text=text[:200])
    return {"saved": saved, "kind": kind}


def list_companies() -> dict:
    out = []
    for slug, name in brain.companies().items():
        d = brain.tenant_data_dir(slug)
        try:
            rows = LOOP.run_until_complete(brain.sync_status(slug))
        except Exception as e:
            rows = []
            err = f"{type(e).__name__}: {e}"
        else:
            err = ""
        out.append({"slug": slug, "name": name, "folder": str(d.relative_to(brain.ROOT)), "abs_folder": str(d), "files": rows,
                    "builtin": slug in brain.BUILTIN_COMPANIES, "error": err})
    return {"items": out}


def run_company(text: str, tenant: str, body: dict) -> dict:
    c = brain.add_company(body.get("name", ""))
    agent.audit("company_added", c["slug"], name=c["name"], by=body.get("_user", ""))
    return c


def run_sync(text: str, tenant: str, body: dict) -> dict:
    target = body.get("company") or tenant
    if target not in brain.companies():
        raise ValueError("unknown company")
    r = LOOP.run_until_complete(brain.sync(target, rebuild=bool(body.get("rebuild"))))
    _GRAPH_CACHE.pop(target, None)
    agent.audit("folder_sync", target, rebuild=bool(body.get("rebuild")), added=r["added"], by=body.get("_user", ""))
    return r


def get_access() -> dict:
    d = access.load()
    return {**d, "pages": access.PAGES, "special": access.SPECIAL, "companies": brain.companies()}


def run_access(text: str, tenant: str, body: dict) -> dict:
    d = access.save(body.get("roles", {}), body.get("users", []))
    agent.audit("access_changed", tenant, by=body.get("_user", ""), users=len(d["users"]))
    return d


def run_remember(text: str, tenant: str, body: dict) -> dict:
    import brain

    saved = LOOP.run_until_complete(brain.add_note(tenant, text, body.get("mtype", "semantic")))
    agent.audit("memory_added", tenant, source=saved, mtype=body.get("mtype", "semantic"))
    return {"saved": saved}


def run_chat(text: str, tenant: str) -> dict:
    return LOOP.run_until_complete(agent.chat(tenant, text))


def run_customer(text: str, tenant: str) -> dict:
    return LOOP.run_until_complete(agent.customer360(tenant, text))


def run_summary(text: str, tenant: str) -> dict:
    return LOOP.run_until_complete(agent.exec_summary(tenant))


PENDING_FILE = agent.AUDIT_DIR / "persistence_pending.json"


def run_persistence(text: str, tenant: str) -> dict:
    """REAL restart test. Cognee's embedded graph database is single-process, so a second process cannot read
    while this server is open. So: store a note, restart THIS server process, and let the new process
    recall the note on startup (verify_pending). The result is only written after that recall ran."""
    import os
    import threading

    import brain

    phrase = "-".join(random.choice(["amber", "falcon", "harbor", "violet", "copper", "maple", "lantern", "river"]) for _ in range(2)) + f"-{random.randint(1000, 9999)}"
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    saved = LOOP.run_until_complete(brain.add_note(tenant, f"Persistence test note written at {stamp}. The vault phrase of this test is {phrase}.", "semantic"))
    agent.AUDIT_DIR.mkdir(exist_ok=True)
    PENDING_FILE.write_text(json.dumps({"phrase": phrase, "stamp": stamp, "tenant": tenant, "stored_as": saved, "old_session": SESSION_ID, "old_pid": os.getpid(), "t0": time.time()}), encoding="utf-8")
    agent.audit("persistence_test_started", tenant, stored_as=saved)

    def restart() -> None:
        time.sleep(1.5)  # let this HTTP response reach the browser first
        os.execv(sys.executable, [sys.executable] + sys.argv)

    threading.Thread(target=restart, daemon=True).start()
    return {"restarting": True, "old_session": SESSION_ID, "stored_as": saved, "stamp": stamp}


def verify_pending() -> None:
    """Runs at server start. If a persistence test is pending, recall the stored note in THIS fresh process."""
    import os

    if not PENDING_FILE.exists():
        return
    p = json.loads(PENDING_FILE.read_text(encoding="utf-8"))
    PENDING_FILE.unlink()
    q = f"What is the vault phrase of the persistence test note written at {p['stamp']}?"
    try:
        answer, sources = LOOP.run_until_complete(agent.answer_from_memory(p["tenant"], q))
    except (Exception, SystemExit) as e:
        answer, sources = f"recall failed: {type(e).__name__}: {e}", []
    ok = p["phrase"] in answer
    res = {"passed": ok, "tenant": p["tenant"], "stored_as": p["stored_as"], "old_session": p["old_session"], "new_session": SESSION_ID,
           "old_pid": p["old_pid"], "new_pid": os.getpid(), "seconds": round(time.time() - p["t0"], 1), "answer": answer[:600], "sources": sources,
           "time_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")}
    PERSIST_FILE.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    agent.audit("persistence_test", p["tenant"], passed=ok, stored_as=p["stored_as"], old_pid=p["old_pid"], new_pid=os.getpid())


def get_persistence() -> dict:
    last = json.loads(PERSIST_FILE.read_text(encoding="utf-8")) if PERSIST_FILE.exists() else None
    return {"session_id": SESSION_ID, "last_test": last}


def get_dashboard(tenant: str) -> dict:
    import brain

    mem = LOOP.run_until_complete(brain.list_memories(tenant))
    docs = [m for m in mem if not m["dataset"].endswith("checkpoints")]
    types: dict = {}
    for m in mem:
        for t in m["memory_type"].split("/"):
            types[t.strip()] = types.get(t.strip(), 0) + 1
    aud = agent.read_audit(tenant)
    tickets = agent.list_tickets(tenant)
    g = _GRAPH_CACHE.get(tenant)
    if g is None:
        try:
            gd = LOOP.run_until_complete(brain.graph(tenant))
            g = _GRAPH_CACHE[tenant] = {"nodes": len(gd["nodes"]), "edges": len(gd["edges"])}
        except Exception:
            g = {"nodes": None, "edges": None}
    decisions = [r for r in aud if r["event"] == "decision"]
    return {
        "memories": len(mem), "company_docs": len(docs), "build_history": len(mem) - len(docs), "types": types,
        "entities": g["nodes"], "connections": g["edges"],
        "decisions_recorded": len(decisions), "decision_memories": sum(1 for m in docs if "decision" in m["memory_type"].lower()),
        "open_tickets": sum(1 for t in tickets if t["status"] in ("open", "needs_human_review")),
        "tickets_total": len(tickets),
        "learning": [m["source"] for m in docs if m["source"].startswith("note_")],
        "goals": [{"title": m["title"], "source": m["source"]} for m in docs if "goal" in m["memory_type"].lower()],
        "recent_decisions": [{k: r.get(k) for k in ("time_utc", "decision", "situation", "reason", "decision_id", "ticket")} for r in decisions[-5:]][::-1],
        "activity": aud[-10:][::-1],
        "risks": [{"title": m["title"], "source": m["source"], "type": m["memory_type"]} for m in docs if any(x in m["memory_type"].lower() for x in ("mistake", "episodic"))],
    }


def get_checkpoints() -> dict:
    """Build history: the checkpoint excerpts remembered by Cognee (parsed) + the live `entire checkpoint list`."""
    items = []
    for p in sorted(agent.ROOT.glob("data/checkpoint_*.md")):
        text = p.read_text(encoding="utf-8")
        fields: dict = {}
        for line in text.splitlines():
            m = re.match(r"([A-Za-z][A-Za-z ]{2,24}):\s*(.+)", line)
            if m:
                fields.setdefault(m.group(1).strip().lower(), []).append(m.group(2).strip())
        cid = (fields.get("checkpoint id") or [p.stem.split("_")[-1]])[0]
        topic = (fields.get("topic") or [""])[0]
        cm = re.search(r'commit "(.+)"', topic)
        when = ""
        if cm:
            r = subprocess.run(["git", "log", "--all", "-1", "--format=%cI %h", "--fixed-strings", f"--grep={cm.group(1)}"], cwd=str(agent.ROOT), capture_output=True, text=True)
            when = r.stdout.strip()
        files = re.findall(r"[\w./-]+\.(?:py|ps1|md|txt|example)\b", " ".join(fields.get("what changed", []) + fields.get("also changed in this checkpoint", [])))
        items.append({
            "id": cid, "title": topic.split(" (commit")[0], "commit_title": cm.group(1) if cm else "", "when": when,
            "problem": " ".join(fields.get("what was tried", []) + fields.get("what went wrong", [])),
            "decision": " ".join(fields.get("decision", []) + fields.get("design detail", [])),
            "learned": " ".join(fields.get("what was learned", []) + fields.get("consequence", [])),
            "changed": " ".join(fields.get("what changed", [])), "files": sorted(set(files)), "source": p.name,
        })
    live = []
    try:
        r = subprocess.run(["entire", "checkpoint", "list"], cwd=str(agent.ROOT), capture_output=True, text=True, timeout=30, encoding="utf-8")
        for m in re.finditer(r"([0-9A-Z]{26})\s+\"(.*?)\"\s*\n\s+(\d\d-\d\d \d\d:\d\d) \((\w+)\) (.+)", r.stdout):
            live.append({"id": m.group(1), "prompt": m.group(2), "when": m.group(3), "commit": m.group(4), "message": m.group(5)})
    except (OSError, subprocess.SubprocessError):
        pass
    return {"remembered": items, "live": live}


def list_tickets(tenant: str) -> dict:
    return {"items": agent.list_tickets(tenant)}


def settings_info() -> dict:
    import brain

    return {
        "Demo companies": [f"{k} = {v}" for k, v in TENANTS.items()],
        "Datasets per company": "<tenant>_docs (company memory), <tenant>_checkpoints (build history)",
        "Document folders": [f"{t}: {brain.tenant_data_dir(t).relative_to(brain.ROOT)}" for t in TENANTS],
        "Memory types": ", ".join(brain.MEMORY_TYPES),
        "Agent roles": ", ".join(agent.AGENT_ROLES),
        "Server": "127.0.0.1:8000 (this computer only)",
    }


def run_feedback(text: str, tenant: str) -> dict:
    import brain

    return {"saved": LOOP.run_until_complete(brain.add_note(tenant, text, "feedback"))}


ANY_PAGE = {"dashboard", "ask", "memory", "knowledge", "customer", "graph", "goals", "learning", "decision", "dev", "action"}
GET_NEEDS = {"/api/memories": ANY_PAGE, "/api/graph": {"graph", "customer", "ask", "dashboard"}, "/api/dashboard": {"dashboard"},
             "/api/tickets": {"action", "dashboard", "decision"}, "/api/audit": {"action", "decision", "dashboard"},
             "/api/persistence": {"persistence", "dashboard"}, "/api/checkpoints": {"dev"}, "/api/settings": {"settings"},
             "/api/companies": {"companies", "settings"}, "/api/access": "open", "/api/status": "open"}
POST_NEEDS = {"/api/ask": {"decision"}, "/api/recall": {"ask", "learning"}, "/api/relations": {"customer", "graph"}, "/api/goals": {"goals"},
              "/api/feedback": {"learning"}, "/api/why": {"dev"}, "/api/chat": {"ask"}, "/api/customer": {"customer"}, "/api/summary": {"dashboard"},
              "/api/persistence": {"persistence"}, "/api/agent": {"agents"}, "/api/action": {"decision", "action"}, "/api/save_feedback": {"learning"},
              "/api/remember": {"memory"}, "/api/company": {"manage"}, "/api/sync": {"manage"}, "/api/access": {"manage"}}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, out: dict) -> None:
        self._send(200, json.dumps(out, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self) -> None:
        from urllib.parse import parse_qs, urlparse

        u = urlparse(self.path)
        tenant = parse_qs(u.query).get("tenant", ["demo"])[0]
        role = self.headers.get("X-Role", "viewer")
        need = GET_NEEDS.get(u.path, "open")
        if u.path.startswith("/api/") and need != "open" and not access.can(role, need):
            return self._json({"error": f"PermissionError: role '{role}' may not open this ({u.path})"})
        routes = {
            "/api/memories": lambda: {"items": LOOP.run_until_complete(__import__("brain").list_memories(tenant))},
            "/api/graph": lambda: LOOP.run_until_complete(__import__("brain").graph(tenant)),
            "/api/dashboard": lambda: get_dashboard(tenant),
            "/api/tickets": lambda: list_tickets(tenant),
            "/api/audit": lambda: {"items": agent.read_audit(tenant)[::-1][:100]},
            "/api/persistence": get_persistence,
            "/api/checkpoints": get_checkpoints,
            "/api/settings": settings_info,
            "/api/status": lambda: {"ok": True, "session_id": SESSION_ID},
            "/api/companies": list_companies,
            "/api/access": get_access,
        }
        if u.path in routes:
            try:
                if tenant not in TENANTS:
                    raise ValueError("unknown demo company")
                out = routes[u.path]()
            except Exception as e:
                out = {"error": f"{type(e).__name__}: {e}"}
            return self._json(out)
        if u.path in ("/", "/index.html"):
            self._send(200, UI_FILE.read_bytes(), "text/html; charset=utf-8")
        else:
            self._send(404, b"not found", "text/plain")

    def do_POST(self) -> None:
        handlers = {"/api/ask": run_ask, "/api/recall": run_recall, "/api/relations": run_relations,
                    "/api/goals": run_goals, "/api/feedback": run_feedback, "/api/why": run_why,
                    "/api/chat": run_chat, "/api/customer": run_customer, "/api/summary": run_summary,
                    "/api/persistence": run_persistence}
        extra = {"/api/agent": run_agent, "/api/action": run_action, "/api/save_feedback": run_save_feedback, "/api/remember": run_remember,
                 "/api/company": run_company, "/api/sync": run_sync, "/api/access": run_access}
        fn = handlers.get(self.path) or extra.get(self.path)
        if not fn:
            return self._send(404, b"not found", "text/plain")
        try:
            n = int(self.headers.get("Content-Length", 0))
            if n > 20000:
                raise ValueError("request too large")
            body = json.loads(self.rfile.read(n) or b"{}")
            text, tenant = str(body.get("text", "")).strip(), body.get("tenant", "demo")
            if tenant not in TENANTS:
                raise ValueError("unknown demo company")
            role = self.headers.get("X-Role", "viewer")
            body["_user"] = self.headers.get("X-User", "")[:40]
            if not access.can(role, POST_NEEDS.get(self.path)):
                raise PermissionError(f"role '{role}' may not do this ({self.path})")
            if self.path == "/api/action" and body.get("action") in ("approve", "reject") and not access.can(role, {"approve"}):
                raise PermissionError(f"role '{role}' may not approve or reject")
            if self.path == "/api/action" and not body.get("reviewer"):
                body["reviewer"] = body["_user"]
            if len(text) > MAX_TEXT:
                raise ValueError(f"text too long (max {MAX_TEXT} characters)")
            if not text and self.path not in ("/api/summary", "/api/persistence", "/api/action", "/api/company", "/api/sync", "/api/access"):
                raise ValueError("empty question")
            if fn is run_agent:
                out = fn(text, tenant, body.get("role", ""))
            elif fn in (run_action, run_save_feedback, run_remember, run_company, run_sync, run_access):
                out = fn(text, tenant, body)
            else:
                out = fn(text, tenant)
        except SystemExit as e:  # agent.py exits with a message when memory is empty
            out = {"error": str(e)}
        except Exception as e:  # shown to the local user; no secrets are in exception text we raise
            out = {"error": f"{type(e).__name__}: {e}"}
        self._json(out)

    def log_message(self, *args) -> None:  # keep the console quiet
        pass


def make_server() -> HTTPServer:
    for _ in range(40):  # after a self-restart the old process may still hold the port for a moment
        try:
            return HTTPServer(("127.0.0.1", 8000), Handler)
        except OSError:
            time.sleep(0.5)
    raise SystemExit("port 8000 is busy")


if __name__ == "__main__":
    print("Corporate Brain web page: http://127.0.0.1:8000  (Ctrl+C to stop)")
    verify_pending()  # finishes a persistence test started before a restart
    make_server().serve_forever()
