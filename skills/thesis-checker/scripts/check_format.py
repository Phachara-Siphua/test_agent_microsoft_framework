"""ตรวจรูปแบบ .docx ที่วัดเป็นตัวเลขได้ ผลลัพธ์เป็น JSON ทาง stdout
ใช้: python check_format.py <file.docx>
"""
import json
import sys
from collections import Counter
from pathlib import Path

from docx import Document

RULES = json.loads(
    (Path(__file__).resolve().parent.parent / "references" / "rules.json").read_text(encoding="utf-8")
)


def _resolve(p: str) -> str:
    path = Path(p)
    if path.exists():
        return str(path)
    for base in (Path("/data"), Path("/")):
        for cand in (base / str(p).lstrip("/"), base / Path(p).name):
            if cand.exists():
                return str(cand)
    raise FileNotFoundError(f"ไม่พบไฟล์: {p}")


def main(path: str) -> dict:
    path = _resolve(path)
    if not path.lower().endswith(".docx"):
        return {"error": "check_format.py รองรับเฉพาะ .docx"}
    doc = Document(path)
    issues, ok = [], []

    # 1) ขอบกระดาษ
    m = RULES["margins_cm"]
    tol = m["tolerance"]
    for i, s in enumerate(doc.sections, start=1):
        actual = {"left": s.left_margin.cm, "right": s.right_margin.cm,
                  "top": s.top_margin.cm, "bottom": s.bottom_margin.cm}
        for side, val in actual.items():
            if abs(val - m[side]) > tol:
                issues.append(f"section {i}: ขอบ{side} = {val:.2f} ซม. ควรเป็น {m[side]} ซม.")
            else:
                ok.append(f"section {i}: ขอบ{side} ถูกต้อง ({val:.2f} ซม.)")

    # 2) ฟอนต์/ขนาดตัวอักษรของย่อหน้าเนื้อหา (นับจาก run ที่ระบุค่าไว้ชัด)
    fonts, sizes = Counter(), Counter()
    normal = doc.styles["Normal"].font
    for p in doc.paragraphs:
        if not p.text.strip():
            continue
        for r in p.runs:
            if not r.text.strip():
                continue
            fonts[r.font.name or normal.name or "(default)"] += len(r.text)
            size = r.font.size or normal.size
            sizes[round(size.pt, 1) if size else "(default)"] += len(r.text)
    top_font = fonts.most_common(1)[0][0] if fonts else None
    top_size = sizes.most_common(1)[0][0] if sizes else None
    if top_font and top_font != RULES["font"]["name"]:
        issues.append(f"ฟอนต์หลักคือ '{top_font}' ควรเป็น '{RULES['font']['name']}'")
    elif top_font:
        ok.append(f"ฟอนต์หลักถูกต้อง ({top_font})")
    if top_size != RULES["font"]["body_size_pt"]:
        issues.append(f"ขนาดตัวอักษรหลักคือ {top_size} pt ควรเป็น {RULES['font']['body_size_pt']} pt")
    else:
        ok.append(f"ขนาดตัวอักษรหลักถูกต้อง ({top_size} pt)")

    # 3) หัวข้อบังคับ
    text_all = "\n".join(p.text for p in doc.paragraphs)
    for h in RULES["required_headings"]:
        if h in text_all:
            ok.append(f"พบหัวข้อ '{h}'")
        else:
            issues.append(f"ไม่พบหัวข้อ '{h}'")

    return {"issues": issues, "ok": ok, "paragraphs": len(doc.paragraphs), "tables": len(doc.tables)}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(json.dumps({"error": "usage: check_format.py <file.docx>"}))
        sys.exit(1)
    try:
        print(json.dumps(main(sys.argv[1]), ensure_ascii=False, indent=2))
    except Exception as e:  # ส่ง error กลับให้ agent รายงานตามจริง
        print(json.dumps({"error": f"{type(e).__name__}: {e}"}, ensure_ascii=False))
        sys.exit(1)
