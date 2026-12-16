from __future__ import annotations

import json
import os
import tempfile
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from urllib.error import URLError

from workflow import record_decision, run_workflow, state_as_dict

DB = Path(os.environ.get("DESKFLOW_DB", Path(tempfile.gettempdir()) / "deskflow-decisions.sqlite3"))
PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Deskflow Agent</title>
<style>
:root{color-scheme:dark;--bg:#11141b;--panel:#1b202b;--line:#343c4b;--text:#edf1f8;--muted:#9ba6b8;--mint:#9ae6b4;--gold:#ffcf70}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 92% 0,#26322d 0,transparent 42%),var(--bg);color:var(--text);font:16px/1.5 system-ui,sans-serif}
main{max-width:980px;margin:6vh auto;padding:24px}.tag{color:var(--mint);letter-spacing:.14em;text-transform:uppercase;font-size:12px;font-weight:700}h1{font-size:clamp(38px,6vw,60px);line-height:1.04;margin:12px 0}p{color:var(--muted)}
.grid{display:grid;grid-template-columns:1fr .8fr;gap:18px;margin-top:24px}.card{background:#1b202bdd;border:1px solid var(--line);border-radius:18px;padding:22px}textarea{width:100%;height:180px;background:#111720;color:var(--text);border:1px solid var(--line);border-radius:10px;padding:14px;font:inherit;resize:vertical}
button,select{border:0;border-radius:9px;padding:12px 15px;font-weight:700;cursor:pointer}button{background:var(--mint);color:#102018}button.secondary{background:#303846;color:var(--text)}.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:14px}
.sample{display:block;color:var(--mint);cursor:pointer;margin:8px 0;font-size:14px}.step{border-left:2px solid var(--mint);padding:3px 0 14px 14px;margin-left:4px}.step b{display:block}.draft{white-space:pre-wrap;background:#111720;padding:14px;border-radius:10px;color:#e4ecf7}.warn{color:var(--gold)}.hidden{display:none}@media(max-width:720px){.grid{grid-template-columns:1fr}}
</style></head><body><main><div class="tag">Human-in-the-loop · local workflow · no outbound actions</div><h1>Make the next step<br>clear.</h1><p>A transparent support triage workflow. Deterministic controls decide priority; a local model is optional. Nothing gets sent without a human decision.</p>
<div class="grid"><section class="card"><label for="request">Fictional support request</label><textarea id="request" placeholder="Paste or type a fictional request…"></textarea>
<div class="row"><label><input id="local" type="checkbox"> Use local Ollama to summarize</label><button id="run">Run workflow</button></div>
<p>Try a sample:</p><span class="sample" data-value="Urgent: our team cannot access the service after login started failing.">Technical outage</span><span class="sample" data-value="I was charged twice for my monthly subscription and need a refund.">Billing question</span><span class="sample" data-value="My password is hunter2, please help me log in.">Sensitive content check</span></section>
<section class="card"><div class="tag">Workflow graph</div><div id="steps"><p>Run a request to see each step.</p></div><div id="outcome" class="hidden"><p id="summary"></p><div id="flags" class="warn"></div><h3>Draft — not sent</h3><div id="draft" class="draft"></div><div class="row"><button id="approve">Approve</button><button id="reject" class="secondary">Reject</button></div><p id="decision"></p></div></section></div></main>
<script>
let lastId=null;document.querySelectorAll('.sample').forEach(x=>x.onclick=()=>document.querySelector('#request').value=x.dataset.value);
document.querySelector('#run').onclick=async()=>{const btn=document.querySelector('#run');btn.disabled=true;document.querySelector('#steps').textContent='Running…';document.querySelector('#outcome').classList.add('hidden');
try{const r=await fetch('/api/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({request:document.querySelector('#request').value,ollama:document.querySelector('#local').checked})});const d=await r.json();if(!r.ok)throw Error(d.error);lastId=d.id;
const steps=document.querySelector('#steps');steps.replaceChildren();d.steps.forEach(s=>{const el=document.createElement('div');el.className='step';const b=document.createElement('b');b.textContent=s.step;const p=document.createElement('span');p.textContent=s.result;el.append(b,p);steps.append(el)});
document.querySelector('#summary').textContent='Summary: '+d.summary;document.querySelector('#flags').textContent=d.flags.length?'Flags: '+d.flags.join(', '):'No rule flags';document.querySelector('#draft').textContent=d.draft;document.querySelector('#decision').textContent='';document.querySelector('#outcome').classList.remove('hidden');
}catch(e){document.querySelector('#steps').textContent=e.message}finally{btn.disabled=false}};
async function decide(decision){const r=await fetch('/api/decision',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:lastId,decision})});const d=await r.json();document.querySelector('#decision').textContent=r.ok?'Human decision recorded: '+d.decision:d.error}
document.querySelector('#approve').onclick=()=>decide('approved');document.querySelector('#reject').onclick=()=>decide('rejected');
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def reply(self, status: int, value: dict | str, content_type: str = "application/json") -> None:
        body = value.encode() if isinstance(value, str) else json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if urlparse(self.path).path != "/":
            self.send_error(404)
            return
        self.reply(200, PAGE, "text/html")

    def do_POST(self) -> None:
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
            if urlparse(self.path).path == "/api/run":
                state = run_workflow(str(data.get("request", "")), bool(data.get("ollama", False)))
                state_id = uuid.uuid4().hex
                self.server.states[state_id] = state
                result = state_as_dict(state)
                result["id"] = state_id
                self.reply(200, result)
            elif urlparse(self.path).path == "/api/decision":
                state = self.server.states.get(str(data.get("id", "")))
                if state is None:
                    self.reply(404, {"error": "Workflow expired; run it again before recording a decision."})
                    return
                decision = str(data.get("decision", ""))
                record_decision(DB, state, decision)
                self.reply(200, {"decision": decision})
            else:
                self.send_error(404)
        except (ValueError, json.JSONDecodeError) as exc:
            self.reply(400, {"error": str(exc)})
        except (URLError, TimeoutError, KeyError) as exc:
            self.reply(502, {"error": f"Local workflow failed: {exc}"})

    def log_message(self, fmt: str, *args: object) -> None:
        print("%s - %s" % (self.address_string(), fmt % args))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8002"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.states = {}
    print(f"Deskflow Agent listening at http://127.0.0.1:{port}")
    server.serve_forever()
