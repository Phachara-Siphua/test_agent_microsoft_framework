"""โหมดบรรทัดคำสั่ง: python main.py [ชื่อไฟล์ใน /data]  (ไม่ต้องเปิดเว็บ)"""
import os
import sys
from pathlib import Path

import checker

name = sys.argv[1] if len(sys.argv) > 1 else "sample_thesis.docx"
thesis = Path("/data") / name
if not thesis.exists():
    sys.exit(f"ไม่พบไฟล์ {thesis}")
res = checker.run_check(thesis, Path("/output/cli"), use_agent=os.environ.get("USE_AGENT", "1") == "1",
                        vision_pages=int(os.environ.get("MAX_VISION_PAGES", "0")), log=print)
Path("/output/cli/report.md").write_text(res["report"], encoding="utf-8")
print("\n" + res["report"] + "\n\n--- ผลจากสคริปต์ ---\n" + res["script_report"])
