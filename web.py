"""Tiny local web page for Corporate Brain (standard library only, no extra dependencies).

  python web.py            then open http://127.0.0.1:8000

Three forms: order check (agent.ask), company-memory questions (agent.answer_from_memory), build history (agent.why).
All answers come from Cognee via agent.py; this file holds no company rules or answers.
It only listens on 127.0.0.1.
"""
from __future__ import annotations

import asyncio
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

import agent

TENANT = "demo"
LOOP = asyncio.new_event_loop()  # one loop for every request, so Cognee's connections are reused

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Corporate Brain</title>
<style>
body{font-family:system-ui,sans-serif;max-width:760px;margin:2rem auto;padding:0 1rem;color:#1c1c1c}
h1{margin-bottom:.2rem}.sub{color:#666;margin-top:0}
section{border:1px solid #ddd;border-radius:8px;padding:1rem;margin:1.2rem 0}
textarea{width:100%;box-sizing:border-box;font:inherit;padding:.5rem}
button{margin-top:.5rem;padding:.5rem 1rem;font:inherit;cursor:pointer}
pre{white-space:pre-wrap;background:#f6f6f6;padding:.7rem;border-radius:6px}
.HOLD{color:#b00020;font-weight:700}.ALLOW{color:#0a7d2c;font-weight:700}
</style></head><body>
<h1>Corporate Brain</h1>
<p class="sub">Company memory in Cognee. Fictional data only.</p>
<section><h2>Order check</h2>
<textarea id="q1" rows="3">Order A-2001: buyer is Malee, prayer card reads Somsri. Send the photo?</textarea>
<button onclick="go('ask','q1','o1')">Ask</button><pre id="o1"></pre></section>
<section><h2>Ask company memory</h2>
<textarea id="q3" rows="2">What does Malee prefer, and what happened in her earlier order?</textarea>
<button onclick="go('recall','q3','o3')">Recall</button><pre id="o3"></pre></section>
<section><h2>How was this app built?</h2>
<textarea id="q2" rows="2">Why did we pin Cognee storage inside the project?</textarea>
<button onclick="go('why','q2','o2')">Why</button><pre id="o2"></pre></section>
<script>
async function go(kind,qid,oid){
  const o=document.getElementById(oid); o.textContent='Thinking... (can take 30-60 s)';
  try{
    const r=await fetch('/api/'+kind,{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({text:document.getElementById(qid).value})});
    const d=await r.json();
    if(d.error){o.textContent='Error: '+d.error;return;}
    if(kind==='ask'){
      o.innerHTML='';
      const h=document.createElement('div');h.className=d.decision;h.textContent=d.decision;o.appendChild(h);
      o.appendChild(document.createTextNode('\\n'+d.reason+'\\n\\nMemory sources: '+(d.sources.join(', ')||'(none)')+
        (d.ticket?'\\nReview ticket: '+d.ticket:'')));
    } else if(kind==='recall'){
      o.textContent=d.answer+'\\n\\nMemory sources: '+(d.sources.join(', ')||'(none)');
    } else {
      o.textContent=d.answer+'\\n\\nCheckpoint IDs: '+(d.checkpoint_ids.join(', ')||'(none)');
    }
  }catch(e){o.textContent='Error: '+e;}
}
</script></body></html>"""


def run_ask(text: str) -> dict:
    decision, mem = LOOP.run_until_complete(agent.ask(TENANT, text))
    ticket = agent.write_ticket(decision, text, mem["sources"]) if decision.decision == "HOLD" else ""
    return {"decision": decision.decision, "reason": decision.reason, "sources": mem["sources"], "ticket": ticket}


def run_recall(text: str) -> dict:
    answer, sources = LOOP.run_until_complete(agent.answer_from_memory(TENANT, text))
    return {"answer": answer, "sources": sources}


def run_why(text: str) -> dict:
    answer, ids = LOOP.run_until_complete(agent.why(TENANT, text))
    return {"answer": answer, "checkpoint_ids": ids}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/":
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        else:
            self._send(404, b"not found", "text/plain")

    def do_POST(self) -> None:
        handlers = {"/api/ask": run_ask, "/api/why": run_why, "/api/recall": run_recall}
        fn = handlers.get(self.path)
        if not fn:
            return self._send(404, b"not found", "text/plain")
        try:
            n = int(self.headers.get("Content-Length", 0))
            text = json.loads(self.rfile.read(n) or b"{}").get("text", "").strip()
            if not text:
                raise ValueError("empty question")
            out = fn(text)
        except SystemExit as e:  # agent.py exits with a message when memory is empty
            out = {"error": str(e)}
        except Exception as e:  # shown to the local user; no secrets are in exception text we raise
            out = {"error": f"{type(e).__name__}: {e}"}
        self._send(200, json.dumps(out, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def log_message(self, *args) -> None:  # keep the console quiet
        pass


if __name__ == "__main__":
    print("Corporate Brain web page: http://127.0.0.1:8000  (Ctrl+C to stop)")
    HTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
