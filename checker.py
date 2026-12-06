"""แกนกลางของการตรวจเล่ม: โหมด agent (Agent Framework + skill) หรือโหมดสคริปต์ล้วน"""
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).parent
SKILLS_DIR = BASE / "skills"
SCRIPTS = SKILLS_DIR / "thesis-checker" / "scripts"
PROVIDER = os.environ.get("PROVIDER", "ollama").lower()


# ---------------------------------------------------------------- scripts
def run_script(name: str, args: list, timeout: int = 300) -> str:
    cmd = [sys.executable, str(SCRIPTS / name), *[str(a) for a in args]]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=str(BASE))
    return (r.stdout + ("\n[stderr]\n" + r.stderr if r.stderr.strip() else "")).strip()


def parse_json(text: str):
    try:
        return json.loads(text)
    except Exception:
        i = text.find("{")
        if i >= 0:
            try:
                return json.JSONDecoder().raw_decode(text[i:])[0]
            except Exception:
                return None
    return None


def call_ok(call: dict) -> bool:
    data = parse_json(call["output"])
    return isinstance(data, dict) and "error" not in data


# ---------------------------------------------------------------- report
def build_report(calls: list) -> str:
    lines = ["# รายงานตรวจเล่ม (จากผลของสคริปต์โดยตรง)", ""]
    fmt = next((parse_json(c["output"]) for c in calls if c["script"] == "check_format.py"), None)
    ren = next((parse_json(c["output"]) for c in calls if c["script"] == "render_pages.py"), None)
    if isinstance(fmt, dict) and "issues" in fmt:
        lines.append(f"## ข้อที่ต้องแก้ (วัดได้) — {len(fmt['issues'])} ข้อ")
        lines += [f"- {x}" for x in fmt["issues"]] or ["- ไม่พบ"]
        lines += ["", "## ตรวจแล้วถูกต้อง"] + [f"- {x}" for x in fmt["ok"]]
    elif isinstance(fmt, dict):
        lines.append(f"## check_format: {fmt.get('error')}")
    if isinstance(ren, dict) and "page_count" in ren:
        lines += ["", f"## เนื้อหาล้นขอบ (เล่มมี {ren['page_count']} หน้า)"]
        ov = ren.get("overflow_pages", [])
        lines += [f"- หน้า {o['page']}: ล้นด้าน {', '.join(o['sides'])}" for o in ov] or ["- ไม่พบหน้าที่ล้นขอบ"]
    elif isinstance(ren, dict):
        lines += ["", f"## render_pages: {ren.get('error')}"]
    elif any(c["script"] == "render_pages.py" for c in calls):
        lines += ["", "## render_pages: ผลไม่อยู่ในรูป JSON ดู 'บันทึกการรันโค้ด'"]
    return "\n".join(lines)


# ---------------------------------------------------------------- agent
def _make_ollama(model: str):
    from agent_framework.ollama import OllamaChatClient

    os.environ["OLLAMA_MODEL"] = model
    return OllamaChatClient()


def make_client(role: str):
    """role = 'tool' (เรียก skill/script) หรือ 'vision' (ดูภาพ)"""
    if PROVIDER == "ollama":
        return _make_ollama(os.environ["TOOL_MODEL" if role == "tool" else "VISION_MODEL"])
    if PROVIDER == "foundry":
        from agent_framework.foundry import FoundryChatClient
        from azure.identity import DefaultAzureCredential

        return FoundryChatClient(
            project_endpoint=os.environ["FOUNDRY_PROJECT_ENDPOINT"],
            model=os.environ.get("FOUNDRY_MODEL", "gpt-4o"),
            credential=DefaultAzureCredential(),
        )
    from agent_framework.openai import OpenAIChatClient

    api_key, model = os.environ["OPENAI_API_KEY"], os.environ.get("OPENAI_MODEL") or "gpt-4o"
    try:
        return OpenAIChatClient(api_key=api_key, model=model)
    except TypeError:
        return OpenAIChatClient(api_key=api_key, model_id=model)


