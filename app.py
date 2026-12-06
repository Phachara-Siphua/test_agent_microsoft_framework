"""เว็บแอปง่าย ๆ: ลากเล่มโครงงาน (.docx/.pdf) มาวาง แล้วให้ตรวจ
ไม่ต้องติดตั้งไลบรารีเพิ่ม (ใช้ http.server มาตรฐาน)
เปิดที่ http://localhost:8000
"""
import json
import os
import queue
import re
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import checker

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
OUTPUT_DIR = Path(os.environ.get("OUTPUT_DIR", "/output"))
PORT = int(os.environ.get("PORT", "8000"))
MAX_UPLOAD = 60 * 1024 * 1024
DEFAULT_VISION = int(os.environ.get("MAX_VISION_PAGES", "0"))

JOBS: dict = {}
QUEUE: "queue.Queue[str]" = queue.Queue()


def worker() -> None:
    """ทำทีละงาน (โมเดลโลคัลแรงไม่พอรันหลายงานพร้อมกัน)"""
    while True:
        job = JOBS[QUEUE.get()]
        job["status"] = "running"
        log = lambda m: job["log"].append(f"[{time.strftime('%H:%M:%S')}] {m}")
        log("เริ่มตรวจ")
        try:
            job["result"] = checker.run_check(
                Path(job["file"]), OUTPUT_DIR / job["id"],
                use_agent=job["use_agent"], vision_pages=job["vision"], log=log,
            )
            job["status"] = "done"
            log("เสร็จแล้ว")
        except Exception as e:
            job["status"], job["error"] = "error", f"{type(e).__name__}: {e}"
            log(f"ผิดพลาด: {job['error'][:300]}")


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else (
            body.encode("utf-8") if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode("utf-8"))
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if path == "/api/config":
            return self._send(200, {"provider": checker.PROVIDER,
                                    "tool_model": os.environ.get("TOOL_MODEL") or os.environ.get("OPENAI_MODEL"),
                                    "vision_default": DEFAULT_VISION})
        m = re.fullmatch(r"/api/jobs/([0-9a-f]{12})", path)
        if m:
            job = JOBS.get(m.group(1))
            return self._send(200, job) if job else self._send(404, {"error": "ไม่พบงาน"})
        m = re.fullmatch(r"/files/([0-9a-f]{12})/pages/(page_\d{3}\.png)", path)
        if m:
            f = OUTPUT_DIR / m.group(1) / "pages" / m.group(2)
            return self._send(200, f.read_bytes(), "image/png") if f.exists() else self._send(404, {"error": "ไม่พบภาพ"})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        url = urlparse(self.path)
        if url.path != "/api/upload":
            return self._send(404, {"error": "not found"})
        q = parse_qs(url.query)
        name = unquote(q.get("name", ["thesis"])[0])
        ext = Path(name).suffix.lower()
        if ext not in (".docx", ".pdf"):
            return self._send(400, {"error": "รองรับเฉพาะไฟล์ .docx และ .pdf"})
        size = int(self.headers.get("Content-Length", "0"))
        if size <= 0 or size > MAX_UPLOAD:
            return self._send(400, {"error": f"ขนาดไฟล์ต้องไม่เกิน {MAX_UPLOAD // 1024 // 1024} MB"})
        job_id = uuid.uuid4().hex[:12]
        folder = DATA_DIR / "uploads" / job_id
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"thesis{ext}"  # ตั้งชื่อใหม่ กันปัญหาชื่อไฟล์แปลก ๆ
        remaining = size
        with open(dest, "wb") as f:
            while remaining > 0:
                chunk = self.rfile.read(min(1 << 20, remaining))
                if not chunk:
                    break
                f.write(chunk)
                remaining -= len(chunk)
        vision = int(q.get("vision", ["0"])[0] or 0)
        JOBS[job_id] = {
            "id": job_id, "name": name, "file": str(dest), "status": "queued", "log": [],
            "use_agent": q.get("agent", ["1"])[0] == "1", "vision": vision,
            "result": None, "error": None, "created": time.time(),
        }
        QUEUE.put(job_id)
        self._send(200, {"id": job_id})

    def log_message(self, *a):  # เงียบ log ของ http.server
        pass


