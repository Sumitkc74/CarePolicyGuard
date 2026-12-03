import shutil
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from main import app

ROOT = Path(__file__).resolve().parents[1]
client = TestClient(app)


def test_policies_endpoint_backward_compatible_list():
    res = client.get("/api/v1/policies")
    assert res.status_code == 200
    data = res.json()
    assert isinstance(data, list) and len(data) > 0
    first = data[0]
    for field in ("policy_id", "title", "category"):
        assert field in first


def test_load_policies_js_handles_empty_missing_null_malformed():
    js = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    body = js.split("async function loadPolicies()", 1)[1].split("\nasync function checkCmsSyncStatus", 1)[0]
    assert "Array.isArray(" in body
    assert 'select.tagName === "SELECT"' in body

    node = shutil.which("node")
    if node:
        script = (
            "const fs=require('fs'), vm=require('vm');"
            "const js=fs.readFileSync('app/static/js/app.js','utf8');"
            "const fn='async function loadPolicies()'+js.split('async function loadPolicies()',2)[1]"
            ".split('\\nasync function checkCmsSyncStatus',2)[0];"
            "async function run(payload, ok=true, tag='INPUT'){"
            "const sel={tagName:tag,value:'NCD-CCTA',innerHTML:'',children:[],options:[],"
            "appendChild(o){this.children.push(o);this.options.push(o);}};"
            "const ctx={cachedPoliciesList:[],"
            "document:{getElementById:(id)=>id==='policy-select'?sel:{textContent:''},createElement:()=>({})},"
            "fetch:async()=>({ok,json:async()=>{if(payload==='BAD_JSON')throw new Error('bad');return payload;}}),"
            "checkCmsSyncStatus:async()=>{},"
            "console:{error:(...a)=>{throw new Error(a[0]);},warn:()=>{}}};"
            "await vm.runInNewContext(fn+'; loadPolicies();', ctx);"
            "return {len:ctx.cachedPoliciesList.length,val:sel.value,opts:sel.children.length};}"
            "(async()=>{"
            "const n=await run([{policy_id:'NCD-CCTA',title:'CCTA',category:'Cardio'}]);"
            "if(n.len!==1||n.val!=='NCD-CCTA')throw new Error('normal input failed');"
            "const s=await run([{policy_id:'NCD-CCTA',title:'CCTA',category:'Cardio'}],true,'SELECT');"
            "if(s.len!==1||s.opts!==1)throw new Error('normal select failed');"
            "for(const p of [[],{},null,'BAD_JSON']){"
            "const r=await run(p,true,'SELECT');if(r.len!==0||r.opts!==1)throw new Error('degraded failed');}"
            "const f=await run(null,false,'SELECT');if(f.len!==0||f.opts!==1)throw new Error('http500 failed');"
            "})().catch(e=>{console.error(e);process.exit(1);});"
        )
        proc = subprocess.run([node, "-e", script], cwd=ROOT, capture_output=True, text=True, check=False)
        assert proc.returncode == 0, proc.stderr + proc.stdout
