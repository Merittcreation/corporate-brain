"""Tiny local web page for Corporate Brain (standard library only, no extra dependencies).

  python web.py            then open http://127.0.0.1:8000

Forms: order check (ask), company-memory questions (recall), relationship / feedback / goal memory.
All answers come from Cognee via agent.py; this file holds no company rules or answers.
It only listens on 127.0.0.1.
"""
from __future__ import annotations

import asyncio
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

import agent

TENANTS = {"demo": "Prayer-card photo shop", "tours": "Sabai Journeys (tour company)"}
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
<p class="sub">Company memory in Cognee. Fictional data only.
Demo company: <select id="tenant" onchange="setTenant()">
<option value="demo">Prayer-card photo shop</option><option value="tours">Sabai Journeys (tour company)</option></select></p>
<section><h2>Memory browser <small>(everything stored in Cognee for this company)</small></h2>
<button onclick="loadMemories()">Refresh</button><div id="mem"></div></section>
<section><h2>Order check</h2>
<textarea id="q1" rows="3">Order A-2001: buyer is Malee, prayer card reads Somsri. Send the photo?</textarea>
<button onclick="go('ask','q1','o1')">Ask</button><pre id="o1"></pre></section>
<section><h2>Ask company memory</h2>
<textarea id="q3" rows="2">What does Malee prefer, and what happened in her earlier order?</textarea>
<button onclick="go('recall','q3','o3')">Recall</button><pre id="o3"></pre></section>
<section><h2>Relationship memory</h2>
<textarea id="q4" rows="1">Malee</textarea>
<button onclick="go('relations','q4','o4')">Show connections</button><pre id="o4"></pre></section>
<section><h2>Feedback memory</h2>
<textarea id="q5" rows="2">Correction: customers who are told the reason for a hold prefer a message within one hour.</textarea>
<button onclick="go('feedback','q5','o5')">Save feedback</button><pre id="o5"></pre></section>
<section><h2>Goal memory</h2>
<textarea id="q6" rows="1">December</textarea>
<button onclick="go('goals','q6','o6')">Show goals</button><pre id="o6"></pre></section>
<script>
const SAMPLES={
 demo:{q1:'Order A-2001: buyer is Malee, prayer card reads Somsri. Send the photo?',q3:'What does Malee prefer, and what happened in her earlier order?',q4:'Malee',q5:'Correction: customers who are told the reason for a hold prefer a message within one hour.',q6:'December'},
 tours:{q1:'Booking B-3002: traveller name is Nattaya, passport scan reads Nattayaporn Wong. Issue the flight ticket?',q3:'I am replacing Ploy. What should I know about group bookings and suppliers?',q4:'Nattaya',q5:'Correction: send the final itinerary 7 days before departure, not 3.',q6:'Q1 2027'}};
async function loadMemories(){
  const m=document.getElementById('mem'); m.textContent='Loading...';
  try{
    const r=await fetch('/api/memories?tenant='+document.getElementById('tenant').value);
    const d=await r.json(); if(d.error){m.textContent='Error: '+d.error;return;}
    m.innerHTML='';
    const counts={}; d.items.forEach(i=>{i.memory_type.split('/').forEach(t=>{t=t.trim();counts[t]=(counts[t]||0)+1;});});
    const s=document.createElement('p'); s.textContent=d.items.length+' items. By type: '+(Object.entries(counts).map(([k,v])=>k+' '+v).join(', ')||'none (run load)'); m.appendChild(s);
    d.items.forEach(i=>{
      const det=document.createElement('details'); const sm=document.createElement('summary');
      sm.textContent=i.source+'  |  '+i.memory_type+'  |  '+(i.title||'')+'  ['+i.dataset+']'; det.appendChild(sm);
      const pre=document.createElement('pre'); pre.textContent=i.text; det.appendChild(pre); m.appendChild(det);});
  }catch(e){m.textContent='Error: '+e;}
}
function setTenant(){
  loadMemories();
  const t=document.getElementById('tenant').value;
  for(const k in SAMPLES[t]) document.getElementById(k).value=SAMPLES[t][k];
  document.querySelectorAll('section pre[id]').forEach(p=>p.textContent='');
}
window.addEventListener('load',loadMemories);
async function go(kind,qid,oid){
  const o=document.getElementById(oid); o.textContent='Thinking... (can take 30-60 s)';
  try{
    const r=await fetch('/api/'+kind,{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({text:document.getElementById(qid).value,tenant:document.getElementById('tenant').value})});
    const d=await r.json();
    if(d.error){o.textContent='Error: '+d.error;return;}
    if(kind==='ask'){
      o.innerHTML='';
      const h=document.createElement('div');h.className=d.decision;h.textContent=d.decision;o.appendChild(h);
      o.appendChild(document.createTextNode('\\n'+d.reason+'\\n\\nMemory sources: '+(d.sources.join(', ')||'(none)')+
        (d.ticket?'\\nReview ticket: '+d.ticket:'')));
    } else if(kind==='feedback'){
      o.textContent='Saved to memory as '+d.saved+'. Ask the Recall box about it.';
    } else if(kind==='recall'||kind==='relations'||kind==='goals'){
      o.textContent=d.answer+'\\n\\nMemory sources: '+(d.sources.join(', ')||'(none)');
    }
  }catch(e){o.textContent='Error: '+e;}
}
</script></body></html>"""


def run_ask(text: str, tenant: str) -> dict:
    decision, mem = LOOP.run_until_complete(agent.ask(tenant, text))
    ticket = agent.write_ticket(decision, text, mem["sources"]) if decision.decision == "HOLD" else ""
    return {"decision": decision.decision, "reason": decision.reason, "sources": mem["sources"], "ticket": ticket}


def run_recall(text: str, tenant: str) -> dict:
    answer, sources = LOOP.run_until_complete(agent.answer_from_memory(tenant, text))
    return {"answer": answer, "sources": sources}


def run_relations(text: str, tenant: str) -> dict:
    answer, sources = LOOP.run_until_complete(agent.relations(tenant, text))
    return {"answer": answer, "sources": sources}


def run_goals(text: str, tenant: str) -> dict:
    answer, sources = LOOP.run_until_complete(agent.goals(tenant, text))
    return {"answer": answer, "sources": sources}


def run_feedback(text: str, tenant: str) -> dict:
    import brain

    return {"saved": LOOP.run_until_complete(brain.add_note(tenant, text, "feedback"))}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path.startswith("/api/memories"):
            from urllib.parse import parse_qs, urlparse

            tenant = parse_qs(urlparse(self.path).query).get("tenant", ["demo"])[0]
            try:
                if tenant not in TENANTS:
                    raise ValueError("unknown demo company")
                import brain

                out = {"items": LOOP.run_until_complete(brain.list_memories(tenant))}
            except Exception as e:
                out = {"error": f"{type(e).__name__}: {e}"}
            return self._send(200, json.dumps(out, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
        if self.path == "/":
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        else:
            self._send(404, b"not found", "text/plain")

    def do_POST(self) -> None:
        handlers = {"/api/ask": run_ask, "/api/recall": run_recall, "/api/relations": run_relations,
                    "/api/goals": run_goals, "/api/feedback": run_feedback}
        fn = handlers.get(self.path)
        if not fn:
            return self._send(404, b"not found", "text/plain")
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
            text, tenant = body.get("text", "").strip(), body.get("tenant", "demo")
            if not text:
                raise ValueError("empty question")
            if tenant not in TENANTS:
                raise ValueError("unknown demo company")
            out = fn(text, tenant)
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