PAGE = r"""<!doctype html>
<html lang="th"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ตรวจเล่มโครงงาน</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--fg:#1d2330;--mut:#667085;--bd:#dfe3ea;--ac:#2f6fed;--bad:#d92d20;--good:#12805c}
@media(prefers-color-scheme:dark){:root{--bg:#14171d;--card:#1d222b;--fg:#e8ebf0;--mut:#9aa3b2;--bd:#2d3440;--ac:#6b9bff;--bad:#ff6b5e;--good:#45c79a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 system-ui,"Noto Sans Thai",sans-serif}
main{max-width:980px;margin:0 auto;padding:24px 16px 64px}h1{margin:0 0 4px;font-size:26px}
.sub{color:var(--mut);margin:0 0 20px}
.card{background:var(--card);border:1px solid var(--bd);border-radius:12px;padding:16px;margin-bottom:16px}
#drop{border:2px dashed var(--bd);border-radius:12px;padding:40px 16px;text-align:center;cursor:pointer;background:var(--card)}
#drop.over{border-color:var(--ac);background:color-mix(in srgb,var(--ac) 8%,var(--card))}
#drop b{font-size:18px}.opts{display:flex;gap:20px;flex-wrap:wrap;margin:14px 0 0;color:var(--mut);font-size:14px}
.opts label{display:flex;align-items:center;gap:6px}input[type=number]{width:60px}
pre{white-space:pre-wrap;word-break:break-word;margin:0;font:14px/1.6 ui-monospace,Consolas,monospace}
#log{max-height:150px;overflow:auto;color:var(--mut)}
.badge{display:inline-block;padding:2px 10px;border-radius:99px;font-size:13px;border:1px solid var(--bd)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
.grid figure{margin:0;position:relative}.grid img{width:100%;border:1px solid var(--bd);border-radius:6px;cursor:zoom-in;display:block}
.grid figure.ov img{border:2px solid var(--bad)}.grid figcaption{font-size:13px;color:var(--mut);text-align:center}
.grid .tag{position:absolute;top:6px;right:6px;background:var(--bad);color:#fff;font-size:12px;padding:1px 7px;border-radius:99px}
#modal{display:none;position:fixed;inset:0;background:rgba(0,0,0,.8);z-index:9;overflow:auto;padding:20px;cursor:zoom-out}
#modal img{display:block;margin:0 auto;max-width:min(900px,100%)}
details{margin-top:8px}summary{cursor:pointer;color:var(--ac)}
h2{font-size:18px;margin:0 0 10px}.warn{color:var(--bad)}
</style></head><body><main>
<h1>ตรวจเล่มโครงงาน</h1>
<p class="sub">ลากไฟล์เล่ม (.docx หรือ .pdf) มาวาง ระบบจะให้ agent รันสคริปต์ตรวจรูปแบบและแปลงหน้าเป็นภาพ <span id="cfg"></span></p>
<div id="drop"><b>ลากไฟล์เล่มมาวางที่นี่</b><br><span class="sub">หรือคลิกเพื่อเลือกไฟล์</span>
<input id="file" type="file" accept=".docx,.pdf" hidden></div>
<div class="opts">
 <label><input type="checkbox" id="useAgent" checked> ให้ AI (agent) ใช้ skill ตรวจและสรุป</label>
 <label>ให้โมเดลดูภาพ <input type="number" id="vision" min="0" max="10" value="0"> หน้า (0 = ปิด)</label>
</div>
<div id="out" style="margin-top:20px"></div>
</main><div id="modal"><img id="big"></div>
<script>
const $=id=>document.getElementById(id), el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
fetch('/api/config').then(r=>r.json()).then(c=>{$('cfg').textContent=`(provider: ${c.provider}${c.tool_model?', โมเดล: '+c.tool_model:''})`;$('vision').value=c.vision_default});
const drop=$('drop'),inp=$('file');
drop.onclick=()=>inp.click();inp.onchange=()=>inp.files[0]&&send(inp.files[0]);
['dragover','dragenter'].forEach(e=>drop.addEventListener(e,ev=>{ev.preventDefault();drop.classList.add('over')}));
['dragleave','drop'].forEach(e=>drop.addEventListener(e,ev=>{ev.preventDefault();drop.classList.remove('over')}));
drop.addEventListener('drop',ev=>{const f=ev.dataTransfer.files[0];f&&send(f)});
$('modal').onclick=()=>$('modal').style.display='none';
async function send(file){
  const out=$('out');out.replaceChildren();
  if(!/\.(docx|pdf)$/i.test(file.name)){out.append(el('p','warn','รองรับเฉพาะ .docx และ .pdf'));return}
  const st=el('div','card');st.append(el('h2',null,'กำลังส่งไฟล์: '+file.name));out.append(st);
  const qs=new URLSearchParams({name:file.name,agent:$('useAgent').checked?1:0,vision:$('vision').value||0});
  const r=await fetch('/api/upload?'+qs,{method:'POST',body:file});const j=await r.json();
  if(!r.ok){st.replaceChildren(el('p','warn',j.error));return}
  poll(j.id,file.name);
}
async function poll(id,name){
  const out=$('out');let box=$('status');
  const j=await (await fetch('/api/jobs/'+id)).json();
  out.replaceChildren();
  const s=el('div','card');
  const label={queued:'รอคิว',running:'กำลังตรวจ...',done:'เสร็จแล้ว',error:'ผิดพลาด'}[j.status];
  const h=el('h2',null,name+' ');h.append(el('span','badge',label));s.append(h);
  const lg=el('pre',null,j.log.join('\n'));lg.id='log';s.append(lg);out.append(s);lg.scrollTop=lg.scrollHeight;
  if(j.status==='error'){s.append(el('p','warn',j.error));return}
  if(j.status!=='done'){setTimeout(()=>poll(id,name),1500);return}
  show(j,out);
}
function show(j,out){
  const r=j.result;
  const c1=el('div','card');c1.append(el('h2',null,'รายงาน'));c1.append(el('pre',null,r.report));
  if(r.agent_error)c1.append(el('p','warn','ส่วน AI ล้มเหลว: '+r.agent_error.slice(0,300)));out.append(c1);
  if(r.vision){const c=el('div','card');c.append(el('h2',null,'ผลตรวจจากภาพ (โมเดล vision)'));c.append(el('pre',null,r.vision));out.append(c)}
  const c2=el('div','card');c2.append(el('h2',null,'ผลจากสคริปต์โดยตรง (ตัวเลขที่เชื่อถือได้)'));c2.append(el('pre',null,r.script_report));out.append(c2);
  if(r.pages.length){
    const c=el('div','card');c.append(el('h2',null,`ภาพหน้าเล่ม (${r.pages.length} หน้า) — กรอบแดง = เนื้อหาล้นขอบ`));
    const g=el('div','grid');
    r.pages.forEach(p=>{const n=parseInt(p.match(/\d+/)[0]);const f=el('figure',r.overflow.includes(n)?'ov':'');
      const im=el('img');im.src=`/files/${j.id}/pages/${p}`;im.loading='lazy';im.onclick=()=>{$('big').src=im.src;$('modal').style.display='block'};
      f.append(im);if(r.overflow.includes(n))f.append(el('span','tag','ล้น'));f.append(el('figcaption',null,'หน้า '+n));g.append(f)});
    c.append(g);out.append(c);
  }
  const c3=el('div','card');c3.append(el('h2',null,'บันทึกการรันโค้ด'));
  r.tool_calls.forEach(t=>{const d=el('details');d.append(el('summary',null,`${t.script} (${t.source==='agent'?'agent สั่งรัน':t.source==='fallback'?'รันโดยแอป (agent ข้ามหรือล้มเหลว)':'รันตรง'})`));
    d.append(el('pre',null,'args: '+JSON.stringify(t.args)+'\n\n'+t.output));c3.append(d)});
  out.append(c3);
}
</script></body></html>"""


if __name__ == "__main__":
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "uploads").mkdir(parents=True, exist_ok=True)
    threading.Thread(target=worker, daemon=True).start()
    print(f">> เปิดเบราว์เซอร์ที่ http://localhost:{PORT}  (provider = {checker.PROVIDER})", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