async def agent_check(thesis: Path, out_dir: Path, log, calls: list, vision_pages: int):
    from agent_framework import (Agent, Content, Message, SkillsProvider, ToolApprovalMiddleware)

    def script_runner(skill, script, args=None) -> str:
        path = Path(script.full_path).resolve()
        if SKILLS_DIR.resolve() not in path.parents:
            return "ERROR: script อยู่นอกโฟลเดอร์ skills"
        log(f"agent สั่งรัน {path.name} {args or ''}")
        out = run_script(path.name, args if isinstance(args, list) else [])
        calls.append({"script": path.name, "args": args, "output": out, "source": "agent"})
        return out

    provider = SkillsProvider.from_paths(skill_paths=SKILLS_DIR, script_runner=script_runner)
    approval = ToolApprovalMiddleware(auto_approval_rules=[SkillsProvider.all_tools_auto_approval_rule])
    agent = Agent(
        client=make_client("tool"),
        instructions="คุณคือผู้ช่วยตรวจรูปแบบเล่มโครงงาน ตอบเป็นภาษาไทย ใช้ skill ที่มีให้เมื่อตรงกับงาน "
                     "ห้ามแต่งตัวเลขเอง ใช้ผลจาก script เท่านั้น",
        context_providers=[provider],
        middleware=[approval],
    )
    session = agent.create_session()
    pages_dir = out_dir / "pages"
    log("agent กำลังโหลด skill และตรวจเล่ม ...")
    result = await agent.run(
        f"ตรวจเล่มด้วย skill thesis-checker\n"
        f"- path ไฟล์เล่ม (ใช้ตามนี้เป๊ะ ๆ): {thesis}\n"
        f"- โฟลเดอร์เก็บภาพหน้า (ใช้เป็น arg ตัวที่สองของ render_pages.py): {pages_dir}\n"
        f"สรุปรายงานตามรูปแบบใน skill",
        session=session,
    )
    report, vision_text = str(result), None

    images = sorted(pages_dir.glob("page_*.png"))[:vision_pages]
    if images:
        log(f"โมเดล vision กำลังดูภาพ {len(images)} หน้า ...")
        try:
            vagent = Agent(client=make_client("vision"),
                           instructions="คุณคือผู้ตรวจเลย์เอาต์เอกสาร ตอบเป็นภาษาไทย ตอบสั้น ตามที่เห็นจริงเท่านั้น")
            contents = [Content.from_text(text="ตรวจเลย์เอาต์ด้วยสายตา: ตารางล้นขอบ รูปเบี้ยว ข้อความทับกัน "
                                               "หน้าว่างผิดปกติ ระบุเลขหน้าและสิ่งที่พบ ถ้าไม่พบให้บอกตามตรง ห้ามเดา")]
            for img in images:
                contents.append(Content.from_text(text=f"--- {img.name} ---"))
                contents.append(Content.from_data(data=img.read_bytes(), media_type="image/png"))
            vision_text = str(await vagent.run(Message(role="user", contents=contents)))
        except Exception as e:
            vision_text = f"(ขั้นตรวจด้วยภาพล้มเหลว: {type(e).__name__}: {e})"
    return report, vision_text


# ---------------------------------------------------------------- main entry
def run_check(thesis: Path, out_dir: Path, use_agent: bool, vision_pages: int, log) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    pages_dir = out_dir / "pages"
    calls: list = []
    report = vision = agent_error = None

    if use_agent:
        try:
            report, vision = asyncio.run(agent_check(thesis, out_dir, log, calls, vision_pages))
        except Exception as e:
            agent_error = f"{type(e).__name__}: {e}"
            log(f"agent ล้มเหลว: {agent_error[:300]}")

    # ให้แน่ใจว่ามีผลจากสคริปต์เสมอ (agent อาจข้ามขั้นตอน หรือล้มเหลว)
    src = "fallback" if use_agent else "script"
    good = {c["script"] for c in calls if call_ok(c)}
    if thesis.suffix.lower() == ".docx" and "check_format.py" not in good:
        log("รัน check_format.py โดยตรง ...")
        calls.append({"script": "check_format.py", "args": [str(thesis)],
                      "output": run_script("check_format.py", [thesis]), "source": src})
    if "render_pages.py" not in good or not list(pages_dir.glob("page_*.png")):
        log("รัน render_pages.py โดยตรง (แปลงเล่มเป็นภาพ อาจใช้เวลาครึ่งนาที) ...")
        calls.append({"script": "render_pages.py", "args": [str(thesis), str(pages_dir)],
                      "output": run_script("render_pages.py", [thesis, pages_dir]), "source": src})

    script_report = build_report(calls)
    if report is None:
        report = script_report
        if agent_error:
            report += f"\n\n(หมายเหตุ: ส่วน AI ล้มเหลว จึงแสดงผลจากสคริปต์ล้วน — {agent_error[:200]})"

    ren = next((parse_json(c["output"]) for c in reversed(calls) if c["script"] == "render_pages.py"), None)
    overflow = [o["page"] for o in ren.get("overflow_pages", [])] if isinstance(ren, dict) else []
    return {
        "report": report,
        "script_report": script_report,
        "vision": vision,
        "tool_calls": calls,
        "pages": [p.name for p in sorted(pages_dir.glob("page_*.png"))],
        "overflow": overflow,
        "agent_error": agent_error,
    }
