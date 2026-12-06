"""แปลงเล่มเป็นภาพรายหน้า + หาหน้าที่เนื้อหาล้นขอบ ผลลัพธ์เป็น JSON ทาง stdout
ใช้: python render_pages.py <file.docx|file.pdf> <out_dir> [max_pages=30]
"""
import json
import subprocess
import sys
from pathlib import Path

try:
    import fitz  # PyMuPDF
except ImportError:
    print(json.dumps({"error": "ไม่พบไลบรารี pymupdf (pip install pymupdf)"}))
    sys.exit(1)

RULES = json.loads(
    (Path(__file__).resolve().parent.parent / "references" / "rules.json").read_text(encoding="utf-8")
)
CM_TO_PT = 72 / 2.54


def resolve(p: str) -> Path:
    """รับ path สัมพัทธ์จากโมเดลเล็กได้ เช่น data/x.docx หรือ x.docx -> /data/x.docx"""
    path = Path(p)
    if path.exists():
        return path
    for base in (Path("/data"), Path("/")):
        cand = base / str(p).lstrip("/")
        if cand.exists():
            return cand
        cand = base / Path(p).name
        if cand.exists():
            return cand
    raise FileNotFoundError(f"ไม่พบไฟล์: {p}")


def to_pdf(src: Path, out_dir: Path) -> Path:
    if src.suffix.lower() == ".pdf":
        return src
    if src.suffix.lower() != ".docx":
        raise ValueError("รองรับเฉพาะ .docx และ .pdf")
    r = subprocess.run(
        ["soffice", "--headless", "--norestore",
         "-env:UserInstallation=file:///tmp/lo_profile",
         "--convert-to", "pdf", "--outdir", str(out_dir), str(src)],
        capture_output=True, text=True, timeout=280,
    )
    pdf = out_dir / (src.stem + ".pdf")
    if r.returncode != 0 or not pdf.exists():
        raise RuntimeError(
            f"soffice exit={r.returncode} stdout={r.stdout.strip()[-300:]} stderr={r.stderr.strip()[-500:]}"
        )
    return pdf


def main(src_path: str, out_dir: str, max_pages: int = 30) -> dict:
    src, out = resolve(src_path), Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    pdf_path = to_pdf(src, out)

    m = RULES["margins_cm"]
    tol_pt = 4  # เผื่อความคลาดเคลื่อนเล็กน้อย
    pdf = fitz.open(pdf_path)
    pages, overflow = [], []
    for i, page in enumerate(pdf, start=1):
        w, h = page.rect.width, page.rect.height
        limit_right = w - m["right"] * CM_TO_PT + tol_pt
        limit_bottom = h - m["bottom"] * CM_TO_PT + tol_pt
        limit_left = m["left"] * CM_TO_PT - tol_pt
        rects = [fitz.Rect(b[:4]) for b in page.get_text("blocks")]
        rects += [fitz.Rect(img["bbox"]) for img in page.get_image_info()]
        rects += [d["rect"] for d in page.get_drawings()]
        problems = []
        for r in rects:
            if r.x1 > limit_right:
                problems.append("right")
            if r.x0 < limit_left:
                problems.append("left")
            if r.y1 > limit_bottom + 40:  # เผื่อพื้นที่เลขหน้า/footer
                problems.append("bottom")
        if problems:
            overflow.append({"page": i, "sides": sorted(set(problems))})
        if i <= max_pages:
            png = out / f"page_{i:03d}.png"
            page.get_pixmap(dpi=80).save(png)
            pages.append(str(png))

    return {"pdf": str(pdf_path), "page_count": len(pdf), "images": pages, "overflow_pages": overflow}


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(json.dumps({"error": "usage: render_pages.py <file> <out_dir> [max_pages]"}))
        sys.exit(1)
    try:
        mp = int(sys.argv[3]) if len(sys.argv) > 3 else 30
        print(json.dumps(main(sys.argv[1], sys.argv[2], mp), ensure_ascii=False, indent=2))
    except Exception as e:
        print(json.dumps({"error": f"{type(e).__name__}: {e}"}, ensure_ascii=False))
        sys.exit(1)
