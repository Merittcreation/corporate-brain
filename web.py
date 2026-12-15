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
table{table-layout:auto;border-collapse:collapse;width:100%;margin:.4rem 0}th,td{overflow-wrap:break-word;word-break:normal;font-size:.9rem;border:1px solid #ddd;padding:.3rem .5rem;text-align:left;vertical-align:top}th{background:#f0f0f0}table.kv th{width:9rem}h3{margin:.6rem 0 .2rem}.chip{display:inline-block;background:#e8eefc;color:#1e3a8a;border-radius:10px;padding:1px 8px;margin:1px 3px 1px 0;font-size:.8rem}.fileinfo{color:#666;font-size:.8rem}a{color:#1d4ed8}h4{margin:.8rem 0 .2rem}#o4{white-space:normal;background:none;padding:0}#o4 td:nth-child(2),#o4 th:nth-child(2){white-space:nowrap}#o4 td:nth-child(3){min-width:7rem}pre{white-space:pre-wrap;background:#f6f6f6;padding:.7rem;border-radius:6px}
.HOLD{color:#b00020;font-weight:700}.ALLOW{color:#0a7d2c;font-weight:700}
</style></head><body>
<h1>Corporate Brain</h1>
<p class="sub">Company memory in Cognee. Fictional data only.
Demo company: <select id="tenant" onchange="setTenant()">
<option value="demo">Prayer-card photo shop</option><option value="tours">Sabai Journeys (tour company)</option></select></p>
<section><h2>Memory browser <small>(everything stored in Cognee for this company)</small></h2>
<button onclick="loadMemories()">Refresh</button><div id="mem"></div></section>
<section><h2>Relationship dashboard <small>(knowledge graph Cognee built from the documents)</small></h2>
<div><input id="gsearch" placeholder="search an entity" oninput="drawGraph()">
<select id="gcat" onchange="drawGraph()"><option value="">all types</option></select>
<button onclick="loadGraph()">Reload graph</button> <span id="gstats"></span></div>
<svg id="gsvg" viewBox="0 0 900 560" style="width:100%;border:1px solid #ddd;border-radius:6px;background:#fafafa;margin-top:.5rem"></svg>
<div id="ginfo" style="margin-top:.5rem">Click an entity to see its description and connections.</div></section>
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
let G=null,POS={},SEL=null;
const PAL=['#2563eb','#dc2626','#16a34a','#d97706','#7c3aed','#0891b2','#be185d','#4d7c0f','#9333ea','#0f766e','#b45309','#475569'];
function colorOf(c){let h=0;for(const ch of c)h=(h*31+ch.charCodeAt(0))%PAL.length;return PAL[h];}
async function loadGraph(){
  const st=document.getElementById('gstats'); st.textContent='Loading graph...'; SEL=null;
  try{
    const r=await fetch('/api/graph?tenant='+document.getElementById('tenant').value);
    const d=await r.json(); if(d.error){st.textContent='Error: '+d.error;return;}
    G=d; const deg={}; G.edges.forEach(e=>{deg[e.source]=(deg[e.source]||0)+1;deg[e.target]=(deg[e.target]||0)+1;});
    G.nodes.forEach(n=>n.deg=deg[n.id]||0);
    const cats=[...new Set(G.nodes.map(n=>n.category))].sort(); const sel=document.getElementById('gcat');
    sel.innerHTML=''; const o=document.createElement('option'); o.value=''; o.textContent='all types'; sel.appendChild(o);
    cats.forEach(c=>{const x=document.createElement('option'); x.value=c; x.textContent=c+' ('+G.nodes.filter(n=>n.category===c).length+')'; sel.appendChild(x);});
    st.textContent=G.nodes.length+' entities, '+G.edges.length+' relationships';
    layout(); drawGraph();
  }catch(e){st.textContent='Error: '+e;}
}
function layout(){
  const N=G.nodes,idx={}; N.forEach((n,i)=>{idx[n.id]=i;const a=i*2.399,r=40+8*Math.sqrt(i);POS[n.id]={x:450+r*Math.cos(a),y:280+r*Math.sin(a)};});
  for(let it=0;it<300;it++){
    const f={}; N.forEach(n=>f[n.id]={x:0,y:0});
    for(let i=0;i<N.length;i++)for(let j=i+1;j<N.length;j++){
      const a=POS[N[i].id],b=POS[N[j].id]; let dx=a.x-b.x,dy=a.y-b.y,d2=dx*dx+dy*dy+0.01,d=Math.sqrt(d2),k=2200/d2;
      f[N[i].id].x+=k*dx/d;f[N[i].id].y+=k*dy/d;f[N[j].id].x-=k*dx/d;f[N[j].id].y-=k*dy/d;}
    G.edges.forEach(e=>{const a=POS[e.source],b=POS[e.target]; if(!a||!b)return; const dx=b.x-a.x,dy=b.y-a.y,d=Math.sqrt(dx*dx+dy*dy)+0.01,k=0.02*(d-55);
      f[e.source].x+=k*dx/d;f[e.source].y+=k*dy/d;f[e.target].x-=k*dx/d;f[e.target].y-=k*dy/d;});
    N.forEach(n=>{const p=POS[n.id];f[n.id].x+=(450-p.x)*0.004;f[n.id].y+=(280-p.y)*0.004;
      p.x=Math.max(20,Math.min(880,p.x+Math.max(-8,Math.min(8,f[n.id].x))));p.y=Math.max(20,Math.min(540,p.y+Math.max(-8,Math.min(8,f[n.id].y))));});
  }
}
function drawGraph(){
  if(!G)return; const svg=document.getElementById('gsvg'); svg.innerHTML='';
  const cat=document.getElementById('gcat').value, q=document.getElementById('gsearch').value.trim().toLowerCase(), NS='http://www.w3.org/2000/svg';
  const vis=new Set(G.nodes.filter(n=>!cat||n.category===cat).map(n=>n.id));
  const nb=new Set(); if(SEL){nb.add(SEL);G.edges.forEach(e=>{if(e.source===SEL)nb.add(e.target);if(e.target===SEL)nb.add(e.source);});}
  G.edges.forEach(e=>{if(!vis.has(e.source)||!vis.has(e.target))return; const a=POS[e.source],b=POS[e.target];
    const l=document.createElementNS(NS,'line'); l.setAttribute('x1',a.x);l.setAttribute('y1',a.y);l.setAttribute('x2',b.x);l.setAttribute('y2',b.y);
    const on=SEL&&(e.source===SEL||e.target===SEL); l.setAttribute('stroke',on?'#111':'#94a3b8'); l.setAttribute('stroke-width',on?2:1); l.setAttribute('opacity',SEL&&!on?0.1:0.5);
    const t=document.createElementNS(NS,'title'); t.textContent=e.label; l.appendChild(t); svg.appendChild(l);});
  G.nodes.forEach(n=>{if(!vis.has(n.id))return; const p=POS[n.id], hit=q&&n.name.toLowerCase().includes(q);
    const g=document.createElementNS(NS,'g'); g.style.cursor='pointer'; g.onclick=()=>{SEL=n.id;drawGraph();showInfo(n);};
    const c=document.createElementNS(NS,'circle'); c.setAttribute('cx',p.x);c.setAttribute('cy',p.y);c.setAttribute('r',4+Math.min(n.deg,12));
    c.setAttribute('fill',colorOf(n.category)); c.setAttribute('stroke',hit||n.id===SEL?'#000':'#fff'); c.setAttribute('stroke-width',hit||n.id===SEL?3:1);
    c.setAttribute('opacity',SEL&&!nb.has(n.id)?0.2:1); g.appendChild(c);
    if(hit||n.id===SEL||nb.has(n.id)&&SEL||n.deg>=5){const tx=document.createElementNS(NS,'text'); tx.setAttribute('x',p.x+7+Math.min(n.deg,12));tx.setAttribute('y',p.y+4);tx.setAttribute('font-size','11');tx.setAttribute('fill','#111'); tx.textContent=n.name.slice(0,28); g.appendChild(tx);}
    const t=document.createElementNS(NS,'title'); t.textContent=n.name+' ('+n.category+')'; g.appendChild(t); svg.appendChild(g);});
}
function showInfo(n){
  const box=document.getElementById('ginfo'); box.innerHTML=''; const by={}; G.nodes.forEach(x=>by[x.id]=x);
  const el=(tag,txt,parent)=>{const e=document.createElement(tag); if(txt!==undefined)e.textContent=txt; if(parent)parent.appendChild(e); return e;};
  el('h3',n.name,box);
  const meta=el('table',undefined,box); meta.className='kv';
  [['Type',n.category],['Dataset',n.dataset],['Connections',n.deg],['Description',n.description||'(none)']].forEach(([k,v])=>{const r=el('tr',undefined,meta); el('th',k,r); el('td',v,r);});
  const out=G.edges.filter(e=>e.source===n.id), inc=G.edges.filter(e=>e.target===n.id);
  const block=(title,rows,srcKey,arrow)=>{
    el('h4',title+' ('+rows.length+')',box); if(!rows.length){el('p','none',box);return;}
    const t=el('table',undefined,box); t.className='rel'; const hr=el('tr',undefined,t);
    ['Relationship','Entity','Type'].forEach(h=>el('th',h,hr));
    rows.slice().sort((a,b)=>a.label.localeCompare(b.label)).forEach(e=>{const o=by[e[srcKey]]; const r=el('tr',undefined,t);
      el('td',arrow+' '+e.label,r); el('td',o.name,r); el('td',o.category,r);});
  };
  block('This entity does something to others (outgoing)',out,'target','->');
  block('Others do something to this entity (incoming)',inc,'source','<-');
}
async function loadMemories(){
  const m=document.getElementById('mem'); m.textContent='Loading...';
  const el=(tag,txt,parent)=>{const e=document.createElement(tag); if(txt!==undefined)e.textContent=txt; if(parent)parent.appendChild(e); return e;};
  try{
    const r=await fetch('/api/memories?tenant='+document.getElementById('tenant').value);
    const d=await r.json(); if(d.error){m.textContent='Error: '+d.error;return;}
    m.innerHTML='';
    el('h3',d.items.length+' items stored',m);
    const counts={}; d.items.forEach(i=>{i.memory_type.split('/').forEach(t=>{t=t.trim();counts[t]=(counts[t]||0)+1;});});
    const ct=el('table',undefined,m); ct.className='kv'; const hr=el('tr',undefined,ct); el('th','Memory type',hr); el('th','Items',hr);
    Object.entries(counts).sort((a,b)=>b[1]-a[1]).forEach(([k,v])=>{const r=el('tr',undefined,ct); el('td',k,r); el('td',v,r);});
    el('h3','All items (click a row to read it)',m);
    const t=el('table',undefined,m); t.className='items'; const h=el('tr',undefined,t);
    ['Name (click to read)','Memory type','Group'].forEach(x=>el('th',x,h));
    const clean=s=>s.replace(/ [(]commit.*$/,'').replace(/ [(](SAMPLE DATA|fictional).*$/,'').replace(/^why /,'Why ').trim();
    d.items.forEach(i=>{
      const r=el('tr',undefined,t); const nm=el('td',undefined,r);
      const a=el('a',clean(i.title)||i.source,nm); a.href='#'; a.style.fontWeight='600';
      const tc=el('td',undefined,r); i.memory_type.split('/').forEach(x=>{const c=el('span',x.replace(' Memory','').trim(),tc); c.className='chip';});
      el('td',i.dataset.endsWith('checkpoints')?'Build history':'Company docs',r);
      const tr=el('tr',undefined,t); tr.style.display='none'; const td=el('td',undefined,tr); td.colSpan=3;
      el('div','File: '+i.source+'  |  dataset: '+i.dataset+'  |  '+i.chars+' characters',td).className='fileinfo'; el('pre',i.text,td);
      a.onclick=(ev)=>{ev.preventDefault();tr.style.display=tr.style.display==='none'?'table-row':'none';};});
  }catch(e){m.textContent='Error: '+e;}
}
function setTenant(){
  loadMemories(); loadGraph();
  const t=document.getElementById('tenant').value;
  for(const k in SAMPLES[t]) document.getElementById(k).value=SAMPLES[t][k];
  document.querySelectorAll('section pre[id]').forEach(p=>p.textContent='');
}
window.addEventListener('load',()=>{loadMemories();loadGraph();});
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
    } else if(kind==='relations'){
      o.innerHTML=''; const sub=document.createElement('b'); sub.textContent=d.rows.length+' connections for '+document.getElementById(qid).value; o.appendChild(sub);
      if(d.rows.length){const t=document.createElement('table'); const hr=document.createElement('tr');
        ['Connected to','Type','Relationship','What memory says'].forEach(h=>{const x=document.createElement('th');x.textContent=h;hr.appendChild(x);}); t.appendChild(hr);
        d.rows.forEach(r=>{const tr=document.createElement('tr'); [r.entity,r.kind,r.relationship,r.detail].forEach(v=>{const td=document.createElement('td');td.textContent=v;tr.appendChild(td);}); t.appendChild(tr);}); o.appendChild(t);}
      const s=document.createElement('div'); s.className='fileinfo'; s.textContent='Memory sources: '+(d.sources.join(', ')||'(none)'); o.appendChild(s);
    } else if(kind==='recall'||kind==='goals'){
      o.textContent=d.answer+'\\n\\nMemory sources: '+(d.sources.join(', ')||'(none)');
    }
  }catch(e){o.textContent=(String(e).includes('fetch')?'Cannot reach the local server - is web.py still running? Start it again with: python web.py':'Error: '+e);}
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
    rows, sources = LOOP.run_until_complete(agent.relations(tenant, text))
    return {"rows": [r.model_dump() for r in rows], "sources": sources}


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
        if self.path.startswith("/api/graph"):
            from urllib.parse import parse_qs, urlparse

            tenant = parse_qs(urlparse(self.path).query).get("tenant", ["demo"])[0]
            try:
                if tenant not in TENANTS:
                    raise ValueError("unknown demo company")
                import brain

                out = LOOP.run_until_complete(brain.graph(tenant))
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
